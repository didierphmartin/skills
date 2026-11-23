"""The driver's requests (phase 2 brief §7): all bundles of a step at once, resume by bundle hash, reported items,
a byte-stable prompt prefix."""
import json

import pytest

from helpers import JAVA, build_answer, copy_export, read_json, run
import core_common as common
import phase4


def plan(model, repo, check=0):
    return run("plan.py", "--model", model, "--repo", repo, "--mode", "workflow", "--start", "none", check=check)


def nxt(repo, *extra):
    return json.loads(run("next.py", "--repo", repo, "--mode", "workflow", *extra, check=0).stdout)


@pytest.mark.skipif(not phase4.CARDDEMO.is_dir(), reason="no CardDemo export")
def test_all_in_step_gives_every_ready_bundle_of_the_lowest_step(tmp_path):
    repo = tmp_path / "repo"
    plan(phase4.CARDDEMO, repo)
    m = common.load_model(str(phase4.CARDDEMO))
    step1 = [i for i, n in m.item_step().items() if n == 1 and not m.items[i].get("depends_on")]
    doc = nxt(repo, "--all-in-step")
    assert doc["status"] == "STEP" and doc["step"] == 1
    assert sorted(b["item"]["id"] for b in doc["bundles"]) == sorted(step1)
    assert all(len(b["hash"]) == 64 for b in doc["bundles"])


def test_a_bundle_hash_is_stable(tmp_path):
    repo = tmp_path / "repo"
    plan(JAVA, repo)
    a, b = nxt(repo), nxt(repo)
    assert a["item"]["id"] == b["item"]["id"] and a["hash"] == b["hash"]


def test_a_reported_item_is_skipped_and_listed(tmp_path):
    repo = tmp_path / "repo"
    plan(JAVA, repo)
    first = nxt(repo)["item"]["id"]
    p = run("place.py", "--repo", repo, "--report", first, "--why", "could not be converted", "--mode", "workflow")
    assert p.returncode == 0 and f"REPORTED {first}" in p.stdout
    assert nxt(repo)["item"]["id"] != first
    out = run("finish.py", "--repo", repo, "--mode", "chat", "--no-git", "--no-build").stdout
    assert f"Item given up ({first}): could not be converted" in out
    assert run("place.py", "--repo", repo, "--report", first, "--mode", "workflow").returncode == 1   # --why needed


def _reexport(tmp_path, name, edit=None):
    d = copy_export(JAVA, tmp_path / name)
    m = read_json(d / "model.json")
    m["index_version"] = name
    (d / "model.json").write_text(json.dumps(m))
    if edit:
        edit(d)
    return d


def test_replanning_keeps_items_whose_bundle_did_not_change(tmp_path):
    repo = tmp_path / "repo"
    plan(JAVA, repo)
    nxt(repo, "--item", "item:java-transfer:1")
    run("place.py", "--repo", repo, "-i", build_answer("item_java-transfer_1", tmp_path), "--mode", "workflow", check=0)
    led = common.ledger_path(repo, "item:java-transfer:1")
    assert read_json(led)["bundle_hash"]
    p = plan(_reexport(tmp_path, "v2"), repo)
    assert "resumed=kept:1,redo:0" in p.stdout and led.exists()


def test_replanning_converts_a_changed_item_again(tmp_path):
    repo = tmp_path / "repo"
    plan(JAVA, repo)
    nxt(repo, "--item", "item:java-transfer:1")
    run("place.py", "--repo", repo, "-i", build_answer("item_java-transfer_1", tmp_path), "--mode", "workflow", check=0)
    files = read_json(common.ledger_path(repo, "item:java-transfer:1"))["files"]

    def edit(d):
        m = read_json(d / "model.json")
        f = d / m["files"]["items"]["item:java-transfer:1"]
        it = read_json(f)
        it["source"][0]["text"] += "\n// changed"
        f.write_text(json.dumps(it))
    p = run("plan.py", "--model", _reexport(tmp_path, "v3", edit), "--repo", repo, "--mode", "chat", check=0)
    assert "1 to convert again: item:java-transfer:1" in p.stdout
    assert not common.ledger_path(repo, "item:java-transfer:1").exists()
    assert not any((repo / f).exists() for f in files)
    assert nxt(repo, "--item", "item:java-transfer:1")["status"] == "ITEM"


