"""Offline contract tests for the standalone test adapter."""

import pytest

from tools import run_checks


@pytest.mark.parametrize(
    "targets",
    [
        [],
        ["tests/test_source_plan.py"],
        ["tests/test_source_plan.py", "tests/test_raw_acquisition.py"],
        [f"tests/test_module{i}.py" for i in range(8)],
    ],
)
def test_run_checks_forwards_whole_modules(monkeypatch, targets):
    calls = []
    monkeypatch.setattr(run_checks.pytest, "main", lambda args: calls.append(args) or 3)
    assert run_checks.main(targets) == 3
    assert calls == [["-q", *targets]]


@pytest.mark.parametrize(
    "targets",
    [
        ["--collect-only"],
        ["../tests/test_source_plan.py"],
        ["tests/test_source_plan.py::test_example"],
        ["tests/test_source_plan.py"] * 2,
        [f"tests/test_module{i}.py" for i in range(9)],
    ],
)
def test_run_checks_rejects_non_whole_or_excessive_targets(monkeypatch, targets):
    monkeypatch.setattr(run_checks.pytest, "main", lambda args: pytest.fail("unexpected launch"))
    with pytest.raises(SystemExit) as exc:
        run_checks.main(targets)
    assert exc.value.code == 2
