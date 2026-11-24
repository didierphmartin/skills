#!/usr/bin/env python3
"""Approve the design: apply the review's answers (design/decisions.json) to the drafts, write the final documents,
record their hashes and generate the API document.

    approve.py --model <export dir> --design <dir>

It refuses (exit 1, one `path: problem` line per problem, nothing written) while `approved` is false, while any
question is unanswered, when an answer cannot be applied, when an entry is still `decided_by: discovery-proposal`
after the answers, or when the final documents do not validate. Otherwise it writes
<design>/{resources,entities,screens,auth}.json (answers applied, the entries the answers decide `decided_by:
review`), <design>/decisions.json (`approved_hash`: the sha256 of each document's canonical JSON) and
<design>/openapi.yaml, and prints `APPROVED: ...`, `VALID: 5 documents` and `OPENAPI: ...`.
Exit 0 · 1 refused · 2 unreadable or missing input (`design: ...` / `model: ...` / `NEED_SETTINGS: ...`).

How each kind of answer is applied: references/documents.md, "Approval".
"""
import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import judgment  # noqa: E402
import openapi  # noqa: E402
import validate  # noqa: E402

DOCS = judgment.DOCS
KEY_PROPS = {"aid", "screen", "label", "does", "target"}


class Unreadable(Exception):
    pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Unreadable(f"{path} not found (run discover.py and the judgment first)")
    except (OSError, ValueError) as e:
        raise Unreadable(f"cannot read {path}: {e}")


def pointer(tokens):
    return "".join("/" + str(t).replace("~", "~0").replace("/", "~1") for t in tokens)


def walk_objects(node, path=""):
    """(pointer, dict) of every object inside node."""
    if isinstance(node, dict):
        yield path, node
        items = node.items()
    elif isinstance(node, list):
        items = enumerate(node)
    else:
        return
    for k, v in items:
        yield from walk_objects(v, f"{path}{pointer([k])}")


def role(q):
    """What a question decides, from its document and path (the answer is applied accordingly)."""
    t = judgment.tokens_of(q["path"])
    doc, kind = q["document"], q["kind"]
    if doc == "auth.json" and t == ["login"]:
        return "login"
    if doc == "auth.json" and t == ["access"]:
        return "access"
    if doc == "resources.json" and len(t) == 2 and t[0] == "not_available":
        return "not_available"
    if doc == "resources.json" and len(t) == 2 and t[0] == "messages" and kind == "condition":
        return "messages"
    if doc == "entities.json" and len(t) == 4 and t[0] == "entities" and t[2] == "decisions":
        return "table_decision"
    if doc == "screens.json" and len(t) == 4 and t[0] == "forms" and t[2] == "rules":
        return "rule"
    if kind == "grouping":
        return "merge"
    if kind == "name" and doc == "resources.json" and len(t) == 3 and t[0] == "resources" and t[2] == "name":
        return "resource_name"
    if kind == "name" and doc == "screens.json" and len(t) == 2 and t[0] == "forms":
        return "form"
    if doc == "resources.json" and len(t) == 5 and t[0] == "resources" and t[2] == "operations" and t[4] == "kind":
        return "kind"
    if doc == "resources.json" and len(t) == 3 and t[0] == "resources" and t[2] == "key":
        return "key"
    return "other"


