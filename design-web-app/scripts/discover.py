#!/usr/bin/env python3
"""Discovery: draft the design documents of a web application from its codemap model and its converted project.

    discover.py --model <export dir> --project <converted package dir> --design <dir> [--batch-project <dir>]
    discover.py --model <export dir> --design <dir>          (a Java model: java_discover.py, no --project)

The source is read from the model (java_model.source_of): the first line printed is `SOURCE: java` or
`SOURCE: cobol` (a model with both exits 2 with `model: mixed sources (cobol and java) are not supported`).

Writes <dir>/draft/{resources,entities,screens,auth}.json and <dir>/decisions.json (questions with proposals,
`approved: false`), then checks them with validate.py --draft. Exit 0 prints `DISCOVERED: ...` and the validator's
`VALID` line; exit 1 prints problems (the drafts do not validate, or decisions.json already holds answers); exit 2
prints `model: ...` or `project: ...` when an input cannot be read.

Everything here is deterministic and reads the model (and the converted project's handlers.py and
screen_layouts.py, read as text, never imported). What discovery cannot decide is a question in decisions.json
with the proposed answer and its evidence; the judgment bundles (names, merges, conditions, program rules,
conversations) come after. Nothing here knows an application: every name comes from the model.

The rules (references/documents.md, "Discovery"):
- operations per screen program and file store, from the commands it runs (and the commands of the programs it
  reaches by LINK, or by XCTL to a program with no screen): a browse -> list; WRITE -> create; REWRITE -> read
  (the show step) + update; DELETE -> delete; another READ -> read; the login candidate's keyed READ -> the
  sign-on action. One resource per (store, record).
- forms per screen program (per resource when its operations span several): the map's named fields (label = the
  text left of the field on its row, protected / input, length, numeric), repeated rows as lists, the keys the
  program tests, navigation from its XCTL / RETURN TRANSID targets and menu tables, map rules (length, numeric,
  required).
- messages: the literals the program moves (or STRINGs) into a field whose value reaches a protected map field.
- the login form: a screen program that reads a record by a key taken from one map input, compares a field of
  that record with another map input, transfers by XCTL to other screen programs, and puts the user id and a
  field of the record (the type) in the COMMAREA it passes. One candidate -> the login (approved like every other
  decision); two or more -> no login and a question listing them.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cobol_scan  # noqa: E402
import jobs as jcl  # noqa: E402
import validate  # noqa: E402

FILE_COMMANDS = {"READ", "READNEXT", "READPREV", "STARTBR", "RESETBR", "ENDBR", "WRITE", "REWRITE", "DELETE",
                 "UNLOCK"}
BROWSE = {"STARTBR", "READNEXT", "READPREV", "RESETBR"}
# a file command's access, for an operation's stores[] (ENDBR, UNLOCK, RESETBR read or write no record)
ACCESS = {"READ": "read", "READNEXT": "read", "READPREV": "read", "STARTBR": "read", "REWRITE": "rewrite",
          "WRITE": "write", "DELETE": "delete"}
ACCESS_ORDER = ["read", "rewrite", "write", "delete"]
BLANK = {"SPACE", "SPACES", "LOW-VALUE", "LOW-VALUES"}
KIND_ORDER = ["action", "list", "create", "read", "update", "delete"]
ENTRY_KIND = {"list": "list", "create": "add", "read": "view", "update": "edit", "delete": "delete",
              "action": "action"}
HEADER = {"schema_version": "0.1"}
SIGN_ON = "sign_on"
APP_NAME = "application_name"
GENERIC_FOLDERS = {"src", "source", "sources", "model", "models", "export", "app", "cbl", "cobol", "code", ".", ""}


class InputError(Exception):
    def __init__(self, what, text):
        super().__init__(text)
        self.what = what


def name_of(text):
    """A language-neutral name from a model name: lower case, `-` and other separators as `_`."""
    n = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not n or not n[0].isalpha():
        n = "n_" + n
    return n


def unique(name, taken):
    if name not in taken:
        taken.add(name)
        return name
    k = 2
    while f"{name}_{k}" in taken:
        k += 1
    taken.add(f"{name}_{k}")
    return f"{name}_{k}"


def _read_json(path, folder, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(what, f"{Path(path).relative_to(folder) if Path(path).is_relative_to(folder) else path}"
                               f" not found in {folder}")
    except (OSError, ValueError) as e:
        raise InputError(what, f"cannot read {path}: {e}")


# ------------------------------------------------------------------------------------------- the inputs

class Export:
    """The codemap export: units, types, screens, items, order.json; field ids with their names and parents."""

    def __init__(self, folder):
        folder = Path(folder)
        self.folder = folder
        self.root = _read_json(folder / "model.json", folder, "model")
        files = self.root.get("files") or {}
        self.units = {k: _read_json(folder / v, folder, "model") for k, v in (files.get("units") or {}).items()}
        self.types = {k: _read_json(folder / v, folder, "model") for k, v in (files.get("types") or {}).items()}
        self.screens = {k: _read_json(folder / v, folder, "model") for k, v in (files.get("screens") or {}).items()}
        self.items = {k: _read_json(folder / v, folder, "model") for k, v in (files.get("items") or {}).items()}
        order = folder / files.get("order", "order.json")
        self.order = _read_json(order, folder, "model") if order.exists() else {"blockers": []}
        self.index_id = self.root.get("index_id")
        self.fields = {}      # field id -> field dict
        self.parent = {}      # field id -> parent field id (records, arrays, named types)
        self.children = {}    # field id or type id -> [child field ids]
        for tid, t in self.types.items():
            self._index(t.get("fields"), tid)
        for uid, u in self.units.items():
            self._index(u.get("fields"), uid)
        self.screen_programs = sorted(uid for uid, u in self.units.items()
                                      if any(s.get("layout") == "map" and s.get("screen") in self.screens
                                             for s in u.get("screens") or []))
        self._submission_queues = None

    def submission_queues(self):
        """{queue: definition} of the extrapartition TD queues the model points at the internal reader (D4,
        jobs.py), and {queue: definition} of the other extrapartition TD queues: one of those is the internal
        reader only when a program writes a job to it (Program.submissions), and then by a question."""
        if self._submission_queues is None:
            proven = jcl.submission_queues(self.root)
            others = {n: d for n, d in jcl.extrapartition_queues(self.root).items() if n not in proven}
            self._submission_queues = proven, others
        return self._submission_queues

    def _index(self, fields, owner):
        for f in fields or []:
            fid = f.get("id")
            if not fid:
                continue
            if fid not in self.fields:
                self.fields[fid] = f
                self.parent[fid] = owner
            self.children.setdefault(owner, []).append(fid)
            t = f.get("type") or {}
            self._index(t.get("fields"), fid)
            if isinstance(t.get("of"), dict):
                self._index(t["of"].get("fields"), fid)

    def typable_constants(self):
        """The names of the platform's attribute constants (model.json `platform`, copybook fields with a `value`
        X'hh') whose byte, as a 3270 field attribute, leaves the field unprotected: an attribute character (bit
        X'40' set) with the protection bit X'20' clear (IBM 3270 Data Stream Programmer's Reference, the field
        attribute byte; e.g. DFHBMFSE X'C1', DFHBMUNP X'40'; DFHBMPRF X'61' is protected). They count only where
        a program moves them into a map field's attribute byte (Program.unprotected)."""
        out = set()
        for p in self.root.get("platform") or []:
            if p.get("kind") != "copybook":
                continue
            for f in p.get("fields") or []:
                v = str(f.get("value") or "")
                if len(v) == 5 and v[:2].upper() == "X'" and v[-1] == "'":
                    try:
                        byte = int(v[2:4], 16)
                    except ValueError:
                        continue
                    if byte & 0x40 and not byte & 0x20:
                        out.add(f["name"].upper())
        return out

    def record_of(self, fid):
        """The record a unit field holds: its named type when it is one, else the field itself."""
        f = self.fields.get(fid) or {}
        t = f.get("type") or {}
        if t.get("t") == "named" and t.get("ref") in self.types:
            return t["ref"]
        return fid

    def leaves(self, record):
        """[(field id, field)] of the elementary fields of a record (a type id or a field id), in order; arrays and
        overlays (REDEFINES) are returned as one entry each, with the reason."""
        out = []

        def walk(fids):
            for fid in fids:
                f = self.fields[fid]
                t = f.get("type") or {}
                if f.get("overlays"):
                    out.append((fid, f, "redefines"))
                elif t.get("t") == "array":
                    out.append((fid, f, "occurs"))
                elif t.get("t") == "record":
                    walk(self.children.get(fid, []))
                elif t.get("t") == "named" and t.get("ref") in self.types:
                    walk(self.children.get(t["ref"], []))
                else:
                    out.append((fid, f, None))
        if record in self.types:
            walk(self.children.get(record, []))
        elif record in self.fields:
            walk([record])
        return out

    def all_fields(self, record):
        """Every field id inside a record (type or field), following named types."""
        out, todo = set(), [record]
        while todo:
            x = todo.pop()
            for c in self.children.get(x, []):
                if c not in out:
                    out.add(c)
                    todo.append(c)
            f = self.fields.get(x)
            if f:
                t = f.get("type") or {}
                if t.get("t") == "named" and t.get("ref") in self.types:
                    todo.append(t["ref"])
        return out

    def names(self, unit_id):
        """name -> [(field id, ancestor names)] of every field a unit can name (its own and its named types')."""
        out = {}

        def walk(fids, anc, seen):
            for fid in fids:
                f = self.fields[fid]
                out.setdefault(f["name"].upper(), []).append((fid, anc))
                t = f.get("type") or {}
                nxt = anc + (f["name"].upper(),)
                if t.get("t") == "named" and t.get("ref") in self.types and t["ref"] not in seen:
                    walk(self.children.get(t["ref"], []), nxt, seen | {t["ref"]})
                walk(self.children.get(fid, []), nxt, seen)
        walk(self.children.get(unit_id, []), (), frozenset())
        return out

    def source(self, unit_id):
        parts = []
        for iid, it in self.items.items():
            if it.get("unit") == unit_id:
                parts += it.get("source") or []
        return parts

    def callee(self, target):
        """The unit a LINK / XCTL target names: the unit itself, or the one its program definition names."""
        if target in self.units:
            return target
        name = target.split(":", 1)[-1]
        d = (self.root.get("program_definitions") or {}).get(name) or {}
        return d.get("unit") if d.get("unit") in self.units else None

    def file_definition(self, store):
        name = store.split(":", 1)[-1]
        return ((self.root.get("definitions") or {}).get("file") or {}).get(name) or {}


class Project:
    """What discovery reads of the converted project (as text): PROGRAMS, LAYOUTS fields, RECORDS stores."""

    def __init__(self, folder):
        folder = Path(folder)
        try:
            handlers = (folder / "handlers.py").read_text(encoding="utf-8")
            layouts = (folder / "screen_layouts.py").read_text(encoding="utf-8")
        except OSError as e:
            raise InputError("project", f"cannot read {e.filename}: {e.strerror}")
        self.programs = set(re.findall(r"^\s+'([^']+)':", self._block(handlers, "PROGRAMS"), re.M))
        self.records = {}
        for store, body in re.findall(r"^\s+'([^']+)': Record\(\w+, \{(.*?)\}", self._block(handlers, "RECORDS"),
                                      re.M | re.S):
            self.records[store] = re.findall(r"^\s+'([^']+)':", body, re.M)
        self.layouts = {}
        for m, ms, body in re.findall(r"\('([^']+)', '([^']+)'\): MapLayout\(.*?fields=\((.*?)\)\),", layouts,
                                      re.S):
            self.layouts[(m, ms)] = set(re.findall(r"MapField\('([^']+)'", body))

    @staticmethod
    def _block(text, name):
        m = re.search(rf"^{name}\b.*?=\s*\{{(.*?)^\}}", text, re.M | re.S)
        return m.group(1) if m else ""


class BatchProject:
    """The converted batch project (convert-to-python's batch package): the programs its batch.py lists in
    `PROGRAMS`, read as text (parsed, never imported). A job step runs one of them, or a utility of the job runner's
    subset, or is refused (D4)."""

    def __init__(self, folder):
        try:
            self.programs = jcl.batch_programs(folder)
        except jcl.BatchError as e:
            raise InputError("batch-project", str(e))


# ------------------------------------------------------------------------------------------- one program

