"""RETURN-CODE, STOP RUN, and running a program's entry the way a run unit ends: RETURN-CODE starts at 0, STOP RUN
ends it, every file still open is closed (GnuCOBOL's implicit CLOSE)."""
from __future__ import annotations

from . import cobol_file

_rc = {"value": 0}


def return_code() -> int:
    return _rc["value"]


def set_return_code(v: int) -> None:
    _rc["value"] = int(v)


class StopRun(Exception):
    """STOP RUN (and an abend): ends the run with RETURN-CODE as it stands, or with `code` when given."""

    def __init__(self, code: int | None = None):
        super().__init__("STOP RUN")
        if code is not None:
            set_return_code(code)


def run(entry) -> int:
    """Runs entry(); returns RETURN-CODE. The process exit status is exit_status(rc)."""
    set_return_code(0)
    try:
        entry()
    except StopRun:
        pass
    finally:
        cobol_file.close_all()
    return return_code()


def exit_status(rc: int) -> int:
    """The exit status a shell sees: RETURN-CODE modulo 256 (999 gives 231)."""
    return rc & 0xFF
