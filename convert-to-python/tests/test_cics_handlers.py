"""Request programs end to end: the screen layouts and the handler entry finish generates, and the written request
cases (case.json `kind: cics`) run through that entry and compared by the runtime's oracle_case.

The project is the Task 9 fixture (tests/fixtures/cics: COACT00C on the ACTMAP map, transaction CA00) planned with
--cases, the hand translation of test_cics_obligations placed, then finished (its build runs the generated case
test). Also here: what a request-run unit no longer asks for, the schema minor the converter reads, the call
exemption of a command, and generated names that never rename a real item."""
import contextlib
import copy
import datetime as dt
import importlib
import inspect
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import FIXTURES, PROJECT_PY, run
import core_common as common
import pybytes
import target_lang as T
from core_obligations import obligations
from core_place import needs_equivalence
from test_cics_obligations import CICS, ITEM, MEMBERS, READ_CALL, UNIT, answer

PY = PROJECT_PY if Path(PROJECT_PY).exists() else sys.executable

ROW = {"ACCT-ID": "00000000001", "ACCT-BALANCE": "100.00", "ACCT-STATUS": "Y"}
STORE = {"key": "ACCT-ID", "before": [ROW], "after": [ROW]}


def case(name, aid, commarea="", map_input=None, expect=None, **more):
    c = {"kind": "cics", "origin": "written", "program": "COACT00C", "source": "COACT00C.cbl", "transid": "CA00",
         "request": {"commarea": commarea, "aid": aid, "map_input": map_input or {}},
         "clock": "2026-11-22T09:08:07", "stores": {"file:ACCTDAT": copy.deepcopy(STORE)},
         "expect": expect or {}, "notes": name}
    c.update(more)
    return c


CASES = {
    "first-entry": case("lines 17-22, 38-44, 34-37: EIBCALEN 0 sends the map", "ENTER", expect={
        "screen": "ACTMAP.ACTA", "next": {"transid": "CA00"}, "abend": None, "commarea": "00" * 20}),
    "found": case("lines 24-37, 45-65, 72: a known account shows its status", "ENTER", "41" * 20,
                  {"ACCTID": "00000000001"}, expect={
                      "screen": "ACTMAP.ACTA", "map_output": {"STAT": "Y", "ACCTID": "00000000001", "ERRMSG": None},
                      "next": {"transid": "CA00"}, "abend": None, "commarea": "41" * 20}),
    "not-found": case("lines 66-68, 72: an unknown account", "ENTER", "41" * 20, {"ACCTID": "00000000009"}, expect={
        "screen": "ACTMAP.ACTA", "map_output": {"ERRMSG": "Account not found"},
        "attributes": {"ACCTID": {"attr": "61"}}, "next": {"transid": "CA00"}}),
    "pf3": case("lines 24-28: PF3 transfers to COMEN01C with the commarea", "PF3", "41" * 20,
                expect={"screen": None, "next": {"program": "COMEN01C"}, "abend": None, "commarea": "41" * 20}),
}

SCREENLESS = {"schema_version": "0.6", "id": "screen:NOMAP.NOMA", "kind": "screen", "mapset": "NOMAP", "map": "NOMA",
              "symbolic": {"input": "cpy:NOMAP", "output": "cpy:NOMAP#NOMAO"}, "fields": []}


def write_cases(root: Path, cases=CASES):
    for name, c in cases.items():
        d = root / "COACT00C" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=1))
    return root


AIX = {"name": "aix", "source": "file", "encoding": "latin-1", "collation": None, "cics": "txseries",
       "definitions": "txseries", "dialect": "mf", "files": "sfs",
       "numbers": {"sign": "ascii-mf", "trunc": "std", "comp5": "big", "binary_size": "mf"}, "locale": "C", "arith": "compat"}
