#!/usr/bin/env python3
"""Validate the five design documents of a web application against their schemas and the codemap model.

    validate.py --design <dir> --model <export dir>

<dir> holds resources.json, entities.json, screens.json, auth.json and decisions.json. Exit 0 prints
`VALID: 5 documents`; exit 1 prints one `path: problem` line per problem (path = document name + JSON pointer);
exit 2 prints `model: <problem>` when the model export cannot be read.

Checks, in order: each document parses and matches its schema (schemas/*.schema.json, JSON Schema 2020-12); when
every document does, the cross-checks: every model id and evidence id resolves in the model export, ids that must
be a unit / screen / store / type are one, every screen program is accounted for (an operation, a form or a
`left_out` entry), every operation is used by a form entry, every message is attached to an operation, and the
references between the documents resolve (operations, forms, fields, entries, sections, columns, roles, the
decisions' paths). Nothing here knows an application: every name comes from the documents and the model.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

SKILL = Path(__file__).resolve().parents[1]
DOCUMENTS = ["resources.json", "entities.json", "screens.json", "auth.json", "decisions.json"]
EVIDENCE = re.compile(r"^ev:[0-9a-f]{12}$")


class ModelError(Exception):
    pass


# ---------------------------------------------------------------- the model export

class Model:
    """What the cross-checks need from a codemap export: its ids, evidence ids, screens and screen programs."""

    def __init__(self, folder):
        folder = Path(folder)
        self.root = self._read(folder / "model.json", folder)
        self.index_id = self.root.get("index_id")
        files = self.root.get("files") or {}
        docs = {}
        for group in ("units", "types", "screens"):
            for mid, rel in (files.get(group) or {}).items():
                docs[(group, mid)] = self._read(folder / rel, folder)
        order = files.get("order", "order.json")
        order_doc = self._read(folder / order, folder) if (folder / order).exists() else {}

        self.units = {mid for g, mid in docs if g == "units"}
        self.types = {mid for g, mid in docs if g == "types"}
        self.screens = {mid for g, mid in docs if g == "screens"}
        self.screen_fields = {mid: {f["name"] for f in d.get("fields", []) if f.get("name")}
                              for (g, mid), d in docs.items() if g == "screens"}
        self.ids = self.units | self.types | self.screens
        self.ids |= {f"transaction:{t}" for t in (self.root.get("transactions") or {})}
        self.stores = set()
        self.evidence = set()
        for d in [self.root, order_doc, *docs.values()]:
            self._walk(d)
        self.ids |= self.stores
        self.unit_screens = {}
        for (g, mid), d in docs.items():
            if g != "units":
                continue
            used = {s["screen"] for s in d.get("screens") or [] if s.get("layout") == "map"}
            used |= {s["store"] for s in d.get("stores") or [] if str(s.get("store", "")).startswith("screen:")
                     and s["store"] in self.screens}
            self.unit_screens[mid] = used
        self.screen_programs = sorted(u for u, used in self.unit_screens.items() if used)

    @staticmethod
    def _read(path, folder):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise ModelError(f"{path.relative_to(folder) if path.is_relative_to(folder) else path} not found "
                             f"in {folder}")
        except (OSError, ValueError) as e:
            raise ModelError(f"cannot read {path}: {e}")

    def _walk(self, node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "id" and isinstance(v, str):
                    self.ids.add(v)
                elif k == "store" and isinstance(v, str):
                    self.stores.add(v)
                self._walk(v)
        elif isinstance(node, list):
            for v in node:
                self._walk(v)
        elif isinstance(node, str) and EVIDENCE.match(node):
            self.evidence.add(node)

    def program_fields(self, program):
        out = set()
        for s in self.unit_screens.get(program, ()):
            out |= self.screen_fields.get(s, set())
        return out


# ---------------------------------------------------------------- schemas

def _schemas():
    found = {}
    for f in sorted((SKILL / "schemas").glob("*.schema.json")):
        found[f.name] = json.loads(f.read_text(encoding="utf-8"))
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in found.values())
    return {doc: Draft202012Validator(found[doc.replace(".json", ".schema.json")], registry=registry)
            for doc in DOCUMENTS}


def _short(value):
    text = json.dumps(value)
    return text if len(text) <= 40 else text[:37] + "..."


def _say(err):
    v, value, inst = err.validator, err.validator_value, err.instance
    if v == "required":
        return "missing " + err.message.split(" is a required property")[0]
    if v == "additionalProperties":
        extra = sorted(set(inst) - set(err.schema.get("properties", {})))
        return ("unknown key " if len(extra) == 1 else "unknown keys ") + ", ".join(f"'{k}'" for k in extra)
    if v == "const":
        return f"must be {json.dumps(value)}"
    if v == "enum":
        return f"{_short(inst)} is not one of {json.dumps(value)}"
    if v == "pattern":
        return f"{_short(inst)} does not match {value}"
    if v == "type":
        types = value if isinstance(value, list) else [value]
        return f"{_short(inst)} is not of type {' or '.join(types)}"
    if v == "minItems":
        return f"needs at least {value} item" + ("s" if value != 1 else "")
    if v == "maxItems":
        return "must be empty" if value == 0 else f"must have at most {value} items"
    if v == "uniqueItems":
        return "has duplicate items"
    if v == "minLength":
        return "must not be empty"
    if v == "minimum":
        return f"{inst} is less than {value}"
    return err.message


def check_schemas(design):
    """(documents, problems): the documents that parsed, one line per parse or schema problem."""
    validators = _schemas()
    docs, problems = {}, []
    for name in DOCUMENTS:
        path = Path(design) / name
        if not path.exists():
            problems.append(f"{name}: missing")
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{name}: not JSON (line {e.lineno}, column {e.colno})")
            continue
        except (OSError, UnicodeDecodeError) as e:
            problems.append(f"{name}: cannot be read ({e})")
            continue
        errors = sorted(validators[name].iter_errors(doc),
                        key=lambda e: ([str(p) for p in e.absolute_path], _say(e)))
        lines = []
        for e in errors:
            line = name + "".join(f"/{p}" for p in e.absolute_path) + ": " + _say(e)
            if line not in lines:
                lines.append(line)
        problems += lines
        docs[name] = doc
    return docs, problems


# ---------------------------------------------------------------- cross-checks

def _pointer_exists(doc, pointer):
    node = doc
    for part in pointer.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, list):
            if not part.isdigit() or int(part) >= len(node):
                return False
            node = node[int(part)]
        elif isinstance(node, dict):
            if part not in node:
                return False
            node = node[part]
        else:
            return False
    return True


class Cross:
    def __init__(self, docs, model):
        self.d, self.m, self.problems = docs, model, []

    def bad(self, path, problem):
        self.problems.append(f"{path}: {problem}")

    # typed model references
    def unit(self, path, v):
        if v not in self.m.units:
            self.bad(path, f"{v} is not a unit of the model")

    def screen(self, path, v):
        if v not in self.m.screens:
            self.bad(path, f"{v} is not a screen of the model")

    def store(self, path, v):
        if v not in self.m.stores:
            self.bad(path, f"{v} is not a store of the model")

    def type(self, path, v):
        if v not in self.m.types:
            self.bad(path, f"{v} is not a type of the model")

    def anyid(self, path, v):
        if v is not None and v not in self.m.ids:
            self.bad(path, f"unknown model id {v}")

    def dup(self, seen, path, what, name, where=""):
        if name in seen:
            self.bad(path, f"duplicate {what} {name}{where}")
        seen.add(name)

    def run(self):
        for name, doc in self.d.items():
            got = doc["model"]["index_id"]
            if got != self.m.index_id:
                self.bad(f"{name}/model/index_id", f"{got} is not the model's index_id {self.m.index_id}")
            self.citations(doc, name)
        self.ops = {}
        self.resources()
        self.entities()
        self.forms()
        self.accounted()
        self.auth()
        self.decisions()
        return self.problems

    def citations(self, node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("proposal", "answer"):
                    continue
                if k == "model_ids" and isinstance(v, list):
                    for i, x in enumerate(v):
                        if x not in self.m.ids:
                            self.bad(f"{path}/model_ids/{i}", f"unknown model id {x}")
                elif k == "evidence" and isinstance(v, list):
                    for i, x in enumerate(v):
                        if x not in self.m.evidence:
                            self.bad(f"{path}/evidence/{i}", f"unknown evidence id {x}")
                else:
                    self.citations(v, f"{path}/{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                self.citations(v, f"{path}/{i}")

    def map_field(self, path, field, fields, owner):
        if field not in fields:
            self.bad(path, f"{field} is not a field of {owner}")

    def resources(self):
        R = self.d["resources.json"]
        entity_stores = {e["store"] for e in self.d["entities.json"]["entities"]}
        names = set()
        for i, r in enumerate(R["resources"]):
            rp = f"resources.json/resources/{i}"
            self.dup(names, rp + "/name", "resource name", r["name"])
            self.store(rp + "/store", r["store"])
            self.type(rp + "/record", r["record"])
            self.anyid(rp + "/key", r["key"])
            if r["store"] not in entity_stores:
                self.bad(rp + "/store", f"no entity has store {r['store']}")
            opnames = set()
            for j, o in enumerate(r["operations"]):
                op = f"{rp}/operations/{j}"
                self.dup(opnames, op + "/name", "operation name", o["name"], f" in resource {r['name']}")
                self.ops.setdefault(f"{r['name']}.{o['name']}", op)
                self.unit(op + "/program", o["program"])
                self.conversation(op + "/conversation", o["conversation"], o["program"])
        ids = set()
        for i, msg in enumerate(R["messages"]):
            mp = f"resources.json/messages/{i}"
            self.dup(ids, mp + "/id", "message id", msg["id"])
            self.unit(mp + "/program", msg["program"])
            self.anyid(mp + "/field", msg["field"])
            if not msg["operations"]:
                self.bad(mp, f"message {msg['id']} is attached to no operation")
            for k, ref in enumerate(msg["operations"]):
                if ref not in self.ops:
                    self.bad(f"{mp}/operations/{k}", f"unknown operation {ref}")
        for i, left in enumerate(R["left_out"]):
            self.unit(f"resources.json/left_out/{i}/program", left["program"])

    def conversation(self, cp, conv, program):
        known = program in self.m.units
        fields = self.m.program_fields(program)
        owner = f"the screens of {program}"
        for k, x in enumerate(conv["exchanges"]):
            for n, f in enumerate(x["fields_from"]):
                if known:
                    self.map_field(f"{cp}/exchanges/{k}/fields_from/{n}/map_field", f["map_field"], fields, owner)
            for n, s in enumerate(x["state_from"]):
                self.anyid(f"{cp}/exchanges/{k}/state_from/{n}/field", s["field"])
        result = conv["result"]
        if known:
            for n, f in enumerate(result["fields"]):
                self.map_field(f"{cp}/result/fields/{n}/map_field", f["map_field"], fields, owner)
            if result["message"] is not None:
                self.map_field(f"{cp}/result/message", result["message"], fields, owner)
        if result["next"] is not None:
            self.unit(f"{cp}/result/next", result["next"])

    def entities(self):
        tables = set()
        for i, e in enumerate(self.d["entities.json"]["entities"]):
            ep = f"entities.json/entities/{i}"
            self.dup(tables, ep + "/table", "table name", e["table"])
            self.store(ep + "/store", e["store"])
            self.type(ep + "/record", e["record"])
            cols = set()
            for j, c in enumerate(e["columns"]):
                self.dup(cols, f"{ep}/columns/{j}/name", "column name", c["name"], f" in table {e['table']}")
                self.anyid(f"{ep}/columns/{j}/field", c["field"])
            where = f" in table {e['table']}"
            for j, c in enumerate(e["primary_key"]):
                if c not in cols:
                    self.bad(f"{ep}/primary_key/{j}", f"no column named {c}{where}")
            for j, ix in enumerate(e["indexes"]):
                for k, c in enumerate(ix["columns"]):
                    if c not in cols:
                        self.bad(f"{ep}/indexes/{j}/columns/{k}", f"no column named {c}{where}")
            for j, dec in enumerate(e["decisions"]):
                self.anyid(f"{ep}/decisions/{j}/field", dec["field"])

    def forms(self):
        S = self.d["screens.json"]
        resources = {r["name"] for r in self.d["resources.json"]["resources"]}
        self.form_names, names = {}, set()
        for i, f in enumerate(S["forms"]):
            self.dup(names, f"screens.json/forms/{i}/name", "form name", f["name"])
            self.form_names.setdefault(f["name"], f)
        self.used_ops, self.login_forms = set(), []
        for i, f in enumerate(S["forms"]):
            fp = f"screens.json/forms/{i}"
            if f["kind"] == "login":
                if self.login_forms:
                    self.bad(fp + "/kind", f"a second login form (the first is {self.login_forms[0]})")
                self.login_forms.append(f["name"])
            for j, p in enumerate(f["programs"]):
                self.unit(f"{fp}/programs/{j}", p)
            for j, s in enumerate(f["screens"]):
                self.screen(f"{fp}/screens/{j}", s)
            if f["resource"] is not None and f["resource"] not in resources:
                self.bad(fp + "/resource", f"no resource named {f['resource']}")
            sections = {s["name"] for s in f["sections"]}
            fields = set()
            for j, fl in enumerate(f["fields"]):
                lp = f"{fp}/fields/{j}"
                fields.add(fl["name"])
                if self.form_screen(lp + "/screen", fl["screen"], f):
                    self.map_field(lp + "/map_field", fl["map_field"], self.m.screen_fields[fl["screen"]],
                                   fl["screen"])
                if fl["section"] is not None and fl["section"] not in sections:
                    self.bad(lp + "/section", f"no section named {fl['section']} in form {f['name']}")
            for j, lst in enumerate(f["lists"]):
                lp = f"{fp}/lists/{j}"
                ok = self.form_screen(lp + "/screen", lst["screen"], f)
                for k, col in enumerate(lst["columns"]):
                    cp = f"{lp}/columns/{k}"
                    fields.add(col["name"])
                    if len(col["map_fields"]) != lst["rows"]:
                        self.bad(cp + "/map_fields", f"{len(col['map_fields'])} map fields for {lst['rows']} rows")
                    if ok:
                        for n, mf in enumerate(col["map_fields"]):
                            self.map_field(f"{cp}/map_fields/{n}", mf, self.m.screen_fields[lst["screen"]],
                                           lst["screen"])
            entries = set()
            for j, e in enumerate(f["entries"]):
                entries.add(e["name"])
                self.used_ops.add(e["operation"])
                if e["operation"] not in self.ops:
                    self.bad(f"{fp}/entries/{j}/operation", f"unknown operation {e['operation']}")
            for j, k in enumerate(f["keys"]):
                if k["does"] == "entry" and k["target"] not in entries:
                    self.bad(f"{fp}/keys/{j}/target", f"no entry named {k['target']} in form {f['name']}")
                if k["does"] == "navigate" and k["target"] not in self.form_names:
                    self.bad(f"{fp}/keys/{j}/target", f"no form named {k['target']}")
            for j, n in enumerate(f["navigation"]):
                if n["to"] not in self.form_names:
                    self.bad(f"{fp}/navigation/{j}/to", f"no form named {n['to']}")
            for j, r in enumerate(f["rules"]):
                if r["field"] not in fields:
                    self.bad(f"{fp}/rules/{j}/field", f"no field or list column named {r['field']} in form {f['name']}")
        for ref, op in self.ops.items():
            if ref not in self.used_ops:
                self.bad(op, f"operation {ref} is used by no form entry")

    def form_screen(self, path, screen, form):
        if screen not in form["screens"]:
            self.bad(path, f"{screen} is not one of the form's screens")
            return False
        return screen in self.m.screens

    def accounted(self):
        R = self.d["resources.json"]
        programs = {o["program"] for r in R["resources"] for o in r["operations"]}
        programs |= {p for f in self.d["screens.json"]["forms"] for p in f["programs"]}
        programs |= {left["program"] for left in R["left_out"]}
        for p in self.m.screen_programs:
            if p not in programs:
                self.bad("resources.json/left_out",
                         f"screen program {p} is accounted for nowhere (no operation, form or left_out entry)")

    def auth(self):
        A = self.d["auth.json"]
        login = A["login"]
        roles = set()
        if login is None:
            if self.login_forms:
                self.bad("auth.json/login", f"form {self.login_forms[0]} is a login form but auth.json has no login")
        else:
            lp = "auth.json/login"
            form = self.form_names.get(login["form"])
            if form is None:
                self.bad(lp + "/form", f"no form named {login['form']}")
            elif form["kind"] != "login":
                self.bad(lp + "/form", f"form {login['form']} is not of kind login")
            if login["operation"] not in self.ops:
                self.bad(lp + "/operation", f"unknown operation {login['operation']}")
            self.unit(lp + "/program", login["program"])
            self.screen(lp + "/screen", login["screen"])
            if form is not None:
                fields = {f["name"] for f in form["fields"]}
                for key in ("user_id_field", "password_field"):
                    if login[key] not in fields:
                        self.bad(f"{lp}/{key}", f"no field named {login[key]} in form {form['name']}")
                if login["program"] not in form["programs"]:
                    self.bad(lp + "/program", f"{login['program']} is not a program of form {form['name']}")
                if login["screen"] not in form["screens"]:
                    self.bad(lp + "/screen", f"{login['screen']} is not a screen of form {form['name']}")
            self.store(lp + "/user_store", login["user_store"])
            self.type(lp + "/user_record", login["user_record"])
            for key in ("user_key", "password", "role"):
                self.anyid(f"{lp}/{key}", login[key])
            for i, role in enumerate(login["roles"]):
                self.dup(roles, f"{lp}/roles/{i}/name", "role name", role["name"])
        claims = set()
        for i, c in enumerate(A["claims"]):
            cp = f"auth.json/claims/{i}"
            self.dup(claims, cp + "/name", "claim name", c["name"])
            self.anyid(cp + "/commarea_field", c["commarea_field"])
            self.anyid(cp + "/from", c["from"])
        for i, a in enumerate(A["access"]):
            ap = f"auth.json/access/{i}"
            if a["role"] not in roles:
                self.bad(ap + "/role", f"no role named {a['role']}")
            for j, f in enumerate(a["forms"]):
                if f not in self.form_names:
                    self.bad(f"{ap}/forms/{j}", f"no form named {f}")
            for j, ref in enumerate(a["operations"]):
                if ref not in self.ops:
                    self.bad(f"{ap}/operations/{j}", f"unknown operation {ref}")

    def decisions(self):
        D = self.d["decisions.json"]
        ids = set()
        for i, q in enumerate(D["questions"]):
            qp = f"decisions.json/questions/{i}"
            self.dup(ids, qp + "/id", "question id", q["id"])
            if not _pointer_exists(self.d[q["document"]], q["path"]):
                self.bad(qp + "/path", f"{q['path']} does not exist in {q['document']}")
            if D["approved"] and q["answer"] is None:
                self.bad(qp + "/answer", f"approved is true but question {q['id']} is unanswered")


# ---------------------------------------------------------------- entry

def validate(design, model):
    """Every problem line (empty when the documents are valid)."""
    docs, problems = check_schemas(design)
    if problems:
        return problems
    return Cross(docs, model).run()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--design", required=True, help="folder holding the five design documents")
    ap.add_argument("--model", required=True, help="the codemap model export folder")
    args = ap.parse_args(argv)
    try:
        model = Model(args.model)
    except ModelError as e:
        print(f"model: {e}")
        return 2
    problems = validate(args.design, model)
    for line in problems:
        print(line)
    if problems:
        return 1
    print(f"VALID: {len(DOCUMENTS)} documents")
    return 0


if __name__ == "__main__":
    sys.exit(main())
