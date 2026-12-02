"""java_judgment.py: the judgment bundles of the page variant (design spec §6): one bundle per web class, and how its
answer is checked and placed into the drafts. judgment.Design and judgment.place hand a Java model over to this
module; references/answer.md ("The answer for a web class") is the answer's contract.

A bundle is one web class (the Java "screen program"): its source lines and those of the web classes it delegates to
(a front controller's action class), its routines with the service methods each reaches and the operation running
it, the pages using it (owned or read-only, below), the operations it reaches, its messages, the questions its answer
settles and those shown for context, and an answer template.

Order: the front controllers first (the servlets page forms post to), then the other web classes the pages use as
beans or that the questions are about, in model order.

Ownership (spec §6): a page's form-level answers (`names`, `merges`) belong to the web class whose action methods
its commands and forms call most (ties: the class bound by most of its fields, then the first in model order); the
other bundles see the page read-only and answer only their own rules, messages, state and parameter sources.

Links: a front controller's answer maps each `action` value its forms send to the service routines that branch
calls (`actions`) and assigns the page forms whose target the page does not state (`targets`, the candidates); a
class calling the application's REST API through an HTTP client names the endpoint each such routine reaches
(`endpoints`). An answer giving links re-runs the discovery's form pass (java_discover.JavaDiscovery.form_pass) with
every link placed so far, then places again the form-level parts of every answer placed before it (names, rules,
messages, merges, reviews), each form found again by its pages. The questions the pass yields are added (node 3
answers every question after ALL_DONE).

Nothing here knows an application: every name comes from the model and the drafts.
"""
import copy
import json
import re
from pathlib import Path

import java_discover
import java_model
import validate
from discover import _ev, unique

NAME = re.compile(r"^[a-z][a-z0-9_]*$")
ANSWER_KEYS = {"_why", "program", "names", "rules", "messages", "state", "params", "actions", "targets", "shows",
               "endpoints", "merges", "review"}
RULE_KINDS = ["required", "length", "numeric", "decimal", "date", "in", "range", "pattern", "custom"]
SOURCE = re.compile(r"^(request|state)\.[a-z][a-z0-9_]*$|^literal:")
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
# a call whose text goes to a log, not to a page
LOGGING = ("library:java.util.logging.", "library:org.slf4j.", "library:org.apache.log4j.",
           "library:org.apache.logging.", "library:java.io.PrintStream")
HELPER_LINES = 10
ACCESSOR = re.compile(r"^(get|set|is)[A-Z]")
# what a bundle shows of a page screen: its elements, without citations or model internals
SCREEN_KEYS = ("id", "path", "title", "beans", "name", "class", "forms", "to", "method", "params", "fields",
               "component", "binding", "text", "label", "required", "checks", "validator", "value", "options",
               "commands", "action", "outputs", "tables", "var", "columns", "header", "links", "messages")
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")
TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "java_answer.json"
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "'": "'", "\\": "\\"}


def _unescape(text):
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(0)), text)