# a 0.7 model: PAYMNT is a program definition naming COACT00C (its PathName), TWO names two indexed programs
DEFINITIONS = {"PAYMNT": {"unit": "prog:COACT00C", "evidence": []},
               "TWO": {"unit": None, "conflict": ["prog:COACT00C", "prog:COMEN01C"], "evidence": []}}


def build_project(tmp, model_more=None, cases=CASES):
    export = tmp / "export"
    shutil.copytree(CICS, export)
    (export / "screens" / "screen_NOMAP.NOMA.json").write_text(json.dumps(SCREENLESS))
    m = json.loads((export / "model.json").read_text())
    m["files"]["screens"]["screen:NOMAP.NOMA"] = "screens/screen_NOMAP.NOMA.json"
    m["transactions"]["CM00"] = "prog:COMEN01C"         # a program the model knows, not translated here
    for k, v in (model_more or {}).items():
        m[k] = v(m[k]) if callable(v) else v
    (export / "model.json").write_text(json.dumps(m))
    u = json.loads((export / "units" / "prog_COACT00C.json").read_text())
    ca = next(f for f in u["fields"] if f["name"] == "DFHCOMMAREA")
    ca["type"].update(length=200, source_type="PIC X(200)")           # declared longer than any commarea passed
    (export / "units" / "prog_COACT00C.json").write_text(json.dumps(u))
    cases = write_cases(tmp / "cases", cases)
    repo = tmp / "repo"
    run("plan.py", "--model", export, "--repo", repo, "--start", "cli", "--mode", "workflow", "--cases", cases, check=0)
    b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
    f = tmp / "answer.json"
    f.write_text(json.dumps(answer(repo, b, READ_CALL)))
    p = run("place.py", "--repo", repo, "-i", f, "--mode", "workflow")
    assert p.returncode == 0, p.stdout + p.stderr
    fin = run("finish.py", "--repo", repo, "--mode", "chat", "--no-git",
              env={**__import__("os").environ, "CONVERT_PYTHON": PY})
    pkg = common.load_state(repo)[0]["package"]
    return {"repo": repo, "pkg": pkg, "finish": fin, "cases": cases, "bundle": b, "tmp": tmp}


@contextlib.contextmanager
def importable(p):
    sys.path.insert(0, str(p["repo"] / "src"))
    try:
        yield p
    finally:
        sys.path.remove(str(p["repo"] / "src"))
        for k in [k for k in sys.modules if k == p["pkg"] or k.startswith(p["pkg"] + ".")]:
            del sys.modules[k]


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    with importable(build_project(tmp_path_factory.mktemp("handlers"))) as p:
        yield p


def mod(project, name):
    return importlib.import_module(f"{project['pkg']}.{name}")


# --------------------------------------------------------------------------- screen layouts, handlers


def test_layouts_from_screen_docs(project):
    lay = mod(project, "screen_layouts").LAYOUTS
    assert set(lay) == {("ACTA", "ACTMAP")}
    a = lay[("ACTA", "ACTMAP")]
    assert (a.map, a.mapset, a.input_record_length, a.output_record_length) == ("ACTA", "ACTMAP", 73, 73)
    f = {x.name: x for x in a.fields}
    assert list(f) == ["ACCTID", "STAT", "ERRMSG"]                 # the named fields, in screen order
    assert tuple(f["ACCTID"]) == ("ACCTID", 12, 14, 15, 11, 15, None)   # ACCTIDL, ACCTIDA, ACCTIDI, ACCTIDO
    assert (f["ERRMSG"].data_at, f["ERRMSG"].out_at, f["ERRMSG"].length) == (33, 33, 40)
    out = project["finish"].stdout
    assert "screen:NOMAP.NOMA" in out and "left out" in out, out


