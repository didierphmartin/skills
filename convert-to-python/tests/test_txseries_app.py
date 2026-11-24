"""A TXSeries application end to end under the aix profile (P1c Task 13): codemap-java's synthetic order application
(tests/fixtures/txseries-app there: three Micro Focus-style programs, a BMS map set, the region's definitions),
exported with `--profile aix` into tests/fixtures/txseries/app/export, planned, translated item by item as the
translator does (tests/fixtures/txseries/app/translations + answers.json), placed, finished and run through its
written cases (tests/fixtures/txseries/app/cases).

- ORDMENU (variable format): SEND MAP / RECEIVE MAP, HANDLE AID, WRITEQ TS of a queue named after the terminal, LINK
  through the program definition ORDPRICE (its PathName is ordcalc: the unit ORDCALC), XCTL, RETURN TRANSID; SEND
  CONTROL (terminal family, not built) is a reported blocker.
- ORDLIST (free format): STARTBR GTEQ / READNEXT / ENDBR, WRITEQ TD to an extrapartition queue, XCTL; ENQ, DEQ,
  START (interval and task control, not built) and the tier-2 DUMP TRANSACTION are reported blockers.
- ORDCALC (free format): ASKTIME, FORMATTIME, READ; RETRIEVE (not built) is a reported blocker.

A reported command stands in the translation as a refusal at its place (the runtime's RefusedUnsupported): the task
stops there instead of running on without it."""
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import FIXTURES, PROJECT_PY, run
import core_common as common
import pygen
import target_lang as T
from core_obligations import obligations

FIX = FIXTURES / "txseries" / "app"
EXPORT = FIX / "export"
PY = PROJECT_PY if Path(PROJECT_PY).exists() else sys.executable
NOT_BUILT = "is not provided by the runtime yet"


def model():
    return common.load_model(EXPORT)


def obls(m, unit):
    return {o["id"]: o for o in obligations(m, m.items[f"item:{unit}"], {}, "none", T)}


# --------------------------------------------------------------------------- the export and its obligations


def test_export_is_aix():
    m = model()
    prof = m.platform_profile()
    assert (prof["name"], prof["cics"], prof["dialect"], prof["numbers"]["sign"]) == \
        ("aix", "txseries", "mf", "ascii-mf")
    assert [(b["unit"], b["commands"]) for b in m.order["blockers"]] == [("prog:ORDLIST", ["DUMP TRANSACTION"])]
    assert m.program_definitions()["ORDPRICE"]["unit"] == "prog:ORDCALC"


def test_link_through_a_program_definition_is_an_exact_call():
    """LINK PROGRAM('ORDPRICE'): the model keeps the name the source writes (prog:ORDPRICE, no such unit); the
    region's program definition ORDPRICE names the unit ORDCALC, so ORDMENU gets ORDCALC as a factory collaborator
    and the LINK an exact call through it (it was dropped: no obligation, no collaborator)."""
    m = model()
    unit = m.units["prog:ORDMENU"]
    assert pygen.resolve_callee(m, "prog:ORDPRICE") == "prog:ORDCALC"
    assert pygen.resolve_callee(m, "prog:ORDLIST") == "prog:ORDLIST"
    assert pygen.resolve_callee(m, "prog:NOSUCH") is None
    sk = pygen.skeleton(m, unit, T.make_ctx("x", m), {})
    fac = [c for c in sk["collaborators"] if c.get("factory")]
    assert [(c["unit"], c["name"]) for c in fac] == [("prog:ORDCALC", "ordcalc")]
    o = obls(m, "prog:ORDMENU")["cics:prog:ORDMENU#0000-MAIN:35"]
    assert o["call"] == 'self.cics.link(self.ordcalc, "ORDPRICE", commarea=self.ws.ws_price_area.area(), length=13)'


BLOCKED = {                                         # obligation -> what the bundle says of it
    "cics:prog:ORDLIST#MAIN-PARA:25": "ENQ " + NOT_BUILT,
    "cics:prog:ORDLIST#MAIN-PARA:28": "not supported",              # DUMP TRANSACTION: tier 2
    "cics:prog:ORDLIST#MAIN-PARA:29": "DEQ " + NOT_BUILT,
    "cics:prog:ORDLIST#MAIN-PARA:39": "DEQ " + NOT_BUILT,
    "cics:prog:ORDLIST#MAIN-PARA:42": "START " + NOT_BUILT,
    "cics:prog:ORDCALC#MAIN-PARA:28": "RETRIEVE " + NOT_BUILT,
    "cics:prog:ORDMENU#9000-EXIT:44": "SEND CONTROL " + NOT_BUILT,
}


def test_deferred_and_tier2_commands_must_be_reported():
    """Every command of a family the runtime does not provide (P1c Tasks 9-12, deferred) and the tier-2 command are
    obligations the answer must report (place refuses them answered as written), never written from the source text;
    every other command of the application has its exact call."""
    m = model()
    every = {}
    for unit in ("prog:ORDMENU", "prog:ORDLIST", "prog:ORDCALC"):
        every.update({k: x for k, x in obls(m, unit).items() if k.startswith("cics:")})
    blocked = {k: x for k, x in every.items() if x.get("must_report")}
    assert sorted(blocked) == sorted(BLOCKED)
    for k, words in BLOCKED.items():
        assert words in blocked[k]["text"] and "`reported`" in blocked[k]["text"] and "call" not in blocked[k], k
    assert all("call" in x for k, x in every.items() if k not in BLOCKED)