class Program:
    """One unit: its statements (cobol_scan), value flow, commands, screens."""

    def __init__(self, ex, uid):
        self.ex, self.id, self.u = ex, uid, ex.units[uid]
        self.name = self.u.get("name") or uid.split(":", 1)[-1]
        self._names = ex.names(uid)
        lines = cobol_scan.code_lines(ex.source(uid), cobol_scan.source_format(self.u), self.u.get("file"))
        toks = cobol_scan.tokens(lines)
        self.special = cobol_scan.special_names(toks)
        self.scan = cobol_scan.Scan(cobol_scan.procedure(toks), self.resolve)
        self.into = {}   # target id -> [source ids]
        self.lits = {}   # target id -> [(text, line, explicit)]
        self.strings = {}  # target id -> the texts STRING ... INTO gives it
        for line, src, targets in self.scan.moves:
            for t in targets:
                if src[0] == "id" and src[1]:
                    self.into.setdefault(t, []).append(src[1])
                    lit = self._initial_literal(src[1])
                    if lit is not None:
                        self.lits.setdefault(t, []).append((lit, line, False))
                elif src[0] == "fn":
                    self.into.setdefault(t, []).extend(src[1])
                elif src[0] == "lit":
                    self.lits.setdefault(t, []).append((src[1], line, True))
                elif src[0] == "string":
                    text = "".join(p[1] if p[0] == "lit" else "{" + self.ex.fields[p[1]]["name"] + "}"
                                   for p in src[1] if p[0] == "lit" or p[1])
                    if any(p[0] == "lit" for p in src[1]):
                        self.lits.setdefault(t, []).append((text, line, True))
                        self.strings.setdefault(t, set()).add(text)
                    self.into.setdefault(t, []).extend(p[1] for p in src[1] if p[0] == "id" and p[1])
        # SET <condition name> TO TRUE moves the condition's (first) value into its field: a literal one is a text
        # the program moves like any other
        conds = {}
        for fids in self._names.values():
            for fid, _ in fids:
                for c in (ex.fields.get(fid) or {}).get("conditions") or []:
                    v = (c.get("values") or [{}])[0]
                    if v.get("kind") == "literal" and c.get("name"):
                        conds.setdefault(c["name"].upper(), set()).add((fid, v.get("text")))
        for line, names in self.scan.sets:
            for n in names:
                hit = conds.get(n) or set()
                if len(hit) == 1:
                    fid, text = next(iter(hit))
                    self.lits.setdefault(fid, []).append((text, line, True))
        self.commands = [(r, c) for r in self.u.get("routines") or [] for c in r.get("commands") or []]
        self.map_screens = [s["screen"] for s in self.u.get("screens") or []
                            if s.get("layout") == "map" and s.get("screen") in ex.screens]

    def unprotected(self):
        """{(screen id, map field name): evidence} of the fields of the program's maps that the map protects but the
        program makes typable at run time: it MOVEs an attribute constant that leaves a field unprotected
        (Export.typable_constants, e.g. DFHBMFSE) into the field's attribute byte (that map's symbolic `<name>A`),
        and it MOVEs the field's input (that map's `<name>I`) somewhere (it reads what is typed). Keyed by map: a
        field of the same name on another map of the program is that map's own (its symbolic fields are other
        fields). The evidence is the MOVEs' routines'."""
        if hasattr(self, "_unprotected"):
            return self._unprotected
        typable = self.ex.typable_constants()
        read = {s[1] for _, s, _ in self.scan.moves if s[0] == "id" and s[1]}
        out = {}
        for sid in self.map_screens:
            s = self.ex.screens[sid]
            rec = (s.get("symbolic") or {}).get("input")
            ids = {}
            for c in (self.ex.all_fields(rec) if rec else ()):
                ids.setdefault(self.ex.fields[c]["name"].upper(), set()).add(c)
            for f in s.get("fields") or []:
                name = f.get("name")
                if not name or f.get("input") or not (ids.get(name.upper() + "I", set()) & read):
                    continue
                attr = ids.get(name.upper() + "A", set())
                ev = []
                for line, src, targets in self.scan.moves:
                    if src[0] in ("unknown", "id") and str(src[1]).upper() in typable and attr & set(targets):
                        ev += (self.routine_at(line) or {}).get("evidence") or []
                if ev:
                    out[(sid, name)] = sorted(set(ev))
        self._unprotected = out
        return out

    def resolve(self, name, quals):
        cands = self._names.get(name, [])
        if quals:
            cands = [c for c in cands if all(q in c[1] for q in quals)]
        ids = sorted({c[0] for c in cands})
        return ids[0] if len(ids) == 1 else None

    def _initial_literal(self, fid):
        init = (self.ex.fields.get(fid) or {}).get("initial")
        if isinstance(init, str) and len(init) >= 2 and init[0] == init[-1] and init[0] in "'\"":
            return init[1:-1].replace(init[0] * 2, init[0])
        return None

    def sources(self, fid):
        """Every field whose value reaches fid through MOVEs (fid itself included)."""
        out, todo = {fid}, [fid]
        while todo:
            for s in self.into.get(todo.pop(), []):
                if s not in out:
                    out.add(s)
                    todo.append(s)
        return out

    def reaches(self, fid):
        """Every field fid's value reaches through MOVEs (fid itself included)."""
        fwd = {}
        for t, srcs in self.into.items():
            for s in srcs:
                fwd.setdefault(s, set()).add(t)
        out, todo = {fid}, [fid]
        while todo:
            for t in fwd.get(todo.pop(), ()):
                if t not in out:
                    out.add(t)
                    todo.append(t)
        return out

    def routine_at(self, line):
        for r in self.u.get("routines") or []:
            a, b = r.get("lines") or (0, 0)
            if a <= line <= b:
                return r
        return None

    def screen_inputs(self):
        """map field name -> (screen id, the symbolic input field id) for the input fields of the map screens."""
        out = {}
        for sid in self.map_screens:
            s = self.ex.screens[sid]
            rec = (s.get("symbolic") or {}).get("input")
            names = {self.ex.fields[c]["name"]: c for c in self.ex.all_fields(rec)} if rec else {}
            for f in s.get("fields") or []:
                if f.get("name") and f.get("input") and f["name"] + "I" in names:
                    out.setdefault(f["name"], (sid, names[f["name"] + "I"]))
        return out

    def screen_outputs(self):
        """symbolic output field id -> (screen id, map field) for the protected named fields of the map screens."""
        out = {}
        for sid in self.map_screens:
            s = self.ex.screens[sid]
            rec = (s.get("symbolic") or {}).get("output")
            names = {self.ex.fields[c]["name"]: c for c in self.ex.all_fields(rec)} if rec else {}
            for f in s.get("fields") or []:
                if f.get("name") and not f.get("input") and f["name"] + "O" in names:
                    out[names[f["name"] + "O"]] = (sid, f)
        return out

    def length_of(self, fid):
        """The bytes a field takes (the model's length, its named type's, or its elementary type's); None if not
        stated."""
        f = self.ex.fields.get(fid) or {}
        if f.get("length") is not None:
            return f["length"]
        t = f.get("type") or {}
        if t.get("t") == "named":
            return (self.ex.types.get(t.get("ref")) or {}).get("length")
        return t.get("length")

    def _bytes(self, toks):
        """The value of a reference modification's start or length: a sum of integers and `LENGTH OF <name>`
        (the field's bytes); None for anything else (EIBCALEN, a variable, ...)."""
        total, i = 0, 0
        if not toks:
            return None
        while i < len(toks):
            if re.fullmatch(r"\d+", toks[i]):
                total, i = total + int(toks[i]), i + 1
            elif toks[i:i + 2] == ["LENGTH", "OF"] and i + 2 < len(toks):
                j, quals = i + 3, []
                while j + 1 < len(toks) and toks[j] in ("OF", "IN"):
                    quals.append(toks[j + 1])
                    j += 2
                fid = self.resolve(toks[i + 2], quals)
                n = self.length_of(fid) if fid else None
                if n is None:
                    return None
                total, i = total + n, j
            else:
                return None
            if i < len(toks):
                if toks[i] != "+":
                    return None
                i += 1
        return total

    def commarea_layout(self):
        """The COMMAREA as several items laid end to end, as the program reads it and returns it: each `MOVE
        DFHCOMMAREA(start:length) TO <item>` (the unit's CICS COMMAREA, lang_kind cobol.cics-commarea) gives a part
        {field: item, offset: start - 1, length: the item's}; the one item every RETURN COMMAREA names must be
        built from the same parts (`MOVE <item> TO <returned>(start:length)`, offset 0 without one). None when the
        program reads its COMMAREA into one item (the backend's own rule: that item is the COMMAREA), or when a
        start, a length or the two sides cannot be read the same (the backend then refuses the operation's
        COMMAREA at its start, naming the fields: nothing is guessed). Evidence: the MOVEs' routines and the
        RETURNs."""
        ca = next((f["id"] for f in self.u.get("fields") or [] if f.get("lang_kind") == "cobol.cics-commarea"),
                  None)
        rets = [(r, c) for r, c in self.commands if c.get("command") == "RETURN"
                and ((c.get("options") or {}).get("COMMAREA") or {}).get("field")]
        returned = {c["options"]["COMMAREA"]["field"] for _, c in rets}
        if not ca or len(returned) != 1:
            return None
        ret = next(iter(returned))
        reads, writes, lines = {}, {}, []

        def part(item, rm):
            n = self.length_of(item)
            if n is None:
                return None
            if rm is None:
                return (0, n)
            start = self._bytes(rm[0])
            if start is None or start < 1:
                return None
            if rm[1] and rm[1] != ["EIBCALEN"] and self._bytes(rm[1]) != n:
                return None
            return (start - 1, n)
        for line, (src, src_rm), targets in self.scan.slices:
            for t, t_rm in targets:
                if src == ca:
                    if t_rm is not None or t in reads:
                        return None
                    reads[t] = part(t, src_rm)
                    lines.append(line)
                elif t == ret:
                    if src in writes:
                        return None
                    writes[src] = part(src, t_rm)
                    lines.append(line)
        if len(reads) < 2 or reads != writes or None in reads.values():
            return None
        parts = sorted(({"field": f, "offset": o, "length": n} for f, (o, n) in reads.items()),
                       key=lambda p: p["offset"])
        if any(a["offset"] + a["length"] > b["offset"] for a, b in zip(parts, parts[1:])):
            return None
        ev = [x for line in lines for x in (self.routine_at(line) or {}).get("evidence") or []]
        ev += [x for _, c in rets for x in c.get("evidence") or []]
        return {"program": self.id, "parts": parts, "model_ids": sorted({self.id, *(p["field"] for p in parts)}),
                "evidence": sorted(set(ev))}

    # the language's notation when SPECIAL-NAMES says nothing (IBM Enterprise COBOL Language Reference,
    # "SPECIAL-NAMES paragraph": CURRENCY SIGN omitted -> the dollar sign; DECIMAL-POINT IS COMMA omitted -> the period)
    DEFAULT_CURRENCY, DEFAULT_DECIMAL_POINT = "$", "."

    def notation(self):
        """The currency sign and decimal point the program's numeric edits use: {currency, decimal_point, notation
        {from, why, evidence}}: from its SPECIAL-NAMES clauses (CURRENCY SIGN, DECIMAL-POINT IS COMMA), each one not
        stated being the language's default; `from: default` when it has no SPECIAL-NAMES paragraph. Evidence: the
        program's (its text holds the clauses, or none)."""
        sp = self.special
        ev = list(self.u.get("evidence") or [])
        if sp is None:
            return {"currency": self.DEFAULT_CURRENCY, "decimal_point": self.DEFAULT_DECIMAL_POINT,
                    "notation": {"from": "default", "why": "no SPECIAL-NAMES clause", "evidence": ev}}
        said = [f"CURRENCY SIGN IS '{sp['currency']}'" if sp["currency"] else "no CURRENCY SIGN (default $)",
                "DECIMAL-POINT IS COMMA" if sp["decimal_point"] else "no DECIMAL-POINT IS COMMA (default .)"]
        return {"currency": sp["currency"] or self.DEFAULT_CURRENCY,
                "decimal_point": sp["decimal_point"] or self.DEFAULT_DECIMAL_POINT,
                "notation": {"from": "special_names" if sp["currency"] or sp["decimal_point"] else "default",
                             "why": f"SPECIAL-NAMES (line {sp['lines'][0]}): {'; '.join(said)}", "evidence": ev}}

    def commarea_pieces(self):
        """The items the program reads its COMMAREA into by reference modification (`MOVE DFHCOMMAREA(start:length)
        TO <item>`), in line order."""
        ca = next((f["id"] for f in self.u.get("fields") or [] if f.get("lang_kind") == "cobol.cics-commarea"),
                  None)
        out = []
        for _, (src, src_rm), targets in self.scan.slices:
            if src == ca and src_rm is not None:
                out += [t for t, _ in targets if t not in out]
        return out

    WRITES = {"WRITE", "REWRITE", "DELETE"}

    def performs(self):
        """{routine id: [(line, routine id)]}: the PERFORMs of each routine (the model's routine calls)."""
        out = {}
        for r in self.u.get("routines") or []:
            for c in r.get("calls") or []:
                for t in c.get("candidates") or ([c["target"]] if c.get("target") else []):
                    if t.startswith(self.id + "#") and isinstance(c.get("line"), int):
                        out.setdefault(r["id"], []).append((c["line"], t))
        return out

    def submissions(self):
        """[(routine, command, queue)] of the WRITEQ TD commands naming (as a literal) a queue the model defines as
        extrapartition to the internal reader, or another extrapartition queue the command writes a job to (its
        template's first line a JOB statement: discovery asks whether that queue is the internal reader): each
        record written is a line of a job submitted (D4)."""
        out = []
        for r, c in self.commands:
            if (c.get("command") or "").upper() == "WRITEQ TD":
                proven, others = self.ex.submission_queues()
                q = ((c.get("options") or {}).get("QUEUE") or {}).get("literal")
                area = ((c.get("options") or {}).get("FROM") or {}).get("field")
                if q in proven or (q in others and area and jcl.job_card(self.ex, self, area)):
                    out.append((r, c, q))
        return out

    def writing_routines(self):
        """The routines that run a file WRITE, REWRITE or DELETE, or submit a job (WRITEQ TD to the internal reader,
        D4), themselves or through the routines they PERFORM."""
        calls = self.performs()
        direct = {r["id"] for r in self.u.get("routines") or []
                  if any(c.get("command") in self.WRITES and str(c.get("target") or "").startswith("file:")
                         for c in r.get("commands") or [])}
        direct |= {r["id"] for r, _, _ in self.submissions()}
        out, changed = set(direct), True
        while changed:
            changed = False
            for rid, cs in calls.items():
                if rid not in out and any(t in out for _, t in cs):
                    out.add(rid)
                    changed = True
        return out

    def allocated_keys(self):
        """{(store, key field): evidence} of the keys the program allocates for a WRITE (D1): it moves HIGH-VALUES
        into the key field, browses the store backwards from there (STARTBR and READPREV by that key, ENDBR; no
        READNEXT or RESETBR on the store), steps the key read by a constant (`ADD n TO` the key, or a field the key
        is moved to and back from) and WRITEs the store by that key. The new record's key is the last one plus the
        step: no map input gives it. Evidence: the commands and the routines of the MOVE and the ADD."""
        cmds = {}
        for r, c in self.file_commands():
            cmds.setdefault(c["target"], []).append(c)
        out = {}
        for store, cs in cmds.items():
            by = {}
            for c in cs:
                key = ((c.get("options") or {}).get("RIDFLD") or {}).get("field")
                by.setdefault(c.get("command"), []).append((c, key))
            if by.get("READNEXT") or by.get("RESETBR") or not by.get("ENDBR"):
                continue
            for w, key in by.get("WRITE", []):
                if not key or not any(k == key for _, k in by.get("STARTBR", [])) \
                        or not any(k == key for _, k in by.get("READPREV", [])):
                    continue
                high = [line for line, src, targets in self.scan.moves
                        if src[0] == "fig" and src[1] in ("HIGH-VALUE", "HIGH-VALUES") and key in targets]
                fwd = self.reaches(key)
                step = [line for line, n, targets in self.scan.adds if n > 0 and any(
                    t == key or (t in fwd and key in self.reaches(t)) for t in targets)]
                if not high or not step:
                    continue
                ev = [x for c, _ in [*by["STARTBR"], *by["READPREV"], *by["ENDBR"], (w, key)]
                      for x in c.get("evidence") or []]
                ev += [x for line in high + step for x in (self.routine_at(line) or {}).get("evidence") or []]
                out[(store, key)] = list(dict.fromkeys(ev))
        return out

    def _literals(self, toks):
        """The literal texts of a WHEN condition that is one literal, else None."""
        if len(toks) == 1 and toks[0][0] == "lit":
            return [toks[0][1]]
        return None

    def _tested_literals(self, cond):
        """(field id, [literal texts]) of a condition `<data name> [IS] = <literal> [OR <literal>]...`, else None."""
        fid, j = self.scan._ident_in(cond, 0)
        if fid is None:
            return None
        if j < len(cond) and cond[j][1] == "IS":
            j += 1
        if j < len(cond) and cond[j][1] in ("=", "EQUAL", "EQUALS"):
            j += 1
            if j < len(cond) and cond[j][1] == "TO":
                j += 1
        else:
            return None
        values = []
        while j < len(cond) and cond[j][0] == "lit":
            values += self._literals([cond[j]])
            j += 1
            if j < len(cond) and cond[j][1] == "OR":
                j += 1
            else:
                break
        return (fid, values) if values and j == len(cond) else None

    def _blank_tested(self, cond):
        """The field id a condition `<data name> [IS] = <SPACES | LOW-VALUES> [OR <SPACES | LOW-VALUES>]...` tests
        blank, else None."""
        fid, j = self.scan._ident_in(cond, 0)
        if fid is None:
            return None
        if j < len(cond) and cond[j][1] == "IS":
            j += 1
        if not (j < len(cond) and cond[j][1] in ("=", "EQUAL", "EQUALS")):
            return None
        j += 1
        if j < len(cond) and cond[j][1] == "TO":
            j += 1
        n = 0
        while j < len(cond) and cond[j][1] in BLANK:
            n += 1
            j += 1
            if j < len(cond) and cond[j][1] == "OR":
                j += 1
            else:
                break
        return fid if n and j == len(cond) else None

    def ending_routines(self):
        """The routines that always end the task: they run a CICS RETURN or XCTL, or PERFORM / GO TO a routine that
        does, outside any IF or EVALUATE branch of their own."""
        if hasattr(self, "_ending"):
            return self._ending
        plain = lambda line: isinstance(line, int) and not self.scan.branches.get(line)   # noqa: E731
        out = {r["id"] for r in self.u.get("routines") or []
               if any((c.get("command") or "").upper() in ("RETURN", "XCTL") and plain(c.get("line"))
                      for c in r.get("commands") or [])}
        calls = self.performs()
        changed = True
        while changed:
            changed = False
            for rid, cs in calls.items():
                if rid not in out and any(t in out and plain(line) for line, t in cs):
                    out.add(rid)
                    changed = True
        self._ending = out
        return out

    def typed_confirm(self):
        """The map input the program reads as a typed confirmation (D2), or None: an input whose value the program
        never moves anywhere, only tests against literals (`EVALUATE <input> WHEN <literal>...`, `IF <input> =
        <literal> [OR <literal>]`, or `WHEN <input> = <literal>...` of an EVALUATE TRUE), where exactly one branch so
        tested leads to a write (a file WRITE, REWRITE or DELETE, or a job submitted, D4), in one of two shapes:
        - it PERFORMs a routine that writes, or sets a condition (`SET <name> TO TRUE`) that an `IF <name>` tests
          before PERFORMing one; and the same EVALUATE tests the input blank (`WHEN SPACES` / `WHEN LOW-VALUES`,
          alone or with other values) in a branch that writes nothing;
        - it is a WHEN that does nothing (CONTINUE) while every other branch of its EVALUATE PERFORMs a routine
          that ends the task (Program.ending_routines: e.g. it sends the screen and RETURNs), and the routine of the
          EVALUATE PERFORMs a writing routine after it; and some IF or WHEN tests the input blank (`<input> = SPACES
          [OR LOW-VALUES]`) in a branch that writes nothing.
        The blank branch is where the program asks for the confirmation when it is left empty. An action-code field
        (e.g. one letter to delete, another to show) has no such blank branch and is no confirmation.
        -> {map_field, screen, values (the literals of that branch, in order), literal (the first), lines {from,
        to}, evidence}; None when no input or several inputs qualify."""
        inputs = self.screen_inputs()
        by_fid = {fid: name for name, (_, fid) in inputs.items()}
        moved = {s[1] for _, s, _ in self.scan.moves if s[0] == "id"}
        writing = self.writing_routines()
        performs = [(line, t) for cs in self.performs().values() for line, t in cs]

        def writes_in(arm):
            return [line for line, t in performs if t in writing and self.scan.in_arm(line, arm)]

        def leads_to_write(arm):
            lines = writes_in(arm)
            if not lines:
                names = {n for line, ns in self.scan.sets if self.scan.in_arm(line, arm) for n in ns}
                for other, b in self.scan.arms.items():
                    if b["kind"] == "if" and [x[1] for x in b["conds"][0]] in ([n] for n in names):
                        lines += writes_in(other)
            return lines

        def blank_branch(fid, n):
            """A WHEN of the EVALUATE n on the input that tests it blank and writes nothing."""
            for (m, br), b in self.scan.arms.items():
                if m != n or b["kind"] != "when" or not subject(b):
                    continue
                f, j = self.scan._ident_in(b["subject"], 0)
                if f != fid or j != len(b["subject"]):
                    continue
                if any(len(c) == 1 and c[0][1] in BLANK for c in b["conds"]) and not leads_to_write((m, br)):
                    return (m, br)
            return None

        def blank_test(fid):
            """An IF or WHEN anywhere testing the input blank (`<input> = SPACES ...`) that writes nothing."""
            for arm, b in sorted(self.scan.arms.items()):
                if b["kind"] in ("if", "when") and not subject(b) and len(b["conds"]) == 1 \
                        and self._blank_tested(b["conds"][0]) == fid and not leads_to_write(arm):
                    return arm
            return None

        def body(arm):
            return {line for line in self.scan.branches if self.scan.in_arm(line, arm)}

        def falls_through(arm):
            """Shape 2: the WHEN does nothing, every other branch of its EVALUATE ends the task, and the routine of
            the EVALUATE PERFORMs a writing routine after it: the lines of those PERFORMs."""
            n = arm[0]
            mine = body(arm)
            if any(line in mine for line, _, _ in self.scan.moves) or any(line in mine for line, _ in self.scan.sets) \
                    or any(line in mine for line, _, _ in self.scan.execs) or any(line in mine for line, _ in performs):
                return []
            others = [k for k in self.scan.arms if k[0] == n and k != arm]
            ending = self.ending_routines()
            if not others or not all(any(t in ending and (self.scan.branches.get(line) or ())[-1:] == (k,)
                                         for line, t in performs) for k in others):
                return []
            last = max(line for k in [arm, *others] for line in body(k))
            routine = self.routine_at(last)
            if routine is None:
                return []
            a, b = routine.get("lines") or (0, 0)
            return [line for line, t in performs if t in writing and last < line <= b
                    and not any(self.scan.in_arm(line, k) for k in [arm, *others])]

        def subject(b):
            """The EVALUATE's subject, None for EVALUATE TRUE (each WHEN is then a condition of its own)."""
            sub = b.get("subject")
            return None if not sub or [x[1] for x in sub] == ["TRUE"] else sub
        found = {}
        for arm, a in self.scan.arms.items():
            tested = None
            if a["kind"] == "when" and subject(a):
                fid, j = self.scan._ident_in(a["subject"], 0)
                lits = [self._literals(c) for c in a["conds"]]
                if fid in by_fid and j == len(a["subject"]) and lits and None not in lits:
                    tested = (fid, [x for x in lits for x in x])
            elif a["kind"] in ("if", "when") and len(a["conds"]) == 1:
                tested = self._tested_literals(a["conds"][0])
            if not tested or tested[0] not in by_fid or tested[0] in moved:
                continue
            lines = leads_to_write(arm)
            blank = blank_branch(tested[0], arm[0]) if a["kind"] == "when" else None
            if not (lines and blank) and a["kind"] == "when":
                lines = falls_through(arm)
                blank = blank_test(tested[0]) if lines else None
            if lines and blank:
                found.setdefault(tested[0], []).append((arm, tested[1], lines, blank))
        if len(found) != 1:
            return None
        fid, arms = next(iter(found.items()))
        if len(arms) != 1:
            return None
        arm, values, lines, blank = arms[0]
        test = sorted(line for line in self.scan.branches if self.scan.in_arm(line, arm) or self.scan.in_arm(line, blank))
        at = [*test, *lines]
        ev = [x for line in at for x in (self.routine_at(line) or {}).get("evidence") or []]
        name = by_fid[fid]
        return {"map_field": name, "screen": inputs[name][0], "values": values, "literal": values[0],
                "lines": {"from": min(at), "to": max(at)}, "evidence": list(dict.fromkeys(ev))}

    def _input_test(self, arm, inputs):
        """D3: the test of one map input an IF / WHEN branch stands for: {field (map field), test: filled} for
        `<input> NOT = SPACES [AND LOW-VALUES]...` (the input typed, not blank), {field, test: equals, value} for
        `<input> = <literal>` or `WHEN <literal>` of an EVALUATE on the input; None for anything else (an ELSE, a
        test of several fields, of a field no input is)."""
        a = self.scan.arms.get(arm)
        if a is None or a["kind"] not in ("if", "when") or len(a["conds"]) != 1:
            return None
        cond = a["conds"][0]
        sub = a["subject"] if a["kind"] == "when" else None
        if sub and [x[1] for x in sub] != ["TRUE"]:
            f, j = self.scan._ident_in(sub, 0)
            if f in inputs and j == len(sub) and len(cond) == 1 and cond[0][0] == "lit":
                return {"field": inputs[f], "test": "equals", "value": cond[0][1]}
            return None
        f, j = self.scan._ident_in(cond, 0)
        if f not in inputs:
            return None
        rest = cond[j:]
        if rest and rest[0][1] == "IS":
            rest = rest[1:]
        negated = bool(rest) and rest[0][1] == "NOT"
        if negated:
            rest = rest[1:]
        if not rest or rest[0][1] not in ("=", "EQUAL", "EQUALS"):
            return None
        rest = rest[1:]
        if rest and rest[0][1] == "TO":
            rest = rest[1:]
        if negated:
            words = [x[1] for x in rest]
            if words and len(words) % 2 == 1 and all(w in BLANK for w in words[0::2]) \
                    and all(w == "AND" for w in words[1::2]):
                return {"field": inputs[f], "test": "filled"}
            return None
        if len(rest) == 1 and rest[0][0] == "lit":
            return {"field": inputs[f], "test": "equals", "value": rest[0][1]}
        return None

    def guarding_inputs(self, line, own=()):
        """The map inputs (map field names, `own` aside) that the IF / WHEN branches enclosing the statement at `line`
        test: a check standing there runs only on those inputs' values, a check across fields. The branches of the
        IF or EVALUATE whose condition starts on `line` (the check's own test, its sibling WHENs) are not counted."""
        inputs = {fid: name for name, (_, fid) in self.screen_inputs().items()}
        mine = {n for (n, _), a in self.scan.arms.items() if a["conds"] and a["conds"][0]
                and a["conds"][0][0][2] == line}
        out = set()
        for arm in self.scan.branches.get(line, ()):
            a = self.scan.arms.get(arm)
            if a is None or arm[0] in mine:
                continue
            sub = a.get("subject") or []
            toks = [t for c in a["conds"] for t in c] + ([] if [x[1] for x in sub] == ["TRUE"] else list(sub))
            for j in range(len(toks)):
                f, _ = self.scan._ident_in(toks, j)
                if f in inputs and inputs[f] not in own:
                    out.add(inputs[f])
        return sorted(out)

    def _cond_test(self, cond, inputs):
        """One condition on one map input, as a rule's `when` states it: {field, test: filled} (`<input> NOT =
        SPACES [AND LOW-VALUES]`), {field, test: blank} (`<input> = SPACES [OR LOW-VALUES]`), {field, test: equals,
        value} (`<input> = <literal>`); None for anything else."""
        fid = self._blank_tested(cond)
        if fid in inputs:
            return {"field": inputs[fid], "test": "blank"}
        f, j = self.scan._ident_in(cond, 0)
        if f not in inputs:
            return None
        rest = cond[j:]
        if rest and rest[0][1] == "IS":
            rest = rest[1:]
        negated = bool(rest) and rest[0][1] == "NOT"
        if negated:
            rest = rest[1:]
        if not rest or rest[0][1] not in ("=", "EQUAL", "EQUALS"):
            return None
        rest = rest[1:]
        if rest and rest[0][1] == "TO":
            rest = rest[1:]
        words = [x[1] for x in rest]
        if negated:
            if words and len(words) % 2 == 1 and all(w in BLANK for w in words[0::2]) \
                    and all(w == "AND" for w in words[1::2]):
                return {"field": inputs[f], "test": "filled"}
            return None
        if len(rest) == 1 and rest[0][0] == "lit":
            return {"field": inputs[f], "test": "equals", "value": rest[0][1]}
        return None

    def _mentions_input(self, toks, inputs):
        return any(self.scan._ident_in(toks, j)[0] in inputs for j in range(len(toks)))

    def guard_conditions(self, line, chained=frozenset(), filled=frozenset()):
        """See _guards: the conditions alone."""
        return self._guards(line, frozenset(chained), frozenset(filled), ())[0]

    def guard_inputs(self, line, chained=frozenset(), filled=frozenset()):
        """The map inputs (map field names) the branches and PERFORM sites guarding the statement at `line` test, as
        guard_conditions reads them (stated or not)."""
        return sorted(self._guards(line, frozenset(chained), frozenset(filled), ())[1])

    def _guards(self, line, chained, filled, _seen):
        """The conditions on the map inputs under which the statement at `line` runs, as a rule's `when` states them
        (every one holds):
        - each enclosing IF branch's condition (an ELSE's negated);
        - each enclosing WHEN of an EVALUATE TRUE, with the WHENs before it negated (it takes its first true WHEN);
        - a WHEN of an EVALUATE on an input, as that input equal to its literal;
        - the conditions under which the paragraph holding the statement is PERFORMed: those of its PERFORM sites,
          which must all give the same ones (a paragraph reached under different conditions: None).
        The IF or WHEN whose condition starts on `line` is the check's own test, no condition of it; the WHENs
        before it count negated too, except a WHEN whose condition starts on a line of `chained` (the first lines of
        the other checks of the same first-failure chain: the program's earlier checks, which the chain orders).
        `filled`: map inputs the program never receives blank (the design gives them a value when the user leaves them
        empty, e.g. an update's empty password passed as the store's placeholder): a condition that such an input is
        filled always holds and is left out; one that it is blank never holds (None: the check never runs so).
        Branches testing no map input (the key pressed, a flag) are no conditions on the inputs: left out. [] when no
        branch tests an input; None when one does in a way a `when` cannot state (a test of several inputs, OR over
        inputs, a comparison other than blank / filled / equal, an equality negated by an ELSE or a later WHEN), or
        the PERFORM sites disagree: the check then stays the program's (custom)."""
        inputs = {fid: name for name, (_, fid) in self.screen_inputs().items()}
        negate = {"filled": "blank", "blank": "filled"}
        arms = self.scan.arms
        mine = {(n, b) for (n, b), a in arms.items() if a["kind"] in ("if", "when") and a["conds"]
                and a["conds"][0] and a["conds"][0][0][2] == line}
        enclosing = list(self.scan.branches.get(line, ()))
        for n, b in sorted(mine):               # the line of a WHEN is read before its branch starts
            if arms[(n, b)]["kind"] == "when":
                enclosing = [x for x in enclosing if x[0] != n] + [(n, b)]
        out, mentioned = [], set()

        def note(toks):
            for j in range(len(toks)):
                f, _ = self.scan._ident_in(toks, j)
                if f in inputs:
                    mentioned.add(inputs[f])

        def add(cond, negated):
            if not self._mentions_input(cond, inputs):
                return True
            note(cond)
            t = self._cond_test(cond, inputs)
            if t is None or (negated and t["test"] not in negate):
                return False
            t = {**t, "test": negate[t["test"]]} if negated else t
            if t["field"] in filled and t["test"] in negate:
                return t["test"] == "filled"    # never blank: filled always holds, blank never does
            out.append(t)
            return True

        for arm in enclosing:
            a = arms.get(arm)
            if a is None:
                continue
            own = arm in mine
            if a["kind"] in ("if", "else"):
                if own and a["kind"] == "if":
                    continue                    # the check's own test
                if not add(a["conds"][0], a["kind"] == "else"):
                    return None, mentioned
                continue
            n, b = arm
            sub = a.get("subject") or []
            if sub and [x[1] for x in sub] != ["TRUE"]:
                if own or not self._mentions_input(sub, inputs):
                    continue                    # the check's own WHEN on the input, or a key / flag EVALUATE
                note(sub)
                f, j = self.scan._ident_in(sub, 0)
                if f not in inputs or j != len(sub) or len(a["conds"]) != 1 or len(a["conds"][0]) != 1 \
                        or a["conds"][0][0][0] != "lit":
                    return None, mentioned
                out.append({"field": inputs[f], "test": "equals", "value": a["conds"][0][0][1]})
                continue
            for k in range(1, b):               # EVALUATE TRUE: the WHENs before this one did not hold
                conds = (arms.get((n, k)) or {}).get("conds") or []
                if own and conds and conds[0] and conds[0][0][2] in chained:
                    continue                    # an earlier check of the same chain: the chain orders it
                for cond in conds:
                    if not add(cond, True):
                        return None, mentioned
            if own:
                continue
            conds = [c for c in a["conds"] if [x[1] for x in c] != ["OTHER"]]
            if len(conds) > 1 and any(self._mentions_input(c, inputs) for c in conds):
                for c in conds:
                    note(c)
                return None, mentioned          # WHEN a WHEN b sharing one body: either holds (OR)
            for cond in conds:
                if not add(cond, False):
                    return None, mentioned
        # the paragraph's PERFORM sites: the conditions it is performed under, the same at every site
        routine = self.routine_at(line)
        if routine is not None and routine["id"] not in _seen:
            sites = [site for calls in self.performs().values() for site, target in calls if target == routine["id"]]
            if sites:
                results = [self._guards(site, frozenset(), filled, _seen + (routine["id"],)) for site in sites]
                for _, m in results:
                    mentioned |= m
                found = [f for f, _ in results]
                if any(f is None for f in found):
                    return None, mentioned
                first = sorted(found[0], key=lambda c: json.dumps(c, sort_keys=True))
                if any(sorted(f, key=lambda c: json.dumps(c, sort_keys=True)) != first for f in found[1:]):
                    return None, mentioned
                out = found[0] + out
        unique = []
        for c in out:
            if c not in unique:
                unique.append(c)
        return unique, mentioned

    def literal_cases(self, fid):
        """D3: the literals the program MOVEs into fid (a field it STRINGs into a message) and, when the first of them
        that the input typed selects is the one the program moves, the case each literal is chosen by, in the
        program's order (the first case that holds gives the literal). That holds for the WHENs of one EVALUATE (it
        takes its first true WHEN) and for one IF / ELSE IF chain (each IF in the ELSE of the one before), each MOVE in
        its own branch testing one map input (Program._input_test) under the same outer branches. Separate IFs do
        not qualify: there the last true one's MOVE stays. None when no literal is moved there; cases None when they
        cannot be told from what was typed (another branch shape, separate IFs, two literals in one branch, a value
        moved from a field). -> {literals, cases, evidence}"""
        moves = sorted(((text, line) for text, line, explicit in self.lits.get(fid, []) if explicit),
                       key=lambda m: m[1])
        if not moves:
            return None
        inputs = {f: name for name, (_, f) in self.screen_inputs().items()}
        routine_ev = lambda line: (self.routine_at(line) or {}).get("evidence") or []   # noqa: E731
        ev = [x for _, line in moves for x in routine_ev(line)]
        result = {"literals": list(dict.fromkeys(t for t, _ in moves)), "cases": None,
                  "evidence": list(dict.fromkeys(ev))}
        branches = [tuple(self.scan.branches.get(line) or ()) for _, line in moves]
        if self.into.get(fid) or not all(branches):
            return result
        outer = branches[0][:-1]
        one_evaluate = all(b[:-1] == outer and b[-1][0] == branches[0][-1][0]
                           and self.scan.arms.get(b[-1], {}).get("kind") == "when" for b in branches) \
            and len({b[-1] for b in branches}) == len(branches)
        chain = all(b == outer + tuple((x[-1][0], "else") for x in branches[:i]) + (b[-1],)
                    and b[-1][1] == "then" for i, b in enumerate(branches))
        if not (one_evaluate or chain):
            return result
        cases = []
        for (text, line), b in zip(moves, branches):
            when = self._input_test(b[-1], inputs)
            if when is None:
                return result
            cases.append({"when": when, "literal": text, "evidence": list(dict.fromkeys(routine_ev(line)))})
        result["cases"] = cases
        return result

    def file_commands(self):
        return [(r, c) for r, c in self.commands
                if c.get("command") in FILE_COMMANDS and str(c.get("target") or "").startswith("file:")]

    def transfers(self):
        """[(kind, target unit, evidence)] for the XCTL / LINK / RETURN TRANSID transfers (candidates included)."""
        out = []
        for r in self.u.get("routines") or []:
            for t in r.get("transfers") or []:
                for c in t.get("candidates") or ([t["target"]] if t.get("target") else []):
                    if c.startswith("transaction:"):
                        c = (self.ex.root.get("transactions") or {}).get(c.split(":", 1)[1])
                    if c:
                        out.append((t.get("kind"), c, t.get("evidence") or []))
            for call in r.get("calls") or []:
                if "LINK" in (call.get("expr") or "").upper() and call.get("target"):
                    unit = self.ex.callee(call["target"])
                    if unit:
                        out.append(("link", unit, call.get("evidence") or []))
        return out