def test_handlers_registry(project):
    h = mod(project, "handlers")
    assert h.PROGRAMS == {"COACT00C": mod(project, "app.coact00c").Coact00c}
    params = inspect.signature(h.run).parameters
    assert list(params)[:7] == ["program", "commarea", "aid", "map_input", "stores", "transid", "clock"]
    assert params["transid"].default == "" and params["clock"].default is None
    assert params["encoding"].default is None and params["profile"].default is None     # PROFILE's
    ks = mod(project, "support.keyed_store")
    r = h.run("COACT00C", commarea=b"", aid="ENTER", map_input={}, stores={"file:ACCTDAT": ks.InMemoryKeyedStore()})
    assert r.screen == "ACTMAP.ACTA" and r.next == {"transid": "CA00"} and r.abend is None
    with pytest.raises(LookupError, match="file:ACCTDAT"):
        h.run("COACT00C", commarea=b"", aid="ENTER", map_input={}, stores={})
    with pytest.raises(LookupError, match="NOSUCH"):
        h.run("NOSUCH", commarea=b"", aid="ENTER", map_input={}, stores={})


def test_xctl_to_a_known_untranslated_program_transfers(project):
    h = mod(project, "handlers")
    assert h.KNOWN_PROGRAMS == frozenset({"COACT00C", "COMEN01C"}) and "COMEN01C" not in h.PROGRAMS
    ks = mod(project, "support.keyed_store")
    r = h.run("COACT00C", commarea=b"A" * 20, aid="PF3", map_input={}, stores={"file:ACCTDAT": ks.InMemoryKeyedStore()})
    assert r.next == {"program": "COMEN01C"} and r.abend is None and r.commarea == b"A" * 20


def test_xctl_to_an_unknown_program_is_pgmiderr(project):
    c = mod(project, "runtime.cobol.cics")
    task = c.Cics(commarea=b"", aid="ENTER", map_input={}, transid="CA00", layouts={},
                  programs=mod(project, "handlers").KNOWN_PROGRAMS)

    class Prog:
        def __init__(self, t):
            self.t = t

        def run(self):
            self.t.xctl("NOSUCH")
    assert c.run_task(Prog, task).abend == "AEI0"


def run_case(project, d):
    rt = mod(project, "runtime.cobol.oracle_case")
    h = mod(project, "handlers")
    ks = mod(project, "support.keyed_store")
    return rt, rt.run_cics(d, h.run, h.RECORDS, ks.InMemoryKeyedStore, profile=h.PROFILE)


def test_cics_case_pass(project):
    out = project["finish"].stdout
    assert "build: pytest passed" in out, out[-3000:]
    t = (project["repo"] / "tests" / "test_cics_cases.py").read_text()
    assert "oracle_case.run_cics" in t
    p = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_cics_cases.py"],
                       cwd=project["repo"], capture_output=True, text=True,
                       env={**__import__("os").environ, "ORACLE_CASES": str(project["cases"])})
    assert p.returncode == 0 and f"{len(CASES)} passed" in p.stdout, p.stdout[-3000:]
    for name in CASES:
        rt, r = run_case(project, project["cases"] / "COACT00C" / name)
        assert rt.compare_cics(project["cases"] / "COACT00C" / name, r) == [], name


def test_cics_case_reports_differences(project, tmp_path):
    c = copy.deepcopy(CASES["not-found"])
    c["expect"]["next"] = {"program": "COMEN01C"}
    c["expect"]["map_output"]["ERRMSG"] = "Account closed"
    c["stores"]["file:ACCTDAT"]["after"] = [dict(ROW, **{"ACCT-STATUS": "N"})]      # the program changes nothing
    d = write_cases(tmp_path, {"changed": c}) / "COACT00C" / "changed"
    rt, r = run_case(project, d)
    diffs = rt.compare_cics(d, r)
    assert len(diffs) == 3, diffs
    assert any(x.startswith("next: expected {'program': 'COMEN01C'}, got {'transid': 'CA00'}") for x in diffs), diffs
    assert any(x.startswith("map_output.ERRMSG: expected 'Account closed', got 'Account not found'") for x in diffs)
    assert any(x.startswith("file:ACCTDAT") and "ACCT-STATUS" in x and "'N'" in x for x in diffs), diffs


