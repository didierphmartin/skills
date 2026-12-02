#!/usr/bin/env python3
"""Validate the five design documents of a web application against their schemas and the codemap model.

    validate.py --design <dir> --model <export dir> [--draft]

<dir> holds resources.json, entities.json, screens.json, auth.json and decisions.json. Exit 0 prints
`VALID: 5 documents`; exit 1 prints one `path: problem` line per problem (path = document name + JSON pointer);
exit 2 prints `model: <problem>` when the model export cannot be read.

Approved documents: decisions.json `approved_hash` holds the hash of each of the four documents and of
<dir>/openapi.yaml (R41: the API document is part of the approval), which must be there and match.

`--draft` checks the drafts discovery writes (`design/draft/`): an operation's `conversation` and `paging` may be
null (not judged yet), `decisions.json` is read from <dir> or, when it is not there, from its parent, the drafts
cannot be approved, and the approval hashes are not checked. Every other check runs.

Checks, in order: each document parses and matches its schema (schemas/*.schema.json, JSON Schema 2020-12); when
every document does, the cross-checks listed in references/documents.md ("Cross-checks"). Nothing here knows an
application: every name comes from the documents and the model.
"""
import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import yaml

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

SKILL = Path(__file__).resolve().parents[1]
DOCUMENTS = ["resources.json", "entities.json", "screens.json", "auth.json", "decisions.json"]
APPROVED = DOCUMENTS[:4]
EVIDENCE = re.compile(r"^ev:[0-9a-f]{12}$")
# a terminal key's name: PF1-PF24 or F1-F24, PA1-PA3, and ENTER or CLEAR written as the key's own name
TERMINAL_KEY = re.compile(r"\b(?:P?F\d{1,2}|PA[1-3])\b|^(?:ENTER|CLEAR)$")
# the model's language-neutral type kinds (codemap's typeExpr `t`) a page-variant type ref may name: every kind but
# `named`, `array` and `collection`, which a type ref resolves (the named type's id; the element type)
# the web APIs' types (java_model.WEB_APIS): a parameter of one an existing endpoint takes is the web container's
WEB_API_TYPES = tuple(f"library:{ns}.{api}." for ns in ("javax", "jakarta")
                      for api in ("servlet", "faces", "ws.rs", "websocket"))
NEUTRAL_KINDS = {"int", "decimal", "float", "bool", "char", "text", "date", "time", "timestamp", "record", "ref",
                 "function", "param", "unknown"}


class ModelError(Exception):
    pass


# ---------------------------------------------------------------- canonical form (documents.md, "Approval")

def _normal(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _normal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normal(v) for v in value]
    return value


def canonical_json(doc):
    """The bytes a document's approval hash is taken over."""
    return json.dumps(_normal(doc), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def document_hash(doc):
    return hashlib.sha256(canonical_json(doc)).hexdigest()


# ---------------------------------------------------------------- the model export

def _field_ids(fields, lazy, seen=()):
    """Every field id under these fields, following nested records, arrays and named types."""
    out = set()
    for f in fields or []:
        if f.get("id"):
            out.add(f["id"])
        out |= _type_ids(f.get("type") or {}, lazy, seen)
        out |= _field_ids(f.get("fields"), lazy, seen)
    return out


def _type_ids(t, lazy, seen):
    out = set()
    if t.get("t") == "named" and t.get("ref") in lazy and t["ref"] not in seen:
        out |= lazy[t["ref"]](seen + (t["ref"],))
    out |= _field_ids(t.get("fields"), lazy, seen)
    if isinstance(t.get("of"), dict):
        out |= _type_ids(t["of"], lazy, seen)
    return out


class Model:
    """What the cross-checks need from a codemap export: ids, evidence ids, screens, record and COMMAREA fields;
    for a Java export (the page variant) routines, class fields, served endpoints, type refs and web classes."""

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
        self.page_screens = {mid for (g, mid), d in docs.items() if g == "screens" and d.get("layout") == "page"}
        self.screen_fields = {mid: {f["name"] for f in d.get("fields", []) if f.get("name")}
                              for (g, mid), d in docs.items() if g == "screens"}
        self.ids = self.units | self.types | self.screens
        self.ids |= {f"transaction:{t}" for t in (self.root.get("transactions") or {})}
        defs = self.root.get("definitions") or {}
        self.queues = defs.get("queue") or {}
        self.ids |= {f"queue:{q}" for q in self.queues}
        self.procs = defs.get("proc") or {}
        self.ids |= {f"proc:{n}" for n in self.procs} | {f"job:{n}" for n in defs.get("job") or {}}
        self.stores = set()
        self.evidence = set()
        self.type_refs = set()  # every `ref` a model type states (a class id, a library id): a type ref's id
        for d in [self.root, order_doc, *docs.values()]:
            self._walk(d)
        self.ids |= self.stores

        type_docs = {mid: d for (g, mid), d in docs.items() if g == "types"}
        lazy = {mid: (lambda seen, d=d: _field_ids(d.get("fields"), lazy, seen)) for mid, d in type_docs.items()}
        self.type_fields = {mid: lazy[mid]((mid,)) for mid in type_docs}
        # a record is a type, or a field of a unit (the record a command reads INTO or writes FROM when no copybook
        # holds its layout); its fields are the field itself and every field under it
        def unit_records(fields):
            for f in fields or []:
                if f.get("id"):
                    self.type_fields.setdefault(f["id"], _field_ids([f], lazy))
                t = f.get("type") or {}
                unit_records(t.get("fields"))
                unit_records((t.get("of") or {}).get("fields") if isinstance(t.get("of"), dict) else None)
        for (g, mid), d in docs.items():
            if g == "units":
                unit_records(d.get("fields"))
        self.records = set(self.type_fields)

        self.unit_screens, self.commarea_fields, self.unit_lines = {}, set(), {}
        for (g, mid), d in docs.items():
            if g != "units":
                continue
            if isinstance(d.get("lines"), list) and len(d["lines"]) == 2:
                self.unit_lines[mid] = tuple(d["lines"])
            used = {s["screen"] for s in d.get("screens") or [] if s.get("layout") == "map"}
            used |= {s["store"] for s in d.get("stores") or [] if str(s.get("store", "")).startswith("screen:")
                     and s["store"] in self.screens}
            self.unit_screens[mid] = used
            self.commarea_fields |= self._commarea(d, lazy)
        self.screen_programs = sorted(u for u, used in self.unit_screens.items() if used)

        # the page variant: routine -> its unit, a unit's own field ids, (endpoint, routine) the units serve
        self.unit_docs = {mid: d for (g, mid), d in docs.items() if g == "units"}
        self.routine_unit, self.unit_fields, self.served = {}, {}, set()
        for mid, d in self.unit_docs.items():
            for r in d.get("routines") or []:
                if r.get("id"):
                    self.routine_unit[r["id"]] = mid
            self.unit_fields[mid] = {f["id"] for f in d.get("fields") or [] if f.get("id")}
            for sv in d.get("serves") or []:
                self.served.add((sv.get("endpoint"), sv.get("routine")))
        self._web = None

    @property
    def web_classes(self):
        """The web tier's unit ids, as discovery tells them (java_model.JavaModel.web_classes)."""
        if self._web is None:
            import java_model  # here, not at the top: java_model imports discover, which imports this module
            self._web = set(java_model.JavaModel(SimpleNamespace(root=self.root, units=self.unit_docs)).web_classes())
        return self._web

    @staticmethod
    def _commarea(unit, lazy):
        """The fields of every record a command of the unit names in its COMMAREA option."""
        roots = set()
        for r in unit.get("routines") or []:
            for c in r.get("commands") or []:
                opt = (c.get("options") or {}).get("COMMAREA")
                if isinstance(opt, dict) and opt.get("field"):
                    roots.add(opt["field"])
        out = set()

        def visit(fields):
            for f in fields or []:
                if f.get("id") in roots:
                    out.update(_field_ids([f], lazy))
                visit(f.get("fields"))
                visit((f.get("type") or {}).get("fields"))
        visit(unit.get("fields"))
        return out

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
                elif k == "ref" and isinstance(v, str):
                    self.type_refs.add(v)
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

def _draftable(node):
    """Draft schemas: a node marked x-draft-nullable also accepts null."""
    if isinstance(node, dict):
        node = {k: _draftable(v) for k, v in node.items()}
        if node.get("x-draft-nullable"):
            if "$ref" in node:
                # the referenced schema states its own type, which a null would still fail
                return {"anyOf": [{"type": "null"}, {k: v for k, v in node.items() if k != "x-draft-nullable"}]}
            node["type"] = [node["type"], "null"]
        return node
    if isinstance(node, list):
        return [_draftable(v) for v in node]
    return node


def _schemas(draft):
    found = {}
    for f in sorted((SKILL / "schemas").glob("*.schema.json")):
        schema = json.loads(f.read_text(encoding="utf-8"))
        found[f.name] = _draftable(copy.deepcopy(schema)) if draft else schema
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in found.values())
    return {doc: Draft202012Validator(found[doc.replace(".json", ".schema.json")], registry=registry)
            for doc in DOCUMENTS}