class Approval:
    def __init__(self, drafts, decisions, model):
        self.docs = copy.deepcopy(drafts)
        self.docs["decisions.json"] = copy.deepcopy(decisions)
        self.model = model
        self.problems = []
        self.decided = []      # objects the answers decide (decided_by: review)

    @property
    def R(self):
        return self.docs["resources.json"]

    @property
    def S(self):
        return self.docs["screens.json"]

    @property
    def A(self):
        return self.docs["auth.json"]

    @property
    def D(self):
        return self.docs["decisions.json"]

    def bad(self, i, q, text):
        self.problems.append(f"decisions.json/questions/{i}: {q['id']}: {text}")

    # -- the whole run
    def run(self):
        D = self.D
        if D.get("approved") is not True:
            self.problems.append("decisions.json/approved: approved is false: a person sets it to true once every "
                                 "question is answered")
        for i, q in enumerate(D["questions"]):
            if q.get("answer") is None:
                self.problems.append(f"decisions.json/questions/{i}: {q['id']} is unanswered ({q['kind']}, "
                                     f"{q['document']}{q['path']})")
        if self.problems:
            return self.problems
        anchors = [self.anchor(q) for q in D["questions"]]
        for i, q in enumerate(D["questions"]):
            self.apply(i, q)
        if self.problems:
            return self.problems
        for i, q in enumerate(D["questions"]):
            q["path"] = self.repoint(q, anchors[i])
        for obj in self.decided:
            if "decided_by" in obj:
                obj["decided_by"] = "review"
        for name in DOCS:
            for path, obj in walk_objects(self.docs[name]):
                if obj.get("decided_by") == "discovery-proposal":
                    self.problems.append(f"{name}{path}: decided_by discovery-proposal: no answered question "
                                         f"decides it")
        if self.problems:
            return self.problems
        D["approved_hash"] = {name: validate.document_hash(self.docs[name]) for name in DOCS}
        lines = validate.validate_documents(self.docs, self.model)
        if lines:
            return ["after approval, the documents do not validate:"] + lines
        return []

    # -- question anchors: the entry a question is about, followed through the edits
    def anchor(self, q):
        doc = self.docs.get(q["document"])
        chain, node = [], doc
        tokens = judgment.tokens_of(q["path"])
        for n, t in enumerate(tokens):
            if isinstance(node, list) and t.isdigit() and int(t) < len(node):
                node = node[int(t)]
            elif isinstance(node, dict) and t in node:
                node = node[t]
            else:
                break
            if isinstance(node, dict):
                chain.append((n + 1, node))
        return tokens, chain

    def repoint(self, q, anchor):
        tokens, chain = anchor
        doc = self.docs[q["document"]]
        for depth, obj in reversed(chain):
            found = judgment.find_path(doc, obj)
            if found is not None:
                tail = tokens[depth:] if depth == chain[-1][0] else []
                path = found + pointer(tail)
                if validate._pointer_exists(doc, path):
                    return path
                return found
        return q["path"] if validate._pointer_exists(doc, q["path"]) else ""

    def target(self, q):
        return judgment.resolve(self.docs.get(q["document"]), q["path"])

    def owner(self, q):
        """The nearest object on the question's path that carries decided_by."""
        _, chain = self.anchor(q)
        for _, obj in reversed(chain):
            if "decided_by" in obj:
                return obj
        return None

    # -- applying one answer
    def apply(self, i, q):
        answer, proposal = q["answer"], q.get("proposal")
        accepted = answer is True or answer == proposal
        value = proposal if accepted else answer
        r = role(q)
        before = len(self.problems)
        getattr(self, f"apply_{r}")(i, q, value, accepted)
        if len(self.problems) == before:
            if r == "messages":
                ids = set((proposal or {}).get("messages") or []) if isinstance(proposal, dict) else set()
                self.decided += [m for m in self.R["messages"] if m["id"] in ids]
            elif r == "access":
                self.decided += list(self.A.get("access") or [])
            else:
                own = self.owner(q)
                if own is not None:
                    self.decided.append(own)

    def cannot(self, i, q, why=""):
        self.bad(i, q, "approve.py cannot apply an answer other than the proposal to this question"
                 + (f" ({why})" if why else "") + ": answer true to accept the proposal")

    def apply_other(self, i, q, value, accepted):
        t = self.target(q)
        if isinstance(value, dict) and "aid" in value and "does" in value and isinstance(t, dict) \
                and "keys" in t and "programs" in t:
            self.set_key(i, q, t, value)
        elif not accepted:
            self.cannot(i, q)

    def set_key(self, i, q, form, value):
        extra = sorted(set(value) - KEY_PROPS)
        if extra:
            self.bad(i, q, f"{', '.join(extra)}: no key property in screens.json (a key has {sorted(KEY_PROPS)}): "
                           f"answer with a key the documents can hold")
            return
        keys = [k for k in form["keys"] if k["aid"] == value["aid"]
                and (value.get("screen") is None or k.get("screen") in (None, value["screen"]))]
        if not keys:
            self.bad(i, q, f"the form {form['name']} has no key {value['aid']}"
                           + (f" on {value['screen']}" if value.get("screen") else ""))
            return
        if value["does"] is None:
            form["keys"] = [k for k in form["keys"] if all(k is not x for x in keys)]
            return
        if value["does"] not in judgment.KEY_DOES:
            self.bad(i, q, f"does {value['does']!r} is not one of {judgment.KEY_DOES}")
            return
        for k in keys:
            if value.get("label"):
                k["label"] = value["label"]
            k["does"] = value["does"]
            k["target"] = value.get("target")

    def apply_merge(self, i, q, value, accepted):
        if not accepted:
            self.cannot(i, q, "the forms are merged or kept apart by the judgment, place.py")

    def apply_not_available(self, i, q, value, accepted):
        if not accepted and not (isinstance(value, dict) and value.get("keep") is True
                                 and all(value.get(k) == (q["proposal"] or {}).get(k)
                                         for k in ("operations", "forms") if k in value)):
            self.cannot(i, q, "removing the operations and forms that reach a blocked command is not done at "
                              "approval")

    def apply_table_decision(self, i, q, value, accepted):
        d = self.target(q)
        if not isinstance(value, str) or not value.strip():
            self.bad(i, q, "the answer is the decision's choice (text)")
            return
        d["choice"] = value

    def apply_rule(self, i, q, value, accepted):
        rule = self.target(q)
        if value is False or (isinstance(value, dict) and value.get("keep") is False):
            for f in self.S["forms"]:
                f["rules"] = [r for r in f["rules"] if r is not rule]
            return
        if isinstance(value, dict) and value.get("keep") is True:
            if value.get("description") and rule["kind"] == "custom":
                rule["params"]["description"] = value["description"]
            return
        if not accepted:
            self.cannot(i, q, "a rule is kept (true, {keep: true, description?}) or dropped ({keep: false})")

    def apply_resource_name(self, i, q, value, accepted):
        res = judgment.resolve(self.R, "/" + "/".join(judgment.tokens_of(q["path"])[:2]))
        if not isinstance(value, str) or not judgment.NAME.match(value):
            self.bad(i, q, f"{value!r} is no name (lower case letters, digits, _)")
            return
        if value != res["name"]:
            if any(r["name"] == value for r in self.R["resources"]):
                self.bad(i, q, f"a resource is already named {value}")
                return
            rename_resource(self.docs, res["name"], value)

    def apply_key(self, i, q, value, accepted):
        res = judgment.resolve(self.R, "/" + "/".join(judgment.tokens_of(q["path"])[:2]))
        if not isinstance(value, str):
            self.bad(i, q, "the answer is the key field (a field id of the record)")
            return
        res["key"] = value
        for e in self.docs["entities.json"]["entities"]:
            if e["store"] == res["store"] and e["record"] == res["record"]:
                col = next((c["name"] for c in e["columns"] if c["field"] == value), None)
                if col is None:
                    self.bad(i, q, f"{value} is no column of the table {e['table']}")
                    return
                e["primary_key"] = [col]

    def apply_kind(self, i, q, value, accepted):
        t = judgment.tokens_of(q["path"])
        res = self.R["resources"][int(t[1])]
        op = res["operations"][int(t[3])]
        if value not in judgment.OP_KINDS:
            self.bad(i, q, f"{value!r} is not one of {judgment.OP_KINDS}")
            return
        ref = f"{res['name']}.{op['name']}"
        op["kind"] = value
        for f in self.S["forms"]:
            for e in f["entries"]:
                if e["operation"] == ref:
                    e["kind"] = discover.ENTRY_KIND[value]

    def apply_form(self, i, q, value, accepted):
        form = self.target(q)
        if not isinstance(value, dict) or set(value) - {"name", "title", "labels", "keys"}:
            self.bad(i, q, "the answer is {name?, title?, labels?, keys?}")
            return
        if "name" in value and value["name"] != form["name"]:
            if not judgment.NAME.match(str(value["name"])) or any(f["name"] == value["name"]
                                                                  for f in self.S["forms"]):
                self.bad(i, q, f"{value['name']!r} is no free form name")
                return
            rename_form(self.docs, form["name"], value["name"])
        if value.get("title"):
            form["title"] = value["title"]
        labels = value.get("labels") or {}
        known = {x["name"] for x in form["fields"]} | {c["name"] for x in form["lists"] for c in x["columns"]}
        for name in sorted(set(labels) - known):
            self.bad(i, q, f"labels: {name} is no field or list column of the form")
        for x in form["fields"] + [c for x in form["lists"] for c in x["columns"]]:
            if x["name"] in labels:
                x["label"] = labels[x["name"]]
        for aid, k in (value.get("keys") or {}).items():
            if not isinstance(k, dict):
                self.bad(i, q, f"keys: {aid} is {{label, does, target}}")
                continue
            self.set_key(i, q, form, {"aid": aid, "label": k.get("label"), "does": k.get("does"),
                                      "target": k.get("target")})

    def apply_messages(self, i, q, value, accepted):
        if accepted:
            return
        mine = {m["id"]: m for m in self.R["messages"]
                if m["id"] in set(((q.get("proposal") or {}).get("messages")) or [])}
        if not isinstance(value, list):
            self.bad(i, q, "the answer is the program's messages: [{id, keep, condition, operations, forms}]")
            return
        drop = set()
        for x in value:
            m = mine.get(x.get("id")) if isinstance(x, dict) else None
            if m is None:
                self.bad(i, q, f"{x!r}: no message of this question")
                continue
            if x.get("keep") is False:
                drop.add(m["id"])
                continue
            for k in ("condition", "operations", "forms"):
                if k in x:
                    m[k] = x[k]
        self.R["messages"] = [m for m in self.R["messages"] if m["id"] not in drop]

    def apply_login(self, i, q, value, accepted):
        prop = q.get("proposal")
        if value is False or (accepted and isinstance(prop, dict) and "login" in prop and prop["login"] is None):
            remove_login(self.docs)
            return
        if accepted and isinstance(prop, dict) and "choose_one_of" in prop:
            self.bad(i, q, "the proposal lists candidates: no login form is chosen by accepting it")
            return
        if not accepted:
            self.cannot(i, q, "the login form is the drafted one (true) or none (false); another program as the "
                              "login form is drafted by discover.py, not at approval")

    def apply_access(self, i, q, value, accepted):
        if accepted:
            return
        login = self.A.get("login")
        roles = {r["name"] for r in (login or {}).get("roles") or []}
        if not isinstance(value, list) or not all(isinstance(x, dict) and set(x) == {"role", "forms"}
                                                  for x in value):
            self.bad(i, q, "the answer is [{role, forms}]")
            return
        forms = {f["name"]: f for f in self.S["forms"]}
        old = {a["role"]: a for a in self.A.get("access") or []}
        access = []
        for x in value:
            if x["role"] not in roles:
                self.bad(i, q, f"{x['role']} is no role of the login")
                continue
            unknown = [f for f in x["forms"] if f not in forms]
            if unknown:
                self.bad(i, q, f"{', '.join(unknown)}: no form")
                continue
            ops = judgment.dedupe(e["operation"] for f in x["forms"] for e in forms[f]["entries"])
            base = old.get(x["role"]) or {"model_ids": q["model_ids"], "evidence": q["evidence"]}
            access.append({"role": x["role"], "forms": list(x["forms"]), "operations": ops,
                           "model_ids": base["model_ids"], "evidence": base["evidence"], "decided_by": "review"})
        self.A["access"] = access


