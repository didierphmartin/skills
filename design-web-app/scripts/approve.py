#!/usr/bin/env python3
"""Approve the design: apply the review's answers (design/decisions.json) to the drafts, write the final documents,
record their hashes and generate the API document.

    approve.py --model <export dir> --design <dir> [--project <dir>]

It refuses (exit 1, one `path: problem` line per problem, nothing written) while `approved` is false, while any
question is unanswered, when an answer cannot be applied (it says what to re-run instead), when an entry is still
`decided_by: discovery-proposal` after the answers, or when the final documents do not validate. Otherwise it
writes <design>/{resources,entities,screens,auth}.json (answers applied, the entries the answers decide
`decided_by: review`), <design>/decisions.json (`approved_hash`: the sha256 of each document's canonical JSON,
openapi.yaml's included (read as data: R41); each question keeps its draft `path`, and gets `final_path` when its
entry moved) and <design>/openapi.yaml, and prints `APPROVED: ...`, `VALID: 5 documents` and `OPENAPI: ...` (and
a `NOTE: ...` line for each operation the approval renames to its kind). `--project` (the converted project) is needed
only when an answer chooses another program as the login form (its login is drafted again from the model).
Exit 0 · 1 refused · 2 unreadable or missing input (`design: ...` / `model: ...` / `NEED_SETTINGS: ...`).

How each kind of answer is applied: references/documents.md, "Approval".
"""
import argparse
import copy
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import judgment  # noqa: E402
import openapi  # noqa: E402
import validate  # noqa: E402

DOCS = judgment.DOCS
KEY_PROPS = {"aid", "screen", "label", "does", "target", "then"}
APP_NAME = discover.APP_NAME
CANONICAL = ["list", "create", "read", "update", "delete"]
RERUN = "re-run discover.py (and the judgment) with this decision as input"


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
    if q["id"] == APP_NAME:
        return "application_name"
    # page variant (Java source): an endpoint_* question is about a form's entry or a web routine, whatever its path
    if q["id"].startswith("endpoint_"):
        return "endpoint"
    if doc == "screens.json" and len(t) == 3 and t[0] == "forms" and t[2] == "admin":
        return "admin"
    if doc == "resources.json" and len(t) == 2 and t[0] == "left_out":
        return "left_out"
    if doc == "resources.json" and len(t) == 8 and t[0] == "resources" and t[2] == "operations" \
            and t[4:6] == ["call", "params"] and t[7] == "from":
        return "param"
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
    if doc == "entities.json" and len(t) == 5 and t[0] == "entities" and t[2] == "columns" and t[4] == "type":
        return "column_type"
    if doc == "entities.json" and len(t) == 5 and t[0] == "entities" and t[2] == "paths" and t[4] == "unique":
        return "path_unique"
    if doc == "entities.json" and len(t) == 3 and t[0] == "entities" and t[2] == "primary_key":
        return "table_key"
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
    if judgment.is_message_values(q):
        return "message_values"
    if doc == "resources.json" and len(t) == 5 and t[0] == "jobs" and (t[2], t[4]) in (("steps", "run"),
                                                                                    ("datasets", "bind")):
        return "job"
    return "other"


