"""Incremental compression preserves successful per-file evidence and output."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from infinity_symbol_tools import svg_compress as compressor
from infinity_symbol_tools.compression_cache import CompressionCache, self_contained

SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'
SVG2 = SVG.replace(b"M0 0", b"M1 1")


@pytest.mark.parametrize("body", [
    b"<not-svg/>",
    b"<svg><text>Hello</text></svg>",
    b'<svg><use href="other.svg#x"/></svg>',
    b'<svg><image href="data:image/png;base64,AA=="/></svg>',
    b'<svg><style>@import "external.css";</style></svg>',
    b'<svg><path fill="url(https://example.test/a.svg#x)"/></svg>',
    b'<svg><style>&#64;import "external.css";</style></svg>',
    b'<svg><path fill="u&#114;l(https://example.test/a.svg#x)"/></svg>',
])
def test_external_dependencies_are_not_cached(body):
    assert not self_contained(body)


def test_internal_references_are_cacheable():
    assert self_contained(b'<svg><path fill="url(#a)"/><use href="#a"/></svg>')
    assert self_contained(SVG)


def test_key_tracks_source_path_bytes_and_context(tmp_path):
    cache = CompressionCache(tmp_path, {"profile": "balanced", "version": "1"})
    key = cache.key(Path("a.svg"), SVG)
    assert key == cache.key(Path("a.svg"), SVG)
    assert key != cache.key(Path("a.svg"), SVG2)
    assert key != cache.key(Path("b.svg"), SVG)
    assert key != CompressionCache(tmp_path, {"profile": "small", "version": "1"}).key(
        Path("a.svg"), SVG,
    )
    assert key != CompressionCache(tmp_path, {"profile": "balanced", "version": "2"}).key(
        Path("a.svg"), SVG,
    )


@pytest.fixture
def runs(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    (source / "a.svg").write_bytes(SVG)
    (source / "b.svg").write_bytes(SVG2)
    cache = tmp_path / "cache"
    calls = []
    settings = {"version": "test"}
    monkeypatch.setattr(compressor, "find_svgo", lambda _: "fake-svgo")
    monkeypatch.setattr(compressor, "find_resvg", lambda _: "fake-resvg")
    monkeypatch.setattr(compressor, "get_tool_version", lambda _: "test")
    monkeypatch.setattr(compressor, "require_pillow", lambda: None)
    monkeypatch.setattr(compressor, "compression_context", lambda args, *a: {
        **settings, "profile": args.profile, "maxRms": args.max_rms,
    })

    def process(**kwargs):
        path = kwargs["source"]
        relative = kwargs["relative"]
        calls.append(relative.as_posix())
        profile = kwargs["profiles"][0]
        destination = kwargs["output_root"] / profile / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(path.read_bytes())
        size = path.stat().st_size
        error = "fake render error" if settings.get("fail") else ""
        return [compressor.OutputResult(
            file=relative.as_posix(), profile=profile, status="NO_SMALLER_PASSING_CANDIDATE",
            source_bytes=size, output_bytes=size, gzip_bytes=compressor.file_gzip_size(destination),
            reduction_percent=0.0, chosen_candidate="original", precision="",
            simplify_passes=0, worst_rms=0.0, worst_changed_fraction=0.0,
            error=error,
        )], [compressor.CandidateResult(
            file=relative.as_posix(), profile=profile, candidate="p2", precision="2",
            simplify_passes=0, bytes=size, gzip_bytes=compressor.file_gzip_size(destination),
            passed=not error, worst_rms=0.0, worst_changed_fraction=0.0, error=error,
        )], bool(error)

    monkeypatch.setattr(compressor, "process_file_profiles", process)

    def run(name, **kwargs):
        return compressor.compress_svg_tree(
            source, tmp_path / name, compression_cache=cache, jobs=1, **kwargs,
        )

    return run, source, cache, calls, settings


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_cold_warm_changed_and_version_invalidation(runs):
    run, source, _, calls, settings = runs
    cold = run("cold")
    assert cold.run_info["cache"]["hits"] == 0
    assert calls == ["a.svg", "b.svg"]
    calls.clear()
    warm = run("warm")
    assert warm.run_info["cache"]["hits"] == 2
    assert set(warm.run_info["cache"]["reusedKeysByPath"]) == {"a.svg", "b.svg"}
    assert not calls
    assert cold.summary == warm.summary
    assert rows(cold.candidates_report) == rows(warm.candidates_report)
    for first, second in zip(rows(cold.report), rows(warm.report)):
        first.pop("file_runtime_seconds")
        second.pop("file_runtime_seconds")
        assert first == second
    for name in ("a.svg", "b.svg"):
        assert (cold.profile_root / name).read_bytes() == (warm.profile_root / name).read_bytes()
    (source / "a.svg").write_bytes(SVG2)
    changed = run("changed")
    assert changed.run_info["cache"]["hits"] == 1
    assert calls == ["a.svg"]
    calls.clear()
    settings["version"] = "changed"
    assert run("version").run_info["cache"]["hits"] == 0
    assert calls == ["a.svg", "b.svg"]
    calls.clear()
    assert run("threshold", max_rms=0.02).run_info["cache"]["hits"] == 0


def test_corruption_reprocesses_only_affected_entry(runs):
    run, _, cache, calls, _ = runs
    run("cold")
    [entry] = [p for p in cache.rglob("*.json")
               if json.loads(p.read_bytes())["payload"]["output"]["file"] == "b.svg"]
    entry.write_bytes(b"corrupt")
    calls.clear()
    assert run("warm").run_info["cache"]["hits"] == 1
    assert calls == ["b.svg"]


def test_failed_or_dependent_asset_never_reused(runs):
    run, source, _, calls, settings = runs
    settings["fail"] = True
    run("failed")
    calls.clear()
    assert run("retry").run_info["cache"]["hits"] == 0
    assert calls == ["a.svg", "b.svg"]
    settings.clear()
    (source / "a.svg").write_bytes(b'<svg><text>text</text></svg>')
    run("dependency")
    calls.clear()
    warm = run("dependency-warm")
    assert warm.run_info["cache"]["hits"] == 1
    assert warm.run_info["cache"]["ineligible"] == 1
    assert calls == ["a.svg"]


def test_input_mutation_during_processing_fails_closed(runs, monkeypatch):
    run, source, cache, _, _ = runs
    original = compressor.process_file_profiles

    def mutate(**kwargs):
        result = original(**kwargs)
        (source / "a.svg").write_bytes(SVG2)
        return result

    monkeypatch.setattr(compressor, "process_file_profiles", mutate)
    with pytest.raises(ValueError, match="Compression input changed"):
        run("changed-during-processing")
    assert not list(cache.rglob("*.json"))
