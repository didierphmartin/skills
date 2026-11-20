"""--start: where the converted application can be started (a target setting; the model says where)."""
import json

from helpers import COBOL2, JAVA2, build_answer, run, read_json
import test_end_to_end as e2e
import variants
import core_common as common
import target_lang
from core_obligations import obligations

BASE = "src/main/java/converted/example_cobol_interest"
SIG = "public Map<String, Object> start(Map<String, String> inputs)"
START_MEMBER = """
public Map<String, Object> start(Map<String, String> inputs) {
    IntcalcStorage.Dfhcommarea c = new IntcalcStorage.Dfhcommarea();
    c.setCaAcctId(inputs.getOrDefault("CA-ACCT-ID", ""));
    run(c);
    Map<String, Object> out = new LinkedHashMap<>();
    out.put("CA-RESULT", c.getCaResult());
    out.put("CA-NEW-BALANCE", c.getCaNewBalance());
    return out;
}
"""


def plan(tmp_path, model, *extra, check=0, mode="workflow"):
    repo = tmp_path / "repo"
    p = run("plan.py", "--model", model, "--repo", repo, "--mode", mode, *extra, check=check)
    return repo, p.stdout


def bundle(repo, *extra):
    return json.loads(run("next.py", "--repo", repo, "--mode", "workflow", *extra, check=0).stdout)


def with_start(repo, item_id):
    base = e2e.answer_02(repo, item_id)

    def mutate(a):
        base(a)
        if item_id == "item:cobol-interest:1":
            a["members"] += START_MEMBER
            a["signatures"].append(SIG)
            a["obligations"].append({"id": "entry:prog:INTCALC", "how": "start() maps the inputs to the COMMAREA",
                                     "where": "start"})
    return mutate


def test_chat_asks_for_start(tmp_path):
    repo, out = plan(tmp_path, COBOL2, check=1, mode="chat")
    assert "NEED_SETTINGS start" in out and "cli, rest, both, none" in out
    assert not (repo / "pom.xml").exists()


def test_workflow_defaults_to_both(tmp_path):
    _, out = plan(tmp_path, COBOL2)
    assert "start=both" in out


def test_cli_only(tmp_path):
    repo, _ = plan(tmp_path, COBOL2, "--start", "cli")
    assert (repo / BASE / "start/CliRunner.java").exists()
    assert not (repo / BASE / "start/StartController.java").exists()
    assert (repo / BASE / "Application.java").exists()
    st, m = common.load_state(repo)
    obls = obligations(m, m.items["item:cobol-interest:1"], {}, st["start"], target_lang)   # waits for item 2
    o = next(o for o in obls if o["id"] == "entry:prog:INTCALC")
    assert SIG in o["text"] and "CA-ACCT-ID" in o["text"] and "CA-NEW-BALANCE" in o["text"]


def test_none_is_a_library(tmp_path):
    repo, _ = plan(tmp_path, COBOL2, "--start", "none")
    assert not (repo / BASE / "Application.java").exists() and not (repo / BASE / "start").exists()
    st, m = common.load_state(repo)
    assert st["start"] == "none"
    assert not any(o["category"] == "entry"
                   for o in obligations(m, m.items["item:cobol-interest:1"], {}, st["start"], target_lang))


def test_unknown_start_routine_is_reported(tmp_path):
    d = variants.runnable(JAVA2, tmp_path, "cls:com.example.bank.TransferService", runnable="yes",
                          run_as="main method", start="main", entry=None)
    m = read_json(d / "model.json")
    u = read_json(d / m["files"]["units"]["cls:com.example.bank.TransferService"])
    u["interface"]["routines"] = [r for r in u["interface"]["routines"] if "count" not in r] + \
        ["cls:com.example.bank.TransferService#count(List,Predicate)"]
    (d / m["files"]["units"]["cls:com.example.bank.TransferService"]).write_text(json.dumps(u))
    repo, out = plan(tmp_path, d, "--start", "cli", mode="chat")
    assert "start routine unknown" in out
    st, m = common.load_state(repo)
    assert not any(o["category"] == "entry"
                   for o in obligations(m, m.items["item:java-transfer:4"], {}, st["start"], target_lang))