class Approval:
    def __init__(self, drafts, decisions, model, ex, project=None, design=None):
        self.design = design   # the design folder (its judgment/ records), when known
        self.docs = copy.deepcopy(drafts)
        self.docs["decisions.json"] = copy.deepcopy(decisions)
        self.model, self.ex, self.project = model, ex, project
        self.problems = []
        self.notes = []        # what the approval did that no answer said (NOTE lines)
        self.api = None        # the API document (openapi.yaml), once approved
        self.decided = []      # objects the answers decide (decided_by: review)
        self.pre = []          # per question, resolved before any answer is applied: (tokens, chain of objects)
        self.cur = None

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
        self.pre = [self.anchor(q) for q in D["questions"]]
        for i, q in enumerate(D["questions"]):
            self.cur = i
            self.apply(i, q)
        if self.problems:
            return self.problems
        self.drop_unlinked()
        self.notes += normalize_operations(self.docs)
        for i, q in enumerate(D["questions"]):
            final = self.repoint(q, self.pre[i])
            if final != q["path"]:
                q["final_path"] = final
            else:
                q.pop("final_path", None)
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
        D["approved_hash"]["openapi.yaml"] = "0" * 64      # until the API document is generated and hashed below
        lines = validate.validate_documents(self.docs, self.model, api=False)
        if lines:
            return ["after approval, the documents do not validate:"] + lines
        # R41: the API document joins the approval, hashed as it is read back from openapi.yaml
        self.api = openapi.generate(self.docs, self.ex)
        api = yaml.safe_load(openapi.dump(self.api))
        D["approved_hash"]["openapi.yaml"] = validate.document_hash(api)
        lines = validate.validate_documents(self.docs, self.model, api=api)
        if lines:
            return ["after approval, the API document does not validate:"] + lines
        return []

    # -- question anchors: the entry a question is about, resolved on the drafts and followed through the edits
    def anchor(self, q):
        chain, node = [], self.docs.get(q["document"])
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
                return path if validate._pointer_exists(doc, path) else found
        return q["path"] if validate._pointer_exists(doc, q["path"]) else ""

    def entry(self):
        """The deepest object on the current question's draft path (resolved before any answer was applied)."""
        _, chain = self.pre[self.cur]
        return chain[-1][1] if chain else None

    def target(self, q):
        """The value at the current question's path: the entry, or the entry's key the path ends with."""
        tokens, chain = self.pre[self.cur]
        if not chain:
            return None
        depth, obj = chain[-1]
        rest = tokens[depth:]
        return obj if not rest else judgment.resolve(obj, pointer(rest))

    def owner(self):
        """The nearest object on the question's path that carries decided_by."""
        _, chain = self.pre[self.cur]
        for _, obj in reversed(chain):
            if "decided_by" in obj:
                return obj
        return None

    def ancestor(self, kind_key):
        """The object on the current question's path right under the document's `kind_key` list."""
        tokens, chain = self.pre[self.cur]
        for depth, obj in chain:
            if depth == 2 and tokens[0] == kind_key:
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
            elif r in ("access", "login"):
                self.decided += list(self.A.get("access") or []) + ([self.A["login"]] if self.A.get("login") else [])
            else:
                own = self.owner()
                if own is not None:
                    self.decided.append(own)

    def cannot(self, i, q, why=""):
        self.bad(i, q, "approve.py cannot apply this answer" + (f" ({why})" if why else "")
                 + f": answer true to accept the proposal, or {RERUN}")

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
        then = value.get("then")
        if isinstance(then, str):
            then = {"does": then, "target": None}
        if then is not None and (not isinstance(then, dict) or then.get("does") not in ("back", "navigate")):
            self.bad(i, q, "then is {does: back | navigate, target: a form or null}")
            return
        for k in keys:
            if value.get("label"):
                k["label"] = value["label"]
            k["does"] = value["does"]
            k["target"] = value.get("target")
            if then is not None:
                k["then"] = {"does": then["does"], "target": then.get("target")}
            else:
                k.pop("then", None)

    # -- grouping: one form or several
    def apply_application_name(self, i, q, value, accepted):
        if not isinstance(value, str) or not value.strip():
            self.bad(i, q, "the answer is the application's name (text)")

    def apply_merge(self, i, q, value, accepted):
        prop = q.get("proposal") if isinstance(q.get("proposal"), dict) else {}
        if value is True or (accepted and isinstance(value, dict) and "merge" not in value):
            value = {"merge": True}
        elif value is False:
            value = {"merge": False}
        if not isinstance(value, dict) or not isinstance(value.get("merge"), bool) \
                or set(value) - {"merge", "name", "title", "why", "evidence"}:
            self.bad(i, q, "the answer is true / false or {merge: true | false, name?, title?}")
            return
        if "pages" in prop:
            self.merge_page_forms(i, q, prop, value)
            return
        programs = prop.get("programs") or [m for m in q["model_ids"] if m in self.model.units]
        named = prop.get("forms") or []
        forms = [f for f in self.S["forms"] if set(f["programs"]) & set(programs) or f["name"] in named]
        if value["merge"]:
            if len(forms) > 1:
                self.merge_forms(i, q, forms, value)
            return
        if len(forms) == 1 and len(set(forms[0]["programs"]) & set(programs)) > 1:
            self.bad(i, q, f"the programs are one form ({forms[0]['name']}) already: keeping them apart means "
                           f"judging them again (move their design/judgment records away and place them with "
                           f"place.py), not approving")

    def merge_forms(self, i, q, forms, value):
        keep = forms[0]
        name = value.get("name") or keep["name"]
        if not judgment.NAME.match(name) or any(f["name"] == name and f not in forms for f in self.S["forms"]):
            self.bad(i, q, f"{name!r} is no free form name")
            return
        entry_of = {f["name"]: (f["entries"][0]["name"] if f["entries"] else None) for f in forms}
        for f in forms:
            if len(f["screens"]) == 1:
                for k in f["keys"] + f["rules"]:
                    if k.get("screen") is None:
                        k["screen"] = f["screens"][0]
        for key in ("programs", "screens", "model_ids", "evidence"):
            keep[key] = judgment.dedupe([x for f in forms for x in f[key]])
        for key in ("sections", "fields", "lists", "entries", "keys", "rules", "navigation"):
            keep[key] = [x for f in forms for x in f[key]]
        chained = judgment.dedupe(u for f in forms for u in f.get("first_failure_only") or [])
        if chained:
            keep["first_failure_only"] = chained
        keep["resource"] = next((f["resource"] for f in forms if f["resource"]), None)
        if value.get("title"):
            keep["title"] = value["title"]
        old_names = [f["name"] for f in forms]
        for g in self.S["forms"]:
            if g not in forms:
                for n in g["navigation"]:
                    if n["to"] in old_names and n["to"] != keep["name"] and n.get("entry") is None:
                        n["entry"] = entry_of[n["to"]]
        self.S["forms"] = [f for f in self.S["forms"] if f is keep or f not in forms]
        for old in old_names:
            if old != name:
                rename_form(self.docs, old, name)
        keep["name"] = name
        nav = []
        for n in keep["navigation"]:
            if n["to"] == name or any(n["to"] == x["to"] and n["label"] == x["label"] for x in nav):
                continue
            nav.append(n)
        keep["navigation"] = nav
        for g in self.S["forms"]:
            nav, seen = [], set()
            for n in g["navigation"]:      # one item per target (the merged forms' items lead to one page)
                if n["to"] == g["name"] or (n["to"], n.get("entry")) in seen:
                    continue
                seen.add((n["to"], n.get("entry")))
                nav.append(n)
            g["navigation"] = nav
        for m in self.R["messages"]:
            m["forms"] = judgment.dedupe(m["forms"])
        for a in self.A.get("access") or []:
            a["forms"] = judgment.dedupe(a["forms"])

    # -- page variant (Java source)
    def merge_page_forms(self, i, q, prop, value):
        """A page grouping: discovery's (`merge_<form>`, {pages, operations}: the pages are one form in the draft
        already) or the judgment's (`merge_<form>_<form>`, {forms, pages, operations}: the forms named are joined).
        Forms are looked up by name when the answer is applied, so a merge overlapping one applied before it (a
        form merged away is renamed everywhere, proposals included) joins what is left: one form per group."""
        if "forms" not in prop:
            pages = set(prop["pages"])
            holding = [f for f in self.S["forms"] if pages & set(f["screens"])]
            if not value["merge"] and len(holding) == 1 and len(pages & set(holding[0]["screens"])) > 1:
                self.bad(i, q, f"the pages are one form ({holding[0]['name']}) already: keeping them apart means "
                               f"judging them again ({RERUN}), not approving")
            elif value["merge"] and (value.get("name") or value.get("title")) and len(holding) == 1:
                self.merge_pages(i, q, holding, value)
            return
        if not value["merge"]:
            return
        named = list(dict.fromkeys(prop["forms"]))
        forms = [f for n in named for f in self.S["forms"] if f["name"] == n]
        missing = [n for n in named if not any(f["name"] == n for f in self.S["forms"])]
        if missing:
            self.bad(i, q, f"{', '.join(missing)}: no form")
            return
        if len(forms) > 1 or value.get("name") or value.get("title"):
            self.merge_pages(i, q, forms, value)

    def merge_pages(self, i, q, forms, value):
        """Page forms joined into the first: its place and name (or the answer's), pages, web classes, fields,
        lists, rules and navigation joined; one entry per operation (an entry of the others running the same
        operation is the kept one's: the buttons and row actions naming it follow); every reference to the merged
        forms names the kept one."""
        keep = forms[0]
        name = value.get("name") or keep["name"]
        if not judgment.NAME.match(name) or any(f["name"] == name and f not in forms for f in self.S["forms"]):
            self.bad(i, q, f"{name!r} is no free form name")
            return
        entries, by_op, names, rename = [], {}, set(), {}
        for f in forms:
            for e in f["entries"]:
                if e["operation"] is not None and e["operation"] in by_op:
                    rename[(f["name"], e["name"])] = by_op[e["operation"]]
                    continue
                new = discover.unique(e["name"], names)
                entries.append({**e, "name": new})
                rename[(f["name"], e["name"])] = new
                if e["operation"] is not None:
                    by_op[e["operation"]] = new
        actions = []
        for f in forms:
            for a in f.get("actions") or []:
                a = {**a, "entry": rename.get((f["name"], a["entry"]), a["entry"])}
                if (a["label"], a["entry"], a.get("then")) not in [(x["label"], x["entry"], x.get("then"))
                                                                    for x in actions]:
                    actions.append(a)
        lists, lnames = [], set()
        for f in forms:
            for lst in f["lists"]:
                lists.append({**lst, "name": discover.unique(lst["name"], lnames)})
        # row actions open an entry of a form (named before the rename below): the merged form's entry now
        for lst in lists + [x for g in self.S["forms"] if g not in forms for x in g["lists"]]:
            for ra in lst.get("actions") or []:
                if (ra["form"], ra["entry"]) in rename:
                    ra["entry"] = rename[(ra["form"], ra["entry"])]
        for key in ("programs", "screens", "model_ids", "evidence"):
            keep[key] = judgment.dedupe([x for f in forms for x in f[key]])
        for key in ("sections", "fields", "rules", "navigation"):
            keep[key] = [x for f in forms for x in f[key]]
        keep["entries"], keep["actions"], keep["lists"] = entries, actions, lists
        if any(f.get("admin") for f in forms):
            keep["admin"] = True
        if any(f["kind"] == "form" for f in forms):
            keep["kind"] = "form"
        resources = [e["operation"].split(".", 1)[0] for e in entries if e["operation"]]
        keep["resource"] = max(dict.fromkeys(resources), key=resources.count) if resources else \
            next((f["resource"] for f in forms if f["resource"]), None)
        if value.get("title"):
            keep["title"] = value["title"]
        old_names = [f["name"] for f in forms]
        self.S["forms"] = [f for f in self.S["forms"] if f is keep or f not in forms]
        for old in old_names:
            if old != name:
                rename_form(self.docs, old, name)
        keep["name"] = name
        for g in self.S["forms"]:
            nav, seen = [], set()
            for n in g["navigation"]:      # one item per label and target; none to the form itself
                if n["to"] == g["name"] or (n["label"], n["to"]) in seen:
                    continue
                seen.add((n["label"], n["to"]))
                nav.append(n)
            g["navigation"] = nav
        for m in self.R["messages"]:
            m["forms"] = judgment.dedupe(m["forms"])
        for n in self.R["not_available"]:
            n["forms"] = judgment.dedupe(n["forms"])

    def apply_admin(self, i, q, value, accepted):
        """admin_<form>: true keeps the form marked admin (v1 shows it like any form), false unmarks it."""
        form = self.ancestor("forms")
        if not isinstance(value, bool) or form is None:
            self.bad(i, q, "the answer is true (an administration page) or false")
            return
        form["admin"] = value

    def apply_left_out(self, i, q, value, accepted):
        """left_out_<page>: accepting leaves the page out; keeping it needs a form drafted for it (re-run)."""
        if not accepted:
            self.cannot(i, q, "a page left out is kept as a form only by drafting it again")

    def operation_at(self):
        """(resource, operation) on the current question's path."""
        res = self.ancestor("resources")
        _, chain = self.pre[self.cur]
        op = next((obj for depth, obj in chain if depth == 4), None)
        return res, op

    def apply_param(self, i, q, value, accepted):
        """param_<operation>_<name>: the parameter's value source. Accepting a proposal keeps it; accepting a null
        proposal (no rule settled it: flagged) leaves the source null and lists the operation in not_available
        with the reason (never a value made up); another answer is a source (request.<n>, state.<n>,
        literal:<value>), a request field added for request.<n>."""
        res, op = self.operation_at()
        prm = self.entry()
        if res is None or op is None or not isinstance(prm, dict) or "from" not in prm:
            self.cannot(i, q, "the parameter is gone")
            return
        if accepted and value is None:
            if op.get("endpoint") and prm["type"].startswith(validate.WEB_API_TYPES):
                return      # the web container's (e.g. @Context UriInfo) of an existing endpoint: no request value
            self.not_available_param(q, res, op, prm)
            return
        if not isinstance(value, str) or not re.fullmatch(r"(request|state)\.[a-z][a-z0-9_]*|literal:[\s\S]*",
                                                          value):
            self.bad(i, q, "the answer is the value's source: request.<name>, state.<name> or literal:<value>")
            return
        prm["from"] = value
        used = {p["from"].split(".", 1)[1] for p in op["call"]["params"]
                if isinstance(p["from"], str) and p["from"].startswith("request.")}
        op["request"] = [x for x in op["request"] if x["name"] in used]
        for n in sorted(used - {x["name"] for x in op["request"]}):
            op["request"].append({"name": n, "field": None})

    def not_available_param(self, q, res, op, prm):
        ref = f"{res['name']}.{op['name']}"
        why = f"its parameter {prm['name']} has no source the client can send (question {q['id']}, flagged: " \
              f"the review gives it)"
        forms = [f["name"] for f in self.S["forms"] if any(e["operation"] == ref for e in f["entries"])]
        n = next((x for x in self.R["not_available"] if ref in x["operations"]), None)
        if n is not None:
            n["reason"] += f"; {why}"
            return
        self.R["not_available"].append({
            "program": op["call"]["unit"], "commands": [op["call"]["routine"]], "reason": why,
            "operations": [ref], "forms": forms, "model_ids": list(q["model_ids"]),
            "evidence": list(q["evidence"])})

    def apply_endpoint(self, i, q, value, accepted):
        """endpoint_*: the endpoint a form posts to or an HTTP client call reaches. Discovery and the judgment
        placed the proposal; a null one accepted (flagged) leaves the entry without an operation: it is dropped
        after the answers (a NOTE says so: drop_unlinked)."""
        if not accepted:
            self.cannot(i, q, "the endpoint is placed by the judgment")

    def drop_unlinked(self):
        """Page entries still without an operation once every answer is applied (an endpoint or bean question no
        rule settled) are dropped with the buttons and row actions running them, and a NOTE names each."""
        open_qs = [(k, q) for k, q in enumerate(self.D["questions"]) if q.get("proposal") is None
                   and q["id"].startswith(("endpoint_", "bean_"))]
        for f in self.S["forms"]:
            gone = [e["name"] for e in f["entries"] if e["operation"] is None and f.get("layout") == "page"]
            if not gone:
                continue
            f["entries"] = [e for e in f["entries"] if e["operation"] is not None]
            if "actions" in f:
                f["actions"] = [a for a in f["actions"] if a["entry"] not in gone]
            for g in self.S["forms"]:
                for lst in g["lists"]:
                    if lst.get("actions"):
                        lst["actions"] = [a for a in lst["actions"] if not (a["form"] == f["name"]
                                                                          and a["entry"] in gone)]
            about = [q["id"] for k, q in open_qs if any(obj is f for _, obj in self.pre[k][1])
                     or set(q["model_ids"]) & set(f["screens"] + f["programs"])]
            self.notes.append(f"NOTE: {f['name']}: {', '.join(gone)} dropped: no operation runs "
                              f"{'it' if len(gone) == 1 else 'them'} (" + (", ".join(about) if about else
                              "no question links it") + " left open for review)")

    # -- blocked commands
    def apply_not_available(self, i, q, value, accepted):
        n = self.entry()
        if value is True or (isinstance(value, dict) and value.get("keep") is True):
            if not accepted and any(k in value and value[k] != (q["proposal"] or {}).get(k)
                                    for k in ("operations", "forms")):
                self.cannot(i, q, "keep: true keeps the operations and forms the entry lists; to leave some out "
                                  "answer keep: false")
            return
        if not (value is False or (isinstance(value, dict) and value.get("keep") is False)):
            self.bad(i, q, "the answer is true / {keep: true} (keep them) or false / {keep: false} (leave out the "
                           "operations and forms that reach the command)")
            return
        login = self.A.get("login")
        if login and (login["operation"] in n["operations"] or login["form"] in n["forms"]):
            self.bad(i, q, "the login's sign-on or form reaches the command: answer the login question false "
                           "first, or keep them")
            return
        remove_forms(self.docs, set(n["forms"]))
        remove_operations(self.docs, set(n["operations"]))
        n["operations"], n["forms"] = [], []
        n.pop("options", None)              # the menu options went with their form
        account(self.docs, self.model, f"left out at review: {n['reason']}", n["evidence"])

    def apply_message_values(self, i, q, value, accepted):
        """D3: the review gives the cases a {NAME}'s literal is chosen by ({placeholder, cases}); accepting the
        proposal (no cases) leaves the message with none (it comes back as the program shows it: no confirm text)."""
        if accepted:
            return
        msg = self.entry()
        if not isinstance(msg, dict) or "text" not in msg:
            self.cannot(i, q, "the message is gone")
            return
        values, problems = discover.given_message_values(discover.Program(self.ex, msg["program"]), msg["text"],
                                                         value)
        if problems:
            self.cannot(i, q, "; ".join(f"answer{w}: {p}" for w, p in problems))
            return
        given = {v["placeholder"] for v in values}
        msg["message_values"] = [v for v in msg.get("message_values") or [] if v["placeholder"] not in given] + values

    JOB_VALUES = {"run": (r"program:[A-Za-z0-9@#$-]+|utility:(repro|sort)|refused:.+",
                          "program:<name>, utility:repro, utility:sort or refused:<reason>"),
                  "bind": (r"catalog|store:[A-Za-z][A-Za-z0-9_-]*:\S+", "catalog or store:<store>")}

    def apply_job(self, i, q, value, accepted):
        """A job step's run or a data set's binding (D4): the value given, of the shape documents.md says."""
        field = self.pre[self.cur][0][-1]
        pattern, shape = self.JOB_VALUES[field]
        entry = self.entry()
        if not isinstance(value, str) or not re.fullmatch(pattern, value) or not isinstance(entry, dict) \
                or field not in entry:
            self.cannot(i, q, f"a job's {'step run' if field == 'run' else 'data set binding'} is {shape}")
            return
        entry[field] = value

    def apply_table_decision(self, i, q, value, accepted):
        d = self.entry()
        if not isinstance(value, str) or not value.strip():
            self.bad(i, q, "the answer is the decision's choice (text)")
            return
        d["choice"] = value

    def apply_column_type(self, i, q, value, accepted):
        _, chain = self.pre[self.cur]
        col = next((obj for _, obj in reversed(chain) if "field" in obj and "type" in obj), None)
        kinds = ("char", "varchar", "text", "bytes")
        if col is None or not isinstance(value, dict) or value.get("sql") not in kinds or \
                (value["sql"] != "text" and not isinstance(value.get("length"), int)):
            self.bad(i, q, f"the answer is the column's type: {{sql: {' | '.join(kinds)}, length}}")
            return
        col["type"] = {k: value[k] for k in ("sql", "length") if k in value}

    def apply_path_unique(self, i, q, value, accepted):
        """{unique: bool}: whether the path's index allows one record per key only (the index follows)."""
        _, chain = self.pre[self.cur]
        path = next((obj for _, obj in reversed(chain) if "index" in obj and "store" in obj), None)
        table = self.ancestor("entities")
        if path is None or table is None or not isinstance(value, dict) or not isinstance(value.get("unique"), bool) \
                or set(value) != {"unique"}:
            self.bad(i, q, 'the answer is true (the proposal) or {"unique": true | false}')
            return
        path["unique"] = value["unique"]
        for ix in table["indexes"]:
            if ix["name"] == path["index"]:
                ix["unique"] = value["unique"]

    def apply_rule(self, i, q, value, accepted):
        rule = self.entry()
        if value is False or (isinstance(value, dict) and value.get("keep") is False):
            for f in self.S["forms"]:
                if any(r is rule for r in f["rules"]) and rule.get("id"):
                    for li in f["lists"]:        # a list filter's reference to the dropped rule goes with it
                        for flt in li.get("filters") or []:
                            flt["rules"] = [x for x in flt["rules"] if x != rule["id"]]
                f["rules"] = [r for r in f["rules"] if r is not rule]
            return
        if isinstance(value, dict) and value.get("keep") is True:
            if value.get("description") and rule["kind"] == "custom":
                rule["params"]["description"] = value["description"]
            return
        if not accepted:
            self.cannot(i, q, "a rule is kept (true, {keep: true, description?}) or dropped ({keep: false})")

    def apply_resource_name(self, i, q, value, accepted):
        res = self.entry()
        if not isinstance(value, str) or not judgment.NAME.match(value):
            self.bad(i, q, f"{value!r} is no name (lower case letters, digits, _)")
            return
        if value != res["name"]:
            if any(r["name"] == value for r in self.R["resources"]):
                self.bad(i, q, f"a resource is already named {value}")
                return
            rename_resource(self.docs, res["name"], value)

    def apply_key(self, i, q, value, accepted):
        res = self.entry()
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

    def apply_table_key(self, i, q, value, accepted):
        """The key of a table with no resource (a store operations reach beside their own): a field of its record."""
        e = self.ancestor("entities")
        col = next((c["name"] for c in (e or {}).get("columns") or [] if c["field"] == value), None)
        if col is None:
            self.bad(i, q, f"the answer is the key field (a field id of the record {e['record'] if e else ''} with a "
                           f"column)")
            return
        e["primary_key"] = [col]

    def apply_kind(self, i, q, value, accepted):
        op = self.entry()
        res = next(r for r in self.R["resources"] if any(o is op for o in r["operations"]))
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
        form = self.entry()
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
            judgment.retitle(self.S["forms"], form, value["title"])
        labels = value.get("labels") or {}
        known = {x["name"] for x in form["fields"]} | {c["name"] for x in form["lists"] for c in x["columns"]}
        for name in sorted(set(labels) - known):
            self.bad(i, q, f"labels: {name} is no field or list column of the form")
        for x in form["fields"] + [c for x in form["lists"] for c in x["columns"]]:
            if x["name"] in labels:
                x["label"] = labels[x["name"]]
        for aid, k in (value.get("keys") or {}).items():
            if not isinstance(k, dict):
                self.bad(i, q, f"keys: {aid} is {{label, does, target, then?}}")
                continue
            self.set_key(i, q, form, {"aid": aid, **{x: k.get(x) for x in ("label", "does", "target", "then")}})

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

    # -- the login
    def apply_login(self, i, q, value, accepted):
        prop = q.get("proposal")
        if isinstance(value, dict) and set(value) == {"program"}:
            value = value["program"]
        if value is False or value == "none" or (accepted and isinstance(prop, dict) and "login" in prop
                                                 and prop["login"] is None):
            remove_login(self.docs)
            return
        if accepted and isinstance(prop, dict) and "choose_one_of" in prop:
            self.bad(i, q, "the proposal lists candidates: answer {program: <one of them>} or false (no login)")
            return
        if accepted:
            return
        if not isinstance(value, str) or value not in self.model.units:
            self.bad(i, q, "the answer is true (the drafted login), false (none) or {program: <a unit>}")
            return
        current = (self.A.get("login") or {}).get("program")
        if value != current:
            self.choose_login(i, q, value)

    def judged_compare_as(self, program):
        """compare_as as the program's placed answer gave it (design/judgment/<program>.json), or None."""
        if self.design is None:
            return None
        try:
            rec = json.loads((Path(self.design) / judgment.JUDGED / f"{judgment.safe(program)}.json").read_text())
        except (OSError, ValueError):
            return None
        ca = ((rec.get("answer") or {}).get("login") or {}).get("compare_as")
        if not isinstance(ca, dict) or ca.get("transform") not in judgment.COMPARE_AS or \
                not isinstance(ca.get("lines"), dict):
            return None
        return {"transform": ca["transform"], "lines": {"unit": program, "from": ca["lines"].get("from"),
                                                        "to": ca["lines"].get("to")},
                "model_ids": [program], "evidence": judgment.dedupe(ca.get("evidence") or [])}

    def choose_login(self, i, q, program):
        if self.project is None:
            self.problems.append(f"NEED_SETTINGS: --project (decisions.json/questions/{i}: {q['id']} chooses "
                                 f"{program} as the login form; its login is drafted from the converted project)")
            return
        d = discover.Discovery(self.ex, self.project, force_login=program)
        try:
            d.run()
            fresh = d.documents()
        except discover.EvidenceError as e:
            self.bad(i, q, f"evidence: {e}")
            return
        login = fresh["auth.json"]["login"]
        if login is None:
            miss = next((n["missing"] for n in getattr(d, "near_misses", []) if n["program"] == program), None)
            self.bad(i, q, f"{program} is no login candidate (" + (miss or "it reads no user record by a typed key "
                           "and compares no typed field with it") + f"): {RERUN}")
            return
        form = next((f for f in self.S["forms"] if program in f["programs"]), None)
        ops = [(r, o) for r in self.R["resources"] if r["store"] == login["user_store"]
               for o in r["operations"] if o["program"] == program and o["kind"] in ("action", "read")]
        ops.sort(key=lambda x: x[1]["kind"] != "action")
        if form is None or not ops:
            self.bad(i, q, f"{program} has no form or no read of {login['user_store']} in the documents: {RERUN}")
            return
        r, op = ops[0]
        ref = f"{r['name']}.{op['name']}"
        fresh_forms = {f["name"]: f for f in fresh["screens.json"]["forms"]}

        def judged_form(name):
            f = fresh_forms.get(name)
            return next((g["name"] for g in self.S["forms"] if f and set(f["programs"]) & set(g["programs"])),
                        None)
        # how the program compares the typed password is judged (place.py, the login program's answer): kept when
        # the same program stays the login, else it needs that judgment
        before = self.A.get("login") or {}
        judged = self.judged_compare_as(program)
        if before.get("program") == program and before.get("compare_as"):
            login["compare_as"] = before["compare_as"]
        elif judged:
            login["compare_as"] = judged
        else:
            self.bad(i, q, f"how {program} compares the typed password (auth.json login.compare_as) is not judged: "
                           f"{RERUN}")
            return
        remove_login(self.docs)
        op["kind"] = "action"
        for f in self.S["forms"]:
            for e in f["entries"]:
                if e["operation"] == ref:
                    e["kind"] = "action"
        form["kind"] = "login"
        login.update({"form": form["name"], "operation": ref, "decided_by": "review"})
        A = fresh["auth.json"]
        forms = {f["name"]: f for f in self.S["forms"]}
        access = []
        for a in A["access"]:
            names = judgment.dedupe(x for x in (judged_form(n) for n in a["forms"]) if x and x != form["name"])
            access.append({**a, "forms": names, "operations": judgment.dedupe(
                e["operation"] for n in names for e in forms[n]["entries"]), "decided_by": "review"})
        self.A.update({"login": login, "claims": A["claims"], "access": access, "session": A["session"]})
        for e in self.docs["entities.json"]["entities"]:
            if e["store"] == login["user_store"]:
                for c in e["columns"]:
                    if c["field"] == login["password"]:
                        c["role"] = "password_hash"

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


