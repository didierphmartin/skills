"""Schema 0.4: version accepted, platform calls are not blockers, a call's full text is given."""
import copy

from helpers import COBOL
import core_common as common
from core_obligations import obligations

R = "prog:INTCALC#2000-ADD-INTEREST"


def test_04_accepted_without_warning():
    assert common.check_version("0.4") == []
    assert common.check_version("0.5")


def _with_call(call, platform=None):
    m = common.load_model(COBOL)
    m.units = copy.deepcopy(m.units)
    for r in m.units["prog:INTCALC"]["routines"]:
        if r["id"] == R:
            r["calls"] = list(r.get("calls") or []) + [call]
    if platform is not None:
        m.model = dict(m.model, platform=platform)
    return m, {o["id"]: o for o in obligations(m, m.items["item:cobol-interest:2"], {})}


CEE = {"target": "platform:CEE3ABD", "dispatch": "static", "candidates": ["platform:CEE3ABD"], "platform": True,
       "expr": "CALL 'CEE3ABD' USING ABCODE, TIMING", "line": 158,
       "signature": {"params": [], "returns": {"t": "void"}, "text": "CALL 'CEE3ABD' USING ABCODE, TIMING"}}


def test_platform_call_is_reported_not_a_blocker_or_dispatch():
    _, o = _with_call(CEE, [{"name": "CEE3ABD", "kind": "routine", "behaviour": "ends the run with an abend code"}])
    ob = o[f"platform-call:{R}:158"]
    assert "CEE3ABD" in ob["text"] and "ends the run with an abend code" in ob["text"]
    assert "reported" in ob["text"] and "CALL 'CEE3ABD' USING ABCODE, TIMING" in ob["text"]
    assert not ob["test_required"]
    assert not any(k.startswith(("blocker-call:", "dispatch:")) and "CEE3ABD" in o[k]["text"] for k in o)


def test_dynamic_platform_call_names_its_candidate():
    call = {"target": None, "dispatch": "dynamic", "candidates": ["platform:DSNTIAC"], "platform": True,
            "expr": "CALL LIT-DSNTIAC USING DFHEIBLK, SQLCA, WS-X", "line": 77,
            "signature": {"params": [{"name": "WS-X"}], "text": "CALL LIT-DSNTIAC USING DFHEIBLK, SQLCA, WS-X"}}
    _, o = _with_call(call)
    ob = o[f"platform-call:{R}:77"]
    assert "DSNTIAC" in ob["text"] and "DFHEIBLK, SQLCA, WS-X" in ob["text"]
    assert f"dispatch:{R}:77" not in o


def test_blocker_call_gives_the_whole_call_text():
    m = common.load_model(COBOL)
    o = {x["id"]: x for x in obligations(m, m.items["item:cobol-interest:2"], {})}
    assert "CALL 'AUDITLOG' USING ACCT-ID WS-INTEREST" in o[f"blocker-call:{R}:prog:AUDITLOG"]["text"]
