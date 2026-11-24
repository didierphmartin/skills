"""The platform profile of a run: the application's platform as model.json's `platform_profile` states it (code page,
key collation, CICS flavour, COBOL dialect, number storage, locale, ARITH). The built-in profiles `zos` and `aix` and
the TXSeries command data are profiles.json's (a copy of codemap-java's). The request handlers and the batch launcher
run each program under their PROFILE (use); the runtime's COBOL rules read current(): intrinsic's locale, arith and
dialect defaults, num's number storage (numbers: sign, trunc, comp5, binary_size), and Cics' encoding and CICS flavour. With none set, a run is under the built-in `zos` profile,
marked `"source": "default"` so a default never passes unnoticed."""
from __future__ import annotations

import contextlib
import contextvars
import json
from pathlib import Path

from .cics import RuntimeRefusal

DATA: dict = json.loads((Path(__file__).with_name("profiles.json")).read_text(encoding="utf-8"))
# The keys of a profile and the values each may take (None: any codec name, or a locale name); `source` (builtin,
# file, default: where the export took it from) and `defaults` (the key paths its file labels as defaults) are
# optional.
_VALUES = {"name": None, "encoding": "codec", "collation": "codec|null", "cics": ("cics-ts", "txseries"),
           "definitions": ("csd", "txseries"), "dialect": ("ibm", "mf"), "files": ("vsam", "sfs", "db2", "mf-indexed"),
           "numbers": None, "locale": None, "arith": ("compat", "extend")}
_NUMBERS = {"sign": ("ebcdic", "ascii-mf", "ascii-ibm"), "trunc": ("std", "opt", "bin"), "comp5": ("big", "little"),
            "binary_size": ("ibm", "mf")}


def builtin(name: str) -> dict:
    """The built-in profile `name` ("zos" or "aix"), as a new dict with `"source": "default"`."""
    try:
        return {**DATA["profiles"][name], "source": "default"}
    except KeyError:
        raise RuntimeRefusal(f"no built-in platform profile {name!r} (built-in: {', '.join(DATA['profiles'])})") from None


def _codec(where: str, v) -> None:
    try:
        "".encode(v)
    except (LookupError, TypeError):
        raise RuntimeRefusal(f"platform profile: {where} {v!r} is not a codec") from None


def resolve(profile) -> dict:
    """A profile given by name (a built-in) or as model.json's `platform_profile` dict, checked: every key present,
    no other, each value one the schema allows. Anything else is refused, naming the key."""
    if isinstance(profile, str):
        return builtin(profile)
    if not isinstance(profile, dict):
        raise RuntimeRefusal(f"platform profile: a name or a dict, not {type(profile).__name__}")
    keys = set(profile) - {"source", "defaults"}
    d = profile.get("defaults", [])
    if not (isinstance(d, list) and all(isinstance(x, str) and x for x in d)):
        raise RuntimeRefusal("platform profile: defaults must be a list of key paths")
    for k in sorted(set(_VALUES) - keys):
        raise RuntimeRefusal(f"platform profile: the key {k} is missing")
    for k in sorted(keys - set(_VALUES)):
        raise RuntimeRefusal(f"platform profile: unknown key {k}")
    for k, allowed in _VALUES.items():
        v = profile[k]
        if allowed == "codec":
            _codec(k, v)
        elif allowed == "codec|null":
            if v is not None:
                _codec(k, v)
        elif isinstance(allowed, tuple) and v not in allowed:
            raise RuntimeRefusal(f"platform profile: {k} {v!r} is not one of {', '.join(allowed)}")
        elif allowed is None and k != "numbers" and not (isinstance(v, str) and v):
            raise RuntimeRefusal(f"platform profile: {k} must be a non-empty string")
    nums = profile["numbers"]
    if not isinstance(nums, dict) or set(nums) != set(_NUMBERS):
        raise RuntimeRefusal(f"platform profile: numbers must have exactly {', '.join(_NUMBERS)}")
    for k, allowed in _NUMBERS.items():
        if nums[k] not in allowed:
            raise RuntimeRefusal(f"platform profile: numbers.{k} {nums[k]!r} is not one of {', '.join(allowed)}")
    return dict(profile)


_DEFAULT = builtin("zos")
# The profile of the running context: per thread and per asyncio task (a server runs requests at once).
_current: contextvars.ContextVar = contextvars.ContextVar("platform_profile", default=_DEFAULT)


def current() -> dict:
    """The profile the run is under (the innermost use() of this thread or task), else the built-in zos one (source
    "default")."""
    return _current.get()


@contextlib.contextmanager
def use(profile):
    """Runs the block under `profile` (a built-in name or a profile dict, checked by resolve); yields it. It holds for
    the thread or asyncio task that runs the block only."""
    p = resolve(profile)
    token = _current.set(p)
    try:
        yield p
    finally:
        _current.reset(token)


def txseries() -> dict:
    """TXSeries' command data (profiles.json `txseries`): never_raised, assign_fixed, reasons, forms."""
    return DATA["txseries"]