# ------------------------------------------------------------------------------------------- the operations' shape

def read_signature(r, o):
    """What a read takes and gives: the key (request field on the resource's key) and the response."""
    res = o["conversation"]["result"]
    key = next((x["name"] for x in o["request"] if r["key"] and x["field"] == r["key"]), None)
    return (key is not None, sorted(x["to"] for x in res["fields"]), res.get("rows") is not None,
            res["message"] is not None, sorted(v["name"] for v in o.get("version") or []))


def normalize_operations(docs):
    """Reads of one resource by the same program with the same key and response become one read (the first by name
    keeps its conversation; the others are recorded in its `merged`); reads by different programs never merge (R36:
    each runs its own program, whose messages are its own). Then, per resource and kind (list, create, read, update,
    delete), when no operation is named the kind, the first by program, then name, is renamed to it (its route is
    then the plain one: documents.md, "openapi.yaml"); the others keep their named routes. Returns a note per
    rename.

    Page variant (an operation with `call`): reads are never merged (each calls its own service method: one
    operation per service method); an operation keeping an existing REST endpoint keeps its name (its route is the
    endpoint's); another is renamed to its kind only where that gives the plain route: a list or a create, or a
    read, update or delete whose request carries the resource's key. The order is by called routine, then name."""
    R = docs["resources.json"]
    login = docs["auth.json"].get("login")
    notes = []

    def caller(o):
        return o["program"] if "call" not in o else o["call"]["routine"]

    def renamable(r, o):
        if "call" not in o:
            return True
        if o.get("endpoint"):
            return False
        return o["kind"] in ("list", "create") or any(r["key"] and x["field"] == r["key"] for x in o["request"])

    for r in R["resources"]:
        reads = sorted((o for o in r["operations"] if o["kind"] == "read" and "call" not in o),
                       key=lambda o: (o["program"], o["name"]))
        groups = {}
        for o in reads:
            sig = read_signature(r, o)
            if sig[0]:
                groups.setdefault(json.dumps([o["program"], *sig]), []).append(o)
        for same in groups.values():
            keep, rest = same[0], same[1:]
            for o in rest:
                keep.setdefault("merged", []).append({
                    "operation": o["name"], "program": o["program"],
                    "why": f"the same key and response as {keep['name']} ({keep['program']}): one read of the "
                           f"resource; {keep['name']}'s conversation runs for both",
                    "model_ids": o["model_ids"], "evidence": o["evidence"]})
                keep["model_ids"] = judgment.dedupe(keep["model_ids"] + o["model_ids"])
                keep["evidence"] = judgment.dedupe(keep["evidence"] + o["evidence"])
                r["operations"] = [x for x in r["operations"] if x is not o]
                redirect_operation(docs, f"{r['name']}.{o['name']}", f"{r['name']}.{keep['name']}")
        for kind in CANONICAL:
            ops = sorted((o for o in r["operations"] if o["kind"] == kind and renamable(r, o)
                          and not (login and f"{r['name']}.{o['name']}" == login["operation"])),
                         key=lambda o: (caller(o), o["name"]))
            names = {o["name"] for o in r["operations"]}
            if ops and kind not in names:
                old = ops[0]["name"]
                ops[0]["name"] = kind
                redirect_operation(docs, f"{r['name']}.{old}", f"{r['name']}.{kind}")
                notes.append(f"NOTE: {r['name']}.{old} ({caller(ops[0])}) is renamed {r['name']}.{kind}: the "
                             f"first {kind} of {r['name']} takes its kind's name and plain route (a name the judgment "
                             f"or the review gave it is replaced; the form entries keep theirs)")
    return notes