def test_cics_case_shape_is_checked(project, tmp_path):
    rt = mod(project, "runtime.cobol.oracle_case")
    bad = copy.deepcopy(CASES["found"])
    del bad["request"]["aid"]
    bad["expect"]["colour"] = {}
    bad["origin"] = "source"
    probs = rt.check_cics(bad)
    assert any("request.aid" in x for x in probs) and any("colour" in x for x in probs) \
        and any("origin" in x for x in probs), probs
    assert rt.check_cics(CASES["found"]) == []


def test_profile_from_the_case(project, tmp_path):
    # an ASCII platform: the attribute code of DFHBMPRF ("/") is its ASCII byte
    c = copy.deepcopy(CASES["not-found"])
    c["profile"] = {"encoding": "latin-1", "collation": None}
    c["expect"]["attributes"] = {"ACCTID": {"attr": "2F"}}
    d = write_cases(tmp_path, {"aix": c}) / "COACT00C" / "aix"
    rt, r = run_case(project, d)
    assert rt.compare_cics(d, r) == []


def test_batch_cases_unchanged(project, tmp_path):
    """The batch runner keeps its interface and its behaviour: a recorded case (files, rc, stdout) runs as before,
    and the batch case test is the one batch.py generates (no request case is run by it)."""
    rt = mod(project, "runtime.cobol.oracle_case")
    console = mod(project, "runtime.cobol.console")
    # profile: optional (keyword, default None), added so a case recorded under another TRUNC is refused
    assert list(inspect.signature(rt.run).parameters) == ["case_dir", "entry", "profile"]
    assert inspect.signature(rt.run).parameters["profile"].default is None
    assert list(inspect.signature(rt.compare).parameters) == ["case_dir", "r"]
    d = tmp_path / "PROG" / "hello"
    (d / "out").mkdir(parents=True)
    (d / "case.json").write_text(json.dumps({"parm": "WORLD", "files": []}))
    (d / "out" / "rc").write_text("4\n")
    (d / "out" / "stdout").write_bytes(b"HELLO WORLD\n")
    (d / "out" / "stderr").write_bytes(b"")

    def entry(parm):
        console.display(f"HELLO {parm}")
        return 4
    assert rt.compare(d, rt.run(d, entry)) == []
    (d / "out" / "rc").write_text("0\n")
    assert rt.compare(d, rt.run(d, entry)) == ["rc: expected 0, got 4"]
    assert "kind" not in T.ORACLE_TEST and "batch.PROGRAMS" in T.ORACLE_TEST
    assert not (project["repo"] / "tests" / "test_oracle_cases.py").exists()     # no batch program here


# --------------------------------------------------------------------------- what a request-run unit no longer asks


def test_request_unit_drops_what_the_runtime_does(project):
    m = common.load_model(CICS)
    ids = [o["id"] for o in obligations(m, m.items[ITEM], {}, "cli", T)]
    assert not any(i.startswith(("transaction:", "binding:")) for i in ids), ids
    sk = T.skeleton(m, m.units[UNIT], T.make_ctx("pkg", m), {})
    assert [c["name"] for c in sk["collaborators"]] == ["cics", "acctdat"]
    assert sk["notes"] == []
    assert not needs_equivalence(m, m.items[ITEM], m.units[UNIT], T)
    a = project["bundle"]["answer_template"]
    assert "equivalence" not in a and "bindings" not in a
    out = project["finish"].stdout
    assert "placed without" not in out and "no batch entry point" not in out, out


def test_schema_minor_known():
    assert common.KNOWN_MINOR == 7
    assert common.check_version("0.6") == [] and common.check_version("0.7") == []
    assert common.check_version("0.8")


# --------------------------------------------------------------------------- a command that is a call


def _with(m, command, line, call_target=None):
    main = next(r for r in m.units[UNIT]["routines"] if r["name"] == "0000-MAIN")
    main["commands"].append({**command, "line": line, "evidence": []})
    if call_target:
        main["calls"].append({"target": call_target, "dispatch": "static", "candidates": [call_target],
                              "how": "parsed", "expr": command["text"], "line": line, "evidence": []})
    return {o["id"] for o in obligations(m, m.items[ITEM], {}, "none", T)}


