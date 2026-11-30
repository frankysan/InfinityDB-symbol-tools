"""Exercise the full producer orchestration using real stages and fake tools."""

from __future__ import annotations

import json
import shutil
import zipfile
from datetime import date
from pathlib import Path

import pytest

from infinity_symbol_tools import pipeline, svg_compress, svg_processor
from infinity_symbol_tools.snapshot_provenance import sha256_file, write_snapshot_manifest
from test_effective_processing import STAMP, _prepare
from test_svg_duplicates import _fake_renderer
from test_svg_font_audit import GENERIC
from test_svg_text_conversion import _fake_converter


def _fake_compress(input_path, output_root, **kwargs):
    profile = kwargs["profile"]
    output = output_root / profile
    rows = []
    for source in sorted(input_path.rglob("*.svg")):
        name = source.relative_to(input_path).as_posix()
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        size = source.stat().st_size
        rows.append(svg_compress.OutputResult(
            file=name, profile=profile, status="UNCHANGED", source_bytes=size,
            output_bytes=size, gzip_bytes=size, reduction_percent=0.0,
            chosen_candidate="original", precision="", simplify_passes=0,
            worst_rms=0.0, worst_changed_fraction=0.0,
        ))
    info = {
        "renderer": kwargs["renderer"], "renderer_version": "test-renderer",
        "svgo_version": "test-svgo", "profiles": [profile],
        "target_sizes_css_px": list(kwargs["target_sizes"]),
        "dprs": list(kwargs["dprs"]), "max_rms": kwargs["max_rms"],
        "max_changed_fraction": kwargs["max_changed_fraction"],
        "pixel_diff_threshold": kwargs["pixel_diff_threshold"],
    }
    reports = output_root / "reports"
    reports.mkdir()
    svg_compress.write_reports(reports, rows, [], info)
    return svg_compress.CompressionRunResult(
        output_root=output_root, profile_root=output,
        report=reports / "compression-report.csv",
        candidates_report=reports / "compression-candidates.csv",
        run_report=reports / "compression-run.json",
        summary={"assetCount": len(rows), "compressedAssetCount": 0}, run_info=info,
    )


@pytest.fixture
def selected_run(tmp_path, monkeypatch):
    army, plan, lookup, raw, manifest, report = _prepare(tmp_path)
    shutil.copyfile(manifest, raw.with_suffix(".json"))
    assert raw.with_suffix(".raw-report.json") == report
    army_manifest = write_snapshot_manifest(
        army, tmp_path / "army-manifests", snapshot_type="army",
        acquired_at=STAMP, source_url="https://army.infinitythegame.com/",
        document_count=2, project_root=tmp_path, language="en",
        source_data_changed_on=date(2026, 9, 3),
    )
    overrides = tmp_path / "overrides"
    (overrides / "units").mkdir(parents=True)
    (overrides / "units/unit-a.svg").write_bytes(GENERIC)
    aliases = tmp_path / "aliases.json"
    shutil.copyfile(pipeline.DEFAULT_FONT_ALIAS_CONFIG, aliases)
    monkeypatch.setattr(svg_processor, "load_font_index", lambda: ({}, {}, 0, 0))
    _fake_renderer(monkeypatch)
    monkeypatch.setattr(svg_processor, "rgba_pixel_hash", lambda path: path.stem)
    _fake_converter(monkeypatch)
    monkeypatch.setattr(svg_compress, "compress_svg_tree", _fake_compress)
    output = tmp_path / "run"
    args = [
        "--source-plan", str(plan), "--override-lookups", str(lookup),
        "--army", str(army), "--army-manifest", str(army_manifest),
        "--raw-archive", str(raw), "--overrides", str(overrides),
        "--font-aliases", str(aliases), "--output", str(output),
        "--converter", "usvg", "--jobs", "1",
    ]
    return args, output, overrides, raw


