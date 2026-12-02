"""Run the standalone offline pytest suite."""

import argparse
import re
import sys

import pytest


def main(argv: list[str] | None = None) -> int:
    """Run the full suite or an explicit batch of whole test modules."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="*", metavar="tests/test_NAME.py")
    targets = parser.parse_args(argv).targets
    if len(targets) > 8:
        parser.error("select at most eight test modules")
    if len(set(targets)) != len(targets):
        parser.error("test modules must be distinct")
    if any(not re.fullmatch(r"tests/test_[A-Za-z0-9_]+\.py", target)
           for target in targets):
        parser.error("select whole test modules under tests/")
    return pytest.main(["-q", *targets])


if __name__ == "__main__":
    sys.exit(main())