def redirect_operation(docs, old, new):
    """Every reference to the opRef `old` becomes `new` (lists keep one of each)."""
    def fix(node, k, v):
        if k in ("operation", "uses_version") and v == old:
            return new
        if k == "operations" and isinstance(v, list) and all(isinstance(x, str) for x in v):
            return judgment.dedupe(new if x == old else x for x in v)
        return None
    _renamed(docs, fix)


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
        for k in f.get("keys") or []:
            if k["does"] == "navigate" and k["target"] == old:
                k["target"] = new
            if (k.get("then") or {}).get("does") == "navigate" and k["then"]["target"] == old:
                k["then"]["target"] = new
        for a in f.get("actions") or []:        # a page's buttons (page variant)
            if (a.get("then") or {}).get("does") == "navigate" and a["then"]["target"] == old:
                a["then"]["target"] = new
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


def remove_operations(docs, refs):
    """Leave the operations `refs` out, with what refers to them."""
    R, S, A = docs["resources.json"], docs["screens.json"], docs["auth.json"]
    if not refs:
        return
    for r in R["resources"]:
        r["operations"] = [o for o in r["operations"] if f"{r['name']}.{o['name']}" not in refs]
        for o in r["operations"]:
            if o.get("uses_version") in refs:
                o.pop("uses_version")
                for x in o["conversation"]["exchanges"]:
                    x["fields_from"] = [s for s in x["fields_from"] if not s["from"].startswith("version.")]
                    x["state_from"] = [s for s in x["state_from"] if not s["from"].startswith("version.")]
    gone = {r["name"] for r in R["resources"] if not r["operations"]}
    R["resources"] = [r for r in R["resources"] if r["operations"]]
    if R.get("jobs") is not None:            # a job no operation submits any more goes with it
        submitted = {o.get("job") for r in R["resources"] for o in r["operations"]}
        R["jobs"] = [j for j in R["jobs"] if j["name"] in submitted]
    for f in S["forms"]:
        dropped = {e["name"] for e in f["entries"] if e["operation"] in refs}
        f["entries"] = [e for e in f["entries"] if e["operation"] not in refs]
        f["keys"] = [k for k in f["keys"] if not (k["does"] == "entry" and k["target"] in dropped)]
        rules = []
        for x in f["rules"]:
            if x.get("operations"):
                kept = [o for o in x["operations"] if o not in refs]
                if not kept:
                    continue
                x["operations"] = kept
            rules.append(x)
        f["rules"] = rules
        ids = {x["id"] for x in rules if x.get("id")}
        for li in f["lists"]:                    # list filters keep references to the rules left only
            for flt in li.get("filters") or []:
                flt["rules"] = [x for x in flt["rules"] if x in ids]
        if f["resource"] in gone:
            f["resource"] = None
    entries = {(g["name"], e["name"]) for g in S["forms"] for e in g["entries"]}
    for f in S["forms"]:
        for n in f["navigation"]:
            if n.get("entry") is not None and (n["to"], n["entry"]) not in entries:
                n["entry"] = None
        for li in f["lists"]:
            if li.get("actions"):
                li["actions"] = [x for x in li["actions"] if (x["form"], x["entry"]) in entries]
    for m in R["messages"]:
        m["operations"] = [o for o in m["operations"] if o not in refs]
    R["messages"] = [m for m in R["messages"] if m["operations"] or m["forms"]]
    for n in R["not_available"]:
        n["operations"] = [o for o in n["operations"] if o not in refs]
    for a in A.get("access") or []:
        a["operations"] = [o for o in a["operations"] if o not in refs]


