"""Platform commands of a request-run program (export 0.6): one exact-call obligation per command on the runtime's
collaborator, the request entry `run`, platform values as runtime constants, and place checking the calls.

The fixture (tests/fixtures/cics) is codemap-java's export of src/COACT00C.cbl (HANDLE ABEND, XCTL, RETURN TRANSID,
SEND MAP, RECEIVE MAP, READ with RESP, ABEND; the ACTMAP map and the CA00 transaction)."""
import copy
import importlib
import json
import sys

import pytest

from helpers import COBOL2, FIXTURES, run
import core_common as common
import target_lang as T
from core_obligations import obligations

CICS = FIXTURES / "cics" / "export"
UNIT = "prog:COACT00C"
ITEM = "item:prog:COACT00C"
READ_ID = f"cics:{UNIT}#3000-READ-ACCOUNT:54"
READ_CALL = ("self.cics.read(self.acctdat, into=self.ws.acct_record.area(), ridfld=self.ws.ws_acct_id_area(), "
             "resp=self.ws.ws_resp_cd_area(), resp2=self.ws.ws_reas_cd_area())")


def model():
    return common.load_model(CICS)


def obls(m=None, start="none", t=T):
    m = m or model()
    return {o["id"]: o for o in obligations(m, m.items[ITEM], {}, start, t)}


def routine(m, name):
    return next(r for r in m.units[UNIT]["routines"] if r["name"] == name)


def test_cics_obligation_per_command():
    o = obls()
    assert sorted(k for k in o if k.startswith("cics:")) == sorted([
        f"cics:{UNIT}#0000-MAIN:18", f"cics:{UNIT}#0000-MAIN:26", f"cics:{UNIT}#0000-MAIN:34",
        f"cics:{UNIT}#1000-SEND-SCREEN:39", f"cics:{UNIT}#2000-RECEIVE-SCREEN:46", READ_ID,
        f"cics:{UNIT}#9999-ABEND:74"])
    assert not any(x["test_required"] for k, x in o.items() if k.startswith("cics"))
    calls = {k: x["call"] for k, x in o.items() if k.startswith("cics:")}
    assert calls[f"cics:{UNIT}#0000-MAIN:18"] == "self.cics.handle_abend(self.abend)"
    assert calls[f"cics:{UNIT}#0000-MAIN:26"] == 'self.cics.xctl("COMEN01C", commarea=self.ws.ws_commarea_area())'
    assert calls[f"cics:{UNIT}#0000-MAIN:34"] == \
        'self.cics.return_(transid="CA00", commarea=self.ws.ws_commarea_area(), length=20)'
    assert calls[f"cics:{UNIT}#1000-SEND-SCREEN:39"] == \
        'self.cics.send_map("ACTA", "ACTMAP", from_=self.ws.actao.area(), erase=True, cursor=True)'
    assert calls[f"cics:{UNIT}#2000-RECEIVE-SCREEN:46"] == ('self.cics.receive_map("ACTA", "ACTMAP", '
        'into=self.ws.actai.area(), resp=self.ws.ws_resp_cd_area(), resp2=self.ws.ws_reas_cd_area())')
    assert calls[f"cics:{UNIT}#9999-ABEND:74"] == 'self.cics.abend("9999")'


def test_rendered_read_call():
    o = obls()[READ_ID]
    assert o["call"] == READ_CALL               # LENGTH OF and KEYLENGTH OF: the runtime takes them from the areas
    assert o["text"] == f"3000-READ-ACCOUNT line 54 (READ): write exactly: `{READ_CALL}`"