# ------------------------------------------------------------------------------------------- renames and removals

def _renamed(docs, fix_refs):
    for name in DOCS:
        _walk_refs(docs[name], fix_refs)
    for q in docs["decisions.json"]["questions"]:
        _walk_refs(q.get("proposal"), fix_refs)


def _walk_refs(node, fix):
    if isinstance(node, dict):
        for k, v in list(node.items()):
            got = fix(node, k, v)
            if got is not None:
                node[k] = got
            else:
                _walk_refs(v, fix)
    elif isinstance(node, list):
        for v in node:
            _walk_refs(v, fix)


def rename_resource(docs, old, new):
    """Every opRef `<old>.<op>` becomes `<new>.<op>`; the resource and the forms on it are renamed."""
    def ref(x):
        return f"{new}.{x.split('.', 1)[1]}" if isinstance(x, str) and x.startswith(old + ".") else x

    def fix(node, k, v):
        if k in ("operation", "uses_version") and isinstance(v, str):
            return ref(v)
        if k == "operations" and isinstance(v, list) and all(isinstance(x, str) for x in v):
            return [ref(x) for x in v]
        return None
    for r in docs["resources.json"]["resources"]:
        if r["name"] == old:
            r["name"] = new
    for f in docs["screens.json"]["forms"]:
        if f["resource"] == old:
            f["resource"] = new
    _renamed(docs, fix)


