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