class JavaBundles:
    """The Java side of judgment.Design: bundles, ownership, the source lines of a unit."""

    def __init__(self, design):
        self.d = design
        self.ex = design.ex
        self.jm = java_model.JavaModel(self.ex)
        self.order = {uid: i for i, uid in enumerate(self.ex.units)}
        self._calls = {}

    # -------------------------------------------------------------------------------- the model
    def fcs(self):
        return sorted(self.jm.front_controllers(), key=lambda u: self.order.get(u, 1e9))

    def bean_classes(self):
        out = set()
        for s in self.ex.screens.values():
            if s.get("layout") == "page":
                out |= {b.get("class") for b in s.get("beans") or [] if b.get("class")}
        return out

    def programs(self):
        """The web classes the judgment is asked about: front controllers first, then in model order the web
        classes pages use as beans and those an open question or a drafted message is about."""
        fcs = self.fcs()
        used = {u for f in self.d.S["forms"] for u in f["programs"]}
        about = {u for u in self.bean_classes() if u in used}
        about |= {m["program"] for m in self.d.R["messages"] if m.get("decided_by") == "discovery-proposal"}
        for q in self.d.D["questions"]:
            if self.http_question(q):
                about.add(self.jm._unit_id(q["model_ids"][0]))
        about = {u for u in about if u in self.ex.units and self.jm._is_web(u)}
        rest = sorted(about - set(fcs), key=lambda u: self.order.get(u, 1e9))
        return fcs + rest

    def is_fc(self, p):
        return p in self.fcs()

    def delegates(self, p):
        """The web classes p's routines reach through web calls that are no bundle of their own (an action class a
        front controller hands each request to)."""
        bundles = set(self.programs())
        out, seen = [], set()
        stack = [r["id"] for r in self.ex.units[p].get("routines") or []]
        while stack:
            rid = stack.pop(0)
            if rid in seen:
                continue
            seen.add(rid)
            for c in (self.jm.routines.get(rid) or {}).get("calls") or []:
                for t in [c.get("target")] + list(c.get("candidates") or []):
                    if not t or t.startswith("library:"):
                        continue
                    u = self.jm._unit_id(t)
                    if u in self.ex.units and self.jm._is_web(u) and u != p and u not in bundles:
                        if u not in out:
                            out.append(u)
                        stack.append(t)
        return out

    def units_of(self, p):
        return [p] + self.delegates(p)

    def service_calls(self, p):
        """[{routine, interface, line, evidence, via}] the routines of p (and of its delegates, through web calls)
        reach."""
        if p not in self._calls:
            out, seen = [], set()
            for r in self.ex.units[p].get("routines") or []:
                for c in self.jm.service_calls(r["id"]):
                    if c["routine"] not in seen:
                        seen.add(c["routine"])
                        out.append(c)
            self._calls[p] = out
        return self._calls[p]

    def reached_ids(self, p):
        return {x for c in self.service_calls(p) for x in (c["routine"], c["interface"]) if x}

    def lines_text(self, unit, a, b):
        """The source text of lines a..b of a unit (from the export's items), or None when not all are there."""
        lines = {}
        for it in self.ex.items.values():
            if it.get("unit") != unit:
                continue
            for part in it.get("source") or []:
                start = (part.get("lines") or [None])[0]
                if not isinstance(start, int):
                    continue
                for i, t in enumerate((part.get("text") or "").split("\n")):
                    lines.setdefault(start + i, t)
        if not all(n in lines for n in range(a, b + 1)):
            return None
        return "\n".join(lines[n] for n in range(a, b + 1))

    def literal_in(self, text, unit, a, b):
        """Whether every literal piece of a text ({placeholders} aside) occurs in lines a..b of the unit."""
        src = self.lines_text(unit, a, b)
        if src is None:
            return False
        srcs = [src, _unescape(src)]
        pieces = [x for x in _PLACEHOLDER.split(text) if x.strip()]
        return bool(pieces) and all(any(x in s for s in srcs) for x in pieces)

    def routine_span(self, unit, line):
        """(from, to) of the unit's narrowest routine holding the line, else the lines given."""
        spans = [tuple(r["lines"]) for r in self.ex.units.get(unit, {}).get("routines") or []
                 if isinstance(r.get("lines"), list) and r["lines"][0] <= line <= r["lines"][1]]
        return min(spans, key=lambda s: s[1] - s[0]) if spans else (line, line)

    def service_lines(self, unit, a, b):
        """The service calls of the unit's routines on lines a..b (a check calling one stays on the server)."""
        out = []
        for r in self.ex.units.get(unit, {}).get("routines") or []:
            for c in r.get("calls") or []:
                if isinstance(c.get("line"), int) and a <= c["line"] <= b and c.get("target") \
                        and not self.jm._skipped(c["target"], accessors=False) \
                        and not self.jm._is_web(self.jm._unit_id(c["target"])) and self.jm._is_service(c):
                    out.append(c["target"])
        return out

    # -------------------------------------------------------------------------------- the drafts
    def op_identity(self, o):
        return o["call"].get("interface") or o["call"]["routine"]

    def ops_reached(self, p, extra=()):
        """[(ref, op)] the operations p reaches: service routines its routines call, and links (placed or given)."""
        ids = self.reached_ids(p) | set(extra) | self.linked_ids(p)
        return [(self.d.ref(o), o) for _, o in self.d.ops()
                if "call" in o and (o["call"]["routine"] in ids or o["call"].get("interface") in ids)]

    def linked_ids(self, p):
        out = set()
        for rec in self.d.placed().values():
            a = rec.get("answer") or {}
            if a.get("program") != p:
                continue
            for x in a.get("actions") or []:
                out |= set(x.get("calls") or [])
            for x in rec.get("links", {}).get("endpoints", []):
                out |= set(x[1])
        return out

    def http_question(self, q):
        return q["id"].startswith("endpoint_") and q["document"] == "resources.json" and q.get("model_ids") \
            and q["model_ids"][0] in self.jm.routines

    def candidate(self, q):
        """(page, n) of a page form whose target the page does not state (an endpoint_<page>_<n> question with no
        proposal), else None."""
        if not (q["id"].startswith("endpoint_") and q["document"] == "screens.json" and q.get("proposal") is None):
            return None
        m = re.search(r"_(\d+)$", q["id"])
        return (q["model_ids"][0], int(m.group(1))) if m and q.get("model_ids") else None

    def bean_question(self, q):
        """A bean_<page>_<name> question: a name the page reads that no bean of the model is (e.g. a request
        attribute a front controller sets before it forwards to the page)."""
        return q["id"].startswith("bean_") and q["document"] == "screens.json" and bool(q.get("model_ids")) \
            and (self.ex.screens.get(q["model_ids"][0]) or {}).get("layout") == "page"

    def targets_placed(self):
        out = {}
        for rec in self.d.placed().values():
            for sid, n, unit in rec.get("links", {}).get("targets", []):
                out[(sid, n)] = unit
        return out

    def owner(self, form, extra_targets=None):
        """The web class owning a page form's form-level answers (spec §6), or None (a page using none)."""
        if form.get("layout") != "page":
            return None
        bundles = set(self.programs())
        count, bound = {}, {}
        targets = dict(self.targets_placed())
        targets.update(extra_targets or {})
        for sid in form["screens"]:
            s = self.ex.screens.get(sid) or {}
            beans = {b["name"]: b.get("class") for b in s.get("beans") or [] if b.get("name")}
            n = 0
            for f in s.get("forms") or []:
                to = f.get("to") or ""
                for c in f.get("commands") or []:
                    act = c.get("action") if isinstance(c.get("action"), dict) else {}
                    if beans.get(act.get("bean")) and act.get("method"):
                        count[beans[act["bean"]]] = count.get(beans[act["bean"]], 0) + 1
                if to.startswith("endpoint:") or ("method" in f and not to):
                    n += 1
                    unit = None
                    if to:
                        verb, _, path = to[len("endpoint:"):].partition(" ")
                        m = self.jm._match(path, (f.get("method") or verb or "ANY").upper())
                        unit = m[0][2] if m else None
                    else:
                        unit = targets.get((sid, n))
                    if unit:
                        count[unit] = count.get(unit, 0) + 1
        for x in form.get("fields") or []:
            if x.get("binding"):
                u = self.jm._unit_id(x["binding"])
                bound[u] = bound.get(u, 0) + 1
        cands = [u for u in dict.fromkeys(list(form["programs"]) + list(count)) if u in bundles]
        if not cands:
            return None
        return min(cands, key=lambda u: (-count.get(u, 0), -bound.get(u, 0), self.order.get(u, 1e9)))

    def forms_of(self, p):
        """[(form, owned)] the page forms using p (or its delegates), and the candidates' forms for a front
        controller."""
        units = set(self.units_of(p))
        out = []
        for f in self.d.S["forms"]:
            if f.get("layout") != "page":
                continue
            if units & set(f["programs"]):
                out.append((f, self.owner(f) == p))
        return out

    # -------------------------------------------------------------------------------- questions
    def questions_for(self, p):
        """(must settle [(q, role)], may settle [(q, role)], shown [q])."""
        mine, may, review = [], [], []
        own_routines = {r["id"] for u in self.units_of(p) for r in self.ex.units[u].get("routines") or []}
        forms = self.forms_of(p)
        owned = {f["name"] for f, o in forms if o}
        pages = {s for f, _ in forms for s in f["screens"]}
        reached = {id(o) for _, o in self.ops_reached(p)}
        fc = self.is_fc(p)
        for q in self.d.D["questions"]:
            t = judgment_tokens(q["path"])
            if self.http_question(q) and q["model_ids"][0] in own_routines:
                mine.append((q, "endpoints"))
            elif q["kind"] == "condition" and q["document"] == "resources.json" and len(t) == 2 \
                    and t[0] == "messages" and (self.d.target(q) or {}).get("program") in self.units_of(p):
                mine.append((q, "messages"))
            elif q["id"].startswith("name_form_") and q["document"] == "screens.json" and len(t) == 2 \
                    and (self.d.target(q) or {}).get("name") in owned:
                may.append((q, "names"))
            elif q["id"].startswith("param_") and len(t) == 8 and t[0] == "resources" and \
                    id(self.d.target_op(q)) in reached:
                may.append((q, "params"))
            elif fc and self.candidate(q):
                may.append((q, "targets"))
            elif fc and self.bean_question(q):
                may.append((q, "shows"))
            elif set(q.get("model_ids") or []) & (set(self.units_of(p)) | own_routines | pages):
                review.append(q)
        return mine, may, review

    # -------------------------------------------------------------------------------- the bundle
    def bundle(self, p):
        """The bundle of web class p, kept small (node 3 judges every bundle of an application in one
        conversation): the source of the class and of its delegates, its routines (with their evidence id and the
        operations their service calls run), its owned pages' elements, the other forms using it by reference, the
        operations it reaches projected to what an answer names, and its questions."""
        u = self.ex.units[p]
        mine, may, review = self.questions_for(p)
        refs = self.op_refs()
        asked = {q["model_ids"][0] for q, role in mine if role == "endpoints"}
        routines = []
        for uid in self.units_of(p):
            for r in self.ex.units[uid].get("routines") or []:
                sc = self.jm.service_calls(r["id"])
                # a plain accessor or constructor (it calls nothing) says nothing an answer needs
                if not r.get("calls") and (r.get("kind") == "constructor" or ACCESSOR.match(r.get("name") or "")) \
                        and r["id"] not in asked:
                    continue
                # the service calls the routine makes itself (those of the web routines it calls are theirs), each
                # [routine or interface id, opRef, line, ev id]; the calls passing a text: [line, ev id]
                own = [c for c in sc if c["via"][-1] == r["id"]]
                routines.append({
                    "id": r["id"], "lines": r.get("lines"), "evidence": (r.get("evidence") or [None])[0],
                    "calls": [[c["interface"] or c["routine"], refs.get(c["interface"]) or refs.get(c["routine"]),
                               c["line"], (c["evidence"] or [None])[0]] for c in own],
                    "texts": [[c["line"], c["evidence"][0]] for c in r.get("calls") or []
                              if '"' in (c.get("expr") or "") and c.get("evidence") and isinstance(c.get("line"), int)
                              and not (c.get("target") or "").startswith(LOGGING)]})
        forms = self.forms_of(p)
        pages = []
        for f, owned in forms:
            page = {"form": f["name"], "owned": owned, "owner": self.owner(f), "screens": f["screens"],
                    "inputs": [x["name"] for x in f["fields"] if x["input"]],
                    "entries": {e["name"]: e["operation"] for e in f["entries"]}}
            if owned:
                page.update({"title": f["title"], "kind": f["kind"],
                             "fields": [[x["name"], x["element"], x["label"], x["input"]] for x in f["fields"]],
                             "lists": [{"name": lst["name"], "columns": [c["name"] for c in lst["columns"]]}
                                       for lst in f["lists"]],
                             "actions": [[a["label"], a["entry"]] for a in f["actions"]],
                             "elements": [lean(dict(self.ex.screens[sid], id=sid), SCREEN_KEYS)
                                          for sid in f["screens"]]})
            pages.append(page)
        candidates = []
        for q, role in may:
            if role == "targets":
                sid, n = self.candidate(q)
                pf = self.page_form(sid, n) or {}
                candidates.append({"question": q["id"], "page": sid, "form": n,
                                   "draft_form": next((f["name"] for f in self.d.S["forms"] if sid in f["screens"]),
                                                      None),
                                   "element": lean(pf, ("screen", "method", "params", "fields", "commands", "id",
                                                        "label"))})
        delegates = [{"unit": x, "file": self.ex.units[x].get("file"), "lines": self.ex.units[x].get("lines"),
                      "source": source_parts(self.ex, x)} for x in self.delegates(p)]
        ops = []
        for ref, o in self.ops_reached(p):
            c = o["call"]
            op = {"operation": ref, "kind": o["kind"], "call": c.get("interface") or c["routine"],
                  "params": [[x["name"], x["from"]] for x in c["params"]],
                  "returns": c["returns"]["type"] + ("[]" if c["returns"]["collection"] else "")}
            for k in ("state_to", "endpoint"):
                if o.get(k):
                    op[k] = o[k]
            ops.append(op)
        return {
            "status": "BUNDLE", "variant": "page", "program": p, "file": u.get("file"), "lines": u.get("lines"),
            "contract": "references/answer.md (The answer for a web class)",
            "front_controller": self.is_fc(p),
            "evidence": list(u.get("evidence") or []),
            "source": source_parts(self.ex, p),
            "delegates": delegates,
            "routines": routines,
            "helpers": self.helpers(p),
            "pages": pages,
            **dict(zip(("related_forms", "related_routines"), self.related_forms(p, forms))),
            "candidates": candidates,
            "action_values": sorted(self.action_values(p)) if self.is_fc(p) else [],
            "served_endpoints": [[f"{e['method']} {e['path']}", refs.get(e["routine"])] for e in self.jm.endpoints()]
            if any(role == "endpoints" for _, role in mine) else [],
            "operations": ops,
            "returned_fields": self.returned_fields(ops),
            "messages": [{"id": m["id"], "text": m["text"], "program": m["program"], "operations": m["operations"],
                          "forms": m["forms"], "decided_by": m["decided_by"]}
                         for m in self.d.R["messages"] if m["program"] in self.units_of(p)],
            "questions": [{"id": q["id"], "settles": role, "question": q["question"], "proposal": q["proposal"]}
                          for q, role in mine],
            "optional": [self.optional(q, role) for q, role in may if role != "targets"],
            "for_review": [q["id"] for q in review],
            "answer_template": self.template(p, mine, may, forms),
        }

    def helpers(self, p):
        """The short utility routines (no service, no web class, at most HELPER_LINES lines) the class and its
        delegates call that read static fields of their class (a lookup table, e.g. the page a constant names): each
        with its text and the declarations of those fields, so an answer can read what they return."""
        out, seen = [], set()
        for uid in self.units_of(p):
            for r in self.ex.units[uid].get("routines") or []:
                for c in r.get("calls") or []:
                    t = c.get("target") or ""
                    h = self.jm.routines.get(t)
                    if h is None or t in seen or self.jm._is_web(self.jm._unit_id(t)) or self.jm._is_service(c):
                        continue
                    seen.add(t)
                    hl = h.get("lines") or [0, 1 << 30]
                    hu = self.jm._unit_id(t)
                    statics = [f for f in (self.ex.fields.get(x) for x in h.get("reads") or [])
                               if f and f.get("static") and isinstance(f.get("lines"), list)
                               and (f.get("id") or "").startswith(hu + "#")]
                    if hl[1] - hl[0] + 1 > HELPER_LINES or not statics:
                        continue
                    out.append({"routine": t, "lines": hl, "evidence": (h.get("evidence") or [None])[0],
                                "text": self.lines_text(hu, *hl),
                                "reads": [{"field": f["id"], "lines": f["lines"],
                                           "evidence": (f.get("evidence") or [None])[0],
                                           "text": self.lines_text(hu, *f["lines"])} for f in statics]})
        return out

    def configures(self, units):
        """The configuration routines (java_discover: static setters of a non-web class's settings) the units'
        routines call themselves."""
        if not hasattr(self, "_jd"):
            self._jd = java_discover.JavaDiscovery(self.ex)
        out = set()
        for uid in units:
            for r in (self.ex.units.get(uid) or {}).get("routines") or []:
                out |= {c["target"] for c in r.get("calls") or [] if c.get("target") and self._jd._configures(c["target"])}
        return out

    def related_forms(self, p, forms):
        """The other forms running what the class runs (a merge may name them): operations it reaches, or the
        configuration routines it calls. ([{form, owner, screens, evidence (each page's), shared}], [[routine id,
        ev id]] the routines of those forms' web classes calling what is shared.)"""
        mine = {id(f) for f, _ in forms}
        reached = {ref for ref, _ in self.ops_reached(p)}
        config = self.configures(self.units_of(p))
        out, routines = [], {}
        for f in self.d.S["forms"]:
            if id(f) in mine or f.get("layout") != "page":
                continue
            progs = [u for u in f["programs"] if u in self.ex.units and self.jm._is_web(u)]
            shared = sorted({e["operation"] for e in f["entries"] if e["operation"] in reached})
            shared_config = config & self.configures(progs)
            if not shared and not shared_config:
                continue
            out.append({"form": f["name"], "owner": self.owner(f), "screens": f["screens"],
                        "evidence": [e for sid in f["screens"] for e in (self.ex.screens[sid].get("evidence") or [])[:1]],
                        "shared": shared + sorted(shared_config)})
            for u in progs:
                for r in self.ex.units[u].get("routines") or []:
                    hit = any(c.get("target") in shared_config for c in r.get("calls") or []) or any(
                        c["via"][-1] == r["id"] and self.op_refs().get(c["interface"] or c["routine"]) in shared
                        for c in self.jm.service_calls(r["id"]))
                    if hit:
                        routines.setdefault(r["id"], (r.get("evidence") or [None])[0])
        return out, [[r, ev] for r, ev in routines.items()]

    def returned_fields(self, ops):
        """{type: [field ids]} of the one object (not a collection) each operation returns: a `state` value is
        kept from one of them."""
        out = {}
        for o in ops:
            t = o["returns"]
            if t in out or t.endswith("[]") or t not in self.ex.units:
                continue
            out[t] = [f["id"] for f in self.ex.units[t].get("fields") or [] if not f.get("static")]
        return out

    def op_refs(self):
        refs = {}
        for _, o in self.d.ops():
            if "call" in o:
                refs.setdefault(o["call"]["routine"], self.d.ref(o))
                if o["call"].get("interface"):
                    refs.setdefault(o["call"]["interface"], self.d.ref(o))
        return refs

    def optional(self, q, role):
        """A question the answer may settle, as much of it as the answer names."""
        if role == "names":
            return {"id": q["id"], "settles": role, "form": self.d.target(q)["name"]}
        if role == "params":
            return {"id": q["id"], "settles": role, "operation": self.d.ref(self.d.target_op(q)),
                    "param": self.d.target_param(q)["name"], "proposal": q["proposal"]}
        return {"id": q["id"], "settles": role, "page": q["model_ids"][0]}

    def page_form(self, sid, n):
        """The n-th form with a target of a page (its folded parts included, in the discovery's order)."""
        jd = java_discover.JavaDiscovery(self.ex)
        k = 0
        for part in jd._parts(sid, jd._folded()):
            for f in self.ex.screens[part].get("forms") or []:
                if (f.get("to") or "").startswith("endpoint:") or ("method" in f and f.get("to") is None):
                    k += 1
                    if k == n:
                        return {"screen": part, **f}
        return None

    def action_values(self, p, extra_targets=None):
        """The parameter values the forms posting to front controller p (and the candidates) send."""
        forms = []
        for sid, s in self.ex.screens.items():
            if s.get("layout") != "page":
                continue
            for f in s.get("forms") or []:
                to = f.get("to") or ""
                if to.startswith("endpoint:"):
                    verb, _, path = to[len("endpoint:"):].partition(" ")
                    m = self.jm._match(path, (f.get("method") or verb or "ANY").upper())
                    if m and m[0][2] == p:
                        forms.append(f)
        # the candidates still open, and those assigned to p
        for q in self.d.D["questions"]:
            if self.candidate(q):
                forms.append(self.page_form(*self.candidate(q)) or {})
        for (sid, n), unit in {**self.targets_placed(), **(extra_targets or {})}.items():
            if unit == p:
                forms.append(self.page_form(sid, n) or {})
        out = set()
        for f in forms:
            out |= {str(v) for v in (f.get("params") or {}).values()}
            for c in f.get("commands") or []:
                out |= {str(v) for v in (c.get("params") or {}).values()}
        return out

    def template(self, p, mine, may, forms):
        """templates/java_answer.json for p: the keys that apply to p, empty (the bundle's `optional`, `candidates`
        and `messages` list what they may hold), the action values of a front controller and the routines an
        endpoint question asks about prefilled."""
        a = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        a["program"] = p
        if self.is_fc(p):
            a["actions"] = [{"value": v, "calls": [], "evidence": []} for v in sorted(self.action_values(p))]
        else:
            for k in ("actions", "targets", "shows"):
                del a[k]
        if any(role == "endpoints" for _, role in mine):
            a["endpoints"] = [{"routine": q["model_ids"][0], "method": "<GET|POST|...>", "path": "</path>",
                               "evidence": []} for q, role in mine if role == "endpoints"]
        else:
            del a["endpoints"]
        return a