def test_receive_map_without_into_gets_the_default_symbolic_map():
    """RECEIVE MAP with no INTO: CICS writes the data into the map's symbolic input record (the map name with I,
    COSGN00C in CardDemo); the call names that item, as INTO(ACTAI) would."""
    m = model()
    cmd = next(c for c in routine(m, "2000-RECEIVE-SCREEN")["commands"] if c["command"] == "RECEIVE MAP")
    del cmd["options"]["INTO"]
    o = obls(m)[f"cics:{UNIT}#2000-RECEIVE-SCREEN:46"]
    assert o["call"] == ('self.cics.receive_map("ACTA", "ACTMAP", into=self.ws.actai.area(), '
                         'resp=self.ws.ws_resp_cd_area(), resp2=self.ws.ws_reas_cd_area())')


def test_receive_map_without_into_and_no_symbolic_map_falls_back():
    m = model()
    cmd = next(c for c in routine(m, "2000-RECEIVE-SCREEN")["commands"] if c["command"] == "RECEIVE MAP")
    del cmd["options"]["INTO"]
    m.units[UNIT]["fields"] = [f for f in m.units[UNIT]["fields"] if f["name"] != "ACTAI"]
    o = obls(m)[f"cics:{UNIT}#2000-RECEIVE-SCREEN:46"]
    assert "call" not in o and "from its source text" in o["text"]


def test_unresolved_operand_obligation_text():
    m = model()
    cmd = routine(m, "3000-READ-ACCOUNT")["commands"][0]
    cmd["options"]["RIDFLD"] = {"unresolved": True, "text": "WS-KEY(WS-I)"}
    o = obls(m)[READ_ID]
    assert "call" not in o
    assert "write this command from its source text `EXEC CICS READ DATASET ('ACCTDAT')" in o["text"]
    assert "onto `Cics` (API.md) and say in `how` what you wrote" in o["text"]


@pytest.mark.parametrize("option,operand", [("LENGTH", {"field": f"{UNIT}#WS-RESP-CD"}),   # a length in an item
                                            ("GENERIC", True)])                             # no such parameter
def test_option_without_a_runtime_parameter_falls_back(option, operand):
    m = model()
    routine(m, "3000-READ-ACCOUNT")["commands"][0]["options"][option] = operand
    assert "call" not in obls(m)[READ_ID]


def test_unsupported_command_is_reported():
    m = model()
    cmd = routine(m, "3000-READ-ACCOUNT")["commands"][0]
    cmd.update(supported=False, unsupported=["GENERIC"])
    o = obls(m)[READ_ID]
    assert "`reported`" in o["text"] and "never translate it by guess" in o["text"]
    assert o["must_report"] is True             # place refuses it answered as written
    # where it stands: the runtime's refusal, an exact call place checks (the reason: the options the model refuses)
    assert o["call"] == ('self.cics.refuse("' + cmd["text"] + '", 54, '
                         '"not supported under the platform profile: GENERIC", program="COACT00C")')
    assert ", 54, " in o["call"] and '"not supported under the platform profile: GENERIC"' in o["call"]
    assert f"write exactly: `{o['call']}`" in o["text"]


def test_command_the_runtime_does_not_provide_is_reported():
    """A command the model supports (tier 1 for the profile) whose form the runtime's commands table has no method
    for (a family not built yet, e.g. ENQ) is a blocker the answer must report, never a command to write by hand."""
    m = model()
    cmd = routine(m, "3000-READ-ACCOUNT")["commands"][0]
    cmd.update(command="ENQ", text="EXEC CICS ENQ RESOURCE(WS-ACCT-ID) END-EXEC", target=None,
               options={"RESOURCE": {"field": f"{UNIT}#WS-ACCT-ID"}})
    o = obls(m)[READ_ID]
    assert o["must_report"] is True
    assert o["call"] == ('self.cics.refuse("EXEC CICS ENQ RESOURCE(WS-ACCT-ID) END-EXEC", 54, '
                         '"ENQ is not provided by the runtime yet (its family is not built)", program="COACT00C")')
    assert "ENQ" in o["text"] and "not provided" in o["text"] and "`reported`" in o["text"]
    assert "write this command from its source text" not in o["text"]
    assert T.cics_not_provided({"command": "READ"}) is None


