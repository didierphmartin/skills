"""The one clock FUNCTION CURRENT-DATE, ACCEPT FROM DATE/DAY/TIME/DAY-OF-WEEK and CEELOCT read. Frozen by
RUNTIME_CLOCK (or COB_CURRENT_DATE, as the oracle sets it) = "YYYY/MM/DD HH:MM:SS": hundredths 00, offset +0000."""
from __future__ import annotations

import contextlib
import datetime as _dt

from . import env


def _frozen():
    v = env.get("RUNTIME_CLOCK") or env.get("COB_CURRENT_DATE")
    return v[:19] if v else None


def now() -> _dt.datetime:
    f = _frozen()
    return _dt.datetime.strptime(f, "%Y/%m/%d %H:%M:%S") if f else _dt.datetime.now()


def current_date() -> str:
    """FUNCTION CURRENT-DATE: YYYYMMDDHHMMSShh+hhmm (21 characters)."""
    if _frozen():
        return now().strftime("%Y%m%d%H%M%S") + "00+0000"
    t = _dt.datetime.now().astimezone()
    return t.strftime("%Y%m%d%H%M%S") + f"{t.microsecond // 10000:02d}" + t.strftime("%z")


def date() -> str:
    return now().strftime("%y%m%d")


def date8() -> str:
    return now().strftime("%Y%m%d")


def day() -> str:
    return now().strftime("%y%j")


def day8() -> str:
    return now().strftime("%Y%j")


def time() -> str:
    """ACCEPT FROM TIME: HHMMSShh."""
    t = now()
    return t.strftime("%H%M%S") + ("00" if _frozen() else f"{t.microsecond // 10000:02d}")


def day_of_week() -> str:
    """ACCEPT FROM DAY-OF-WEEK: 1 = Monday ... 7 = Sunday."""
    return str(now().isoweekday())


@contextlib.contextmanager
def frozen(at: _dt.datetime):
    """The clock frozen at `at` (to the second) inside the block, as RUNTIME_CLOCK freezes it; as it was after."""
    before = env.overrides()
    env.override({"RUNTIME_CLOCK": at.strftime("%Y/%m/%d %H:%M:%S")})
    try:
        yield
    finally:
        if "RUNTIME_CLOCK" in before:
            env.override({"RUNTIME_CLOCK": before["RUNTIME_CLOCK"]})
        else:
            env.unset("RUNTIME_CLOCK")