_DOC_COMMENT = re.compile(r"/\*\*.*?\*/", re.S)


def source_parts(ex, unit):
    """The unit's source as the export's items give it, [{lines: [first, last], text}], its documentation
    comments (/** ... */) blanked line for line, so every line keeps its number."""
    return [{"lines": x.get("lines"), "text": _DOC_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"),
                                                                x.get("text") or "")} for x in ex.source(unit)]


def lean(node, keys):
    """A copy of node keeping only the given keys (at every depth) and dropping empty values."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in keys:
                v = lean(v, keys)
                if v not in (None, [], {}, ""):
                    out[k] = v
        return out
    if isinstance(node, list):
        return [lean(x, keys) for x in node]
    return node


def judgment_tokens(path):
    return [x.replace("~1", "/").replace("~0", "~") for x in path.split("/")[1:]] if path else []


# ------------------------------------------------------------------------------------------- placing an answer

class JavaPlacement:
    def __init__(self, design, answer):
        self.d = design
        self.jb = design.jw
        self.a = answer
        self.problems = []
        self.settled = []
        self.reviewed = []
        self.new_questions = []

    def bad(self, where, text):
        self.problems.append(f"{where}: {text}")

    def evidence(self, where, ev):
        if not isinstance(ev, list) or not ev:
            self.bad(where, "cites no evidence")
            return
        for i, x in enumerate(ev):
            if not isinstance(x, str) or x not in self.d.model.evidence:
                self.bad(f"{where}/{i}", f"unknown evidence id {x}")

    def lines(self, where, ln, units):
        """A {unit, from, to} inside one of the units' lines; True when good."""
        if not isinstance(ln, dict) or not all(isinstance(ln.get(k), int) for k in ("from", "to")):
            self.bad(where, "is not {unit, from, to}")
            return False
        if ln.get("unit") not in units:
            self.bad(where + "/unit", f"{ln.get('unit')} is not {' or '.join(units)}")
            return False
        span = self.d.model.unit_lines.get(ln["unit"])
        if ln["from"] > ln["to"] or (span and not (span[0] <= ln["from"] and ln["to"] <= span[1])):
            self.bad(where, f"lines {ln['from']}-{ln['to']} are not lines of {ln['unit']}"
                            + (f" ({span[0]}-{span[1]})" if span else ""))
            return False
        return True

    def items(self, key):
        v = self.a.get(key, [])
        if not isinstance(v, list):
            self.bad(f"answer/{key}", "is not a list")
            return []
        return [(f"answer/{key}/{i}", x) for i, x in enumerate(v) if isinstance(x, dict) or
                self.bad(f"answer/{key}/{i}", "is not an object")]

    def settle(self, q, where):
        if q["id"] in self.review_ids:
            self.bad(where, f"settles question {q['id']}, which the answer also leaves for review")
        elif q["id"] not in self.settled:
            self.settled.append(q["id"])

    # ---------------------------------------------------------------------------------- run
    def run(self):
        a = self.a
        if not isinstance(a, dict):
            self.bad("answer", "is not a JSON object")
            return self.problems
        for k in a:
            if k not in ANSWER_KEYS:
                self.bad(f"answer/{k}", "is not a key of the answer for a web class (references/answer.md)")
        p = a.get("program")
        if p not in self.jb.programs():
            self.bad("answer/program", f"{p} is no web class the drafts ask about")
            return self.problems
        if p in self.d.placed():
            self.bad("answer/program", f"the answer for {p} is already placed")
            return self.problems
        self.p = p
        self.units = self.jb.units_of(p)
        self.fc = self.jb.is_fc(p)
        self.mine, self.may, self.shown = self.jb.questions_for(p)
        self.qids = {q["id"]: q for q, _ in self.mine} | {q["id"]: q for q, _ in self.may} | \
            {q["id"]: q for q in self.shown}
        self.check_review()
        self.targets = self.check_targets()
        self.forms = {f["name"]: (f, owned) for f, owned in self.jb.forms_of(p)}
        # the forms the candidates assigned to this controller are its own (it is their owner once linked)
        for sid, n in self.targets:
            f = next((f for f in self.d.S["forms"] if sid in f["screens"]), None)
            if f is not None:
                self.forms[f["name"]] = (f, self.jb.owner(f, {k: p for k in self.targets}) in (p, None))
        self.idents = {}
        for _, o in self.d.ops():
            if "call" in o:
                self.idents[o["call"]["routine"]] = self.jb.op_identity(o)
                if o["call"].get("interface"):
                    self.idents[o["call"]["interface"]] = self.jb.op_identity(o)
        self.links_actions = self.check_actions()
        self.links_shows = self.check_shows()
        self.links_endpoints = self.check_endpoints()
        extra = {c for x in self.links_actions + self.links_shows + self.links_endpoints for c in x[1]}
        self.reached = {ref: o for ref, o in self.jb.ops_reached(p, extra)}
        self.check_state()
        self.check_params()
        self.check_names()
        self.check_rules()
        self.check_messages()
        self.check_merges()
        for q, role in self.mine:
            if q["id"] not in self.review_ids and q["id"] not in self.settled:
                self.bad("answer", f"question {q['id']} ({role}) is neither settled nor left for review")
        if self.problems:
            return self.problems

        anchors = Anchors(self.d)
        self.apply_state()
        self.apply_params()
        D = self.d.D
        D["questions"] = [q for q in D["questions"] if q["id"] not in self.settled]
        anchors.repath()
        links = {"actions": [[v, calls] for v, calls in self.links_actions],
                 "endpoints": [[r, idents] for r, idents in self.links_endpoints],
                 "targets": [[sid, n, p] for sid, n in self.targets],
                 "shows": [[sid, idents] for sid, idents in self.links_shows]}
        self.links = links
        self.forms_at = {name: list(f["screens"]) for name, (f, _) in self.forms.items()}
        rec = {"program": p, "answer": a, "links": links, "forms_at": self.forms_at}
        if any(links.values()):
            # the form pass again with every link placed, then the form-level parts of every answer placed
            records = list(self.d.placed().values())
            rebuild(self.d, records + [rec])
            for r in records:
                replay(self.d, r)
        self.new_questions = replay(self.d, rec)
        problems = validate.validate_documents(self.d.docs, self.d.model, draft=True)
        self.problems += [f"after placing, the drafts do not validate: {x}" for x in problems]
        self.rec = {**rec, "settled": self.settled, "reviewed": self.reviewed, "questions": self.new_questions}
        return self.problems

    # ---------------------------------------------------------------------------------- checks
    def check_review(self):
        self.review_ids = {}
        for w, x in self.items("review"):
            if x.get("question") not in self.qids:
                self.bad(w + "/question", f"{x.get('question')} is no question of the bundle")
                continue
            if not isinstance(x.get("why"), str) or not x["why"].strip():
                self.bad(w + "/why", "says not why the question is left for review")
            self.review_ids[x["question"]] = x
        self.reviewed = list(self.review_ids)

    def check_targets(self):
        out = []
        if "targets" in self.a and not self.fc:
            self.bad("answer/targets", f"{self.p} is no front controller: it assigns no form targets")
            return out
        cands = {q["id"]: q for q, role in self.may if role == "targets"}
        for w, x in self.items("targets"):
            q = cands.get(x.get("question"))
            if q is None:
                self.bad(w + "/question", f"{x.get('question')} is no candidate of the bundle (a page form whose "
                                          f"target the page does not state)")
                continue
            self.evidence(w + "/evidence", x.get("evidence"))
            self.settle(q, w)
            out.append(self.jb.candidate(q))
        return out

    def check_actions(self):
        out = []
        if "actions" in self.a and not self.fc:
            self.bad("answer/actions", f"{self.p} is no front controller: it maps no action values")
            return out
        values = self.jb.action_values(self.p)
        seen = set()
        for w, x in self.items("actions"):
            v = x.get("value")
            if not isinstance(v, str) or v not in values:
                self.bad(w + "/value", f"{v!r} is no action value a form posting to {self.p} sends "
                                       f"({', '.join(sorted(values))})")
                continue
            if v in seen:
                self.bad(w + "/value", f"{v!r} is mapped twice")
            seen.add(v)
            ids = self.calls(w, x.get("calls"))
            self.evidence(w + "/evidence", x.get("evidence"))
            out.append((v, ids))
        return out

    def calls(self, w, calls):
        """The operation identities of a list of service routine ids the bundle's class calls."""
        if not isinstance(calls, list):
            self.bad(w + "/calls", "is not a list of routine ids")
            return []
        reached = self.jb.reached_ids(self.p)
        ids = []
        for i, c in enumerate(calls):
            if c not in self.jb.jm.routines or self.jb.jm._is_web(self.jb.jm._unit_id(c)):
                self.bad(f"{w}/calls/{i}", f"{c} is not a service routine of the model")
            elif c not in self.idents:
                self.bad(f"{w}/calls/{i}", f"{c} is no operation's routine (no page reaches it)")
            elif c not in reached:
                self.bad(f"{w}/calls/{i}", f"{c} is not called by {self.p}'s routines")
            else:
                ids.append(self.idents[c])
        return list(dict.fromkeys(ids))

    def check_shows(self):
        """shows: what the branch forwarding to a page ran, for the page to show (settles its bean_ questions)."""
        out = []
        if "shows" in self.a and not self.fc:
            self.bad("answer/shows", f"{self.p} is no front controller: it forwards to no page")
            return out
        beans = {q["id"]: q for q, role in self.may if role == "shows"}
        seen = set()
        for w, x in self.items("shows"):
            sid = x.get("page")
            if (self.jb.ex.screens.get(sid) or {}).get("layout") != "page":
                self.bad(w + "/page", f"{sid} is no page of the model")
                continue
            if sid in seen:
                self.bad(w + "/page", f"{sid} is given twice")
            seen.add(sid)
            ids = self.calls(w, x.get("calls"))
            for i, qid in enumerate(x.get("questions") or []):
                q = beans.get(qid)
                if q is None or q["model_ids"][0] != sid:
                    self.bad(f"{w}/questions/{i}", f"{qid} is no bean_ question of {sid} in the bundle")
                else:
                    self.settle(q, f"{w}/questions/{i}")
            self.evidence(w + "/evidence", x.get("evidence"))
            out.append((sid, ids))
        return out

    def check_endpoints(self):
        out = []
        asked = {q["model_ids"][0]: q for q, role in self.mine if role == "endpoints"}
        served = {(e["method"], e["path"]): e for e in self.jb.jm.endpoints()}
        by_routine = {}
        for w, x in self.items("endpoints"):
            r = x.get("routine")
            q = asked.get(r)
            if q is None:
                self.bad(w + "/routine", f"{r} is no routine of {self.p} asked about (endpoint_* question)")
                continue
            self.evidence(w + "/evidence", x.get("evidence"))
            self.settle(q, w)
            by_routine.setdefault(r, [])
            if x.get("method") is None and x.get("path") is None:
                if not isinstance(x.get("why"), str) or not x["why"].strip():
                    self.bad(w + "/why", "says not why the routine reaches no endpoint")
                continue
            m, path = x.get("method"), x.get("path")
            e = served.get((m, path))
            if e is None:
                self.bad(w, f"{m} {path} is no endpoint the application serves")
                continue
            o = next((o for _, o in self.d.ops() if "call" in o and o.get("endpoint") == {"method": m, "path": path}),
                     None)
            if o is None:
                self.bad(w, f"{m} {path} is served by {e['routine']}, which no operation calls")
                continue
            by_routine[r].append(self.jb.op_identity(o))
        for r, ids in by_routine.items():
            out.append((r, list(dict.fromkeys(ids))))
        return out

    def op(self, where, ref):
        o = self.reached.get(ref)
        if o is None:
            self.bad(where, f"{ref} is no operation {self.p} reaches")
        return o

    def check_state(self):
        for w, x in self.items("state"):
            if not isinstance(x.get("name"), str) or not NAME.match(x["name"]):
                self.bad(w + "/name", f"{x.get('name')!r} is not a name")
            o = self.op(w + "/operation", x.get("operation"))
            self.evidence(w + "/evidence", x.get("evidence"))
            if o is None:
                continue
            frm = x.get("from")
            rtype = o["call"]["returns"]["type"]
            if frm == "returns":
                continue
            ok = isinstance(frm, str) and frm.startswith(rtype + "#") and (
                frm in self.d.ex.fields or frm in self.jb.jm.routines)
            if not ok:
                self.bad(w + "/from", f"{frm} is neither returns nor a field of {rtype}, the type "
                                      f"{x.get('operation')} returns")

    def declared_states(self):
        out = {s["name"] for _, o in self.d.ops() for s in o.get("state_to") or []}
        # a page field keeping what is typed (discovery: a value a web bean keeps across pages)
        out |= {fl["state_to"] for f in self.d.S["forms"] for fl in f["fields"] if fl.get("state_to")}
        return out | {x.get("name") for _, x in self.items("state")}

    def check_params(self):
        asked = {}
        for q, role in self.may:
            if role == "params":
                asked[(self.d.ref(self.d.target_op(q)), self.d.target_param(q)["name"])] = q
        states = self.declared_states()
        for w, x in self.items("params"):
            o = self.op(w + "/operation", x.get("operation"))
            self.evidence(w + "/evidence", x.get("evidence"))
            if o is None:
                continue
            names = [prm["name"] for prm in o["call"]["params"]]
            if x.get("param") not in names:
                self.bad(w + "/param", f"{x.get('param')} is no parameter of {x.get('operation')}")
                continue
            frm = x.get("from")
            if not isinstance(frm, str) or not SOURCE.match(frm):
                self.bad(w + "/from", f"{frm!r} is not request.<name>, state.<name> or literal:<value>")
            elif frm.startswith("state.") and frm[6:] not in states:
                self.bad(w + "/from", f"{frm}: no operation's state_to (nor this answer's state) sets {frm[6:]}")
            q = asked.get((x.get("operation"), x.get("param")))
            if q is not None:
                self.settle(q, w)

    def owned(self, where, name):
        f = self.forms.get(name)
        if f is None:
            if any(x["name"] == name for x in self.d.S["forms"]):
                self.bad(where, f"form {name} is not {self.p}'s to answer: its owner is "
                                f"{self.jb.owner(next(x for x in self.d.S['forms'] if x['name'] == name))}")
            else:
                self.bad(where, f"{name} is no form of the drafts")
            return None
        if not f[1]:
            self.bad(where, f"form {name} is not {self.p}'s to answer (form-level): its owner is "
                            f"{self.jb.owner(f[0])}")
            return None
        return f[0]

    def check_names(self):
        asked = {}
        for q, role in self.may:
            if role == "names":
                asked[self.d.target(q)["name"]] = q
        taken = {f["name"] for f in self.d.S["forms"]}
        for w, x in self.items("names"):
            f = self.owned(w + "/form", x.get("form"))
            self.evidence(w + "/evidence", x.get("evidence"))
            if f is None:
                continue
            n = x.get("name")
            if not isinstance(n, str) or not NAME.match(n):
                self.bad(w + "/name", f"{n!r} is not a name")
            elif n != f["name"] and n in taken:
                self.bad(w + "/name", f"{n} is already the name of another form")
            if not isinstance(x.get("title"), str) or not x["title"].strip():
                self.bad(w + "/title", "is no title")
            labels = x.get("labels", {})
            fields = {y["name"] for y in f["fields"]}
            if not isinstance(labels, dict):
                self.bad(w + "/labels", "is not {field: text or null}")
            else:
                for k, v in labels.items():
                    if k not in fields:
                        self.bad(f"{w}/labels/{k}", f"{k} is no field of form {f['name']}")
                    elif v is not None and not (isinstance(v, str) and v.strip()):
                        self.bad(f"{w}/labels/{k}", "is neither a text nor null")
            if f["name"] in asked:
                self.settle(asked[f["name"]], w)

    def check_rules(self):
        for w, x in self.items("rules"):
            name = x.get("form")
            f = (self.forms.get(name) or (None,))[0]
            if f is None:
                self.bad(w + "/form", f"{name} is no form using {self.p}")
                continue
            if x.get("field") not in {y["name"] for y in f["fields"] if y["input"]}:
                self.bad(w + "/field", f"{x.get('field')} is no input field of form {name}")
            if x.get("kind") not in RULE_KINDS:
                self.bad(w + "/kind", f"{x.get('kind')} is not one of {', '.join(RULE_KINDS)}")
            params = x.get("params")
            if not isinstance(params, dict):
                self.bad(w + "/params", "is not an object")
            elif x.get("kind") == "pattern":
                for prob in validate.pattern_problems(params.get("regex"), params.get("example"), None):
                    self.bad(w + "/params", prob)
            elif x.get("kind") == "custom" and not (isinstance(params.get("description"), str)
                                                    and params["description"].strip()):
                self.bad(w + "/params/description", "says not what the check is")
            self.evidence(w + "/evidence", x.get("evidence"))
            ln = x.get("lines")
            if not self.lines(w + "/lines", ln, self.units):
                continue
            calls = self.jb.service_lines(ln["unit"], ln["from"], ln["to"])
            if calls:
                self.bad(w + "/lines", f"the check calls a service ({calls[0]}): it reads stored data or runs the "
                                       f"application's logic, so it stays on the server")
            msg = x.get("message")
            a, b = self.jb.routine_span(ln["unit"], ln["from"])
            if msg is not None and not (isinstance(msg, str) and self.jb.literal_in(msg, ln["unit"], a, b)):
                self.bad(w + "/message", f"{msg!r} does not occur in the routine of lines {ln['from']}-{ln['to']} "
                                         f"({ln['unit']} lines {a}-{b})")
            entries = {e["operation"] for e in f["entries"] if e["operation"]}
            ops = x.get("operations")
            if not isinstance(ops, list):
                self.bad(w + "/operations", "is not a list of opRefs")
            else:
                for i, ref in enumerate(ops):
                    if ref not in self.reached and not any(ref == r for r, _, _ in self.linked_refs()):
                        self.bad(f"{w}/operations/{i}", f"{ref} is no operation {self.p} reaches")
                    elif ref not in entries and not self.links_actions:
                        self.bad(f"{w}/operations/{i}", f"{ref} is no entry of form {name}")

    def linked_refs(self):
        ids = {c for _, calls in self.links_actions + self.links_shows + self.links_endpoints for c in calls}
        return [(self.d.ref(o), o, None) for _, o in self.d.ops() if "call" in o and self.jb.op_identity(o) in ids]

    def check_messages(self):
        asked = [q for q, role in self.mine if role == "messages"]
        given = "messages" in self.a
        for q in asked:
            if given:
                self.settle(q, "answer/messages")
        forms = set(self.forms)
        for w, x in self.items("messages"):
            text = x.get("text")
            if not isinstance(text, str) or not text.strip():
                self.bad(w + "/text", "is no text")
                continue
            ln = x.get("lines")
            if self.lines(w + "/lines", ln, self.units) and not self.jb.literal_in(text, ln["unit"], ln["from"],
                                                                                   ln["to"]):
                self.bad(w + "/text", f"{text!r} does not occur in lines {ln['from']}-{ln['to']} of {ln['unit']}")
            if not isinstance(x.get("condition"), str) or not x["condition"].strip():
                self.bad(w + "/condition", "says not when the class shows it")
            ops, fs = x.get("operations", []), x.get("forms", [])
            if not isinstance(ops, list) or not isinstance(fs, list) or not (ops or fs):
                self.bad(w, "names no operation and no form it comes back from")
                continue
            linked = {r for r, _, _ in self.linked_refs()}
            for i, ref in enumerate(ops):
                if ref not in self.reached and ref not in linked:
                    self.bad(f"{w}/operations/{i}", f"{ref} is no operation {self.p} reaches")
            for i, name in enumerate(fs):
                if name not in forms:
                    self.bad(f"{w}/forms/{i}", f"{name} is no form using {self.p}")
            self.evidence(w + "/evidence", x.get("evidence"))

    def check_merges(self):
        for w, x in self.items("merges"):
            names = x.get("forms")
            if not isinstance(names, list) or len(names) < 2 or len(set(names)) != len(names):
                self.bad(w + "/forms", "is not a list of two or more different forms")
                continue
            all_forms = {f["name"]: f for f in self.d.S["forms"]}
            for i, n in enumerate(names):
                if n not in all_forms:
                    self.bad(f"{w}/forms/{i}", f"{n} is no form of the drafts")
            if not any(self.forms.get(n, (None, False))[1] for n in names):
                self.bad(w + "/forms", f"names no form {self.p} owns: the merge is the owner's to answer")
            if not isinstance(x.get("why"), str) or not x["why"].strip():
                self.bad(w + "/why", "says not why the pages are one form")
            ln = x.get("lines")
            self.lines(w + "/lines", ln, self.units)
            self.evidence(w + "/evidence", x.get("evidence"))
            for n in names:
                if n in all_forms:
                    self.forms.setdefault(n, (all_forms[n], False))

    # ---------------------------------------------------------------------------------- apply (links, ops)
    def apply_state(self):
        for _, x in self.items("state"):
            o = self.reached[x["operation"]]
            st = o.setdefault("state_to", [])
            st[:] = [s for s in st if s["name"] != x["name"]] + [{"name": x["name"], "from": x["from"]}]

    def apply_params(self):
        for _, x in self.items("params"):
            o = self.reached[x["operation"]]
            for prm in o["call"]["params"]:
                if prm["name"] == x["param"]:
                    prm["from"] = x["from"]
            sync_request(o)


