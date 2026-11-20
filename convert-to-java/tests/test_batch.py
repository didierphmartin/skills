"""Batch programs (phase 2 brief §4): a batch main program is entered by run(parm) returning RETURN-CODE, and its
files go through the runtime's file API (its declaration in the source names the DD), not through collaborators."""
import json

import pytest

import helpers  # noqa: F401
from helpers import run
import phase4
import target_lang as T

pytestmark = pytest.mark.skipif(not phase4.CARDDEMO.is_dir(), reason="no CardDemo export")


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    repo = tmp_path_factory.mktemp("cd") / "repo"
    run("plan.py", "--model", phase4.CARDDEMO, "--repo", repo, "--mode", "workflow", "--start", "none", check=0)
    p = run("next.py", "--repo", repo, "--mode", "workflow", "--item", "item:prog:CBACT03C", check=0)
    return json.loads(p.stdout)


def test_batch_main_program_has_a_run_entry(bundle):
    o = {x["id"]: x for x in bundle["obligations"]}
    e = o["batch-entry:prog:CBACT03C"]
    assert T.BATCH_SIGNATURE in e["text"]


def test_files_go_through_the_runtime_not_collaborators(bundle):
    o = {x["id"]: x for x in bundle["obligations"]}
    store = [x for k, x in o.items() if k.startswith("store:") and "file:XREFFILE" in k]
    assert store and all("runtime" in x["text"] for x in store)
    assert not [k for k in o if k.startswith("binding:")]
    sk = bundle["target"].get("skeleton") or {}
    assert not [c for c in sk.get("collaborators", []) if c.get("store")]