def _link(m, target="prog:SUB", program=None, **cmd):
    main = routine(m, "0000-MAIN")
    main["commands"].append({"command": "LINK", "line": 23, "text": "EXEC CICS LINK PROGRAM('SUB') END-EXEC",
                             "options": {"PROGRAM": program or {"literal": "SUB"}}, "target": target,
                             "supported": True, "evidence": [], **cmd})
    if target:
        main["calls"].append({"target": target, "dispatch": "static", "candidates": [target], "how": "parsed",
                              "expr": "EXEC CICS LINK PROGRAM('SUB')", "line": 23, "evidence": []})
    return f"cics:{UNIT}#0000-MAIN:23"


def test_a_link_to_a_program_not_translated_is_reported():
    """I2: a LINK the target cannot write as its exact call is a blocker the answer reports, refused where it stands
    (it was dropped: no obligation, so the translator wrote a plain call). The callee prog:SUB is not in the model:
    the runtime runs a LINK only through the callee's factory."""
    m = model()
    oid = _link(m)
    o = obls(m)[oid]
    assert o["must_report"] is True
    why = "LINK to a program not translated (prog:SUB: the model holds no such program): not supported"
    assert o["call"] == f'self.cics.refuse("EXEC CICS LINK PROGRAM(\'SUB\') END-EXEC", 23, "{why}", program="COACT00C")'
    assert why in o["text"]


def test_a_link_to_a_program_not_named_by_a_literal_is_reported():
    m = model()
    oid = _link(m, target=None, program={"field": f"{UNIT}#WS-MESSAGE"})
    o = obls(m)[oid]
    assert o["must_report"] is True
    assert "LINK to a program not named by a literal: dispatch by name not built" in o["call"]


def test_an_unsupported_link_is_reported():
    """A LINK the model does not support (CHANNEL: the channels reason in order.json) is reported with that reason,
    never dropped."""
    m = model()
    m.order.setdefault("blockers", []).append({"unit": UNIT, "reason": "channels: not verified", "commands":
                                               ["LINK CHANNEL"], "evidence": []})
    oid = _link(m, supported=False, unsupported=["CHANNEL"])
    routine(m, "0000-MAIN")["commands"][-1]["options"]["CHANNEL"] = {"literal": "CH1"}
    o = obls(m)[oid]
    assert o["must_report"] is True and "channels: not verified" in o["call"]


def test_unsupported_reason_matches_the_form_with_its_options():
    """M2: order.json's row names the form with the options its reason blocks (READQ TS SET): a command of that form
    whose unsupported options include them gets that reason, not the generic one."""
    from core_obligations import unsupported_reason
    m = model()
    m.order["blockers"] = [{"unit": UNIT, "reason": "pointer storage", "commands": ["READQ TS SET"]},
                           {"unit": UNIT, "reason": "channels: x", "commands": ["RETURN CHANNEL"]}]
    unit = m.units[UNIT]
    assert unsupported_reason(m, unit, {"command": "READQ TS", "unsupported": ["SET"]}) == "pointer storage"
    assert unsupported_reason(m, unit, {"command": "RETURN", "unsupported": ["CHANNEL"]}) == "channels: x"
    assert unsupported_reason(m, unit, {"command": "READQ TS", "unsupported": ["SYSID"]}) == \
        "not supported under the platform profile: SYSID"
    m.order["blockers"] = [{"unit": UNIT, "reason": "a", "commands": ["READ SET"]},
                           {"unit": UNIT, "reason": "b", "commands": ["READ GENERIC"]}]
    assert unsupported_reason(m, unit, {"command": "READ", "unsupported": ["SET", "GENERIC"]}) == "a; b"


