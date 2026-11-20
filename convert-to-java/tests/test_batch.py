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
def planned(tmp_path_factory):
    repo = tmp_path_factory.mktemp("cd") / "repo"
    run("plan.py", "--model", phase4.CARDDEMO, "--repo", repo, "--mode", "workflow", "--start", "none", check=0)
    return repo


@pytest.fixture(scope="module")
def bundle(planned):
    p = run("next.py", "--repo", planned, "--mode", "workflow", "--item", "item:prog:CBACT03C", check=0)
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


def test_a_provided_routine_is_wired_in_place_of_its_stub(planned):
    import core_common as common
    gen = json.loads((planned / ".convert/generated.json").read_text())
    entry = next(v for v in gen.values() if v.get("kind") == "blocker" and v["source_ids"] == ["prog:COBDATFT"])
    assert entry.get("provided", "").endswith("CobdatftProvided")
    assert any(f.endswith("CobdatftProvided.java") for f in entry["files"])
    m = common.load_model(str(planned / ".convert/model"))
    w = T._Wiring(m, T.make_ctx(common.load_state(planned)[0]["package"], m), {}, {})
    built = w.build("prog:CBACT01C")
    assert "CobdatftProvided()" in built and "CobdatftStub" not in built


def test_finish_counts_the_provided_routine(planned):
    out = run("finish.py", "--repo", planned, "--mode", "chat", "--no-git", "--no-build").stdout
    assert "Blocker provided: prog:COBDATFT" in out
    assert "Blocker stubbed: prog:COBDATFT" not in out
