"""Text cache binds source, font files, alias rules and converter identity."""

import csv
import shutil
import subprocess
from pathlib import Path

import pytest

from infinity_symbol_tools import svg_processor, text_conversion_cache as tc

TEXT = b'<svg xmlns="http://www.w3.org/2000/svg"><text>Test</text></svg>'
PATH = b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'


@pytest.fixture
def runs(tmp_path, monkeypatch):
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font1")
    aliases = tmp_path / "aliases.json"
    aliases.write_text('{"schemaVersion":1,"overrides":[]}', encoding="utf-8")
    tool = tmp_path / "converter.exe"
    tool.write_bytes(b"converter1")
    directory = tmp_path / "cache"
    calls = []
    bodies = {"a.svg": TEXT, "b.svg": TEXT.replace(b"Test", b"Other")}
    monkeypatch.setattr(tc.sys, "platform", "win32")
    monkeypatch.setattr(tc, "font_inventory", lambda: [font])
    monkeypatch.setattr(svg_processor, "resolve_text_converter", lambda _: ("usvg", str(tool)))
    monkeypatch.setattr(svg_processor, "executable_version", lambda _: "test-1")
    monkeypatch.setattr(svg_processor, "load_font_reference_overrides", lambda _: {})
    monkeypatch.setattr(svg_processor, "normalize_svg_for_conversion",
                        lambda source, target, *args, **kwargs: (
                            shutil.copyfile(source, target)
                            and {"aliases_normalized": "fixture", "warnings": ""}
                        ))

    def export(_exe, source, destination, **kwargs):
        calls.append(source.name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes() if b"fail" in source.read_bytes() else PATH)
        return subprocess.CompletedProcess([], 0, "", "")

    monkeypatch.setattr(svg_processor, "usvg_text_to_path", export)

    def run(name, enabled=True):
        root = tmp_path / name
        source = root / "fonts_available"
        source.mkdir(parents=True)
        for filename, data in bodies.items():
            (source / filename).write_bytes(data)
        result = svg_processor.convert_available_svgs(
            root, {}, {}, jobs=1, text_converter="usvg", keep_failed=False,
            font_aliases=aliases, conversion_cache=directory if enabled else None,
        )
        return root, result

    return run, calls, bodies, font, aliases, tool, directory


def report(result):
    with result["report_path"].open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        row.pop("runtime_seconds")
    return rows


def test_cold_warm_changed_and_font_invalidation(runs):
    run, calls, bodies, font, aliases, tool, _ = runs
    cold_root, cold = run("cold")
    assert cold["conversion_cache"]["hits"] == 0
    assert calls == ["a.svg", "b.svg"]
    calls.clear()
    warm_root, warm = run("warm")
    assert warm["conversion_cache"]["hits"] == 2
    assert not calls
    assert report(cold) == report(warm)
    assert (cold_root / "text_as_paths/a.svg").read_bytes() == (
        warm_root / "text_as_paths/a.svg").read_bytes()
    bodies["a.svg"] += b"\n"
    _, changed = run("changed")
    assert changed["conversion_cache"]["hits"] == 1
    assert calls == ["a.svg"]
    assert report(changed) == report(run("reference", False)[1])
    font.write_bytes(b"font2")
    assert run("font")[1]["conversion_cache"]["hits"] == 0
    aliases.write_bytes(aliases.read_bytes() + b"\n")
    assert run("aliases")[1]["conversion_cache"]["hits"] == 0
    tool.write_bytes(b"converter2")
    assert run("tool")[1]["conversion_cache"]["hits"] == 0


def test_failed_and_external_assets_are_not_reused(runs):
    run, calls, bodies, _, _, _, directory = runs
    bodies["a.svg"] = TEXT.replace(b"Test", b"fail")
    bodies["b.svg"] = TEXT.replace(b"</svg>", b'<image href="external.png"/></svg>')
    _, first = run("first")
    assert first["failed"] == 1
    assert first["conversion_cache"]["ineligible"] == 1
    assert not list(directory.rglob("*.json"))
    calls.clear()
    _, retry = run("retry")
    assert retry["conversion_cache"]["hits"] == 0
    assert calls == ["a.svg", "b.svg"]


def test_corrupt_entry_is_reprocessed(runs):
    run, calls, _, _, _, _, directory = runs
    run("cold")
    next(directory.rglob("*.json")).write_bytes(b"corrupt")
    calls.clear()
    _, result = run("retry")
    assert result["conversion_cache"]["hits"] == 1
    assert len(calls) == 1


def test_font_environment_mutation_fails_closed(runs, monkeypatch):
    run, _, _, font, _, _, directory = runs
    original = svg_processor.usvg_text_to_path

    def mutate(*args, **kwargs):
        result = original(*args, **kwargs)
        font.write_bytes(b"changed")
        return result

    monkeypatch.setattr(svg_processor, "usvg_text_to_path", mutate)
    with pytest.raises(ValueError, match="environment changed"):
        run("changed")
    assert not list(directory.rglob("*.json"))


def test_custom_alias_policy_reaches_normalization(tmp_path, monkeypatch):
    source = tmp_path / "source.svg"
    source.write_bytes(b'<svg><text font-family="custom">Test</text></svg>')
    seen = []
    original = svg_processor.find_font

    def find(reference, exact, compact, *, overrides=None):
        seen.append(overrides)
        return original(reference, exact, compact, overrides=overrides)

    monkeypatch.setattr(svg_processor, "find_font", find)
    policy = {"custom": {"lookup": "Test Family"}}
    svg_processor.normalize_svg_for_conversion(source, tmp_path / "target.svg", {}, {},
                                              overrides=policy)
    assert seen and all(value is policy for value in seen)