def remove_forms(docs, names):
    """Leave the forms `names` out, with the operations only their entries offer and what refers to them."""
    R, S, A = docs["resources.json"], docs["screens.json"], docs["auth.json"]
    if not names:
        return
    offered = {e["operation"] for f in S["forms"] if f["name"] in names for e in f["entries"]}
    offered -= {e["operation"] for f in S["forms"] if f["name"] not in names for e in f["entries"]}
    S["forms"] = [f for f in S["forms"] if f["name"] not in names]
    for f in S["forms"]:
        f["navigation"] = [n for n in f["navigation"] if n["to"] not in names]
        f["keys"] = [k for k in f["keys"] if not (k["does"] == "navigate" and k["target"] in names)]
        for k in f["keys"]:
            if (k.get("then") or {}).get("target") in names:
                k.pop("then")
    for m in R["messages"]:
        m["forms"] = [x for x in m["forms"] if x not in names]
    R["messages"] = [m for m in R["messages"] if m["operations"] or m["forms"]]
    for n in R["not_available"]:
        n["forms"] = [x for x in n["forms"] if x not in names]
        if not n["forms"]:
            n.pop("options", None)
    for f in S["forms"]:
        for li in f["lists"]:
            if li.get("actions"):
                li["actions"] = [x for x in li["actions"] if x["form"] not in names]
    for a in A.get("access") or []:
        a["forms"] = [x for x in a["forms"] if x not in names]
    remove_operations(docs, offered)


