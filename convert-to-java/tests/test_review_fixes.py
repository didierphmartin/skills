"""Inputs the two examples do not exercise (found by review): each test pins one fix."""
import copy
import json
import os
import shutil
import subprocess
import sys

import pytest

from helpers import COBOL, JAVA, SCRIPTS, SKILL, build_answer, copy_export, run, read_json
import common
import javagen

def _javac():
    for c in ([os.path.join(os.environ["JAVA_HOME"], "bin", "javac")] if os.environ.get("JAVA_HOME") else []) \
            + [shutil.which("javac")]:
        if c and os.path.exists(c) and subprocess.run([c, "-version"], capture_output=True).returncode == 0:
            return c
    return None


JAVAC = _javac()
SUPPORT = SKILL / "scripts" / "templates" / "support"


def compiles(tmp_path, sources: dict):
    """javac the given {fqn: source} with the support package; skip without a JDK."""
    if not JAVAC or not os.path.exists(JAVAC):
        pytest.skip("no javac here")
    src = tmp_path / "src"
    for f in SUPPORT.glob("*.java"):
        if f.name == "SpringCommit.java":
            continue
        p = src / "b/support" / f.name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f.read_text().replace("@PKG@", "b"))
    for fq, text in sources.items():
        p = src / (fq.replace(".", "/") + ".java")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    files = [str(x) for x in src.rglob("*.java")]
    p = subprocess.run([JAVAC, "-d", str(tmp_path / "out"), *files], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def ctx():
    m = common.load_model(COBOL)
    return m, javagen.TypeCtx("b", m)


def F(name, t, **kw):
    return {"id": f"x#{name}", "name": name, "type": t, **kw}


TXT = {"t": "text", "length": 3, "fixed": True}


# 1 ------------------------------------------------------------------------
def test_module_without_fields_has_no_storage():
    m, c = ctx()
    u = copy.deepcopy(m.units["prog:INTCALC"])
    u["fields"] = []
    assert javagen.skeleton(m, u, c)["storage_fqn"] is None


# 4, 5, 7 ------------------------------------------------------------------
def test_record_names_unique_and_types_valid(tmp_path):
    _, c = ctx()
    fields = [F("FILLER", TXT), F("FILLER", TXT), F("ACCT-NO", TXT), F("ACCT_NO", TXT),
              F("REC", {"t": "record", "fields": [F("A", TXT)]}),
              F("GRID", {"t": "array", "count": 3, "of": {"t": "array", "count": 2, "of": {"t": "int", "bits": 32}}}),
              F("RATE", {"t": "float", "bits": 32}),
              F("C", {"t": "char"}, conditions=[{"name": "IS-A", "values": ["A"]}]),
              F("N", {"t": "decimal", "precision": 2, "scale": 0}, conditions=[{"name": "LOW", "values": ["1 THRU 5"]},
                                                                             {"name": "ONE", "values": ["1"]}]),
              F("Q", TXT, conditions=[{"name": "QUOTE", "values": ['"']}, {"name": "NONE", "values": []}])]
    src, api, notes = javagen.record_class("Rec", fields, "b.t", "// h", c)
    assert "acctNo2" in src and "filler2" in src
    assert "public static class Rec2" in src                  # nested group named like its record
    assert "new int[3][2]" in src and "= 0.0f;" in src
    assert any("LOW" in n for n in notes) and any("NONE" in n for n in notes)
    compiles(tmp_path, {"b.t.Rec": src})


# 6 ------------------------------------------------------------------------
def test_unmappable_types_are_notes_not_tracebacks():
    _, c = ctx()
    fields = [F("U", {"t": "array", "count": 2, "of": {"t": "unknown", "reason": "x"}}),
              F("V", {"t": "named", "ref": "cpy:NOWHERE"})]
    src, _, notes = javagen.record_class("R", fields, "b", "// h", c)
    assert len(notes) == 2


def test_blocker_with_unknown_param(tmp_path):
    d = copy_export(COBOL, tmp_path)
    p = d / "items" / "item_cobol-interest_2.json"
    it = read_json(p)
    it["context"]["callees"][0]["signature"]["params"][0]["type"] = {"t": "unknown", "reason": "untyped"}
    p.write_text(json.dumps(it))
    out = run("plan.py", "--model", d, "--repo", tmp_path / "repo", check=0).stdout
    assert "Not generated" in out and "prog:AUDITLOG" in out
    stub = (tmp_path / "repo/src/main/java/converted/example_cobol_interest/blockers/Auditlog.java").read_text()
    assert "Object acctId" in stub or "Ref<Object> acctId" in stub


# 9 ------------------------------------------------------------------------
def test_split_type_header():
    m, c = ctx()
    u = {"id": "cls:G", "kind": "type", "name": "G", "module": None, "fields": [], "stores": [], "routines": [],
         "type_info": {"category": "class", "abstract": True, "final": False, "extends": ["library:java.lang.Number"],
                       "implements": [], "type_params": ["T"]}}
    m.units["cls:G"] = u
    m.items["i1"] = {"id": "i1", "unit": "cls:G", "covers": [], "depends_on": []}
    m.items["i2"] = {"id": "i2", "unit": "cls:G", "covers": [], "depends_on": []}
    m.order = {"steps": [{"n": 1, "items": ["i1", "i2"]}], "blockers": []}
    c = javagen.TypeCtx("b", m)
    d = javagen.skeleton(m, u, c)["declaration"]
    assert d["header"] == "public abstract class G<T> extends java.lang.Number"


# 10, 11 -------------------------------------------------------------------
def test_same_type_names_and_blocker_units_do_not_collide():
    m, _ = ctx()
    m.types["cpy:OTHER"] = dict(m.types["cpy:ACCTREC"], id="cpy:OTHER")
    m.units["prog:AUDITLOG"] = dict(m.units["prog:INTCALC"], id="prog:AUDITLOG", name="AUDITLOG")
    c = javagen.TypeCtx("b", m)
    assert c.fqn("cpy:ACCTREC") != c.fqn("cpy:OTHER")
    assert c.fqn("prog:AUDITLOG") == "b.app.Auditlog"
    assert c.blocker_fqn("prog:AUDITLOG") == "b.blockers.Auditlog"


# 8, 12 ------------------------------------------------------------------
def setup(tmp_path, model):
    repo = tmp_path / "repo"
    run("plan.py", "--model", model, "--repo", repo, check=0)
    return repo


def test_place_refuses_escaping_or_overwriting_paths(tmp_path):
    repo = setup(tmp_path, COBOL)
    run("place.py", "--repo", repo, "-i", build_answer("item_cobol-interest_2", tmp_path), check=0)

    def bad(a):
        a["tests"].append({"path": "src/test/java/converted/example_cobol_interest/app/../../../../main/java/"
                                   "converted/example_cobol_interest/types/XTest.java", "text": "x"})
        a["tests"].append({"path": "src/test/java/converted/example_cobol_interest/app/IntcalcInterestTest.java",
                           "text": a["tests"][0]["text"]})
    out = run("place.py", "--repo", repo, "-i", build_answer("item_cobol-interest_1", tmp_path, bad), check=1).stdout
    assert "'..'" in out
    assert "IntcalcInterestTest.java was written by item:cobol-interest:2" in out


def test_bindings_come_from_ledgers(tmp_path):
    repo = setup(tmp_path, COBOL)
    common.write_json_file(common.ledger_path(repo, "a"), {"item": "a", "bindings": {"file:A": {"record": "r", "key": "String"}}})
    common.write_json_file(common.ledger_path(repo, "b"), {"item": "b", "bindings": {"file:B": {"record": "s", "key": "long"}}})
    import target
    assert set(target.bindings(repo)) == {"file:A", "file:B"}


# 2 ------------------------------------------------------------------------
GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")


def test_finish_twice_with_git(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    (repo / "notes.txt").write_text("the user's own work in progress\n")
    run("plan.py", "--model", JAVA, "--repo", repo, check=0)

    def fin():
        p = subprocess.run([sys.executable, str(SCRIPTS / "finish.py"), "--repo", str(repo), "--no-build",
                            "--mode", "workflow"], capture_output=True, text=True, env=GIT_ENV)
        assert p.returncode == 0 and "git=ok" in p.stdout, p.stdout + p.stderr
    for n in ["item_java-transfer_1", "item_java-transfer_2", "item_java-transfer_3"]:
        run("place.py", "--repo", repo, "-i", build_answer(n, tmp_path), check=0)
    fin()
    run("place.py", "--repo", repo, "-i", build_answer("item_java-transfer_4", tmp_path), check=0)
    fin()
    log = subprocess.run(["git", "log", "--format=%s", "convert/step-2"], cwd=repo, capture_output=True,
                         text=True).stdout
    assert "convert item:java-transfer:4" in log
    tracked = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True).stdout
    assert "notes.txt" not in tracked                       # the user's files are never swept in


# 3 ------------------------------------------------------------------------
def test_grouped_module_item(tmp_path):
    d = copy_export(COBOL, tmp_path)
    m = read_json(d / "model.json")
    u = read_json(d / "units" / "prog_INTCALC.json")
    small = dict(u, id="prog:SMALL", name="SMALL", fields=[], stores=[], items=["item:cobol-interest:2"],
                 routines=[dict(u["routines"][0], id="prog:SMALL#MAIN", name="MAIN", calls=[], transactions=[],
                                handles=[])])
    (d / "units" / "prog_SMALL.json").write_text(json.dumps(small))
    m["files"]["units"]["prog:SMALL"] = "units/prog_SMALL.json"
    (d / "model.json").write_text(json.dumps(m))
    it = read_json(d / "items" / "item_cobol-interest_2.json")
    it["group"] = ["prog:SMALL"]
    (d / "items" / "item_cobol-interest_2.json").write_text(json.dumps(it))
    repo = tmp_path / "repo"
    run("plan.py", "--model", d, "--repo", repo, check=0)
    b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
    assert set(b["target"]["skeletons"]) == {"prog:INTCALC", "prog:SMALL"}
    assert isinstance(b["answer_template"]["members"], dict)

    def grouped(a):
        a["members"] = {"prog:INTCALC": a["members"], "prog:SMALL": "public void main() { }\n"}
        a["obligations"].append({"id": "x", "how": "-"}) if False else None
    out = run("place.py", "--repo", repo, "-i", build_answer("item_cobol-interest_2", tmp_path, grouped),
              "--mode", "workflow", check=0).stdout
    assert "src/main/java/converted/example_cobol_interest/app/Small.java" in out
    small_src = (repo / "src/main/java/converted/example_cobol_interest/app/Small.java").read_text()
    assert "public void main()" in small_src and "SmallStorage" not in small_src
