"""Equivalence cases: inputs, store records before and after, outputs and what was raised, recorded on the old
system. Values as in the cases file: decimals as exact strings, fixed text with its padding kept."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EquivalenceCase:
    name: str
    inputs: dict[str, object] = field(default_factory=dict)
    outputs: dict[str, object] = field(default_factory=dict)
    stores: dict[str, dict[str, list[dict[str, object]]]] = field(default_factory=dict)  # id -> before/after rows
    raises: str | None = None


@dataclass
class EquivalenceResult:
    outputs: dict[str, object] = field(default_factory=dict)
    stores_after: dict[str, list[dict[str, object]]] = field(default_factory=dict)
    raised: str | None = None