# ------------------------------------------------------------------------------------------- discovery

class Discovery:
    def __init__(self, ex, project, force_login=None, batch=None):
        """force_login: the program a review chose as the login form (approve.py); None: discovery decides.
        batch: the converted batch project (BatchProject: the programs a job step may run), or None."""
        self.ex, self.pr, self.force_login, self.batch = ex, project, force_login, batch
        self.progs = {uid: Program(ex, uid) for uid in ex.units}
        # a field the map protects but a program of the map makes typable and reads is an input (with the MOVEs'
        # evidence): computed for every program first, then marked on the screens
        typable = {}
        for p in self.progs.values():
            for at, ev in p.unprotected().items():
                typable[at] = sorted(set(typable.get(at, [])) | set(ev))
        for (sid, name), ev in typable.items():
            for f in self.ex.screens[sid].get("fields") or []:
                if f.get("name") == name:
                    f["input"], f["_typable"] = True, ev
        self.outside = {}   # menu program -> the options whose program is not in the model
        self.questions = []
        self.blockers = {}
        for b in ex.order.get("blockers") or []:
            self.blockers.setdefault(b["unit"], []).append(b)

    def ask(self, qid, kind, document, path, question, proposal, model_ids, evidence):
        self.questions.append({"id": unique(qid, {q["id"] for q in self.questions}), "kind": kind,
                               "document": document, "path": path, "question": question, "proposal": proposal,
                               "answer": None, "model_ids": sorted(set(model_ids)), "evidence": _ev(evidence)})

    def application_name(self):
        return _app_name(self.ex.folder, self.ex.root.get("source_root"))

    def header(self, doc):
        return {**HEADER, "document": doc, "model": {"index_id": self.ex.index_id}}

    def typed_confirm(self, uid):
        """The program's typed confirmation (Program.typed_confirm), for the screen programs only."""
        return self.progs[uid].typed_confirm() if uid in self.ex.screen_programs else None

    # -- which programs a screen program's request runs
    def reached(self, uid):
        """The units one request of a screen program runs: itself, the units it LINKs to, and the units it XCTLs
        to that have no screen (they run on in the same request), transitively."""
        out, todo = [uid], [uid]
        while todo:
            p = self.progs[todo.pop()]
            for kind, target, _ in p.transfers():
                if kind in ("link", "xctl") and target in self.progs and target not in out \
                        and target not in self.ex.screen_programs:
                    out.append(target)
                    todo.append(target)
        return out

    # -- the login candidate
    def login_candidates(self):
        found = []
        self.near_misses = []   # keyed READ + compared input, but no transfer to a screen program or no carry
        for uid in self.ex.screen_programs:
            c = self._login_candidate(self.progs[uid])
            if c:
                found.append(c)
        return found

    def _login_candidate(self, p):
        inputs = p.screen_inputs()
        input_ids = {fid: name for name, (_, fid) in inputs.items()}
        reached_screens = sorted({t for k, t, _ in p.transfers()
                                  if k == "xctl" and t in self.ex.screen_programs and t != p.id})
        for r, c in p.file_commands():
            if c["command"] != "READ":
                continue
            opts = c.get("options") or {}
            key = (opts.get("RIDFLD") or {}).get("field")
            into = (opts.get("INTO") or {}).get("field")
            if not key or not into:
                continue
            user_inputs = [input_ids[s] for s in p.sources(key) if s in input_ids]
            if len(user_inputs) != 1:
                continue
            record = self.ex.record_of(into)
            rfields = self.ex.all_fields(record) | {into}
            for line, a, b in p.scan.compares:
                for x, y in ((a, b), (b, a)):
                    if x not in rfields:
                        continue
                    pw_inputs = [input_ids[s] for s in p.sources(y) if s in input_ids]
                    if len(pw_inputs) != 1 or pw_inputs[0] == user_inputs[0]:
                        continue
                    carried = self._carried(p, rfields, x, key, input_ids, user_inputs[0]) if reached_screens else None
                    if not carried:
                        if p.id not in [n["program"] for n in self.near_misses]:
                            self.near_misses.append({
                                "program": p.id, "store": c["target"], "user_id_field": user_inputs[0],
                                "compared_field": pw_inputs[0], "record_field": x,
                                "missing": "no XCTL to another screen program" if not reached_screens else
                                           "the COMMAREA it passes carries no user id and type",
                                "evidence": [*(c.get("evidence") or []),
                                             *((p.routine_at(line) or {}).get("evidence") or [])]})
                        continue
                    if carried:
                        return {"program": p.id, "screen": inputs[user_inputs[0]][0], "user": user_inputs[0],
                                "password_input": pw_inputs[0], "store": c["target"], "record": record,
                                "password": x, "key_field": key, "read": c, "compare_line": line,
                                "reached": reached_screens, **carried}
        return None

    def _carried(self, p, rfields, password, key, input_ids, user):
        """The outgoing COMMAREA's user id field and type field (a field of the record other than the password)."""
        for r, c in p.commands:
            if c.get("command") != "XCTL":
                continue
            area = ((c.get("options") or {}).get("COMMAREA") or {}).get("field")
            if not area:
                continue
            afields = self.ex.all_fields(self.ex.record_of(area))
            user_field = type_field = None
            for f in sorted(afields):
                srcs = p.sources(f) - {f}
                if any(input_ids.get(s) == user for s in srcs) or key in srcs:
                    user_field = user_field or f
                typed = sorted(s for s in srcs if s in rfields and s not in (password, key)
                               and not any(input_ids.get(x) for x in p.sources(s)))
                if typed and f != user_field:
                    type_field = type_field or (f, typed[0])
            if user_field and type_field:
                return {"commarea_user": user_field, "commarea_type": type_field[0], "role": type_field[1],
                        "xctl": c}
        return None

    # -- operations
    def effects(self, uid):
        """[(store, record, command, kind of access, key field, unit)] of the file commands one request of the screen
        program runs."""
        out = []
        for unit in self.reached(uid):
            out += self.unit_effects(unit)
        return out

    def unit_effects(self, unit):
        """[effect] of the file commands of one unit (see effects)."""
        p = self.progs[unit]
        obs = {tuple(e.get("evidence") or []): e for e in (p.u.get("observable") or {}).get("effects") or []}
        mine = []
        for r, c in p.file_commands():
            e = obs.get(tuple(c.get("evidence") or []), {})
            opts = c.get("options") or {}
            area = (opts.get("INTO") or opts.get("FROM") or {}).get("field")
            record = e.get("record") or (self.ex.record_of(area) if area else None)
            key = e.get("key") or (opts.get("RIDFLD") or {}).get("field")
            mine.append({"store": c["target"], "record": record, "command": c, "unit": unit, "key": key,
                         "area": area})
        # a command that names no record (DELETE, ENDBR, UNLOCK, STARTBR) acts on the record the unit's other
        # commands on that store read or write, when they name exactly one
        for e in mine:
            if e["record"] is None:
                known = {x["record"] for x in mine if x["store"] == e["store"] and x["record"]}
                if len(known) == 1:
                    e["record"] = known.pop()
        # a WRITE / REWRITE FROM an area of the program's own storage (no record type) writes the record the unit's
        # reads of that store name, when they name exactly one record type and the area has its length: the same
        # stored record, laid out in the program's storage (the table keeps the record type's layout)
        for e in mine:
            cmd = (e["command"].get("command") or "").upper()
            if cmd in ("WRITE", "REWRITE") and e["record"] and e["record"] not in self.ex.types:
                typed = {x["record"] for x in mine if x["store"] == e["store"] and x["record"] in self.ex.types
                         and (x["command"].get("command") or "").upper() in self.READS}
                if len(typed) == 1:
                    t = next(iter(typed))
                    if (self.ex.fields.get(e["record"]) or {}).get("length") == self.ex.types[t].get("length"):
                        e["record"] = t
        return mine

    def run(self):
        ex = self.ex
        self.left_out = []
        kept = []
        for uid in ex.screen_programs:
            p = self.progs[uid]
            if p.name not in self.pr.programs:
                self.left_out.append({"program": uid, "reason": "not in the converted project (handlers.py "
                                      "PROGRAMS)", "model_ids": [uid], "evidence": _ev(p.u.get("evidence"))})
                continue
            kept.append(uid)
        # a program with no screen that a transaction starts and no screen program's request runs, acting on files
        # (e.g. a transaction started from outside the application): its operations are its own, on a form with
        # no screen
        reached = {u for uid in kept for u in self.reached(uid)}
        for uid in sorted(ex.units):
            p = self.progs[uid]
            if uid in ex.screen_programs or uid in reached or not p.file_commands() or p.name not in self.pr.programs:
                continue
            if p.u.get("transactions") or any(s.get("start") == "transaction" for s in p.u.get("starts") or []):
                kept.append(uid)
        candidates = [c for c in self.login_candidates() if c["program"] in kept]
        if self.force_login is not None:
            candidates = [c for c in candidates if c["program"] == self.force_login]
        self.login = candidates[0] if len(candidates) == 1 else None
        self.candidates = candidates

        # records per store: one resource per (store, record)
        per_program = {}
        for uid in kept:
            per_program[uid] = [e for e in self.effects(uid) if e["record"]]
        for uid in kept:
            if not per_program[uid] and self.blockers.get(uid):
                b = self.blockers[uid][0]
                self.left_out.append({"program": uid, "reason": b["reason"], "model_ids": [uid],
                                      "evidence": _ev(b.get("evidence"))})
        kept = [u for u in kept if not any(lo["program"] == u for lo in self.left_out)]
        # D4: a screen program whose only store command is a WRITEQ TD to the internal reader submits a job
        self.submitting, self.mixed_submitters = {}, []
        for uid in kept:
            subs = self.progs[uid].submissions() if uid in ex.screen_programs else []
            if subs and not self.effects(uid):
                self.submitting[uid] = subs
            elif subs:
                self.mixed_submitters.append((uid, subs))
        self.paths = self._find_paths()
        records, others = {}, {}
        self.primary = {}
        for uid in kept:
            own = self._primary(uid, per_program[uid])
            self.primary[uid] = own
            for e in per_program[uid]:
                at = (self.base_of(e["store"], e["record"]), e["record"])
                (records if own is None or at[0] == own else others).setdefault(at, []).append(e)
        self.resources = []
        taken = set()
        stores_count = {}
        for store, _ in [*records, *(k for k in others if k not in records)]:
            stores_count[store] = stores_count.get(store, 0) + 1
        for (store, record), effs in sorted(records.items()):
            base = name_of(store.split(":", 1)[-1])
            if stores_count[store] > 1:
                base += "_" + name_of(record.split("#")[-1].split(":")[-1])
            self.resources.append({"name": unique(base, taken), "store": store, "record": record, "effects": effs,
                                   "operations": []})
        # a store a program reaches beside its own store, which is no program's own store: a table with no resource
        # (the operations of the programs reaching it list it in their stores[])
        self.table_only = []
        for (store, record), effs in sorted(others.items()):
            if (store, record) in records:
                continue
            base = name_of(store.split(":", 1)[-1])
            if stores_count[store] > 1:
                base += "_" + name_of(record.split("#")[-1].split(":")[-1])
            self.table_only.append({"name": unique(base, taken), "store": store, "record": record, "effects": effs,
                                    "operations": [], "table_only": True})
        self._keys()
        self._operations(kept)
        self._submissions()
        self._forms(kept)
        self._messages(kept)
        self._not_available(kept)
        self._entities()
        self._project_records()
        self._jobs()
        self._auth()
        self._grouping()

    # -- a program's own store
    def aliases(self, fid):
        """fid and the fields sharing its bytes through a REDEFINES (the one it redefines, those redefining it)."""
        out = {fid}
        f = self.ex.fields.get(fid) or {}
        if f.get("overlays"):
            out.add(f["overlays"])
        if not hasattr(self, "_overlaid"):
            self._overlaid = {}
            for x, g in self.ex.fields.items():
                if g.get("overlays"):
                    self._overlaid.setdefault(g["overlays"], set()).add(x)
        for x in list(out):
            out |= self._overlaid.get(x, set())
        return out

    def typed_keys(self, p):
        """The fields a map input of p reaches (through MOVEs, and the fields sharing their bytes)."""
        out = set()
        for _, fid in p.screen_inputs().values():
            for x in p.reaches(fid):
                out |= self.aliases(x)
        return out

    def _primary(self, uid, effects):
        """The store a screen program's request is about: the one store (a base store, not through an
        alternate-index path) some command of the request reads, rewrites or deletes by a key a map input reaches.
        A store read through a path, or by a key taken from stored data, is a store the request reaches beside it.
        Beside that rule: a request that WRITEs one store, only READs the others and fills the written record from
        its map inputs (an input reaches a field of that record other than its key; e.g. a cross-reference looked up
        before an add) is about the store it writes; the others are reads of its stores[]. When the typed-key rule
        names another store (e.g. an inquiry reading a master record by the key typed and writing a history record),
        the typed key wins and the choice is a question (`own_store_<program>`, self.own_store_asks). None when no
        store or several stores are so keyed (each store is then a resource of the program)."""
        bases = {self.base_of(e["store"], e["record"]) for e in effects}
        typed = self.typed_keys(self.progs[uid])
        keyed = set()
        for e in effects:
            base = self.base_of(e["store"], e["record"])
            if base != e["store"] or not e["key"]:
                continue
            if self.aliases(e["key"]) & typed:
                keyed.add(base)
        by_key = next(iter(keyed)) if len(keyed) == 1 and len(bases) > 1 else None
        cmds = {}
        for e in effects:
            cmds.setdefault(self.base_of(e["store"], e["record"]), set()).add(
                (e["command"].get("command") or "").upper())
        written = [b for b, cs in cmds.items() if "WRITE" in cs]
        by_write = None
        if len(written) == 1 and len(bases) > 1 and all(cs <= {"READ"} for b, cs in cmds.items() if b != written[0]):
            w = [e for e in effects if self.base_of(e["store"], e["record"]) == written[0]
                 and (e["command"].get("command") or "").upper() == "WRITE"]
            fed = set()
            for e in w:
                fields = self.ex.all_fields(e["record"]) | {e["record"]} if e["record"] else set()
                fed |= (fields & typed) - self.aliases(e["key"] or "") - {e["record"]}
            if fed:
                by_write = written[0]   # an add that looks other records up first: they are its stores[] reads
        if by_write and by_key and by_write != by_key:
            if not hasattr(self, "own_store_asks"):
                self.own_store_asks = []
            self.own_store_asks.append((uid, by_key, by_write, effects))
            return by_key
        return by_write or by_key

    def stores_of(self, uid):
        """An operation's stores[]: every file command of the units one request of uid runs, per (store, access):
        {store, access, model_ids, evidence} (the store as the command names it: a path's store is the path)."""
        acc = {}
        for e in self.effects(uid):
            a = ACCESS.get((e["command"].get("command") or "").upper())
            if a:
                x = acc.setdefault((e["store"], a), {"units": set(), "evidence": []})
                x["units"].add(e["unit"])
                x["evidence"] += e["command"].get("evidence") or []
        return [{"store": store, "access": a, "model_ids": sorted({store, *x["units"]}), "evidence": _ev(x["evidence"])}
                for (store, a), x in sorted(acc.items(), key=lambda kv: (kv[0][0], ACCESS_ORDER.index(kv[0][1])))]

    # -- alternate-index paths: one record stored once, read through several stores by different keys
    READS = {"READ", "READNEXT", "READPREV"}

    def base_of(self, store, record):
        """The store a (store, record) is kept in: the base when the store is a path over it, else itself."""
        return self.path_base.get((store, record), store)

    def _key_field(self, e, record):
        """The record field a read's key stands for: the key itself when it is a field of the record (stated), else
        the one elementary field of the record with the key's length (KEYLENGTH, else the key field's length;
        FILLER aside): (field, stated); (None, False) when there is none or several."""
        key = e["key"]
        if not key:
            return None, False
        if key in self.ex.all_fields(record):
            return key, True
        opt = ((e["command"].get("options") or {}).get("KEYLENGTH") or {}).get("bytes")
        f = self.ex.fields.get(key) or {}
        length = opt or f.get("length") or (f.get("type") or {}).get("length")
        same = [fid for fid, lf, special in self.ex.leaves(record)
                if special is None and lf.get("length") == length and lf.get("name", "").upper() != "FILLER"]
        return (same[0], False) if length and len(same) == 1 else (None, False)

    def _find_paths(self):
        """Stores that hold one stored record read through different keys (alternate-index paths), from the reads
        of every unit of the export (not only the screen programs kept): per record, the stores some command
        READs INTO it, each with the record field its key stands for. Two or more stores of one record with
        different key fields are one table: the base is the store keyed by the record's first field, the others
        are paths over it. The definitions state it when they give every such store the same file (TXSeries FD:
        one FileServer and BaseName, a different IndexName each), every key is a field of the record and one
        key is the first field; otherwise it is a proposal (a question). Stores whose definitions name different
        files, and stores read into different records, are never a path. -> [{record, base, base_key, paths,
        stated, ...}]. A record read INTO through two or more stores of one file (or of files the definitions do
        not name) whose keys do not tell the stores apart (a key that is neither a field of the record nor the
        length of exactly one, several keys for one store, two stores by the same field) is no path: each store
        keeps its own table, which is proposed with a question (self.path_unknown, asked by _entities)."""
        reads = {}
        for uid in sorted(self.ex.units):
            for e in self.unit_effects(uid):
                if e["record"] and e["area"] and (e["command"].get("command") or "").upper() in self.READS:
                    reads.setdefault(e["record"], {}).setdefault(e["store"], []).append(e)
        groups, self.path_base, self.path_unknown = [], {}, []
        for record, stores in sorted(reads.items()):
            if len(stores) < 2:
                continue
            files = {store: (self.ex.file_definition(store).get("attributes") or {}) for store in stores}
            named = {store: (a.get("FileServer"), a.get("BaseName")) for store, a in files.items() if a.get("BaseName")}
            if len(set(named.values())) > 1:
                continue                    # the definitions name different files: never a path (stated)
            keyed, unresolved = {}, {}
            for store, es in sorted(stores.items()):
                got = {self._key_field(e, record) for e in es}
                fields = {f for f, _ in got}
                if None in fields:          # a key that is no field of the record nor the length of one only
                    unresolved[store] = (sorted({str(e["key"]) for e in es}), False)
                elif len(fields) != 1:      # read by several fields of the record
                    unresolved[store] = (sorted(fields), True)
                else:
                    keyed[store] = {"key": fields.pop(), "stated": any(st for _, st in got), "reads": es}
            by_key = {}
            for store, k in keyed.items():
                by_key.setdefault(k["key"], []).append(store)
            shared = {k: v for k, v in by_key.items() if len(v) > 1}
            if unresolved or shared:
                # nothing tells them apart as indexes: each keeps its own table, proposed with a question
                self.path_unknown.append({"record": record, "stores": stores, "files": files,
                                          "unresolved": unresolved, "shared": shared})
                continue
            same_file = len(named) == len(keyed) and len({files[s].get("IndexName") for s in keyed}) == len(keyed)
            leaves = self.ex.leaves(record)
            first = leaves[0][0] if leaves else None
            at0 = [s for s, k in keyed.items() if k["key"] == first]
            base = at0[0] if at0 else sorted(keyed)[0]
            stated = same_file and bool(at0) and all(k["stated"] for k in keyed.values())
            columns = {fid for fid, _, special in leaves if special is None}
            paths = []
            for store in sorted(keyed):
                if store != base:
                    # a key field with no column of its own (inside an OCCURS or a REDEFINES) indexes nothing: the
                    # store stays its own, with a question
                    if keyed[store]["key"] in columns:
                        self.path_base[(store, record)] = base
                    paths.append({"store": store, "key": keyed[store]["key"], "reads": keyed[store]["reads"],
                                  "column": keyed[store]["key"] in columns})
            groups.append({"record": record, "base": base, "base_key": keyed[base]["key"],
                           "base_reads": keyed[base]["reads"], "paths": paths, "stated": stated,
                           "same_file": same_file, "oriented": bool(at0), "files": files,
                           "keys_stated": {s: k["stated"] for s, k in keyed.items()}})
        return groups

    def path_group(self, store, record):
        return next((g for g in self.paths if g["base"] == store and g["record"] == record), None)

    def _resource(self, store, record):
        for r in self.resources:
            if (r["store"], r["record"]) == (store, record):
                return r
        return None

    def _keys(self):
        """A resource's key: the key field its commands name inside the record, else the record field at offset 0
        with the length of the key the commands give (a question), else none (a question). Only the commands on
        the resource's own store count (a path's reads go by another key); a resource read only through paths
        takes the base key the path rule found (a question unless a command names it inside the record)."""
        for i, r in enumerate(self.resources + self.table_only):
            fields = self.ex.all_fields(r["record"]) | {r["record"]}
            own = [e for e in r["effects"] if e["store"] == r["store"]]
            group = self.path_group(r["store"], r["record"])
            if not own and group:
                stated = group["keys_stated"][group["base"]]
                r["key"] = group["base_key"]
                ev = [x for e in group["base_reads"] for x in e["command"].get("evidence") or []]
                f = self.ex.fields.get(r["key"]) or {}
                r["key_question"] = None if stated else ([], [f.get("length")] if f.get("length") else [], ev)
                continue
            inside = sorted({e["key"] for e in own if e["key"] in fields})
            ev = [x for e in own for x in e["command"].get("evidence") or []]
            r["key"] = inside[0] if len(inside) == 1 else None
            r["key_question"] = None
            if r["key"] is None:
                lengths = set()
                for e in own:
                    k = e["key"]
                    if not k:
                        continue
                    opt = ((e["command"].get("options") or {}).get("KEYLENGTH") or {}).get("bytes")
                    f = self.ex.fields.get(k) or {}
                    lengths.add(opt or f.get("length") or (f.get("type") or {}).get("length"))
                at0 = [fid for fid, f, _ in self.ex.leaves(r["record"])
                       if f.get("offset") in (0, None) and f.get("length") in lengths and len(lengths) == 1]
                r["key"] = at0[0] if len(at0) == 1 and at0[0] != r["record"] else None
                r["key_question"] = (inside, sorted(x for x in lengths if x), ev)

    def _operations(self, kept):
        login_prog = self.login["program"] if self.login else None
        for uid in kept:
            effs = self.effects(uid)
            by_res = {}
            for e in effs:
                base = self.base_of(e["store"], e["record"])
                if self.primary.get(uid) not in (None, base):
                    continue                        # a store the request reaches beside its own: stores[] only
                r = self._resource(base, e["record"])
                if r:
                    by_res.setdefault(r["name"], (r, []))[1].append(e)
            for rname, (r, es) in by_res.items():
                cmds = {e["command"]["command"] for e in es}
                for_update = any(e["command"]["command"] == "READ" and (e["command"].get("options") or {}).get("UPDATE")
                                 for e in es)
                kinds = {}  # kind -> None (the rule holds) or why it is only proposed
                base = {}   # kind -> the operation's name before the program is added to it (else the kind)
                allocated = {k: ev for u in self.reached(uid) for k, ev in self.progs[u].allocated_keys().items()
                             if k[0] in {e["store"] for e in es}}
                alloc_keys = {k for _, k in allocated}
                # the browse of a key allocation (HIGH-VALUES, READPREV, ENDBR, then WRITE by the key + 1) is no list
                browse = [e for e in es if e["command"]["command"] in BROWSE
                          and not (e["command"]["command"] in ("STARTBR", "READPREV") and e["key"] in alloc_keys)]
                writes_beside = sorted({e["store"] for e in effs if e["command"]["command"] == "WRITE"
                                        and self.base_of(e["store"], e["record"]) != r["store"]})
                if login_prog == uid and r["store"] == self.login["store"]:
                    kinds["action"] = None
                    base["action"] = SIGN_ON
                else:
                    if browse:
                        kinds["list"] = None if self._selects(self.progs[uid]) else (
                            "it browses the store but its screen has no repeated rows with an input to select one")
                    if "WRITE" in cmds:
                        kinds["create"] = None
                    if "READ" in cmds:
                        kinds["read"] = None
                    if "REWRITE" in cmds and for_update and writes_beside:
                        kinds["action"] = (f"it rewrites the record it read for update and, in the same request, "
                                           f"writes a new record of {', '.join(writes_beside)}: an action (e.g. a "
                                           f"payment recorded as a new record) rather than an update of the record")
                        base["action"] = "action"
                    elif "REWRITE" in cmds:
                        kinds["update"] = None if for_update else "it rewrites with no READ UPDATE before"
                    if "DELETE" in cmds:
                        kinds["delete"] = None
                for kind in sorted(kinds, key=KIND_ORDER.index):
                    op = self._operation(r, uid, kind, es, base.get(kind, kind))
                    op["_why"] = kinds[kind]
                    if kinds[kind]:
                        op["decided_by"] = "discovery-proposal"
                    if kind == "create":
                        mine = {k: ev for k, ev in allocated.items() if k[0] == r["store"] or
                                self.base_of(k[0], r["record"]) == r["store"]}
                        op["key_from"] = "allocated" if mine else "request"
                        if mine:
                            op["evidence"] = _ev([*op["evidence"], *(x for ev in mine.values() for x in ev)])
                    r["operations"].append(op)
        for r in self.resources:
            taken = set()
            plain = {}
            for o in r["operations"]:
                plain.setdefault(o["_base"], []).append(o)
            for o in r["operations"]:
                name = o["_base"] if len(plain[o["_base"]]) == 1 else f"{o['_base']}_{name_of(self.progs[o['program']].name)}"
                o["name"] = unique(name, taken)

    def _selects(self, p):
        """The program's screen has repeated rows with an input column (a selection)."""
        for sid in p.map_screens:
            s = self.ex.screens[sid]
            for rep in s.get("repeats") or []:
                for c in _columns(rep):
                    first = next((f for f in s.get("fields") or [] if f.get("name") == c["names"][0]), {})
                    if first.get("input"):
                        return True
        return False

    def _operation(self, r, uid, kind, es, base):
        p = self.progs[uid]
        units = sorted({e["unit"] for e in es})
        ev = []
        for e in es:
            ev += e["command"].get("evidence") or []
        confirm = self.typed_confirm(uid)
        if confirm:
            ev += confirm["evidence"]
        ambiguous = []
        op = {"_base": base, "name": None, "kind": kind, "program": uid,
              "request": self._request(p, r, ambiguous), "_ambiguous": ambiguous, "conversation": None,
              "model_ids": sorted({uid, r["store"], *units, *(e["store"] for e in es)}), "evidence": _ev(ev),
              "stores": self.stores_of(uid), "decided_by": "discovery"}
        if kind == "list":
            op["paging"] = None
        return op

    def _request(self, p, r, ambiguous=None):
        """One request field per map input outside the repeated rows (a typed confirmation aside, D2: the
        conversation types its literal): the record field the input is moved to (or
        the resource key when it reaches the key a command on the resource's own store reads by, or a path's key
        field when it reaches the key a command through that path reads by), else null. An input reaching keys
        that stand for different fields is null and listed in `ambiguous` [(index, name, fields)] (a question)."""
        rfields = self.ex.all_fields(r["record"]) | {r["record"]}
        stands = {}         # a key a command reads by -> the record fields it stands for
        for e in r["effects"]:
            if e["key"] and e["store"] == r["store"] and r["key"]:
                stands.setdefault(e["key"], set()).add(r["key"])
        group = self.path_group(r["store"], r["record"])
        for path in [x for x in (group or {}).get("paths") or [] if x["column"]]:
            for e in path["reads"]:
                if e["key"]:
                    stands.setdefault(e["key"], set()).add(path["key"])
        for k in list(stands):
            for a in self.aliases(k) - {k}:
                stands.setdefault(a, set()).update(stands[k])
        repeated = self._repeated_names(p)
        confirm = self.typed_confirm(getattr(p, "id", None))
        out, taken = [], set()
        for name, (sid, fid) in sorted(p.screen_inputs().items(), key=lambda kv: self._pos(kv[1][0], kv[0])):
            if name in repeated or (confirm and (sid, name) == (confirm["screen"], confirm["map_field"])):
                continue
            reached = p.reaches(fid)
            field = sorted(f for f in reached if f in rfields and f != r["record"])
            if not field:
                hits = sorted({f for k in reached if k in stands for f in stands[k]})
                if len(hits) == 1:
                    field = hits
                elif hits and ambiguous is not None:
                    ambiguous.append((len(out), name, hits))
            out.append({"name": unique(name_of(name), taken), "field": field[0] if field else None})
        return out

    def _pos(self, sid, name):
        for f in self.ex.screens[sid].get("fields") or []:
            if f.get("name") == name:
                return (f["row"], f["col"])
        return (0, 0)

    def _repeated_names(self, p):
        out = set()
        for sid in p.map_screens:
            for rep in self.ex.screens[sid].get("repeats") or []:
                for col in _columns(rep):
                    out |= set(col.get("names") or [])
        return out

    # -- job submission (D4)
    def _submissions(self):
        """Per program whose only store command is a WRITEQ TD to the internal reader: the action `submit` on a
        resource `jobs` whose store is the queue (one resource per queue; no key and no table: a submission is never
        read back by key, the job runner gives it an opaque id), naming its job (jobs[], completed by _jobs)."""
        self.job_res, self.jobs = [], []
        taken = {r["name"] for r in self.resources}
        names = set()
        for uid, subs in sorted(self.submitting.items()):
            p = self.progs[uid]
            queue = subs[0][2]
            area = ((subs[0][1].get("options") or {}).get("FROM") or {}).get("field") or uid
            r = next((x for x in self.job_res if x["store"] == f"queue:{queue}"), None)
            if r is None:
                r = {"name": unique("jobs", taken), "store": f"queue:{queue}", "record": area, "key": None,
                     "effects": [], "operations": [], "key_question": None}
                self.job_res.append(r)
            job = unique(name_of(p.name), names)
            ev = [x for _, c, _ in subs for x in c.get("evidence") or []]
            confirm = self.typed_confirm(uid)
            if confirm:
                ev += confirm["evidence"]
            r["operations"].append({"_base": "submit", "name": None, "kind": "action", "job": job, "program": uid,
                                    "request": self._request(p, r), "conversation": None,
                                    "model_ids": sorted({uid, r["store"]}), "evidence": _ev(ev), "stores": [],
                                    "decided_by": "discovery"})
            self.jobs.append({"name": job, "queue": queue, "_program": uid, "_subs": subs, "_area": area})
        for r in self.job_res:
            taken_ops = set()
            for o in r["operations"]:
                name = "submit" if len(r["operations"]) == 1 else f"submit_{name_of(self.progs[o['program']].name)}"
                o["name"] = unique(name, taken_ops)
        for uid, subs in self.mixed_submitters:
            self.ask(f"submit_{name_of(self.progs[uid].name)}", "other", "resources.json", "",
                     f"{uid} writes job lines to the internal reader ({', '.join(sorted({q for _, _, q in subs}))}) "
                     f"and also acts on files in the same request: the design models a submission only for a "
                     f"program whose only store command is the WRITEQ TD. Its file operations are drafted; the "
                     f"submission is not (the TD records are kept as any other queue's).", {"submission": None},
                     [uid], [x for _, c, _ in subs for x in c.get("evidence") or []])

    def _jobs(self):
        """jobs[]: per submitting program, the job it writes. The template is the record whose VALUE lines the
        WRITEQ takes its records from (jobs.template_record); the procedures are the model's definitions.proc the
        template's EXEC PROC= calls (nested ones too), their statements as the model gives them; each program step
        runs a program of the converted batch project, a utility of the runner's subset, or is refused (a question);
        each data set binds an online store when its name is the dataset of that store's file definition (a store
        with a table, or a path of one), else the catalog (a question when a file definition names it but its store
        has no table, or when its name keeps a symbol with no value)."""
        tables = {e["store"] for e in self.entities} | {pa["store"] for e in self.entities
                                                         for pa in e.get("paths") or []}
        procs = (self.ex.root.get("definitions") or {}).get("proc") or {}
        by_dsn = {}
        for name, d in ((self.ex.root.get("definitions") or {}).get("file") or {}).items():
            ds = (d.get("attributes") or {}).get("dataset")
            if ds:
                by_dsn.setdefault(ds.upper(), []).append(f"file:{name}")
        programs = self.batch.programs if self.batch is not None else None
        out, asked_readers = [], set()
        for i, j in enumerate(self.jobs):
            uid, area = j["_program"], j["_area"]
            p = self.progs[uid]
            ev = [x for _, c, _ in j["_subs"] for x in c.get("evidence") or []]
            record, chain = jcl.template_record(self.ex, p, area)
            entry = {"name": j["name"], "queue": j["queue"], "template": {"model_ids": [area], "evidence": _ev(ev)},
                     "procs": [], "steps": [], "datasets": [], "model_ids": [uid, f"queue:{j['queue']}"],
                     "evidence": _ev(ev)}
            out.append(entry)
            if record is None:
                self.ask(f"job_{j['name']}_template", "other", "resources.json", f"/jobs/{i}/template",
                         f"{uid} writes the records of {area} to the internal reader ({j['queue']}), but no record "
                         f"of its storage holds the job's lines (VALUE clauses) it moves there: the job is built "
                         f"at run time and its procedures, steps and data sets are not known to the design.",
                         {"template": None}, [uid, area], ev)
                continue
            t_ev = [*(self.ex.fields[record].get("evidence") or []),
                    *(x for _, f, _ in self.ex.leaves(record) for x in f.get("evidence") or [])]
            entry["template"] = {"model_ids": list(dict.fromkeys([record, *chain, area])),
                                 "evidence": _ev([*t_ev, *ev])}
            if j["queue"] not in self.ex.submission_queues()[0] and j["queue"] not in asked_readers:
                asked_readers.add(j["queue"])
                card, c_ev = jcl.job_card(self.ex, p, area)
                dd = ((self.ex.root["definitions"]["queue"][j["queue"]].get("attributes") or {}).get("ddname")
                      or "no DD")
                self.ask(f"internal_reader_{name_of(j['queue'])}", "other", "resources.json", f"/jobs/{i}/queue",
                         f"Is the extrapartition queue {j['queue']} (DD {dd}) the internal reader? No JCL member of "
                         f"the model writes that DD SYSOUT=(class,INTRDR), but {uid} writes a job to it: its first "
                         f"line is a JOB statement ({card!r}). Proposed: yes, what {uid} writes there is submitted "
                         f"as a job. If it is not, the design cannot model what {uid} writes there.",
                         {"queue": j["queue"], "internal_reader": True},
                         [uid, f"queue:{j['queue']}", record], [*c_ev, *ev])
            length = (self.ex.fields.get(area) or {}).get("length") or 80
            stmts = jcl.read_jcl(jcl.template_lines(self.ex, record, length))
            odd = sorted({s["kind"] for s in stmts} - {"job", "jcllib", "exec", "dd", "eof", "null"})
            if odd:
                self.ask(f"job_{j['name']}_template", "other", "resources.json", f"/jobs/{i}/template",
                         f"The job {uid} submits holds JCL statements outside the job runner's subset "
                         f"({', '.join(odd)}): the runner ends the job with a JCL error naming them.",
                         {"template": "refused"}, [uid, record], t_ev)
            used = []
            steps = jcl.expand(stmts, procs, evidence=t_ev, used=used)
            entry["procs"] = [{"name": n, "statements": procs[n].get("statements") or [],
                               "evidence": _ev(procs[n].get("evidence"))} for n in used]
            entry["model_ids"] += [f"proc:{n}" for n in used]
            for k, st in enumerate(steps):
                run, why = jcl.step_run(st, programs)
                entry["steps"].append({"name": st["name"], "run": run})
                if why:
                    self.ask(f"job_{j['name']}_step_{k + 1}", "other", "resources.json", f"/jobs/{i}/steps/{k}/run",
                             f"Step {st['name']} of the job {j['name']} (submitted by {uid}) runs "
                             f"{st['pgm'] or 'no program'}: {why}. What does it run? `program:<name>` (a program "
                             f"of the converted batch project), `utility:repro`, `utility:sort`, or "
                             f"`refused:<reason>` (the job runner then ends the job with a JCL error naming it).",
                             run, [uid, *(f"proc:{n}" for n in used)], st["evidence"] or t_ev)
            for k, (dsn, _, why, dev) in enumerate(jcl.datasets(steps)):
                stores = by_dsn.get(dsn.upper(), [])
                bound = [x for x in stores if x in tables]
                bind = f"store:{bound[0]}" if why is None and len(bound) == 1 else "catalog"
                entry["datasets"].append({"dsn": dsn, "bind": bind, "evidence": _ev(dev or t_ev)})
                if why or (stores and len(bound) != 1):
                    reason = why or (f"the online file definition of {', '.join(stores)} names it, but "
                                     + ("that store has no table in the design" if not bound else
                                        f"several stores with a table do ({', '.join(bound)})"))
                    self.ask(f"job_{j['name']}_dataset_{k + 1}", "other", "resources.json",
                             f"/jobs/{i}/datasets/{k}/bind",
                             f"The data set {dsn} of the job {j['name']} (submitted by {uid}): {reason}. Is it a "
                             f"catalog data set (loaded by the data loader before the job reads it) or "
                             f"`store:<store>` (the table of an online store)?", "catalog",
                             [uid, *bound, *(f"proc:{n}" for n in used)], dev or t_ev)
        self.jobs = out

    # -- forms
    def _forms(self, kept):
        self.forms = []
        taken = set()
        self.form_of = {}  # program -> [form names]
        for uid in kept:
            p = self.progs[uid]
            res = [r for r in self.resources + self.job_res if any(o["program"] == uid for o in r["operations"])]
            groups = [(r, [o for o in r["operations"] if o["program"] == uid]) for r in res] or [(None, [])]
            for r, ops in groups:
                base = name_of(p.name) if len(groups) == 1 else f"{name_of(p.name)}_{r['name']}"
                form = self._form(p, unique(base, taken), r, ops)
                self.forms.append(form)
                self.form_of.setdefault(uid, []).append(form["name"])
        for form in self.forms:
            self._navigation(form)

    def _form(self, p, name, r, ops):
        menu = self._menu_table(p)
        kind = "login" if self.login and self.login["program"] == p.id else (
            "menu" if menu and not ops else "form")
        screens = p.map_screens
        fields, lists, rules = [], [], []
        taken = set()
        confirm = self.typed_confirm(p.id)
        for sid in screens:
            s = self.ex.screens[sid]
            repeated = {n for rep in s.get("repeats") or [] for c in _columns(rep) for n in c["names"]}
            layout = self._layout(sid)
            for f in s.get("fields") or []:
                if not f.get("name") or f["name"] in repeated:
                    continue
                if confirm and (sid, f["name"]) == (confirm["screen"], confirm["map_field"]):
                    continue        # a typed confirmation (D2): the client confirms, the conversation types it
                field_name = name_of(f["name"])
                if field_name in taken and any(x["name"] == field_name and x["screen"] == sid for x in fields):
                    continue
                taken.add(field_name)
                fields.append({"name": field_name, "screen": sid, "map_field": f["name"], "label": self._label(s, f),
                               "length": f["length"], "type": "numeric" if "NUM" in (f.get("attrb") or []) else "text",
                               "input": bool(f.get("input")), "row": f["row"], "col": f["col"], "section": None,
                               "model_ids": [sid], "evidence": _ev([*(f.get("evidence") or s.get("evidence") or []),
                                                                    *(f.get("_typable") or [])])})
                if f.get("input"):
                    rules += self._map_rules(field_name, f, sid, s)
                if layout is not None and f["name"] not in layout:
                    self.ask(f"layout_{name}_{field_name}", "other", "screens.json", "", f"The map field {f['name']} of "
                             f"{sid} is not in the converted project's screen_layouts.py: the backend cannot fill "
                             f"or read it. Leave it out of the form?", "leave it out", [sid],
                             f.get("evidence") or s.get("evidence"))
            for k, rep in enumerate(s.get("repeats") or []):
                list_name = unique("rows" if k == 0 else f"rows_{k + 1}", taken)
                cols = []
                for c in rep.get("columns") or []:
                    if c not in _columns(rep):
                        self.ask(f"repeat_{name}_{name_of(c['stem'])}", "other", "screens.json", "",
                                 f"The repeated fields {c['stem']} of {sid} stand on rows {c.get('rows')}, not on "
                                 f"every row of the list ({rep.get('rows')}): they are drafted as separate fields. "
                                 f"Are they a column of the list?", "separate fields", [sid, p.id],
                                 [*(s.get("evidence") or []), *(p.u.get("evidence") or [])])
                        continue
                    first = next((f for f in s["fields"] if f.get("name") == c["names"][0]), {})
                    cname = unique(name_of(c["stem"]), taken)
                    cols.append({"name": cname, "label": self._header(s, first, rep), "length": first.get("length", 1),
                                 "type": "numeric" if "NUM" in (first.get("attrb") or []) else "text",
                                 "input": bool(first.get("input")), "map_fields": list(c["names"])})
                    if first.get("input"):
                        rules += self._map_rules(cname, first, sid, s)
                lists.append({"name": list_name, "screen": sid, "rows": len(rep.get("rows") or []), "columns": cols,
                              "model_ids": [sid],
                              "evidence": _ev([*(s.get("evidence") or []),
                                               *(ev for c in rep.get("columns") or [] for n in c.get("names") or []
                                                 for f in s.get("fields") or [] if f.get("name") == n
                                                 for ev in f.get("_typable") or [])])})
        entries = [{"name": o["name"], "kind": ENTRY_KIND[o["kind"]], "operation": f"{r['name']}.{o['name']}"}
                   for o in ops] if r else []
        title = self._title(screens)
        return {"name": name, "title": title or readable_title(kind, r, name), "kind": kind, "programs": [p.id],
                "screens": list(screens), "resource": r["name"] if r else None, "sections": [], "fields": fields,
                "lists": lists, "entries": entries, "keys": self._form_keys(p, screens), "navigation": [],
                "rules": rules, "model_ids": [p.id, *screens], "evidence": _ev(p.u.get("evidence")),
                "decided_by": "discovery-proposal", "_menu": menu, "_untitled": title is None}

    def _layout(self, sid):
        s = self.ex.screens[sid]
        return self.pr.layouts.get((s.get("map"), s.get("mapset")))

    @staticmethod
    def _texts(s):
        return [f for f in s.get("fields") or [] if not f.get("name") and isinstance(f.get("initial"), str)
                and f["initial"].strip()]

    def _label(self, s, f):
        left = [t for t in self._texts(s) if t["row"] == f["row"] and t["col"] + t["length"] <= f["col"]]
        if not left:
            return None
        t = max(left, key=lambda t: t["col"])
        between = [x for x in s.get("fields") or [] if x.get("name") and x["row"] == f["row"]
                   and t["col"] < x["col"] < f["col"]]
        return None if between else clean_label(t["initial"])

    def _header(self, s, first, rep):
        """The text above a repeated column's first row (skipping rule lines of one repeated character)."""
        rows = rep.get("rows") or [first.get("row", 0)]
        a, b = first.get("col", 0), first.get("col", 0) + first.get("length", 1)
        for row in range(rows[0] - 1, 0, -1):
            over = [t for t in self._texts(s) if t["row"] == row and t["col"] < b and t["col"] + t["length"] > a]
            over = [t for t in over if len(set(t["initial"].strip())) > 1]
            if over:
                return over[0]["initial"].strip()
        return None

    def _title(self, screens):
        """The title literal of the form's screens (a bright text in the top quarter that is no label), the first
        screen showing one; None when none does (a map name is never a label: R33)."""
        for sid in screens:
            s = self.ex.screens[sid]
            top = (s.get("size") or {}).get("rows", 24) // 4
            for t in sorted(self._texts(s), key=lambda t: (t["row"], t["col"])):
                if t["row"] <= top and "BRT" in (t.get("attrb") or []) and not t["initial"].strip().endswith(":"):
                    return t["initial"].strip()
        return None

    def _map_rules(self, field_name, f, sid, s):
        cite = {"origin": "map", "model_ids": [sid], "evidence": _ev(f.get("evidence") or s.get("evidence")),
                "decided_by": "discovery"}
        out = [{"field": field_name, "kind": "length", "params": {"max": f["length"]}, "message": None, **cite}]
        attrs = set(f.get("attrb") or []) | {str(v).upper() for v in (f.get("validn") or [])}
        if "NUM" in attrs:
            # NUM limits what is keyed, it asks for nothing (MUSTENTER / MUSTFILL do): a blank field passes
            out.append({"field": field_name, "kind": "numeric", "params": {"allow_blank": True}, "message": None,
                        **cite})
        if attrs & {"MUSTENTER", "MUSTFILL"}:
            out.append({"field": field_name, "kind": "required", "params": {}, "message": None, **cite})
        return out

    def _form_keys(self, p, screens):
        legend = {}
        for sid in screens:
            for t in self._texts(self.ex.screens[sid]):
                for aid, label in key_legend(t["initial"]):
                    legend.setdefault(aid, (label, t.get("evidence")))
        keys, seen = [], set()
        tested = [(k["aid"], k.get("evidence")) for k in p.u.get("keys") or []]
        for r, c in p.commands:
            if c.get("command") == "HANDLE AID":
                tested += [(a, c.get("evidence")) for a in (c.get("options") or {})]
        for aid, ev in tested:
            if aid in seen or not re.match(r"^(ENTER|CLEAR|PF([1-9]|1[0-9]|2[0-4])|PA[1-3])$", aid):
                continue
            seen.add(aid)
            keys.append({"aid": aid, **key_label(legend, aid), "does": "submit", "target": None,
                         "model_ids": [p.id], "evidence": _ev(ev or p.u.get("evidence"))})
        if "ENTER" not in seen:
            # the program tests other keys only: ENTER (the key a map is sent with) takes its default path
            receive = [c for _, c in p.commands if c.get("command") == "RECEIVE MAP"]
            if receive:
                keys.insert(0, {"aid": "ENTER", **key_label(legend, "ENTER"), "does": "submit",
                                "target": None, "model_ids": [p.id], "evidence": _ev(receive[0].get("evidence"))})
        return keys

    def _menu_table(self, p):
        """The options of a menu table: an XCTL whose program is a field of an OCCURS table that REDEFINES a block of
        VALUE clauses. [(option, label, program unit or name, evidence)] or None."""
        for r, c in p.commands:
            if c.get("command") != "XCTL":
                continue
            pf = ((c.get("options") or {}).get("PROGRAM") or {}).get("field")
            arr = self.ex.parent.get(pf) if pf else None
            af = self.ex.fields.get(arr) or {}
            if (af.get("type") or {}).get("t") != "array":
                continue
            table = self._decode_table(arr)
            if table:
                return [(*row, c.get("evidence")) for row in table], pf
        return None

    def _decode_table(self, arr):
        af = self.ex.fields[arr]
        holder = self.ex.parent.get(arr)
        hf = self.ex.fields.get(holder) or {}
        over = hf.get("overlays")
        if not over or over not in self.ex.fields:
            return None
        data = {}
        for fid in self.ex.all_fields(over):
            f = self.ex.fields[fid]
            init, off, ln = f.get("initial"), f.get("offset"), f.get("length")
            if init is None or off is None or not ln:
                continue
            t = f.get("type") or {}
            if isinstance(init, str) and init[:1] in "'\"":
                text = init[1:-1].replace(init[0] * 2, init[0]).ljust(ln)[:ln]
            elif t.get("t") == "decimal" and t.get("storage") == "zoned" and re.match(r"^\d+$", str(init)):
                text = str(init).rjust(ln, "0")[-ln:]
            else:
                continue
            for k, ch in enumerate(text):
                data[off + k] = ch
        elem = (af["type"].get("of") or {}).get("fields") or []
        size = sum(e.get("length") or 0 for e in elem)
        count = af["type"].get("count") or 0
        base = af.get("offset")
        if base is None or not size or not elem:
            return None
        rows = []
        for i in range(count):
            vals, off = {}, base + i * size
            for e in elem:
                chars = [data.get(off + k) for k in range(e["length"])]
                if None in chars:
                    return rows or None
                vals[e["id"]] = "".join(chars)
                off += e["length"]
            nums = [e for e in elem if (e.get("type") or {}).get("t") == "decimal"]
            texts = [e for e in elem if (e.get("type") or {}).get("t") == "text"]
            if len(nums) != 1 or len(texts) < 2:
                return None
            prog = next((e for e in texts if e["id"] in self.ex.fields and self._is_program_field(e["id"])), None)
            if prog is None:
                return None
            # the label: the longest other text of the row (a row may also hold e.g. a user type)
            label = max((e for e in texts if e is not prog), key=lambda e: e.get("length") or 0)
            name = vals[prog["id"]].strip()
            rows.append((str(int(vals[nums[0]["id"]])), vals[label["id"]].strip(),
                         f"prog:{name}" if f"prog:{name}" in self.ex.units else name))
        return rows

    def _is_program_field(self, fid):
        return any(((c.get("options") or {}).get("PROGRAM") or {}).get("field") == fid
                   for p in self.progs.values() for _, c in p.commands if c.get("command") == "XCTL")

    def _navigation(self, form):
        p = self.progs[form["programs"][0]]
        nav, seen = [], set()
        menu = form.pop("_menu")
        if menu:
            rows, pf = menu
            for option, label, target, ev in rows:
                forms = self.form_of.get(target, []) if target in self.progs else []
                if forms:
                    nav.append({"label": label, "option": option, "to": forms[0], "model_ids": [p.id, pf],
                                "evidence": _ev(ev)})
                    seen.add(forms[0])
                elif target not in self.ex.units:
                    # a program outside the model: the option is not available (a not_available entry)
                    self.outside.setdefault(p.id, {"form": form["name"], "options": [], "model_ids": [p.id, pf],
                                                   "evidence": _ev(ev)})["options"].append((option, label, target, ev))
                else:
                    self.ask(f"menu_option_{form['name']}_{option}", "other", "screens.json", "",
                             f"Option {option} ({label}) of the menu of {p.id} transfers to {target}, which is no "
                             f"screen program of the model with a form: it is not offered. Leave it out?",
                             "leave it out", [p.id, pf], ev)
        for kind, target, ev in p.transfers():
            if target == p.id or kind not in ("xctl", "return-transid"):
                continue
            for to in self.form_of.get(target, [])[:1]:
                if to in seen or to == form["name"]:
                    continue
                seen.add(to)
                tf = next(f for f in self.forms if f["name"] == to)
                nav.append({"label": tf["title"], "option": None, "to": to, "model_ids": [p.id, target],
                            "evidence": _ev(ev or p.u.get("evidence"))})
        form["navigation"] = nav

    # -- messages
    def _messages(self, kept):
        self.messages = []
        ids = set()
        for uid in kept:
            p = self.progs[uid]
            outs = p.screen_outputs()
            strings = p.strings
            found = []
            for target, lits in p.lits.items():
                into = p.reaches(target) & set(outs)
                if not into:
                    continue
                # a field that only ever holds constants (a VALUE moved in) is a header, not a message field
                holders = {t for t in p.lits if p.reaches(t) & into}
                if not any(explicit for t in holders for _, _, explicit in p.lits[t]):
                    continue
                for text, line, _ in lits:
                    # a text: some letter outside the fields a STRING puts in (a separator alone is not one)
                    words = re.sub(r"\{[^}]*\}", "", text) if text in strings.get(target, ()) else text
                    if re.search(r"[A-Za-z]", words) and (text, target) not in [(f[0], f[1]) for f in found]:
                        found.append((text, target, line))
            refs = [f"{r['name']}.{o['name']}" for r in self.resources + self.job_res for o in r["operations"]
                    if o["program"] == uid]
            forms = [] if refs else self.form_of.get(uid, [])
            confirm = self.typed_confirm(uid)
            for text, target, line in sorted(found, key=lambda f: f[2]):
                r = p.routine_at(line)
                msg = {
                    "id": unique(f"{name_of(p.name)}_{len([m for m in self.messages if m['program'] == uid]) + 1}", ids),
                    "text": text, "program": uid, "field": target,
                    "map_fields": sorted({outs[o][1]["name"] for o in p.reaches(target) & set(outs)}),
                    "condition": None, "operations": refs,
                    "forms": forms, "model_ids": [r["id"]] if r else [uid],
                    "evidence": _ev((r or p.u).get("evidence")), "decided_by": "discovery-proposal"}
                self.messages.append(msg)
                if confirm and text in strings.get(target, ()):
                    self._message_values(p, msg, len(self.messages) - 1)
            mine = [i for i, m in enumerate(self.messages) if m["program"] == uid]
            if mine:
                self.ask(f"messages_{name_of(p.name)}", "condition", "resources.json", f"/messages/{mine[0]}",
                         f"The messages of {uid} are every text that can reach its message field, read without "
                         f"following the control flow (a text the program sends otherwise, e.g. by SEND TEXT, can be "
                         f"among them), each attached to every operation (or form) of the program: keep, prune or "
                         f"re-attach each one, and give its condition.",
                         {"messages": [self.messages[i]["id"] for i in mine], "operations": refs, "forms": forms},
                         [uid], [x for i in mine for x in self.messages[i]["evidence"]])

    def _message_values(self, p, msg, i):
        """D3: for a message a program with a typed confirmation STRINGs a field into (`{NAME}`), the literal each
        NAME takes, chosen by the input typed (Program.literal_cases): `message_values` [{placeholder, cases[] {when
        {field, test: filled | equals, value?}, literal, evidence}, model_ids, evidence}], the client showing the
        program's words in its confirm dialog. Literals the input typed does not choose are a question (proposal:
        no client text, the message comes back as the program shows it), never dropped silently."""
        values = []
        for name in dict.fromkeys(re.findall(r"\{([^{}]+)\}", msg["text"])):
            fid = p.resolve(name.upper(), [])
            lc = p.literal_cases(fid) if fid else None
            if lc is None:
                continue
            if lc["cases"] is None:
                self.ask(f"message_values_{msg['id']}", "other", "resources.json", f"/messages/{i}",
                         f"{p.id} puts {name} into the message {msg['text']!r}; it moves "
                         f"{', '.join(repr(x) for x in lc['literals'])} there, but not each in a branch of its own "
                         f"testing one input, so the literal cannot be chosen from what was typed: no client text "
                         f"for it, the message comes back as the program shows it.",
                         {"placeholder": name, "literals": lc["literals"], "cases": None}, [p.id, fid],
                         lc["evidence"])
                continue
            values.append({"placeholder": name, "cases": lc["cases"], "model_ids": [fid],
                           "evidence": _ev(lc["evidence"])})
        if values:
            msg["message_values"] = values

    # -- programs with blockers
    def _not_available(self, kept):
        self.not_available = []
        for unit, o in sorted(self.outside.items()):
            listed = "; ".join(f"{opt} ({label}) -> {target}" for opt, label, target, _ in o["options"])
            self.not_available.append({"program": unit, "commands": ["XCTL"],
                                       "reason": f"menu options transfer to programs that are not in this model: "
                                                 f"{listed}",
                                       "operations": [], "forms": [o["form"]],
                                       "options": [{"option": opt, "label": label,
                                                    "program": target.split(":", 1)[1] if target.startswith("prog:")
                                                    else target, "evidence": _ev(ev)}
                                                   for opt, label, target, ev in o["options"]],
                                       "model_ids": o["model_ids"], "evidence": o["evidence"]})
        for unit, bs in sorted(self.blockers.items()):
            ops = [f"{r['name']}.{o['name']}" for r in self.resources + self.job_res for o in r["operations"]
                   if unit in o["model_ids"]]
            forms = [f["name"] for f in self.forms if unit in f["programs"]]
            if not ops and not forms:
                continue
            for b in bs:
                self.not_available.append({"program": unit, "commands": list(b.get("commands") or []),
                                           "reason": b["reason"], "operations": ops, "forms": forms,
                                           "model_ids": [unit], "evidence": _ev(b.get("evidence"))})

    # -- entities
    def _entities(self):
        self.entities = []
        for r in self.resources + self.table_only:
            cols, taken, decisions = [], set(), []
            unwritten = self._unwritten(r)
            unset = self._unset_from(r)
            asks = []
            for fid, f, special in self.ex.leaves(r["record"]):
                t = f.get("type") or {}
                ev = _ev(f.get("evidence"))
                if (fid in unwritten or fid in unset) and special is None:
                    t = {**t, "t": "opaque"}       # the proposal: bytes (a question, decided at review)
                    asks.append((len(cols), fid, f, unwritten.get(fid) or unset[fid]))
                if special == "redefines":
                    decisions.append({"field": fid, "kind": "redefines", "choice": "not stored: the field it "
                                      "redefines holds the bytes", "why": "one column per stored byte range",
                                      "model_ids": [fid], "evidence": ev, "decided_by": "discovery"})
                    continue
                if special == "occurs":
                    decisions.append({"field": fid, "kind": "occurs", "choice": "one column holding every "
                                      "occurrence", "why": "the record layout is kept as stored",
                                      "model_ids": [fid], "evidence": ev, "decided_by": "discovery"})
                cols.append({"name": unique(name_of(f["name"]), taken), "type": _sql(t, f, special),
                             "nullable": False, "field": fid, "model_ids": [fid], "evidence": ev})
            key_col = next((c["name"] for c in cols if c["field"] == r["key"]), None)
            rec = self.ex.file_definition(r["store"])
            unit_rec = [s.get("recoverable") for p in self.progs.values() for s in p.u.get("stores") or []
                        if s.get("store") == r["store"] and "recoverable" in s]
            recoverable = rec.get("recoverable") if "recoverable" in rec else (unit_rec[0] if unit_rec else None)
            ev = rec.get("evidence") or [x for e in r["effects"] for x in e["command"].get("evidence") or []]
            self.entities.append({"table": r["name"], "store": r["store"], "record": r["record"],
                                  "recoverable": recoverable, "columns": cols,
                                  "primary_key": [key_col] if key_col else None, "indexes": [],
                                  "decisions": decisions, "model_ids": [r["store"], r["record"]], "evidence": _ev(ev),
                                  "decided_by": "discovery"})
            i = len(self.entities) - 1
            group = self.path_group(r["store"], r["record"])
            if group:
                self._draft_paths(i, self.entities[i], group)
            unknown = next((u for u in self.path_unknown if u["record"] == r["record"] and r["store"] in u["stores"]
                            and not u.get("asked")), None)
            if unknown:
                unknown["asked"] = True
                self._ask_separate(i, self.entities[i], unknown)
            for j, fid, f, (writes, units, *src) in asks:
                col = cols[j]
                why = (f"{', '.join(units)} {'/'.join(sorted({c['command'] for c in writes}))} the record of "
                       f"{r['store']} FROM {src[0]}, whose bytes there are {', '.join(src[1])}, which no statement "
                       "sets (a FILLER, which INITIALIZE leaves alone, no MOVE, READ INTO or VALUE reaching it; or a "
                       "field nothing writes)" if src else
                       f"{', '.join(units)} WRITE{'s' if len(units) == 1 else ''} the record of {r['store']} and no "
                       "statement writes this text field (nor a group holding it)")
                self.ask(f"bytes_{r['name']}_{col['name']}", "other", "entities.json", f"/entities/{i}/columns/{j}/type",
                         f"{fid} ({col['name']}): {why}: the {'' if src else 'new '}record carries in it what the "
                         "program's fresh storage "
                         "holds (LOW-VALUES), which a text column cannot hold on every database. Proposed: store it "
                         "as bytes (byte for byte); answer a char type to keep it text (a record holding X'00' there "
                         "is then refused).",
                         col["type"], [fid, r["store"], *units, *src[1:2][0]] if src else [fid, r["store"], *units],
                         [*(f.get("evidence") or []), *(x for c in writes for x in c.get("evidence") or [])])

    def _draft_paths(self, i, entity, group):
        """The entity's alternate-index paths: per path store, an index on its key field's column (unique not
        known: drafted false, with a question) and a `paths` entry; a path the definitions do not state is a
        proposal with a question (evidence: the reads through both stores and their definitions)."""
        base, record, table = group["base"], group["record"], entity["table"]
        taken = {x["name"] for x in entity["indexes"]}
        defs = {s: self.ex.file_definition(s) for s in [base, *(p["store"] for p in group["paths"])]}

        def said(store):
            attrs = defs[store].get("attributes") or {}
            return f"{store} ({', '.join(f'{k}={v}' for k, v in attrs.items())})" if attrs else f"{store} (none)"
        base_ev = [x for e in group["base_reads"] for x in e["command"].get("evidence") or []]
        for p in group["paths"]:
            store, key = p["store"], p["key"]
            pname = name_of(store.split(":", 1)[-1])
            units = sorted({e["unit"] for e in [*group["base_reads"], *p["reads"]]})
            ev = [*(x for e in p["reads"] for x in e["command"].get("evidence") or []), *base_ev,
                  *(defs[base].get("evidence") or []), *(defs[store].get("evidence") or [])]
            model_ids = [store, base, record, key, group["base_key"], *units]
            col = next((c["name"] for c in entity["columns"] if c["field"] == key), None)
            if col is None or not p["column"]:
                self.ask(f"path_{table}_{pname}", "other", "entities.json", f"/entities/{i}",
                         f"{store} reads {record} as {base} does, by {key}, a field the table {table} has no column "
                         f"for (inside an OCCURS or a REDEFINES): it cannot be an index of {table}, so {store} is "
                         f"drafted as a store of its own. Is it a path over {base}, and by what?", None, model_ids,
                         ev)
                continue
            name = unique(f"{table}_{pname}", taken)
            entity["indexes"].append({"name": name, "columns": [col], "unique": False})
            entity.setdefault("paths", []).append({
                "store": store, "index": name, "unique": False, "model_ids": sorted(set(model_ids)),
                "evidence": _ev(ev), "decided_by": "discovery" if group["stated"] else "discovery-proposal"})
            j = len(entity["paths"]) - 1
            how = (f"{store} by {key}" if group["keys_stated"][store] else
                   f"{store} by {key} (its commands give no field of the record as the key: {key} is the record's "
                   f"one field of the key's length)")
            if not group["stated"]:
                orient = ("" if group["oriented"] else
                          f" Which store is the base is not known (no key is the record's first field): {base} is "
                          f"proposed.")
                self.ask(f"path_{table}_{pname}", "other", "entities.json", f"/entities/{i}/paths/{j}",
                         f"{', '.join(units)} READ the one record layout {record} INTO through {base} (by "
                         f"{group['base_key']}) and through {how}. Proposed: {store} is an alternate-index path over "
                         f"{base}: it has no table of its own; its rows are those of {table}, in the order of "
                         f"{col}.{orient} The definitions: {said(base)}; {said(store)}. Answer true to accept; "
                         f"otherwise re-run discovery with the decision as input.",
                         {"store": store, "over": base, "index": {"name": name, "columns": [col]}}, model_ids, ev)
            self.ask(f"path_unique_{table}_{pname}", "other", "entities.json", f"/entities/{i}/paths/{j}/unique",
                     f"Does {store} (the index {name} of {table}, on {col}) allow one record per key only? The model "
                     f"states no uniqueness for it. Proposed: not unique (several records may share a key; in which "
                     f"order a read through it gets them is the data layer's). Answer {{\"unique\": true}} if each "
                     f"key names one record.", {"unique": False}, model_ids, ev)

    def _ask_separate(self, i, entity, u):
        """A record read through several stores whose keys do not tell them apart (_find_paths): each store is
        drafted as a table of its own; the question proposes that, with every read and the definitions."""
        record, stores = u["record"], sorted(u["stores"])
        units = sorted({e["unit"] for es in u["stores"].values() for e in es})
        why = []
        for store, (keys, several) in sorted(u["unresolved"].items()):
            why.append(f"{store} is read by several fields of {record} ({', '.join(keys)})" if several else
                       f"{store}'s key ({', '.join(keys)}) is no field of {record} and not the length of exactly "
                       f"one of its fields")
        for key, ss in sorted(u["shared"].items()):
            why.append(f"{' and '.join(sorted(ss))} are both read by {key}")

        def said(store):
            attrs = u["files"][store]
            return f"{store} ({', '.join(f'{k}={v}' for k, v in attrs.items())})" if attrs else f"{store} (none)"
        defs = {s: self.ex.file_definition(s) for s in stores}
        ev = [*(x for s in stores for e in u["stores"][s] for x in e["command"].get("evidence") or []),
              *(x for s in stores for x in defs[s].get("evidence") or [])]
        keys = [e["key"] for es in u["stores"].values() for e in es if e["key"]]
        self.ask(f"path_separate_{entity['table']}", "other", "entities.json", f"/entities/{i}",
                 f"{', '.join(units)} READ the one record layout {record} INTO through {', '.join(stores)}, but the "
                 f"keys do not tell them apart as alternate-index paths over one base: {'; '.join(why)}. Each is "
                 f"drafted as a store of its own (a table each: a record written through one is not read through "
                 f"another). Proposed: separate tables. The definitions: {'; '.join(said(s) for s in stores)}. "
                 f"Answer true to accept; if one is a path over another (by which field), re-run discovery with the "
                 f"decision as input.",
                 {"separate": stores}, [*stores, record, *units, *keys], ev)

    def _unset_from(self, r):
        """{field id: (commands, units, area, [area fields])} of the record's text fields (the key apart) that a WRITE
        or REWRITE FROM another area of the program (the area of the record's length, Task 4's rule) fills from bytes
        no statement of that unit sets: a FILLER of the area no MOVE (to it or a group holding it), READ INTO or
        VALUE reaches (INITIALIZE leaves FILLER alone; a MOVE from the COMMAREA only brings back the program's own
        bytes of its previous task), or an area field no statement writes and no VALUE gives. Those bytes are the
        fresh storage's (X'00')."""
        out = {}
        for e in r["effects"]:
            cmd = (e["command"].get("command") or "").upper()
            area = e.get("area")
            if cmd not in ("WRITE", "REWRITE") or not area or self.ex.record_of(area) == r["record"] \
                    or area not in self.ex.fields:
                continue
            p = self.progs[e["unit"]]
            moved, written = set(), set()
            ca = {f["id"] for f in p.u.get("fields") or [] if f.get("lang_kind") == "cobol.cics-commarea"}
            for _, src, targets in p.scan.moves:
                if src[0] == "id" and src[1] in ca:
                    continue        # the program's own bytes back from its COMMAREA: set by nothing else either
                for t in targets:
                    moved |= {t} | self.ex.all_fields(t)
            for _, c in p.file_commands():
                if (c.get("command") or "").upper() in self.READS:
                    into = ((c.get("options") or {}).get("INTO") or {}).get("field")
                    if into:
                        moved |= {into} | self.ex.all_fields(into)
            for rt in p.u.get("routines") or []:
                for w in rt.get("writes") or []:
                    written |= {w} | self.ex.all_fields(w)
            base = self.ex.fields[area].get("offset") or 0
            holes = []
            for fid, f, _ in self.ex.leaves(area):
                if f.get("initial") is not None:
                    continue
                if (f["name"].upper() == "FILLER" and fid not in moved) or fid not in written:
                    o = (f.get("offset") or 0) - base
                    holes.append((o, o + (f.get("length") or 0), fid))
            for fid, f, special in self.ex.leaves(r["record"]):
                if special is not None or (f.get("type") or {}).get("t") != "text" or fid == r.get("key"):
                    continue
                o = f.get("offset") or 0
                n = f.get("length") or 0
                hit = sorted({h for a, b, h in holes if a < o + n and o < b})
                if hit:
                    cmds, units, _, fields = out.setdefault(fid, ([], [], area, []))
                    cmds.append(e["command"])
                    units[:] = sorted(set(units) | {e["unit"]})
                    fields[:] = sorted(set(fields) | set(hit))
        return out

    def _unwritten(self, r):
        """{field id: (WRITE commands, units)} of the record's text fields that a program creating records (a WRITE
        of the store) never writes: no statement of that program writes the field or a group holding it (a group
        MOVE, a READ INTO the record), and its WRITE is FROM the record itself (FROM another group fills every
        field from it). The key is written by every WRITE (RIDFLD)."""
        writes = [e for e in r["effects"] if (e["command"].get("command") or "").upper() == "WRITE"]
        if not writes:
            return {}
        units = sorted({e["unit"] for e in writes})
        leaves = [(fid, f) for fid, f, special in self.ex.leaves(r["record"])
                  if special is None and (f.get("type") or {}).get("t") == "text" and fid != r.get("key")]
        covered = set()
        for e in writes:
            area = e.get("area")
            if area and self.ex.record_of(area) != r["record"]:
                return {}                                   # WRITE FROM another group: its bytes fill the record
        for u in units:
            for rt in self.ex.units[u].get("routines") or []:
                for w in rt.get("writes") or []:
                    if w == r["record"] or self.ex.record_of(w) == r["record"]:
                        return {}                           # the whole record is written (a group MOVE, READ INTO)
                    covered.add(w)
                    covered |= self.ex.all_fields(w)
        return {fid: ([e["command"] for e in writes], units) for fid, f in leaves if fid not in covered}

    def _project_records(self):
        """The converted project's record codec for a store (handlers.py RECORDS) names the record's fields: one that
        names others than the drafted record's is a question (the table maps a layout the backend does not read).
        A store with no codec gets none: the backend then has no row mapping for it."""
        for i, r in enumerate(self.resources + self.table_only):
            names = [self.ex.fields[fid]["name"] for fid, _, _ in self.ex.leaves(r["record"])]
            have = self.pr.records.get(r["store"])
            if have is None:
                self.ask(f"codec_{r['name']}", "other", "entities.json", f"/entities/{i}",
                         f"The converted project has no record codec for {r['store']} (handlers.py RECORDS): the "
                         f"table's rows cannot be given to the programs as records until it has one. Keep the "
                         f"table as drafted from {r['record']}?", "keep", [r["store"], r["record"]],
                         [x for e in r["effects"] for x in e["command"].get("evidence") or []])
            elif have != names:
                self.ask(f"codec_{r['name']}", "other", "entities.json", f"/entities/{i}",
                         f"The converted project's record codec for {r['store']} has the fields {have}, the drafted "
                         f"record {r['record']} has {names}: which layout does the table store?", r["record"],
                         [r["store"], r["record"]], [x for e in r["effects"] for x in e["command"].get("evidence") or []])

    # -- auth
    def _auth(self):
        self.auth = {"login": None, "claims": [], "access": [], "session": {"scope": "browser_tab", "claim": None}}
        if len(self.candidates) > 1:
            self.ask("login_form", "login", "auth.json", "/login",
                     "Several screen programs look like the login form (each reads a user record by a typed key, "
                     "compares a typed field with it, passes the user id and a type to other screen programs). "
                     "Which one is the login form, if any?",
                     {"choose_one_of": [self._login_summary(c) for c in self.candidates]},
                     [c["program"] for c in self.candidates],
                     [x for c in self.candidates for x in c["read"].get("evidence") or []])
            return
        c = self.login
        if not c:
            if self.near_misses:
                self.ask("login_form", "login", "auth.json", "/login",
                         "No screen program meets every sign-on test, but these read a record by a typed key and "
                         "compare another typed field with it: is one of them the login form (then every other page "
                         "needs its JWT), or does the application have none?",
                         {"login": None, "near_misses": [{k: v for k, v in n.items() if k != "evidence"}
                                                        for n in self.near_misses]},
                         [n["program"] for n in self.near_misses], [x for n in self.near_misses for x in n["evidence"]])
            return
        p = self.progs[c["program"]]
        res = self._resource(c["store"], c["record"])
        form = next(f for f in self.forms if c["program"] in f["programs"] and f["resource"] == res["name"])
        sign_on = next(o for o in res["operations"] if o["program"] == c["program"] and o["kind"] == "action")
        fields = {f["map_field"]: f["name"] for f in form["fields"]}
        roles, rtaken = [], set()
        conds = (self.ex.fields[c["commarea_type"]].get("conditions") or
                 self.ex.fields[c["role"]].get("conditions") or [])
        holder = c["commarea_type"] if self.ex.fields[c["commarea_type"]].get("conditions") else c["role"]
        names = [x["name"] for x in conds]
        for cond in conds:
            for v in cond.get("values") or []:
                if v.get("kind") == "literal":
                    roles.append({"value": v["text"], "name": unique(_role_name(cond["name"], names, v["text"]),
                                                                     rtaken),
                                  "model_ids": [holder], "evidence": _ev(self.ex.fields[holder].get("evidence")),
                                  "_cond": cond["name"]})
        key = res["key"] or c["key_field"]
        ev = _ev([*(c["read"].get("evidence") or []), *(c["xctl"].get("evidence") or [])])
        login = {"form": form["name"], "operation": f"{res['name']}.{sign_on['name']}", "program": c["program"],
                 "screen": c["screen"], "user_id_field": fields.get(c["user"]),
                 "password_field": fields.get(c["password_input"]), "user_store": c["store"],
                 "user_record": c["record"], "user_key": key, "password": c["password"], "role": c["role"],
                 "roles": [{k: v for k, v in r.items() if k != "_cond"} for r in roles],
                 "compare_as": None,
                 "model_ids": sorted({c["program"], c["store"]}), "evidence": ev, "decided_by": "discovery"}
        claims = [{"name": "user_id", "commarea_field": c["commarea_user"], "from": key,
                   "model_ids": [c["commarea_user"]], "evidence": _ev(self.ex.fields[c["commarea_user"]].get("evidence"))},
                  {"name": "role", "commarea_field": c["commarea_type"], "from": c["role"],
                   "model_ids": [c["commarea_type"]], "evidence": _ev(self.ex.fields[c["commarea_type"]].get("evidence"))}]
        self.auth = {"login": login, "claims": claims, "access": self._access(p, roles),
                     "session": {"scope": "login", "claim": "session_id"}}
        tx = self._transactions(c["program"])
        entry = (f"It is started by transaction {', '.join(t for t, _ in tx)}"
                 + (" and no other screen program transfers to it" if not self._entered_from(c["program"]) else
                    f"; {', '.join(self._entered_from(c['program']))} transfer to it") + "." if tx else
                 "No transaction starts it: is it the entry?")
        self.ask("login_form", "login", "auth.json", "/login",
                 f"Is {c['program']} the login form? It reads {c['store']} by the typed "
                 f"{c['user']}, compares {self.ex.fields[c['password']]['name']} with the typed "
                 f"{c['password_input']}, and passes the user id and {self.ex.fields[c['role']]['name']} to "
                 f"{', '.join(c['reached'])}. {entry} Once approved every other page and API call needs its JWT.",
                 {**self._login_summary(c), "transactions": [t for t, _ in tx],
                  "entered_from": self._entered_from(c["program"])},
                 [c["program"], c["store"], c["password"], c["role"], *[f"transaction:{t}" for t, _ in tx]],
                 [*ev, *[x for _, e in tx for x in e]])

    def transactions(self):
        """The model's transactions (model.json `transactions`) whose program is a unit of the export: the backend
        maps a RETURN TRANSID to the program that runs next with them."""
        out = []
        for tx, unit in sorted((self.ex.root.get("transactions") or {}).items()):
            if unit not in self.ex.units:
                continue
            ev = [x for u in self.ex.units.values() for r in u.get("routines") or [] for tr in r.get("transfers") or []
                  if tr.get("kind") == "return-transid" and f"transaction:{tx}" in (tr.get("candidates") or [])
                  for x in tr.get("evidence") or []]
            out.append({"transid": tx, "program": unit, "model_ids": [f"transaction:{tx}", unit],
                        "evidence": _ev(ev or self.ex.units[unit].get("evidence"))})
        return out

    def commareas(self):
        """Each program's COMMAREA made of several items laid end to end (Program.commarea_layout): the backend
        places the COMMAREA fields an operation names in those parts."""
        return [c for c in (self.progs[uid].commarea_layout() for uid in sorted(self.progs)) if c]

    def queues(self):
        """The TS and TD queues the region defines (model.json definitions.queue: TXSeries TSD / TDD, ...) with their
        recoverability as the model states it (null: not stated): the backend rolls a queue back with the task only
        when it is recoverable."""
        out = []
        for name, d in sorted(((self.ex.root.get("definitions") or {}).get("queue") or {}).items()):
            a = d.get("attributes") or {}
            kind = a.get("queue_kind")
            if kind not in ("ts", "td"):
                continue
            out.append({"name": name, "kind": kind, "dest_type": a.get("dest_type") if kind == "td" else None,
                        "recoverable": d.get("recoverable"), "model_ids": [f"queue:{name}"],
                        "evidence": _ev(d.get("evidence"))})
        return out

    def _transactions(self, uid):
        """[(transaction, evidence)] of the transactions that start the unit (model.json transactions), the evidence
        being the RETURN TRANSID commands that name them."""
        out = []
        for tx, unit in sorted((self.ex.root.get("transactions") or {}).items()):
            if unit != uid:
                continue
            ev = [x for p in self.progs.values() for r in p.u.get("routines") or [] for tr in r.get("transfers") or []
                  if tr.get("kind") == "return-transid" and f"transaction:{tx}" in (tr.get("candidates") or [])
                  for x in tr.get("evidence") or []]
            out.append((tx, ev or list(self.progs[uid].u.get("evidence") or [])))
        return out

    def _entered_from(self, uid):
        """The other screen programs that XCTL to the unit."""
        return sorted(p.id for p in self.progs.values() if p.id != uid and p.id in self.ex.screen_programs
                      and any(k == "xctl" and t == uid for k, t, _ in p.transfers()))

    def _login_summary(self, c):
        return {"program": c["program"], "screen": c["screen"], "user_id_field": c["user"],
                "password_field": c["password_input"], "user_store": c["store"], "user_record": c["record"],
                "password": c["password"], "role": c["role"], "reaches": c["reached"]}

    def _access(self, p, roles):
        """Per role, the forms reachable from the program the login transfers to under that role's condition."""
        if not roles:
            return []
        by_cond = {r["_cond"]: r for r in roles}
        target_of = {}
        for line, words, guards in p.scan.execs:
            if [w for w in words if w != "CICS"][:1] != ["XCTL"]:
                continue
            c = next((cc for (_, cc) in p.commands if cc.get("line") == line and cc.get("command") == "XCTL"), None)
            target = (c or {}).get("target")
            if target not in self.form_of:
                target = None
            for g in reversed(guards):
                if g["kind"] != "if":
                    continue
                cw = cobol_scan.condition_words(g["cond"])
                if len(cw) == 1 and cw[0] in by_cond:
                    if g["branch"] == "then":
                        target_of[cw[0]] = target
                    else:
                        for other in by_cond:
                            if other != cw[0]:
                                target_of.setdefault(other, target)
                    break
        if not target_of:
            self.ask("access_roles", "access", "auth.json", "/access",
                     f"Which pages may each user type use? The login program {p.id} does not choose its next "
                     f"program by the type's condition names.", None, [p.id], p.u.get("evidence"))
            return []
        access = []
        login_forms = set(self.form_of.get(p.id, []))
        for cond, role in by_cond.items():
            start = self.form_of.get(target_of.get(cond), [])[:1]
            forms, todo = [], list(start)
            while todo:
                f = todo.pop(0)
                if f in forms or f in login_forms:
                    continue
                forms.append(f)
                form = next(x for x in self.forms if x["name"] == f)
                todo += [n["to"] for n in form["navigation"]]
            ops = [e["operation"] for f in forms for e in next(x for x in self.forms if x["name"] == f)["entries"]]
            access.append({"role": role["name"], "forms": forms, "operations": list(dict.fromkeys(ops)),
                           "model_ids": [p.id], "evidence": _ev(p.u.get("evidence")), "decided_by": "discovery"})
        self.ask("access_roles", "access", "auth.json", "/access",
                 "Each user type may use the pages reachable from the program the login transfers to under that "
                 "type's condition (menus and the pages they lead to). Is that the access to enforce?",
                 [{"role": a["role"], "forms": a["forms"]} for a in access], [p.id], p.u.get("evidence"))
        return access

    def _grouping(self):
        login = self.login["program"] if self.login else None
        for r in self.resources:
            # a program running an action on the resource (a sign-on, a payment: no plain CRUD step) keeps its own
            # page, as the login does
            acting = {o["program"] for o in r["operations"] if o["kind"] == "action"}
            programs = sorted({o["program"] for o in r["operations"]} - {login} - acting)
            if len(programs) > 1:
                i = next(k for k, f in enumerate(self.forms) if f["resource"] == r["name"] and f["kind"] != "login")
                self.ask(f"merge_{r['name']}_forms", "grouping", "screens.json", f"/forms/{i}",
                         f"These screen programs act on {r['store']}: do they form one web form with several "
                         f"entries?", {"programs": programs}, programs,
                         [x for o in r["operations"] if o["program"] in programs for x in o["evidence"]])
        for uid, names in self.form_of.items():
            if len(names) > 1:
                i = next(k for k, f in enumerate(self.forms) if f["name"] == names[0])
                self.ask(f"split_{name_of(self.progs[uid].name)}_forms", "grouping", "screens.json", f"/forms/{i}",
                         f"The operations of {uid} act on several resources, so its screen is drafted as one form "
                         f"per resource: is it one page offering all of them?", {"programs": [uid], "forms": names},
                         [uid], self.progs[uid].u.get("evidence"))

    # -- the documents
    def documents(self):
        resources = []
        for i, r in enumerate(self.resources):
            ops = sorted(r["operations"], key=lambda o: (KIND_ORDER.index(o["kind"]), o["name"]))
            evidence = [x for o in ops for x in o["evidence"]]
            resources.append({"name": r["name"], "store": r["store"], "record": r["record"], "key": r["key"],
                              "operations": [{k: v for k, v in o.items() if not k.startswith("_")} for o in ops],
                              "model_ids": sorted({r["store"], r["record"]}), "evidence": _ev(evidence),
                              "decided_by": "discovery-proposal"})
            self.ask(f"name_resource_{r['name']}", "name", "resources.json", f"/resources/{i}/name",
                     f"The resource on {r['store']} is named from the store: what is its name?", r["name"],
                     [r["store"], r["record"]], evidence)
            for j, o in enumerate(ops):
                for k, name, fields in o.get("_ambiguous") or []:
                    self.ask(f"request_{r['name']}_{o['name']}_{name_of(name)}", "other", "resources.json",
                             f"/resources/{i}/operations/{j}/request/{k}/field",
                             f"The input {name} of {o['program']} reaches keys the commands read {r['store']} by "
                             f"(or its paths) that stand for different fields of the record: {', '.join(fields)}. "
                             f"Which field is it?", None, [o["program"], r["store"], *fields], o["evidence"])
                if o.get("_why"):
                    self.ask(f"kind_{r['name']}_{o['name']}", "other", "resources.json",
                             f"/resources/{i}/operations/{j}/kind",
                             f"Is {o['program']} a {o['kind']} of {r['store']}? {o['_why'][0].upper()}{o['_why'][1:]}.",
                             o["kind"], o["model_ids"], o["evidence"])
            if r["key_question"] is not None:
                inside, lengths, ev = r["key_question"]
                self.ask(f"key_{r['name']}", "other", "resources.json", f"/resources/{i}/key",
                         f"The commands on {r['store']} name no key field inside the record {r['record']}"
                         + (f" (keys of {lengths} bytes)" if lengths else "") + ": which field is the key?",
                         r["key"], [r["store"], r["record"]], ev)
        for r in self.job_res:
            ops = sorted(r["operations"], key=lambda o: o["name"])
            resources.append({"name": r["name"], "store": r["store"], "record": r["record"], "key": None,
                              "operations": [{k: v for k, v in o.items() if not k.startswith("_")} for o in ops],
                              "model_ids": sorted({r["store"], r["record"]}),
                              "evidence": _ev([x for o in ops for x in o["evidence"]]), "decided_by": "discovery"})
        for k, r in enumerate(self.table_only):
            if r["key_question"] is not None:
                inside, lengths, ev = r["key_question"]
                i = len(self.resources) + k
                self.ask(f"key_{r['name']}", "other", "entities.json", f"/entities/{i}/primary_key",
                         f"The commands on {r['store']} (a store the operations of "
                         f"{', '.join(sorted({e['unit'] for e in r['effects']}))} reach beside their own, with no "
                         f"resource of its own) name no key field inside the record {r['record']}"
                         + (f" (keys of {lengths} bytes)" if lengths else "") + ": which field is the key?",
                         r["key"], [r["store"], r["record"]], ev)
        for uid, by_key, by_write, effs in getattr(self, "own_store_asks", []):
            self.ask(f"own_store_{name_of(self.progs[uid].name)}", "other", "resources.json", "",
                     f"{uid} reads {by_key} by a key a map input reaches, and in the same request WRITEs {by_write} "
                     f"from its inputs while it only READs the other stores: is its request about {by_key} (its "
                     f"operations on {by_key}, the WRITE of {by_write} in their stores[]), or about {by_write} (a "
                     f"create, the reads in its stores[])? Drafted on {by_key}; answer {{own_store: {by_write}}} to "
                     f"re-run discovery with the other choice.", {"own_store": by_key}, [uid, by_key, by_write],
                     [x for e in effs for x in e["command"].get("evidence") or []])
        for uid in sorted(self.progs):
            prog = self.progs[uid]
            pieces = prog.commarea_pieces()
            if len(pieces) >= 2 and prog.commarea_layout() is None:
                rets = [x for _, c in prog.commands if c.get("command") == "RETURN"
                        and ((c.get("options") or {}).get("COMMAREA") or {}).get("field") for x in c.get("evidence") or []]
                lines = [line for line, (src, _), targets in prog.scan.slices
                         if src in pieces or any(t in pieces for t, _ in targets)]
                ev = [x for line in lines for x in (prog.routine_at(line) or {}).get("evidence") or []] + rets
                self.ask(f"commarea_{name_of(prog.name)}", "other", "resources.json", "",
                         f"{uid} reads its COMMAREA in pieces into {', '.join(pieces)}, but what it returns is not "
                         f"built from the same items at the same places (or a start or length is not a number or "
                         f"LENGTH OF): no COMMAREA layout is drafted, so the backend does not start while an "
                         f"operation names its COMMAREA fields. Proposed: leave it so (correct the program or the "
                         f"model, then re-run discovery).", {"commarea": None, "program": uid},
                         [uid, *pieces], ev or prog.u.get("evidence"))
        for i, n in enumerate(self.not_available):
            self.ask(f"not_available_{name_of(n['program'].split(':', 1)[-1])}", "other", "resources.json",
                     f"/not_available/{i}",
                     f"{n['program']} runs {', '.join(n['commands'])}, which the translation cannot run "
                     f"({n['reason']}): the command stands as a refusal, so a request that reaches it fails with "
                     f"that refusal's error. Keep these operations and forms?",
                     {"keep": True, "operations": n["operations"], "forms": n["forms"]}, n["model_ids"],
                     n["evidence"])
        for i, e in enumerate(self.entities):
            for j, d in enumerate(e["decisions"]):
                self.ask(f"{d['kind']}_{e['table']}_{j + 1}", "other", "entities.json", f"/entities/{i}/decisions/{j}",
                         f"How is {d['field']} ({d['kind']}) stored?", d["choice"], d["model_ids"], d["evidence"])
        if self.login:
            res = self._resource(self.login["store"], self.login["record"])
            for e in self.entities:
                if e["store"] == res["store"]:
                    for c in e["columns"]:
                        if c["field"] == self.login["password"]:
                            c["role"] = "password_hash"
        # about the whole application: cited by a screen or a store, so that no program's bundle shows it
        sid = next((s for f in self.forms for s in f["screens"]), None)
        first = next((p for f in self.forms for p in f["programs"]), None)
        ev = self.progs[first].u.get("evidence") if first else None   # the source text of the first page's program
        about = ([sid], ev or self.ex.screens[sid].get("evidence")) if sid else \
            next((([r["store"]], ev or r["evidence"]) for r in resources), None)
        if about:
            self.ask(APP_NAME, "name", "resources.json", "", "What is the application's name (the API's and the "
                     "web pages' title)? It is proposed from the folder the model was made from.",
                     self.application_name(), *about)
        for i, f in enumerate(self.forms):
            f.pop("_menu", None)
            untitled = f.pop("_untitled", False)
            title_from = (f"its screens show no title, so the title {f['title']!r} is proposed from what the form is "
                          f"(a map name is never shown to users)" if untitled else "its title is the screen's")
            unlabelled = [k["aid"] for k in f["keys"] if k.pop("_proposed", False)]
            if unlabelled:
                title_from += (f"; its screens show no legend for {', '.join(unlabelled)}, so their labels are action "
                               f"words proposed from what they do (a key's own name is never shown: the web form has "
                               f"no function keys)")
            self.ask(f"name_form_{f['name']}", "name", "screens.json", f"/forms/{i}",
                     f"Form {f['name']} ({', '.join(f['programs'])}): its name and field labels are taken from the "
                     f"program and the map (labels without their trailing ':'), {title_from}, and every key only "
                     f"submits the form: confirm or correct them.",
                     {"name": f["name"], "title": f["title"],
                      "labels": {x["name"]: x["label"] for x in f["fields"]},
                      "keys": {k["aid"]: {"label": k["label"], "does": k["does"]} for k in f["keys"]}},
                     f["model_ids"], f["evidence"])
        return {
            "resources.json": {**self.header("resources"), "resources": resources, "messages": self.messages,
                               "left_out": self.left_out, "not_available": self.not_available,
                               "transactions": self.transactions(), "queues": self.queues(),
                               "commareas": self.commareas(), **({"jobs": self.jobs} if self.jobs else {})},
            "entities.json": {**self.header("entities"), "entities": self.entities},
            "screens.json": {**self.header("screens"), "forms": self.forms},
            "auth.json": {**self.header("auth"), **self.auth},
            "decisions.json": {**self.header("decisions"), "approved": False, "questions": self.questions,
                               "approved_hash": None},
        }


