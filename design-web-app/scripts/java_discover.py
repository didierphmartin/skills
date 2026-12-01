"""java_discover.py: the Java discovery (design spec §5): the page variant of the five design documents, drafted from
a codemap Java export.

    JavaDiscovery(export, design).run() -> {document name: document}

writes <design>/draft/{resources,entities,screens,auth}.json and <design>/decisions.json as the COBOL discovery
does (discover.py prints `SOURCE: java`, hands a Java model over to this module and runs the --draft check after).

What it drafts (everything from the model, nothing from an application's names):
- operations: one per service method a page reaches (java_model.service_calls from the routines a page runs: a
  command's action method, a shown or typed property's getter, a used bean's @PostConstruct routines, the routines
  of a class serving the endpoint a page's form posts to or a link reaches), and one per JAX-RS resource method
  (with its `endpoint`). An operation is identified by `call.interface` when there is one, else `call.routine`: two
  pages reaching a class's routine and its interface's run one operation, whose `call.routine` is the routine
  first in model order. Parameters take their source from the call's argument as the web class writes it: a
  property of the calling class -> `request.<name>` (the request field bound to that property), one literal ->
  `literal:<value>`; anything else gets a `param_<operation>_<name>` question, its source proposed as
  `request.<name>` for a plain value (text, number, date, boolean), else null (an object or a web-API type). `kind` is a proposal from the
  HTTP method, the return and the name (`kind_<resource>_<operation>`); `stores[]` lists the entities the routine
  and the non-web routines it reaches (every dispatch candidate) read or write (the model's store accesses, entity
  constructors).
- resources: operations grouped by the entity they return, else take, else the one entity they store, else their
  service class (`name_resource_*`, `key_*`).
- entities: one table per @Entity class (java_model.entities), its join columns, relations as `relation` decisions
  (`relation_<table>_<column>`).
- questions for what a page names but the model cannot tie to a routine (`bean_<page>_<name>`) and for web routines
  that reach a REST endpoint through an HTTP client (`endpoint_<class>_<routine>`, settled by judgment).
Forms, rules and messages are drafted by the form pass (not yet: screens.json holds no form); auth.json is none.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import java_model  # noqa: E402
from discover import KIND_ORDER, _ev, name_of, unique  # noqa: E402

# the HTTP client APIs a web class may reach a REST endpoint through
HTTP_CLIENTS = ("library:javax.ws.rs.client.", "library:jakarta.ws.rs.client.", "library:java.net.HttpURLConnection",
                "library:java.net.URLConnection", "library:java.net.http.")
# a store access as the model writes it (`ops` letters) -> stores[] access
ACCESS = {"R": "read", "C": "write", "U": "rewrite", "D": "delete"}
ACCESS_ORDER = ["read", "rewrite", "write", "delete"]
# the first word of a routine's name -> the kind it proposes (a list is a routine returning a collection)
NAME_KINDS = {"read": ("get", "find", "read", "load", "fetch", "lookup", "retrieve", "search", "query", "show"),
              "create": ("create", "add", "insert", "register", "new", "persist"),
              "update": ("update", "set", "modify", "edit", "change", "save", "merge"),
              "delete": ("delete", "remove", "purge")}
HTTP_KINDS = {"POST": "create", "PUT": "update", "PATCH": "update", "DELETE": "delete"}
# Java naming conventions for persistent classes, dropped from a resource name's proposal
CLASS_SUFFIXES = ("_data_bean", "_bean", "_entity", "_dto")
JAVA_WORDS = {"new", "this", "null", "true", "false", "super", "instanceof"}
_LITERAL = re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)+\'|-?\d+(?:\.\d+)?[lLfFdD]?|true|false')


def snake(text):
    """A name from a Java identifier: `getQuotesBySymbols` -> get_quotes_by_symbols, `userID` -> user_id."""
    return name_of(re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", text))


def plural(name):
    for suffix in CLASS_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            name = name[:-len(suffix)]
            break
    if re.search(r"(s|x|z|ch|sh)$", name):
        return name + "es"
    if re.search(r"[^aeiou]y$", name):
        return name[:-1] + "ies"
    return name + "s"


def type_ref(t):
    """(type ref, collection) of a model type: a named type's id, else the neutral kind; `void` for none."""
    if not isinstance(t, dict) or not t.get("t") or t.get("t") == "void":
        return "void", False
    if t["t"] in ("collection", "array"):
        return type_ref(t.get("of"))[0], True
    if t["t"] == "named":
        return t.get("ref") or t.get("source_type") or "named", False
    return t["t"], False


