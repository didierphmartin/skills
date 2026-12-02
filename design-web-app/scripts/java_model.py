"""java_model.py: a read-only query layer over a codemap Java export (design spec §5).

Everything comes from what the export states: unit `run_as` (codemap's entry reasons), unit `screens[]` with
`layout: page`, unit `serves` (`{endpoint, routine, evidence}`), routine `calls` / `stores` / `reads`, and the
annotations codemap keeps on types and fields. No class, page or URL is recognised by its name.

- `source_of(export)`: the source language of the export, "java" or "cobol"; mixed sources are refused.
- `JavaModel(export)`: `web_classes`, `front_controllers`, `match_endpoint`, `service_calls`, `endpoints`,
  `entities`, `bean_validation`.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import validate  # noqa: E402

# codemap's java plug-in entry reasons (unit `run_as`) that make a class web tier
WEB_REASONS = {"servlet (Java EE)", "servlet filter (Java EE)", "JSF backing bean (JSF)", "REST resource (JAX-RS)",
               "WebSocket endpoint (Java EE)"}
# a non-web class carrying one of these is container-managed (EJB or CDI): its routines are service methods
MANAGED = {"Stateless", "Stateful", "Singleton", "MessageDriven", "ApplicationScoped", "RequestScoped",
           "SessionScoped", "Dependent", "Named"}
# the annotations of a class keeping per-user state through the HTTP session (their simple names: javax or jakarta)
SESSION = {"SessionScoped", "Stateful"}
# the scopes of a web bean that keep it across requests (CDI / JSF: session, flow, conversation, view; their simple
# names, javax or jakarta), and the Spring `@Scope` values that do
KEPT_SCOPES = {"SessionScoped", "FlowScoped", "ConversationScoped", "ViewScoped", "SessionScope"}
SPRING_KEPT = {"session", "globalSession", "SCOPE_SESSION", "SCOPE_GLOBAL_SESSION"}
# the Java EE API types whose values say who the user is or what the web tier keeps for them (both namespaces):
# a value read from one is never a value the client sends
SESSION_TYPES = ("library:javax.servlet.http.HttpSession", "library:jakarta.servlet.http.HttpSession")
REQUEST_TYPES = ("library:javax.servlet.http.HttpServletRequest", "library:jakarta.servlet.http.HttpServletRequest",
                 "library:javax.servlet.ServletRequest", "library:jakarta.servlet.ServletRequest")
FACES_CONTEXT_TYPES = ("library:javax.faces.context.ExternalContext", "library:jakarta.faces.context.ExternalContext",
                       "library:javax.faces.context.FacesContext", "library:jakarta.faces.context.FacesContext")
IDENTITY_TYPES = ("library:java.security.Principal", "library:javax.ws.rs.core.SecurityContext",
                  "library:jakarta.ws.rs.core.SecurityContext", "library:javax.security.enterprise.SecurityContext",
                  "library:jakarta.security.enterprise.SecurityContext", "library:javax.ejb.SessionContext",
                  "library:jakarta.ejb.SessionContext", "library:javax.ejb.EJBContext", "library:jakarta.ejb.EJBContext")
# the methods of a request or faces context that read the session or the container's user (the servlet and JSF APIs)
SESSION_READS = {"getSession", "getSessionMap", "getRemoteUser", "getUserPrincipal", "isUserInRole"}
# library packages whose objects are persistence or messaging (JPA, JDBC, DataSource, JMS)
PERSISTENCE_LIBS = ("library:javax.persistence.", "library:jakarta.persistence.", "library:java.sql.",
                    "library:javax.sql.", "library:jakarta.sql.", "library:javax.jms.", "library:jakarta.jms.")
# the web APIs (both namespaces): a class typed by one of them (a parameter, a return, a field) is web tier
WEB_APIS = validate.WEB_API_TYPES       # the web APIs' types (servlet, faces, ws.rs, websocket)
VALIDATION = ("NotNull", "Size", "Min", "Max", "Pattern", "Email", "Digits")
RELATIONS = ("OneToOne", "OneToMany", "ManyToOne", "ManyToMany")


def source_of(export):
    """'java' or 'cobol', from the units' `language` (model.json `languages` when there are no units)."""
    langs = {u.get("language") for u in export.units.values() if u.get("language")} \
        or set(export.root.get("languages") or [])
    langs &= {"java", "cobol"}
    if len(langs) > 1:
        raise discover.InputError("model", "mixed sources (cobol and java) are not supported")
    return next(iter(langs), "cobol")