def _app_name(folder, source_root):
    """The first folder name that is no generic one, from the model's source folder up, then the export's."""
    for start in ([(folder / source_root)] if source_root else []) + [folder]:
        p = Path(str(start)).resolve()
        for part in [p, *p.parents]:
            if part.name.lower() not in GENERIC_FOLDERS:
                return part.name
    return "application"


# the action word a key's label is proposed as when its screens show no legend for it: discovery drafts every key as
# `submit`, so it continues the conversation (P22: the web form has buttons, not function keys, so a key's own name is
# never its label); the form's name question says so and the judgment or the review gives the label of what it does
PROPOSED_LABEL = "Continue"


def key_label(legend, aid):
    """{label} of a key from its screens' legend, else {label: PROPOSED_LABEL, _proposed: True}."""
    if aid in legend:
        return {"label": legend[aid][0]}
    return {"label": PROPOSED_LABEL, "_proposed": True}


def key_legend(text):
    """[(aid, label)] of a map's key legend text (`ENTER=Sign-on  F3=Exit  PA1=Cancel`): `F<n>` is `PF<n>`."""
    out = []
    key = r"(?:ENTER|CLEAR|PA[1-3]|P?F\d{1,2})"
    # a label is the words after `=` up to the next key's `<key>=` (`F3=Exit F7=Backward`: Exit, then Backward)
    for aid, label in re.findall(rf"\b({key})=([A-Za-z][\w-]*(?: (?!{key}=)[A-Za-z][\w-]*)*)", text):
        if re.match(r"^F\d+$", aid):
            aid = "P" + aid
        out.append((aid, label.strip()))
    return out