LINK = {"command": "LINK", "text": "EXEC CICS LINK PROGRAM('SUB') END-EXEC", "options": {"PROGRAM": {"literal": "SUB"}},
        "target": "prog:SUB", "supported": True}


def test_link_to_a_program_not_translated_is_reported():
    # I2: the callee prog:SUB is not in the model, so the runtime has no factory to LINK to: a blocker the answer
    # reports, refused where it stands (it was dropped, leaving the translator a plain call)
    m = common.load_model(CICS)
    assert f"cics:{UNIT}#0000-MAIN:23" in _with(m, LINK, 23, "prog:SUB")
    link = next(o for o in obligations(m, m.items[ITEM], {}, "none", T) if o["id"] == f"cics:{UNIT}#0000-MAIN:23")
    assert link["must_report"] is True and "LINK to a program not translated" in link["call"]


def test_a_command_at_the_line_of_another_call_is_kept():
    # line 22 holds PERFORM 1000-SEND-SCREEN: an XCTL written there is still a command, not that call
    xctl = {"command": "XCTL", "text": "EXEC CICS XCTL PROGRAM('COMEN01C') END-EXEC",
            "options": {"PROGRAM": {"literal": "COMEN01C"}}, "target": "prog:COMEN01C", "supported": True}
    assert f"cics:{UNIT}#0000-MAIN:22" in _with(common.load_model(CICS), xctl, 22)


def test_a_command_whose_call_targets_it_stays_that_call():
    xctl = {"command": "XCTL", "text": "EXEC CICS XCTL PROGRAM('SUB') END-EXEC",
            "options": {"PROGRAM": {"literal": "SUB"}}, "target": "prog:SUB", "supported": True}
    assert f"cics:{UNIT}#0000-MAIN:23" not in _with(common.load_model(CICS), xctl, 23, "prog:SUB")


# --------------------------------------------------------------------------- generated names


def test_area_accessor_never_renames_a_real_item():
    def text(name):
        return {"id": f"u#{name}", "name": name, "type": {"t": "text", "length": 4, "fixed": True,
                                                         "source_type": "PIC X(4)"}, "length": 4}
    m = common.load_model(CICS)
    paths = pybytes.field_paths(T.make_ctx("x", m), [text("X"), text("X-AREA")])
    assert paths["u#X-AREA"]["value"] == "x_area"            # the real item keeps its name
    assert paths["u#X"]["area"] not in ("x_area()",)          # X's accessor takes a suffix
    assert paths["u#X"]["area"] == "x_area_2()" and paths["u#X-AREA"]["area"] == "x_area_area()"


# --------------------------------------------------------------------------- platform profile


@pytest.mark.parametrize("encoding,code", [("cp037", "61"), ("latin-1", "2F")])
def test_attribute_codes_follow_the_encoding(project, encoding, code):
    c = mod(project, "runtime.cobol.cics")
    area = mod(project, "runtime.cobol.area").Area
    lay = mod(project, "screen_layouts").LAYOUTS[("ACTA", "ACTMAP")]
    cx = c.Cics(commarea=b"", aid="ENTER", map_input={}, transid="CA00", layouts={("ACTA", "ACTMAP"): lay},
                encoding=encoding)
    rec = area.of(73)
    rec.slice(14, 1).set_bytes(b"/")                       # DFHBMPRF in ACCTIDA
    cx.send_map("ACTA", "ACTMAP", from_=rec)
    assert cx.sends[-1]["attributes"] == {"ACCTID": {"attr": code}}


