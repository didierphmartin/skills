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


def _has(code, call):
    import target_lang as T
    from core_place import contains
    return contains(T, T.code_tokens(code), call)


CALL = "self.cics.return_()"


def test_call_in_comment_does_not_count():
    assert not _has("# self.cics.return_()\n", CALL)
    assert not _has("x = 1  # self.cics.return_()\n", CALL)


def test_call_inside_fstring_or_string_does_not_count():
    assert not _has('x = "self.cics.return_()"\n', CALL)
    assert not _has('x = f"{self.cics.return_()}"\n', CALL)
    assert not _has('x = """\nself.cics.return_()\n"""\n', CALL)


def test_call_over_lines_with_trailing_comma_counts():
    code = "def f(self):\n    self.cics.xctl(\n        'A',\n        commarea=self.c,\n    )\n"
    assert _has(code, "self.cics.xctl('A', commarea=self.c)")
    assert _has("    self.cics.return_()\n", CALL)  # members at any indentation
    assert not _has(code, "self.cics.xctl('B', commarea=self.c)")


def test_fragment_tokenizes_as_far_as_it_can():
    import target_lang as T
    assert T.code_tokens("x = foo(\n") == ["x", "=", "foo", "("]
    assert T.code_tokens("  x = (1\n y = 2") [:2] == ["x", "="]


def test_signature_in_comment_does_not_count(tmp_path):
    repo = setup(tmp_path)
    out = place(repo, tmp_path, "item_cobol-interest_2", lambda a: (
        a.update(members=a["members"] + "\n# def ghost(self) -> None:\n"),
        a["signatures"].append("def ghost(self) -> None:")), check=1)
    assert "'def ghost(self) -> None:' does not occur" in out


def test_tokenizing_reports_where_it_stopped():
    import target_lang as T
    stop = []
    assert T.code_tokens("a = 1\nb = (2\n", stop) == ["a", "=", "1", "b", "=", "(", "2"] and stop == [2]
    stop = []
    T.code_tokens("a = 1\n", stop)
    assert stop == []


def test_one_unreadable_text_does_not_hide_calls_in_the_others():
    """Each main text is read on its own: a later file's call is still seen, and the unreadable one is named."""
    import target_lang as T
    from core_place import read_main
    texts = [("a.py", "x = (1\ny = 2\n", True), ("b.py", "self.cics.return_()\n", True), ("t.py", "(", False)]
    tokens, errs = read_main(T, texts)
    from core_place import contains
    assert contains(T, tokens, CALL)
    assert errs == ["a.py: code not readable after line 2"]
