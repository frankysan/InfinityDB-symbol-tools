"""Incremental rendering must not freeze duplicate groups or representative choice."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from infinity_symbol_tools import svg_processor as processor
from infinity_symbol_tools import duplicate_render_cache as render_cache
from infinity_symbol_tools.compression_cache import CompressionCache

A = b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'
B = A.replace(b"M0 0", b"M0,0")
C = A.replace(b"M0 0", b"M1 1")


@pytest.fixture
def runs(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "long-a.svg").write_bytes(A)
    (source / "long-b.svg").write_bytes(B)
    (source / "c.svg").write_bytes(C)
    directory = tmp_path / "cache"
    calls = []
    release = {"version": "test"}
    monkeypatch.setattr(processor, "pillow_image_module", lambda: object())
    monkeypatch.setattr(processor, "resolve_duplicate_renderer", lambda r: (r, "test-renderer"))
    monkeypatch.setattr(processor, "executable_version", lambda _: release["version"])

    def open_cache(path, *args):
        renderer, _, version, size = args[-4:]
        if renderer != "resvg":
            return None
        return CompressionCache(path, {"version": version, "size": size})

    monkeypatch.setattr(render_cache, "open_cache", open_cache)

    def render(_renderer, _tool, path, png, _size):
        calls.append(path.name)
        data = path.read_bytes()
        if b"fail" in data:
            return SimpleNamespace(returncode=1, stderr="failed", stdout="")
        png.write_bytes(data.replace(b"M0,0", b"M0 0").rstrip())
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(processor, "render_svg_for_duplicate_check", render)
    monkeypatch.setattr(processor, "rgba_pixel_hash", lambda p: hashlib.sha256(p.read_bytes()).hexdigest())

    def run(name, *, enabled=True, size=512, categories=None, renderer="resvg"):
        return processor.find_duplicate_svgs(
            source, tmp_path / name,
            categories if categories is not None else {
                p.name: "no_active_text" for p in source.glob("*.svg")
            },
            render_size=size, jobs=1, renderer=renderer,
            duplicate_cache=directory if enabled else None,
        )

    return run, source, directory, calls, release


def summary(result):
    with result["summary_path"].open(encoding="utf-8-sig", newline="") as stream:
        [row] = list(csv.DictReader(stream))
    row.pop("elapsed_seconds")
    return row


def assert_parity(cached, reference):
    assert cached["duplicate_representatives"] == reference["duplicate_representatives"]
    assert cached["report_path"].read_bytes() == reference["report_path"].read_bytes()
    assert cached["error_path"].read_bytes() == reference["error_path"].read_bytes()
    assert summary(cached) == summary(reference)


def test_global_grouping_recomputed_for_new_changed_removed_members(runs):
    run, source, _, calls, _ = runs
    cold = run("cold")
    assert cold["render_cache"]["hits"] == 0
    assert len(calls) == 3
    calls.clear()
    warm = run("warm")
    assert warm["render_cache"]["hits"] == 3
    assert not calls
    assert_parity(warm, cold)

    # A new byte-distinct visual match must be compared against all cached
    # hashes and can become the representative through existing sort rules.
    (source / "a.svg").write_bytes(A + b"\n")
    mixed = run("mixed")
    assert calls == ["a.svg"]
    assert mixed["render_cache"]["hits"] == 3
    assert mixed["duplicate_representatives"] == {
        "long-a.svg": "a.svg", "long-b.svg": "a.svg",
    }
    assert_parity(mixed, run("mixed-reference", enabled=False))

    # Deleting the representative must not retain a stale mapping.
    (source / "a.svg").unlink()
    (source / "long-a.svg").write_bytes(C)
    calls.clear()
    changed = run("changed")
    assert not calls
    assert changed["render_cache"]["hits"] == 2
    assert changed["duplicate_representatives"] == {"long-a.svg": "c.svg"}
    assert_parity(changed, run("changed-reference", enabled=False))


def test_content_reuse_across_renames_and_classification_changes(runs):
    run, source, _, calls, _ = runs
    run("cold")
    (source / "long-a.svg").rename(source / "a.svg")
    calls.clear()
    renamed = run("renamed")
    assert not calls
    assert renamed["duplicate_representatives"] == {"long-b.svg": "a.svg"}
    # Classification changes must alter canonical selection and invalidate
    # cache eligibility for the newly font-dependent source.
    categories = {"a.svg": "fonts_available", "long-b.svg": "no_active_text",
                  "c.svg": "no_active_text"}
    result = run("classified", categories=categories)
    assert calls == ["a.svg"]
    assert result["duplicate_representatives"] == {"a.svg": "long-b.svg"}
    assert_parity(result, run("classified-reference", enabled=False, categories=categories))


def test_version_size_and_renderer_invalidation(runs):
    run, _, _, calls, release = runs
    run("cold")
    calls.clear()
    assert run("size", size=128)["render_cache"]["hits"] == 0
    assert len(calls) == 3
    release["version"] = "changed"
    assert run("version")["render_cache"]["hits"] == 0
    assert run("inkscape", renderer="inkscape")["render_cache"]["hits"] == 0


def test_corruption_failures_and_external_dependencies_are_not_cached(runs):
    run, source, directory, calls, _ = runs
    run("cold")
    entries = sorted(directory.rglob("*.json"))
    entries[0].write_text("corrupt")
    calls.clear()
    assert run("corrupted")["render_cache"]["hits"] == 2
    assert len(calls) == 1
    (source / "external.svg").write_bytes(b'<svg><use href="other.svg#x"/></svg>')
    (source / "failed.svg").write_bytes(b"<svg><!--fail--></svg>")
    run("failed")
    calls.clear()
    result = run("retry")
    assert result["render_cache"]["hits"] == 3
    assert result["render_cache"]["ineligible"] == 1
    assert set(calls) == {"failed.svg", "external.svg"}
    assert result["render_errors"] == 1


def test_cache_refuses_source_mutation(runs, monkeypatch):
    run, source, directory, _, _ = runs
    original = processor.render_svg_for_duplicate_check

    def mutate(*args):
        result = original(*args)
        (source / "long-a.svg").write_bytes(C)
        return result

    monkeypatch.setattr(processor, "render_svg_for_duplicate_check", mutate)
    with pytest.raises(ValueError, match="Duplicate source changed"):
        run("mutated")
    assert not list(directory.rglob("*.json"))


def test_open_cache_pins_real_tool_bytes_and_rejects_overlap(tmp_path):
    tool = tmp_path / "resvg"
    tool.write_bytes(b"one")
    args = (tmp_path / "cache", tmp_path / "source", tmp_path / "output",
            tmp_path / "reports", "resvg", str(tool), "1", 512)
    first = render_cache.open_cache(*args)
    assert first is not None
    tool.write_bytes(b"two")
    second = render_cache.open_cache(*args)
    assert second is not None
    assert first.context["rendererSha256"] != second.context["rendererSha256"]
    assert first.key(Path("render.svg"), A) != second.key(Path("render.svg"), A)
    with pytest.raises(ValueError, match="separate"):
        render_cache.open_cache(tmp_path / "source/cache", *args[1:])