def test_complete_pipeline_and_resume(selected_run, monkeypatch):
    args, root, _, raw = selected_run
    original = sha256_file(raw)
    monkeypatch.setattr(pipeline, "acquire_raw_symbols", lambda *a, **k: pytest.fail("unexpected HTTP"))
    assert pipeline.main(args) == 0
    handoff = json.loads((root / "handoff/inputs.json").read_text())
    assert handoff["formatVersion"] == 1
    assert Path(handoff["raw_archive"]).name == raw.name
    assert sha256_file(raw) == original
    reports = Path(handoff["stage_reports"])
    processed = Path(handoff["processed_root"])
    for name in (*pipeline.PREFLIGHT, *pipeline.FONT, *pipeline.DUPLICATES):
        assert (reports / name).is_file()
    for name in (*pipeline.CONVERSION, *pipeline.COMPRESSION):
        assert (processed / name).is_file()
    state = json.loads((processed / "compression-state.json").read_text())
    assert state["status"] == "passed"
    assert state["outputArtifact"]["sha256"] == sha256_file(processed / "COMPRESSED.zip")
    with zipfile.ZipFile(processed / "COMPRESSED.zip") as archive:
        assert len(archive.namelist()) == 2
        assert all(b"<text" not in archive.read(name) for name in archive.namelist())
    assert (root / "handoff/complete.json").is_file()
    stages = ["raw", "effective", "preflight", "font", "deduplication", "conversion", "compression", "handoff"]
    pins = {stage: sha256_file(root / stage / "complete.json") for stage in stages}
    monkeypatch.setattr(pipeline, "apply_pinned_overrides", lambda *a, **k: pytest.fail("repeated override stage"))
    monkeypatch.setattr(pipeline, "compress_canonical_symbols", lambda *a, **k: pytest.fail("repeated compression"))
    assert pipeline.main(["--output", str(root), "--resume"]) == 0
    assert pins == {stage: sha256_file(root / stage / "complete.json") for stage in stages}
    with pytest.raises(SystemExit):
        pipeline.main(args)


def test_retry_failed_stage_retains_diagnostics(selected_run, monkeypatch):
    args, root, _, _ = selected_run
    original = pipeline.detect_effective_symbol_duplicates
    _fake_renderer(monkeypatch, fail=True)
    with pytest.raises(SystemExit):
        pipeline.main(args)
    assert (root / "font/complete.json").is_file()
    assert not (root / "deduplication").exists()
    assert not (root / "handoff").exists()
    [attempt] = list((root / "attempts").glob("deduplication-*"))
    assert json.loads((attempt / "duplicate-state.json").read_text())["status"] == "failed"
    _fake_renderer(monkeypatch)
    monkeypatch.setattr(svg_processor, "rgba_pixel_hash", lambda path: path.stem)
    monkeypatch.setattr(pipeline, "detect_effective_symbol_duplicates", original)
    monkeypatch.setattr(pipeline, "apply_pinned_overrides", lambda *a, **k: pytest.fail("repeated override stage"))
    assert pipeline.main([*args, "--resume"]) == 0
    assert (attempt / "duplicate-state.json").is_file()


@pytest.mark.parametrize("changed", ["override", "receipt", "handoff", "settings"])
def test_resume_refuses_drift(selected_run, changed):
    args, root, overrides, _ = selected_run
    assert pipeline.main(args) == 0
    if changed == "override":
        (overrides / "units/unit-a.svg").write_bytes(b"changed")
    elif changed == "receipt":
        (root / "preflight/svg-preflight-state.json").write_bytes(b"changed")
    elif changed == "handoff":
        (root / "handoff/processed/COMPRESSED.zip").write_bytes(b"changed")
    else:
        args[args.index("--jobs") + 1] = "2"
    with pytest.raises(SystemExit) as exc:
        pipeline.main([*args, "--resume"])
    assert exc.value.code == 1


def test_explicit_acquire_routes_to_raw_stage(selected_run, monkeypatch):
    args, root, _, raw = selected_run
    index = args.index("--raw-archive")
    args[index:index + 2] = ["--acquire"]
    calls = []

    def acquire(plan, army, destination, manifest_directory, **settings):
        assert destination == manifest_directory
        calls.append((plan["inputArtifact"]["name"], army.name))
        for path in pipeline._companions(raw, ".raw-report.json"):
            shutil.copyfile(path, destination / path.name)

    monkeypatch.setattr(pipeline, "acquire_raw_symbols", acquire)
    assert pipeline.main(args) == 0
    assert len(calls) == 1
    assert pipeline.main([*args, "--resume"]) == 0
    assert len(calls) == 1


