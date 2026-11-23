"""finish's Git step in temporary repositories: later step branches are restacked after an earlier one gets commits."""
import subprocess

import pytest

from helpers import SCRIPTS  # noqa: F401  (puts the scripts on sys.path)
import core_finish
from core_common import Refused


def git(repo, *a):
    return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def commit(repo, name, text, msg):
    (repo / name).write_text(text)
    git(repo, "add", "--", name)
    git(repo, "commit", "-q", "-m", msg)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "T")
    git(r, "config", "user.email", "t@example.com")
    commit(r, "base.txt", "base\n", "base")
    git(r, "checkout", "-q", "-b", "convert/step-1")
    commit(r, "a.txt", "a\n", "convert A (u)")
    git(r, "checkout", "-q", "-b", "convert/step-2")
    commit(r, "b.txt", "b\n", "convert B (u)")
    git(r, "checkout", "-q", "main")
    return r


def plan_for(repo, text="x\n", name="c.txt"):
    (repo / name).write_text(text)
    return [("convert/step-1", [("convert C (u)", "body", [name])])]


def test_commit_to_earlier_step_restacks_later(repo):
    made = core_finish.run_git(None, repo, plan_for(repo), [])
    assert "restacked convert/step-2 onto convert/step-1" in made
    assert git(repo, "log", "--format=%s", "convert/step-2").splitlines() == [
        "convert B (u)", "convert C (u)", "convert A (u)", "base"]
    assert git(repo, "symbolic-ref", "--short", "HEAD") == "convert/step-1"


def test_restack_conflict_leaves_branches_unchanged(repo):
    git(repo, "checkout", "-q", "convert/step-2")
    commit(repo, "c.txt", "from step 2\n", "convert B2 (u)")
    git(repo, "checkout", "-q", "main")
    before2 = git(repo, "rev-parse", "convert/step-2")
    with pytest.raises(Refused) as e:
        core_finish.run_git(None, repo, plan_for(repo, "from step 1\n"), [])
    assert str(e.value) == ("step branches not restacked: convert/step-2 conflicts with convert/step-1; run: "
                            "git checkout convert/step-2 && git rebase convert/step-1")
    assert git(repo, "rev-parse", "convert/step-2") == before2
    assert git(repo, "symbolic-ref", "--short", "HEAD") == "main"
    assert not (repo / ".git" / "rebase-merge").exists() and not (repo / ".git" / "rebase-apply").exists()


def test_no_later_branch_no_rebase(repo):
    git(repo, "branch", "-q", "-D", "convert/step-2")
    made = core_finish.run_git(None, repo, plan_for(repo), [])
    assert made == ["convert/step-1: convert C (u)"]


def add_step3(repo, name, text):
    git(repo, "checkout", "-q", "-b", "convert/step-3", "convert/step-2")
    commit(repo, name, text, "convert D (u)")
    git(repo, "checkout", "-q", "main")


def heads(repo):
    return {b: git(repo, "rev-parse", b) for b in ("convert/step-1", "convert/step-2", "convert/step-3")}


def test_second_restack_conflicts_after_first_succeeded_restores_both(repo):
    add_step3(repo, "c.txt", "from step 3\n")
    git(repo, "checkout", "-q", "convert/step-2")
    before = heads(repo)
    with pytest.raises(Refused) as e:
        core_finish.run_git(None, repo, plan_for(repo, "from step 1\n"), [])
    assert "convert/step-3 conflicts with convert/step-2" in str(e.value)
    after = heads(repo)
    assert after["convert/step-2"] == before["convert/step-2"] and after["convert/step-3"] == before["convert/step-3"]
    assert git(repo, "symbolic-ref", "--short", "HEAD") == "convert/step-2"
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    assert not (repo / ".git" / "rebase-merge").exists() and not (repo / ".git" / "rebase-apply").exists()


def test_dirty_working_tree_refuses_without_touching(repo):
    (repo / "base.txt").write_text("my edit\n")
    with pytest.raises(Refused) as e:
        core_finish.run_git(None, repo, plan_for(repo), [])
    assert str(e.value) == ("step branches not restacked: the working tree has uncommitted changes; "
                            "commit or stash them and run finish again")
    assert git(repo, "log", "--format=%s", "convert/step-2").splitlines() == ["convert B (u)", "convert A (u)", "base"]
    assert (repo / "base.txt").read_text() == "my edit\n"


def test_script_aborts_a_conflicting_rebase_and_checks_out_last_branch(tmp_path):
    class T:
        SKILL = "convert-to-x"
    r = tmp_path / "s"
    r.mkdir()
    (r / ".convert").mkdir()
    plan = [("convert/step-1", [("m1", "b", ["a"])]), ("convert/step-2", [("m2", "b", ["b"])])]
    text = core_finish.write_script(T, r, plan, ["z"]).read_text()
    assert "git rebase --abort" in text and "step branches not restacked: convert/step-2 conflicts with convert/step-1" in text
    assert text.index("git rebase") < text.rindex("git checkout convert/step-2") < text.rindex("git commit")


def test_script_says_why_when_the_rebase_never_started(tmp_path):
    """A rebase that fails before it starts leaves nothing to abort: `git rebase --abort` fails too, and under
    set -e the script must still print the message (not exit silently)."""
    class T:
        SKILL = "convert-to-x"
    r = tmp_path / "s"
    (r / ".convert").mkdir(parents=True)
    plan = [("convert/step-1", [("m1", "b", ["a"])]), ("convert/step-2", [("m2", "b", ["b"])])]
    text = core_finish.write_script(T, r, plan, []).read_text()
    line = next(x for x in text.splitlines() if "git rebase -q" in x)
    assert "git rebase --abort 2>/dev/null || true;" in line
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "git").write_text("#!/bin/sh\nexit 1\n")
    (fake / "git").chmod(0o755)
    p = subprocess.run(["/bin/sh", "-c", "set -e\n" + line], capture_output=True, text=True,
                       env={"PATH": f"{fake}:/usr/bin:/bin"})
    assert p.returncode == 1
    assert "step branches not restacked: convert/step-2 conflicts with convert/step-1" in p.stderr