def readable_title(kind, resource, name):
    """A readable title for a form whose screens show none (R33: a map name is never a label): what the form is
    (the sign-on, a menu, the form of a resource), else its name in words. Only a proposal: the form's name question
    asks the review to confirm it."""
    if kind == "login":
        return "Sign on"
    if kind == "menu":
        return "Menu"
    words = (resource["name"] if resource else name).replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else "Form"


def clean_label(text):
    """A label as proposed: the map text without the trailing ':' and the runs of spaces around it."""
    label = re.sub(r"\s+", " ", text).strip()
    label = re.sub(r"\s*:$", "", label).strip()
    return label or None


def _columns(rep):
    """The columns of a repeated group that stand on every one of its rows (the others are separate fields)."""
    rows = list(rep.get("rows") or [])
    return [c for c in rep.get("columns") or [] if list(c.get("rows") or rows) == rows
            and len(c.get("names") or []) == len(rows)]


def _role_name(cond, names, value):
    """A role's name from its condition name, without the prefix every condition name of the field shares."""
    parts = [n.split("-") for n in names]
    common = 0
    while len(parts) > 1 and all(len(p) > common + 1 for p in parts) and len({p[common] for p in parts}) == 1:
        common += 1
    n = name_of("-".join(cond.split("-")[common:]))
    return n if n and not n.startswith("n_") else name_of(f"role-{value}")