def test_processing_cache_selections_are_pinned_and_resumed(selected_run):
    args, root, _, _ = selected_run
    cache = root.parent / "cache"
    duplicate_cache = root.parent / "duplicate-cache"
    conversion_cache = root.parent / "conversion-cache"
    flags = ["--compression-cache", str(cache), "--duplicate-cache", str(duplicate_cache),
             "--conversion-cache", str(conversion_cache)]
    assert pipeline.main([*args, *flags]) == 0
    record = json.loads((root / "run.json").read_text())
    assert record["compressionCache"] == str(cache.resolve())
    assert record["duplicateCache"] == str(duplicate_cache.resolve())
    assert record["conversionCache"] == str(conversion_cache.resolve())
    conversion = root / "conversion/text-conversion-state.cache.json"
    assert conversion.is_file()
    state = json.loads(conversion.read_text())
    assert state["conversionReceipt"]["sha256"] == sha256_file(
        root / "conversion/text-conversion-state.json",
    )
    complete = json.loads((root / "conversion/complete.json").read_text())
    assert complete["files"][conversion.name] == sha256_file(conversion)
    assert not (root / "handoff/reports" / conversion.name).exists()
    local = root / "deduplication/duplicate-state.cache.json"
    assert local.is_file()
    state = json.loads(local.read_text())
    assert state["duplicateReceipt"]["sha256"] == sha256_file(root / "deduplication/duplicate-state.json")
    complete = json.loads((root / "deduplication/complete.json").read_text())
    assert complete["files"][local.name] == sha256_file(local)
    assert not (root / "handoff/reports" / local.name).exists()
    assert pipeline.main(["--output", str(root), "--resume"]) == 0
    with pytest.raises(SystemExit):
        pipeline.main([*args, *flags, "--resume", "--compression-cache", str(cache / "changed")])
    with pytest.raises(SystemExit):
        pipeline.main([*args, *flags, "--resume", "--duplicate-cache", str(duplicate_cache / "changed")])
    with pytest.raises(SystemExit):
        pipeline.main([*args, *flags, "--resume", "--conversion-cache", str(conversion_cache / "changed")])
    local.write_text("tampered")
    with pytest.raises(SystemExit):
        pipeline.main(["--output", str(root), "--resume"])


def test_http_cache_stage_is_pinned_and_resume_does_not_retrieve(selected_run, monkeypatch):
    args, root, _, raw = selected_run
    cache = root.parent / "http-cache"
    flags = ["--http-cache", str(cache)]
    with pytest.raises(SystemExit):
        pipeline.main([*args, *flags])
    index = args.index("--raw-archive")
    args[index:index + 2] = ["--acquire"]
    calls = []

    def acquire(plan, army, destination, manifest_directory, **settings):
        assert destination == manifest_directory
        assert settings["http_cache"] == cache
        calls.append(army.name)
        for path in pipeline._companions(raw, ".raw-report.json"):
            shutil.copyfile(path, destination / path.name)
        diagnostic = destination / raw.with_suffix(".http-cache.json").name
        diagnostic.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(pipeline, "acquire_raw_symbols", acquire)
    assert pipeline.main([*args, *flags]) == 0
    assert len(calls) == 1
    record = json.loads((root / "run.json").read_text())
    assert record["httpCache"] == str(cache.resolve())
    diagnostic = root / "raw" / raw.with_suffix(".http-cache.json").name
    complete = json.loads((root / "raw/complete.json").read_text())
    assert complete["files"][diagnostic.name] == sha256_file(diagnostic)
    assert pipeline.main(["--output", str(root), "--resume"]) == 0
    assert len(calls) == 1
    diagnostic.write_text("tampered", encoding="utf-8")
    with pytest.raises(SystemExit):
        pipeline.main(["--output", str(root), "--resume"])
    assert len(calls) == 1