def _short(value):
    text = json.dumps(value)
    return text if len(text) <= 40 else text[:37] + "..."


def _say(err):
    v, value, inst = err.validator, err.validator_value, err.instance
    if v == "not" and value == {}:  # a key the schema forbids here (by kind, or by variant: x-message)
        return err.schema.get("x-message", "not allowed for this operation's kind")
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


# S29: a pattern rule's regex is matched against the whole value, in the browser (JavaScript) as here: only the
# syntax both read the same way is taken
NOT_PORTABLE = [
    (re.compile(r"\(\?P[<=>]"), "a Python named group (?P...)"),
    (re.compile(r"\(\?<[=!]"), "a lookbehind (?<= / (?<!"),
    (re.compile(r"\(\?>"), "an atomic group (?>...)"),
    (re.compile(r"(?<!\\)(?:[*+?}])\+"), "a possessive quantifier (*+, ++, ?+, }+)"),
    (re.compile(r"\(\?[aiLmsux-]+[:)]"), "inline flags such as (?i)"),
    (re.compile(r"\(\?#"), "a comment group (?#...)"),
    (re.compile(r"\\[AZzQEG]"), "an anchor or escape JavaScript reads otherwise (\\A, \\Z, \\z, \\Q, \\E, \\G)"),
]


def pattern_problems(regex, example, length):
    """What is wrong with a pattern rule's regex and example (S29), [] when nothing: the regex compiles, uses only
    syntax JavaScript reads the same way, and matches its example whole; the example fits the field (`length`, or
    None when unknown)."""
    if not isinstance(regex, str) or not regex:
        return ["the regex is missing"]
    try:
        compiled = re.compile(regex)
    except re.error as e:
        return [f"the regex {regex!r} does not compile ({e})"]
    out = [f"the regex {regex!r} uses {what}, which JavaScript does not read the same way"
           for pat, what in NOT_PORTABLE if pat.search(regex)]
    if not isinstance(example, str):
        return out + ["needs an example: a value the program's check accepts (the whole value matches the regex)"]
    if length is not None and len(example) > length:
        out.append(f"the example {example!r} is longer than the field ({length} characters)")
    if not compiled.fullmatch(example):
        out.append(f"the regex {regex!r} does not match the whole example {example!r} (a pattern is matched "
                   "against the whole value)")
    return out


def _locate(design, name, draft):
    path = Path(design) / name
    if draft and name == "decisions.json" and not path.exists():
        return Path(design).parent / name
    return path


def check_schemas(design, draft=False):
    """(documents, problems): the documents that parsed, one line per parse or schema problem."""
    validators = _schemas(draft)
    docs, problems = {}, []
    for name in DOCUMENTS:
        path = _locate(design, name, draft)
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
        problems += _schema_lines(validators[name], name, doc)
        docs[name] = doc
    return docs, problems


