import json
import subprocess
import sys

from helpers import COBOL, JAVA, SCRIPTS, build_answer, run, read_json
import core_common as common


def setup(tmp_path, model):
    repo = tmp_path / "repo"
    run("plan.py", "--model", model, "--repo", repo, check=0)
    return repo


def place(repo, ans, check=0, mode="workflow"):
    return run("place.py", "--repo", repo, "-i", ans, "--mode", mode, check=check)


COBOL_PKG = "src/main/java/converted/example_cobol_interest"
JAVA_PKG = "src/main/java/converted/example_java_transfer/com/example/bank"


def test_place_cobol_parts_assembled(tmp_path):
    repo = setup(tmp_path, COBOL)
    place(repo, build_answer("item_cobol-interest_2", tmp_path))
    cls = repo / COBOL_PKG / "app" / "Intcalc.java"
    assert not cls.exists()
    led = read_json(common.ledger_path(repo, "item:cobol-interest:2"))
    assert led["bindings"]["file:ACCTFILE"]["record"] == "cpy:ACCTREC"
    p = place(repo, build_answer("item_cobol-interest_1", tmp_path))
    assert "assembled=" in p.stdout
    src = cls.read_text()
    assert src.startswith("// convert-to-java: items item:cobol-interest:2, item:cobol-interest:1; "
                          "units prog:INTCALC; evidence ")
    assert "ev:00000000001f" in src.splitlines()[0]
    assert src.index("void addInterest()") < src.index("public void run(")       # callee part first
    assert "private final KeyedStore<String, converted.example_cobol_interest.types.AcctRecord> acctfile;" in src
    assert "public Intcalc(KeyedStore<String, converted.example_cobol_interest.types.AcctRecord> acctfile, " \
           "Commit commit, converted.example_cobol_interest.blockers.Auditlog auditlog)" in src
    assert "import java.math.MathContext;" in src
    test = (repo / "src/test/java/converted/example_cobol_interest/app/IntcalcInterestTest.java").read_text()
    assert test.startswith("// convert-to-java: items item:cobol-interest:2;")
    prov = common.read_jsonl(repo / ".convert" / "provenance.jsonl")
    assert any(x["file"].endswith("app/Intcalc.java") and len(x["items"]) == 2 for x in prov)


def test_place_lists_all_errors(tmp_path):
    repo = setup(tmp_path, COBOL)

    def bad(a):
        a["obligations"] = [o for o in a["obligations"] if "handle:" not in o["id"]]
        a["tests"][0]["path"] = "src/test/java/elsewhere/IntcalcInterestTest.java"
        a["tests"][0]["text"] = a["tests"][0]["text"].replace(
            "// covers: behavior:prog:INTCALC#2000-ADD-INTEREST:overflow", "")
    p = place(repo, build_answer("item_cobol-interest_2", tmp_path, bad), check=1)
    out = p.stdout
    assert out.startswith("INVALID item:cobol-interest:2: 3 problem(s)")
    assert "handle:prog:INTCALC#3000-REWRITE-ACCOUNT:0 not covered" in out
    assert "must be src/test/java/converted/example_cobol_interest/app/<Name>Test.java" in out
    assert "covers: behavior:prog:INTCALC#2000-ADD-INTEREST:overflow" in out
    assert not common.ledger_path(repo, "item:cobol-interest:2").exists()


def test_place_rejects_provenance_and_stub(tmp_path):
    repo = setup(tmp_path, COBOL)

    def bad(a):
        a["members"] = "// convert-to-java: items x\n" + a["members"] + "\nvoid x() { new AuditlogStub(); }\n"
    out = place(repo, build_answer("item_cobol-interest_2", tmp_path, bad), check=1).stdout
    assert "remove the `// convert-to-java:` comment" in out
    assert "never its stub" in out


def test_place_binding_required(tmp_path):
    repo = setup(tmp_path, COBOL)
    out = place(repo, build_answer("item_cobol-interest_2", tmp_path, lambda a: a.pop("bindings")), check=1).stdout
    assert "bindings: file:ACCTFILE needs" in out


def test_place_depends_on(tmp_path):
    repo = setup(tmp_path, COBOL)
    out = place(repo, build_answer("item_cobol-interest_1", tmp_path), check=1).stdout
    assert "depends_on not placed yet: item:cobol-interest:2" in out


def test_place_java_group(tmp_path):
    repo = setup(tmp_path, JAVA)
    p = place(repo, build_answer("item_java-transfer_1", tmp_path), mode="chat")
    assert p.stdout.startswith("✓ item:java-transfer:1")
    for f in ["Account.java", "AccountRepository.java"]:
        t = (repo / JAVA_PKG / f).read_text()
        assert t.startswith("// convert-to-java: items item:java-transfer:1; units cls:com.example.bank.Account, "
                            "cls:com.example.bank.AccountRepository; evidence ev:")
    led = read_json(common.ledger_path(repo, "item:java-transfer:1"))
    assert "Optional<Account> find(String id);" in led["signatures"]["cls:com.example.bank.AccountRepository"]
    assert "public String getId()" in led["signatures"]["cls:com.example.bank.Account"]