@pytest.mark.parametrize("collation,order", [(None, [b"11", b"A1"]), ("cp037", [b"A1", b"11"])])
def test_browse_order_follows_the_collation(project, collation, order):
    ks = mod(project, "support.keyed_store")
    s = ks.InMemoryKeyedStore(collation=collation).put(b"11", b"one").put(b"A1", b"a")
    assert s.startbr(b"\x00\x00").normal
    assert [s.readnext().key, s.readnext().key] == order
    assert s.readnext().resp == ks.Resp.ENDFILE
    s.endbr()
    assert s.startbr(b"\xff\xff").normal                    # HIGH-VALUES: after the last, whatever the order
    assert s.readprev().key == order[-1]


@pytest.mark.parametrize("collation", [None, "cp037"])
def test_high_values_inside_a_key_sorts_last_under_ebcdic(project, collation):
    # X'FF' is the highest byte in EBCDIC as in ASCII: C1FF (A, HIGH-VALUES) is above C1F9 (A9), so a browse from it
    # starts at B1; X'00' (LOW-VALUES) stays the lowest
    ks = mod(project, "support.keyed_store")
    s = ks.InMemoryKeyedStore(collation=collation).put(b"A1", b"1").put(b"A9", b"9").put(b"B1", b"b")
    assert s.startbr(b"A\xff").normal
    assert s.readnext().key == b"B1"
    s.endbr()
    assert s.startbr(b"A\x00").normal
    assert s.readnext().key == b"A1"


# --------------------------------------------------------------------------- review fixes


def test_attributes_null_means_not_sent(project, tmp_path):
    c = copy.deepcopy(CASES["not-found"])
    c["expect"]["attributes"] = {"STAT": None, "ACCTID": None}
    d = write_cases(tmp_path, {"nulls": c}) / "COACT00C" / "nulls"
    rt, r = run_case(project, d)
    assert rt.compare_cics(d, r) == ["attributes.ACCTID: expected not sent, got {'attr': '61'}"]
    bad = copy.deepcopy(CASES["found"])
    bad["expect"].update(map_output="STAT", attributes={"ACCTID": "61"})
    probs = rt.check_cics(bad)
    assert any(x.startswith("expect.map_output") for x in probs) and any(x.startswith("expect.attributes")
                                                                         for x in probs), probs


def test_a_broken_or_misfiled_case_fails(project, tmp_path):
    root = write_cases(tmp_path / "cases", {"found": CASES["found"]})
    (root / "COACT00C" / "broken").mkdir()
    (root / "COACT00C" / "broken" / "case.json").write_text('{"kind": "cics", ')
    (root / "COMEN01C" / "misfiled").mkdir(parents=True)
    (root / "COMEN01C" / "misfiled" / "case.json").write_text(json.dumps(CASES["found"]))
    p = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_cics_cases.py"],
                       cwd=project["repo"], capture_output=True, text=True,
                       env={**__import__("os").environ, "ORACLE_CASES": str(root)})
    assert "2 failed, 1 passed" in p.stdout, p.stdout[-3000:]
    assert "cannot be read" in p.stdout and "is not its folder's name 'COMEN01C'" in p.stdout


def test_screen_without_offsets_is_left_out():
    m = common.load_model(CICS)
    for f in m.types["cpy:ACTMAP"]["fields"]:
        f.pop("offset", None)
    spec = T.pygen.platform_commands("cobol")["handlers"]
    layouts, notes = T.screen_layouts(m, spec["map_suffixes"])
    assert layouts == [] and notes == ["screen:ACTMAP.ACTA: the model gives cpy:ACTMAP no byte layout (offsets and "
                                       "lengths): left out of the screen layouts"]


# --------------------------------------------------------------------------- follow-up: runtime clock