def test_resp_into_a_native_binary_item_off_its_byte_order_is_reported():
    """R36: RESP/RESP2 are written big-endian (a COMP fullword); an item declared COMP-5 under a profile whose comp5
    is little would get swapped bytes: the command is reported; under comp5 big it is the exact call."""
    m = model()
    for f in m.units[UNIT]["fields"]:
        if f["name"] == "WS-RESP-CD":
            f["type"]["source_type"] = "PIC S9(9) COMP-5"
    prof = {"name": "x", "source": "file", "encoding": "latin-1", "collation": None, "cics": "txseries",
            "definitions": "txseries", "dialect": "mf", "files": "sfs", "locale": "C", "arith": "compat",
            "numbers": {"sign": "ascii-mf", "trunc": "std", "comp5": "little", "binary_size": "ibm"}}
    m.model["platform_profile"] = prof
    o = obls(m)[READ_ID]
    assert o["must_report"] is True
    assert "RESP into a native binary item (PIC S9(9) COMP-5) under numbers.comp5 little" in o["call"]
    prof["numbers"]["comp5"] = "big"
    assert obls(m)[READ_ID]["call"] == READ_CALL


def test_cics_entry_replaces_entry():
    o = obls(start="cli")
    assert f"entry:{UNIT}" not in o
    e = o[f"cics-entry:{UNIT}"]
    assert e["signature"] == "def run(self) -> None:" and not e["test_required"]
    for words in ("write `def run(self) -> None:`", "`self.cics` is the `Cics` collaborator",
                  "DFHCOMMAREA is `self.cics.commarea`", "DFHEIBLK is `self.cics.eib`", "nothing after XCTL/RETURN runs"):
        assert words in e["text"]
    assert f"cics-entry:{UNIT}" in obls(start="none")      # a request entry is needed whatever --start says


def test_entry_unchanged_for_other_units():
    m = common.load_model(COBOL2)
    for iid, item in m.items.items():
        ids = [o["id"] for o in obligations(m, item, {}, "cli", T)]
        assert not any(i.startswith(("cics", "command")) for i in ids)
    every = [o["id"] for iid, item in m.items.items() for o in obligations(m, item, {}, "cli", T)]
    assert any(i.startswith("entry:") for i in every)


def test_skeleton_takes_cics():
    m = model()
    ctx = T.make_ctx("pkg", m)
    sk = T.skeleton(m, m.units[UNIT], ctx, {})
    assert sk["constructor"].startswith("def __init__(self, cics: Cics, acctdat: KeyedStore")
    assert sk["collaborators"][0] == {"name": "cics", "type": "Cics", "platform": "cobol"}
    assert "from pkg.runtime.cobol.cics import Cics" in sk["imports"]
    assert not any((c.get("store") or "").startswith("screen:") for c in sk["collaborators"])
    assert "binding:screen:ACTMAP.ACTA" not in obls()          # the screen is the collaborator's, not a store


def test_names_reach_items_of_record_types():
    m = model()
    names = T.cics_names(m, m.units[UNIT])
    assert names("cpy:ACTMAP#ACCTIDI", "area") == "self.ws.actai.acctidi_area()"
    assert names("cpy:ACTMAP#ACCTIDI", "value") == "self.ws.actai.acctidi"
    assert names(f"{UNIT}#DFHCOMMAREA", "area") == "self.cics.commarea"
    assert names("file:ACCTDAT") == "self.acctdat"
    assert names(f"{UNIT}#9999-ABEND", "label") == "self.abend"
    assert names(f"{UNIT}#NO-SUCH", "area") is None


