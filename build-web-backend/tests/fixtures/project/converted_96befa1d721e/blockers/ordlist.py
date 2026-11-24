# convert-to-python: generated from prog:ORDLIST; evidence ev:258cc1bd759c; model 96befa1d721e@9f9a9b970f53
from __future__ import annotations

import copy as _copy
from converted_96befa1d721e.support.blocker_error import BlockerError
from typing import Protocol


class Ordlist(Protocol):
    """Blocker prog:ORDLIST: diagnostics: the backend's logging decides. Its source was not converted; callers use this."""

    def call(self) -> None: ...


class OrdlistStub:
    """Stub for blocker prog:ORDLIST (ev:258cc1bd759c): fails loudly until the unit is converted."""

    def call(self) -> None:
        raise BlockerError("prog:ORDLIST", "ev:258cc1bd759c")


class RecordingOrdlist:
    """Test double for blocker prog:ORDLIST: records each call's arguments."""

    def __init__(self) -> None:
        self.calls: list[list[object]] = []

    def call(self) -> None:
        self.calls.append([])