def call_args(expr):
    """The argument texts of the call an expression ends with (`a.m(x, new B(y))` -> ['x', 'new B(y)']), or None."""
    e = (expr or "").rstrip()
    if not e.endswith(")"):
        return None
    stack, quote, i = [], None, 0
    while i < len(e):
        ch = e[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            stack.append(i)
        elif ch == ")":
            if not stack:
                return None
            start = stack.pop()
            if i == len(e) - 1 and not stack:
                inner = e[start + 1:i]
                return [a.strip() for a in java_model._split_top(inner)] if inner.strip() else []
        i += 1
    return None


def arg_source(arg, fields, nested=None):
    """The value source of one argument: ('request', property, field id) when it is a property of the calling class
    (alone, or the only name inside a conversion such as `new BigDecimal(x)`); ('request', y, field id, y) for a
    getter chain on such a property (`info.getEmail()`) that `nested(field id, ['email'])` resolves to a property of
    its class; ('literal', text) for one literal; else None (any other member call included)."""
    a = arg.strip()
    m = re.fullmatch(r"(?:this\.)?([A-Za-z_]\w*)", a)
    if m and m.group(1) in fields:
        return ("request", m.group(1), fields[m.group(1)])
    m = re.fullmatch(r"(?:this\.)?([A-Za-z_]\w*)((?:\s*\.\s*(?:get|is)[A-Z0-9_]\w*\s*\(\s*\))+)", a)
    if m:
        props = [re.sub(r"^(?:get|is)", "", g) for g in re.findall(r"\.\s*(\w+)\s*\(", m.group(2))]
        props = [p[:1].lower() + p[1:] for p in props]
        fid = nested(fields[m.group(1)], props) if nested and m.group(1) in fields else None
        return ("request", props[-1], fid, props[-1]) if fid else None
    if _LITERAL.fullmatch(a):
        v = java_model._value(a) if not a.startswith("'") else a[1:-1]
        return ("literal", str(v).lower() if isinstance(v, bool) else str(v))
    bare = re.sub(r'"(?:[^"\\]|\\.)*"', '""', a)
    # a name followed by `(` is a call, by `.` a member access: neither is the property's own value
    names = {n for n in re.findall(r"(?<![\w.])([a-z_]\w*)\b(?!\s*[(.])", bare) if n not in JAVA_WORDS}
    if len(names) == 1 and next(iter(names)) in fields:
        n = next(iter(names))
        return ("request", n, fields[n])
    return None


class JavaDiscovery:
    ask = discover.Discovery.ask
    header = discover.Discovery.header
    application_name = discover.Discovery.application_name

    def __init__(self, export, design=None):
        self.ex, self.design = export, (Path(design) if design is not None else None)
        self.jm = java_model.JavaModel(export)
        self.questions = []
        self.order = {}         # routine id -> its place in model order
        for ui, uid in enumerate(export.units):
            for ri, r in enumerate(export.units[uid].get("routines") or []):
                self.order[r["id"]] = (ui, ri)
        self.entity_units = {e["unit"]: e for e in self.jm.entities()}
        self.tables = {e["table"].casefold(): e["unit"] for e in self.entity_units.values()}
        self.blockers = {}
        for b in export.order.get("blockers") or []:
            self.blockers.setdefault(b["unit"], []).append(b)

    # ------------------------------------------------------------------------------------- the model

    def _unit(self, uid):
        return self.ex.units.get(uid) or {}

    def _first(self, *candidates):
        """The first non-empty evidence list among the candidates."""
        return next((list(c) for c in candidates if c), [])

    def _supers(self, uid):
        """The class and its superclasses of the model, nearest first."""
        out, cur = [], uid
        while cur in self.ex.units and cur not in out:
            out.append(cur)
            cur = next((x for x in (self._unit(cur).get("type_info") or {}).get("extends") or []
                        if x in self.ex.units), None)
        return out

    def _routine(self, cls, name, nargs=None):
        """The routine `name` of a class (or of a superclass), the one taking `nargs` parameters first."""
        hits = [r for u in self._supers(cls) for r in self._unit(u).get("routines") or []
                if r.get("name") == name and r.get("kind") != "constructor"]
        same = [r for r in hits if nargs is None or len((r.get("signature") or {}).get("params") or []) == nargs]
        return (same or hits or [None])[0]

    def _getter(self, cls, prop):
        cap = prop[:1].upper() + prop[1:]
        for name in ("get" + cap, "is" + cap):
            r = self._routine(cls, name, 0)
            if r is not None and not (r.get("signature") or {}).get("params"):
                return r
        return None

    def _fields(self, uid):
        """{name: field id} of a class and its superclasses (a property of the calling class)."""
        out = {}
        for u in reversed(self._supers(uid)):
            out.update({f["name"]: f["id"] for f in self._unit(u).get("fields") or [] if f.get("name")})
        return out

    def _uses_http(self, r):
        types = [(self.ex.fields.get(f) or {}).get("type") for f in (r.get("reads") or []) + (r.get("writes") or [])]
        sig = r.get("signature") or {}
        types += [p.get("type") for p in sig.get("params") or []] + [sig.get("returns")]
        return any(ref.startswith(HTTP_CLIENTS) for ref in java_model._type_refs(types))

    # ------------------------------------------------------------------------------------- what pages run

    def _page_starts(self):
        """[(page, routine id)] the pages run, in model order; questions for an EL root that names no bean or a
        routine its bean class does not have."""
        starts, unresolved = [], {}

        def note(sid, page, name, text, ev):
            unresolved.setdefault((sid, page, name), ([], []))
            unresolved[(sid, page, name)][0].append(text)
            unresolved[(sid, page, name)][1].extend(ev or [])

        for sid, s in self.ex.screens.items():
            if s.get("layout") != "page":
                continue
            page = name_of(s.get("path") or sid.split(":", 1)[-1])
            beans = {b["name"]: b for b in s.get("beans") or [] if b.get("name")}
            for b in beans.values():
                if not b.get("class"):
                    note(sid, page, b["name"], f"{b['name']} names no class of the model", b.get("evidence"))
            # (a table column's commands name commands of the page's forms by id)
            commands = [c for f in s.get("forms") or [] for c in f.get("commands") or [] if isinstance(c, dict)]
            for c in commands:
                act = c.get("action")
                if not isinstance(act, dict) or not act.get("bean") or not act.get("method"):
                    continue
                text = act.get("text") or f"#{{{act['bean']}.{act['method']}}}"
                b = beans.get(act["bean"])
                if b is None:
                    note(sid, page, act["bean"], f"{text}: {act['bean']} is no bean of the page", c.get("evidence"))
                elif b.get("class"):
                    r = self._routine(b["class"], act["method"], len(act.get("args") or []))
                    if r is None:
                        note(sid, page, act["bean"], f"{text} names no routine of {b['class']}", c.get("evidence"))
                    else:
                        starts.append((sid, r["id"]))
            # the values a page shows or takes: their getters run when it is shown
            bindings = [x.get("binding") for f in s.get("forms") or [] for x in f.get("fields") or []]
            bindings += [o.get("binding") for o in s.get("outputs") or []]
            bindings += [t.get("value") for t in s.get("tables") or []]
            for bd in bindings:
                b = beans.get((bd or {}).get("bean")) if isinstance(bd, dict) else None
                if b and b.get("class") and bd.get("property"):
                    r = self._getter(b["class"], bd["property"])
                    if r is not None:
                        starts.append((sid, r["id"]))
            # a bean the page uses is made for it: its @PostConstruct routines run
            for b in beans.values():
                for u in self._supers(b.get("class")) if b.get("class") else []:
                    for r in self._unit(u).get("routines") or []:
                        if any(java_model.ann_name(a) == "PostConstruct" for a in r.get("annotations") or []):
                            starts.append((sid, r["id"]))
            # a form posting to, or a link reaching, an endpoint a class serves: that class's routines
            targets = [f.get("to") for f in s.get("forms") or []] + [ln.get("to") for ln in s.get("links") or []]
            for to in targets:
                if not (to or "").startswith("endpoint:"):
                    continue
                verb, _, path = to[len("endpoint:"):].partition(" ")
                hit = self.jm._match(path, verb)
                if hit:
                    starts += [(sid, r["id"]) for r in self._unit(hit[0][2]).get("routines") or []]
        for (sid, page, name), (texts, ev) in unresolved.items():
            self.ask(f"bean_{page}_{name_of(name)}", "other", "screens.json", "",
                     f"{sid}: {'; '.join(dict.fromkeys(texts))}. The entries using it have no operation until the "
                     f"bean (and its routine) is named.", None, [sid],
                     self._first(ev, self.ex.screens[sid].get("evidence")))
        return list(dict.fromkeys(starts))

    def _http_questions(self, starts):
        """endpoint_<class>_<routine>: a web routine a page runs that reaches a REST endpoint through an HTTP client
        (the judgment names the endpoint each call reaches; until then the entry has no operation)."""
        seen, stack, asked = set(), [rid for _, rid in starts], []
        while stack:
            rid = stack.pop(0)
            if rid in seen:
                continue
            seen.add(rid)
            r = self.jm.routines.get(rid)
            if r is None or not self.jm._is_web(self.jm._unit_id(rid)):
                continue
            if self._uses_http(r):
                asked.append(rid)
            for c in r.get("calls") or []:
                stack += [t for t in [c.get("target")] + list(c.get("candidates") or [])
                          if t and t not in seen and not t.startswith("library:")]
        for rid in sorted(asked, key=lambda x: self.order.get(x, (1e9, 0))):
            uid = self.jm._unit_id(rid)
            r = self.jm.routines[rid]
            cls = (self._unit(uid).get("name") or uid.rsplit(".", 1)[-1]).rsplit(".", 1)[-1]
            self.ask(f"endpoint_{snake(cls)}_{snake(r['name'])}", "other", "resources.json", "",
                     f"{rid} calls the application's REST API through an HTTP client: which endpoint (method and "
                     f"path) does each call reach? Its entries have no operation until then.", None, [rid],
                     self._first(r.get("evidence"), self._unit(uid).get("evidence")))

    # ------------------------------------------------------------------------------------- operations

    def _sources(self, site, nparams):
        """The value source of each parameter at one call site, from the argument the caller writes."""
        caller = site["via"][-1] if site.get("via") else None
        r = self.jm.routines.get(caller) or {}
        call = next((c for c in r.get("calls") or [] if c.get("target") == site["routine"]
                     and c.get("line") == site.get("line")), None)
        args = call_args((call or {}).get("expr"))
        if args is None or len(args) != nparams:
            return [None] * nparams
        fields = self._fields(self.jm._unit_id(caller))
        return [arg_source(a, fields, self._nested) for a in args]

    def _nested(self, fid, props):
        """The property a getter chain reaches from a property typed by a model class: the field `y` of that class
        (its id), else the getter (its id), each step typed by the field's or the getter's type; None when a step
        does not resolve."""
        t = (self.ex.fields.get(fid) or {}).get("type")
        hit = None
        for prop in props:
            cls = t.get("ref") if isinstance(t, dict) and t.get("t") == "named" else None
            if cls not in self.ex.units:
                return None
            field = self._fields(cls).get(prop)
            getter = self._getter(cls, prop)
            if field is None and getter is None:
                return None
            hit = field or getter["id"]
            t = (self.ex.fields.get(field) or {}).get("type") if field else (getter.get("signature") or {}).get("returns")
        return hit

    def _stores(self, starts):
        """stores[]: the entities the routines and the non-web routines they reach (every dispatch candidate)
        read or write: the model's store accesses, and entity constructors (a new record: write)."""
        found = {}

        def add(unit, access, rid, ev):
            entry = found.setdefault((unit, access), ([], []))
            entry[0].append(rid)
            entry[1].extend(ev or [])

        seen, stack = set(), list(starts)
        while stack:
            rid = stack.pop()
            if rid in seen:
                continue
            seen.add(rid)
            r = self.jm.routines.get(rid)
            if r is None:
                continue
            for st in r.get("stores") or []:
                store = st.get("store") or ""
                unit = self.tables.get(store.split(":", 1)[-1].casefold()) if store.startswith("table:") else None
                for letter in (st.get("ops") or ""):
                    if unit and letter in ACCESS:
                        add(unit, ACCESS[letter], rid, st.get("evidence") or r.get("evidence"))
            for c in r.get("calls") or []:
                for t in [c.get("target")] + list(c.get("candidates") or []):
                    if not t or t.startswith("library:"):
                        continue
                    tr = self.jm.routines.get(t)
                    if tr is not None and tr.get("kind") == "constructor" and self.jm._unit_id(t) in self.entity_units:
                        add(self.jm._unit_id(t), "write", rid, c.get("evidence"))
                    if t not in seen and not self.jm._is_web(self.jm._unit_id(t)):
                        stack.append(t)
        return [{"store": unit, "access": access, "model_ids": sorted(set(rids)), "evidence": _ev(ev)}
                for (unit, access), (rids, ev) in sorted(found.items(),
                                                          key=lambda kv: (kv[0][0], ACCESS_ORDER.index(kv[0][1])))]

    @staticmethod
    def _kind(name, rtype, coll, method=None):
        if method in ("GET", "HEAD"):
            return "list" if coll else "read"
        if method in HTTP_KINDS:
            return HTTP_KINDS[method]
        if coll:
            return "list"
        word = snake(name).split("_", 1)[0]
        for kind, words in NAME_KINDS.items():
            if word in words and (kind != "read" or rtype != "void"):
                return kind
        return "action"

    def _operations(self, starts):
        """One operation per identity (call.interface, else call.routine): {identity: info} in the order reached."""
        found = {}
        for sid, start in starts:
            for c in self.jm.service_calls(start):
                ident = c["interface"] or c["routine"]
                found.setdefault(ident, {"sites": [], "endpoint": None})["sites"].append({**c, "page": sid})
        for e in self.jm.endpoints():
            iface = self.jm._interface_of(e["routine"])
            info = found.setdefault(iface or e["routine"], {"sites": [], "endpoint": None})
            info["endpoint"] = e
            info["sites"].append({"routine": e["routine"], "interface": iface, "line": None,
                                  "evidence": e["evidence"], "via": [], "page": None})
        ops = []
        for ident, info in found.items():
            sites = info["sites"]
            routine = min(dict.fromkeys(s["routine"] for s in sites), key=lambda x: self.order.get(x, (1e9, 0)))
            r = self.jm.routines.get(routine) or {}
            sig = r.get("signature") or {}
            iface = self.jm._interface_of(routine)
            ep = info["endpoint"]
            # the sites calling the routine named in call come first; the first that gives a source wins
            ordered = [s for s in sites if s["routine"] == routine] + [s for s in sites if s["routine"] != routine]
            params, request, taken, asks = [], [], set(), []
            per_site = [self._sources(s, len(sig.get("params") or [])) for s in ordered if s.get("via")]
            for k, p in enumerate(sig.get("params") or []):
                ptype = type_ref(p.get("type"))[0]
                src = next((ss[k] for ss in per_site if ss[k] is not None), None)
                if ep is not None and src is None:
                    web = any(ref.startswith(java_model.WEB_APIS) for ref in java_model._type_refs(p.get("type")))
                    src = None if web else ("request", p["name"], None)
                    why = "is supplied by the web container (a web API type)" if web else None
                else:
                    why = "is computed by the web class (no property of the page and no single literal)"
                plain = ptype != "void" and ":" not in ptype and not type_ref(p.get("type"))[1]
                if src is None and plain and ep is None:
                    # a plain value (text, number, date, boolean): proposed as a request field, still asked
                    rname = unique(snake(p["name"]), taken)
                    request.append({"name": rname, "field": None})
                    params.append({"name": p["name"], "type": ptype, "from": f"request.{rname}"})
                    asks.append((k, p["name"], why, f"request.{rname}"))
                elif src is None:
                    params.append({"name": p["name"], "type": ptype, "from": None})
                    asks.append((k, p["name"], why, None))
                elif src[0] == "literal":
                    params.append({"name": p["name"], "type": ptype, "from": f"literal:{src[1]}"})
                else:
                    rname = unique(snake(src[3] if len(src) > 3 else p["name"]), taken)
                    request.append({"name": rname, "field": src[2]})
                    params.append({"name": p["name"], "type": ptype, "from": f"request.{rname}"})
            rtype, coll = type_ref(sig.get("returns"))
            call = {"unit": self.jm._unit_id(routine), "routine": routine,
                    **({"interface": iface} if iface and iface != routine else {}),
                    "params": params, "returns": {"type": rtype, "collection": coll}}
            callers = [s["via"][-1] for s in sites if s.get("via")]
            evidence = [x for s in sites for x in s.get("evidence") or []] + list(r.get("evidence") or [])
            op = {"name": None, "kind": self._kind(r.get("name") or "", rtype, coll, ep and ep["method"]),
                  "request": request, "call": call,
                  **({"endpoint": {"method": ep["method"], "path": ep["path"]}}
                     if ep and ep["method"] in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS") else {}),
                  "stores": self._stores([s["routine"] for s in sites]
                                         + [t for s in sites for t in self._candidates(s)]),
                  "model_ids": sorted({routine, *([iface] if iface else []), *callers}),
                  "evidence": _ev(evidence), "decided_by": "discovery-proposal",
                  "_routine_name": r.get("name") or routine, "_asks": asks, "_sites": sites}
            ops.append(op)
        return ops

    def _candidates(self, site):
        """The dispatch candidates of a call site (the implementations an interface call may run)."""
        caller = site["via"][-1] if site.get("via") else None
        r = self.jm.routines.get(caller) or {}
        call = next((c for c in r.get("calls") or [] if c.get("target") == site["routine"]
                     and c.get("line") == site.get("line")), None)
        return [t for t in (call or {}).get("candidates") or [] if t and not t.startswith("library:")]

    # ------------------------------------------------------------------------------------- resources

    def _group(self, op):
        """The entity an operation returns, else takes, else the one entity it stores; else its service class."""
        call = op["call"]
        if call["returns"]["type"] in self.entity_units:
            return call["returns"]["type"]
        for p in call["params"]:
            if p["type"] in self.entity_units:
                return p["type"]
        stored = {s["store"] for s in op["stores"]}
        if len(stored) == 1:
            return next(iter(stored))
        return call["unit"]

    def _resources(self, ops):
        groups = {}
        for op in ops:
            groups.setdefault(self._group(op), []).append(op)
        taken, out = set(), []
        for g in sorted(groups, key=lambda u: (u not in self.entity_units, u)):
            cls = (self._unit(g).get("name") or g.rsplit(".", 1)[-1]).rsplit(".", 1)[-1]
            entity = self.entity_units.get(g)
            name = unique(plural(snake(cls)) if entity else snake(cls), taken)
            ids = [c["field"] for c in (entity or {}).get("columns") or [] if c["id"]]
            names = set()
            for op in groups[g]:
                op["name"] = unique(snake(op["_routine_name"]), names)
            ops_sorted = sorted(groups[g], key=lambda o: (KIND_ORDER.index(o["kind"]), o["name"]))
            out.append({"name": name, "store": g, "record": g, "key": ids[0] if len(ids) == 1 else None,
                        "operations": ops_sorted, "model_ids": [g],
                        "evidence": _ev(self._first(self._unit(g).get("evidence"),
                                                 [x for o in ops_sorted for x in o["evidence"]])),
                        "decided_by": "discovery-proposal", "_entity": entity is not None})
        return out

    # ------------------------------------------------------------------------------------- entities

    @staticmethod
    def _sql(t, anns):
        col = java_model.ann_args(java_model._find(anns, "Column") or "")
        k = (t or {}).get("t")
        if "Lob" in {java_model.ann_name(a) for a in anns}:
            return {"sql": "bytes", "length": int(col.get("length") or 255)} if k == "array" else {"sql": "text"}
        if k == "text":
            return {"sql": "varchar", "length": int(col.get("length") or 255)}
        if k == "int":
            bits = t.get("bits") or 32
            return {"sql": "smallint" if bits <= 16 else "integer" if bits <= 32 else "bigint"}
        if k == "bool":
            return {"sql": "boolean"}
        if k == "decimal":
            return {"sql": "decimal", "precision": int(col.get("precision") or t.get("precision") or 19),
                    "scale": int(col["scale"] if isinstance(col.get("scale"), int) else t.get("scale") or 2)}
        if k == "float":
            return {"sql": "double"}
        if k in ("date", "time", "timestamp"):
            return {"sql": k}
        if k == "array":
            return {"sql": "bytes", "length": int(col.get("length") or 255)}
        return {"sql": "text"}

    def _entities(self):
        out, relations = [], []
        for i, e in enumerate(self.entity_units.values()):
            table = name_of(e["table"])
            uev = self._unit(e["unit"]).get("evidence")
            columns, names = [], set()
            for c in e["columns"]:
                f = self.ex.fields.get(c["field"]) or {}
                anns = f.get("annotations") or []
                col = java_model.ann_args(java_model._find(anns, "Column") or "")
                nullable = not (c["id"] or (c["type"] or {}).get("nullable") is False or col.get("nullable") is False
                                or java_model._find(anns, "NotNull") is not None)
                name = unique(name_of(c["name"]), names)
                columns.append({"name": name, "type": self._sql(c["type"], anns), "nullable": nullable,
                                "field": c["field"], "model_ids": [c["field"]],
                                "evidence": _ev(self._first(f.get("evidence"), uev))})
            pk = [col["name"] for col, c in zip(columns, e["columns"]) if c["id"]]
            decisions = []
            for rel in e["relations"]:
                f = self.ex.fields.get(rel["field"]) or {}
                target = self.entity_units.get(rel["target"])
                ttable = name_of(target["table"]) if target else (rel["target"] or "?")
                owning = rel["kind"] in ("ManyToOne", "OneToOne") and not rel["mapped_by"]
                column = None
                if owning:
                    tid = next((c for c in (target or {}).get("columns") or [] if c["id"]), None)
                    column = name_of(rel["join_column"] or f"{f.get('name')}_{tid['name'] if tid else 'id'}")
                    if column not in names:
                        names.add(column)
                        columns.append({"name": column, "type": self._sql((tid or {}).get("type"), []),
                                        "nullable": True, "field": rel["field"], "model_ids": [rel["field"]],
                                        "evidence": _ev(self._first(rel["evidence"], uev))})
                words = {"OneToOne": "one to one", "OneToMany": "one to many", "ManyToOne": "many to one",
                         "ManyToMany": "many to many"}[rel["kind"]]
                choice = (f"{table} {words} {ttable}"
                          + (f", by the column {column}" if column else "")
                          + (f", mapped by {rel['mapped_by']} of {ttable}" if rel["mapped_by"] else ""))
                decisions.append({"field": rel["field"], "kind": "relation", "choice": choice,
                                  "why": f"@{rel['kind']} on {f.get('name') or rel['field']}",
                                  "model_ids": [rel["field"]], "evidence": _ev(self._first(rel["evidence"], uev)),
                                  "decided_by": "discovery"})
                relations.append((i, len(decisions) - 1, table, column or name_of(f.get("name") or "relation")))
            out.append({"table": table, "store": e["unit"], "record": e["unit"], "recoverable": None,
                        "columns": columns, "primary_key": pk or None, "indexes": [], "decisions": decisions,
                        "model_ids": [e["unit"]], "evidence": _ev(uev), "decided_by": "discovery"})
        return out, relations

    # ------------------------------------------------------------------------------------- the documents

    def _not_available(self, resources):
        out = []
        for unit, bs in sorted(self.blockers.items()):
            ops = [f"{r['name']}.{o['name']}" for r in resources for o in r["operations"]
                   if unit in o["model_ids"] or unit == o["call"]["unit"]]
            if not ops:
                continue
            for b in bs:
                out.append({"program": unit, "commands": list(b.get("commands") or []), "reason": b["reason"],
                            "operations": ops, "forms": [], "model_ids": [unit], "evidence": _ev(b.get("evidence"))})
        return out

    def run(self):
        starts = self._page_starts()
        self._http_questions(starts)
        resources = self._resources(self._operations(starts))
        entities, relations = self._entities()
        for i, r in enumerate(resources):
            self.ask(f"name_resource_{r['name']}", "name", "resources.json", f"/resources/{i}/name",
                     f"The resource of {r['store']} is named from its class: what is its name?", r["name"],
                     [r["store"]], r["evidence"])
            if r["_entity"] and r["key"] is None:
                self.ask(f"key_{r['name']}", "other", "resources.json", f"/resources/{i}/key",
                         f"The entity {r['store']} has no single @Id field: which field is the key?", None,
                         [r["store"]], r["evidence"])
            for j, o in enumerate(r["operations"]):
                self.ask(f"kind_{r['name']}_{o['name']}", "other", "resources.json",
                         f"/resources/{i}/operations/{j}/kind",
                         f"Is {o['call']['routine']} a {o['kind']} of {r['name']}? Proposed from "
                         + ("its endpoint's method" if o.get("endpoint") else "its name and what it returns") + ".",
                         o["kind"], o["model_ids"], o["evidence"])
                for k, pname, why, proposal in o["_asks"]:
                    self.ask(f"param_{o['name']}_{snake(pname)}", "other", "resources.json",
                             f"/resources/{i}/operations/{j}/call/params/{k}/from",
                             f"The parameter {pname} of {o['call']['routine']} {why}: where does its value come "
                             f"from (request.<name>, state.<name> or literal:<value>)?"
                             + (f" Proposed: {proposal} (a plain value the page could send)." if proposal else ""),
                             proposal, o["model_ids"], o["evidence"])
        for i, j, table, column in relations:
            d = entities[i]["decisions"][j]
            self.ask(f"relation_{table}_{column}", "other", "entities.json", f"/entities/{i}/decisions/{j}",
                     f"{d['why']}: is the relation {d['choice']}?", d["choice"], d["model_ids"], d["evidence"])
        pages = [sid for sid, s in self.ex.screens.items() if s.get("layout") == "page"]
        about = ([pages[0]], self.ex.screens[pages[0]].get("evidence")) if pages else \
            next((([r["store"]], r["evidence"]) for r in resources), None)
        if about:
            self.ask(discover.APP_NAME, "name", "resources.json", "", "What is the application's name (the API's and "
                     "the web pages' title)? It is proposed from the folder the model was made from.",
                     self.application_name(), *about)
        clean = [{**{k: v for k, v in r.items() if not k.startswith("_")},
                  "operations": [{k: v for k, v in o.items() if not k.startswith("_")} for o in r["operations"]]}
                 for r in resources]
        docs = {
            "resources.json": {**self.header("resources"), "resources": clean, "messages": [], "left_out": [],
                               "not_available": self._not_available(clean), "transactions": [], "queues": []},
            "entities.json": {**self.header("entities"), "entities": entities},
            "screens.json": {**self.header("screens"), "forms": []},
            "auth.json": {**self.header("auth"), "login": None, "claims": [], "access": [],
                          "session": {"scope": "browser_tab", "claim": None}},
            "decisions.json": {**self.header("decisions"), "approved": False, "questions": self.questions,
                               "approved_hash": None},
        }
        if self.design is not None:
            discover.write_drafts(self.design, docs)
        return docs
