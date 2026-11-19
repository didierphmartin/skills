import json

from helpers import COBOL2, JAVA2, build_answer, run, read_json


def setup(tmp_path, model=COBOL2):
    repo = tmp_path / "repo"
    run("plan.py", "--model", model, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    return repo


def place(repo, tmp_path, name, mutate=None, check=0):
    return run("place.py", "--repo", repo, "-i", build_answer(name, tmp_path, mutate), "--mode", "workflow",
               check=check).stdout


def test_bundle_speaks_python(tmp_path):
    repo = setup(tmp_path)
    b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
    assert b["target"]["part"]["methods"] == {"prog:INTCALC#2000-ADD-INTEREST": "add_interest",
                                              "prog:INTCALC#3000-REWRITE-ACCOUNT": "rewrite_account"}
    assert "AcctRecord: ACCT_BALANCE_PRECISION = 11" in " ".join(
        "AcctRecord: " + a for a in b["generated"]["converted_example_cobol_interest.types.acct_record.AcctRecord"]["api"])
    t = b["answer_template"]
    assert t["tests"][0]["path"] == "tests/app/test_intcalc_part2.py"
    assert "# covers:" in b["contract"] and "pytest" in b["contract"]
    assert b["target"]["skeleton"]["constructor"].startswith("def __init__(self, acctfile: KeyedStore[str, AcctRecord]")


def test_place_adds_provenance_and_ledger(tmp_path):
    repo = setup(tmp_path)
    place(repo, tmp_path, "item_cobol-interest_2")
    t = (repo / "tests/app/test_intcalc_interest.py").read_text().splitlines()[0]
    assert t.startswith("# convert-to-python: items item:cobol-interest:2; units prog:INTCALC; evidence ev:")
    led = read_json(repo / ".convert/items/item_cobol-interest_2.json")
    assert led["signatures"]["prog:INTCALC"] == ["def add_interest(self) -> None:", "def rewrite_account(self) -> None:"]


def test_members_at_any_indentation_assemble(tmp_path):
    repo = setup(tmp_path)

    def two_spaces(a):
        a["members"] = "\n".join(("  " + x if x.strip() else x) for x in a["members"].splitlines()).replace("    ", "\t")
    place(repo, tmp_path, "item_cobol-interest_2", two_spaces)
    place(repo, tmp_path, "item_cobol-interest_1")
    src = (repo / "src/converted_example_cobol_interest/app/intcalc.py").read_text()
    compile(src, "intcalc.py", "exec")


def test_reserved_and_invalid_members_are_refused(tmp_path):
    repo = setup(tmp_path)

    def bad(a):
        a["members"] += "\ndef ws(self):\n    return None\n\ndef broken(self:\n    pass\n"
        a["imports"].append("import os; os.system('x')")
    out = place(repo, tmp_path, "item_cobol-interest_2", bad, check=1)
    assert "`ws` is reserved by the skeleton" in out
    assert "not valid Python as class members" in out
    assert "is not an import line" in out


def test_whole_item_must_define_its_class(tmp_path):
    repo = setup(tmp_path, JAVA2)

    def wrong(a):
        a["code"][0]["text"] = "class Other:\n    pass\n"
    out = place(repo, tmp_path, "item_java-transfer_1", wrong, check=1)
    assert "must define `class Account`" in out
