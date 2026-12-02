import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import decide  # noqa: E402


def design(tmp_path):
    doc = {"document": "decisions", "approved": False, "questions": [
        {"id": "application_name", "kind": "name", "document": "resources.json", "path": "", "question": "name?",
         "proposal": "carddemo", "answer": None},
        {"id": "bytes_x_filler", "kind": "other", "document": "entities.json", "path": "/entities/0",
         "question": "bytes?", "proposal": {"sql": "bytes", "length": 3}, "answer": None},
        {"id": "kept", "kind": "other", "document": "auth.json", "path": "", "question": "q", "proposal": 1,
         "answer": True}]}
    (tmp_path / "decisions.json").write_text(json.dumps(doc))
    return str(tmp_path)


def read(d):
    return json.loads((Path(d) / "decisions.json").read_text()), json.loads((Path(d) / "decisions-log.json").read_text())


def test_open_lists_only_unanswered(tmp_path, capsys):
    d = design(tmp_path)
    assert decide.main(["open", "--design", d]) == 0
    out = capsys.readouterr().out
    assert "OPEN: 2 of 3 questions" in out
    assert '"kept"' not in out


def test_answer_changes_and_logs_rule(tmp_path, capsys):
    d = design(tmp_path)
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", '"CardDemo"',
                        "--rule", "N1", "--why", "app_name setting"]) == 0
    doc, log = read(d)
    assert doc["questions"][0]["answer"] == "CardDemo"
    assert log == [{"id": "application_name", "kind": "name", "answer": "CardDemo", "rule": "N1",
                    "why": "app_name setting", "flagged": False, "accepted": False}]
    assert "changed, rule N1" in capsys.readouterr().out


def test_answer_needs_rule_why_and_json(tmp_path, capsys):
    d = design(tmp_path)
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "CardDemo",
                        "--rule", "N1", "--why", "w"]) == 1
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "true",
                        "--rule", "", "--why", "w"]) == 1
    assert decide.main(["answer", "--design", d, "--id", "nope", "--answer", "true", "--rule", "R", "--why", "w"]) == 1
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "null",
                        "--rule", "R", "--why", "w"]) == 1
    doc = json.loads((Path(d) / "decisions.json").read_text())
    assert doc["questions"][0]["answer"] is None


def test_close_flags_the_rest_and_approves(tmp_path, capsys):
    d = design(tmp_path)
    decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "true", "--rule", "N1", "--why", "w"])
    assert decide.main(["close", "--design", d]) == 0
    doc, log = read(d)
    assert doc["approved"] is True and all(q["answer"] is not None for q in doc["questions"])
    assert doc["questions"][2]["answer"] is True                       # an answer already given is kept
    assert [e["id"] for e in log if e["flagged"]] == ["bytes_x_filler"]
    out = capsys.readouterr().out
    assert "DECIDED: 3 questions, 0 changed, 1 flagged, approved: true" in out and "FLAGGED: bytes_x_filler" in out


def test_bad_file_and_argv(tmp_path, capsys):
    assert decide.main(["open", "--design", str(tmp_path)]) == 1
    assert decide.main(["open"]) == 2


RULES = Path(__file__).resolve().parent.parent / "references" / "java-rules.json"


def java_design(tmp_path):
    qs = [("application_name", "x"), ("name_form_reg_jsp", "reg_jsp"), ("merge_register", {"forms": ["a", "b"]}),
          ("param_buy_mode", "request.mode"), ("param_buy_user", None), ("key_orders", "cls:A#id"),
          ("key_items", None), ("bean_page_x", None), ("kind_orders_buy", "action"), ("already", 1)]
    doc = {"document": "decisions", "approved": False, "questions": [
        {"id": i, "kind": "other", "document": "screens.json", "path": "", "question": "q?", "proposal": p,
         "answer": (True if i == "already" else None)} for i, p in qs]}
    (tmp_path / "decisions.json").write_text(json.dumps(doc))
    return str(tmp_path)


def test_apply_answers_what_the_rules_settle(tmp_path, capsys):
    d = java_design(tmp_path)
    assert decide.main(["apply", "--design", d, "--rules", str(RULES), "--app-name", "My App", "--skip", "N2"]) == 0
    doc, log = read(d)
    ans = {q["id"]: q["answer"] for q in doc["questions"]}
    assert ans["application_name"] == "My App"                         # N1: the app_name setting
    assert ans["merge_register"] is True and ans["kind_orders_buy"] is True and ans["param_buy_mode"] is True
    assert ans["key_orders"] is True                                   # D3: the proposal names a field
    for left in ("name_form_reg_jsp", "param_buy_user", "key_items", "bean_page_x"):
        assert ans[left] is None                                       # skipped N2, null proposals, rule Z
    assert {e["id"]: e["rule"] for e in log}["merge_register"] == "G1"
    out = capsys.readouterr().out
    assert "APPLIED: 5 answered by rule" in out and "4 left open" in out and "LEFT: name_form_reg_jsp" in out


def test_apply_without_app_name_leaves_n1_open(tmp_path, capsys):
    d = java_design(tmp_path)
    assert decide.main(["apply", "--design", d, "--rules", str(RULES)]) == 0
    doc, _ = read(d)
    ans = {q["id"]: q["answer"] for q in doc["questions"]}
    assert ans["application_name"] is None and ans["name_form_reg_jsp"] is True   # N2 not skipped: accepted


def test_apply_needs_rules(tmp_path, capsys):
    d = java_design(tmp_path)
    assert decide.main(["apply", "--design", d]) == 2
    assert decide.main(["apply", "--design", d, "--rules", str(tmp_path / "none.json")]) == 1