def test_the_prefix_is_the_same_bytes_for_every_item_and_run(tmp_path):
    out = []
    for n in (1, 2):
        repo = tmp_path / f"repo{n}"
        plan(phase4.CARDDEMO if phase4.CARDDEMO.is_dir() else JAVA, repo)
        f = tmp_path / f"prefix{n}.md"
        doc = nxt(repo, "--prefix", f)
        assert doc["status"] == "PREFIX"
        out.append(f.read_bytes())
        st = common.load_state(repo)[0]
        assert st["run_id"].encode() not in out[-1]
    assert out[0] == out[1]
    text = out[0].decode()
    assert "## CRITICAL: rules" in text and "answer" in text.lower()
    assert "---\nname:" not in text


def test_replanning_keeps_both_parts_of_a_split_unit(tmp_path):
    from helpers import COBOL
    repo = tmp_path / "repo"
    plan(COBOL, repo)
    for item, ans in (("item:cobol-interest:2", "item_cobol-interest_2"), ("item:cobol-interest:1", "item_cobol-interest_1")):
        nxt(repo, "--item", item)
        run("place.py", "--repo", repo, "-i", build_answer(ans, tmp_path), "--mode", "workflow", check=0)
    d = copy_export(COBOL, tmp_path / "v2")
    m = read_json(d / "model.json")
    m["index_version"] = "v2"
    (d / "model.json").write_text(json.dumps(m))
    p = plan(d, repo)
    assert "resumed=kept:2,redo:0" in p.stdout


def _placed(tmp_path, repo):
    plan(JAVA, repo)
    nxt(repo, "--item", "item:java-transfer:1")
    run("place.py", "--repo", repo, "-i", build_answer("item_java-transfer_1", tmp_path), "--mode", "workflow", check=0)
    return common.ledger_path(repo, "item:java-transfer:1")


def test_replanning_the_same_export_converts_again_an_item_placed_without_a_bundle_hash(tmp_path):
    repo = tmp_path / "repo"
    led = _placed(tmp_path, repo)
    doc = read_json(led)
    del doc["bundle_hash"]                      # placed by a converter older than the bundle hash
    led.write_text(json.dumps(doc))
    p = plan(JAVA, repo)
    assert "resumed=kept:0,redo:1" in p.stdout and not led.exists()
    assert nxt(repo, "--item", "item:java-transfer:1")["status"] == "ITEM"


def test_replanning_with_a_new_schema_version_checks_every_placed_item(tmp_path):
    repo = tmp_path / "repo"
    led = _placed(tmp_path, repo)
    d = copy_export(JAVA, tmp_path / "s")
    m = read_json(d / "model.json")
    m["schema_version"] = "0.3" if m["schema_version"] != "0.3" else "0.4"
    (d / "model.json").write_text(json.dumps(m))
    p = plan(d, repo)
    assert "resumed=kept:1,redo:0" in p.stdout and led.exists()
    assert common.load_state(repo)[0]["schema_version"] == m["schema_version"]


def test_replanning_the_same_export_keeps_placed_items_quietly(tmp_path):
    repo = tmp_path / "repo"
    led = _placed(tmp_path, repo)
    p = plan(JAVA, repo)
    assert "resumed=" not in p.stdout and led.exists()


def test_replanning_an_export_whose_facts_changed_under_the_same_version_uses_the_new_facts(tmp_path):
    repo = tmp_path / "repo"
    led = _placed(tmp_path, repo)
    d = copy_export(JAVA, tmp_path / "same-version")           # exported again: index_version (source hash) unchanged
    rel = read_json(d / "model.json")["files"]["items"]["item:java-transfer:1"]
    it = read_json(d / rel)
    it["source"][0]["text"] += "\n// a fact changed"
    (d / rel).write_text(json.dumps(it))
    p = run("plan.py", "--model", d, "--repo", repo, "--mode", "chat", check=0)
    assert p.returncode == 0
    assert "Model files changed" in p.stdout and "1 to convert again: item:java-transfer:1" in p.stdout
    assert read_json(common.state_dir(repo) / "model" / rel) == it and not led.exists()
    assert "resumed=" not in plan(d, repo).stdout            # the new copy is current: quiet again


def test_a_repository_planned_with_an_invalid_package_is_refused(tmp_path):
    repo = tmp_path / "repo"
    plan(JAVA, repo)
    sp = common.state_dir(repo) / "state.json"
    st = read_json(sp)
    st["package"] = "converted.379427eccae7"    # what an older converter wrote for a hash id
    sp.write_text(json.dumps(st))
    p = plan(JAVA, repo, check=1)
    assert "REFUSED" in p.stdout and "converted.379427eccae7" in p.stdout and ".convert" in p.stdout