def account(docs, model, reason, evidence):
    """Every screen program no operation or form uses any more is left out, with the reason."""
    R, S = docs["resources.json"], docs["screens.json"]
    used = {o["program"] for r in R["resources"] for o in r["operations"]}
    used |= {p for f in S["forms"] for p in f["programs"]} | {x["program"] for x in R["left_out"]}
    for p in model.screen_programs:
        if p not in used:
            R["left_out"].append({"program": p, "reason": reason, "model_ids": [p], "evidence": list(evidence)})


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
    ap.add_argument("--project", help="the converted project's package folder (only for a login choice)")
    a = ap.parse_args(argv)
    missing = [f"--{k}" for k in ("model", "design") if not getattr(a, k)]
    if missing:
        print(f"NEED_SETTINGS: {', '.join(missing)}")
        return 2
    design = Path(a.design)
    try:
        model = validate.Model(a.model)
        ex = discover.Export(a.model)
        project = discover.Project(a.project) if a.project else None
    except validate.ModelError as e:
        print(f"model: {e}")
        return 2
    except discover.InputError as e:
        print(f"{e.what}: {e}")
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
    ap_ = Approval(drafts, decisions, model, ex, project, design)
    problems = ap_.run()
    for line in problems:
        print(line)
    if any(line.startswith("NEED_SETTINGS") for line in problems):
        return 2
    if problems:
        return 1
    api = ap_.api
    for name in [*DOCS, "decisions.json"]:
        (design / name).write_text(dump(ap_.docs[name]), encoding="utf-8")
    (design / "openapi.yaml").write_text(openapi.dump(api), encoding="utf-8")
    for note in ap_.notes:
        print(note)
    answered = len(ap_.D["questions"])
    print(f"APPROVED: {len(DOCS)} documents, {answered} answers applied, "
          f"{len({id(x) for x in ap_.decided})} entries decided by review")
    print("VALID: 5 documents")
    print(f"OPENAPI: {design / 'openapi.yaml'} ({len(api['paths'])} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