def test_platform_values_in_the_bundle(tmp_path):
    repo = tmp_path / "repo"
    run("plan.py", "--model", CICS, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
    pv = {v["name"]: v for v in b["platform_values"]["values"]}
    assert pv["DFHRESP(NOTFND)"]["write"] == 'dfh.RESP["NOTFND"]' and pv["DFHRESP(NOTFND)"]["lines"] == [66]
    assert pv["DFHPF3"]["write"] == "dfh.PF3" and pv["DFHBMPRF"]["write"] == "dfh.BMPRF"
    assert "never the number" in b["platform_values"]["note"]
    assert T.cics_value({"name": "DFHVALUE(UPDATE)", "value": 3}) is None       # no constant: reported
    assert T.cics_value({"name": "DFHBMDET", "value": None}) is None


def test_platform_json_lists_the_runtime_constants():
    """runtimes/cobol/platform.json (the converter's view, shared with the Java converter) lists exactly the
    constants the runtime's platform.py holds."""
    src =(T.RUNTIMES / "cobol" / "python" / "platform.py").read_text()
    have = common.runtime_platform_at(T.RUNTIMES, ["cobol"])["constants"]
    for book, var in (("DFHAID", "_AID"), ("DFHBMSCA", "_BMS")):
        start = src.index(f"{var} = {{")
        table = eval(src[start + len(var) + 3:src.index("}", start) + 1])
        assert set(table) == have[book], book


# --------------------------------------------------------------------------- place

MEMBERS = '''
def run(self) -> None:
    self.main()


def main(self) -> None:
    self.cics.handle_abend(self.abend)
    if EIB["EIBCALEN"].int_value(self.cics.eib) == 0:
        self.send_screen()
    else:
        self.ws.ws_commarea_area().move_from(self.cics.commarea)
        if EIB["EIBAID"].text(self.cics.eib) == dfh.PF3:
            self.cics.xctl("COMEN01C", commarea=self.ws.ws_commarea_area())
        self.receive_screen()
        self.read_account()
        self.send_screen()
    self.cics.return_(transid="CA00", commarea=self.ws.ws_commarea_area(), length=20)


def send_screen(self) -> None:
    self.cics.send_map("ACTA", "ACTMAP", from_=self.ws.actao.area(), erase=True, cursor=True)


def receive_screen(self) -> None:
    self.cics.receive_map("ACTA", "ACTMAP", into=self.ws.actai.area(), resp=self.ws.ws_resp_cd_area(), resp2=self.ws.ws_reas_cd_area())
    self.ws.ws_acct_id = self.ws.actai.acctidi


def read_account(self) -> None:
    @READ@
    if self.ws.ws_resp_cd == dfh.RESP["NORMAL"]:
        self.ws.actao.stato = self.ws.acct_record.acct_status
    elif self.ws.ws_resp_cd == dfh.RESP["NOTFND"]:
        self.ws.ws_message = "Account not found"
        self.ws.actai.filler_2.acctida = dfh.BMPRF
    else:
        self.ws.ws_message = "Unable to read the account"
    self.ws.actao.errmsgo = self.ws.ws_message


def abend(self) -> None:
    self.cics.abend("9999")
'''

REFORMATTED = '''self.cics.read(
        self.acctdat,
        into=self.ws.acct_record.area(),
        ridfld=self.ws.ws_acct_id_area(),
        resp=self.ws.ws_resp_cd_area(),
        resp2=self.ws.ws_reas_cd_area(),
    )'''


def answer(repo, bundle, read_text):
    pkg = common.load_state(repo)[0]["package"]
    rt = f"{pkg}.runtime.cobol"
    a = bundle["answer_template"]
    a["members"] = MEMBERS.replace("@READ@", read_text)
    a["imports"] = [f"from {rt} import dfh", f"from {rt}.cics import EIB"]
    covers = "".join(f"# covers: {o['id']}\n" for o in bundle["obligations"] if o["test_required"])
    a["tests"] = [{"path": "tests/app/test_coact00c.py", "text": covers + "def test_placeholder():\n    pass\n"}]
    assert "equivalence" not in a and "bindings" not in a      # request cases run through the handlers
    a["obligations"] = [{"id": o["id"], "how": "as the source", "where": "its method"} for o in bundle["obligations"]]
    a["signatures"] = ["def run(self) -> None:"]
    return a


def place_with(tmp_path, read_text):
    repo = tmp_path / "repo"
    run("plan.py", "--model", CICS, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
    f = tmp_path / "answer.json"
    f.write_text(json.dumps(answer(repo, b, read_text)))
    return repo, run("place.py", "--repo", repo, "-i", f, "--mode", "workflow")


def test_place_refuses_missing_call(tmp_path):
    changed = READ_CALL.replace(", resp2=self.ws.ws_reas_cd_area()", "")
    _, p = place_with(tmp_path, changed)
    assert p.returncode == 1, p.stdout
    assert f"obligations: {READ_ID} call missing or changed" in p.stdout
    assert p.stdout.count("call missing or changed") == 1


def test_place_accepts_reformatted_call(tmp_path):
    repo, p = place_with(tmp_path, REFORMATTED)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "compile=ok" in p.stdout


def test_placed_program_runs_as_a_task(tmp_path):
    """The rendered calls name real storage: the placed program runs on the runtime's Cics (first entry: the map is
    sent and the task returns to CA00; PF3: XCTL to COMEN01C; ENTER with an unknown account: the message)."""
    repo, p = place_with(tmp_path, READ_CALL)
    assert p.returncode == 0, p.stdout + p.stderr
    pkg = common.load_state(repo)[0]["package"]
    sys.path.insert(0, str(repo / "src"))
    try:
        cics = importlib.import_module(f"{pkg}.runtime.cobol.cics")
        prog = importlib.import_module(f"{pkg}.app.coact00c").Coact00c
        store = importlib.import_module(f"{pkg}.support.keyed_store").InMemoryKeyedStore()
        fields = (cics.MapField("ACCTID", 12, 14, 15, 11, 15, None), cics.MapField("STAT", 26, 28, 29, 1, 29, None),
                  cics.MapField("ERRMSG", 30, 32, 33, 40, 33, None))
        layouts = {("ACTA", "ACTMAP"): cics.MapLayout("ACTA", "ACTMAP", 73, 73, fields)}

        def task(commarea, aid, map_input):
            c = cics.Cics(commarea=commarea, aid=aid, map_input=map_input, transid="CA00", layouts=layouts)
            return cics.run_task(lambda x: prog(x, store), c)
        first = task(b"", "ENTER", {})
        assert first.screen == "ACTMAP.ACTA" and first.next == {"transid": "CA00"} and first.abend is None
        assert task(b"x" * 20, "PF3", {}).next == {"program": "COMEN01C"}
        missing = task(b"x" * 20, "ENTER", {"ACCTID": "00000000001"})
        assert missing.map_output["ERRMSG"].rstrip() == "Account not found"
    finally:
        sys.path.remove(str(repo / "src"))
        for k in [k for k in sys.modules if k == pkg or k.startswith(pkg + ".")]:
            del sys.modules[k]


def test_overlay_of_a_record_type_shares_the_bytes(tmp_path):
    # ACTAO REDEFINES ACTAI: the output map is a view over the input map's bytes, as the source declares
    repo = tmp_path / "repo"
    run("plan.py", "--model", CICS, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    pkg = common.load_state(repo)[0]["package"]
    src = (repo / "src" / pkg / "app" / "coact00c_storage.py").read_text()
    assert "return Actao(self._actai.area().slice(0, Actao.LENGTH))" in src


def test_a_platform_call_before_a_routine_with_commands_keeps_the_command_obligations():
    """A routine calling a platform routine (e.g. CEEDAYS) before another routine with commands: the platform call's
    names must not replace the unit's command names (next.py crashed: list indices must be integers)."""
    m = model()
    first = m.units[UNIT]["routines"][0]
    first["calls"].append({"target": "platform:CEEDAYS", "platform": True, "candidates": ["platform:CEEDAYS"],
                           "dispatch": "static", "how": "parsed", "line": 19, "evidence": []})
    assert f"cics:{UNIT}#9999-ABEND:74" in obls(m)
