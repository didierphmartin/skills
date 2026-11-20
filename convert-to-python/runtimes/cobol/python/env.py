"""The environment the program sees: the process environment, overridden in-process by tests (DD_<name>, the clock)."""
from __future__ import annotations

import os

_OVERRIDES: dict = {}


def get(name: str):
    return _OVERRIDES[name] if name in _OVERRIDES else os.environ.get(name)


def override(values: dict) -> None:
    _OVERRIDES.update(values)


def clear() -> None:
    _OVERRIDES.clear()