def rename_form(docs, old, new):
    """Every reference to the form `old` (navigation, key targets, messages, blocked commands, login, access)."""
    for f in docs["screens.json"]["forms"]:
        if f["name"] == old:
            f["name"] = new
        for k in f["keys"]:
            if k["does"] == "navigate" and k["target"] == old:
                k["target"] = new
        for n in f["navigation"]:
            if n["to"] == old:
                n["to"] = new

    def fix(node, k, v):
        if k == "form" and v == old:
            return new
        if k == "forms" and isinstance(v, list) and all(isinstance(x, str) for x in v):
            return [new if x == old else x for x in v]
        return None
    _renamed(docs, fix)


def remove_login(docs):
    """No login form: no page and no API call is authenticated (documents.md, auth.json)."""
    A = docs["auth.json"]
    login = A.get("login")
    A["login"], A["claims"], A["access"] = None, [], []
    A["session"] = {"scope": "browser_tab", "claim": None}
    for f in docs["screens.json"]["forms"]:
        if f["kind"] == "login":
            f["kind"] = "form"
    for e in docs["entities.json"]["entities"]:
        for c in e["columns"]:
            if c.get("role") == "password_hash":
                c.pop("role")
    return login


# ------------------------------------------------------------------------------------------- the command

def dump(doc):
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", help="the codemap model export folder")
    ap.add_argument("--design", help="the design folder (drafts in <design>/draft, decisions.json beside them)")
    a = ap.parse_args(argv)
    missing = [f"--{k}" for k in ("model", "design") if not getattr(a, k)]
    if missing:
        print(f"NEED_SETTINGS: {', '.join(missing)}")
        return 2
    design = Path(a.design)
    try:
        model = validate.Model(a.model)
        ex = discover.Export(a.model)
    except (validate.ModelError, discover.InputError) as e:
        print(f"model: {e}")
        return 2
    try:
        drafts = {name: read_json(design / "draft" / name) for name in DOCS}
        decisions = read_json(design / "decisions.json")
    except Unreadable as e:
        print(f"design: {e}")
        return 2
    # the drafts as discovery and the judgment left them must hold (decisions read as not yet approved)
    as_draft = {**copy.deepcopy(drafts),
                "decisions.json": {**copy.deepcopy(decisions), "approved": False, "approved_hash": None}}
    lines = validate.validate_documents(as_draft, model, draft=True)
    if lines:
        print("the drafts do not validate (run validate.py --draft):")
        for line in lines:
            print(line)
        return 1
    ap_ = Approval(drafts, decisions, model)
    problems = ap_.run()
    for line in problems:
        print(line)
    if problems:
        return 1
    api = openapi.generate(ap_.docs, ex)
    for name in [*DOCS, "decisions.json"]:
        (design / name).write_text(dump(ap_.docs[name]), encoding="utf-8")
    (design / "openapi.yaml").write_text(openapi.dump(api), encoding="utf-8")
    answered = len(ap_.D["questions"])
    print(f"APPROVED: {len(DOCS)} documents, {answered} answers applied, "
          f"{len({id(x) for x in ap_.decided})} entries decided by review")
    print("VALID: 5 documents")
    print(f"OPENAPI: {design / 'openapi.yaml'} ({len(api['paths'])} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
