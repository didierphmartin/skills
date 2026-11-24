"""Transactions: where the model states a commit or rollback point."""
from __future__ import annotations

from typing import Callable, Protocol


class Commit(Protocol):
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class InMemoryCommit:
    """Records the points reached (tests, and the default wiring of start points)."""

    def __init__(self) -> None:
        self.points: list[str] = []
        self._on_end: list[Callable[[], None]] = []

    def on_end(self, f: Callable[[], None]) -> InMemoryCommit:
        self._on_end.append(f)
        return self

    def commit(self) -> None:
        self.points.append("commit")
        for f in self._on_end:
            f()

    def rollback(self) -> None:
        self.points.append("rollback")
        for f in self._on_end:
            f()