def sync_request(o):
    """request[]: one per parameter read from request.<name>, its bound field kept."""
    old = {q["name"]: q for q in o.get("request") or []}
    names = [prm["from"][len("request."):] for prm in o["call"]["params"]
             if isinstance(prm.get("from"), str) and prm["from"].startswith("request.")]
    o["request"] = [old.get(n) or {"name": n, "field": None} for n in dict.fromkeys(names)]


# ------------------------------------------------------------------------------------------- question paths

class Anchors:
    """The entry each question points at, so its path can be written again after the drafts change shape."""

    def __init__(self, design):
        import judgment
        self.d = design
        self.anchors = {}
        for q in design.D["questions"]:
            doc = design.docs.get(q["document"])
            toks = judgment.tokens_of(q["path"])
            nodes = [doc]
            for t in toks:
                nxt = judgment.resolve(nodes[-1], "/" + t.replace("~", "~0").replace("/", "~1"))
                if nxt is None:
                    break
                nodes.append(nxt)
            i = max(k for k, n in enumerate(nodes) if isinstance(n, dict))
            self.anchors[id(q)] = (q["document"], nodes[i], toks[i:])

    def repath(self):
        import judgment
        for q in self.d.D["questions"]:
            got = self.anchors.get(id(q))
            if got is None:
                continue
            doc, anchor, tail = got
            base = judgment.find_path(self.d.docs[doc], anchor)
            if base is None:
                continue
            q["path"] = base + "".join("/" + t.replace("~", "~0").replace("/", "~1") for t in tail)