def _sql(t, f, special):
    length = f.get("length") or t.get("length")
    if special == "occurs" or t.get("t") not in ("text", "decimal", "int"):
        return {"sql": "bytes", "length": length or 1}
    if t["t"] == "text":
        return {"sql": "char", "length": t.get("length") or length or 1}
    if t["t"] == "int":
        bits = t.get("bits") or 32
        return {"sql": "smallint" if bits <= 16 else "integer" if bits <= 32 else "bigint"}
    return {"sql": "decimal", "precision": t.get("precision") or 1, "scale": t.get("scale") or 0}


class EvidenceError(Exception):
    pass


def given_message_values(prog, text, value):
    """D3 values an answer gives for a message of `prog` (a judgment answer's message, or a review's answer to its
    `message_values_<message>` question): [{placeholder, cases[] {when {field, test, value?}, literal, evidence}}] or
    one such object. -> (the values as the documents hold them, with model_ids and evidence, or None; [(where,
    problem)]): each placeholder a {NAME} of the text, each case's field an input map field of the program's screens,
    `test` filled or equals (`value` with equals only), a literal and evidence."""
    items = [value] if isinstance(value, dict) else value
    if not isinstance(items, list) or not items:
        return None, [("", "is a list of {placeholder, cases[] {when {field, test, value?}, literal, evidence}}")]
    holes = set(re.findall(r"\{([^{}]+)\}", text))
    inputs = set(prog.screen_inputs())
    out, problems = [], []
    for k, v in enumerate(items):
        w = f"/{k}"
        if not isinstance(v, dict) or v.get("placeholder") not in holes:
            problems.append((w + "/placeholder", f"names no {{NAME}} of {text!r}"))
            continue
        cases = v.get("cases")
        if not isinstance(cases, list) or not cases:
            problems.append((w + "/cases", "gives no cases (the literal chosen by the input typed)"))
            continue
        ev = []
        for n, c in enumerate(cases):
            cw = f"{w}/cases/{n}"
            when = c.get("when") if isinstance(c, dict) else None
            if not isinstance(when, dict) or set(when) - {"field", "test", "value"}:
                problems.append((cw + "/when", "is {field, test, value?}"))
                continue
            if when.get("field") not in inputs:
                problems.append((cw + "/when/field", f"{when.get('field')} is no input field of {prog.id}'s screens"))
            if when.get("test") not in ("filled", "equals"):
                problems.append((cw + "/when/test", f"{when.get('test')!r} is not filled or equals"))
            if (when.get("test") == "equals") != isinstance(when.get("value"), str):
                problems.append((cw + "/when/value", "a value with equals, and only with it"))
            if not isinstance(c.get("literal"), str):
                problems.append((cw + "/literal", "is not a text"))
            if not isinstance(c.get("evidence"), list) or not c["evidence"] \
                    or not all(isinstance(x, str) and validate.EVIDENCE.match(x) for x in c["evidence"]):
                problems.append((cw + "/evidence", "cites no evidence"))
            else:
                ev += c["evidence"]
        out.append({"placeholder": v["placeholder"],
                    "cases": [{"when": c["when"], "literal": c.get("literal"), "evidence": c.get("evidence")}
                              for c in cases if isinstance(c, dict)],
                    "model_ids": [prog.id], "evidence": list(dict.fromkeys(ev))})
    return (None if problems else out), problems