# --------------------------------------------------------------------------- translated, placed, finished


def _answer(bundle):
    """The answer the translator gives for one bundle: the fixture's translation (translations/<PROGRAM>.py.txt,
    with @<routine>:<n>@ standing for the n-th exact call of the routine, in line order: the bundle's text), its
    test module (translations/test_<program>.py.txt) and answers.json (imports, signatures, how/where of each
    obligation, the reported obligations and notes)."""
    name = bundle["item"]["unit"].split(":", 1)[1]
    pkg = bundle["target"]["units"][0]["class_fqn"].split(".")[0]
    spec = json.loads((FIX / "answers.json").read_text())[name]
    a = dict(bundle["answer_template"])
    members = (FIX / "translations" / f"{name}.py.txt").read_text()
    by_routine = {}
    for o in sorted((o for o in bundle["obligations"] if o.get("call")), key=lambda o: int(o["id"].rsplit(":", 1)[1])):
        by_routine.setdefault(o["id"].split("#")[-1].rsplit(":", 1)[0], []).append(o["call"])
    for routine, calls in by_routine.items():
        for n, call in enumerate(calls, 1):
            members = members.replace(f"@{routine}:{n}@", call)
    assert "@" not in members, [ln for ln in members.splitlines() if "@" in ln]
    a["members"] = members
    a["imports"] = [i.replace("{rt}", f"{pkg}.runtime.cobol") for i in spec["imports"]]
    test = (FIX / "translations" / f"test_{name.lower()}.py.txt").read_text().replace("{pkg}", pkg)
    a["tests"] = [{"path": f"{bundle['target']['test_dir']}/test_{name.lower()}.py", "text": test}]
    reported = spec["reported"]
    ids = {o["id"] for o in bundle["obligations"]}
    assert set(reported) <= ids and set(spec["how"]) <= ids
    a["obligations"] = []
    for o in bundle["obligations"]:
        if o["id"] in reported:
            continue
        how = spec["how"].get(o["id"]) or (["the exact call, where the command stands", None] if o.get("call") else None)
        assert how is not None, o["id"]
        a["obligations"].append({"id": o["id"], "how": how[0], "where": how[1] or spec["where"]})
    a["reported"] = [{"id": i, "why": w} for i, w in reported.items()] + spec["notes"]
    a["signatures"] = spec["signatures"]
    return a


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("txapp")
    cases = tmp / "cases"
    shutil.copytree(FIX / "cases", cases)
    repo = tmp / "repo"
    run("plan.py", "--model", EXPORT, "--repo", repo, "--start", "cli", "--mode", "workflow", "--cases", cases, check=0)
    placed, bundles = [], {}
    while True:
        b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
        if b["status"] != "ITEM":
            break
        bundles[b["item"]["id"]] = b
        f = tmp / "answer.json"
        f.write_text(json.dumps(_answer(b)))
        p = run("place.py", "--repo", repo, "-i", f, "--mode", "workflow")
        assert p.returncode == 0, p.stdout + p.stderr
        placed.append(b["item"]["id"])
    fin = run("finish.py", "--repo", repo, "--mode", "chat", "--no-git",
              env={**os.environ, "CONVERT_PYTHON": PY, "ORACLE_CASES": str(cases)})
    pkg = common.load_state(repo)[0]["package"]
    sys.path.insert(0, str(repo / "src"))
    try:
        yield {"repo": repo, "pkg": pkg, "finish": fin, "cases": cases, "placed": placed, "bundles": bundles,
               "tmp": tmp}
    finally:
        sys.path.remove(str(repo / "src"))
        for k in [k for k in sys.modules if k == pkg or k.startswith(pkg + ".")]:
            del sys.modules[k]


def test_every_item_is_placed_in_order(project):
    assert project["placed"] == ["item:prog:ORDCALC", "item:prog:ORDLIST", "item:prog:ORDMENU"]


def test_place_refuses_a_blocker_answered_as_written(project, tmp_path):
    """Answering ENQ (a family not built) as if written, instead of reporting it, is refused by place."""
    repo = tmp_path / "repo"
    run("plan.py", "--model", EXPORT, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", "--item", "item:prog:ORDLIST",
                       check=0).stdout)
    a = _answer(b)
    oid = "cics:prog:ORDLIST#MAIN-PARA:25"
    a["reported"] = [r for r in a["reported"] if r.get("id") != oid]
    a["obligations"].append({"id": oid, "how": "wrote the ENQ by hand", "where": "main_para"})
    f = tmp_path / "answer.json"
    f.write_text(json.dumps(a))
    p = run("place.py", "--repo", repo, "-i", f, "--mode", "workflow")
    assert p.returncode == 1 and f"{oid} must be in `reported`" in p.stdout + p.stderr


