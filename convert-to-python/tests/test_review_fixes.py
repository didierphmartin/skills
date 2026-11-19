"""Findings of the final review: each test pins one fix."""
import json
import subprocess

import pytest

from helpers import COBOL2, JAVA2, build_answer, project_python, run
import core_common as common
import pygen
import target_lang as T
import test_end_to_end as e2e
from test_start import with_start

PKG = "converted_example_cobol_interest"


def finish(repo):
    return run("finish.py", "--repo", repo, "--no-git", "--mode", "workflow", check=None).stdout


def needs_py():
    if not project_python():
        pytest.skip("no project Python")


# 1 -----------------------------------------------------------------------
def test_start_none_after_finish_removes_wiring(tmp_path):
    needs_py()
    repo, _ = e2e.convert(tmp_path, COBOL2, start="both", mutate_for=with_start)
    run("plan.py", "--model", COBOL2, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    out = finish(repo)
    assert "build=ok" in out, out
    assert not (repo / "tests/test_start_smoke.py").exists() and not (repo / "src" / PKG / "wiring.py").exists()
    assert (repo / "src" / PKG / "stores.py").exists()          # the user's file is kept


# 2 -----------------------------------------------------------------------
def test_start_turned_on_after_placing_is_reported_not_wired(tmp_path):
    needs_py()
    repo, _ = e2e.convert(tmp_path, COBOL2, start="none")
    run("plan.py", "--model", COBOL2, "--repo", repo, "--start", "cli", "--mode", "workflow", check=0)
    out = finish(repo)
    assert "build=ok" in out, out
    log = next((repo / ".convert/log").glob("*.md")).read_text()
    assert "placed without" in log and "item:cobol-interest:1" in log


# 3 -----------------------------------------------------------------------
def test_collaborator_names_are_unique_and_never_ws():
    m = common.load_model(COBOL2)
    u = m.units["prog:INTCALC"]
    u["stores"] = u["stores"] + [{"store": "file:WS", "ops": "R"}, {"store": "file:AUDITLOG", "ops": "R"}]
    sk = pygen.skeleton(m, u, pygen.TypeCtx("b", m), {})
    names = [c["name"] for c in sk["collaborators"]]
    assert len(names) == len(set(names)) and "ws" not in names
    assert any(c.get("blocker") == "prog:AUDITLOG" for c in sk["collaborators"])
    assert sum(1 for c in sk["collaborators"] if c.get("store") == "file:ACCTFILE") == 1   # same store: one


# 4 -----------------------------------------------------------------------
def test_exit_paragraphs_keep_their_number(tmp_path):
    m = common.load_model(COBOL2)
    rs = m.units["prog:INTCALC"]["routines"]
    rs[2]["name"], rs[3]["name"] = "2000-EXIT", "3000-EXIT"
    tgt, _ = common.target(m, m.items["item:cobol-interest:2"], {"package": "b"}, tmp_path, T)
    meth = tgt["part"]["methods"]
    assert len(set(meth.values())) == 2 and all("exit" in v for v in meth.values())
    tgt, _ = common.target(m, m.items["item:cobol-interest:1"], {"package": "b"}, tmp_path, T)
    assert "read_account" in tgt["part"]["methods"].values()      # unique names still lose the number


# 5 -----------------------------------------------------------------------
def test_entry_obligation_says_empty_inputs_are_accepted():
    from core_obligations import obligations
    m = common.load_model(COBOL2)
    o = next(o for o in obligations(m, m.items["item:cobol-interest:1"], {}, "cli", T) if o["category"] == "entry")
    assert "empty" in o["text"]


# 7 -----------------------------------------------------------------------
def test_tests_with_the_same_name_in_two_folders(tmp_path):
    needs_py()
    repo = tmp_path / "repo"
    run("plan.py", "--model", JAVA2, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    for d in ("a", "b"):
        p = repo / "tests" / d / "test_util.py"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"def test_{d}():\n    assert True\n")
    p = subprocess.run([project_python(), "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo,
                       capture_output=True, text=True)
    assert p.returncode == 0 and "2 passed" in p.stdout, p.stdout + p.stderr
