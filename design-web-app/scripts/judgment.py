"""The judgment bundles: what the model (LLM) is asked about one screen program, and how its answer is checked and
merged into the drafts. next.py builds a bundle (Design.bundle), place.py places an answer (Placement).

A bundle is one program: its source text (the export's items), the evidence ids of its unit with their lines, its
screens' fields and COMMAREA fields, the draft entries that are its own (its operations and their resources, its
form, its messages, the login when it is the login program) and the open questions about them. The questions the
answer settles are the judgment's (`questions`): a resource's name or key, an operation's kind, the program's form
(name, title, labels, keys), the merge of several programs' forms, the program's messages (keep or drop each, its
condition, where it comes back). Every other question about the program (the login, the access per role, blocked
commands, menu options, table decisions) is shown (`for_review`) and stays for the person.

The answer (references/answer.md) settles each of its questions or hands it to the review, gives every operation
of the program its conversation, adds the program's data-entry rules and may ask new questions. Placement checks it
whole (every problem at once), merges it into a copy of the drafts and validates them as `validate.py --draft`
does; only then are the drafts written. A rule whose check reads a store or depends on stored data is refused: it
stays on the server (business logic), never a client rule.

References in an answer use the names the bundle shows (the drafts as they are); `name` keys give the new names.
Nothing here knows an application: every name comes from the model and the drafts.
"""
import copy
import json
import re
from pathlib import Path

import cobol_scan
import discover
import java_judgment
import java_model
import validate

DOCS = ["resources.json", "entities.json", "screens.json", "auth.json"]
JUDGED = "judgment"
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
AID = re.compile(r"^(ENTER|CLEAR|PF([1-9]|1[0-9]|2[0-4])|PA[1-3])$")
OP_KINDS = ["list", "create", "read", "update", "delete", "action"]
RULE_KINDS = ["required", "length", "numeric", "decimal", "date", "in", "range", "pattern", "custom"]
SERVER_ONLY = "server only, message shown as returned"     # a custom rule: the program's own check, not the client's
KEY_DOES = ["submit", "entry", "navigate", "back", "exit", "clear", "page_next", "page_previous"]
QUESTION_KINDS = ["grouping", "name", "login", "rule", "condition", "conversation", "access", "other"]
ANSWER_KEYS = {"program", "resources", "operations", "merge", "form", "messages", "rules", "row_actions", "filters",
               "questions", "review", "login"}
# how a login program may transform the typed password before comparing it (auth.json login.compare_as), and the
# intrinsic function its lines must name for it
COMPARE_AS = {"as_is": None, "upper": "UPPER-CASE", "lower": "LOWER-CASE", "trim_right": "TRIM", "trim_left": "TRIM",
              "trim": "TRIM"}


def is_message_values(q):
    """A D3 question (discover: message_values_<message>): the literal of a {NAME} the input typed does not choose."""
    t = tokens_of(q["path"])
    return q["kind"] == "other" and q["document"] == "resources.json" and len(t) == 2 and t[0] == "messages" \
        and isinstance(q.get("proposal"), dict) and "placeholder" in q["proposal"]


class Unreadable(Exception):
    pass


def safe(uid):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", uid)


def tokens_of(path):
    return [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]] if path else []


def resolve(doc, path):
    node = doc
    for t in tokens_of(path):
        if isinstance(node, list):
            if not t.isdigit() or int(t) >= len(node):
                return None
            node = node[int(t)]
        elif isinstance(node, dict):
            if t not in node:
                return None
            node = node[t]
        else:
            return None
    return node


def find_path(node, target, path=""):
    """The JSON pointer of the object `target` (by identity) inside node, or None."""
    if node is target:
        return path
    if isinstance(node, dict):
        items = node.items()
    elif isinstance(node, list):
        items = enumerate(node)
    else:
        return None
    for k, v in items:
        if isinstance(v, (dict, list)):
            got = find_path(v, target, f"{path}/{str(k).replace('~', '~0').replace('/', '~1')}")
            if got is not None:
                return got
    return None


def retitle(forms, form, title):
    """The form's new title; the navigation items to it that show its old title (a transfer's item, which discovery
    labels with the title of the form it opens) follow it (R33)."""
    for g in forms:
        for n in g.get("navigation") or []:
            if n["to"] == form["name"] and n.get("option") is None and n["label"] == form["title"]:
                n["label"] = title
    form["title"] = title


def dedupe(xs):
    out = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out


# ------------------------------------------------------------------------------------------- the design folder

