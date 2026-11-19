import json

from helpers import COBOL, JAVA, run, read_json
import core_common as common


def setup(tmp_path, model=COBOL, *extra):
    repo = tmp_path / "repo"
    run("plan.py", "--model", model, "--repo", repo, *extra, check=0)
    return repo


def nxt(repo, *extra, check=0):
    p = run("next.py", "--repo", repo, "--mode", "workflow", *extra, check=check)
    return json.loads(p.stdout)


def fake_ledger(repo, item, unit, signatures, units=None):
    common.write_json_file(common.ledger_path(repo, item), {
        "item": item, "unit": unit, "units": units or [unit], "files": [], "signatures": signatures,
        "obligations": [], "reported": [], "tokens": 10})


def test_next_first_cobol(tmp_path):
    repo = setup(tmp_path)
    b = nxt(repo)
    assert b["status"] == "ITEM" and b["step"] == 1
    assert b["item"]["id"] == "item:cobol-interest:2"
    t = b["target"]
    assert t["part"] == {"n": 1, "of": 2, "routines": ["prog:INTCALC#2000-ADD-INTEREST",
                                                       "prog:INTCALC#3000-REWRITE-ACCOUNT"],
                         "methods": {"prog:INTCALC#2000-ADD-INTEREST": "addInterest",
                                     "prog:INTCALC#3000-REWRITE-ACCOUNT": "rewriteAccount"}}
    assert t["units"][0]["class_fqn"] == "converted.example_cobol_interest.app.Intcalc"
    assert t["skeleton"]["storage_fqn"].endswith("IntcalcStorage")
    assert b["guides"]["cobol.paragraph"].startswith("- `cobol-paragraph`")
    ids = [o["id"] for o in b["obligations"]]
    assert "behavior:prog:INTCALC#2000-ADD-INTEREST:rounding" in ids
    gen = b["generated"]
    assert "converted.example_cobol_interest.blockers.Auditlog" in gen
    assert "converted.example_cobol_interest.types.AcctRecord" in gen
    assert "converted.example_cobol_interest.app.IntcalcStorage" in gen
    a = b["answer_template"]
    assert a["item"] == "item:cobol-interest:2" and "members" in a and "code" not in a
    assert {o["id"] for o in a["obligations"]} == set(ids)


def test_next_records_usage(tmp_path):
    repo = setup(tmp_path)
    nxt(repo)
    assert common.used_tokens(repo) > 100
    assert (repo / ".convert" / "bundles" / "item_cobol-interest_2.json").is_file()


def test_next_after_place(tmp_path):
    repo = setup(tmp_path)
    fake_ledger(repo, "item:cobol-interest:2", "prog:INTCALC",
                {"prog:INTCALC": ["Fit addInterest()", "void rewriteAccount()"]})
    led = read_json(common.ledger_path(repo, "item:cobol-interest:2"))
    led["bindings"] = {"file:ACCTFILE": {"record": "cpy:ACCTREC", "key": "String"}}
    common.write_json_file(common.ledger_path(repo, "item:cobol-interest:2"), led)
    b = nxt(repo)
    assert b["item"]["id"] == "item:cobol-interest:1" and b["step"] == 2
    assert b["target"]["part"]["n"] == 2
    assert b["signatures"]["prog:INTCALC"]["api"] == ["Fit addInterest()", "void rewriteAccount()"]
    coll = {c["name"]: c for c in b["target"]["skeleton"]["collaborators"]}
    assert coll["acctfile"]["type"] == ("KeyedStore<String, converted.example_cobol_interest.types.AcctRecord>")
    assert not any(o["category"] == "binding" for o in b["obligations"])


def test_next_java_whole_and_parallel(tmp_path):
    repo = setup(tmp_path, JAVA)
    b = nxt(repo)
    assert b["item"]["id"] == "item:java-transfer:1"
    units = {u["id"]: u for u in b["target"]["units"]}
    assert units["cls:com.example.bank.Account"]["path"] == \
        "src/main/java/converted/example_java_transfer/com/example/bank/Account.java"
    assert "cls:com.example.bank.AccountRepository" in units
    assert b["target"]["part"] is None and "code" in b["answer_template"]
    b2 = nxt(repo, "--item", "item:java-transfer:2")
    assert b2["item"]["id"] == "item:java-transfer:2"


def test_next_dependency_signatures(tmp_path):
    repo = setup(tmp_path, JAVA)
    fake_ledger(repo, "item:java-transfer:1", "cls:com.example.bank.Account",
                {"cls:com.example.bank.Account": ["BigDecimal getBalance()"],
                 "cls:com.example.bank.AccountRepository": ["Optional<Account> find(String id)"]},
                units=["cls:com.example.bank.Account", "cls:com.example.bank.AccountRepository"])
    b = nxt(repo, "--item", "item:java-transfer:3")
    s = b["signatures"]
    assert s["cls:com.example.bank.Account"]["class_fqn"].endswith("com.example.bank.Account")
    assert "BigDecimal getBalance()" in s["cls:com.example.bank.Account"]["api"]


def test_next_waiting(tmp_path):
    repo = setup(tmp_path, JAVA)
    b = nxt(repo, "--item", "item:java-transfer:4")
    assert b["status"] == "WAITING" and set(b["pending"]) == {"item:java-transfer:1", "item:java-transfer:2"}


def test_next_all_done(tmp_path):
    repo = setup(tmp_path)
    fake_ledger(repo, "item:cobol-interest:2", "prog:INTCALC", {})
    fake_ledger(repo, "item:cobol-interest:1", "prog:INTCALC", {})
    assert nxt(repo)["status"] == "ALL_DONE"


def test_next_budget(tmp_path):
    repo = setup(tmp_path, COBOL, "--budget", "50")
    b = nxt(repo)
    assert b["status"] == "BUDGET_REACHED" and b["budget"] == 50


def test_next_chat_summary_line(tmp_path):
    repo = setup(tmp_path)
    p = run("next.py", "--repo", repo, check=0)
    first, rest = p.stdout.split("\n", 1)
    assert first.startswith("Step 1/2 · item:cobol-interest:2 · INTCALC part 1/2")
    assert json.loads(rest)["status"] == "ITEM"


def test_next_states_api_and_constructor(tmp_path):
    repo = setup(tmp_path)
    b = nxt(repo)
    assert any(x.startswith("Decimals.fit(") for x in b["support"]["api"])
    sk = b["target"]["skeleton"]
    assert sk["constructor"] == ("public Intcalc(KeyedStore<?, ?> acctfile, Commit commit, "
                                 "converted.example_cobol_interest.blockers.Auditlog auditlog)")
    assert sk["notes"] and sk["storage_access"].startswith("package-private")
    storage = b["generated"]["converted.example_cobol_interest.app.IntcalcStorage"]["api"]
    assert "Dfhcommarea: String getCaResult()" in storage and "String getCaResult()" not in storage
