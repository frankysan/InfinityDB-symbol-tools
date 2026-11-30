"""Run the standalone symbol stages and prepare an InfinityDB handoff."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Callable

from infinity_symbol_tools.cli import _show_progress
from infinity_symbol_tools.effective_processing import (
    apply_pinned_overrides,
    load_lookup_plan,
    read_pinned_raw_source,
)
from infinity_symbol_tools.raw_acquisition import acquire_raw_symbols
from infinity_symbol_tools.snapshot_provenance import load_snapshot_manifest, sha256_file
from infinity_symbol_tools.source_plan import load_source_plan
from infinity_symbol_tools.svg_canonical_compression import compress_canonical_symbols
from infinity_symbol_tools.svg_duplicates import detect_effective_symbol_duplicates
from infinity_symbol_tools.svg_font_audit import audit_effective_symbol_fonts
from infinity_symbol_tools.svg_preflight import scan_effective_symbol_preflight
from infinity_symbol_tools.svg_processor import DEFAULT_FONT_ALIAS_CONFIG
from infinity_symbol_tools.svg_text_conversion import convert_canonical_symbols

FORMAT_VERSION = 1
PREFLIGHT = ("svg-preflight.json", "svg-preflight-state.json")
FONT = ("font-audit.json", "font-audit-state.json")
DUPLICATES = (
    "duplicate-state.json", "duplicates/duplicate-groups.csv",
    "duplicates/duplicate-render-errors.csv", "duplicates/duplicate-summary.csv",
)
CONVERSION = (
    "CANONICAL.zip", "svg-text-to-path-report.csv",
    "text-conversion-summary.csv", "text-conversion-state.json",
)
COMPRESSION = (
    "COMPRESSED.zip", "compression-state.json", "compression-report.csv",
    "compression-candidates.csv", "compression-run.json",
)


def _write_json(path: Path, document: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(document, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _load_json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or invalid pipeline record: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Invalid pipeline record: {path}")
    return value


def _inventory(root: Path, *, svg_only: bool = False) -> dict[str, str]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected a regular directory: {root}")
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symbolic links are not supported: {path}")
        if path.is_file() and (not svg_only or path.suffix.casefold() == ".svg"):
            name = path.relative_to(root).as_posix()
            if not svg_only and name == "complete.json":
                continue
            files[name] = sha256_file(path)
    return files


def _pin(path: Path) -> dict[str, str]:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular input file: {path}")
    return {"path": str(path.resolve()), "sha256": sha256_file(path)}


def _companions(archive: Path, report_suffix: str) -> tuple[Path, Path, Path]:
    return archive, archive.with_suffix(".json"), archive.with_suffix(report_suffix)


def _snapshot(root: Path, prefix: str, report_suffix: str, *, http_cache=False) -> tuple[Path, Path, Path]:
    archives = sorted(root.glob("*.zip"))
    if len(archives) != 1 or not archives[0].name.startswith(prefix):
        raise ValueError(f"Expected exactly one {prefix} archive in {root}")
    paths = _companions(archives[0], report_suffix)
    expected = {path.name for path in paths}
    if http_cache:
        expected.add(archives[0].with_suffix(".http-cache.json").name)
    if set(_inventory(root)) != expected:
        raise ValueError(f"Unexpected snapshot inventory in {root}")
    return paths


def _passed(result: object, stage: str) -> None:
    if getattr(result, "status", None) != "passed":
        raise ValueError(f"{stage} failed; see the retained attempt diagnostics")


class Pipeline:
    """Checkpoint orchestration only; existing stages own all processing."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        if args.output.is_symlink():
            raise ValueError("Run directory must not be a symbolic link")
        self.root = args.output.resolve()
        for cache in (args.duplicate_cache, args.compression_cache, args.conversion_cache, args.http_cache):
            if cache is None:
                continue
            root = cache.resolve()
            for directory in (self.root, args.overrides.resolve()):
                if root.is_relative_to(directory) or directory.is_relative_to(root):
                    raise ValueError("Processing caches must be separate from run and override trees")
        self.inputs = self._inputs()
        self.completed: dict[str, str] = {}
        if args.resume:
            if self.root.is_symlink() or not self.root.is_dir():
                raise ValueError("Resume requires an existing run directory")
            if _load_json(self.root / "run.json") != self.inputs:
                raise ValueError("Run inputs/settings changed; select a new run directory")
        else:
            self.root.mkdir(parents=True, exist_ok=False)
            _write_json(self.root / "run.json", self.inputs)
        self.run_sha = sha256_file(self.root / "run.json")

    def _inputs(self) -> dict:
        args = self.args
        paths = {
            name: _pin(getattr(args, name))
            for name in ("army", "army_manifest", "source_plan", "override_lookups", "font_aliases")
        }
        if args.raw_archive:
            for name, path in zip(
                ("raw_archive", "raw_manifest", "raw_report"),
                _companions(args.raw_archive, ".raw-report.json"),
            ):
                paths[name] = _pin(path)
        return {
            "formatVersion": FORMAT_VERSION,
            "files": paths,
            "overrides": {
                "path": str(args.overrides.resolve()),
                "svgSha256ByPath": _inventory(args.overrides, svg_only=True),
            },
            **({"httpCache": str(args.http_cache.resolve())} if args.http_cache is not None else {}),
            **({"conversionCache": str(args.conversion_cache.resolve())}
               if args.conversion_cache is not None else {}),
            **({"duplicateCache": str(args.duplicate_cache.resolve())}
               if args.duplicate_cache is not None else {}),
            **({"compressionCache": str(args.compression_cache.resolve())}
               if args.compression_cache is not None else {}),
            "settings": {
                name: getattr(args, name)
                for name in ("acquire", "delay", "renderer", "converter", "render_size",
                             "jobs", "profile")
            },
        }

    def _check_inputs(self) -> None:
        if (self._inputs() != self.inputs
                or sha256_file(self.root / "run.json") != self.run_sha):
            raise ValueError("Pipeline inputs changed during processing")

    def _record(self, stage: str, files: dict[str, str]) -> dict:
        return {
            "formatVersion": FORMAT_VERSION, "stage": stage,
            "runSha256": self.run_sha, "priorStages": dict(self.completed),
            "files": files,
        }

    def stage(self, name: str, action: Callable[[Path], None],
              expected: tuple[str, ...] | None = None) -> Path:
        started = time.perf_counter()
        destination = self.root / name
        if destination.exists():
            if not self.args.resume:
                raise FileExistsError(f"Existing stage: {destination}")
            record = _load_json(destination / "complete.json")
            files = _inventory(destination)
            if record != self._record(name, files):
                raise ValueError(f"Completed stage changed or is not bound to this run: {name}")
            print(f"{name}: reused verified outputs", flush=True)
        else:
            attempts = self.root / "attempts"
            attempts.mkdir(exist_ok=True)
            attempt = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=attempts))
            print(f"{name}: processing ({attempt})", flush=True)
            action(attempt)
            self._check_inputs()
            files = _inventory(attempt)
            if not files or (expected is not None and set(files) != set(expected)):
                raise ValueError(f"Unexpected output inventory for {name}")
            _write_json(attempt / "complete.json", self._record(name, files))
            # The destination does not exist. Failed/interrupted attempts are
            # retained separately; never overwrite previously completed work.
            attempt.rename(destination)
        if not files or (expected is not None and set(files) != set(expected)):
            raise ValueError(f"Unexpected output inventory for {name}")
        self.completed[name] = sha256_file(destination / "complete.json")
        print(f"{name}: {time.perf_counter() - started:.2f}s", flush=True)
        return destination

    def _raw(self, directory: Path) -> None:
        args = self.args
        plan = load_source_plan(args.source_plan, army_archive=args.army)
        if args.acquire:
            acquire_raw_symbols(
                plan, args.army, directory, directory, delay=args.delay,
                progress=_show_progress, project_root=directory, http_cache=args.http_cache,
            )
        else:
            paths = _companions(args.raw_archive, ".raw-report.json")
            read_pinned_raw_source(plan, args.army, *paths)
            for path in paths:
                shutil.copyfile(path, directory / path.name)
        _snapshot(directory, "SYMBOLS ", ".raw-report.json", http_cache=args.http_cache is not None)

    def run(self) -> Path:
        args = self.args
        plan = load_source_plan(args.source_plan, army_archive=args.army)
        load_lookup_plan(args.override_lookups, plan)
        army_manifest = load_snapshot_manifest(args.army_manifest, archive=args.army)
        if (army_manifest["formatVersion"] != 3
                or army_manifest["snapshot"]["type"] != "army"
                or army_manifest["snapshot"]["archive"]["name"] != args.army.name
                or args.army_manifest.stem != args.army.stem):
            raise ValueError("Expected the matching v3 Army manifest")

        raw_dir = self.stage("raw", self._raw)
        raw = _snapshot(raw_dir, "SYMBOLS ", ".raw-report.json", http_cache=args.http_cache is not None)

        def overrides(directory: Path) -> None:
            apply_pinned_overrides(
                args.source_plan, args.override_lookups, args.army, *raw,
                args.overrides, directory, directory,
                processed_at=datetime.now().astimezone(), project_root=directory,
            )
            _snapshot(directory, "EFFECTIVE-SYMBOLS ", ".effective-report.json")

        effective_dir = self.stage("effective", overrides)
        effective = _snapshot(effective_dir, "EFFECTIVE-SYMBOLS ", ".effective-report.json")
        preflight = self.stage("preflight", lambda d: _passed(
            scan_effective_symbol_preflight(*effective, *(d / f for f in PREFLIGHT)),
            "Preflight"), PREFLIGHT)
        font = self.stage("font", lambda d: _passed(
            audit_effective_symbol_fonts(
                *effective, *(preflight / f for f in PREFLIGHT),
                *(d / f for f in FONT), alias_config=args.font_aliases,
            ), "Font audit"), FONT)
        duplicates = self.stage("deduplication", lambda d: _passed(
            detect_effective_symbol_duplicates(
                *effective, *(font / f for f in FONT),
                d / "duplicates", d / DUPLICATES[0],
                render_size=args.render_size, jobs=args.jobs, renderer=args.renderer,
                duplicate_cache=args.duplicate_cache,
            ), "Duplicate detection"),
            (*DUPLICATES, "duplicate-state.cache.json") if args.duplicate_cache is not None
            else DUPLICATES)
        conversion = self.stage("conversion", lambda d: _passed(
            convert_canonical_symbols(
                *effective, *(font / f for f in FONT),
                *(duplicates / f for f in DUPLICATES),
                *(d / f for f in CONVERSION),
                aliases=args.font_aliases, text_converter=args.converter, jobs=args.jobs,
                conversion_cache=args.conversion_cache,
            ), "Text conversion"),
            (*CONVERSION, "text-conversion-state.cache.json") if args.conversion_cache is not None
            else CONVERSION)
        compression = self.stage("compression", lambda d: _passed(
            compress_canonical_symbols(
                conversion / CONVERSION[0], conversion / CONVERSION[-1],
                *(d / f for f in COMPRESSION),
                profile=args.profile, renderer=args.renderer, jobs=args.jobs,
                compression_cache=args.compression_cache,
            ), "Compression"), COMPRESSION)

        groups = (
            (preflight, PREFLIGHT, "reports"),
            (font, FONT, "reports"),
            (duplicates, DUPLICATES, "reports"),
            (conversion, CONVERSION, "processed"),
            (compression, COMPRESSION, "processed"),
        )
        expected = tuple(f"{group}/{file}" for _, files, group in groups for file in files)

        def assemble(directory: Path) -> None:
            for source, files, group in groups:
                for file in files:
                    target = directory / group / file
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source / file, target)
                    if sha256_file(target) != sha256_file(source / file):
                        raise ValueError(f"Handoff copy mismatch: {target}")
            # Absolute paths are local selections, not source provenance.
            handoff = self.root / "handoff"
            _write_json(directory / "inputs.json", {
                "format": "InfinityDB symbol publication promotion inputs",
                "formatVersion": 1,
                "source_plan": str(args.source_plan.resolve()),
                "override_lookups": str(args.override_lookups.resolve()),
                "army": str(args.army.resolve()),
                "army_manifest": str(args.army_manifest.resolve()),
                "raw_archive": str(raw[0]),
                "effective_archive": str(effective[0]),
                "stage_reports": str(handoff / "reports"),
                "processed_root": str(handoff / "processed"),
                "font_aliases": str(args.font_aliases.resolve()),
            })

        self._check_inputs()
        return self.stage("handoff", assemble, (*expected, "inputs.json")) / "inputs.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    required = ("source_plan", "override_lookups", "army", "army_manifest", "overrides")
    for field in required:
        parser.add_argument("--" + field.replace("_", "-"), type=Path)
    parser.add_argument("--output", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--acquire", action="store_true", help="Explicitly retrieve upstream SVGs")
    source.add_argument("--raw-archive", type=Path, help="Reuse a verified raw ZIP and its companions offline")
    parser.add_argument("--resume", action="store_true", help="Reuse verified completed stages in the selected run")
    parser.add_argument("--font-aliases", type=Path)
    parser.add_argument("--http-cache", type=Path, help="Revalidate raw SVGs using local strong ETags")
    parser.add_argument("--conversion-cache", type=Path,
                        help="Local font-environment-bound text conversion cache")
    parser.add_argument("--duplicate-cache", type=Path,
                        help="Local verified SVG duplicate-render hash cache")
    parser.add_argument("--compression-cache", type=Path,
                        help="Local verified per-SVG compression cache")
    parser.add_argument("--delay", type=float)
    parser.add_argument("--renderer", choices=("resvg", "inkscape"))
    parser.add_argument("--converter", choices=("inkscape", "inkscape-shell", "usvg"))
    parser.add_argument("--render-size", type=int)
    parser.add_argument("--jobs", type=int)
    parser.add_argument("--profile", choices=("balanced", "small"))
    defaults = {
        "font_aliases": DEFAULT_FONT_ALIAS_CONFIG, "delay": 0.2, "renderer": "resvg",
        "converter": "inkscape-shell", "render_size": 512, "jobs": 2, "profile": "balanced",
    }
    args = parser.parse_args(argv)
    try:
        if args.resume and not any(
            getattr(args, field) is not None for field in (*required, *defaults)
        ) and not args.acquire and args.raw_archive is None and all(
            value is None for value in (args.compression_cache, args.duplicate_cache,
                                        args.conversion_cache, args.http_cache)
        ):
            record = _load_json(args.output / "run.json")
            # Reconstruct the original CLI selection, including its explicit
            # network opt-in, through the same argument validation as a new run.
            if record["formatVersion"] != FORMAT_VERSION:
                raise ValueError("Unsupported pipeline run version")
            selected = ["--output", str(args.output), "--resume"]
            for field in ("source_plan", "override_lookups", "army", "army_manifest", "font_aliases"):
                selected.extend(("--" + field.replace("_", "-"), record["files"][field]["path"]))
            selected.extend(("--overrides", record["overrides"]["path"]))
            if "httpCache" in record:
                selected.extend(("--http-cache", record["httpCache"]))
            if "conversionCache" in record:
                selected.extend(("--conversion-cache", record["conversionCache"]))
            if "duplicateCache" in record:
                selected.extend(("--duplicate-cache", record["duplicateCache"]))
            if "compressionCache" in record:
                selected.extend(("--compression-cache", record["compressionCache"]))
            settings = record["settings"]
            if settings["acquire"] is True:
                selected.append("--acquire")
            else:
                selected.extend(("--raw-archive", record["files"]["raw_archive"]["path"]))
            for field in ("delay", "renderer", "converter", "render_size", "jobs", "profile"):
                selected.extend(("--" + field.replace("_", "-"), str(settings[field])))
            args = parser.parse_args(selected)
        if any(getattr(args, field) is None for field in required):
            parser.error("Select all input paths, or resume with only --output and --resume")
        if not args.acquire and args.raw_archive is None:
            parser.error("Select either --acquire or --raw-archive")
        if args.http_cache is not None and not args.acquire:
            parser.error("--http-cache requires --acquire")
        for field, default in defaults.items():
            if getattr(args, field) is None:
                setattr(args, field, default)
        if args.jobs < 1 or args.render_size < 1 or not math.isfinite(args.delay) or args.delay < 0:
            parser.error("Jobs/render size must be positive and delay must be finite and nonnegative")
        handoff = Pipeline(args).run()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"ERROR: {exc}\n")
    print(f"Verified processing handoff: {handoff}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
