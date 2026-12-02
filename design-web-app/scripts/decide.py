"""Answer the questions of a design-web-app decisions.json for an unattended workflow, and record why.

  open   --design D                 list the open questions (JSON) and an OPEN line
  answer --design D --id Q --answer JSON --rule R --why TEXT [--flag]
                                    set one answer (true = accept the proposal; any other JSON replaces it)
  apply  --design D --rules FILE [--app-name NAME] [--skip RULE ...]
                                    answer every open question a standing rule of FILE settles (references/java-rules.json:
                                    the first rule whose `match` prefix fits the id and whose `when` holds); rules in
                                    --skip, and rules that leave a question open, leave it for the model or the review
  close  --design D                 accept every proposal still open (flagged: no rule settled it), set approved

Every answer is logged in <design>/decisions-log.json: {id, kind, answer, rule, why, flagged, accepted}, so the
review report and a person can see which standing rule (or the model) gave each answer and which were only flagged.
The design documents themselves are never edited: design-web-app approve.py applies the answers.
"""
import argparse
import json
import sys
from pathlib import Path


def load(design: str):
    f = Path(design) / "decisions.json"
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"decisions.json: cannot be read ({e})")
    if not isinstance(doc, dict) or doc.get("document") != "decisions" or not isinstance(doc.get("questions"), list):
        raise SystemExit("decisions.json: not a design-web-app decisions document")
    return f, doc


def save(f: Path, doc) -> None:
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(f)


def log(design: str, entry: dict) -> None:
    f = Path(design) / "decisions-log.json"
    try:
        items = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    items = [e for e in items if e.get("id") != entry["id"]] + [entry]
    save(f, items)


def cmd_open(a) -> int:
    _, doc = load(a.design)
    open_ = [{k: q.get(k) for k in ("id", "kind", "document", "path", "question", "proposal")}
             for q in doc["questions"] if q.get("answer") is None]
    print(json.dumps(open_, ensure_ascii=False, indent=1))
    print(f"OPEN: {len(open_)} of {len(doc['questions'])} questions")
    return 0


def cmd_answer(a) -> int:
    f, doc = load(a.design)
    try:
        value = json.loads(a.answer)
    except ValueError:
        print(f"ANSWER_REFUSED: {a.id}: --answer is not JSON (a text needs quotes: '\"My application\"')")
        return 1
    q = next((q for q in doc["questions"] if q.get("id") == a.id), None)
    if q is None:
        print(f"ANSWER_REFUSED: {a.id}: no such question")
        return 1
    if value is None:
        print(f"ANSWER_REFUSED: {a.id}: null leaves the question open")
        return 1
    if not a.rule or not a.why:
        print(f"ANSWER_REFUSED: {a.id}: --rule and --why are required (which standing rule, and the reason)")
        return 1
    accepted = value is True or value == q.get("proposal")
    q["answer"] = value
    save(f, doc)
    log(a.design, {"id": a.id, "kind": q.get("kind"), "answer": value, "rule": a.rule, "why": a.why,
                   "flagged": bool(a.flag), "accepted": accepted})
    print(f"ANSWERED: {a.id} ({'proposal accepted' if accepted else 'changed'}, rule {a.rule}"
          f"{', FLAGGED' if a.flag else ''})")
    return 0


def _holds(when: str, proposal) -> bool:
    if when == "any":
        return True
    if when == "null":
        return proposal is None
    if when == "field":
        return isinstance(proposal, str) and proposal != ""
    return proposal is not None          # "proposal"


def cmd_apply(a) -> int:
    f, doc = load(a.design)
    try:
        rules = json.loads(Path(a.rules).read_text(encoding="utf-8"))["rules"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"rules: {a.rules} cannot be read ({e})")
        return 1
    skip = set(a.skip or [])
    counts, left = {}, []
    for q in doc["questions"]:
        if q.get("answer") is not None:
            continue
        qid, proposal = str(q.get("id", "")), q.get("proposal")
        rule = next((r for r in rules
                     if any(qid == m or qid.startswith(m) for m in r.get("match", []))
                     and _holds(r.get("when", "any"), proposal)), None)
        do = rule.get("do") if rule else "open"
        if rule is None or rule["id"] in skip or do == "open" or (do == "app_name" and not a.app_name):
            left.append(qid)
            continue
        value = a.app_name if do == "app_name" else True
        q["answer"] = value
        log(a.design, {"id": qid, "kind": q.get("kind"), "answer": value, "rule": rule["id"],
                       "why": rule.get("text", ""), "flagged": False, "accepted": value is True})
        counts[rule["id"]] = counts.get(rule["id"], 0) + 1
    save(f, doc)
    by_rule = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"
    print(f"APPLIED: {sum(counts.values())} answered by rule ({by_rule}), {len(left)} left open")
    for i in left:
        print(f"LEFT: {i}")
    return 0


def cmd_close(a) -> int:
    f, doc = load(a.design)
    flagged = 0
    for q in doc["questions"]:
        if q.get("answer") is None:
            q["answer"] = True
            flagged += 1
            log(a.design, {"id": q["id"], "kind": q.get("kind"), "answer": True, "rule": "default",
                           "why": "no standing rule settled it: the proposal is kept for the review",
                           "flagged": True, "accepted": True})
    doc["approved"] = True
    save(f, doc)
    try:
        items = json.loads((Path(a.design) / "decisions-log.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    changed = sum(1 for e in items if not e.get("accepted"))
    flags = [e["id"] for e in items if e.get("flagged")]
    print(f"DECIDED: {len(doc['questions'])} questions, {changed} changed, {len(flags)} flagged, approved: true")
    for i in flags:
        print(f"FLAGGED: {i}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    for name in ("open", "answer", "apply", "close"):
        p = sub.add_parser(name)
        p.add_argument("--design")
        if name == "answer":
            p.add_argument("--id"); p.add_argument("--answer"); p.add_argument("--rule"); p.add_argument("--why")
            p.add_argument("--flag", action="store_true")
        if name == "apply":
            p.add_argument("--rules"); p.add_argument("--app-name"); p.add_argument("--skip", nargs="*")
    a = ap.parse_args(argv)
    if not a.cmd or not a.design:
        print("NEED_SETTINGS: open | answer | apply | close, with --design")
        return 2
    if a.cmd == "answer" and not (a.id and a.answer is not None):
        print("NEED_SETTINGS: answer needs --id and --answer")
        return 2
    if a.cmd == "apply" and not a.rules:
        print("NEED_SETTINGS: apply needs --rules")
        return 2
    try:
        return {"open": cmd_open, "answer": cmd_answer, "apply": cmd_apply, "close": cmd_close}[a.cmd](a)
    except SystemExit as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