def test_place_equivalence_required(tmp_path):
    repo = setup(tmp_path, JAVA)
    place(repo, build_answer("item_java-transfer_1", tmp_path))
    out = place(repo, build_answer("item_java-transfer_3", tmp_path, lambda a: a.pop("equivalence")), check=1).stdout
    assert "equivalence: missing" in out and "JdbcAccountRepositoryEquivalence.java" in out


def test_place_signature_missing(tmp_path):
    repo = setup(tmp_path, JAVA)
    out = place(repo, build_answer("item_java-transfer_2", tmp_path,
                                   lambda a: a["signatures"].append("public void nope()")), check=1).stdout
    assert "'public void nope()' does not occur" in out


def test_place_twice_refused(tmp_path):
    repo = setup(tmp_path, JAVA)
    ans = build_answer("item_java-transfer_2", tmp_path)
    place(repo, ans)
    assert "ALREADY_DONE" in place(repo, ans, check=1).stdout


def test_place_parallel_disjoint(tmp_path):
    repo = setup(tmp_path, JAVA)
    a1, a2 = build_answer("item_java-transfer_1", tmp_path), build_answer("item_java-transfer_2", tmp_path)
    procs = [subprocess.Popen([sys.executable, str(SCRIPTS / "place.py"), "--repo", str(repo), "-i", str(a),
                               "--mode", "workflow"], stdout=subprocess.PIPE, text=True) for a in (a1, a2)]
    assert [p.wait() for p in procs] == [0, 0]
    assert len(common.done_items(repo)) == 2
    prov = common.read_jsonl(repo / ".convert" / "provenance.jsonl")
    assert len(prov) == 3                     # Account, AccountRepository, InsufficientFundsException


def test_place_unreadable(tmp_path):
    repo = setup(tmp_path, JAVA)
    assert "UNREADABLE" in place(repo, tmp_path / "none.json", check=2).stdout


def _has(code, call):
    import target_lang as T
    from core_place import contains
    return contains(T, T.code_tokens(code), call)


CALL = "cics.returnTask()"


def test_java_call_in_comment_or_string_does_not_count():
    assert not _has("// cics.returnTask();\n", CALL)
    assert not _has("/* cics.returnTask(); */ int x;", CALL)
    assert not _has('String s = "cics.returnTask()";', CALL)
    assert not _has('String s = """\n  cics.returnTask()\n  """;', CALL)
    assert not _has("char c = '\"'; // cics.returnTask()\n", CALL)
    assert _has("cics.returnTask();", CALL)
    assert _has("x();\n  cics . returnTask ( ) ;", CALL)


def test_java_call_over_lines_with_trailing_comma_counts():
    code = "cics.xctl(\n    \"A\",\n    area,\n);"
    assert _has(code, 'cics.xctl("A", area)')
    assert not _has(code, 'cics.xctl("B", area)')


def test_java_unclosed_fragment_does_not_raise():
    import target_lang as T
    assert T.code_tokens('a = "oops') == ["a", "=", '"oops']
    assert T.code_tokens("a /* open") == ["a"]


def test_java_signature_in_comment_does_not_count(tmp_path):
    repo = setup(tmp_path, JAVA)
    out = place(repo, build_answer("item_java-transfer_2", tmp_path, lambda a: (
        a["code"][0].update(text=a["code"][0]["text"] + "\n// public void ghost()\n"),
        a["signatures"].append("public void ghost()"))), check=1).stdout
    assert "'public void ghost()' does not occur" in out


def test_java_tokenizing_reports_where_it_stopped():
    import target_lang as T
    stop = []
    assert T.code_tokens("a = 1;\nb /* open\nc();", stop) == ["a", "=", "1", ";", "b"] and stop == [2]
    stop = []
    T.code_tokens('a = """\nx', stop)
    assert stop == [1]
    stop = []
    T.code_tokens("a(); /* closed */ b();", stop)
    assert stop == []


def test_java_one_unreadable_text_does_not_hide_calls_in_the_others():
    import target_lang as T
    from core_place import contains, read_main
    texts = [("A.java", "int x;\n/* never closed\n", True), ("B.java", "cics.xctl(\"A\", area);\n", True)]
    tokens, errs = read_main(T, texts)
    assert contains(T, tokens, 'cics.xctl("A", area)')
    assert errs == ["A.java: code not readable after line 2"]