# ------------------------------------------------------------------------------------------- annotations

_ANN = re.compile(r"@([\w.]+)\s*(?:\((.*)\))?\s*$", re.S)


def ann_name(text):
    """`@javax.persistence.Table(name = "x")` -> 'Table'."""
    m = _ANN.match(text.strip())
    return m.group(1).rsplit(".", 1)[-1] if m else None


def _split_top(text):
    """Split on commas outside strings, parentheses and braces."""
    out, depth, cur, quote, i = [], 0, "", None, 0
    while i < len(text):
        ch = text[i]
        if quote:
            cur += ch
            if ch == "\\" and i + 1 < len(text):
                cur += text[i + 1]
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            cur += ch
        elif ch in "({[":
            depth += 1
            cur += ch
        elif ch in ")}]":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    if cur.strip():
        out.append(cur)
    return out


def _value(text):
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] == '"':
        esc = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}
        return re.sub(r"\\(.)", lambda m: esc.get(m.group(1), m.group(1)), t[1:-1], flags=re.S)
    if re.fullmatch(r"-?\d+[lL]?", t):
        return int(t.rstrip("lL"))
    if re.fullmatch(r"-?\d+\.\d*([eE]-?\d+)?[dDfF]?", t):
        return float(t.rstrip("dDfF"))
    if t in ("true", "false"):
        return t == "true"
    return t


def ann_args(text):
    """The elements of an annotation as written: `@Size(min = 1, max = 4)` -> {'min': 1, 'max': 4};
    `@Min(0)` -> {'value': 0}. String literals are unquoted, integers are ints, anything else stays as text."""
    m = _ANN.match(text.strip())
    if not m or m.group(2) is None:
        return {}
    out = {}
    for part in _split_top(m.group(2)):
        kv = re.match(r"\s*(\w+)\s*=(?!=)\s*(.*)$", part, re.S)
        if kv:
            out[kv.group(1)] = _value(kv.group(2))
        else:
            out["value"] = _value(part)
    return out


def _type_refs(t):
    """Every `ref` a model type states, through collections, references and nested fields."""
    if isinstance(t, dict):
        if isinstance(t.get("ref"), str):
            yield t["ref"]
        for k, v in t.items():
            if k != "ref" and isinstance(v, (dict, list)):
                yield from _type_refs(v)
    elif isinstance(t, list):
        for x in t:
            yield from _type_refs(x)


def _web_typed(unit):
    """Does a routine's parameter or return, or a field, have a type from the web APIs?"""
    types = [f.get("type") for f in unit.get("fields") or []]
    for r in unit.get("routines") or []:
        sig = r.get("signature") or {}
        types += [p.get("type") for p in sig.get("params") or []] + [sig.get("returns")]
    return any(ref.startswith(WEB_APIS) for ref in _type_refs(types))


def _anns(entity):
    return entity.get("annotations") or []


def _find(anns, name):
    return next((a for a in anns if ann_name(a) == name), None)


# ------------------------------------------------------------------------------------------- the model

