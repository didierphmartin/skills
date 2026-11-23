"""Schema 0.2: what the model now states is read directly (0.1 fallbacks stay, see the other tests)."""
import json

from helpers import COBOL2, JAVA2, build_answer, run, read_json
import core_common as common
from core_obligations import obligations
import test_end_to_end as e2e


def plan(tmp_path, model, *extra):
    repo = tmp_path / "repo"
    out = run("plan.py", "--model", model, "--repo", repo, "--start", "none", *extra, check=0).stdout
    return repo, out


def bundle(repo, *extra):
    return json.loads(run("next.py", "--repo", repo, "--mode", "workflow", *extra, check=0).stdout)


def test_version_02_is_known():
    assert common.check_version("0.2") == []
    assert common.check_version("0.6") == [] and common.check_version("0.7") == []
    assert common.check_version("0.8")


def test_part_comes_from_the_model(tmp_path):
    repo, _ = plan(tmp_path, COBOL2)
    b = bundle(repo, "--item", "item:cobol-interest:2")
    assert (b["target"]["part"]["n"], b["target"]["part"]["of"]) == (2, 2)     # source order, not conversion order


def test_store_binding_from_the_model(tmp_path):
    repo, _ = plan(tmp_path, COBOL2)
    b = bundle(repo)
    assert not any(o["category"] == "binding" for o in b["obligations"])
    coll = {c["name"]: c for c in b["target"]["skeleton"]["collaborators"]}
    assert coll["acctfile"]["type"] == "KeyedStore<String, converted.example_cobol_interest.types.AcctRecord>"


def test_fallthrough_is_an_obligation():
    m = common.load_model(COBOL2)
    m.units["prog:INTCALC"]["routines"][1]["falls_into"] = "prog:INTCALC#2000-ADD-INTEREST"
    obls = obligations(m, m.items["item:cobol-interest:1"], {})
    o = next(o for o in obls if o["id"] == "fallthrough:prog:INTCALC#1000-READ-ACCOUNT")
    assert "2000-ADD-INTEREST" in o["text"] and not o["test_required"]


def test_test_units_reach_the_bundle(tmp_path):
    repo, _ = plan(tmp_path, JAVA2)
    b = bundle(repo, "--item", "item:java-transfer:2")
    assert b["status"] == "ITEM"
    for i in ["item:java-transfer:1", "item:java-transfer:2", "item:java-transfer:3"]:
        run("place.py", "--repo", repo, "-i", build_answer(i.replace(":", "_"), tmp_path, e2e.answer_02(repo, i)),
            "--mode", "workflow", check=0)
    b = bundle(repo)
    assert b["item"]["id"] == "item:java-transfer:4"
    assert [t["id"] for t in b["tests"]] == ["cls:com.example.bank.TransferServiceTest"]
    assert b["tests"][0]["routines"][0]["name"] == "refusesATransferAboveTheBalance"
    assert "test:cls:com.example.bank.TransferServiceTest" in [o["id"] for o in b["obligations"]]


def test_plan_reports_entry_points(tmp_path):
    _, out = plan(tmp_path, COBOL2)
    assert "Entry points: prog:INTCALC (yes, transaction)" in out


def test_e2e_cobol_02(tmp_path):
    repo, order = e2e.convert(tmp_path, COBOL2)
    src = (repo / "src/main/java/converted/example_cobol_interest/app/Intcalc.java").read_text()
    assert src.index("0000-MAIN") < src.index("2000-ADD-INTEREST")                 # part 1 first
    e2e.provenance_everywhere(repo)
    e2e.mvn_test(repo)


def test_e2e_java_02(tmp_path):
    repo, _ = e2e.convert(tmp_path, JAVA2)
    e2e.provenance_everywhere(repo)
    e2e.mvn_test(repo)