class Design:
    """The drafts and decisions.json of a design folder, the model export, and the answers placed so far."""

    def __init__(self, design, model):
        self.dir = Path(design)
        self.docs = {}
        for name in DOCS:
            self.docs[name] = self._read(self.dir / "draft" / name)
        self.docs["decisions.json"] = self._read(self.dir / "decisions.json")
        if self.docs["decisions.json"].get("approved"):
            raise Unreadable("decisions.json is approved: the drafts are no longer judged")
        try:
            self.ex = discover.Export(model)
            self.model = validate.Model(model)
        except (discover.InputError, validate.ModelError) as e:
            raise Unreadable(f"model: {e}")
        self._progs = {}
        # a Java model: the bundles are web classes (java_judgment, the page variant)
        self.java = java_model.source_of(self.ex) == "java"
        self.jw = java_judgment.JavaBundles(self) if self.java else None

    @staticmethod
    def _read(path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise Unreadable(f"{path} not found (run discover.py first)")
        except (OSError, ValueError) as e:
            raise Unreadable(f"cannot read {path}: {e}")

    def save(self):
        for name in DOCS:
            (self.dir / "draft" / name).write_text(json.dumps(self.docs[name], indent=1, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
        (self.dir / "decisions.json").write_text(
            json.dumps(self.docs["decisions.json"], indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # -- what has been judged
    def placed(self):
        out = {}
        folder = self.dir / JUDGED
        for f in sorted(folder.glob("*.json")) if folder.exists() else []:
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                raise Unreadable(f"cannot read {f}")
            out[rec.get("program")] = rec
        return out

    def record(self, program, rec):
        folder = self.dir / JUDGED
        folder.mkdir(exist_ok=True)
        (folder / (safe(program) + ".json")).write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n",
                                                         encoding="utf-8")

    # -- lookups in the drafts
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

    def ops(self):
        return [(r, o) for r in self.R["resources"] for o in r["operations"]]

    def ref(self, op):
        for r, o in self.ops():
            if o is op:
                return f"{r['name']}.{o['name']}"
        return None

    def op_by_ref(self, ref):
        for r, o in self.ops():
            if f"{r['name']}.{o['name']}" == ref:
                return r, o
        return None, None

    def ops_of(self, p):
        return [(r, o) for r, o in self.ops() if o["program"] == p]

    def form_of(self, p):
        return next((f for f in self.S["forms"] if p in f["programs"]), None)

    def form_by_name(self, name):
        return next((f for f in self.S["forms"] if f["name"] == name), None)

    def messages_of(self, p):
        return [m for m in self.R["messages"] if m["program"] == p]

    def target_op(self, q):
        """The operation a question's path points into (/resources/<i>/operations/<j>/...), or None."""
        t = tokens_of(q["path"])
        return resolve(self.R, f"/resources/{t[1]}/operations/{t[3]}") \
            if len(t) > 3 and t[0] == "resources" and t[2] == "operations" else None

    def target_param(self, q):
        """The call parameter a param_* question's path points at (.../call/params/<k>/from), or None."""
        t = tokens_of(q["path"])
        return resolve(self.R, "/" + "/".join(t[:7])) if len(t) > 6 and t[4:6] == ["call", "params"] else None

    def programs(self):
        """The programs the judgment is asked about, in the order of the forms, then of the operations (Java: the
        web classes, front controllers first)."""
        if self.java:
            return self.jw.programs()
        out = []
        for f in self.S["forms"]:
            out += [p for p in f["programs"] if p not in out]
        out += [o["program"] for _, o in self.ops() if o["program"] not in out]
        return out

    def screens_of(self, p):
        return sorted(self.model.unit_screens.get(p, ()))

    def program(self, p):
        if p not in self._progs:
            self._progs[p] = discover.Program(self.ex, p)
        return self._progs[p]

    # -- questions
    def target(self, q):
        return resolve(self.docs.get(q["document"]), q["path"])

    def role(self, q):
        """What part of an answer settles the question, or None (the question stays for the review)."""
        t = tokens_of(q["path"])
        doc, kind = q["document"], q["kind"]
        if kind == "condition" and doc == "resources.json" and len(t) == 2 and t[0] == "messages":
            return "messages"
        if kind == "grouping":
            return "merge"
        if kind == "name" and doc == "resources.json" and len(t) == 3 and t[0] == "resources" and t[2] == "name":
            return "resource_name"
        if kind == "name" and doc == "screens.json" and len(t) == 2 and t[0] == "forms":
            return "form"
        if kind == "other" and doc == "resources.json" and len(t) == 5 and t[0] == "resources" \
                and t[2] == "operations" and t[4] == "kind":
            return "kind"
        if kind == "other" and doc == "resources.json" and len(t) == 3 and t[0] == "resources" and t[2] == "key":
            return "key"
        if is_message_values(q):
            return "message_values"
        return None

    def owner(self, q, role):
        """The entry a judgment question is about: a message, the grouping's programs, a resource, a form, an op."""
        t = tokens_of(q["path"])
        if role in ("resource_name", "key"):
            return resolve(self.R, f"/resources/{t[1]}")
        if role == "kind":
            return resolve(self.R, f"/resources/{t[1]}/operations/{t[3]}")
        return self.target(q)

    def grouping_programs(self, q):
        prop = q.get("proposal") if isinstance(q.get("proposal"), dict) else {}
        progs = prop.get("programs") if isinstance(prop.get("programs"), list) else None
        return [p for p in (progs or q["model_ids"]) if p in self.model.units]

    def questions_for(self, p):
        """(judgment questions [(question, role)], questions for the review) about program p."""
        mine, review = [], []
        own_ops = [o for _, o in self.ops_of(p)]
        for q in self.D["questions"]:
            role = self.role(q)
            ent = self.owner(q, role) if role else None
            if role in ("messages", "message_values"):
                hit = isinstance(ent, dict) and ent.get("program") == p
            elif role == "merge":
                hit = p in self.grouping_programs(q)
            elif role in ("resource_name", "key"):
                hit = isinstance(ent, dict) and any(o in ent.get("operations", []) for o in own_ops)
            elif role == "form":
                hit = isinstance(ent, dict) and p in ent.get("programs", []) and p in q["model_ids"]
            elif role == "kind":
                hit = any(ent is o for o in own_ops)
            else:
                hit = False
            if hit:
                mine.append((q, role))
            elif p in q["model_ids"]:
                review.append(q)
        return mine, review

    # -- the program's source facts
    def evidence_of(self, p):
        """ev id -> {lines, what} for every evidence id of the unit that names lines."""
        out = {}

        def walk(node):
            if isinstance(node, dict):
                ev = node.get("evidence")
                lines = node.get("lines") or ([node["line"], node["line"]] if isinstance(node.get("line"), int)
                                              else None)
                if isinstance(ev, list) and lines:
                    what = node.get("id") or node.get("text") or node.get("expr") or node.get("test") \
                        or node.get("command") or node.get("store") or node.get("name")
                    for x in ev:
                        if isinstance(x, str) and x not in out:
                            out[x] = {"lines": list(lines), "what": what}
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(self.ex.units[p])
        return out

    def commarea(self, p):
        roots = set()
        for r in self.ex.units[p].get("routines") or []:
            for c in r.get("commands") or []:
                opt = (c.get("options") or {}).get("COMMAREA")
                if isinstance(opt, dict) and opt.get("field"):
                    roots.add(opt["field"])
        ids = set()
        for root in roots:
            ids.add(root)
            ids |= self.ex.all_fields(root)
        return [{"id": i, "name": self.ex.fields[i]["name"]} for i in sorted(ids) if i in self.ex.fields]

    # -- the bundle
    def bundle(self, p):
        if self.java:
            return self.jw.bundle(p)
        u = self.ex.units[p]
        mine, review = self.questions_for(p)
        form = self.form_of(p)
        ops = self.ops_of(p)
        resources = []
        for r, o in ops:
            e = next((x for x in resources if x["name"] == r["name"]), None)
            if e is None:
                e = {k: r[k] for k in ("name", "store", "record", "key", "decided_by")}
                e["operations"] = []
                resources.append(e)
            e["operations"].append(o)
        login = self.A.get("login")
        screens = []
        for sid in self.screens_of(p):
            s = self.ex.screens[sid]
            screens.append({"id": sid, "fields": [
                {k: f.get(k) for k in ("name", "row", "col", "length", "input", "attributes", "initial")
                 if f.get(k) is not None} for f in s.get("fields") or []]})
        return {
            "status": "BUNDLE", "program": p, "name": u.get("name"), "file": u.get("file"), "lines": u.get("lines"),
            "contract": "references/answer.md",
            "source": self.ex.source(p),
            "evidence": self.evidence_of(p),
            "screens": screens,
            "commarea": self.commarea(p),
            "stores": u.get("stores") or [],
            "typed_confirm": self.program(p).typed_confirm(),
            "drafts": {"resources": resources, "form": form, "messages": self.messages_of(p),
                       "jobs": [j for j in self.R.get("jobs") or [] if any(o.get("job") == j["name"] for _, o in ops)],
                       "login": login if login and login.get("program") == p else None,
                       "claims": self.A.get("claims") or [],
                       "not_available": [n for n in self.R["not_available"] if n["program"] == p]},
            "questions": [dict(q, settles=role) for q, role in mine],
            "for_review": review,
            "answer_template": self.template(p, mine, form, ops),
        }

    def template(self, p, mine, form, ops):
        a = {"program": p}
        res = [(q, self.owner(q, role)) for q, role in mine if role in ("resource_name", "key")]
        if res:
            a["resources"] = []
            for q, r in res:
                e = next((x for x in a["resources"] if x["resource"] == r["name"]), None)
                if e is None:
                    e = {"resource": r["name"], "name": r["name"], "evidence": []}
                    a["resources"].append(e)
                if self.role(q) == "key":
                    e["key"] = r["key"]
        a["operations"] = []
        for r, o in ops:
            e = {"operation": f"{r['name']}.{o['name']}", "name": o["name"], "kind": o["kind"],
                 "conversation": {"exchanges": [{"aid": "ENTER", "fields_from": [], "state_from": [],
                                                 "ends_when": "<what ends the step>"}],
                                  "result": {"fields": [], "message": None, "info_message": None, "next": None,
                                             "state_to": []}},
                 "evidence": []}
            if o.get("job"):
                e["job"] = o["job"]
            if o["kind"] == "list":
                e["paging"] = {"page_size": 0, "order": [], "cursor_keys": [], "next_from": [], "previous_from": []}
                e["conversation"]["result"]["rows"] = {"list": "<list>", "columns": []}
            a["operations"].append(e)
        merge = next((q for q, role in mine if role == "merge"), None)
        if merge:
            a["merge"] = {"question": merge["id"], "merge": True, "name": "<form name>", "title": "<title>",
                          "why": "", "evidence": []}
        if form is not None and any(role == "form" for _, role in mine):
            screens = set(self.screens_of(p))
            a["form"] = {"name": form["name"], "title": form["title"],
                         "labels": {f["name"]: f["label"] for f in form["fields"] if f["screen"] in screens},
                         "keys": {k["aid"]: {"label": k["label"], "does": k["does"], "target": k["target"]}
                                  for k in self.keys_of(form, p)},
                         "evidence": []}
        if any(role == "messages" for _, role in mine):
            a["messages"] = [{"id": m["id"], "keep": True, "condition": "", "operations": m["operations"],
                              "forms": m["forms"], "evidence": []} for m in self.messages_of(p)]
        a["rules"] = []
        if form is not None and any(c["input"] for lst in form["lists"] if lst["screen"] in set(self.screens_of(p))
                                    for c in lst["columns"]):
            a["row_actions"] = []
        if form is not None and form["lists"] and any(o["kind"] == "list" and o["request"] for _, o in ops):
            a["filters"] = []
        a["questions"] = []
        a["review"] = []
        login = self.A.get("login")
        if login and login.get("program") == p:
            a["login"] = {"compare_as": {"transform": "as_is", "lines": {"from": 0, "to": 0}, "evidence": []}}
        return a

    def keys_of(self, form, p):
        screens = set(self.screens_of(p))
        return [k for k in form["keys"]
                if k.get("screen") in screens or (k.get("screen") is None and form["programs"] == [p])]

    def fields_of(self, form, p):
        """Names of the form's fields and list columns on p's screens."""
        screens = set(self.screens_of(p))
        out = [f["name"] for f in form["fields"] if f["screen"] in screens]
        for lst in form["lists"]:
            if lst["screen"] in screens:
                out += [c["name"] for c in lst["columns"]]
        return dedupe(out)


# ------------------------------------------------------------------------------------------- stored data

def file_routines(design, p):
    """(runs_file(routine id), routines by id): whether a paragraph runs a file command, itself or through the
    paragraphs it performs."""
    routines = {r["id"]: r for r in design.ex.units[p].get("routines") or []}

    def runs_file(rid, seen=()):
        r = routines.get(rid)
        if not r or rid in seen:
            return False
        if any(c.get("command") in discover.FILE_COMMANDS and str(c.get("target") or "").startswith("file:")
               for c in r.get("commands") or []):
            return True
        return any(runs_file(k.get("target"), seen + (rid,)) for k in r.get("calls") or [])
    return runs_file, routines


def message_moves(design, p, message):
    """The lines where p moves the message's text into its field."""
    prog = design.program(p)
    return sorted(line for text, line, _ in prog.lits.get(message.get("field"), []) if text == message["text"])


def stored_data(design, p, lines, message):
    """Why a check at `lines` of p reads a store or depends on stored data: a list of reasons, empty when it does
    not. The lines run a file command, or perform a paragraph that runs one, or name a field of a record a file
    command reads or writes, or a file command's response field; or they name a field the program fills from a
    record it read, or sets in a branch that tests such a record, before the check ("before": earlier in the same paragraph and not in another branch of an IF or
    EVALUATE, through a paragraph performed there, or before every PERFORM of the check's paragraph). Where the
    check stands does not decide (P18): a check of typed input after a file command is still a data-entry check (the
    client may then show its failure before a record error the program would have shown first, as S20). The reading
    follows the text order of the paragraphs, not loops."""
    ex, prog = design.ex, design.program(p)
    u = ex.units[p]
    runs_file, routines = file_routines(design, p)
    file_cmds = prog.file_commands()
    reasons = []
    a, b = lines
    for r, c in file_cmds:
        if a <= (c.get("line") or 0) <= b:
            reasons.append(f"line {c['line']} runs {c['command']} on {c['target']}")
    for r in routines.values():
        for k in r.get("calls") or []:
            if a <= (k.get("line") or 0) <= b and runs_file(k.get("target")):
                reasons.append(f"line {k['line']} performs {k['target'].split('#')[-1]}, which runs a file command")
    stored, read = {}, set()
    for r, c in file_cmds:
        opts = c.get("options") or {}
        for k in ("INTO", "FROM", "SET"):
            fid = (opts.get(k) or {}).get("field") if isinstance(opts.get(k), dict) else None
            if fid and fid in ex.fields:
                for x in {fid} | ex.all_fields(fid) | ex.all_fields(ex.record_of(fid)):
                    if x in ex.fields:
                        stored[ex.fields[x]["name"].upper()] = f"a field of the record {c['command']} reads or writes"
                        if k != "FROM":
                            read.add(x)
        for k in ("RESP", "RESP2"):
            fid = (opts.get(k) or {}).get("field") if isinstance(opts.get(k), dict) else None
            if fid and fid in ex.fields:
                stored[ex.fields[fid]["name"].upper()] = f"the response of {c['command']}"
    code = [(n, t) for n, t in cobol_scan.code_lines(ex.source(p), cobol_scan.source_format(u), u.get("file")) if a <= n <= b]
    named = set()
    for kind, text, n in cobol_scan.tokens(code):
        if kind == "word" and text in stored and text not in named:
            named.add(text)
            reasons.append(f"line {n} names {text}, {stored[text]}")
    # the names the check reads: its conditions and the sources of its moves (what it only writes, e.g. its error
    # flag or message, is no input of it)
    words = {w[1] for arm, x in prog.scan.arms.items() if x.get("conds") and x["conds"][0]
             and a <= x["conds"][0][0][2] <= b for w in [*(v for c in x["conds"] for v in c), *(x.get("subject") or [])]}
    for line, src, _ in prog.scan.moves:
        if a <= line <= b:
            ids = [src[1]] if src[0] == "id" else list(src[1]) if src[0] == "fn" else \
                [x[1] for x in src[1] if x[0] in ("id", "fid")] if src[0] == "string" else []
            words |= {ex.fields[x]["name"].upper() for x in ids if x in ex.fields}

    def tests_stored(line):
        """The statement at `line` stands in a branch whose condition names a stored field (a comparison with the
        record read, a response)."""
        for arm in prog.scan.branches.get(line, ()):
            x = prog.scan.arms.get(arm) or {}
            toks = [w for c in x.get("conds") or [] for w in c] + list(x.get("subject") or [])
            if any(w[1] in stored for w in toks):
                return True
        return False
    # what the program fills from stored data: a read record's field moved into another field, or a field moved or
    # a condition set in a branch testing stored data ({line: names})
    fills = []
    for line, src, targets in prog.scan.moves:
        if (src[0] == "id" and src[1] in read) or tests_stored(line):
            fills.append((line, {ex.fields[x]["name"].upper() for x in targets if x in ex.fields}))
    for line, names in prog.scan.sets:
        if tests_stored(line):
            fills.append((line, set(names)))

    def filled(names):
        return sorted(set(names) & words)

    def filled_before(rid, line, seen=()):
        r = routines.get(rid)
        if not r or rid in seen:
            return []
        lo, hi = r.get("lines") or (0, 0)

        def before(n):
            return lo <= n < line and not prog.scan.exclusive(n, line)
        names = [x for n, targets in fills if before(n) for x in filled(targets)]
        for k in r.get("calls") or []:
            if before(k.get("line") or 0):
                callee = routines.get(k.get("target")) or {}
                c0, c1 = callee.get("lines") or (0, 0)
                names += [x for n, targets in fills if c0 <= n <= c1 for x in filled(targets)]
        sites = [(c["id"], k.get("line") or 0) for c in routines.values() for k in c.get("calls") or []
                 if k.get("target") == rid]
        if sites:
            found = [set(filled_before(s, n, seen + (rid,))) for s, n in sites]
            if all(found):
                names += sorted(set.intersection(*found))
        return sorted(set(names))

    first = prog.routine_at(a)
    for name in (filled_before(first["id"], a) if first else []):
        reasons.append(f"the check names {name}, which the program fills from a record it read (or by comparing with "
                       f"it) before the check (the check runs on stored data)")
    return reasons


def reached_by(design, p, line, ops):
    """(opRefs, keys not derived): the opRefs of ops (p's operations, [(ref, operation)]) whose exchanges reach
    the paragraph holding `line`: for each exchange's key, the paragraphs the program performs in the branch that
    tests that key (WHEN DFH<key>), and those they perform. A key the program tests no WHEN branch for (e.g. an
    IF EIBAID program, or none at all) cannot be derived: it is listed, never guessed."""
    prog = design.program(p)
    u = design.ex.units[p]
    _, routines = file_routines(design, p)
    target = prog.routine_at(line)
    if target is None:
        return [], []
    text = [(n, t) for n, t in cobol_scan.code_lines(design.ex.source(p), cobol_scan.source_format(u), u.get("file")) if t.strip()]
    code = [n for n, _ in text]

    def closure(starts, fall=False):
        """The paragraphs performed from starts (a PERFORM returns: no fall-through, except from the entry)."""
        out, todo = set(), list(starts)
        while todo:
            rid = todo.pop()
            if rid in out or rid not in routines:
                continue
            out.add(rid)
            todo += [k.get("target") for k in routines[rid].get("calls") or []]
            if fall and routines[rid].get("falls_into"):
                todo.append(routines[rid]["falls_into"])
        return out

    def reaches(aid):
        keys = [k for k in u.get("keys") or [] if k.get("aid") == aid and str(k.get("test") or "").startswith("WHEN")]
        if not keys:
            return None
        found = False   # a key branch the reading could follow
        for k in keys:
            r = routines.get(k.get("routine"))
            if r is None:
                continue
            lo, hi = r.get("lines") or (0, 0)
            test = re.compile(r"\b" + r"\s+".join(map(re.escape, k["test"].upper().split())) + r"\b")
            at = next((n for n, t in text if lo <= n <= hi and test.search(t.upper())), None)
            if at is None:
                continue
            body = next((n for n in code if n > at), None)
            branch = (prog.scan.branches.get(body) or ())[-1:] if body else ()
            if not branch:
                continue          # the test line is there but its branch is not read: not derived
            found = True
            g = branch[0]
            if target is r and g in prog.scan.branches.get(line, ()):
                return True
            starts = [c.get("target") for c in r.get("calls") or [] if g in prog.scan.branches.get(c.get("line"), ())]
            if target["id"] in closure(starts):
                return True
        return False if found else None

    out, unknown = [], []
    for ref, o in ops:
        conv = o.get("conversation") or {}
        aids = [x["aid"] for x in conv.get("exchanges") or []]
        aids += [x["aid"] for x in ((o.get("paging") or {}).get("next_exchange"),
                                    (o.get("paging") or {}).get("previous_exchange")) if x]
        got = [(aid, reaches(aid)) for aid in dedupe(aids)]
        unknown += [aid for aid, r in got if r is None and aid not in unknown]
        if any(r for _, r in got):
            out.append(ref)
    return out, unknown


# ------------------------------------------------------------------------------------------- placing an answer

class Placement:
    """Check one answer against the drafts and merge it in (Design.docs changes only when there is no problem)."""

    def __init__(self, design, answer):
        self.d = design
        self.a = answer
        self.problems = []
        self.settled = []
        self.reviewed = []
        self.new_questions = []

    def bad(self, where, text):
        self.problems.append(f"{where}: {text}")

    def evidence(self, where, ev, unit=None):
        if not isinstance(ev, list) or not ev:
            self.bad(where, "cites no evidence")
            return
        own = self.d.evidence_of(unit) if unit else None
        for i, x in enumerate(ev):
            if not isinstance(x, str) or x not in self.d.model.evidence:
                self.bad(f"{where}/{i}", f"unknown evidence id {x}")
            elif own is not None and x not in own:
                self.bad(f"{where}/{i}", f"{x} is no evidence of {unit}")

    def name(self, where, v):
        if not isinstance(v, str) or not NAME.match(v):
            self.bad(where, f"{v!r} is not a name (lower case letters, digits and _, starting with a letter)")
            return False
        return True

    # -------------------------------------------------------------------------------------- run
    def run(self):
        a = self.a
        if not isinstance(a, dict):
            self.bad("answer", "is not a JSON object")
            return self.problems
        for k in a:
            if k not in ANSWER_KEYS:
                self.bad(f"answer/{k}", "is not a key of the answer (references/answer.md)")
        p = a.get("program")
        if p not in self.d.programs():
            self.bad("answer/program", f"{p} is not a program the drafts ask about")
            return self.problems
        if p in self.d.placed():
            self.bad("answer/program", f"the answer for {p} is already placed (design/{JUDGED}/{safe(p)}.json)")
            return self.problems
        self.p = p
        self.mine, self.for_review = self.d.questions_for(p)
        self.form = self.d.form_of(p)
        self.own_ops = self.d.ops_of(p)
        self.own_msgs = {m["id"]: m for m in self.d.messages_of(p)}
        self.old_refs = {id(o): f"{r['name']}.{o['name']}" for r, o in self.d.ops()}
        self.form_objs = {f["name"]: f for f in self.d.S["forms"]}
        self.anchors = self._anchors()
        self.moved = {}

        reviewed = self.check_review(a.get("review", []))
        res = self.check_resources(a.get("resources", []), reviewed)
        ops = self.check_operations(a.get("operations", []), reviewed)
        merge = self.check_merge(a.get("merge"), reviewed)
        form = self.check_form(a.get("form"), reviewed, merge)
        msgs = self.check_messages(a.get("messages", []), reviewed)
        kept = {m for m in self.own_msgs if not (msgs and msgs.get(m, {}).get("keep") is False)}
        # the first lines of this program's checks, when it shows only its first failure (one chain): the WHENs of
        # those checks are no condition of the checks after them (Program.guard_conditions)
        chained = frozenset(r["lines"]["from"] for r in a.get("rules") or []
                            if isinstance(r, dict) and isinstance(r.get("lines"), dict)
                            and isinstance(r["lines"].get("from"), int)) \
            if isinstance(a.get("form"), dict) and a["form"].get("first_failure_only") is True else frozenset()
        self.filled = self.never_blank(a)
        rules = self.check_rules(a.get("rules", []), kept, chained)
        actions = self.check_row_actions(a.get("row_actions", []))
        filters = self.check_filters(a.get("filters", []), a.get("rules", []))
        questions = self.check_questions(a.get("questions", []))
        login = self.check_login(a.get("login"))
        for q, role in self.mine:
            if q["id"] not in reviewed and q["id"] not in self.settled:
                self.bad("answer", f"question {q['id']} ({role}) is neither settled nor left for review")
        if self.problems:
            return self.problems

        self.apply_resources(res)
        self.apply_operations(ops)
        if merge:
            self.apply_merge(merge)
        if form:
            self.apply_form(form)
        if msgs:
            self.apply_messages(msgs)
        made = self.apply_rules(rules)
        self.apply_row_actions(actions)
        self.apply_filters(filters)
        if login:
            self.d.A["login"]["compare_as"] = login
        self.rename()
        self.apply_questions(questions, made, reviewed)
        self.ask_unmapped_selections(actions)
        self.decided()
        problems = validate.validate_documents(self.d.docs, self.d.model, draft=True)
        self.problems += [f"after placing, the drafts do not validate: {x}" for x in problems]
        return self.problems

    def _anchors(self):
        out = {}
        for q in self.d.D["questions"]:
            doc = self.d.docs.get(q["document"])
            toks = tokens_of(q["path"])
            nodes = [doc]
            for t in toks:
                nxt = resolve(nodes[-1], "/" + t.replace("~", "~0").replace("/", "~1"))
                if nxt is None:
                    break
                nodes.append(nxt)
            i = max(k for k, n in enumerate(nodes) if isinstance(n, dict))
            out[q["id"]] = (q["document"], nodes[i], toks[i:])
        return out

    # -------------------------------------------------------------------------------------- checks
    def asked(self, role, owner=None):
        for q, r in self.mine:
            if r == role and (owner is None or self.d.owner(q, r) is owner):
                return q
        return None

    def check_review(self, review):
        out = {}
        if not isinstance(review, list):
            self.bad("answer/review", "is not a list")
            return out
        ids = {q["id"] for q, _ in self.mine} | {q["id"] for q in self.for_review}
        for i, x in enumerate(review):
            w = f"answer/review/{i}"
            if not isinstance(x, dict) or x.get("question") not in ids:
                self.bad(w, f"{x.get('question') if isinstance(x, dict) else x} is no question of the bundle")
                continue
            if not isinstance(x.get("why"), str) or not x["why"].strip():
                self.bad(w + "/why", "says not why the question is left for review")
            out[x["question"]] = x
        self.reviewed = list(out)
        return out

    def settle(self, q, reviewed, where):
        if q["id"] in reviewed:
            self.bad(where, f"settles question {q['id']}, which the answer also leaves for review")
            return
        if q["id"] not in self.settled:
            self.settled.append(q["id"])

    def check_resources(self, items, reviewed):
        out = []
        if not isinstance(items, list):
            self.bad("answer/resources", "is not a list")
            return out
        own = {id(r): r for r, _ in self.own_ops}
        for i, x in enumerate(items):
            w = f"answer/resources/{i}"
            r = next((r for r in own.values() if isinstance(x, dict) and r["name"] == x.get("resource")), None)
            if r is None:
                self.bad(w + "/resource", f"{x.get('resource') if isinstance(x, dict) else x} is no resource of "
                                          f"{self.p}'s operations")
                continue
            q = self.asked("resource_name", r)
            if "name" in x and self.name(w + "/name", x["name"]):
                if q:
                    self.settle(q, reviewed, w + "/name")
                elif x["name"] != r["name"]:
                    self.bad(w + "/name", f"resource {r['name']} is already named; the answer cannot rename it")
                if any(o is not r and o["name"] == x["name"] for o in self.d.R["resources"]):
                    self.bad(w + "/name", f"another resource is named {x['name']}")
            if "key" in x:
                qk = self.asked("key", r)
                if not qk:
                    self.bad(w + "/key", f"the key of {r['name']} is not asked")
                else:
                    self.settle(qk, reviewed, w + "/key")
                    if x["key"] not in self.d.model.type_fields.get(r["record"], ()):
                        self.bad(w + "/key", f"{x['key']} is not a field of {r['record']}")
            self.evidence(w + "/evidence", x.get("evidence"))
            out.append((r, x))
        return out

    def check_operations(self, items, reviewed):
        out = []
        if not isinstance(items, list):
            self.bad("answer/operations", "is not a list")
            return out
        refs = {f"{r['name']}.{o['name']}": (r, o) for r, o in self.own_ops}
        seen = set()
        for i, x in enumerate(items):
            w = f"answer/operations/{i}"
            ref = x.get("operation") if isinstance(x, dict) else None
            if ref not in refs:
                self.bad(w + "/operation", f"{ref} is no operation of {self.p}")
                continue
            if ref in seen:
                self.bad(w + "/operation", f"{ref} is answered twice")
                continue
            seen.add(ref)
            r, o = refs[ref]
            kind = x.get("kind", o["kind"])
            if kind not in OP_KINDS:
                self.bad(w + "/kind", f"{kind!r} is not an operation kind")
                kind = o["kind"]
            qk = self.asked("kind", o)
            if "kind" in x and qk:
                self.settle(qk, reviewed, w + "/kind")
            elif kind != o["kind"]:
                self.bad(w + "/kind", f"the kind of {ref} is not asked")
            if "name" in x and self.name(w + "/name", x["name"]):
                if any(oo is not o and oo["name"] == x["name"] for oo in r["operations"]):
                    self.bad(w + "/name", f"resource {r['name']} has another operation named {x['name']}")
            if "job" in x and self.name(w + "/job", x["job"]):
                if not o.get("job"):
                    self.bad(w + "/job", f"{ref} submits no job")
                elif x["job"] != o["job"] and any(j["name"] == x["job"] for j in self.d.R.get("jobs") or []):
                    self.bad(w + "/job", f"another job is named {x['job']}")
            conv = x.get("conversation")
            if not isinstance(conv, dict) or not isinstance(conv.get("exchanges"), list) or not conv["exchanges"] \
                    or not isinstance(conv.get("result"), dict):
                self.bad(w + "/conversation", f"omits the conversation of {ref} (exchanges and result)")
            if isinstance(conv, dict) and isinstance(conv.get("exchanges"), list):
                self.check_typed_confirm(w, ref, kind, conv["exchanges"])
            if kind == "list" and not isinstance(x.get("paging"), dict):
                self.bad(w + "/paging", f"a list needs its paging ({ref})")
            if kind != "list" and x.get("paging") is not None:
                self.bad(w + "/paging", f"only a list has paging ({ref} is {kind})")
            if kind != "read" and x.get("version") is not None:
                self.bad(w + "/version", f"only a read has a version ({ref} is {kind})")
            end = (x.get("paging") or {}).get("end_when") if isinstance(x.get("paging"), dict) else None
            if end is not None:
                if not (isinstance(end, dict) and isinstance(end.get("field"), str)
                        and isinstance(end.get("values"), list) and end["values"]):
                    self.bad(w + "/paging/end_when", "needs {field, values, model_ids, evidence}: the COMMAREA field "
                                                     "the program sets at the end of the store and its values")
                else:
                    self.evidence(w + "/paging/end_when/evidence", end.get("evidence"), self.p)
            uses = None
            if x.get("uses_version") is not None:
                if kind != "update":
                    self.bad(w + "/uses_version", f"only an update uses a version ({ref} is {kind})")
                rr, uo = self.d.op_by_ref(x["uses_version"])
                if uo is None or rr is not r or uo["kind"] != "read":
                    self.bad(w + "/uses_version", f"{x['uses_version']} is no read of resource {r['name']}")
                uses = uo
            self.evidence(w + "/evidence", x.get("evidence"))
            out.append((r, o, x, kind, uses))
        for ref in refs:
            if ref not in seen:
                self.bad("answer/operations", f"omits the conversation of operation {ref}")
        return out

    WRITING_KINDS = ("create", "update", "delete", "action")

    def check_typed_confirm(self, w, ref, kind, exchanges):
        """D2: a program that reads a map input as a typed confirmation (discover.Program.typed_confirm) runs its
        writing operations with the confirmation typed: an exchange whose `fields_from` sets that map field to the
        literal the program tests (`literal:<value>`), after an exchange the user confirms (`confirms`). The field
        is never typed from the request, and an operation that does not write leaves it as the program finds it."""
        tc = self.d.program(self.p).typed_confirm()
        if not tc:
            return
        typed = [(i, f.get("from")) for i, e in enumerate(exchanges) if isinstance(e, dict)
                 for f in e.get("fields_from") or [] if isinstance(f, dict) and f.get("map_field") == tc["map_field"]]
        want = [f"literal:{v}" for v in tc["values"]]
        if typed and kind not in self.WRITING_KINDS:
            self.bad(f"{w}/conversation/exchanges/{typed[0][0]}/fields_from",
                     f"{ref} does not write ({kind}): it leaves the typed confirmation {tc['map_field']} out (lines "
                     f"{tc['lines']['from']}-{tc['lines']['to']}), as the program finds it")
            return
        for i, src in typed:
            if src not in want:
                self.bad(f"{w}/conversation/exchanges/{i}/fields_from",
                         f"{tc['map_field']} is the program's typed confirmation (lines {tc['lines']['from']}-"
                         f"{tc['lines']['to']}): it takes {' or '.join(want)}, not {src}")
            elif not any(isinstance(e, dict) and e.get("confirms") for e in exchanges[:i]):
                self.bad(f"{w}/conversation/exchanges/{i}",
                         f"types the confirmation {tc['map_field']} with no earlier exchange the user confirms "
                         f"(confirms, confirm_message: the program's prompt)")
        if kind in self.WRITING_KINDS and not any(src in want for _, src in typed):
            self.bad(f"{w}/conversation", f"{ref} writes only once the confirmation {tc['map_field']} is typed "
                                          f"(lines {tc['lines']['from']}-{tc['lines']['to']}): its writing exchange "
                                          f"sets it to literal:{tc['literal']}, after a confirming exchange")

    def check_merge(self, m, reviewed):
        if m is None:
            return None
        w = "answer/merge"
        q = next((q for q, role in self.mine if role == "merge" and isinstance(m, dict)
                  and q["id"] == m.get("question")), None)
        if q is None:
            self.bad(w + "/question", f"{m.get('question') if isinstance(m, dict) else m} is no grouping question "
                                      f"of the bundle")
            return None
        self.settle(q, reviewed, w)
        self.evidence(w + "/evidence", m.get("evidence"))
        if not isinstance(m.get("merge"), bool):
            self.bad(w + "/merge", "says not whether the forms are merged (true or false)")
            return None
        if not m["merge"]:
            return None
        forms = dedupe([self.d.form_of(p) for p in self.d.grouping_programs(q) if self.d.form_of(p)])
        if len(forms) < 2:
            self.bad(w, "the grouping names fewer than two forms")
        for f in forms:
            if f["kind"] != "form":
                self.bad(w, f"form {f['name']} is a {f['kind']}: only forms of kind form are merged")
        if len({f["resource"] for f in forms}) > 1:
            self.bad(w, "the forms act on different resources")
        if self.name(w + "/name", m.get("name")):
            if any(f["name"] == m["name"] and f not in forms for f in self.d.S["forms"]):
                self.bad(w + "/name", f"another form is named {m['name']}")
        if not isinstance(m.get("title"), str) or not m["title"].strip():
            self.bad(w + "/title", "the merged form needs a title")
        return {"forms": forms, "name": m.get("name"), "title": m.get("title"), "evidence": m.get("evidence") or []}

    def check_form(self, x, reviewed, merge):
        q = self.asked("form", self.form) if self.form is not None else None
        if q is None:
            if x is not None:
                self.bad("answer/form", f"the form of {self.p} is not asked")
            return None
        if x is None:
            return None
        w = "answer/form"
        if not isinstance(x, dict):
            self.bad(w, "is not an object")
            return None
        self.settle(q, reviewed, w)
        f = self.form
        current_name = merge["name"] if merge and f in merge["forms"] else f["name"]
        current_title = merge["title"] if merge and f in merge["forms"] else f["title"]
        named = bool(set(f["programs"]) & set(self.d.placed())) or bool(merge and f in merge["forms"])
        if "name" in x and self.name(w + "/name", x["name"]):
            if named and x["name"] != current_name:
                self.bad(w + "/name", f"the form is already named {current_name}")
            elif any(g is not f and g["name"] == x["name"] and not (merge and g in merge["forms"])
                     for g in self.d.S["forms"]):
                self.bad(w + "/name", f"another form is named {x['name']}")
        if "first_failure_only" in x and not isinstance(x["first_failure_only"], bool):
            self.bad(w + "/first_failure_only", "is true or false (for this program's checks)")
        if "title" in x and named and x["title"] != current_title:
            self.bad(w + "/title", f"the form already has the title {current_title!r}")
        fields = set(self.d.fields_of(f, self.p))
        labels = x.get("labels") or {}
        for k, v in labels.items() if isinstance(labels, dict) else []:
            if k not in fields:
                self.bad(f"{w}/labels/{k}", f"{k} is no field of the form on {self.p}'s screens (unknown field)")
            elif v is not None and (not isinstance(v, str) or not v.strip()):
                self.bad(f"{w}/labels/{k}", "a label is a text or null")
        keys = {k["aid"]: k for k in self.d.keys_of(f, self.p)}
        entries = {e["name"] for g in (merge["forms"] if merge and f in merge["forms"] else [f])
                   for e in g["entries"]}
        for aid, k in (x.get("keys") or {}).items():
            kw = f"{w}/keys/{aid}"
            if aid not in keys:
                self.bad(kw, f"{aid} is no key of {self.p}'s screen")
                continue
            if isinstance(k, dict) and "does" in k and k["does"] is None:
                continue                # the form does not offer the key (e.g. the program treats it as another)
            if not isinstance(k, dict) or k.get("does") not in KEY_DOES:
                self.bad(kw + "/does", f"{k.get('does') if isinstance(k, dict) else k!r} is not a key action")
                continue
            if k["does"] == "entry" and k.get("target") not in entries:
                self.bad(kw + "/target", f"{k.get('target')} is no entry of the form")
            elif k["does"] == "navigate" and self.d.form_by_name(k.get("target")) is None:
                self.bad(kw + "/target", f"{k.get('target')} is no form")
            elif k["does"] not in ("entry", "navigate") and k.get("target") is not None:
                self.bad(kw + "/target", f"a key that does {k['does']} has no target")
        self.evidence(w + "/evidence", x.get("evidence"))
        return x

    def check_messages(self, items, reviewed):
        q = self.asked("messages")
        if not items:
            return None
        w = "answer/messages"
        if q is None:
            self.bad(w, f"the messages of {self.p} are not asked")
            return None
        if not isinstance(items, list):
            self.bad(w, "is not a list")
            return None
        self.settle(q, reviewed, w)
        out = {}
        own_refs = {f"{r['name']}.{o['name']}" for r, o in self.own_ops}
        forms = {self.form["name"]} if self.form else set()
        for i, m in enumerate(items):
            mw = f"{w}/{i}"
            mid = m.get("id") if isinstance(m, dict) else None
            if mid not in self.own_msgs:
                self.bad(mw + "/id", f"{mid} is no message of {self.p} (unknown message)")
                continue
            if mid in out:
                self.bad(mw + "/id", f"message {mid} is answered twice")
                continue
            out[mid] = m
            qv = self.asked("message_values", self.own_msgs[mid])
            if m.get("keep") is False:
                if not isinstance(m.get("why"), str) or not m["why"].strip():
                    self.bad(mw + "/why", "says not why the message is dropped")
                self.evidence(mw + "/evidence", m.get("evidence"))
                if qv:
                    self.settle(qv, reviewed, mw)       # the message goes: its values are asked no more
                continue
            if "message_values" in m:
                if qv is None:
                    self.bad(mw + "/message_values", f"the values of {mid} are not asked (discovery drafted them)")
                else:
                    values, problems = discover.given_message_values(self.d.program(self.p),
                                                                     self.own_msgs[mid]["text"], m["message_values"])
                    for where, problem in problems:
                        self.bad(f"{mw}/message_values{where}", problem)
                    for c in [c for v in values or [] for c in v["cases"]]:
                        self.evidence(f"{mw}/message_values/cases", c["evidence"], self.p)
                    if values is not None:
                        m["_values"] = values
                        self.settle(qv, reviewed, mw + "/message_values")
            if m.get("keep") is not True:
                self.bad(mw + "/keep", "says not whether the message is kept (true or false)")
                continue
            if not isinstance(m.get("condition"), str) or not m["condition"].strip():
                self.bad(mw + "/condition", f"message {mid} has no condition")
            ops, fs = m.get("operations") or [], m.get("forms") or []
            for k, ref in enumerate(ops):
                if ref not in own_refs:
                    self.bad(f"{mw}/operations/{k}", f"{ref} is no operation of {self.p}")
            for k, fn in enumerate(fs):
                if fn not in forms:
                    self.bad(f"{mw}/forms/{k}", f"{fn} is not the form of {self.p}")
            if not ops and not fs:
                self.bad(mw, f"message {mid} is attached to no operation or form")
            self.evidence(mw + "/evidence", m.get("evidence"))
        for mid in self.own_msgs:
            if mid not in out:
                self.bad(w, f"message {mid} is neither kept nor dropped")
        return out

    def check_rules(self, items, kept, chained=frozenset()):
        out = []
        if not isinstance(items, list):
            self.bad("answer/rules", "is not a list")
            return out
        if items and self.form is None:
            self.bad("answer/rules", f"{self.p} has no form for rules")
            return out
        fields = set(self.d.fields_of(self.form, self.p)) if self.form else set()
        span = self.d.ex.units[self.p].get("lines") or [1, 10 ** 9]
        for i, x in enumerate(items):
            w = f"answer/rules/{i}"
            if not isinstance(x, dict):
                self.bad(w, "is not an object")
                continue
            if x.get("field") not in fields:
                self.bad(w + "/field", f"{x.get('field')} is no field of the form on {self.p}'s screens "
                                       f"(unknown field)")
            if x.get("kind") not in RULE_KINDS:
                self.bad(w + "/kind", f"{x.get('kind')!r} is not a rule kind")
            if x.get("id") is not None and self.name(w + "/id", x["id"]):
                taken = {r.get("id") for r in (self.form or {}).get("rules") or []} | {
                    y.get("id") for y in items[:i] if isinstance(y, dict)}
                if x["id"] in taken:
                    self.bad(w + "/id", f"another rule of the form has the id {x['id']}")
            if not isinstance(x.get("params"), dict):
                self.bad(w + "/params", "is not an object")
            elif x.get("kind") == "pattern":
                form = self.form or {}
                sizes = [y["length"] for y in [*(form.get("fields") or []),
                                               *(c for li in form.get("lists") or [] for c in li["columns"])]
                         if y["name"] == x.get("field")]
                for problem in validate.pattern_problems(x["params"].get("regex"), x["params"].get("example"),
                                                         max(sizes) if sizes else None):
                    self.bad(w + "/params", f"form {form.get('name')}, field {x.get('field')}, pattern rule: {problem}")
            elif x.get("kind") == "decimal":
                have = self.d.program(self.p).notation()
                for k in ("currency", "decimal_point", "notation"):
                    if k in x["params"] and x["params"][k] != have[k]:
                        self.bad(f"{w}/params/{k}", f"is {x['params'][k]!r}, the program's is {have[k]!r} "
                                                    f"(place.py writes it from the program's SPECIAL-NAMES)")
            msg = None
            if x.get("message") is not None:
                if x["message"] not in self.own_msgs:
                    self.bad(w + "/message", f"{x['message']} is no message of {self.p} (unknown message)")
                elif x["message"] not in kept:
                    self.bad(w + "/message", f"message {x['message']} is dropped by the answer")
                else:
                    msg = self.own_msgs[x["message"]]
            self.evidence(w + "/evidence", x.get("evidence"), self.p)
            lines = x.get("lines")
            if not (isinstance(lines, dict) and isinstance(lines.get("from"), int) and isinstance(lines.get("to"), int)
                    and span[0] <= lines["from"] <= lines["to"] <= span[1]):
                self.bad(w + "/lines", f"needs the check's lines {{from, to}} inside {self.p} ({span[0]}-{span[1]})")
                continue
            when = None
            if x.get("kind") != "custom":
                own = {f["map_field"] for f in (self.form or {}).get("fields") or [] if f["name"] == x.get("field")}
                prog = self.d.program(self.p)
                # the inputs the branches around the check and the PERFORMs reaching it test (an EVALUATE TRUE's
                # WHENs before the check's own too, unless they are checks of the same chain)
                filled = getattr(self, "filled", frozenset())
                others = sorted((set(prog.guarding_inputs(lines["from"], own))
                                 | set(prog.guard_inputs(lines["from"], chained, filled))) - own - filled)
                if others:
                    # P14: a check that runs only when other inputs hold something is the client's too, with the
                    # condition the branches it stands in state (`when`), when they can be stated; never an
                    # unconditioned rule (an empty `when` there is refused too)
                    when = self.guard_when(lines["from"], chained, filled)
                    if not when:
                        self.bad(w + "/kind", f"the check at line {lines['from']} runs only under a branch testing "
                                              f"{', '.join(others)}: a check across fields whose condition no `when` "
                                              f"states (only blank, filled or equal to a literal, every one holding), "
                                              f"which the client cannot run on {x.get('field')} alone; give it as "
                                              f"custom (it stays the program's)")
                        continue
            if "when" in x and x["when"] != when:
                self.bad(w + "/when", f"is {x['when']!r}; the branches the check stands in give {when!r} (place.py "
                                      f"writes it from the program: leave it out)")
                continue
            x = {**{k: v for k, v in x.items() if k != "when"}, **({"when": when} if when else {})}
            if x.get("kind") == "numeric" and isinstance(x.get("params"), dict):
                size = self.numeric_size(lines["from"], x.get("field"))
                if x["params"].get("size") not in (None, size):
                    self.bad(w + "/params/size", f"is {x['params']['size']!r}; the program tests "
                                                 f"{'the field as typed: ' + str(size) if size else 'a value it made'} "
                                                 f"(place.py writes it from the program: leave it out)")
                    continue
                x = {**x, "params": {**{k: v for k, v in x["params"].items() if k != "size"},
                                     **({"size": size} if size else {})}}
            if msg is not None:
                moves = message_moves(self.d, self.p, msg)
                after = next((n for n in self._code_lines() if n > lines["to"]), lines["to"])
                if not any(lines["from"] <= m <= after for m in moves):
                    self.bad(w + "/message", f"{x['message']} is not moved in lines {lines['from']}-{lines['to']} "
                                             f"or right after (moved at {', '.join(map(str, moves)) or 'no line'})")
            why = stored_data(self.d, self.p, (lines["from"], lines["to"]), msg)
            if why:
                self.bad(w, "reads a store or depends on stored data, so it is no data-entry rule: it stays on the "
                            "server (" + "; ".join(why) + ")")
                continue
            ops, unknown = reached_by(self.d, self.p, lines["from"], self._answered_ops())
            refs = {f"{r['name']}.{o['name']}" for r, o in self.own_ops}
            given, cited = None, {}
            if x.get("operations") is not None:
                items = x["operations"] if isinstance(x["operations"], list) else [None]
                given = []
                for g in items:
                    ref = g.get("operation") if isinstance(g, dict) else g
                    given.append(ref)
                    if isinstance(g, dict):
                        cited[ref] = g.get("evidence")
                if any(g not in refs for g in given):
                    self.bad(w + "/operations", f"names operations that are not {self.p}'s ({', '.join(sorted(refs))})")
                    continue
                given = dedupe(given)
            if unknown:
                if given is None:
                    self.bad(w + "/operations", f"the scope of the check at line {lines['from']} cannot be derived: "
                                                f"{self.p} tests no WHEN DFH<key> branch for {', '.join(unknown)}; "
                                                f"give the operations the rule runs before")
                    continue
                for o, ev in cited.items():       # an operation given with evidence: the evidence is the program's
                    self.evidence(f"{w}/operations/{given.index(o)}/evidence", ev, self.p)
                ops = dedupe(given)
            elif given is not None:
                missing = [o for o in ops if o not in given]
                if missing:
                    self.bad(w + "/operations", f"omits {', '.join(missing)}, which the program's key branches reach: "
                                                f"give at least {', '.join(ops)}")
                    continue
                # more than derived (the reading misses e.g. PERFORM THRU or code shared before the key test):
                # each extra operation cites the lines that reach the check
                extra = [o for o in given if o not in ops]
                bad = False
                for o in extra:
                    ev = cited.get(o)
                    if not ev:
                        self.bad(w + "/operations", f"{o} is not reached through the program's key branches: give it "
                                                    f"as {{operation, evidence}} citing the lines that reach the check")
                        bad = True
                    else:
                        self.evidence(f"{w}/operations/{given.index(o)}/evidence", ev, self.p)
                if bad:
                    continue
                ops = given
            if self.own_ops and not ops:
                self.bad(w + "/lines", f"no operation's exchange of {self.p} reaches the check at line {lines['from']}")
                continue
            texts = self.rule_texts(w, x, msg, kept)
            if texts is None:
                continue
            values, unresolved = self.message_values(w, x, lines, texts)
            if values is None:
                continue
            out.append((x, msg, ops, texts, values, unresolved))
        return out

    def never_blank(self, a):
        """The map inputs the program never receives blank through the API (map field names): those an update of the
        login's user store types from a request field holding the login's password field, which the backend passes
        as the store's placeholder when the form leaves it empty (documents.md: entities `password_hash`; the user's
        current password is kept), and no other operation of the answer types from a request field as is."""
        login = self.d.A.get("login") if isinstance(self.d.A, dict) else None
        if not login:
            return frozenset()
        given, raw = set(), set()
        for item in a.get("operations") or [] if isinstance(a.get("operations"), list) else []:
            if not isinstance(item, dict):
                continue
            r, o = self.d.op_by_ref(item.get("operation"))
            if o is None:
                continue
            kind = item.get("kind") or o.get("kind")
            conv = item.get("conversation") or o.get("conversation") or {}
            secret = {q["name"] for q in o.get("request") or [] if q.get("field") == login.get("password")} \
                if kind == "update" and r.get("store") == login.get("user_store") else set()
            for x in conv.get("exchanges") or [] if isinstance(conv, dict) else []:
                for f in x.get("fields_from") or []:
                    src = str(f.get("from") or "")
                    if src.startswith("request."):
                        (given if src[len("request."):] in secret else raw).add(f.get("map_field"))
        return frozenset(given - raw)

    def numeric_size(self, line, field):
        """The positions a numeric check tests when the program's condition at `line` is `<input> [IS] NOT NUMERIC` on
        the map input of `field`, as typed (no MOVE into it earlier in the check's paragraph): every position of the
        field must be a digit, so a shorter value (padded with spaces) fails, as the COBOL class test says. None when
        the program tests another value (e.g. one it made with NUMVAL and moved back)."""
        prog = self.d.program(self.p)
        screens = set(self.d.screens_of(self.p))
        f = next((x for x in (self.form or {}).get("fields") or [] if x["name"] == field and x["screen"] in screens
                  and x.get("input")), None)
        fid = (prog.screen_inputs().get(f["map_field"]) or (None, None))[1] if f else None
        if fid is None:
            return None
        arm = next((x for x in prog.scan.arms.values() if x["kind"] in ("if", "when") and x["conds"]
                    and x["conds"][0] and x["conds"][0][0][2] == line), None)
        if arm is None:
            return None
        cond = arm["conds"][0]
        found = False
        for j in range(len(cond)):
            got, k = prog.scan._ident_in(cond, j)
            if got != fid or (k < len(cond) and cond[k][1] == "("):
                continue
            rest = [w[1] for w in cond[k:k + 3]]
            if rest[:2] == ["NOT", "NUMERIC"] or rest == ["IS", "NOT", "NUMERIC"]:
                found = True
        if not found:
            return None
        routine = prog.routine_at(line)
        lo = (routine or {}).get("lines", [line, line])[0]
        if any(fid in targets and src[0] in ("id", "fn", "string") and lo <= n < line
               and not prog.scan.exclusive(n, line)
               for n, src, targets in prog.scan.moves):
            return None
        return f["length"]

    def guard_when(self, line, chained=frozenset(), filled=frozenset()):
        """P14: the `when` of a check at `line` (discover's Program.guard_conditions), each map input named by the
        form field it is typed in on the program's screens; None when the branches cannot be stated or a map input
        they test is no input field of the form."""
        conds = self.d.program(self.p).guard_conditions(line, chained, filled)
        if not conds:
            return conds
        screens = set(self.d.screens_of(self.p))
        by_map = {f["map_field"]: f["name"] for f in (self.form or {}).get("fields") or []
                  if f["screen"] in screens and f.get("input")}
        if any(c["field"] not in by_map for c in conds):
            return None
        return [{**c, "field": by_map[c["field"]]} for c in conds]

    DATE_FAILURES = ("day_31", "february_30", "february_29")

    def rule_texts(self, w, x, msg, kept):
        """{"message": text or None, "<failure kind>": text} of a rule: its message, and a date rule's own messages per
        failure kind (`params.messages`: message ids the program sends for that failure before any date service)."""
        texts = {"message": msg["text"] if msg else None}
        given = (x.get("params") or {}).get("messages") if isinstance(x.get("params"), dict) else None
        if given is None:
            return texts
        if x.get("kind") != "date" or not isinstance(given, dict):
            self.bad(w + "/params/messages", "only a date rule gives messages per failure kind "
                                             f"({', '.join(self.DATE_FAILURES)})")
            return None
        ok = True
        lines = x["lines"]
        after = next((n for n in self._code_lines() if n > lines["to"]), lines["to"])
        for kind, mid in given.items():
            if kind not in self.DATE_FAILURES:
                self.bad(f"{w}/params/messages/{kind}", f"is no failure kind ({', '.join(self.DATE_FAILURES)})")
                ok = False
            elif mid not in self.own_msgs or mid not in kept:
                self.bad(f"{w}/params/messages/{kind}", f"{mid} is no kept message of {self.p}")
                ok = False
            elif not any(lines["from"] <= m <= after for m in message_moves(self.d, self.p, self.own_msgs[mid])):
                self.bad(f"{w}/params/messages/{kind}", f"{mid} is not moved in lines {lines['from']}-{lines['to']}")
                ok = False
            else:
                texts[kind] = self.own_msgs[mid]["text"]
        return texts if ok else None

    def message_values(self, w, x, lines, texts):
        """([{name, value, line, field}], [unresolved names]): the literal each {NAME} of the rule's messages takes,
        from `message_values` [{name, value, line, evidence}]: the program MOVEs `value` into the field NAME at `line`,
        on the path to the check (in the check's paragraph before it, or before a PERFORM reaching the check's
        paragraph, with no other literal moved into NAME between). A {NAME} no value is given for is unresolved: the
        message is no client message (a question)."""
        names = sorted({n for t in texts.values() if t for n in re.findall(r"\{([^}]+)\}", t)})
        given = x.get("message_values") or []
        if not isinstance(given, list):
            self.bad(w + "/message_values", "is a list of {name, value, line, evidence}")
            return None, None
        prog = self.d.program(self.p)
        out, ok = [], True
        for k, v in enumerate(given):
            vw = f"{w}/message_values/{k}"
            if not isinstance(v, dict) or v.get("name") not in names:
                self.bad(vw + "/name", f"{v.get('name') if isinstance(v, dict) else v} is no {{NAME}} of the rule's "
                                       f"messages ({', '.join(names) or 'none'})")
                ok = False
                continue
            self.evidence(vw + "/evidence", v.get("evidence"), self.p)
            moves = [(fid, line) for fid, lits in prog.lits.items()
                     if (self.d.ex.fields.get(fid) or {}).get("name", "").upper() == v["name"]
                     for text, line, _ in lits if text == v.get("value") and line == v.get("line")]
            if not moves:
                self.bad(vw, f"{self.p} moves no {v.get('value')!r} into {v['name']} at line {v.get('line')}")
                ok = False
                continue
            fid, line = moves[0]
            if not self.on_path(prog, v["name"], line, lines["from"]):
                self.bad(vw + "/line", f"the MOVE at line {line} does not reach the check at line {lines['from']} "
                                       f"(no PERFORM of its paragraph follows it, or another value is moved into "
                                       f"{v['name']} before)")
                ok = False
                continue
            out.append({"name": v["name"], "value": v["value"], "line": line, "field": fid,
                        "evidence": dedupe(v.get("evidence") or [])})
        if not ok:
            return None, None
        return out, [n for n in names if n not in {v["name"] for v in out}]

    def on_path(self, prog, name, move, check):
        """The literal moved into the field `name` at line `move` is the one the check at line `check` finds."""
        routines = {r["id"]: r for r in self.d.ex.units[self.p].get("routines") or []}
        target, here = prog.routine_at(check), prog.routine_at(move)
        if target is None or here is None:
            return False
        moved = sorted(line for fid, lits in prog.lits.items()
                       if (self.d.ex.fields.get(fid) or {}).get("name", "").upper() == name
                       for _, line, _ in lits if line > move)
        if here is target and move <= check:
            return not any(move < m < check for m in moved)

        def covers(rid, seen=()):
            """The paragraphs a PERFORM of rid runs reach the target (THRU ranges and nested PERFORMs)."""
            return rid == target["id"] or (rid not in seen and any(
                covers(k.get("target"), seen + (rid,)) for k in (routines.get(rid) or {}).get("calls") or []
                if (k.get("expr") or "").upper().startswith("PERFORM")))
        by_line = {}
        for k in here.get("calls") or []:
            if (k.get("expr") or "").upper().startswith("PERFORM") and (k.get("line") or 0) > move:
                by_line.setdefault(k["line"], []).append(routines.get(k.get("target")))
        for line, tgts in sorted(by_line.items()):
            spans = [t["lines"] for t in tgts if t]
            if not spans:
                continue
            lo, hi = min(a for a, _ in spans), max(b for _, b in spans)
            inside = [r["id"] for r in routines.values() if lo <= (r.get("lines") or [0])[0] <= hi]
            if any(covers(r) for r in inside):
                # no other literal moved into the field before the check: between the MOVE and the PERFORM, nor in
                # the check's own paragraph before it
                lo_t = (target.get("lines") or [check])[0]
                return not any(move < m < line or lo_t <= m < check for m in moved)
        return False

    def check_row_actions(self, items):
        """Row actions (screens.json lists[].actions): the values of a list's selection column the program maps to a
        transfer to another program, with the row's key passed on. Each cites the lines of the test and the XCTL
        (its evidence names that transfer, whose candidates hold the target program)."""
        out = []
        if not isinstance(items, list):
            self.bad("answer/row_actions", "is not a list")
            return out
        screens = set(self.d.screens_of(self.p))
        lists = [li for li in (self.form or {}).get("lists") or [] if li["screen"] in screens]
        span = self.d.ex.units[self.p].get("lines") or [1, 10 ** 9]
        own_ev = self.d.evidence_of(self.p)
        transfers = {}
        for kind, target, ev in self.d.program(self.p).transfers():
            if kind == "xctl":
                for x in ev:
                    transfers.setdefault(x, set()).add(target)
        taken = set()
        for i, x in enumerate(items):
            w = f"answer/row_actions/{i}"
            if not isinstance(x, dict):
                self.bad(w, "is not an object")
                continue
            extra = sorted(set(x) - {"list", "column", "values", "label", "program", "key_from", "fill", "lines",
                                     "evidence"})
            if extra:
                self.bad(w, f"unknown keys {', '.join(extra)}")
            li = next((li for li in lists if li["name"] == x.get("list")), None)
            if li is None:
                self.bad(w + "/list", f"{x.get('list')} is no list of the form on {self.p}'s screens")
                continue
            cols = {c["name"]: c for c in li["columns"]}
            col = cols.get(x.get("column"))
            if col is None or not col["input"]:
                self.bad(w + "/column", f"{x.get('column')} is no input column of the list {li['name']}")
                continue
            if x.get("key_from") not in cols or x.get("key_from") == x["column"]:
                self.bad(w + "/key_from", f"{x.get('key_from')} is no other column of the list {li['name']}")
                continue
            values = x.get("values")
            if not (isinstance(values, list) and values and all(isinstance(v, str) and v for v in values)
                    and len(set(values)) == len(values)):
                self.bad(w + "/values", "is not a list of distinct non-empty selection values")
                continue
            if taken & {(x["column"], v) for v in values}:
                self.bad(w + "/values", "a value has a row action already")
                continue
            taken |= {(x["column"], v) for v in values}
            if not isinstance(x.get("label"), str) or not x["label"].strip():
                self.bad(w + "/label", "is not the action's label (a text)")
                continue
            target = x.get("program")
            tform = self.d.form_of(target) if target in self.d.ex.units else None
            if tform is None or target == self.p:
                self.bad(w + "/program", f"{target} is no other program with a form")
                continue
            ops = [f"{r['name']}.{o['name']}" for r, o in self.d.ops_of(target)]
            entries = [e for e in tform["entries"] if e["operation"] in ops]
            entry = next((e for e in entries if e["kind"] == "view"), entries[0] if entries else None)
            if entry is None:
                self.bad(w + "/program", f"{target} offers no entry on its form {tform['name']}")
                continue
            fill = x.get("fill", [])
            tfields = {f["name"] for f in tform["fields"] if f["input"]}
            if not isinstance(fill, list) or not all(
                    isinstance(fl, dict) and set(fl) == {"column", "field"} and fl["column"] in cols
                    and fl["column"] not in (x["column"], x["key_from"]) and fl["field"] in tfields for fl in fill):
                self.bad(w + "/fill", f"is not a list of {{column, field}}: another column of the list {li['name']} "
                                      f"and an input field of the form {tform['name']}")
                continue
            lines = x.get("lines")
            if not (isinstance(lines, dict) and isinstance(lines.get("from"), int) and isinstance(lines.get("to"), int)
                    and span[0] <= lines["from"] <= lines["to"] <= span[1]):
                self.bad(w + "/lines", f"needs the lines {{from, to}} of the test and the transfer inside {self.p} "
                                       f"({span[0]}-{span[1]})")
                continue
            self.evidence(w + "/evidence", x.get("evidence"), self.p)
            ev = x.get("evidence") if isinstance(x.get("evidence"), list) else []
            if not any(target in transfers.get(e, ()) and lines["from"] <= own_ev[e]["lines"][0] <= lines["to"]
                       for e in ev if e in own_ev):
                self.bad(w + "/evidence", f"cites no XCTL of {self.p} to {target} inside lines "
                                          f"{lines['from']}-{lines['to']}")
                continue
            out.append((x, li, tform["name"], entry["name"]))
        return out

    def apply_row_actions(self, actions):
        for x, li, form, entry in actions:
            r = self.d.program(self.p).routine_at(x["lines"]["from"])
            li.setdefault("actions", []).append({
                "column": x["column"], "values": list(x["values"]), "label": x["label"].strip(),
                "form": form, "entry": entry, "key_from": x["key_from"],      # names as drafted; renamed below
                **({"fill": [dict(fl) for fl in x["fill"]]} if x.get("fill") else {}),
                "lines": {"unit": self.p, "from": x["lines"]["from"], "to": x["lines"]["to"]},
                "model_ids": dedupe(([r["id"]] if r else [self.p]) + [x["program"]]),
                "evidence": dedupe(x["evidence"]), "decided_by": "judgment"})

    def check_filters(self, items, answer_rules=()):
        """List filters (screens.json lists[].filters, C4): an input field of this program's screens outside the
        list whose value the program's list operation takes as a request field and compares each record with."""
        out = []
        if not isinstance(items, list):
            self.bad("answer/filters", "is not a list")
            return out
        screens = set(self.d.screens_of(self.p))
        lists = [li for li in (self.form or {}).get("lists") or [] if li["screen"] in screens]
        fields = {f["name"] for f in (self.form or {}).get("fields") or [] if f["screen"] in screens and f["input"]}
        requests = {q["name"] for _, o in self.own_ops if o["kind"] == "list" for q in o["request"]}
        span = self.d.ex.units[self.p].get("lines") or [1, 10 ** 9]
        for i, x in enumerate(items):
            w = f"answer/filters/{i}"
            if not isinstance(x, dict) or set(x) - {"list", "field", "query", "rules", "lines", "evidence"} \
                    or not isinstance(x.get("rules"), list):
                self.bad(w, "is not {list, field, query, rules, lines, evidence}")
                continue
            li = next((li for li in lists if li["name"] == x.get("list")), None)
            if li is None:
                self.bad(w + "/list", f"{x.get('list')} is no list of the form on {self.p}'s screens")
                continue
            if x.get("field") not in fields:
                self.bad(w + "/field", f"{x.get('field')} is no input field of {self.p}'s screens outside its lists")
                continue
            if x.get("query") not in requests:
                self.bad(w + "/query", f"{x.get('query')} is no request field of {self.p}'s list operation")
                continue
            lines = x.get("lines")
            if not (isinstance(lines, dict) and isinstance(lines.get("from"), int) and isinstance(lines.get("to"), int)
                    and span[0] <= lines["from"] <= lines["to"] <= span[1]):
                self.bad(w + "/lines", f"needs the lines {{from, to}} where {self.p} compares each record with the "
                                       f"value, inside {self.p} ({span[0]}-{span[1]})")
                continue
            # rules: ids of the form's rules (those placed before, and this answer's) that check the field
            known = {r["id"]: r["field"] for r in (self.form or {}).get("rules") or [] if r.get("id")}
            known.update({r["id"]: r.get("field") for r in answer_rules if isinstance(r, dict) and r.get("id")})
            bad = False
            for n, rid in enumerate(x["rules"]):
                if rid not in known:
                    self.bad(f"{w}/rules/{n}", f"the filter on {x['field']} names the rule id {rid!r}, which is no "
                                               f"rule of the form")
                    bad = True
                elif known[rid] != x["field"]:
                    self.bad(f"{w}/rules/{n}", f"the filter on {x['field']} names the rule id {rid!r}, which checks "
                                               f"{known[rid]}, not {x['field']}")
                    bad = True
            if bad or len(set(x["rules"])) != len(x["rules"]):
                if not bad:
                    self.bad(w + "/rules", "names a rule twice")
                continue
            self.evidence(w + "/evidence", x.get("evidence"), self.p)
            out.append((x, li))
        return out

    def apply_filters(self, filters):
        for x, li in filters:
            r = self.d.program(self.p).routine_at(x["lines"]["from"])
            li.setdefault("filters", []).append({
                "field": x["field"], "query": x["query"], "rules": list(x["rules"]),
                "lines": {"unit": self.p, "from": x["lines"]["from"], "to": x["lines"]["to"]},
                "model_ids": [r["id"]] if r else [self.p], "evidence": dedupe(x["evidence"]),
                "decided_by": "judgment"})

    def ask_unmapped_selections(self, actions):
        """A value the program's rules accept in a selection column but no row action maps: a question."""
        f = self.form
        if f is None:
            return
        f = self.moved.get(id(f), f)
        screens = set(self.d.screens_of(self.p))
        taken = {q["id"] for q in self.d.D["questions"]}
        for li in f["lists"]:
            if li["screen"] not in screens:
                continue
            for col in [c for c in li["columns"] if c["input"]]:
                mapped = {v for a in li.get("actions") or [] if a["column"] == col["name"] for v in a["values"]}
                rules = [r for r in f["rules"] if r["field"] == col["name"] and r["kind"] == "in"
                         and r["origin"] == "program" and (r.get("lines") or {}).get("unit") == self.p]
                left = dedupe(v for r in rules for v in r["params"]["values"] if v not in mapped)
                qid = f"row_action_{discover.name_of(self.p.split(':', 1)[1])}_{col['name']}"
                if qid in taken:
                    continue
                fi = self.d.S["forms"].index(f)
                if not rules and not mapped:
                    # R31: an input column no action maps and no rule names the values of: what selecting a row does
                    # is not known
                    q = {"id": qid, "kind": "other", "document": "screens.json",
                         "path": f"/forms/{fi}/lists/{f['lists'].index(li)}",
                         "question": f"The list {li['name']} of {self.p} has the input column {col['name']}, but no row "
                                     f"action maps a value typed there to a transfer and no rule of the program names "
                                     f"the values it accepts: what selecting a row does is not known. The row offers "
                                     f"no action unless the answer gives the values and the transfer (re-run the "
                                     f"judgment of {self.p} with its row_actions). Agree?",
                         "proposal": {"values": [], "action": None}, "answer": None,
                         "model_ids": [self.p, li["screen"]], "evidence": dedupe(li["evidence"])}
                    self.d.D["questions"].append(q)
                    self.anchors[qid] = ("screens.json", li, [])
                    self.new_questions.append(qid)
                    continue
                if not left:
                    continue
                q = {"id": qid, "kind": "other", "document": "screens.json",
                     "path": f"/forms/{fi}/lists/{f['lists'].index(li)}",
                     "question": f"{self.p} accepts {', '.join(left)} in the selection column {col['name']} of the "
                                 f"list {li['name']}, but no row action maps {'it' if len(left) == 1 else 'them'} to "
                                 f"a transfer with evidence: the row offers no action for "
                                 f"{'it' if len(left) == 1 else 'them'}. Agree?",
                     "proposal": {"values": left, "action": None}, "answer": None,
                     "model_ids": [self.p], "evidence": dedupe(e for r in rules for e in r["evidence"])}
                self.d.D["questions"].append(q)
                self.anchors[qid] = ("screens.json", li, [])
                self.new_questions.append(qid)

    def check_login(self, x):
        """The login program's answer says how it compares the typed password (auth.json login.compare_as): the
        transform it applies first and the lines doing it, which name the intrinsic function of that transform."""
        login = self.d.A.get("login")
        mine = bool(login) and login.get("program") == self.p
        if not mine:
            if x is not None:
                self.bad("answer/login", f"{self.p} is not the login program")
            return None
        w = "answer/login/compare_as"
        ca = x.get("compare_as") if isinstance(x, dict) else None
        if not isinstance(ca, dict):
            self.bad(w, f"{self.p} is the login program: say how it compares the typed password ({{transform, lines, "
                        f"evidence}}, transform one of {', '.join(COMPARE_AS)})")
            return None
        if ca.get("transform") not in COMPARE_AS:
            self.bad(w + "/transform", f"{ca.get('transform')!r} is not one of {', '.join(COMPARE_AS)}")
            return None
        self.evidence(w + "/evidence", ca.get("evidence"), self.p)
        lines = ca.get("lines")
        span = self.d.ex.units[self.p].get("lines") or [1, 10 ** 9]
        if not (isinstance(lines, dict) and isinstance(lines.get("from"), int) and isinstance(lines.get("to"), int)
                and span[0] <= lines["from"] <= lines["to"] <= span[1]):
            self.bad(w + "/lines", f"needs the lines {{from, to}} inside {self.p} ({span[0]}-{span[1]})")
            return None
        fn = COMPARE_AS[ca["transform"]]
        u = self.d.ex.units[self.p]
        text = " ".join(t for n, t in cobol_scan.code_lines(self.d.ex.source(self.p), cobol_scan.source_format(u), u.get("file"))
                        if lines["from"] <= n <= lines["to"]).upper()
        if fn and not re.search(r"\bFUNCTION\s+" + re.escape(fn) + r"\b", text):
            self.bad(w + "/lines", f"lines {lines['from']}-{lines['to']} name no FUNCTION {fn}, which "
                                   f"{ca['transform']} needs")
            return None
        return {"transform": ca["transform"], "lines": {"unit": self.p, "from": lines["from"], "to": lines["to"]},
                "model_ids": [self.p], "evidence": dedupe(ca["evidence"])}

    def _code_lines(self):
        u = self.d.ex.units[self.p]
        return [n for n, t in cobol_scan.code_lines(self.d.ex.source(self.p), cobol_scan.source_format(u), u.get("file")) if t.strip()]

    def _answered_ops(self):
        """[(bundle opRef, the operation as the answer runs it)] of the program."""
        out = []
        for x in self.a.get("operations") or []:
            if isinstance(x, dict) and isinstance(x.get("conversation"), dict):
                out.append((x.get("operation"), {"conversation": x["conversation"], "paging": x.get("paging")}))
        return out

    def check_questions(self, items):
        out = []
        if not isinstance(items, list):
            self.bad("answer/questions", "is not a list")
            return out
        taken = {q["id"] for q in self.d.D["questions"]}
        for i, x in enumerate(items):
            w = f"answer/questions/{i}"
            if not isinstance(x, dict):
                self.bad(w, "is not an object")
                continue
            if self.name(w + "/id", x.get("id")) and x["id"] in taken:
                self.bad(w + "/id", f"a question is already named {x['id']}")
            taken.add(x.get("id"))
            if x.get("kind") not in QUESTION_KINDS:
                self.bad(w + "/kind", f"{x.get('kind')!r} is not a question kind")
            if not isinstance(x.get("question"), str) or not x["question"].strip():
                self.bad(w + "/question", "is empty")
            if "proposal" not in x:
                self.bad(w + "/proposal", "a question carries the proposed answer")
            ids = x.get("model_ids")
            if not isinstance(ids, list) or not ids or any(m not in self.d.model.ids for m in ids):
                self.bad(w + "/model_ids", "needs model ids of the model")
            self.evidence(w + "/evidence", x.get("evidence"))
            about = x.get("about") if isinstance(x.get("about"), dict) else {}
            target = None
            if len(about) == 1:
                (k, v), = about.items()
                if k == "operation":
                    target = next((o for r, o in self.own_ops if f"{r['name']}.{o['name']}" == v), None)
                    doc = "resources.json"
                elif k == "resource":
                    target = next((r for r, _ in self.own_ops if r["name"] == v), None)
                    doc = "resources.json"
                elif k == "message":
                    target = self.own_msgs.get(v)
                    doc = "resources.json"
                elif k == "form":
                    target = self.form if self.form and self.form["name"] == v else None
                    doc = "screens.json"
                elif k == "rule" and isinstance(v, int):
                    target, doc = ("rule", v), "screens.json"
            if target is None:
                self.bad(w + "/about", "names one operation, resource, message or form of the program (or a rule "
                                       "of the answer by its index)")
                continue
            out.append((x, doc, target))
        return out

    # -------------------------------------------------------------------------------------- apply
    def apply_resources(self, items):
        for r, x in items:
            if "name" in x:
                r["name"] = x["name"]
            if "key" in x:
                r["key"] = x["key"]
                ent = next((e for e in self.d.docs["entities.json"]["entities"]
                            if e["store"] == r["store"] and e["record"] == r["record"]), None)
                col = next((c["name"] for c in ent["columns"] if c["field"] == x["key"]), None) if ent else None
                if ent is not None and col:
                    ent["primary_key"] = [col]
            r["evidence"] = dedupe(r["evidence"] + x["evidence"])

    def apply_operations(self, items):
        for r, o, x, kind, uses in items:
            if kind != o["kind"]:
                for f in self.d.S["forms"]:
                    for e in f["entries"]:
                        if e["operation"] == self.old_refs[id(o)]:
                            e["kind"] = discover.ENTRY_KIND[kind]
                o["kind"] = kind
            if "name" in x:
                o["name"] = x["name"]
            if x.get("job") and o.get("job") and x["job"] != o["job"]:
                for j in self.d.R.get("jobs") or []:
                    if j["name"] == o["job"]:
                        j["name"] = x["job"]
                o["job"] = x["job"]
            o["conversation"] = x["conversation"]
            if kind == "list":
                o["paging"] = x["paging"]
            else:
                o.pop("paging", None)
            if kind == "read" and x.get("version") is not None:
                o["version"] = x["version"]
            if uses is not None:
                o["uses_version"] = uses   # the object; a reference after the renames
            o["evidence"] = dedupe(o["evidence"] + x["evidence"])
            o["decided_by"] = "judgment"

    def apply_merge(self, m):
        forms = m["forms"]
        keep = forms[0]
        entry_of = {f["name"]: (f["entries"][0]["name"] if f["entries"] else None) for f in forms}
        for f in forms:
            if len(f["screens"]) == 1:
                for k in f["keys"] + f["rules"]:
                    if k.get("screen") is None:
                        k["screen"] = f["screens"][0]
        merged_names = {f["name"] for f in forms}
        for key in ("programs", "screens", "model_ids", "evidence"):
            keep[key] = dedupe([x for f in forms for x in f[key]])
        for key in ("sections", "fields", "lists", "entries", "keys", "rules"):
            keep[key] = [x for f in forms for x in f[key]]
        chained = dedupe(u for f in forms for u in f.get("first_failure_only") or [])
        if chained:
            keep["first_failure_only"] = chained
        nav = []
        for f in forms:
            for n in f["navigation"]:
                if n["to"] in merged_names or any(n["to"] == x["to"] and n["label"] == x["label"] for x in nav):
                    continue
                nav.append(n)
        keep["navigation"] = nav
        keep["title"] = m["title"]
        keep["evidence"] = dedupe(keep["evidence"] + m["evidence"])
        # other forms' menu items open the entry the merged-away form showed first
        for g in self.d.S["forms"]:
            if g in forms:
                continue
            for n in g["navigation"]:
                if n["to"] in merged_names and n.get("entry") is None:
                    n["entry"] = entry_of[n["to"]]
        for f in forms[1:]:
            self.moved[id(f)] = keep
        self.d.S["forms"] = [f for f in self.d.S["forms"] if f not in forms[1:]]
        keep["name"] = m["name"]
        keep["decided_by"] = "judgment"
        if self.form in forms:
            self.form = keep

    def apply_form(self, x):
        f = self.form
        if "title" in x:                  # before a new name: the navigation items still name the form as drafted
            retitle(self.d.S["forms"], f, x["title"])
        if "name" in x:
            f["name"] = x["name"]
        if x.get("first_failure_only") is not None:
            chained = [u for u in f.get("first_failure_only") or [] if u != self.p]
            if x["first_failure_only"]:
                chained.append(self.p)
            if chained:
                f["first_failure_only"] = chained
            else:
                f.pop("first_failure_only", None)
        screens = set(self.d.screens_of(self.p))
        for fl in f["fields"]:
            if fl["screen"] in screens and fl["name"] in (x.get("labels") or {}):
                fl["label"] = x["labels"][fl["name"]]
        for lst in f["lists"]:
            if lst["screen"] in screens:
                for c in lst["columns"]:
                    if c["name"] in (x.get("labels") or {}):
                        c["label"] = x["labels"][c["name"]]
        dropped = [k for k in self.d.keys_of(f, self.p)
                   if (x.get("keys") or {}).get(k["aid"], {"does": 1}).get("does", 1) is None]
        f["keys"] = [k for k in f["keys"] if not any(k is d for d in dropped)]
        for k in self.d.keys_of(f, self.p):
            if k["aid"] in (x.get("keys") or {}):
                given = x["keys"][k["aid"]]
                k["label"] = given.get("label") or k["label"]
                k["does"] = given["does"]
                k["target"] = given.get("target")
        f["evidence"] = dedupe(f["evidence"] + x["evidence"])

    def apply_messages(self, msgs):
        drop = {mid for mid, m in msgs.items() if m.get("keep") is False}
        for mid, m in msgs.items():
            if mid in drop:
                continue
            msg = self.own_msgs[mid]
            msg["condition"] = m["condition"]
            if m.get("_values"):
                msg["message_values"] = m.pop("_values")
            msg["operations"] = list(m.get("operations") or [])   # bundle names; renamed below
            msg["forms"] = list(m.get("forms") or [])
            msg["evidence"] = dedupe(msg["evidence"] + m["evidence"])
            msg["decided_by"] = "judgment"
        self.d.R["messages"] = [m for m in self.d.R["messages"] if m["id"] not in drop]

    def apply_rules(self, rules):
        made = []
        screens = self.d.screens_of(self.p)
        self.unresolved = []
        for x, msg, ops, texts, values, unresolved in rules:
            lines = x["lines"]
            r = self.d.program(self.p).routine_at(lines["from"])
            params = dict(x["params"])
            if "messages" in params:
                params["messages"] = {k: texts[k] for k in params["messages"]}
            if x["kind"] == "decimal":
                params.update(self.d.program(self.p).notation())
            rule = {"field": x["field"], **({"id": x["id"]} if x.get("id") is not None else {}),
                    "kind": x["kind"], "params": params,
                    "message": texts["message"] if not unresolved else None, "origin": "program",
                    "model_ids": [r["id"]] if r else [self.p], "evidence": dedupe(x["evidence"]),
                    "decided_by": "judgment", "lines": {"unit": self.p, "from": lines["from"], "to": lines["to"]},
                    "operations": list(ops)}   # bundle names; renamed below
            if x.get("when"):
                rule["when"] = [dict(c) for c in x["when"]]     # P14: the condition the check runs under
            if values:
                rule["message_values"] = [{"name": v["name"], "value": v["value"],
                                           "lines": {"unit": self.p, "from": v["line"], "to": v["line"]},
                                           "model_ids": [v["field"]], "evidence": v["evidence"] or dedupe(x["evidence"])}
                                          for v in values]
            if len(self.form["screens"]) > 1 and len(screens) == 1:
                rule["screen"] = screens[0]
            self.form["rules"].append(rule)
            made.append(rule)
            if unresolved:
                self.unresolved.append((rule, texts["message"], unresolved))
        return made

    def rename(self):
        """Every reference by name follows the renames and the merge: opRefs, form names, entry names."""
        op_map, entry_maps = {}, {}
        for r, o in self.d.ops():
            old, new = self.old_refs.get(id(o)), f"{r['name']}.{o['name']}"
            if old and old != new:
                op_map[old] = new
        form_map = {old: self.moved.get(id(f), f)["name"] for old, f in self.form_objs.items()}
        form_map = {old: new for old, new in form_map.items() if old != new}
        res_map = {}
        for ref, new in op_map.items():
            res_map[ref.split(".")[0]] = new.split(".")[0]

        def opr(x):
            return op_map.get(x, x)

        def fm(x):
            return form_map.get(x, x)

        for f in self.d.S["forms"]:
            if f["resource"] in res_map:
                f["resource"] = res_map[f["resource"]]
            emap = entry_maps.setdefault(f["name"], {})
            for e in f["entries"]:
                old_ref = e["operation"]
                e["operation"] = opr(old_ref)
                if old_ref != e["operation"] and e["name"] == old_ref.split(".", 1)[1]:
                    emap[e["name"]] = e["operation"].split(".", 1)[1]
                    e["name"] = emap[e["name"]]
        for f in self.d.S["forms"]:
            for r in f["rules"]:
                if "operations" in r:
                    r["operations"] = dedupe(opr(x) for x in r["operations"])
            for k in f["keys"]:
                if k["does"] == "entry":
                    k["target"] = entry_maps.get(f["name"], {}).get(k["target"], k["target"])
                elif k["does"] == "navigate":
                    k["target"] = fm(k["target"])
            for n in f["navigation"]:
                n["to"] = fm(n["to"])
                if n.get("entry") is not None:
                    n["entry"] = entry_maps.get(n["to"], {}).get(n["entry"], n["entry"])
            for li in f["lists"]:
                for a in li.get("actions") or []:
                    a["form"] = fm(a["form"])
                    a["entry"] = entry_maps.get(a["form"], {}).get(a["entry"], a["entry"])
            f["navigation"] = [n for n in f["navigation"] if n["to"] != f["name"]]
        for o in [o for _, o in self.d.ops()]:
            if isinstance(o.get("uses_version"), dict):
                o["uses_version"] = self.d.ref(o["uses_version"])
            elif isinstance(o.get("uses_version"), str):
                o["uses_version"] = opr(o["uses_version"])
        for m in self.d.R["messages"]:
            m["operations"] = dedupe(opr(x) for x in m["operations"])
            m["forms"] = dedupe(fm(x) for x in m["forms"])
        for n in self.d.R["not_available"]:
            n["operations"] = dedupe(opr(x) for x in n["operations"])
            n["forms"] = dedupe(fm(x) for x in n["forms"])
        login = self.d.A.get("login")
        if login:
            login["form"] = fm(login["form"])
            login["operation"] = opr(login["operation"])
        for acc in self.d.A.get("access") or []:
            acc["forms"] = dedupe(fm(x) for x in acc["forms"])
            acc["operations"] = dedupe(opr(x) for x in acc["operations"])

        def walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k in ("operation", "uses_version") and isinstance(v, str):
                        node[k] = opr(v)
                    elif k == "operations" and isinstance(v, list):
                        node[k] = dedupe(opr(x) if isinstance(x, str) else x for x in v)
                    elif k == "form" and isinstance(v, str):
                        node[k] = fm(v)
                    elif k == "forms" and isinstance(v, list):
                        node[k] = dedupe(fm(x) if isinstance(x, str) else x for x in v)
                    else:
                        walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        for q in self.d.D["questions"]:
            walk(q.get("proposal"))

    def apply_questions(self, questions, made, reviewed):
        D = self.d.D
        D["questions"] = [q for q in D["questions"] if q["id"] not in self.settled]
        for qid, x in reviewed.items():
            q = next((q for q in D["questions"] if q["id"] == qid), None)
            if q is None:
                continue
            q["question"] = q["question"].rstrip() + f" (Judgment of {self.p} left it for review: {x['why'].strip()})"
            if "proposal" in x:
                q["proposal"] = x["proposal"]
        asked_rules = set()
        for x, doc, target in questions:
            if isinstance(target, tuple):
                i = target[1]
                if not (0 <= i < len(made)):
                    self.bad("answer/questions", f"rule {i} is no rule the answer adds")
                    continue
                target = made[i]
                asked_rules.add(id(target))
            q = {"id": x["id"], "kind": x["kind"], "document": doc, "path": "", "question": x["question"],
                 "proposal": x["proposal"], "answer": None, "model_ids": sorted(set(x["model_ids"])),
                 "evidence": dedupe(x["evidence"])}
            D["questions"].append(q)
            self.anchors[q["id"]] = (doc, target, [])
            self.new_questions.append(q["id"])
        taken = {q["id"] for q in D["questions"]}
        for rule in made:
            if rule["kind"] == "custom" and id(rule) not in asked_rules:
                base = f"rule_{self.form['name']}_{rule['field']}"
                qid, n = base, 2
                while qid in taken:
                    qid, n = f"{base}_{n}", n + 1
                taken.add(qid)
                ln = rule["lines"]
                q = {"id": qid, "kind": "rule", "document": "screens.json", "path": "",
                     "question": f"The check of {self.p} at lines {ln['from']}-{ln['to']} is no standard rule the "
                                 f"client can run: {rule['params'].get('description', '')}. Proposed: it stays the "
                                 f"program's (server only): the program runs unchanged and its message comes back "
                                 f"as it returns it; the client does not check it. Keep it so?",
                     "proposal": {"keep": True, "description": rule["params"].get("description"),
                                  "message": rule["message"], "runs": SERVER_ONLY},
                     "answer": None, "model_ids": rule["model_ids"], "evidence": rule["evidence"]}
                D["questions"].append(q)
                self.anchors[qid] = ("screens.json", rule, [])
                self.new_questions.append(qid)
        for rule, text, names in getattr(self, "unresolved", []):
            base = f"message_{self.form['name']}_{rule['field']}"
            qid, n = base, 2
            while qid in taken:
                qid, n = f"{base}_{n}", n + 1
            taken.add(qid)
            ln = rule["lines"]
            q = {"id": qid, "kind": "rule", "document": "screens.json", "path": "",
                 "question": f"The message {text!r} of the check of {self.p} at lines {ln['from']}-{ln['to']} holds "
                             f"values the program fills at run time ({', '.join('{' + x + '}' for x in names)}): no "
                             f"literal reaches them, so it is no client message. Proposed: the client shows no text "
                             f"of its own for this check (the rule has no message); the program's message comes back "
                             f"as it returns it.",
                 "proposal": {"keep": True, "message": None, "shown": SERVER_ONLY},
                 "answer": None, "model_ids": rule["model_ids"], "evidence": rule["evidence"]}
            D["questions"].append(q)
            self.anchors[qid] = ("screens.json", rule, [])
            self.new_questions.append(qid)
        for q in D["questions"]:
            doc_name, anchor, tail = self.anchors.get(q["id"], (q["document"], None, None))
            if anchor is None:
                continue
            anchor = self.moved.get(id(anchor), anchor)
            base = find_path(self.d.docs[doc_name], anchor)
            if base is None:
                continue
            q["path"] = base + "".join("/" + t.replace("~", "~0").replace("/", "~1") for t in tail)

    def decided(self):
        """An entry the judgment touched is decided_by judgment once no open judgment question is about it."""
        placed = set(self.d.placed()) | {self.p}
        open_owners = []
        for q in self.d.D["questions"]:
            role = self.d.role(q)
            if role:
                open_owners.append(self.d.owner(q, role))
        for r, o in self.own_ops:
            if any(x is o for x in open_owners):
                o["decided_by"] = "discovery-proposal"
        for r in {id(r): r for r, _ in self.own_ops}.values():
            if not any(x is r for x in open_owners) and all(o["decided_by"] == "judgment" for o in r["operations"]):
                r["decided_by"] = "judgment"
        f = self.form
        if f is not None and set(f["programs"]) <= placed and not any(x is f for x in open_owners):
            f["decided_by"] = "judgment"
        elif f is not None and f["decided_by"] == "judgment" and set(f["programs"]) - placed:
            f["decided_by"] = "discovery-proposal"


def place(design, answer):
    """(problems, record): the problems of the answer, or none and what to record in design/judgment/."""
    if design.java:
        return java_judgment.place(design, answer)
    work = copy.deepcopy(design.docs)
    pl = Placement(design, answer)
    problems = pl.run()
    if problems:
        design.docs = work
        return problems, None
    return [], {"program": pl.p, "answer": answer, "settled": pl.settled, "reviewed": pl.reviewed,
                "questions": pl.new_questions}
