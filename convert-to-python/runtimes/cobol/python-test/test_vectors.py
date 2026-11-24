"""Replays the shared vectors (vectors/*.json, checked against GnuCOBOL by tools/verify_vectors.py). The P1b files
were generated as the oracle compiles (-std=ibm -fsign=EBCDIC, binary-truncate no: TRUNC(BIN); COMP-5 little-endian,
the host's) and replay under that number storage; a numbers.json vector replays under its own `numbers`. A vector
listed in divergences.json replays with the runtime's (IBM's) result instead of the oracle's."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from rt.runtime.cobol import Area, Pic, fit, get, move, set_value
from rt.runtime.cobol import edited, profiles

VECTORS = Path(__file__).resolve().parent / "vectors"
ITEMS = ("zoned", "packed", "binary", "edited", "arith", "move")
CASES = [(f, i, v) for f in (*ITEMS, "numbers") for i, v in enumerate(json.loads((VECTORS / f"{f}.json").read_text()))]
# the vectors whose size error the runtime decides as IBM does, not as the oracle (divergences.json: R24)
DIVERGENT = {(d["file"], d["index"]): d for d in
             json.loads((Path(__file__).resolve().parent / "divergences.json").read_text())["vectors"]}
# the oracle's number storage when the P1b files were generated (GnuCOBOL -std=ibm on a little-endian host)
ORACLE = {"sign": "ebcdic", "trunc": "bin", "comp5": "little", "binary_size": "ibm"}


def profile(v) -> dict:
    return {**profiles.builtin("zos"), "numbers": v.get("numbers", ORACLE)}


@pytest.mark.parametrize("name,i,v", CASES, ids=[f"{n}#{i}" for n, i, _ in CASES])
def test_vector(name, i, v):
    with profiles.use(profile(v)):
        replay({**v, **{k: d[k] for d in [DIVERGENT.get((name, i), {})] for k in ("size_error",) if k in d}})


def replay(v):
    op = v["op"]
    if op == "set":
        p = Pic.of(v["pic"])
        a = Area.of(p.length)
        set_value(a, p, Decimal(v["value"]))
        assert a.bytes().hex().upper() == v["hex"]
    elif op == "get":
        assert get(Area.wrap(bytes.fromhex(v["hex"])), Pic.of(v["pic"])) == Decimal(v["value"])
    elif op == "format":
        assert edited.format_edited(Pic.of(v["pic"]), Decimal(v["value"])) == v["text"]
    elif op == "store":
        r = fit(Decimal(v["value"]), Pic.of(v["pic"]), v["rounded"])
        assert (r.value, r.size_error) == (Decimal(v["result"]), v["size_error"])
    elif op == "move":
        sp, dp = Pic.of(v["from_pic"]), Pic.of(v["to_pic"])
        dst = Area.of(dp.length)
        move(Area.wrap(bytes.fromhex(v["from_hex"])), sp, dst, dp)
        assert dst.bytes().hex().upper() == v["hex"]
    else:
        raise AssertionError(op)