def test_finish_lists_the_profile_and_the_blockers(project):
    out = project["finish"].stdout
    assert "build: pytest passed" in out, out[-3000:]
    assert "Start: platform profile: aix (model.json): encoding latin-1, collation none, cics txseries, " \
           "definitions txseries, dialect mf, files sfs" in out
    assert "numbers sign ascii-mf / trunc std / comp5 big / binary_size mf" in out
    assert out.count("platform profile:") == 1
    for oid in BLOCKED:
        unit = oid.split(":")[2].split("#")[0]
        assert f"Reported (item:prog:{unit}): {oid} — " in out, oid
    assert "Blocker stubbed: prog:ORDLIST — diagnostics: the backend's logging decides" in out


def test_cases_pass(project):
    pkg = project["pkg"]
    oc = importlib.import_module(f"{pkg}.runtime.cobol.oracle_case")
    h = importlib.import_module(f"{pkg}.handlers")
    ks = importlib.import_module(f"{pkg}.support.keyed_store")
    assert h.PROFILE["name"] == "aix" and h.PROGRAM_DEFINITIONS == {"ORDPRICE": {"program": "ORDCALC"}}
    dirs = sorted(p.parent for p in project["cases"].rglob("case.json"))
    assert len(dirs) == 5
    for d in dirs:
        r = oc.run_cics(d, h.run, h.RECORDS, ks.InMemoryKeyedStore, profile=h.PROFILE)
        assert oc.compare_cics(d, r) == [], d.name
    p = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_cics_cases.py"],
                       cwd=project["repo"], capture_output=True, text=True,
                       env={**os.environ, "ORACLE_CASES": str(project["cases"])})
    assert p.returncode == 0 and "5 passed" in p.stdout, p.stdout[-3000:]


def test_generated_tests_pass(project):
    p = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/app"], cwd=project["repo"],
                       capture_output=True, text=True)
    assert p.returncode == 0 and "7 passed" in p.stdout, p.stdout[-3000:]


def _run(project, program, **kw):
    h = importlib.import_module(f"{project['pkg']}.handlers")
    args = {"commarea": b"", "aid": "ENTER", "map_input": {}, "stores": {}, "transid": "", "termid": "T001", **kw}
    return h.run(program, **args)


def test_reported_commands_refuse_the_task_where_they_stand(project):
    """A reported command is a refusal at its place, never skipped: ORDLIST at its ENQ (its first command), ORDCALC
    started (no commarea) at RETRIEVE, ORDMENU's PF3 exit at SEND CONTROL (after its DELETEQ TS)."""
    cics = importlib.import_module(f"{project['pkg']}.runtime.cobol.cics")
    ks = importlib.import_module(f"{project['pkg']}.support.keyed_store")
    with pytest.raises(cics.RefusedUnsupported, match="ORDLIST line 25: EXEC CICS ENQ"):
        _run(project, "ORDLIST", commarea=bytes(20), transid="ORDL", stores={"file:ORDERS": ks.InMemoryKeyedStore()})
    with pytest.raises(cics.RefusedUnsupported, match="ORDCALC line 28: EXEC CICS RETRIEVE"):
        _run(project, "ORDCALC", transid="ORDP", stores={"file:PRICES": ks.InMemoryKeyedStore()})
    ts = cics.InMemoryTsQueues({"ORDQT001": [bytes(20)]})
    with pytest.raises(cics.RefusedUnsupported, match="ORDMENU line 44: EXEC CICS SEND CONTROL"):
        _run(project, "ORDMENU", commarea=bytes(20), aid="PF3", map_input={"ORDID": "A1"}, transid="ORDM", ts=ts)
    assert ts.snapshot() == {}


def test_link_through_the_definition_prices_the_order(project):
    """ORDMENU's LINK PROGRAM('ORDPRICE') runs ORDCALC (the definition's PathName) on WS-PRICE-AREA: the price it
    reads from PRICES comes back in the commarea and on the screen."""
    ks = importlib.import_module(f"{project['pkg']}.support.keyed_store")
    rec = b"A1      " + bytes.fromhex("000001250C")            # WS-PRICE-REC: WS-PR-ID, WS-PR-AMT 12.50
    prices = ks.InMemoryKeyedStore().put(b"A1      ", rec)
    r = _run(project, "ORDMENU", commarea=bytes(20), map_input={"ORDID": "A1"}, stores={"file:PRICES": prices},
             transid="ORDM")
    assert r.abend is None and r.next == {"transid": "ORDM"}
    assert r.commarea[8:13] == bytes.fromhex("000001250C")
    assert r.map_output["ORDAMT"].rstrip() == "      12.50"


def test_case_shape(project):
    """The written cases: P1b's format (kind cics, origin written), the aix profile named, each one valid."""
    oc = importlib.import_module(f"{project['pkg']}.runtime.cobol.oracle_case")
    for f in sorted((FIX / "cases").rglob("case.json")):
        c = json.loads(f.read_text())
        assert (c["kind"], c["origin"], c["profile"], c["program"]) == ("cics", "written", "aix", "ORDMENU"), f
        assert oc.check_cics(c) == [], f