def _schema_lines(validator, name, doc):
    errors = sorted(validator.iter_errors(doc), key=lambda e: ([str(p) for p in e.absolute_path], _say(e)))
    lines = []
    for e in errors:
        line = name + "".join(f"/{p}" for p in e.absolute_path) + ": " + _say(e)
        if line not in lines:
            lines.append(line)
    return lines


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
    def __init__(self, docs, model, draft=False, api=False):
        """api: the API document (openapi.yaml) to check against approved_hash, None when it is missing, False
        when it is not checked."""
        self.d, self.m, self.draft, self.problems = docs, model, draft, []
        self.api = api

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

    def record(self, path, v):
        if v not in self.m.records:
            self.bad(path, f"{v} is not a record of the model (a type or a field of a unit)")

    def anyid(self, path, v):
        if v is not None and v not in self.m.ids:
            self.bad(path, f"unknown model id {v}")

    def record_field(self, path, v, record):
        """v is a field of the record type (said only when the record resolves; otherwise type() says it)."""
        if v is None:
            return
        if v not in self.m.ids:
            self.bad(path, f"unknown model id {v}")
        elif record in self.m.type_fields and v not in self.m.type_fields[record]:
            self.bad(path, f"{v} is not a field of {record}")

    def dup(self, seen, path, what, name, where=""):
        if name in seen:
            self.bad(path, f"duplicate {what} {name}{where}")
        seen.add(name)

    # Page variant (Java source): an operation with `call`, a resource whose operations have one, a form with
    # `layout: page`, an entity whose store is a unit of the model (a JPA entity class; a COBOL store is never a unit).
    # The map variant's checks name programs, map fields, conversations and COBOL stores, which the page variant
    # has none of: they skip page entries, and the page checks (call, page, pages, variants) check them instead.
    @staticmethod
    def _page_resource(r):
        return any("call" in o for o in r["operations"])

    def _page_entity(self, e):
        return e["store"] in self.m.units

    def type_ref(self, path, v):
        if v != "void" and v not in NEUTRAL_KINDS and v not in self.m.ids and v not in self.m.type_refs:
            self.bad(path, f"{v} is no type of the model (a model type id, a neutral kind such as text or int, or "
                           f"void)")

    def run(self):
        for name, doc in self.d.items():
            if name not in DOCUMENTS:
                continue
            got = doc["model"]["index_id"]
            if got != self.m.index_id:
                self.bad(f"{name}/model/index_id", f"{got} is not the model's index_id {self.m.index_id}")
            self.citations(doc, name)
        self.claims = {c["name"] for c in self.d["auth.json"]["claims"]}
        self.variants()
        self.resources()
        self.entities()
        self.forms()
        self.operations()
        self.messages()
        self.not_available()
        self.accounted()
        self.pages()
        self.auth()
        self.passwords()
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

    # ---- resources.json
    def resources(self):
        R = self.d["resources.json"]
        entity_stores = {e["store"] for e in self.d["entities.json"]["entities"]}
        self.ops = {}  # opRef -> (path, operation, resource)
        names = set()
        for i, r in enumerate(R["resources"]):
            rp = f"resources.json/resources/{i}"
            self.dup(names, rp + "/name", "resource name", r["name"])
            page = self._page_resource(r)
            if not page:
                self.record(rp + "/record", r["record"])
            if page:
                # the entity class its operations return or take, else their service class (spec §5): a unit; no
                # table is required (a service class's resource has none), the key is a field of the record
                self.unit(rp + "/store", r["store"])
                self.unit(rp + "/record", r["record"])
                if r["key"] is not None and r["key"] not in self.m.unit_fields.get(r["record"], ()):
                    self.bad(rp + "/key", f"{r['key']} is not a field of {r['record']}")
            elif r["store"].startswith("queue:"):
                # D4: the jobs a program submits through a TD queue: no table, no key
                if r["store"].split(":", 1)[1] not in self.m.queues:
                    self.bad(rp + "/store", f"the model defines no queue {r['store'].split(':', 1)[1]}")
                if any(o.get("job") is None for o in r["operations"]):
                    self.bad(rp + "/operations", f"resource {r['name']} is a queue's: its operations submit jobs "
                                                 f"(each names its job)")
            else:
                self.store(rp + "/store", r["store"])
                self.record_field(rp + "/key", r["key"], r["record"])
                if r["store"] not in entity_stores:
                    self.bad(rp + "/store", f"no entity has store {r['store']}")
            opnames = set()
            for j, o in enumerate(r["operations"]):
                op = f"{rp}/operations/{j}"
                self.dup(opnames, op + "/name", "operation name", o["name"], f" in resource {r['name']}")
                self.ops.setdefault(f"{r['name']}.{o['name']}", (op, o, r))
                if "call" not in o:     # a page operation names no program: call() checks its routine
                    self.unit(op + "/program", o["program"])
        for i, left in enumerate(R["left_out"]):
            if "program" in left:
                self.unit(f"resources.json/left_out/{i}/program", left["program"])
        qseen = set()
        for i, q in enumerate(R.get("queues") or []):
            qp = f"resources.json/queues/{i}"
            self.dup(qseen, qp + "/name", "queue", q["name"])
            d = self.m.queues.get(q["name"])
            if d is None:
                self.bad(qp + "/name", f"the model defines no queue {q['name']}")
            elif (d.get("attributes") or {}).get("queue_kind") != q["kind"] or d.get("recoverable") != q["recoverable"]:
                self.bad(qp, f"the model's queue {q['name']} is {(d.get('attributes') or {}).get('queue_kind')} with "
                             f"recoverable {d.get('recoverable')}")
        self.jobs()
        cseen = set()
        for i, c in enumerate(R.get("commareas") or []):
            cp = f"resources.json/commareas/{i}"
            self.dup(cseen, cp + "/program", "COMMAREA of", c["program"])
            self.unit(cp + "/program", c["program"])
            end = 0
            for k, part in enumerate(c["parts"]):
                pp = f"{cp}/parts/{k}"
                if part["field"] not in self.m.ids:
                    self.bad(pp + "/field", f"unknown model id {part['field']}")
                elif part["field"].split("#", 1)[0] != c["program"]:
                    self.bad(pp + "/field", f"{part['field']} is not an item of {c['program']}")
                if part["offset"] < end:
                    self.bad(pp + "/offset", f"the part starts at {part['offset']}, inside the part before it "
                                             f"(which ends at {end}): the parts are laid end to end, in order")
                end = max(end, part["offset"] + part["length"])
        model_tx = self.m.root.get("transactions") or {}
        seen = set()
        for i, t in enumerate(R.get("transactions") or []):
            tp = f"resources.json/transactions/{i}"
            self.dup(seen, tp + "/transid", "transaction", t["transid"])
            self.unit(tp + "/program", t["program"])
            if model_tx.get(t["transid"]) != t["program"]:
                self.bad(tp, f"the model's transaction {t['transid']} starts {model_tx.get(t['transid'])}, not "
                             f"{t['program']}")

    def jobs(self):
        """D4: each job is submitted by one action of a queue's resource, on the job's queue; its procedures are the
        model's; a store a data set binds has a table or is a path of one."""
        R = self.d["resources.json"]
        tables = {e["store"] for e in self.d["entities.json"]["entities"]}
        known = tables | {pa["store"] for e in self.d["entities.json"]["entities"] for pa in e.get("paths") or []}
        by_name = {}
        for i, j in enumerate(R.get("jobs") or []):
            jp = f"resources.json/jobs/{i}"
            self.dup(set(by_name), jp + "/name", "job", j["name"])
            by_name.setdefault(j["name"], (jp, j))
            if j["queue"] not in self.m.queues:
                self.bad(jp + "/queue", f"the model defines no queue {j['queue']}")
            for k, pr in enumerate(j["procs"]):
                if pr["name"] not in self.m.procs:
                    self.bad(f"{jp}/procs/{k}/name", f"the model defines no procedure {pr['name']}")
            for k, d in enumerate(j["datasets"]):
                if d["bind"].startswith("store:") and d["bind"][6:] not in known:
                    self.bad(f"{jp}/datasets/{k}/bind", f"{d['bind'][6:]} has no table and is no path of one")
        used = {}
        for i, r in enumerate(R["resources"]):
            for k, o in enumerate(r["operations"]):
                if o.get("job") is None:
                    continue
                op = f"resources.json/resources/{i}/operations/{k}"
                hit = by_name.get(o["job"])
                if hit is None:
                    self.bad(op + "/job", f"no job named {o['job']}")
                    continue
                if r["store"] != f"queue:{hit[1]['queue']}":
                    self.bad(op + "/job", f"{o['job']} is submitted through {hit[1]['queue']}, not the store of "
                                          f"resource {r['name']} ({r['store']})")
                if o["job"] in used:
                    self.bad(op + "/job", f"{o['job']} is already submitted by {used[o['job']]}")
                used[o["job"]] = f"{r['name']}.{o['name']}"
        for name, (jp, _) in by_name.items():
            if name not in used:
                self.bad(jp, f"no operation submits the job {name}")

    def not_available(self):
        for i, n in enumerate(self.d["resources.json"]["not_available"]):
            np_ = f"resources.json/not_available/{i}"
            self.unit(np_ + "/program", n["program"])
            for k, ref in enumerate(n["operations"]):
                if ref not in self.ops:
                    self.bad(f"{np_}/operations/{k}", f"unknown operation {ref}")
            for k, f in enumerate(n["forms"]):
                if f not in self.form_names:
                    self.bad(f"{np_}/forms/{k}", f"no form named {f}")
            seen = set()
            for k, o in enumerate(n.get("options") or []):
                self.dup(seen, f"{np_}/options/{k}/option", "option", o["option"], f" in {np_}")
            if n.get("options") and not n["forms"]:
                self.bad(f"{np_}/options", "menu options belong to a form: the entry lists none")

    def operations(self):
        """Per operation: request, paging, version, conversation (after the forms: rows read their lists)."""
        tables = {e["store"]: e for e in self.d["entities.json"]["entities"]}
        known = set(tables) | {pa["store"] for e in tables.values() for pa in e.get("paths") or []}
        states = {s["name"] for _, o, _ in self.ops.values() for s in o.get("state_to") or []}
        # a page form's input field keeps what is typed as state too (a value a web bean keeps across pages)
        states |= {fl["state_to"] for f in self.d["screens.json"]["forms"] if f.get("layout") == "page"
                   for fl in f["fields"] if fl.get("state_to") and fl["input"]}
        called = {}
        for ref, (op, o, r) in self.ops.items():
            where = f" in operation {ref}"
            mine = {r["store"]} | {pa["store"] for pa in (tables.get(r["store"]) or {}).get("paths") or []}
            for k, mid in enumerate(o["model_ids"]):
                if mid in known and mid not in mine:
                    self.bad(f"{op}/model_ids/{k}", f"{mid} is neither the store of resource {r['name']} nor a "
                             f"path of its table")
            accessed = set()
            for k, st in enumerate(o.get("stores") or []):
                sp = f"{op}/stores/{k}"
                if "call" in o:
                    self.unit(sp + "/store", st["store"])     # an entity class
                else:
                    self.store(sp + "/store", st["store"])
                self.dup(accessed, sp, "store access", f"{st['store']} {st['access']}", where)
                if st["store"] not in known:
                    self.bad(sp + "/store", f"{st['store']} has no table and is no path of one: the backend could "
                                            f"not keep its records")
            request = set()
            for k, q in enumerate(o["request"]):
                self.dup(request, f"{op}/request/{k}/name", "request field", q["name"], where)
                self.anyid(f"{op}/request/{k}/field", q["field"])
            for k, m in enumerate(o.get("merged") or []):
                self.unit(f"{op}/merged/{k}/program", m["program"])
                if o["kind"] != "read":
                    self.bad(f"{op}/merged", "only a read merges other reads")
            cursor = set()
            paging = o.get("paging")
            if paging:
                for k, order in enumerate(paging["order"]):
                    self.anyid(f"{op}/paging/order/{k}/field", order["field"])
                for k, ck in enumerate(paging["cursor_keys"]):
                    self.dup(cursor, f"{op}/paging/cursor_keys/{k}/name", "cursor key", ck["name"], where)
                    self.anyid(f"{op}/paging/cursor_keys/{k}/field", ck["field"])
                for side in ("next_from", "previous_from"):
                    for k, kv in enumerate(paging[side]):
                        if kv["key"] not in cursor:
                            self.bad(f"{op}/paging/{side}/{k}/key", f"no cursor key named {kv['key']}")
                        self.anyid(f"{op}/paging/{side}/{k}/field", kv["field"])
                if paging.get("end_when"):
                    self.anyid(f"{op}/paging/end_when/field", paging["end_when"]["field"])
            versions = set()
            for k, v in enumerate(o.get("version") or []):
                self.dup(versions, f"{op}/version/{k}/name", "version value", v["name"], where)
                self.anyid(f"{op}/version/{k}/field", v["field"])
            if o.get("key_from") == "allocated" and r.get("key"):
                for k, q in enumerate(o["request"]):
                    if q.get("field") == r["key"]:
                        self.bad(f"{op}/request/{k}", f"{ref} allocates its key (key_from allocated): no request "
                                                      f"field gives the key {r['key']}")
            replayed = None
            if "uses_version" in o:
                target = self.ops.get(o["uses_version"])
                if (target is None or target[2] is not r or target[1]["kind"] != "read"
                        or not target[1].get("version")):
                    self.bad(op + "/uses_version",
                             f"{o['uses_version']} is not a read operation of resource {r['name']} with a version")
                else:
                    replayed = {v["name"] for v in target[1]["version"]}
            if "call" in o:
                self.call(op, ref, o, request, states, called)
            if o.get("conversation") is not None:
                self.conversation(op + "/conversation", ref, o, request, cursor, replayed, paging)
            for side in ("next_exchange", "previous_exchange"):
                if paging and paging.get(side):
                    self.exchange(f"{op}/paging/{side}", paging[side], ref, o, request, cursor, replayed)

    def call(self, op, ref, o, request, states, called):
        """A page operation's service method (spec §8): a routine of the model and of `call.unit`, of no web class
        unless the operation keeps the REST endpoint it serves; one operation per service method (identified by
        `call.interface`, else `call.routine`); every parameter source resolves; types are the model's."""
        c, cp = o["call"], op + "/call"
        self.unit(cp + "/unit", c["unit"])
        owner = self.m.routine_unit.get(c["routine"])
        if owner is None:
            self.bad(cp + "/routine", f"{c['routine']} is not a routine of the model")
        else:
            if owner != c["unit"]:
                self.bad(cp + "/routine", f"{c['routine']} is not a routine of {c['unit']}")
            if owner in self.m.web_classes and o.get("endpoint") is None:
                self.bad(cp + "/routine", f"{c['routine']} is a routine of the web class {owner}: an operation calls "
                                          "a service method (a web class's routine only with `endpoint`, a REST "
                                          "endpoint the routine serves)")
        if c.get("interface") is not None and c["interface"] not in self.m.routine_unit:
            self.bad(cp + "/interface", f"{c['interface']} is not a routine of the model")
        ep = o.get("endpoint")
        if ep is not None and (f"{ep['method']} {ep['path']}", c["routine"]) not in self.m.served:
            self.bad(op + "/endpoint", f"{ep['method']} {ep['path']} is not an endpoint {c['routine']} serves")
        ident = c.get("interface") or c["routine"]
        if ident in called:
            self.bad(cp, f"{ident} is already called by operation {called[ident]}: one operation per service method")
        called.setdefault(ident, ref)
        taken = set()
        blocked = {x for n in self.d["resources.json"]["not_available"] for x in n["operations"]}
        for k, prm in enumerate(c["params"]):
            pp = f"{cp}/params/{k}"
            self.type_ref(pp + "/type", prm["type"])
            src = prm["from"]
            if src is None:
                # a draft's unresolved parameter (its param_* question); once approved, only an operation listed in
                # not_available (approve.py: no rule gave it a source) or the web container's parameter of an
                # existing endpoint (a web API type, e.g. @Context UriInfo: no request value)
                if not self.draft and ref not in blocked and not (
                        o.get("endpoint") and prm["type"].startswith(WEB_API_TYPES)):
                    self.bad(pp + "/from", f"no source for {prm['name']}: the operation is listed in no "
                                           f"not_available entry")
                continue
            kind, _, name = src.partition(".")
            if kind == "server":
                # the REST layer calls that routine for the value: a service or utility routine of the model
                owner = self.m.routine_unit.get(name)
                if owner is None:
                    self.bad(pp + "/from", f"{name} is not a routine of the model")
                elif owner in self.m.web_classes:
                    self.bad(pp + "/from", f"{name} is a routine of the web class {owner}: the server calls a "
                                           f"service or utility routine for the value")
            elif kind == "state":
                if name not in states:
                    self.bad(pp + "/from", f"{src} is set by no operation's state_to nor any page field's")
            else:
                self.source(pp + "/from", src, ref, o, request, set(), None)
                if kind == "request":
                    taken.add(name)
        for k, q in enumerate(o["request"]):
            if q["name"] not in taken:
                self.bad(f"{op}/request/{k}/name", f"request field {q['name']} is the source of no parameter of {ref}")
        # a request field bound to a bean property is typed on a form offering the operation (its pages merged into
        # it): a value typed on another page is a value the web tier keeps across pages (state), never this request's
        offering = [f for f in self.d["screens.json"]["forms"] if f.get("layout") == "page"
                    and any(e["operation"] == ref for e in f["entries"])]
        bound = {fl.get("binding") for f in offering for fl in f["fields"]}
        for k, q in enumerate(o["request"]):
            if offering and q.get("field") is not None and q["field"] not in bound:
                self.bad(f"{op}/request/{k}/field", f"{q['field']} is no field of a form offering {ref} "
                                                    f"({', '.join(f['name'] for f in offering)})")
        self.type_ref(cp + "/returns/type", c["returns"]["type"])
        names = set()
        for k, st in enumerate(o.get("state_to") or []):
            sp = f"{op}/state_to/{k}"
            self.dup(names, sp + "/name", "state value", st["name"], f" in operation {ref}")
            if st["from"] != "returns" and st["from"] not in self.m.unit_fields.get(c["returns"]["type"], ()):
                self.bad(sp + "/from", f"{st['from']} is not a field of the returned type {c['returns']['type']}")

    def source(self, path, src, ref, o, request, cursor, replayed):
        kind, _, name = src.partition(".")
        if kind == "request" and name not in request:
            self.bad(path, f"{src} names no request field of {ref}")
        elif kind == "cursor" and name not in cursor:
            self.bad(path, f"{src} names no cursor key of {ref}")
        elif kind == "version":
            if "uses_version" not in o:
                self.bad(path, f"{src} needs uses_version on {ref}")
            elif replayed is not None and name not in replayed:
                self.bad(path, f"{src} names no version value of {o['uses_version']}")
        elif kind == "claim" and name not in self.claims:
            self.bad(path, f"{src} names no claim of auth.json")

    def exchange(self, xp, x, ref, o, request, cursor, replayed):
        program = o["program"]
        fields = self.m.program_fields(program)
        for n, f in enumerate(x["fields_from"]):
            if program in self.m.units:
                self.map_field(f"{xp}/fields_from/{n}/map_field", f["map_field"], fields, f"the screens of {program}")
            self.source(f"{xp}/fields_from/{n}/from", f["from"], ref, o, request, cursor, replayed)
        claimed = {c["commarea_field"]: c["name"] for c in self.d["auth.json"]["claims"]}
        for n, s in enumerate(x["state_from"]):
            self.anyid(f"{xp}/state_from/{n}/field", s["field"])
            if s["field"] in claimed:
                self.bad(f"{xp}/state_from/{n}/field", f"{s['field']} is the COMMAREA field of the claim "
                                                       f"{claimed[s['field']]}: who the user is comes from the JWT only")
            self.source(f"{xp}/state_from/{n}/from", s["from"], ref, o, request, cursor, replayed)

    def conversation(self, cp, ref, o, request, cursor, replayed, paging):
        program = o["program"]
        known = program in self.m.units
        fields = self.m.program_fields(program)
        owner = f"the screens of {program}"
        exchanges = o["conversation"]["exchanges"]
        messages = {m["id"]: m for m in self.d["resources.json"]["messages"]}
        for k, x in enumerate(exchanges):
            xp = f"{cp}/exchanges/{k}"
            self.exchange(xp, x, ref, o, request, cursor, replayed)
            if x.get("confirms"):
                if k == len(exchanges) - 1:
                    self.bad(xp + "/confirms", "the last exchange confirms nothing: the user confirms before an "
                                               "exchange that follows it")
                cm = x["confirm_message"]
                m = messages.get(cm["id"])
                if m is None:
                    self.bad(xp + "/confirm_message/id", f"no message named {cm['id']}")
                elif ref not in m["operations"] or m["program"] != program:
                    self.bad(xp + "/confirm_message/id", f"{cm['id']} is no message of {program} attached to {ref}")
                if known:
                    self.map_field(xp + "/confirm_message/map_field", cm["map_field"], fields, owner)
                if m is not None:
                    given = {v["placeholder"] for v in m.get("message_values") or []}
                    for hole in sorted(set(re.findall(r"\{([^{}]+)\}", m["text"])) - given):
                        self.bad(xp + "/confirm_message/id", f"{cm['id']} holds {{{hole}}} with no message_values "
                                                             f"entry: the client cannot show the program's words")
                if m is not None and m.get("map_fields") is not None and cm["map_field"] not in m["map_fields"]:
                    self.bad(xp + "/confirm_message/map_field", f"{cm['map_field']} is not where {cm['id']} is shown "
                                                                f"(its field reaches {', '.join(m['map_fields']) or 'no map field'})")
        result = o["conversation"]["result"]
        tos = set()
        secret = self.password_map_field()
        for n, f in enumerate(result["fields"]):
            if known:
                self.map_field(f"{cp}/result/fields/{n}/map_field", f["map_field"], fields, owner)
            if secret == (program, f["map_field"]):
                self.bad(f"{cp}/result/fields/{n}/map_field", f"{f['map_field']} is the login's password field: a "
                                                              "response never carries it")
            self.dup(tos, f"{cp}/result/fields/{n}/to", "response field", f["to"])
        if known and result["message"] is not None:
            self.map_field(f"{cp}/result/message", result["message"], fields, owner)
        if known and result.get("info_message") is not None:
            self.map_field(f"{cp}/result/info_message", result["info_message"], fields, owner)
        nxt = result["next"]
        if isinstance(nxt, str):
            self.unit(f"{cp}/result/next", nxt)
        elif isinstance(nxt, list):
            for n, t in enumerate(nxt):
                tp = f"{cp}/result/next/{n}"
                self.unit(tp + "/unit", t["unit"])
                when = t["when"]
                if when is None and n != len(nxt) - 1:
                    self.bad(tp + "/when", "only the last transfer may have no condition")
                elif when is not None and "field" in when:
                    self.anyid(tp + "/when/field", when["field"])
                elif when is not None and when.get("claim") not in self.claims:
                    self.bad(tp + "/when/claim", f"{when['claim']} names no claim of auth.json")
        for n, s in enumerate(result["state_to"]):
            self.anyid(f"{cp}/result/state_to/{n}/field", s["field"])
        rows = result.get("rows")
        if rows:
            lists = [lst for f in self.offering.get(ref, []) for lst in f["lists"] if lst["name"] == rows["list"]]
            if not lists:
                self.bad(f"{cp}/result/rows/list", f"no list named {rows['list']} in a form offering {ref}")
            columns = {c["name"] for lst in lists for c in lst["columns"]}
            row_tos = set()
            for n, c in enumerate(rows["columns"]):
                if lists and c["column"] not in columns:
                    self.bad(f"{cp}/result/rows/columns/{n}/column",
                             f"no column named {c['column']} in list {rows['list']}")
                self.dup(row_tos, f"{cp}/result/rows/columns/{n}/to", "response field", c["to"])
            if lists and paging and paging["page_size"] != lists[0]["rows"]:
                self.bad(cp.rsplit("/", 1)[0] + "/paging/page_size",
                         f"{paging['page_size']} is not the rows of list {rows['list']} ({lists[0]['rows']})")

    def messages(self):
        ids = set()
        for i, msg in enumerate(self.d["resources.json"]["messages"]):
            mp = f"resources.json/messages/{i}"
            self.dup(ids, mp + "/id", "message id", msg["id"])
            self.unit(mp + "/program", msg["program"])
            self.anyid(mp + "/field", msg["field"])
            if not msg["operations"] and not msg["forms"]:
                self.bad(mp, f"message {msg['id']} is attached to no operation or form")
            for k, ref in enumerate(msg["operations"]):
                if ref not in self.ops:
                    self.bad(f"{mp}/operations/{k}", f"unknown operation {ref}")
            for k, f in enumerate(msg["forms"]):
                if f not in self.form_names:
                    self.bad(f"{mp}/forms/{k}", f"no form named {f}")
            holes = set(re.findall(r"\{([^{}]+)\}", msg["text"]))
            fields = self.m.program_fields(msg["program"])
            for k, v in enumerate(msg.get("message_values") or []):
                if v["placeholder"] not in holes:
                    self.bad(f"{mp}/message_values/{k}/placeholder", f"no {{{v['placeholder']}}} in the message's text")
                for n, c in enumerate(v["cases"]):
                    if msg["program"] in self.m.units and c["when"]["field"] not in fields:
                        self.bad(f"{mp}/message_values/{k}/cases/{n}/when/field",
                                 f"{c['when']['field']} is not a field of the screens of {msg['program']}")

    # ---- entities.json
    def entities(self):
        tables = set()
        for i, e in enumerate(self.d["entities.json"]["entities"]):
            ep = f"entities.json/entities/{i}"
            self.dup(tables, ep + "/table", "table name", e["table"])
            if self._page_entity(e):
                self.unit(ep + "/record", e["record"])        # the entity class (its store is a unit)
            else:
                self.store(ep + "/store", e["store"])
                self.record(ep + "/record", e["record"])
            cols = set()
            for j, c in enumerate(e["columns"]):
                self.dup(cols, f"{ep}/columns/{j}/name", "column name", c["name"], f" in table {e['table']}")
                self.record_field(f"{ep}/columns/{j}/field", c["field"], e["record"])
            where = f" in table {e['table']}"
            for j, c in enumerate(e["primary_key"] or []):
                if c not in cols:
                    self.bad(f"{ep}/primary_key/{j}", f"no column named {c}{where}")
            for j, ix in enumerate(e["indexes"]):
                for k, c in enumerate(ix["columns"]):
                    if c not in cols:
                        self.bad(f"{ep}/indexes/{j}/columns/{k}", f"no column named {c}{where}")
            for j, dec in enumerate(e["decisions"]):
                self.anyid(f"{ep}/decisions/{j}/field", dec["field"])
        self.paths()

    def paths(self):
        """An alternate-index path reads the table through one of its indexes; its store has no table and no
        resource of its own, and belongs to one table only."""
        E = self.d["entities.json"]["entities"]
        tables = {e["store"]: (k, e["table"]) for k, e in reversed(list(enumerate(E)))}
        resources = {r["store"]: r["name"] for r in self.d["resources.json"]["resources"]}
        seen = {}
        for i, e in enumerate(E):
            indexes = {ix["name"]: ix for ix in e["indexes"]}
            for j, path in enumerate(e.get("paths") or []):
                pp = f"entities.json/entities/{i}/paths/{j}"
                store = path["store"]
                self.store(pp + "/store", store)
                if store in tables:
                    k, t = tables[store]
                    self.bad(pp + "/store", f"{store} has a table of its own ({t}, entities/{k}): a path's store "
                             f"has none")
                if store in resources:
                    self.bad(pp + "/store", f"{store} is the store of the resource {resources[store]}: a path's "
                             f"store has none (its reads are the table's resource's)")
                if store in seen:
                    self.bad(pp + "/store", f"{store} is already a path of the table {seen[store]}")
                seen.setdefault(store, e["table"])
                ix = indexes.get(path["index"])
                if ix is None:
                    self.bad(pp + "/index", f"no index named {path['index']} in table {e['table']}")
                elif ix["unique"] != path["unique"]:
                    self.bad(pp + "/unique", f"{json.dumps(path['unique'])} is not the index {ix['name']}'s "
                             f"unique ({json.dumps(ix['unique'])})")

    def passwords(self):
        login = self.d["auth.json"]["login"]
        for i, e in enumerate(self.d["entities.json"]["entities"]):
            ep = f"entities.json/entities/{i}"
            hashes = [(j, c) for j, c in enumerate(e["columns"]) if c.get("role") == "password_hash"]
            if login is None or e["store"] != login["user_store"]:
                for j, _ in hashes:
                    self.bad(f"{ep}/columns/{j}/role", "a password_hash column outside the login's user table")
            elif not hashes:
                self.bad(ep, f"table {e['table']} holds the login's users but has no password_hash column")
            elif len(hashes) > 1:
                self.bad(ep, f"table {e['table']} has {len(hashes)} password_hash columns")
            elif hashes[0][1]["field"] != login["password"]:
                j, c = hashes[0]
                self.bad(f"{ep}/columns/{j}/field", f"the password_hash column holds {c['field']}, "
                                                    f"not the login's password {login['password']}")

    # ---- screens.json
    def forms(self):
        S = self.d["screens.json"]
        resources = {r["name"] for r in self.d["resources.json"]["resources"]}
        self.form_names, names = {}, set()
        for i, f in enumerate(S["forms"]):
            self.dup(names, f"screens.json/forms/{i}/name", "form name", f["name"])
            self.form_names.setdefault(f["name"], f)
        self.offering, self.login_forms = {}, []
        for i, f in enumerate(S["forms"]):
            fp = f"screens.json/forms/{i}"
            # a page form (Java source): the map variant's map field, row and terminal key checks do not apply
            page = f.get("layout") == "page"
            if f["kind"] == "login":
                if self.login_forms:
                    self.bad(fp + "/kind", f"a second login form (the first is {self.login_forms[0]})")
                self.login_forms.append(f["name"])
            for j, p in enumerate(f["programs"]):
                self.unit(f"{fp}/programs/{j}", p)
            for j, s in enumerate(f["screens"]):
                self.screen(f"{fp}/screens/{j}", s)
                if page and s in self.m.screens and s not in self.m.page_screens:
                    self.bad(f"{fp}/screens/{j}", f"{s} is not a page screen of the model")
            if f["resource"] is not None and f["resource"] not in resources:
                self.bad(fp + "/resource", f"no resource named {f['resource']}")
            sections = {s["name"] for s in f["sections"]}
            fields = set()
            for j, fl in enumerate(f["fields"]):
                lp = f"{fp}/fields/{j}"
                fields.add(fl["name"])
                # a page field has no map field: its element is the page's, its binding a model id
                if self.form_screen(lp + "/screen", fl["screen"], f) and not page:
                    self.map_field(lp + "/map_field", fl["map_field"], self.m.screen_fields[fl["screen"]],
                                   fl["screen"])
                if page:
                    self.anyid(lp + "/binding", fl["binding"])
                    if fl.get("state_to") is not None and not fl["input"]:
                        self.bad(lp + "/state_to", "only an input field keeps what is typed as state")
                if fl["section"] is not None and fl["section"] not in sections:
                    self.bad(lp + "/section", f"no section named {fl['section']} in form {f['name']}")
            for j, lst in enumerate(f["lists"]):
                lp = f"{fp}/lists/{j}"
                ok = self.form_screen(lp + "/screen", lst["screen"], f)
                for k, col in enumerate(lst["columns"]):
                    cp = f"{lp}/columns/{k}"
                    fields.add(col["name"])
                    if page:
                        continue        # a page list has no rows and its columns no map fields
                    if len(col["map_fields"]) != lst["rows"]:
                        self.bad(cp + "/map_fields", f"{len(col['map_fields'])} map fields for {lst['rows']} rows")
                    if ok:
                        for n, mf in enumerate(col["map_fields"]):
                            self.map_field(f"{cp}/map_fields/{n}", mf, self.m.screen_fields[lst["screen"]],
                                           lst["screen"])
            entries = set()
            for j, e in enumerate(f["entries"]):
                entries.add(e["name"])
                ep = f"{fp}/entries/{j}/operation"
                if e["operation"] is None and page:
                    # a page entry judgment links to its operation (a form posting to a front controller, a call
                    # through an HTTP client): null in a draft only, which the final schema enforces
                    continue
                self.offering.setdefault(e["operation"], []).append(f)
                if e["operation"] not in self.ops:
                    self.bad(ep, f"unknown operation {e['operation']}")
                elif page:
                    pass        # a page runs the operations of several resources: its own resource is not theirs
                elif f["resource"] is None:
                    self.bad(ep, f"{e['operation']} is an entry of form {f['name']}, which has no resource")
                elif self.ops[e["operation"]][2]["name"] != f["resource"]:
                    self.bad(ep, f"{e['operation']} is not an operation of the form's resource {f['resource']}")
            for j, a in enumerate(f.get("actions") or []):
                if a["entry"] not in entries:
                    self.bad(f"{fp}/actions/{j}/entry", f"no entry named {a['entry']} in form {f['name']}")
                then = a.get("then")
                if then is not None and then["target"] not in self.form_names:
                    self.bad(f"{fp}/actions/{j}/then/target", f"no form named {then['target']}")
            for j, k in enumerate(f.get("keys") or []):
                if TERMINAL_KEY.search(k["label"]):
                    self.bad(f"{fp}/keys/{j}/label", f"{k['label']!r} names a terminal key: a key's label says what it "
                                                     "does (the web form has buttons, no function keys)")
                if k.get("screen") is not None:
                    self.form_screen(f"{fp}/keys/{j}/screen", k["screen"], f)
                if k["does"] == "entry" and k["target"] not in entries:
                    self.bad(f"{fp}/keys/{j}/target", f"no entry named {k['target']} in form {f['name']}")
                if k["does"] == "navigate" and k["target"] not in self.form_names:
                    self.bad(f"{fp}/keys/{j}/target", f"no form named {k['target']}")
                then = k.get("then")
                if then is not None:
                    if k["does"] not in ("entry", "submit"):
                        self.bad(f"{fp}/keys/{j}/then", "only a key that runs an entry or submits has a then")
                    if then["does"] == "navigate" and then["target"] not in self.form_names:
                        self.bad(f"{fp}/keys/{j}/then/target", f"no form named {then['target']}")
            for j, u in enumerate(f.get("first_failure_only") or []):
                if u not in f["programs"]:
                    self.bad(f"{fp}/first_failure_only/{j}", f"{u} is not one of the form's programs")
            rule_ids = set()
            for j, r in enumerate(f["rules"]):
                if r.get("id") is not None:
                    self.dup(rule_ids, f"{fp}/rules/{j}/id", "rule id", r["id"], f" in form {f['name']}")
                if r["field"] not in fields:
                    self.bad(f"{fp}/rules/{j}/field", f"no field or list column named {r['field']} in form {f['name']}")
                if r.get("screen") is not None:
                    self.form_screen(f"{fp}/rules/{j}/screen", r["screen"], f)
                if r.get("lines"):
                    self.rule_lines(f"{fp}/rules/{j}/lines", r["lines"], f)
                for k, ref in enumerate(r.get("operations") or []):
                    rp = f"{fp}/rules/{j}/operations/{k}"
                    if ref not in self.ops:
                        self.bad(rp, f"unknown operation {ref}")
                    # a page operation runs no program: a program rule's lines are in a web class of the form
                    # (rule_lines above), which calls the service method
                    elif r.get("lines") and "call" not in self.ops[ref][1] and r["lines"]["unit"] not in [
                            self.ops[ref][1]["program"], *(m["program"] for m in self.ops[ref][1].get("merged") or [])]:
                        self.bad(rp, f"{ref} runs {self.ops[ref][1]['program']}, not {r['lines']['unit']} "
                                     f"(the rule's lines)")
                inputs = {x["name"] for x in f["fields"] if x.get("input")
                          and (r.get("screen") is None or x.get("screen") in (r["screen"], None))}
                for k, c in enumerate(r.get("when") or []):
                    if c["field"] not in inputs:
                        self.bad(f"{fp}/rules/{j}/when/{k}/field",
                                 f"no input field named {c['field']} in form {f['name']}"
                                 + (f" on {r['screen']}" if r.get("screen") else ""))
                if r.get("when") and r["kind"] == "custom":
                    self.bad(f"{fp}/rules/{j}/when", "a custom rule runs on the server only: it has no `when`")
                if r["kind"] == "pattern":
                    sizes = [x.get("length") for x in [*f["fields"], *(c for li in f["lists"] for c in li["columns"])]
                             if x["name"] == r["field"] and (r.get("screen") is None or x.get("screen", r["screen"])
                                                            in (r["screen"], None))]
                    for problem in pattern_problems(r["params"].get("regex"), r["params"].get("example"),
                                                    max([n for n in sizes if n is not None], default=None)):
                        self.bad(f"{fp}/rules/{j}/params", f"form {f['name']}, field {r['field']}, pattern rule: "
                                                           f"{problem}")
                for k, part in enumerate((r["params"].get("parts") or []) if r["kind"] == "date" else []):
                    if part not in fields:
                        self.bad(f"{fp}/rules/{j}/params/parts/{k}", f"no field named {part} in form {f['name']}")
                    elif k == 0 and part != r["field"]:
                        self.bad(f"{fp}/rules/{j}/params/parts/0", f"the first part is the rule's field {r['field']}")
                texts = [r["message"], *((r["params"].get("messages") or {}).values() if r["kind"] == "date" else [])]
                holes = {n for t in texts if t for n in re.findall(r"\{([^}]+)\}", t)}
                filled = set()
                for k, v in enumerate(r.get("message_values") or []):
                    filled.add(v["name"])
                    if v["name"] not in holes:
                        self.bad(f"{fp}/rules/{j}/message_values/{k}/name", f"no {{{v['name']}}} in the rule's messages")
                    self.rule_lines(f"{fp}/rules/{j}/message_values/{k}/lines", v["lines"], f)
                for n in sorted(holes - filled):
                    self.bad(f"{fp}/rules/{j}/message", f"{{{n}}} has no message_values entry: a message the program "
                                                        f"fills at run time is no client message")
                if r["kind"] == "custom":
                    pointer = f"/forms/{i}/rules/{j}"
                    # the question's place in these documents: final_path when approval moved the entry
                    if not any(q["document"] == "screens.json" and q.get("final_path", q["path"]) == pointer
                               for q in self.d["decisions.json"]["questions"]):
                        self.bad(f"{fp}/rules/{j}", f"a custom rule needs a decisions.json question at {pointer}")
        for i, f in enumerate(S["forms"]):
            for j, lst in enumerate(f["lists"]):
                self.row_actions(f"screens.json/forms/{i}/lists/{j}", lst, f)
                if f.get("layout") != "page":
                    # a page list's operation returns its rows with no `rows` mapping to tell which list it fills;
                    # discovery drafts no page filter
                    self.filters(f"screens.json/forms/{i}/lists/{j}", lst, f)
            for j, n in enumerate(f["navigation"]):
                if n["to"] not in self.form_names:
                    self.bad(f"screens.json/forms/{i}/navigation/{j}/to", f"no form named {n['to']}")
                elif n.get("entry") is not None and n["entry"] not in {e["name"] for e in self.form_names[n["to"]]["entries"]}:
                    self.bad(f"screens.json/forms/{i}/navigation/{j}/entry", f"no entry named {n['entry']} in form {n['to']}")
        for ref, (op, o, _) in self.ops.items():
            # a page operation may be offered by no form: discovery drafts one per service method the web tier
            # reaches, from servlets and pages that are no form too, and an existing REST endpoint is one whatever
            # page uses it (spec §5)
            if ref not in self.offering and "call" not in o:
                self.bad(op, f"operation {ref} is used by no form entry")

    def row_actions(self, lp, lst, form):
        """A list's row actions: an input column of the list, another column as the key, distinct values, the
        list program's lines, and an entry of an existing form."""
        cols = {c["name"]: c for c in lst["columns"]}
        seen = set()
        page = form.get("layout") == "page"
        for k, a in enumerate(lst.get("actions") or []):
            ap = f"{lp}/actions/{k}"
            if page:
                # a page row action is a command in a column of the row: no selection value is typed, no lines
                # needed
                if a["column"] not in cols:
                    self.bad(ap + "/column", f"{a['column']} is no column of the list {lst['name']}")
            elif a["column"] not in cols or not cols[a["column"]]["input"]:
                self.bad(ap + "/column", f"{a['column']} is no input column of the list {lst['name']}")
            if a["key_from"] not in cols or a["key_from"] == a["column"]:
                self.bad(ap + "/key_from", f"{a['key_from']} is no other column of the list {lst['name']}")
            for v in a.get("values") or []:
                self.dup(seen, ap + "/values", "selection value", f"{a['column']}={v}", f" in list {lst['name']}")
            if a.get("lines") is not None:
                self.rule_lines(ap + "/lines", a["lines"], form)
            target = self.form_names.get(a["form"])
            if target is None:
                self.bad(ap + "/form", f"no form named {a['form']}")
            elif a["entry"] not in {e["name"] for e in target["entries"]}:
                self.bad(ap + "/entry", f"no entry named {a['entry']} in form {a['form']}")
            for n, fl in enumerate(a.get("fill") or []):
                if fl["column"] not in cols or fl["column"] in (a["column"], a["key_from"]):
                    self.bad(f"{ap}/fill/{n}/column", f"{fl['column']} is no other column of the list {lst['name']}")
                if target is not None and not any(x["name"] == fl["field"] and x["input"] for x in target["fields"]):
                    self.bad(f"{ap}/fill/{n}/field", f"{fl['field']} is no input field of form {a['form']}")

    def filters(self, lp, lst, form):
        """A list's filters (C4): an input field of the form outside the list, filling a request field of the
        list's operation (the one whose rows are this list) that its first exchange types into that field; lines
        of one of the form's programs."""
        fields = {x["name"]: x for x in form["fields"]}
        ops = [self.ops[e["operation"]][1] for e in form["entries"] if e["operation"] in self.ops
               and ((self.ops[e["operation"]][1].get("conversation") or {}).get("result") or {}).get("rows", {})
               .get("list") == lst["name"]]
        seen = set()
        for k, flt in enumerate(lst.get("filters") or []):
            fp = f"{lp}/filters/{k}"
            self.dup(seen, fp + "/field", "filter", flt["field"], f" in list {lst['name']}")
            fl = fields.get(flt["field"])
            if fl is None or not fl["input"]:
                self.bad(fp + "/field", f"{flt['field']} is no input field of form {form['name']} (outside the list)")
            if not ops:
                self.bad(fp, f"no operation of form {form['name']} lists the rows of {lst['name']}")
            for o in ops:
                if flt["query"] not in {q["name"] for q in o["request"]}:
                    self.bad(fp + "/query", f"{flt['query']} is no request field of the list operation {o['name']}")
                    continue
                first = ((o.get("conversation") or {}).get("exchanges") or [None])[0]
                if first is not None and fl is not None and {"map_field": fl["map_field"],
                                                             "from": f"request.{flt['query']}"} not in [
                        {"map_field": x["map_field"], "from": x["from"]} for x in first["fields_from"]]:
                    self.bad(fp + "/query", f"the first exchange of {o['name']} does not type request.{flt['query']} "
                                            f"into {fl['map_field']}")
            self.rule_lines(fp + "/lines", flt["lines"], form)
            for n, rid in enumerate(flt["rules"]):
                rule = next((r for r in form["rules"] if r.get("id") == rid), None)
                if rule is None:
                    self.bad(f"{fp}/rules/{n}", f"no rule with the id {rid} in form {form['name']}")
                elif rule["field"] != flt["field"]:
                    self.bad(f"{fp}/rules/{n}", f"the rule {rid} checks {rule['field']}, not {flt['field']}")

    def rule_lines(self, path, lines, form):
        unit = lines["unit"]
        if unit not in form["programs"]:
            self.bad(path + "/unit", f"{unit} is not one of the form's programs")
            return
        span = self.m.unit_lines.get(unit)
        if span is None and unit in self.m.units:
            self.bad(path, f"the lines of {unit} are not known in the model: lines {lines['from']}-{lines['to']} "
                           f"cannot be checked")
        elif lines["from"] > lines["to"] or (span and not (span[0] <= lines["from"] and lines["to"] <= span[1])):
            where = f" ({span[0]}-{span[1]})" if span else ""
            self.bad(path, f"lines {lines['from']}-{lines['to']} are not lines of {unit}{where}")

    def form_screen(self, path, screen, form):
        if screen not in form["screens"]:
            self.bad(path, f"{screen} is not one of the form's screens")
            return False
        return screen in self.m.screens

    def accounted(self):
        R = self.d["resources.json"]
        programs = {o["program"] for r in R["resources"] for o in r["operations"] if "program" in o}
        programs |= {p for f in self.d["screens.json"]["forms"] for p in f["programs"]}
        programs |= {left["program"] for left in R["left_out"] if "program" in left}
        for p in self.m.screen_programs:
            if self.m.unit_screens[p] <= self.m.page_screens:
                continue        # a web class (page variant) is accounted for by its pages: pages() checks them
            if p not in programs:
                self.bad("resources.json/left_out",
                         f"screen program {p} is accounted for nowhere (no operation, form or left_out entry)")

    def pages(self):
        """Every page screen of the model is in exactly one page form or in resources.json left_out (as `page`);
        a left-out page is a page screen."""
        where = {}
        for i, f in enumerate(self.d["screens.json"]["forms"]):
            if f.get("layout") == "page":
                for j, s in enumerate(f["screens"]):
                    where.setdefault(s, []).append((f"screens.json/forms/{i}/screens/{j}", f"form {f['name']}"))
        for i, left in enumerate(self.d["resources.json"]["left_out"]):
            if "page" in left:
                lp = f"resources.json/left_out/{i}/page"
                if left["page"] not in self.m.page_screens:
                    self.bad(lp, f"{left['page']} is not a page screen of the model")
                where.setdefault(left["page"], []).append((lp, "left_out"))
        for s in sorted(self.m.page_screens):
            places = where.get(s, [])
            if not places:
                self.bad("screens.json/forms", f"page {s} is in no form and not in resources.json left_out")
            for path, _ in places[1:]:
                self.bad(path, f"page {s} is already in {places[0][1]}")

    def variants(self):
        """The page and map variants do not mix in one design: every operation and form is of the variant of the
        design's first operation (else its first form)."""
        items = [(f"resources.json/resources/{i}/operations/{j}", "an operation", "page" if "call" in o else "map")
                 for i, r in enumerate(self.d["resources.json"]["resources"]) for j, o in enumerate(r["operations"])]
        items += [(f"screens.json/forms/{i}", "a form", "page" if f.get("layout") == "page" else "map")
                  for i, f in enumerate(self.d["screens.json"]["forms"])]
        if items:
            first = items[0][2]
            for path, what, variant in items:
                if variant != first:
                    self.bad(path, f"{what} of the {variant} variant in a design of the {first} variant (the page "
                                   f"and map variants do not mix)")

    # ---- auth.json
    def password_map_field(self):
        """(login program, map field) of the login form's password field, or None."""
        login = self.d["auth.json"]["login"]
        form = self.form_names.get(login["form"]) if login else None
        mf = next((f["map_field"] for f in (form or {}).get("fields") or [] if f["name"] == login["password_field"]),
                  None)
        return (login["program"], mf) if mf else None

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
            sign_on = self.ops.get(login["operation"])
            if sign_on is None:
                self.bad(lp + "/operation", f"unknown operation {login['operation']}")
            else:
                if sign_on[1]["program"] != login["program"]:
                    self.bad(lp + "/operation", f"{login['operation']} runs {sign_on[1]['program']}, "
                                                f"not the login program {login['program']}")
                if sign_on[2]["store"] != login["user_store"]:
                    self.bad(lp + "/user_store", f"{login['user_store']} is not the store of {login['operation']} "
                                                 f"({sign_on[2]['store']})")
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
            self.record(lp + "/user_record", login["user_record"])
            for key in ("user_key", "password", "role"):
                self.record_field(f"{lp}/{key}", login[key], login["user_record"])
            for i, role in enumerate(login["roles"]):
                self.dup(roles, f"{lp}/roles/{i}/name", "role name", role["name"])
            ca = login.get("compare_as")
            if isinstance(ca, dict):
                lines = ca["lines"]
                if lines["unit"] != login["program"]:
                    self.bad(lp + "/compare_as/lines/unit", f"{lines['unit']} is not the login program "
                                                            f"{login['program']}")
                else:
                    span = self.m.unit_lines.get(lines["unit"])
                    if lines["from"] > lines["to"] or (span and not (span[0] <= lines["from"] and
                                                                     lines["to"] <= span[1])):
                        where = f" ({span[0]}-{span[1]})" if span else ""
                        self.bad(lp + "/compare_as/lines", f"lines {lines['from']}-{lines['to']} are not lines of "
                                                           f"{lines['unit']}{where}")
        claims = set()
        for i, c in enumerate(A["claims"]):
            cp = f"auth.json/claims/{i}"
            self.dup(claims, cp + "/name", "claim name", c["name"])
            if c["commarea_field"] not in self.m.ids:
                self.bad(cp + "/commarea_field", f"unknown model id {c['commarea_field']}")
            elif c["commarea_field"] not in self.m.commarea_fields:
                self.bad(cp + "/commarea_field", f"{c['commarea_field']} is not a field of a COMMAREA of the model")
            self.anyid(cp + "/from", c["from"])
        sid = A["session"]["claim"]
        if sid is not None and sid in claims:
            self.bad("auth.json/session/claim", f"{sid} is also a name in claims")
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

    def proposals(self, node, path):
        """Final documents hold no discovery-proposal: judgment or review confirmed (or replaced) each."""
        if isinstance(node, dict):
            if node.get("decided_by") == "discovery-proposal":
                self.bad(path + "/decided_by", "a discovery proposal never confirmed (drafts only)")
            for k, v in node.items():
                self.proposals(v, f"{path}/{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                self.proposals(v, f"{path}/{i}")

    # ---- decisions.json
    def decisions(self):
        D = self.d["decisions.json"]
        ids = set()
        for i, q in enumerate(D["questions"]):
            qp = f"decisions.json/questions/{i}"
            self.dup(ids, qp + "/id", "question id", q["id"])
            # final documents: the entry's final path when approval moved it (`path` stays the draft's)
            key = "final_path" if not self.draft and q.get("final_path") is not None else "path"
            if not _pointer_exists(self.d[q["document"]], q[key]):
                self.bad(f"{qp}/{key}", f"{q[key]} does not exist in {q['document']}")
            if D["approved"] and q["answer"] is None:
                self.bad(qp + "/answer", f"approved is true but question {q['id']} is unanswered")
        if not self.draft:
            for name in APPROVED:
                self.proposals(self.d[name], name)
        if self.draft:
            if D["approved"]:
                self.bad("decisions.json/approved", "a draft cannot be approved")
        elif D["approved"]:
            for name in APPROVED:
                if document_hash(self.d[name]) != D["approved_hash"][name]:
                    self.bad(f"decisions.json/approved_hash/{name}", f"does not match {name} (changed since approval)")
            if self.api is not False:           # R41: the API document is part of the approval
                if self.api is None:
                    self.bad("openapi.yaml", "missing (approve.py writes it with the approval)")
                elif document_hash(self.api) != D["approved_hash"]["openapi.yaml"]:
                    self.bad("decisions.json/approved_hash/openapi.yaml",
                             "does not match openapi.yaml (changed since approval: approve again)")


# ---------------------------------------------------------------- entry

def read_api(design):
    """<design>/openapi.yaml as data, None when it is not there; ValueError when it cannot be read."""
    p = Path(design) / "openapi.yaml"
    if not p.exists():
        return None
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise ValueError(f"openapi.yaml: cannot be read ({e})") from None


def validate(design, model, draft=False, api=True):
    """Every problem line (empty when the documents are valid). api=False: openapi.yaml is not checked against
    approved_hash (openapi.py writing it again)."""
    docs, problems = check_schemas(design, draft)
    if problems:
        return problems
    doc = False
    if api and not draft:
        try:
            doc = read_api(design)
        except ValueError as e:
            return [str(e)]
    return Cross(docs, model, draft, doc).run()


def validate_documents(docs, model, draft=False, api=False):
    """Every problem line of the five documents given in memory ({name: document}), as validate() reads them; `api`
    the API document to check against approved_hash (False: not checked)."""
    validators = _schemas(draft)
    problems = []
    for name in DOCUMENTS:
        problems += _schema_lines(validators[name], name, docs[name])
    if problems:
        return problems
    return Cross(docs, model, draft, api).run()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--design", required=True, help="folder holding the design documents")
    ap.add_argument("--model", required=True, help="the codemap model export folder")
    ap.add_argument("--draft", action="store_true", help="the folder holds drafts (see the module text)")
    args = ap.parse_args(argv)
    try:
        model = Model(args.model)
    except ModelError as e:
        print(f"model: {e}")
        return 2
    problems = validate(args.design, model, args.draft)
    for line in problems:
        print(line)
    if problems:
        return 1
    print(f"VALID: {len(DOCUMENTS)} documents" + (" (draft)" if args.draft else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