# ------------------------------------------------------------------------------------------- the form pass again

def rebuild(design, records):
    """Run the discovery's form pass again with every link of the records (actions, targets, endpoints)."""
    jd = java_discover.JavaDiscovery(design.ex)
    for rec in records:
        links = rec.get("links") or {}
        p = rec["program"]
        for v, idents in links.get("actions", []):
            jd.linked.setdefault(("action", p, v), [])
            jd.linked[("action", p, v)] += [i for i in idents if i not in jd.linked[("action", p, v)]]
        for r, idents in links.get("endpoints", []):
            jd.linked.setdefault(("routine", r), [])
            jd.linked[("routine", r)] += [i for i in idents if i not in jd.linked[("routine", r)]]
        for sid, n, unit in links.get("targets", []):
            jd.targets[(sid, n)] = unit
        for sid, idents in links.get("shows", []):
            jd.shows.setdefault(sid, [])
            jd.shows[sid] += [i for i in idents if i not in jd.shows[sid]]
    # the questions judgment made are made again by the replay
    made = {q for rec in records for q in rec.get("questions") or []}
    design.D["questions"][:] = [q for q in design.D["questions"] if q["id"] not in made]
    jd.form_pass(design.docs)
    # the questions the links settled stay settled (the form pass asks them again)
    settled = {q for rec in records for q in rec.get("settled") or []}
    keep = []
    for q in design.D["questions"]:
        if q["id"] in settled and (q["id"].startswith("endpoint_") or q["id"].startswith("param_")):
            continue
        keep.append(q)
    design.D["questions"][:] = keep


