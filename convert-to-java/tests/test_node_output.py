"""A workflow run keeps its result: never a repository under /scratch, and finish.py declares the node output."""
import pytest

from helpers import COBOL, run
import core_common as common
from test_finish import COBOL_ALL, GIT_ENV, converted, finish


@pytest.mark.parametrize("repo", ["/scratch/repo", "/scratch", "/scratch/../scratch/x", "/node-output/repo"])
def test_plan_refuses_repo_lost_when_the_run_ends(repo):
    p = run("plan.py", "--model", COBOL, "--repo", repo, "--mode", "workflow", "--start", "none", check=1)
    assert "REFUSED" in p.stdout + p.stderr and "/outputs/" in p.stdout + p.stderr


def test_scratch_like_names_are_not_refused(tmp_path):
    assert not common.lost_when_run_ends("/scratchpad/repo")
    assert not common.lost_when_run_ends("/outputs/convert/x")
    assert common.lost_when_run_ends("/scratch/a/b")


def test_finish_declares_node_output(tmp_path, monkeypatch):
    out = tmp_path / "node-output"
    out.mkdir()
    monkeypatch.setitem(GIT_ENV, "CONVERT_NODE_OUTPUT", str(out))
    repo = converted(tmp_path, COBOL, COBOL_ALL)
    finish(repo, "--no-git", "--mode", "workflow")
    summary = (out / "_summary.txt").read_text()
    assert "2/2" in summary and str(repo) in summary
    view = (out / "index.md").read_text()
    assert str(repo) in view and "Converted 2/2 items" in view
    assert (out / "project/pom.xml").is_file()
    java = list((out / "project/src/main/java").rglob("Intcalc.java"))
    assert java and java[0].read_text() == next((repo / "src/main/java").rglob("Intcalc.java")).read_text()
    assert not (out / "project/.convert").exists()


def test_finish_in_chat_writes_no_node_output(tmp_path, monkeypatch):
    out = tmp_path / "node-output"
    out.mkdir()                       # the app creates it before every script run, in the chat too
    monkeypatch.setitem(GIT_ENV, "CONVERT_NODE_OUTPUT", str(out))
    repo = converted(tmp_path, COBOL, COBOL_ALL)
    finish(repo, "--no-git")
    assert list(out.iterdir()) == []


def test_finish_writes_no_node_output_without_the_folder(tmp_path, monkeypatch):
    monkeypatch.setitem(GIT_ENV, "CONVERT_NODE_OUTPUT", str(tmp_path / "absent"))
    repo = converted(tmp_path, COBOL, COBOL_ALL)
    finish(repo, "--no-git")
    assert not (tmp_path / "absent").exists()


def test_finish_too_big_project_gives_the_path_only(tmp_path, monkeypatch):
    out = tmp_path / "node-output"
    out.mkdir()
    monkeypatch.setitem(GIT_ENV, "CONVERT_NODE_OUTPUT", str(out))
    monkeypatch.setitem(GIT_ENV, "CONVERT_NODE_OUTPUT_MAX", "1000")
    repo = converted(tmp_path, COBOL, COBOL_ALL)
    finish(repo, "--no-git", "--mode", "workflow")
    assert not (out / "project").exists()
    assert "not copied" in (out / "index.md").read_text() and (out / "_summary.txt").exists()


def test_finish_node_output_leaves_out_build_output_and_git(tmp_path, monkeypatch):
    out = tmp_path / "node-output"
    out.mkdir()
    monkeypatch.setitem(GIT_ENV, "CONVERT_NODE_OUTPUT", str(out))
    repo = converted(tmp_path, COBOL, COBOL_ALL, git=True)
    (repo / "target").mkdir()
    (repo / "target/x.class").write_bytes(b"\0")
    finish(repo, "--mode", "workflow")
    assert (out / "project/pom.xml").is_file()
    assert not (out / "project/target").exists() and not (out / "project/.git").exists()