def test_a_case_freezes_the_runtime_clock(project, tmp_path, monkeypatch):
    """A program that MOVEs FUNCTION CURRENT-DATE to a map field (ERRMSG) shows the case clock's date and time; the
    runtime clock is as it was after the run."""
    h = mod(project, "handlers")
    clock = mod(project, "runtime.cobol.clock")
    env = mod(project, "runtime.cobol.env")
    area = mod(project, "runtime.cobol.area").Area
    set_text = mod(project, "runtime.cobol.move").set_text

    class Dated:
        def __init__(self, t, acctdat):
            self.t, self.out = t, area.of(73)

        def run(self):
            set_text(self.out.slice(33, 21), clock.current_date())      # MOVE FUNCTION CURRENT-DATE TO ERRMSGO
            self.t.send_map("ACTA", "ACTMAP", from_=self.out)
            self.t.return_(transid="CA00")
    monkeypatch.setitem(h.PROGRAMS, "DATED", Dated)
    monkeypatch.setitem(h._BUILD, "DATED", lambda t, stores: Dated(t, None))
    c = case("a program showing the date", "ENTER", expect={"map_output": {"ERRMSG": "2026112209080700+0000"},
                                                            "next": {"transid": "CA00"}})
    c.update(program="DATED", stores={})
    d = write_cases(tmp_path, {"dated": c}) / "COACT00C" / "dated"
    assert env.get("RUNTIME_CLOCK") is None
    rt, r = run_case(project, d)
    assert rt.compare_cics(d, r) == []
    assert env.get("RUNTIME_CLOCK") is None                            # restored
    when = dt.datetime(2001, 2, 3, 4, 5, 6)                            # handlers.run alone freezes it too
    r = h.run("DATED", commarea=b"", aid="ENTER", map_input={}, stores={}, clock=lambda: when)
    assert r.map_output["ERRMSG"] == "2001020304050600+0000" and env.get("RUNTIME_CLOCK") is None


# --------------------------------------------------------------------------- follow-up: commarea beyond EIBCALEN


def test_commarea_beyond_eibcalen_reads_low_values(project, monkeypatch):
    """DFHCOMMAREA is declared 200 bytes and 160 are passed: 161:40 reads X'00', EIBCALEN is 160, and RETURN
    COMMAREA(DFHCOMMAREA) LENGTH(160) passes 160 bytes."""
    h = mod(project, "handlers")
    c = mod(project, "runtime.cobol.cics")
    assert h.COMMAREA_LENGTHS == {"COACT00C": 200}
    seen = {}

    class Linked:
        def __init__(self, t, acctdat):
            self.t = t

        def run(self):
            seen["tail"] = self.t.commarea.slice(160, 40).bytes()          # DFHCOMMAREA(161:40)
            seen["calen"] = c.EIB["EIBCALEN"].int_value(self.t.eib)
            self.t.commarea.slice(160, 1).set_bytes(b"Z")                  # written there: kept in the area only
            self.t.return_(transid="CA00", commarea=self.t.commarea, length=160)
    monkeypatch.setitem(h._BUILD, "COACT00C", lambda t, stores: Linked(t, None))
    r = h.run("COACT00C", commarea=b"C" * 160, aid="ENTER", map_input={}, stores={})
    assert seen == {"tail": b"\x00" * 40, "calen": 160}
    assert r.commarea == b"C" * 160 and r.abend is None


# --------------------------------------------------------------------------- platform profile from the model (0.7)


def test_default_profile_zos(project):
    """A 0.6 export states no profile: the handlers run under the runtime's built-in zos profile, marked default,
    and finish says so."""
    h = mod(project, "handlers")
    assert h.PROFILE["name"] == "zos" and h.PROFILE["source"] == "default" and h.PROFILE["encoding"] == "cp037"
    assert h.PROFILE["cics"] == "cics-ts" and h.PROGRAM_DEFINITIONS == {}
    assert "built-in zos profile" in (h.__doc__ or "")
    assert "states no platform profile" in project["finish"].stdout


@pytest.fixture(scope="module")
def aix_project(tmp_path_factory):
    more = {"schema_version": "0.7", "platform_profile": AIX, "program_definitions": DEFINITIONS,
            "index_id": lambda i: f"{i}-aix"}                     # its own package: both projects stay importable
    cases = copy.deepcopy(CASES)
    cases["not-found"]["expect"]["attributes"] = {"ACCTID": {"attr": "2F"}}     # DFHBMPRF "/" in latin-1
    with importable(build_project(tmp_path_factory.mktemp("handlers_aix"), more, cases)) as p:
        yield p