def _ev(ids):
    """The evidence ids, once each, in order. A malformed id, or none at all where the contract needs one, is an
    error (the model export is not as codemap writes it): never dropped silently."""
    out = []
    for x in ids or []:
        if not (isinstance(x, str) and validate.EVIDENCE.match(x)):
            raise EvidenceError(f"malformed evidence id {x!r} in the model export")
        if x not in out:
            out.append(x)
    if not out:
        raise EvidenceError("an entry has no evidence in the model export")
    return out


def write_drafts(design, docs):
    """<design>/draft/{resources,entities,screens,auth}.json and <design>/decisions.json."""
    design = Path(design)
    (design / "draft").mkdir(parents=True, exist_ok=True)
    for name, doc in docs.items():
        path = design / name if name == "decisions.json" else design / "draft" / name
        path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", help="the codemap model export folder")
    ap.add_argument("--project", help="the converted project's package folder (handlers.py, screen_layouts.py); "
                    "COBOL source only")
    ap.add_argument("--design", help="the design folder; drafts go to <design>/draft")
    ap.add_argument("--batch-project", help="the converted batch project's package folder (batch.py and its "
                    "PROGRAMS: the programs a submitted job's steps may run); without it every program step is "
                    "refused, with a question")
    args = ap.parse_args(argv)
    missing = [f"--{k}" for k in ("model", "project", "design") if not getattr(args, k)]
    if not args.model or not args.design:
        print(f"NEED_SETTINGS: {', '.join(missing)}")
        return 2
    design = Path(args.design)
    existing = design / "decisions.json"
    if existing.exists():
        try:
            old = json.loads(existing.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
        answered = [q.get("id") for q in old.get("questions") or [] if q.get("answer") is not None]
        if answered or old.get("approved"):
            print(f"decisions.json: already holds answers ({', '.join(map(str, answered)) or 'approved'}); "
                  f"discovery would overwrite them: move it away first")
            return 1
    placed = sorted((design / "judgment").glob("*.json")) if (design / "judgment").exists() else []
    if placed:
        print(f"judgment: {len(placed)} judgment answers are placed in {design / 'judgment'}; discovery would "
              f"overwrite the drafts they changed: move the folder (and decisions.json) away first")
        return 1
    import java_model  # noqa: E402 (it imports this module)
    try:
        ex = Export(args.model)
        source = java_model.source_of(ex)
        if source == "cobol":
            if not args.project:
                print(f"NEED_SETTINGS: {', '.join(missing)}")
                return 2
            pr = Project(args.project)
            batch = BatchProject(args.batch_project) if args.batch_project else None
    except InputError as e:
        print(f"{e.what}: {e}")
        return 2
    # the source is read from the model: the rule set node 3 applies follows this line
    print(f"SOURCE: {source}")
    if source == "java":
        import java_discover  # noqa: E402
        try:
            docs = java_discover.JavaDiscovery(ex, design).run()
        except EvidenceError as e:
            print(f"evidence: {e}")
            return 1
        ops = sum(len(r["operations"]) for r in docs["resources.json"]["resources"])
        print(f"DISCOVERED: {len(docs['resources.json']['resources'])} resources, {ops} operations, "
              f"{len(docs['entities.json']['entities'])} entities, {len(docs['screens.json']['forms'])} forms, "
              f"{len(docs['decisions.json']['questions'])} questions")
    else:
        d = Discovery(ex, pr, batch=batch)
        try:
            d.run()
            docs = d.documents()
        except EvidenceError as e:
            print(f"evidence: {e}")
            return 1
        write_drafts(design, docs)
        ops = sum(len(r["operations"]) for r in docs["resources.json"]["resources"])
        login = docs["auth.json"]["login"]
        print(f"DISCOVERED: {len(docs['resources.json']['resources'])} resources, {ops} operations, "
              f"{len(docs['screens.json']['forms'])} forms, login {login['program'] if login else 'none'}, "
              f"{len(docs['decisions.json']['questions'])} questions")
    problems = validate.validate(design / "draft", validate.Model(args.model), draft=True)
    for line in problems:
        print(line)
    if problems:
        return 1
    print("VALID: 5 documents (draft)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
