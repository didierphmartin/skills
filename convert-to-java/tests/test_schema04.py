"""Schema 0.4: version accepted, platform calls are not blockers, a call's full text is given."""
import copy

from helpers import COBOL
import core_common as common
from core_obligations import obligations

R = "prog:INTCALC#2000-ADD-INTEREST"


def test_04_accepted_without_warning():
    assert common.check_version("0.4") == []
    assert common.check_version("0.6") == [] and common.check_version("0.7") == []
    assert common.check_version("0.8")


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


# ---- Task 2: routine parts, ALTER, origin, directives, output room

from core_next import item_notes


def _model_with(unit_edit=None, item_edit=None, model_edit=None):
    m = common.load_model(COBOL)
    m.units = copy.deepcopy(m.units)
    m.items = copy.deepcopy(m.items)
    if unit_edit:
        unit_edit(m.units["prog:INTCALC"])
    it = m.items["item:cobol-interest:2"]
    if item_edit:
        item_edit(it)
    if model_edit:
        m.model = dict(m.model, **model_edit)
    return m, it


def _routine(u, rid=R):
    return next(r for r in u["routines"] if r["id"] == rid)


def test_routine_part_obligation():
    m, it = _model_with(item_edit=lambda i: i.update(routine_part={"routine": R, "n": 2, "of": 3}))
    o = {x["id"]: x for x in obligations(m, it, {})}
    t = o[f"routine-part:{R}:2"]["text"]
    assert "piece 2 of 3" in t and "share" in t


def test_alter_obligation_names_targets_and_assignments():
    tgt_a, tgt_b = "prog:INTCALC#A", "prog:INTCALC#B"

    def edit(u):
        r = _routine(u)
        r["alterable"] = {"targets": [tgt_a, tgt_b]}
        r["statement_behavior"] = [{"line": 40, "statement": "ALTER", "kind": "alter", "paragraph": R, "to": tgt_b}]
    m, it = _model_with(unit_edit=edit)
    o = {x["id"]: x for x in obligations(m, it, {})}
    t = o[f"alter:{R}"]["text"]
    assert "A" in t and "B" in t and "variable" in t and "line 40" in t
    assert o[f"alter:{R}"]["test_required"]


def test_origin_routine_is_converted_into_the_program():
    m, it = _model_with(unit_edit=lambda u: _routine(u).update(origin={"file": "cpy/X.cpy", "lines": [3, 9]}))
    o = {x["id"]: x for x in obligations(m, it, {})}
    t = o[f"origin:{R}"]["text"]
    assert "cpy/X.cpy" in t and "never as a shared class" in t and not o[f"origin:{R}"]["test_required"]


def test_notes_carry_directives_only_when_present():
    m, it = _model_with()
    assert "directives" not in item_notes(m, it)
    m, it = _model_with(unit_edit=lambda u: u.update(dialect="ibm", directives=[{"text": "PROCESS TRUNC(BIN)", "line": 1}]))
    assert item_notes(m, it)["directives"] == {"dialect": "ibm", "directives": [{"text": "PROCESS TRUNC(BIN)", "line": 1}]}


def test_notes_give_output_room_for_a_size_flag():
    m, it = _model_with()
    assert "output_room" not in item_notes(m, it)
    m, it = _model_with(item_edit=lambda i: i.update(unresolved=[{"type": "size", "expr": "x", "reason": "over the budget"}]),
                        model_edit={"part_source_tokens": 10000})
    assert item_notes(m, it)["output_room"] == 10000


def test_notes_carry_the_routine_part():
    m, it = _model_with(item_edit=lambda i: i.update(routine_part={"routine": R, "n": 1, "of": 2}))
    assert item_notes(m, it)["routine_part"] == {"routine": R, "n": 1, "of": 2}


# ---- Task 5: platform calls and constants the runtime implements are called, not reported

import target_lang


def _platform_obls(call=None, reads=None, T=target_lang):
    m = common.load_model(COBOL)
    m.units = copy.deepcopy(m.units)
    m.model = dict(m.model, languages=["cobol"])
    for r in m.units["prog:INTCALC"]["routines"]:
        if r["id"] == R:
            if call:
                r["calls"] = list(r.get("calls") or []) + [call]
            if reads:
                r["reads"] = list(r.get("reads") or []) + reads
    return {o["id"]: o for o in obligations(m, m.items["item:cobol-interest:2"], {}, None, T)}


def test_runtime_lists_what_it_implements():
    rp = common.runtime_platform(target_lang, ["cobol"])
    assert "CEE3ABD" in rp["routines"] and "DFHENTER" in rp["constants"]["DFHAID"]
    assert common.runtime_platform(target_lang, ["fortran"]) == {"routines": set(), "constants": {}, "stores": set(), "provided": set()}
    assert "file" in rp["stores"]


def test_implemented_platform_call_is_called_not_reported():
    t = _platform_obls(CEE)[f"platform-call:{R}:158"]["text"]
    assert "call the runtime's CEE3ABD" in t and "reported" not in t


def test_unimplemented_platform_call_is_still_reported():
    call = dict(CEE, target="platform:CEEGMT", candidates=["platform:CEEGMT"], expr="CALL 'CEEGMT'",
                signature={"text": "CALL 'CEEGMT'"})
    assert "reported" in _platform_obls(call)[f"platform-call:{R}:158"]["text"]


def test_platform_constants_read_by_a_routine():
    o = _platform_obls(reads=["platform:DFHAID#DFHENTER", "platform:DFHBMSCA#DFHBMDET"])
    t = o[f"platform-read:{R}"]["text"]
    assert "DFHAID#DFHENTER" in t and "runtime" in t
    assert "DFHBMSCA#DFHBMDET" in t and "report" in t