def form_at(design, screens):
    for f in design.S["forms"]:
        if screens and screens[0] in f["screens"]:
            return f
    return None


def rename_form(design, f, new):
    old = f["name"]
    if old == new:
        return
    f["name"] = new
    for g in design.S["forms"]:
        for nav in g.get("navigation") or []:
            if nav.get("to") == old:
                nav["to"] = new
        for act in g.get("actions") or []:
            if isinstance(act.get("then"), dict) and act["then"].get("target") == old:
                act["then"]["target"] = new
        for lst in g.get("lists") or []:
            for ra in lst.get("actions") or []:
                if ra.get("form") == old:
                    ra["form"] = new
    for m in design.R["messages"]:
        m["forms"] = [new if x == old else x for x in m["forms"]]
    for q in design.D["questions"]:
        prop = q.get("proposal")
        if isinstance(prop, dict) and isinstance(prop.get("forms"), list):
            prop["forms"] = [new if x == old else x for x in prop["forms"]]


def replay(design, rec):
    """Place the form-level parts of one placed answer (names, rules, messages, merges, reviews) on the drafts as
    they are now, each form found by its pages. Returns the ids of the questions it adds."""
    a = rec["answer"]
    p = rec["program"]
    at = rec.get("forms_at") or {}
    jb = design.jw
    made = []
    D = design.D

    def form(name):
        return form_at(design, at.get(name) or [])

    anchors = Anchors(design)
    # messages: the answer's list replaces the class's drafted ones (and their messages_ question)
    if "messages" in a:
        units = set(jb.units_of(p))
        # (the drafted ones, and this answer's own when it is placed again after a form pass)
        drop = [m for m in design.R["messages"] if m["program"] in units]
        gone = {id(m) for m in drop}
        D["questions"][:] = [q for q in D["questions"] if not (
            q["kind"] == "condition" and q["document"] == "resources.json" and id(design.target(q)) in gone)]
        design.R["messages"][:] = [m for m in design.R["messages"] if id(m) not in gone]
        taken = {m["id"] for m in design.R["messages"]}
        cls = java_discover.snake(design.ex.units[p].get("name") or p.rsplit(".", 1)[-1])
        n = 0
        for x in a["messages"]:
            n += 1
            forms = [f["name"] for f in (form(y) for y in x.get("forms") or []) if f is not None]
            design.R["messages"].append({
                "id": unique(f"{cls}_{n}", taken), "text": x["text"], "program": x["lines"]["unit"], "field": None,
                "condition": x["condition"], "operations": list(dict.fromkeys(x.get("operations") or [])),
                "forms": list(dict.fromkeys(forms)), "model_ids": [x["lines"]["unit"]],
                "evidence": _ev(x["evidence"]), "decided_by": "judgment"})
            taken.add(design.R["messages"][-1]["id"])
    anchors.repath()
    # rules: origin program, on the form holding the page
    for x in a.get("rules") or []:
        f = form(x["form"])
        if f is None:
            continue
        if x["lines"]["unit"] not in f["programs"]:
            f["programs"].append(x["lines"]["unit"])
            f["model_ids"] = sorted(set(f["model_ids"]) | {x["lines"]["unit"]})
        entries = {e["operation"] for e in f["entries"] if e["operation"]}
        rule = {"field": x["field"], "kind": x["kind"], "params": x["params"], "message": x.get("message"),
                "origin": "program", "lines": dict(x["lines"]),
                "operations": [r for r in x.get("operations") or [] if r in entries],
                "model_ids": [x["lines"]["unit"]], "evidence": _ev(x["evidence"]), "decided_by": "judgment"}
        f["rules"].append(rule)
        if x["kind"] == "custom":
            qid = unique(f"rule_{f['name']}_{x['field']}", {q["id"] for q in D["questions"]})
            D["questions"].append({
                "id": qid, "kind": "rule", "document": "screens.json",
                "path": f"/forms/{design.S['forms'].index(f)}/rules/{len(f['rules']) - 1}",
                "question": f"The check of {x['lines']['unit']} at lines {x['lines']['from']}-{x['lines']['to']} is "
                            f"no standard rule the client can run: {x['params'].get('description', '')}. Proposed: it "
                            f"stays the class's (server only): its message comes back as returned; the client does "
                            f"not check it. Keep it so?",
                "proposal": {"keep": True, "description": x["params"].get("description"), "message": x.get("message"),
                             "runs": "server only, message shown as returned"},
                "answer": None, "model_ids": rule["model_ids"], "evidence": rule["evidence"]})
            made.append(qid)
    # names (settle the form's name_form_ question)
    for x in a.get("names") or []:
        f = form(x["form"])
        if f is None:
            continue
        i = design.S["forms"].index(f)
        D["questions"][:] = [q for q in D["questions"] if not (q["id"].startswith("name_form_")
                                                               and q["path"] == f"/forms/{i}")]
        if x["name"] != f["name"] and not any(g["name"] == x["name"] for g in design.S["forms"]):
            rename_form(design, f, x["name"])
        f["title"] = x["title"]
        for fld in f["fields"]:
            if fld["name"] in (x.get("labels") or {}):
                fld["label"] = x["labels"][fld["name"]]
        f["decided_by"] = "judgment"
    # merges: a merge_ question pairing the forms (G1 accepts it)
    for x in a.get("merges") or []:
        fs = [f for f in (form(n) for n in x["forms"]) if f is not None]
        fs = list({id(f): f for f in fs}.values())
        if len(fs) < 2:
            continue
        names = [f["name"] for f in fs]
        screens = [s for f in fs for s in f["screens"]]
        shared = sorted(set.intersection(*[{e["operation"] for e in f["entries"] if e["operation"]} for f in fs]))
        qid = unique("merge_" + "_".join(names), {q["id"] for q in D["questions"]})
        ln = x["lines"]
        D["questions"].append({
            "id": qid, "kind": "grouping", "document": "screens.json",
            "path": f"/forms/{design.S['forms'].index(fs[0])}",
            "question": f"The forms {', '.join(names)} ({', '.join(screens)}) are one function: {x['why'].strip()} "
                        f"(judgment of {p}, {ln['unit']} lines {ln['from']}-{ln['to']}). Are they one web form "
                        f"(named after {names[0]})?",
            "proposal": {"forms": names, "pages": screens, "operations": shared},
            "answer": None, "model_ids": sorted(set(screens)),
            "evidence": _ev(list(x["evidence"]) + [e for s in screens for e in design.ex.screens[s].get("evidence")
                                                   or []])})
        made.append(qid)
    # reviews: the questions left for the person, annotated
    for x in a.get("review") or []:
        q = next((q for q in D["questions"] if q["id"] == x["question"]), None)
        if q is None:
            continue
        note = f" (Judgment of {p} left it for review: {x['why'].strip()})"
        if note not in q["question"]:
            q["question"] = q["question"].rstrip() + note
        if "proposal" in x:
            q["proposal"] = x["proposal"]
    return made


def place(design, answer):
    """(problems, record) for a web class's answer; the drafts change only when there is no problem."""
    work = copy.deepcopy(design.docs)
    pl = JavaPlacement(design, answer)
    problems = pl.run()
    if problems:
        design.docs = work
        return problems, None
    return [], pl.rec