def test_profile_from_model(aix_project):
    """A 0.7 model's platform_profile is the handlers' PROFILE as it is; each run is under it (Cics' encoding and
    CICS flavour, the runtime's current profile)."""
    out = aix_project["finish"].stdout
    assert "build: pytest passed" in out, out[-3000:]
    h = mod(aix_project, "handlers")
    assert h.PROFILE == AIX and "states no platform profile" not in out
    ks = mod(aix_project, "support.keyed_store")
    r = h.run("COACT00C", commarea=b"A" * 20, aid="ENTER", map_input={"ACCTID": "00000000009"},
              stores={"file:ACCTDAT": ks.InMemoryKeyedStore()})
    assert r.attributes["ACCTID"] == {"attr": "2F"}              # DFHBMPRF "/" in latin-1, not cp037's 61
    prof = mod(aix_project, "runtime.cobol.profiles")
    seen = []
    cics = mod(aix_project, "runtime.cobol.cics")
    real = cics.Cics.__init__

    def spy(self, **kw):
        real(self, **kw)
        seen.append((self.profile["cics"], prof.current()["name"]))
    cics.Cics.__init__ = spy
    try:
        h.run("COACT00C", commarea=b"", aid="ENTER", map_input={}, stores={"file:ACCTDAT": ks.InMemoryKeyedStore()})
    finally:
        cics.Cics.__init__ = real
    assert seen == [("txseries", "aix")] and prof.current()["name"] == "zos"


def test_program_definitions_from_model(aix_project):
    h = mod(aix_project, "handlers")
    assert h.PROGRAM_DEFINITIONS == {"PAYMNT": {"program": "COACT00C"},
                                     "TWO": {"program": None, "conflict": ["prog:COACT00C", "prog:COMEN01C"]}}
    c = mod(aix_project, "runtime.cobol.cics")
    t = c.Cics(commarea=b"", aid="ENTER", map_input={}, transid="CA00", layouts={}, profile=h.PROFILE,
               programs=h.KNOWN_PROGRAMS, definitions=h.PROGRAM_DEFINITIONS)
    assert t.program_for("PAYMNT") == "COACT00C" and t.program_for("COMEN01C") == "COMEN01C"
    with pytest.raises(c.RuntimeRefusal, match="no program is chosen"):
        t.program_for("TWO")


def test_case_names_a_builtin_profile(project, tmp_path):
    """A case's "profile": "aix" runs it under the whole built-in aix profile, over the handlers' zos."""
    c = copy.deepcopy(CASES["not-found"])
    c["profile"] = "aix"
    c["expect"]["attributes"] = {"ACCTID": {"attr": "2F"}}
    d = write_cases(tmp_path, {"aix": c}) / "COACT00C" / "aix"
    rt, r = run_case(project, d)
    assert rt.compare_cics(d, r) == []
    assert rt.case_profile(None, "aix")["cics"] == "txseries"
    assert rt.check_cics(dict(c, profile="vms")) and rt.check_cics(c) == []


def test_definition_naming_a_unit_the_model_lacks_is_noted():
    """A program definition whose unit is not among the model's units: no program name is guessed from the id; the
    definition names no program (an XCTL to it is PGMIDERR) and finish says why."""
    m = common.load_model(CICS)
    m.model["program_definitions"] = {"PAYMNT": {"unit": "prog:NOSUCH", "evidence": []},
                                      "OK": {"unit": "prog:COACT00C", "evidence": []}}
    notes = []
    assert T.program_definitions(m, notes) == {"OK": {"program": "COACT00C"}, "PAYMNT": {"program": None}}
    assert any("PAYMNT" in n and "prog:NOSUCH" in n for n in notes), notes
