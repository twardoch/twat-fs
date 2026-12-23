# this_file: tests/test_entry_points.py
"""Every console script declared in pyproject.toml must point at a real callable."""

import importlib
import tomllib
from pathlib import Path

import pytest

PYPROJECT = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("target", PYPROJECT["project"]["scripts"].values())
def test_console_script_when_declared_then_target_is_callable(target: str) -> None:
    module_name, _, attribute = target.partition(":")
    assert callable(getattr(importlib.import_module(module_name), attribute)), target