class JavaModel:
    def __init__(self, export):
        self.export = export
        self.routines = {}     # routine id -> routine dict
        self.unit_of = {}      # routine id -> unit id
        for uid, u in export.units.items():
            for r in u.get("routines") or []:
                self.routines[r["id"]] = r
                self.unit_of[r["id"]] = uid
        self._web = None
        self._served = None
        self._reach = {}

    # ---------------------------------------------------------------- web tier

    def web_classes(self):
        """Unit ids of the web tier: classes reading or writing a page screen, classes serving an endpoint
        (servlets, JAX-RS resources, WebSocket endpoints), and classes whose entry reason is web (filters, JSF
        backing beans), and classes typed by the servlet, JSF, JAX-RS or WebSocket APIs (a routine's parameter or
        return, or a field: helpers a servlet delegates to)."""
        if self._web is None:
            entry = {e.get("unit"): e.get("run_as") for e in self.export.root.get("entry_points") or []}
            self._web = sorted(uid for uid, u in self.export.units.items()
                               if any(s.get("layout") == "page" for s in u.get("screens") or [])
                               or u.get("serves")
                               or u.get("run_as") in WEB_REASONS or entry.get(uid) in WEB_REASONS
                               or _web_typed(u))
        return list(self._web)

    def _is_web(self, uid):
        if self._web is None:
            self.web_classes()
        return uid in self._web

    def _served_list(self):
        """[(verb, path, unit, serves entry)] for every endpoint a unit serves."""
        if self._served is None:
            self._served = []
            for uid in sorted(self.export.units):
                for s in self.export.units[uid].get("serves") or []:
                    verb, _, path = (s.get("endpoint") or "").partition(" ")
                    if path:
                        self._served.append((verb, path, uid, s))
        return self._served

    def _matches(self, path, method):
        method = (method or "ANY").upper()
        hits = [x for x in self._served_list() if x[1] == path]
        if method == "ANY":
            return hits
        same = [x for x in hits if x[0] == method]
        return same or [x for x in hits if x[0] == "ANY"]

    def _match(self, path, method="ANY"):
        hits = self._matches(path, method)
        if hits:
            return (hits[0], True) if len(hits) == 1 else None
        segs = [s for s in path.split("/") if s]
        if len(segs) < 2:
            return None
        hits = self._matches("/" + "/".join(segs[1:]), method)
        return (hits[0], False) if len(hits) == 1 else None

    def match_endpoint(self, path, method="ANY"):
        """(endpoint text, exact) for the one served endpoint a page target reaches, else None. A path not served
        as written is tried without its first segment (a context root the model does not state): when exactly one
        endpoint then matches it is returned with exact False, a proposal."""
        m = self._match(path, method)
        return (f"{m[0][0]} {m[0][1]}", m[1]) if m else None

    def front_controllers(self):
        """Unit ids of the servlets that page forms post to (a form `to` of `endpoint:<verb> <path>` matched to the
        endpoint a class serves; a proposal match counts)."""
        out = set()
        for s in self.export.screens.values():
            for form in s.get("forms") or []:
                to = form.get("to") or ""
                if not to.startswith("endpoint:"):
                    continue
                verb, _, path = to[len("endpoint:"):].partition(" ")
                m = self._match(path, verb)
                if m:
                    out.add(m[0][2])
        return sorted(out)

    def endpoints(self):
        """The resource methods serving an endpoint (`serves` entries naming a routine): [{routine, method, path,
        evidence}]."""
        return [{"routine": s["routine"], "method": verb, "path": path, "evidence": list(s.get("evidence") or [])}
                for verb, path, _, s in self._served_list() if s.get("routine")]

    # ---------------------------------------------------------------- service methods

    def _unit_id(self, rid):
        return self.unit_of.get(rid) or rid.split("#", 1)[0]

    def _skipped(self, rid, accessors=True):
        """Library ids and constructors are never followed nor service methods; getters and setters (Java bean
        convention) are skipped when `accessors` (a web class's routines: a non-web target is judged by the
        service test alone)."""
        if rid.startswith("library:"):
            return True
        r = self.routines.get(rid)
        if r is None:
            return False
        if r.get("kind") in ("constructor", "block"):
            return True
        if not accessors:
            return False
        name = r.get("name") or ""
        sig = r.get("signature") or {}
        params = sig.get("params") or []
        void = (sig.get("returns") or {}).get("t") == "void"
        if not params and not void and (re.match(r"get[A-Z0-9_]", name) or re.match(r"is[A-Z0-9_]", name)):
            return True
        return len(params) == 1 and void and bool(re.match(r"set[A-Z0-9_]", name))

    def _managed(self, uid):
        u = self.export.units.get(uid) or {}
        return any(ann_name(a) in MANAGED for a in (u.get("type_info") or {}).get("annotations") or [])

    def session_scoped(self, uid):
        """Does the class keep per-user state (CDI @SessionScoped, EJB @Stateful; javax or jakarta)?"""
        u = self.export.units.get(uid) or {}
        return any(ann_name(a) in SESSION for a in (u.get("type_info") or {}).get("annotations") or [])

    def keeps_across_requests(self, uid):
        """Does the class keep its state across requests: a scope annotation of KEPT_SCOPES (session, flow,
        conversation, view; javax or jakarta), or Spring `@Scope("session")` / `@Scope(value = "session")`?"""
        u = self.export.units.get(uid) or {}
        for a in (u.get("type_info") or {}).get("annotations") or []:
            name = ann_name(a)
            if name in KEPT_SCOPES:
                return True
            if name == "Scope":
                args = ann_args(a)
                value = args.get("value", args.get("scopeName"))
                if isinstance(value, str) and value.rsplit(".", 1)[-1].strip('"') in SPRING_KEPT:
                    return True
        return False

    def _is_entity(self, uid):
        u = self.export.units.get(uid) or {}
        return _find((u.get("type_info") or {}).get("annotations") or [], "Entity") is not None

    @staticmethod
    def _persistence_type(t):
        return any(ref.startswith(PERSISTENCE_LIBS) for ref in _type_refs(t))

    def _persistence_field(self, fid):
        return self._persistence_type((self.export.fields.get(fid) or {}).get("type"))

    def _direct_persistence(self, r):
        if r.get("stores"):
            return True
        if any(self._persistence_field(f) for f in (r.get("reads") or []) + (r.get("writes") or [])):
            return True
        sig = r.get("signature") or {}
        if self._persistence_type([p.get("type") for p in sig.get("params") or []] + [sig.get("returns")]):
            return True
        # codemap lists no calls on library objects; an entity constructor is a call it does list
        for c in r.get("calls") or []:
            for t in [c.get("target")] + list(c.get("candidates") or []):
                tr = self.routines.get(t) if t else None
                if tr is not None and tr.get("kind") == "constructor" and self._is_entity(self._unit_id(t)):
                    return True
        return False

    def _reaches_persistence(self, rid):
        """Does this routine, or a non-web routine it calls (any dispatch candidate), read or write stored data or
        messages? Depth-first with a visited set, so call cycles end."""
        if rid in self._reach:
            return self._reach[rid]
        seen, stack, found = set(), [rid], False
        while stack and not found:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            r = self.routines.get(cur)
            if r is None or self._is_web(self._unit_id(cur)):
                continue
            if self._direct_persistence(r):
                found = True
                break
            for c in r.get("calls") or []:
                stack += [t for t in [c.get("target")] + list(c.get("candidates") or []) if t and t not in seen]
        self._reach[rid] = found
        return found

    def _is_service(self, call):
        targets = [t for t in [call.get("target")] + list(call.get("candidates") or [])
                   if t and not t.startswith("library:") and not self._is_web(self._unit_id(t))]
        return any(self._managed(self._unit_id(t)) or self._reaches_persistence(t) for t in targets)

    def _interface_of(self, rid):
        """The interface routine declaring the same routine as `rid`, on an interface its class implements
        (through superclasses and superinterfaces of the folder); `rid` itself when its class is an interface."""
        uid, _, sig = rid.partition("#")
        u = self.export.units.get(uid) or {}
        if (u.get("type_info") or {}).get("category") == "interface":
            return rid
        # breadth first over the supertypes, nearest first: an interface a superclass implements, or one an
        # implemented interface extends, counts as well
        seen, todo = {uid}, []

        def supers(x):
            ti = (self.export.units.get(x) or {}).get("type_info") or {}
            return [t for t in (ti.get("implements") or []) + (ti.get("extends") or []) if t in self.export.units]

        todo = supers(uid)
        while todo:
            cur = todo.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            cu = self.export.units[cur]
            if (cu.get("type_info") or {}).get("category") == "interface" \
                    and f"{cur}#{sig}" in {r["id"] for r in cu.get("routines") or []}:
                return f"{cur}#{sig}"
            todo += supers(cur)
        return None

    def service_calls(self, routine_id):
        """The service methods a web routine reaches (spec §5): calls into web classes are followed, a call into
        a non-web class stops there and is a service call when that class is container-managed or the routine
        reaches stored data or messages. Constructors and `library:` ids are skipped; getters and setters only on
        web classes (a non-web target is judged by the service test alone). Each service routine once per start, in walk order: [{routine, interface, line, evidence, via}]."""
        out, taken, seen = [], set(), set()

        def walk(rid, via):
            if rid in seen:
                return
            seen.add(rid)
            r = self.routines.get(rid)
            if r is None:
                return
            via = via + [rid]
            for c in r.get("calls") or []:
                target = c.get("target")
                if not target or self._skipped(target, accessors=False):
                    continue
                if self._is_web(self._unit_id(target)):
                    for t in dict.fromkeys([target] + list(c.get("candidates") or [])):
                        if self._is_web(self._unit_id(t)) and not self._skipped(t):
                            walk(t, via)
                    continue
                if target in taken or not self._is_service(c):
                    continue
                taken.add(target)
                out.append({"routine": target, "interface": self._interface_of(target), "line": c.get("line"),
                            "evidence": list(c.get("evidence") or []), "via": via})

        walk(routine_id, [])
        return out

    # ---------------------------------------------------------------- entities and validation

    def entities(self):
        """One entry per `@Entity` class: {unit, table, columns[{name, field, type, id, generated}],
        relations[{field, kind, target, mapped_by, join_column, evidence}], evidence}. Table from `@Table(name)`,
        else `@Entity(name)`, else the class name; columns from the instance fields that are neither `@Transient`
        nor relations, named by `@Column(name)` else the field name."""
        out = []
        for uid in sorted(self.export.units):
            u = self.export.units[uid]
            tanns = (u.get("type_info") or {}).get("annotations") or []
            ent = _find(tanns, "Entity")
            if ent is None:
                continue
            table = ann_args(_find(tanns, "Table") or "").get("name") or ann_args(ent).get("name") \
                or ann_args(ent).get("value") or u.get("name") or uid.rsplit(".", 1)[-1]
            columns, relations = [], []
            for f in u.get("fields") or []:
                anns = _anns(f)
                names = {ann_name(a) for a in anns}
                if f.get("static") or "Transient" in names:
                    continue
                rel = next((n for n in RELATIONS if n in names), None)
                if rel:
                    t = f.get("type") or {}
                    target = t.get("ref") if t.get("t") == "named" else \
                        ((t.get("of") or {}).get("ref") if isinstance(t.get("of"), dict) else None)
                    relations.append({"field": f["id"], "kind": rel, "target": target,
                                      "mapped_by": ann_args(_find(anns, rel)).get("mappedBy"),
                                      "join_column": ann_args(_find(anns, "JoinColumn") or "").get("name"),
                                      "evidence": list(f.get("evidence") or [])})
                    continue
                columns.append({"name": ann_args(_find(anns, "Column") or "").get("name") or f.get("name"),
                                "field": f["id"], "type": f.get("type"),
                                "id": bool(names & {"Id", "EmbeddedId"}), "generated": "GeneratedValue" in names})
            out.append({"unit": uid, "table": table, "columns": columns, "relations": relations,
                        "evidence": list(u.get("evidence") or [])})
        return out

    def bean_validation(self, field_id):
        """The Bean Validation constraints on a field: [{kind, params, evidence}] in source order."""
        f = self.export.fields.get(field_id) or {}
        return [{"kind": ann_name(a), "params": ann_args(a), "evidence": list(f.get("evidence") or [])}
                for a in _anns(f) if ann_name(a) in VALIDATION]
