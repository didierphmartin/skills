"""A workflow model called finish.py with a bundle from next.py in hand ("wrap up to budget limit as instructed",
with no budget set): finish refuses while the last item next.py handed out is neither placed nor reported."""
import json

from helpers import COBOL2, run


def plan_and_next(repo):
    run("plan.py", "--model", COBOL2, "--repo", repo, "--mode", "workflow", check=0)
    return json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)["item"]["id"]


def test_finish_refuses_while_the_handed_out_item_is_open(tmp_path):
    repo = tmp_path / "repo"
    item = plan_and_next(repo)
    r = run("finish.py", "--repo", repo, "--mode", "workflow", check=None)
    assert r.returncode == 1
    assert r.stdout.startswith("NOT_FINISHED") and item in r.stdout and "place.py --report" in r.stdout


def test_finish_runs_once_that_item_is_reported(tmp_path):
    repo = tmp_path / "repo"
    item = plan_and_next(repo)
    run("place.py", "--repo", repo, "--mode", "workflow", "--report", item, "--why", "test", check=0)
    assert "NOT_FINISHED" not in run("finish.py", "--repo", repo, "--mode", "workflow", check=None).stdout
