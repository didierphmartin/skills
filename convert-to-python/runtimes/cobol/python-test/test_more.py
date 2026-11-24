"""Replays vectors/strings.json, clock.json and display.json (checked against GnuCOBOL)."""
import json
from pathlib import Path

import pytest

from rt.runtime.cobol import Area, Pic, clock, env, num, profiles, strings
from rt.runtime.cobol.move import set_text

VECTORS = Path(__file__).resolve().parent / "vectors"
STRS = json.loads((VECTORS / "strings.json").read_text())
CLOCKS = json.loads((VECTORS / "clock.json").read_text())
DISPLAYS = json.loads((VECTORS / "display.json").read_text())


@pytest.mark.parametrize("v", STRS, ids=[f"strings#{i}" for i in range(len(STRS))])
def test_strings(v):
    op = v["op"]
    if op == "string":
        into = Area.text(v["init"])
        parts = [strings.Part(t, None if d == "size" else d) for t, d in v["parts"]]
        r = strings.string(into, v["pointer"], *parts)
        assert (into.string(), r.pointer, r.overflow) == (v["result"], v["pointer_after"], v["overflow"])
    elif op == "unstring":
        targets = [Area.text("." * w) for w in v["targets"]]
        r = strings.unstring(Area.text(v["source"]), v["pointer"], [strings.Delim(d, a) for d, a in v["delims"]],
                             *[strings.Target(t) for t in targets])
        delims = []
        for d in r.delimiters:
            a = Area.text("...")
            if d is not None:
                set_text(a, d)
            delims.append(a.string())
        counts = [0 if d is None else c for d, c in zip(r.delimiters, r.counts)]
        assert [t.string() for t in targets] == v["results"]
        assert delims == v["delimiters"] and counts == v["counts"]
        assert (r.pointer, r.tally, r.overflow) == (v["pointer_after"], v["tally"], v["overflow"])
    elif op == "tally":
        assert strings.tally(Area.text(v["text"]), v["mode"], v["what"], v["before"], v["after"]) == v["count"]
    elif op == "replace":
        a = Area.text(v["text"])
        strings.replace(a, v["mode"], v["what"], v["by"], v["before"], v["after"])
        assert a.string() == v["result"]
    else:
        a = Area.text(v["text"])
        strings.convert(a, v["from"], v["to"], v["before"], v["after"])
        assert a.string() == v["result"]


@pytest.mark.parametrize("v", CLOCKS, ids=[c["clock"] for c in CLOCKS])
def test_clock(v):
    env.clear()
    env.override({"RUNTIME_CLOCK": v["clock"]})
    try:
        got = {"current_date": clock.current_date(), "date": clock.date(), "date8": clock.date8(), "day": clock.day(),
               "day8": clock.day8(), "time": clock.time(), "day_of_week": clock.day_of_week()}
        assert got == {k: v[k] for k in got}
    finally:
        env.clear()


# display.json was generated as the oracle compiles, on a little-endian host (COMP-5 little-endian)
ORACLE_NUMBERS = {"sign": "ebcdic", "trunc": "bin", "comp5": "little", "binary_size": "ibm"}


@pytest.mark.parametrize("v", DISPLAYS, ids=[f"display#{i}" for i in range(len(DISPLAYS))])
def test_display(v):
    p, a = Pic.of(v["pic"]), Area.wrap(bytes.fromhex(v["hex"]))
    with profiles.use({**profiles.builtin("zos"), "numbers": ORACLE_NUMBERS}):
        assert (num.display(a, p) if p.is_numeric else a.string()) == v["text"]