def test_replan_switches_start_files(tmp_path):
    repo, _ = plan(tmp_path, COBOL2, "--start", "cli")
    bundle(repo, "--item", "item:cobol-interest:2")
    run("place.py", "--repo", repo, "-i", build_answer("item_cobol-interest_2", tmp_path,
                                                        e2e.answer_02(repo, "item:cobol-interest:2")),
        "--mode", "workflow", check=0)
    led = (repo / ".convert/items/item_cobol-interest_2.json").read_text()
    plan(tmp_path, COBOL2, "--start", "rest")
    assert not (repo / BASE / "start/CliRunner.java").exists()
    assert (repo / BASE / "start/StartController.java").exists()
    assert (repo / ".convert/items/item_cobol-interest_2.json").read_text() == led


def test_place_requires_the_start_method(tmp_path):
    repo, _ = plan(tmp_path, COBOL2, "--start", "cli")
    bundle(repo, "--item", "item:cobol-interest:2")
    run("place.py", "--repo", repo, "-i", build_answer("item_cobol-interest_2", tmp_path,
                                                        e2e.answer_02(repo, "item:cobol-interest:2")),
        "--mode", "workflow", check=0)
    bundle(repo, "--item", "item:cobol-interest:1")
    out = run("place.py", "--repo", repo, "-i", build_answer("item_cobol-interest_1", tmp_path,
                                                              e2e.answer_02(repo, "item:cobol-interest:1")),
              "--mode", "workflow", check=1).stdout
    assert "entry:prog:INTCALC" in out and SIG in out


def test_e2e_start_both(tmp_path):
    repo = tmp_path / "repo"
    run("plan.py", "--model", COBOL2, "--repo", repo, "--mode", "workflow", "--start", "both", check=0)
    while True:
        b = bundle(repo)
        if b["status"] == "ALL_DONE":
            break
        run("place.py", "--repo", repo, "-i", build_answer(b["item"]["id"].replace(":", "_"), tmp_path,
                                                            with_start(repo, b["item"]["id"])),
            "--mode", "workflow", check=0)
    out = run("finish.py", "--repo", repo, "--no-git", "--no-build", "--mode", "workflow", check=0).stdout
    for f in ["start/Wiring.java", "start/Stores.java", "start/CliRunner.java", "start/StartController.java"]:
        assert (repo / BASE / f).exists(), f
    assert (repo / "src/test/java/converted/example_cobol_interest/start/StartSmokeTest.java").exists()
    stores = (repo / BASE / "start/Stores.java").read_text()
    assert "InMemoryKeyedStore" in stores and "plug" in stores.lower()
    e2e.mvn_test(repo)


def test_start_none_after_finish_removes_the_wiring(tmp_path):
    repo = tmp_path / "repo"
    run("plan.py", "--model", COBOL2, "--repo", repo, "--mode", "workflow", "--start", "both", check=0)
    while (b := bundle(repo))["status"] == "ITEM":
        run("place.py", "--repo", repo, "-i", build_answer(b["item"]["id"].replace(":", "_"), tmp_path,
                                                            with_start(repo, b["item"]["id"])),
            "--mode", "workflow", check=0)
    run("finish.py", "--repo", repo, "--no-git", "--no-build", "--mode", "workflow", check=0)
    app = (repo / BASE / "Application.java").read_text()
    assert "WebApplicationType.NONE" in app                     # a command runs without the web server and exits
    run("plan.py", "--model", COBOL2, "--repo", repo, "--mode", "workflow", "--start", "none", check=0)
    run("finish.py", "--repo", repo, "--no-git", "--no-build", "--mode", "workflow", check=0)
    assert not (repo / BASE / "start/Wiring.java").exists()
    assert not (repo / "src/test/java/converted/example_cobol_interest/start/StartSmokeTest.java").exists()
    assert (repo / BASE / "start/Stores.java").exists()


def test_java_collaborator_names_unique():
    import javagen
    m = common.load_model(COBOL2)
    u = m.units["prog:INTCALC"]
    u["stores"] = u["stores"] + [{"store": "file:WS", "ops": "R"}, {"store": "file:AUDITLOG", "ops": "R"}]
    names = [c["name"] for c in javagen.skeleton(m, u, javagen.TypeCtx("b", m), {})["collaborators"]]
    assert len(names) == len(set(names)) and "ws" not in names
