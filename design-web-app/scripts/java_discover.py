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
  `literal:<value>`, a getter of the session-scoped instance the call runs on or a static value of a non-web class
  -> `server.<routine id>` (the REST layer calls it), an object of a model class built from the page's data ->
  `request.<name>` (a request object of that class); `call.session` marks a session-scoped or stateful service
  class; who the user is is never `request.`: a value read from the HTTP session or the container's user (a parameter
  or field the model types HttpSession, Principal, SecurityContext..., or a session read on a request or faces
  context) is null with a flagged `param_*` question, and a property (chain) of a web bean whose scope keeps it across
  requests that the page form running the call does not type is `state.<name>` when the model shows who sets it (an
  operation whose result the bean writes: its `state_to`; a page field bound to it: the field's `state_to`), else
  null, flagged; anything else (a computed value, a property no form running the call types) is null with a
  `param_<operation>_<name>` question with no proposal (flagged: secure by default). `kind` is a proposal from the
  HTTP method, the return and the name (`kind_<resource>_<operation>`); `stores[]` lists the entities the routine
  and the non-web routines it reaches (every dispatch candidate) read or write (the model's store accesses, entity
  constructors).
- resources: operations grouped by the entity they return, else take, else the one entity they store, else their
  service class (`name_resource_*`, `key_*`).
- entities: one table per @Entity class (java_model.entities), its join columns, relations as `relation` decisions
  (`relation_<table>_<column>`).
- questions for what a page names but the model cannot tie to a routine (`bean_<page>_<name>`) and for web routines
  that reach a REST endpoint through an HTTP client (`endpoint_<class>_<routine>`, settled by judgment).
- forms, rules and messages: the form pass (form_pass, below): templates and composite components fold into the pages
  using them; one form per other page, merged when their commands and forms run the same operations; admin, menus
  and left-out pages; rules of origin page (the page's checks, Bean Validation on the bound property); the messages
  the action methods show. auth.json is none.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import java_model  # noqa: E402
import validate  # noqa: E402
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
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
# a page element that carries no value the user types or sees (a hidden input names the front controller's action)
HIDDEN = {"input:hidden", "inputHidden"}
# the model type of a bound property -> the web field type
FIELD_TYPES = {"int": "numeric", "decimal": "decimal", "float": "decimal", "date": "date", "time": "date",
               "timestamp": "date"}
# an operation's kind -> the kind of the entry a form offers it by
ENTRY_KINDS = {"list": "list", "read": "view", "create": "add", "update": "edit", "delete": "delete",
               "action": "action"}
# the questions the form pass asks (it replaces them when it runs again)
FORM_PASS_PREFIXES = ("name_form_", "merge_", "admin_", "left_out_", "messages_", "message_")
# an element id a page tool generates or a submit's usual name: never an entry's name
GENERIC_ID = re.compile(r"(?i)(command|submit|button|action|form|input)\d*")
# a JSF composite component: a page under a resource library folder `resources/<library>/`
_COMPOSITE_PATH = re.compile(r"(^|/)resources/[^/]+/[^/]+$")


def snake(text):
    """A name from a Java identifier: `getOrdersByStatus` -> get_orders_by_status, `widgetID` -> widget_id."""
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


def args_of(call):
    """The argument texts of a model call: its `args` (codemap's java plug-in >= 0.6.1: the full text of each, in
    order), else read from `expr` (older exports, whose `expr` may be cut short: then None)."""
    if not call:
        return None
    if isinstance(call.get("args"), list):
        return [str(a).strip() for a in call["args"]]
    return call_args(call.get("expr"))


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


def local_tag(tag):
    """`ui:repeat` -> 'repeat' (the tag's name without its namespace prefix)."""
    return (tag or "").rsplit(":", 1)[-1]


def page_checks(field):
    """The rules a page field's own checks state: [(kind, params)] (required, length from length / maxlength,
    range from longRange / doubleRange, pattern from regex). `size` is a display width and `validator` a check
    written in code: neither is a rule here."""
    out = []
    if field.get("required"):
        out.append(("required", {}))
    for c in field.get("checks") or []:
        v = c.get("validator")
        if v == "required":
            out.append(("required", {}))
        elif v == "length" and isinstance(c.get("max"), int):
            out.append(("length", {"max": c["max"], **({"min": c["min"]} if isinstance(c.get("min"), int)
                                                       and c["min"] > 0 else {})}))
        elif v == "maxlength" and isinstance(c.get("value"), int):
            out.append(("length", {"max": c["value"]}))
        elif v in ("longRange", "doubleRange") and (c.get("min") is not None or c.get("max") is not None):
            out.append(("range", {k: c[k] for k in ("min", "max") if c.get(k) is not None}))
        elif v == "regex" and isinstance(c.get("pattern") or c.get("value"), str):
            out.append(("pattern", {"regex": c.get("pattern") or c.get("value")}))
    return out


def bean_rules(constraints):
    """Bean Validation constraints (java_model.bean_validation) -> [(kind, params, message, evidence)]: NotNull
    required, Size length (a minimum alone: required when it is 1), Min / Max range, Pattern pattern; Email and Digits state no
    check the client runs as written (the service checks them again)."""
    out = []
    for c in constraints:
        a, k = c["params"], c["kind"]
        msg = a.get("message") if isinstance(a.get("message"), str) and a.get("message") else None
        if k == "NotNull":
            out.append(("required", {}, msg, c["evidence"]))
        elif k == "Size" and isinstance(a.get("max"), int):
            out.append(("length", {"max": a["max"], **({"min": a["min"]} if isinstance(a.get("min"), int)
                                                       and a["min"] > 0 else {})}, msg, c["evidence"]))
        elif k == "Size" and a.get("min") == 1:
            out.append(("required", {}, msg, c["evidence"]))
        elif k in ("Min", "Max") and isinstance(a.get("value"), (int, float)):
            # @Min and @Max on one property are one range (each alone states its one bound)
            same = next((x for x in out if x[0] == "range" and k.lower() not in x[1]), None)
            if same is None:
                out.append(("range", {k.lower(): a["value"]}, msg, c["evidence"]))
            else:
                out[out.index(same)] = ("range", dict(sorted({**same[1], k.lower(): a["value"]}.items(),
                                                             key=lambda kv: kv[0] != "min")),
                                        same[2] or msg, same[3] + [x for x in c["evidence"] if x not in same[3]])
        elif k == "Pattern" and isinstance(a.get("regexp"), str):
            out.append(("pattern", {"regex": a["regexp"]}, msg, c["evidence"]))
    return out


def regex_example(regex):
    """A value the regex matches whole (each repeat at its minimum, a digit 0, a word character a, a class's
    first character), or None when the regex uses anything else."""
    try:
        from re import _parser as sre  # noqa: PLC0415 (Python 3.11+)
    except ImportError:  # pragma: no cover
        import sre_parse as sre  # noqa: PLC0415
    try:
        tree = sre.parse(regex)
    except Exception:  # noqa: BLE001 (re.error and the parser's own)
        return None
    cats = {"CATEGORY_DIGIT": "0", "CATEGORY_WORD": "a", "CATEGORY_SPACE": " ", "CATEGORY_NOT_DIGIT": "a",
            "CATEGORY_NOT_SPACE": "a", "CATEGORY_NOT_WORD": "-"}

    def one(items):
        out = ""
        for op, av in items:
            name = str(op)
            if name == "LITERAL":
                out += chr(av)
            elif name == "ANY":
                out += "a"
            elif name == "IN":
                kind, val = av[0]
                if str(kind) == "LITERAL":
                    out += chr(val)
                elif str(kind) == "RANGE":
                    out += chr(val[0])
                elif str(kind) == "CATEGORY" and str(val) in cats:
                    out += cats[str(val)]
                else:
                    return None
            elif name in ("MAX_REPEAT", "MIN_REPEAT"):
                part = one(av[2])
                if part is None:
                    return None
                out += part * av[0]
            elif name in ("SUBPATTERN", "BRANCH"):
                part = one(av[-1] if name == "SUBPATTERN" else av[1][0])
                if part is None:
                    return None
                out += part
            elif name != "AT":
                return None
        return out

    ex = one(tree)
    return ex if ex is not None and re.fullmatch(regex, ex) else None


def split_concat(expr):
    """The parts of a Java string concatenation (`"a " + x + "b"`), split on the `+` outside strings and
    brackets."""
    parts, depth, cur, quote, i = [], 0, "", None, 0
    while i < len(expr):
        ch = expr[i]
        if quote:
            cur += ch
            if ch == "\\" and i + 1 < len(expr):
                cur += expr[i + 1]
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            cur += ch
        elif ch in "([{":
            depth += 1
            cur += ch
        elif ch in ")]}":
            depth -= 1
            cur += ch
        elif ch == "+" and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
        i += 1
    parts.append(cur.strip())
    return [p for p in parts if p]


def message_text(arg):
    """The text a message argument writes: its string literals as written, every other part a `{name}` (the last
    name the part reads, `{widget_count}` for `data.getWidgetCount()`); None when no literal holds a letter."""
    out, literal = "", False
    for part in split_concat(arg):
        if _STRING.fullmatch(part):
            v = java_model._value(part)
            out += v
            literal = literal or bool(re.search(r"[A-Za-z]", v))
        else:
            names = [re.sub(r"^(get|is)(?=[A-Z])", "", n) for n in re.findall(r"[A-Za-z_]\w*", part)
                     if n not in JAVA_WORDS]
            out += "{" + (snake(names[-1]) if names else "value") + "}"
    return out.strip() if literal and out.strip() else None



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
        self.linked = {}        # pending entry -> [operation identities] (judgment: form_pass); [] = judged: none
        self.targets = {}       # (page, n) -> the front controller its n-th form posts to (judgment: form_pass)
        self.shows = {}         # page -> [operation identities] the branch forwarding to it ran (judgment: form_pass)
        self._reached = {}
        self._candidates_of = None
        self.state_set = {}     # operation identity -> [{name, from}] its result sets (a kept bean property)
        self.page_state = None  # field id typed on a page -> the state name a later operation reads it by
        self._kept_fields = {}  # the same, for the names some operation reads (the form pass's)
        self._inputs = {}
        self._alias = {}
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
        """The value source of each parameter at one call site, from the argument the caller writes (the call's
        `args`): ('server', routine id) for a value the REST layer gets itself (a getter of the session-scoped
        service instance the call runs on, a static value of a non-web class), else arg_source's, else ('object',
        name) for an object of a model class the web class builds from the page's data."""
        caller = site["via"][-1] if site.get("via") else None
        r = self.jm.routines.get(caller) or {}
        call = next((c for c in r.get("calls") or [] if c.get("target") == site["routine"]
                     and c.get("line") == site.get("line")), None)
        target = self.jm.routines.get(site["routine"]) or {}
        ptypes = [type_ref(p.get("type")) for p in (target.get("signature") or {}).get("params") or []]
        args = args_of(call)
        if args is None or len(args) != nparams or len(ptypes) != nparams:
            return [None] * nparams
        unit = self.jm._unit_id(site["routine"])
        # the instance the call runs on (the receiver written before the method name)
        m = re.match(r"\s*(?:this\s*\.\s*)?([A-Za-z_]\w*)\s*\.", (call or {}).get("expr") or "")
        recv = m.group(1) if m and self.jm.session_scoped(unit) else None
        cunit = self.jm._unit_id(caller)
        fields = self._fields(cunit)
        out = []
        for a, t in zip(args, ptypes):
            # G1b: a local variable is read as its init (the model's `locals`), one level; a local assigned again
            # after its init has no single source (a question)
            local = self._local(r, a, (call or {}).get("line"))
            if local is not None:
                # an assignment of this very call's result (`x = svc.f(x)`) comes after the argument is read
                again = [x for x in local.get("assigned") or []
                         if re.sub(r"\s+", "", x) != re.sub(r"\s+", "", (call or {}).get("expr") or "")]
                if again or not isinstance(local.get("init"), str):
                    out.append(None)
                    continue
                a = local["init"]
                if self._local(r, a, (call or {}).get("line")) is not None:
                    out.append(None)        # a chain of locals: one level only
                    continue
            who = self._identity(a, r, cunit)
            if who:
                out.append(("identity", who))
                continue
            src = self._server_source(a, recv, unit, r) or arg_source(a, fields, self._nested)
            if src and src[0] == "request":
                src = self._kept(a, src, cunit, fields, site) or src
            if src and src[0] == "request" and src[2] is not None:
                typed = self._typed_with(site.get("page"), (site.get("via") or [None])[0])
                if src[2] not in typed:
                    # a property no form running the call types: unresolved (a question, never a silent value)
                    src = None
                elif typed[src[2]] != src[2]:
                    # typed through another property's setter: the request field is that input's
                    prop = self._prop_name(typed[src[2]])
                    src = ("request", prop, typed[src[2]], prop)
            src = src or self._request_parameter(a, r, cunit) or self._built(a, t[0], r, fields)
            if local is not None and src and src[0] == "object":
                src = ("object", local["name"])     # the request object keeps the local's name
            out.append(src)
        return out

    @staticmethod
    def _local(r, arg, line):
        """The routine's local variable an argument names (`locals` {name, type, init, line, assigned}, codemap's java
        plug-in >= 0.6.2), the nearest declared before the call; None when the argument is no bare name of one."""
        m = re.fullmatch(r"\s*([A-Za-z_]\w*)\s*", arg or "")
        if not m:
            return None
        hits = [x for x in r.get("locals") or [] if x.get("name") == m.group(1)
                and (not isinstance(line, int) or not isinstance(x.get("line"), int) or x["line"] <= line)]
        return max(hits, key=lambda x: x.get("line") or 0) if hits else None

    def _types(self, r, unit):
        """{name: model type} of what a routine's text can name: the class's fields, its locals, its parameters."""
        types = {n: (self.ex.fields.get(fid) or {}).get("type") for n, fid in self._fields(unit).items()}
        types.update({x.get("name"): x.get("type") for x in r.get("locals") or []})
        types.update({p.get("name"): p.get("type") for p in (r.get("signature") or {}).get("params") or []})
        return types

    def _request_parameter(self, arg, r, unit):
        """('request', name, None) for a value the request carries: one `getParameter("<name>")` on a parameter,
        field or local the model types HttpServletRequest / ServletRequest (possibly inside a conversion)."""
        hits = re.findall(r'(?<![\w.$])([A-Za-z_]\w*)\s*\.\s*getParameter\s*\(\s*"([^"\\]+)"\s*\)', arg)
        if len(hits) != 1:
            return None
        root, name = hits[0]
        refs = list(java_model._type_refs(self._types(r, unit).get(root)))
        if not any(x.startswith(java_model.REQUEST_TYPES) for x in refs):
            return None
        return ("request", name, None, name)        # the request field is named by the parameter

    def _identity(self, arg, r, unit):
        """Why an argument is who the user is or what the web tier keeps for them, read from the Java EE APIs: a
        value of a parameter or field typed HttpSession, Principal, SecurityContext, SessionContext / EJBContext,
        or a session or container-user read (`getSession`, `getSessionMap`, `getRemoteUser`, `getUserPrincipal`)
        on one typed HttpServletRequest / ServletRequest or a JSF FacesContext / ExternalContext (the model's types,
        java_model). None otherwise (a local is read through its init by the caller, _sources)."""
        types = self._types(r, unit)
        bare = _STRING.sub('""', arg)
        for m in re.finditer(r"(?<![\w.$])([A-Za-z_]\w*)\s*((?:\.\s*\w+\s*(?:\((?:[^()]|\([^()]*\))*\))?\s*)*)", bare):
            refs = list(java_model._type_refs(types.get(m.group(1))))
            methods = set(re.findall(r"\.\s*(\w+)\s*\(", m.group(2)))
            if any(x.startswith(java_model.SESSION_TYPES) for x in refs):
                return (f"is read from the HTTP session ({arg.strip()}): what the web tier keeps for the user is "
                        f"never a value the client sends, and the model shows no operation it is set from")
            if any(x.startswith(java_model.IDENTITY_TYPES) for x in refs) or (
                    methods & java_model.SESSION_READS
                    and any(x.startswith(java_model.REQUEST_TYPES + java_model.FACES_CONTEXT_TYPES) for x in refs)):
                return (f"is the container's user or the HTTP session ({arg.strip()}): who the user is is never a "
                        f"value the client sends, and the model shows no operation it is set from")
        return None

    def _kept(self, arg, src, unit, fields, site):
        """The source of a property of a web bean whose scope keeps it across requests (java_model
        keeps_across_requests: the calling bean's own property, or a property chain of a bean field the calling
        class holds): None when the request running the call carries it (an input bound to it in the page form that
        runs the call's start routine: a request value); else
        ('state', name, why) when the model shows where the web tier stores it (a routine of that bean runs an
        operation returning the type of the property it writes: that operation's state_to sets it) or a page types
        it (that page field's state_to); else ('kept', why): no source, flagged."""
        m = re.fullmatch(r"(?:this\s*\.\s*)?([A-Za-z_]\w*)((?:\s*\.\s*(?:get|is)[A-Z0-9_]\w*\s*\(\s*\))*)", arg.strip())
        root = m.group(1) if m else src[1]
        props = [re.sub(r"^(?:get|is)", "", g) for g in re.findall(r"\.\s*(\w+)\s*\(", m.group(2))] if m else []
        props = [x[:1].lower() + x[1:] for x in props]
        if root not in fields:
            return None
        rtype = (self.ex.fields.get(fields[root]) or {}).get("type") or {}
        rcls = rtype.get("ref") if rtype.get("t") == "named" else None
        if self.jm.keeps_across_requests(unit):
            holder, path = unit, [root] + props
        elif rcls in self.ex.units and self.jm._is_web(rcls) and self.jm.keeps_across_requests(rcls) and props:
            holder, path = rcls, props
        else:
            return None
        fid, page = src[2], site.get("page")
        if fid is not None and fid in self._typed_with(page, (site.get("via") or [None])[0]):
            return None
        last = snake(path[-1])
        prev = snake(path[-2]) if len(path) > 1 else ""
        name = f"{prev}_{last}" if prev and not last.startswith(prev) else last
        cls_name = (self._unit(holder).get("name") or holder).rsplit(".", 1)[-1]
        sets = self._set_by(holder, path)
        if sets:
            for ident, frm in sets:
                got = self.state_set.setdefault(ident, [])
                if not any(x["name"] == name for x in got):
                    got.append({"name": name, "from": frm})
            return ("state", name, f"is kept by {cls_name} across requests (its scope) and set from the result of "
                                   f"{', '.join(i for i, _ in sets)}")
        typed = [sid for sid in self._pages() if sid != page and fid is not None and fid in self._page_inputs(sid)]
        if typed:
            binds = {self._page_inputs(sid)[fid] for sid in typed}
            if binds != {fid} and len(binds) == 1:
                # typed through another property's setter: the state is named by that input's property
                prop = snake(self._prop_name(next(iter(binds))))
                name = f"{prev}_{prop}" if prev and not prop.startswith(prev) else prop
            if self.page_state is not None:
                for b in binds:
                    self.page_state[b] = name
            return ("state", name, f"is kept by {cls_name} across requests (its scope) and typed on "
                                   f"{', '.join(typed)}")
        return ("kept", f"is kept by {cls_name} across requests (its scope): never a value the client sends, and the "
                        f"model shows neither an operation nor a page that sets it")

    def _set_by(self, holder, path):
        """[(operation identity, state_to from)]: a routine of the holder bean (or a superclass) that writes the
        path's first property (the field, or its setter) and runs a service method returning that property's type
        (not a collection): `from` is `returns` for the property itself, else the returned type's own field the
        next step names (deeper chains: none)."""
        fid = self._fields(holder).get(path[0])
        t = (self.ex.fields.get(fid) or {}).get("type") or {}
        ref = t.get("ref") if t.get("t") == "named" else None
        if fid is None or ref is None or len(path) > 2:
            return []
        frm = "returns"
        if len(path) == 2:
            frm = next((f["id"] for f in self._unit(ref).get("fields") or [] if f.get("name") == path[1]), None)
            if frm is None:
                return []
        setter = f"set{path[0][:1].upper()}{path[0][1:]}"
        out = []
        for u in self._supers(holder):
            for r in self._unit(u).get("routines") or []:
                writes = fid in (r.get("writes") or []) or any(
                    (self.jm.routines.get(c.get("target") or "") or {}).get("name") == setter
                    and self.jm._unit_id(c.get("target") or "") in self._supers(holder) for c in r.get("calls") or [])
                if not writes or r.get("name") == setter:
                    continue
                for c in self.jm.service_calls(r["id"]):
                    ret = ((self.jm.routines.get(c["routine"]) or {}).get("signature") or {}).get("returns")
                    if type_ref(ret) == (ref, False):
                        out.append((c["interface"] or c["routine"], frm))
        return list(dict.fromkeys(out))

    def _typed_with(self, sid, start):
        """{typed model id: the input's binding} of the input fields of the page forms that run `start` (what one
        request carries; _typed_by): a form whose command's action is that routine, or posting to an endpoint its
        class serves."""
        out, todo, seen = {}, [sid], set()
        unit = self.jm._unit_id(start) if start else None
        while todo:
            cur = todo.pop()
            s = self.ex.screens.get(cur) if cur else None
            if cur in seen or not s:
                continue
            seen.add(cur)
            beans = {b["name"]: b for b in s.get("beans") or [] if b.get("name")}
            for f in s.get("forms") or []:
                runs = False
                for c in f.get("commands") or []:
                    act = c.get("action") if isinstance(c, dict) else None
                    b = beans.get(act.get("bean")) if isinstance(act, dict) and act.get("bean") else None
                    if b and b.get("class") and act.get("method"):
                        r = self._routine(b["class"], act["method"], len(act.get("args") or []))
                        runs = runs or (r is not None and r["id"] == start)
                to = f.get("to") or ""
                if to.startswith("endpoint:"):
                    verb, _, path = to[len("endpoint:"):].partition(" ")
                    hit = self.jm._match(path, verb)
                    runs = runs or bool(hit and hit[0][2] == unit)
                if runs:
                    alias = self._aliases(sid)
                    for x in f.get("fields") or []:
                        if x.get("component") not in HIDDEN:
                            out.update({k: alias.get(v, v) for k, v in self._typed_by(beans, x).items()})
            todo += [self._screen_at(inc.get("path")) for inc in s.get("includes") or [] if not inc.get("static")]
        return out

    def _aliases(self, sid):
        """{binding: the binding the page's form field keeps}: the form pass keeps one field per name (the bound
        property's name), so a second input of the same name (e.g. two view parameters for one URL parameter) is
        that field."""
        if sid in self._alias:
            return self._alias[sid]
        self._alias[sid] = out = {}
        kept, todo, seen = {}, [sid], set()
        while todo:
            cur = todo.pop(0)
            s = self.ex.screens.get(cur) if cur else None
            if cur in seen or not s:
                continue
            seen.add(cur)
            beans = {b["name"]: b for b in s.get("beans") or [] if b.get("name")}
            for f in s.get("forms") or []:
                for x in f.get("fields") or []:
                    if x.get("component") in HIDDEN:
                        continue
                    bid = self._bind(beans, x.get("binding"))
                    prop = ((x.get("binding") or {}).get("property") or "").rsplit(".", 1)[-1]
                    name = snake(prop or x.get("id") or x.get("name") or "field")
                    first = kept.setdefault(name, bid)
                    if bid and first and first != bid:
                        out[bid] = first
            todo += [self._screen_at(inc.get("path")) for inc in s.get("includes") or [] if not inc.get("static")]
        return out

    def _typed_by(self, beans, x):
        """{typed model id: binding} of one page input: the property it is bound to, and the fields that property's
        setter writes (the model's `writes` of `set<P>` on the property's class: JSF calls it with what is typed, so
        a converting setter such as setXName(name) fills field x)."""
        bid = self._bind(beans, x.get("binding"))
        if not bid:
            return {}
        out = {bid: bid}
        cls, _, member = bid.partition("#")
        prop = re.sub(r"^(?:get|is)", "", member.split("(", 1)[0]) if "(" in member else member
        setter = self._routine(cls, "set" + prop[:1].upper() + prop[1:], 1)
        for fid in (setter or {}).get("writes") or []:
            out.setdefault(fid, bid)
        return out

    @staticmethod
    def _prop_name(bid):
        """The property a binding id names: `C#x` -> x, `C#getX()` -> x."""
        member = bid.partition("#")[2]
        if "(" in member:
            member = re.sub(r"^(?:get|is)", "", member.split("(", 1)[0])
        return member[:1].lower() + member[1:]

    def _page_inputs(self, sid):
        """{typed model id: the input's binding} of the input fields of a page and the pages it includes
        (_typed_by)."""
        if sid in self._inputs:
            return self._inputs[sid]
        self._inputs[sid] = out = {}
        todo, seen = [sid], set()
        while todo:
            cur = todo.pop()
            s = self.ex.screens.get(cur) if cur else None
            if cur in seen or not s:
                continue
            seen.add(cur)
            beans = {b["name"]: b for b in s.get("beans") or [] if b.get("name")}
            alias = self._aliases(sid)
            for f in s.get("forms") or []:
                for x in f.get("fields") or []:
                    if x.get("component") not in HIDDEN:
                        out.update({k: alias.get(v, v) for k, v in self._typed_by(beans, x).items()})
            todo += [self._screen_at(inc.get("path")) for inc in s.get("includes") or [] if not inc.get("static")]
        return out

    @staticmethod
    def _is_getter(g):
        sig = g.get("signature") or {}
        return not sig.get("params") and (sig.get("returns") or {}).get("t") not in (None, "void") \
            and re.match(r"(get|is)[A-Z0-9_]", g.get("name") or "") is not None

    def _class_named(self, name, near):
        """The model class a simple name in `near`'s source names: the one its unit uses, else the only one."""
        found = [u for u, x in self.ex.units.items() if (x.get("name") or "").rsplit(".", 1)[-1] == name]
        used = [u for u in found if u in ((self._unit(near).get("uses_types") or []) if near else [])]
        return (used or found)[0] if len(used or found) == 1 else None

    def _server_source(self, arg, recv, unit, r):
        """('server', routine id) for `recv.getX()` on the session-scoped instance the operation calls, or a static
        value of a non-web class: `Cls.getX()` (a static routine with no argument) or `Cls.x` (a static field, read
        through its class's static getter); None otherwise (or when the routine is not in the model)."""
        a = arg.strip()
        m = re.fullmatch(r"(?:this\s*\.\s*)?([A-Za-z_]\w*)\s*\.\s*(\w+)\s*\(\s*\)", a)
        if m and recv is not None and m.group(1) == recv:
            g = self._routine(unit, m.group(2), 0)
            return ("server", g["id"]) if g and self._is_getter(g) else None
        m = re.fullmatch(r"([A-Z]\w*)\s*\.\s*(\w+)\s*(\(\s*\))?", a)
        if not m:
            return None
        cls = self._class_named(m.group(1), self.jm._unit_id(r.get("id") or ""))
        if cls is None or self.jm._is_web(cls):
            return None
        if m.group(3):
            g = self.jm.routines.get(f"{cls}#{m.group(2)}()")
        else:
            f = next((f for f in self._unit(cls).get("fields") or [] if f.get("name") == m.group(2)), None)
            g = self._getter(cls, m.group(2)) if f and f.get("static") else None
        return ("server", g["id"]) if g and g.get("static") and not (g.get("signature") or {}).get("params") \
            and (g.get("signature") or {}).get("returns", {}).get("t") not in (None, "void") else None

    def _built(self, arg, ptype, r, fields):
        """('object', name) for an object of a (non-web) model class the caller builds from the page's data: `new
        C(...)`, or a local the routine fills by constructing C (not a property of the class)."""
        if ptype not in self.ex.units or self.jm._is_web(ptype):
            return None
        simple = (self._unit(ptype).get("name") or ptype).rsplit(".", 1)[-1]
        a = arg.strip()
        if re.match(rf"new\s+(?:[\w.]+\.)?{re.escape(simple)}\s*\(", a):
            return ("object", simple)
        m = re.fullmatch(r"([a-z_]\w*)", a)
        if not m or m.group(1) in fields:
            return None
        built = any((self.jm.routines.get(c.get("target") or "") or {}).get("kind") == "constructor"
                    and self.jm._unit_id(c["target"]) == ptype for c in r.get("calls") or [])
        return ("object", m.group(1)) if built else None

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
                # who the user is (any site) is never a client value, nor a value the web tier keeps from an earlier
                # request at some site (a page step keeping what is typed covers the site typing it too); else the
                # first site giving a source
                given = [ss[k] for ss in per_site if ss[k] is not None]
                src = next((x for x in given if x[0] in ("identity", "kept")), None) \
                    or next((x for x in given if x[0] == "state"), None) or next(iter(given), None)
                if src is not None and src[0] in ("identity", "kept"):
                    params.append({"name": p["name"], "type": ptype, "from": None})
                    asks.append((k, p["name"], src[1], None))
                    continue
                if src is not None and src[0] == "state":
                    params.append({"name": p["name"], "type": ptype, "from": f"state.{src[1]}"})
                    asks.append((k, p["name"], src[2], f"state.{src[1]}"))
                    continue
                if ep is not None and src is None:
                    web = any(ref.startswith(java_model.WEB_APIS) for ref in java_model._type_refs(p.get("type")))
                    src = None if web else ("request", p["name"], None)
                    why = "is supplied by the web container (a web API type)" if web else None
                else:
                    why = "is computed by the web class (no property of the page and no single literal)"
                if src is None:
                    # secure by default: a value no form running the call types, no literal, no state and no server
                    # value is never proposed as a request field (it may be who the user is): asked, no proposal
                    params.append({"name": p["name"], "type": ptype, "from": None})
                    asks.append((k, p["name"], why, None))
                elif src[0] == "literal":
                    params.append({"name": p["name"], "type": ptype, "from": f"literal:{src[1]}"})
                elif src[0] == "server":
                    params.append({"name": p["name"], "type": ptype, "from": f"server.{src[1]}"})
                elif src[0] == "object":
                    rname = unique(snake(src[1]), taken)
                    request.append({"name": rname, "field": None})
                    params.append({"name": p["name"], "type": ptype, "from": f"request.{rname}"})
                else:
                    rname = unique(snake(src[3] if len(src) > 3 else p["name"]), taken)
                    request.append({"name": rname, "field": src[2]})
                    params.append({"name": p["name"], "type": ptype, "from": f"request.{rname}"})
            rtype, coll = type_ref(sig.get("returns"))
            call = {"unit": self.jm._unit_id(routine), "routine": routine,
                    **({"interface": iface} if iface and iface != routine else {}),
                    **({"session": True} if self.jm.session_scoped(self.jm._unit_id(routine)) else {}),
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
                  "_routine_name": r.get("name") or routine, "_asks": asks, "_sites": sites, "_ident": ident}
            ops.append(op)
        # the kept values an operation's result sets (state_to, after `call` in the document's key order)
        for op in ops:
            got = self.state_set.get(op["_ident"]) or self.state_set.get(op["call"]["routine"])
            if got:
                keys = list(op)
                op["state_to"] = list(got)
                for k in keys[keys.index("call") + 1:]:
                    op[k] = op.pop(k)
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

    # ------------------------------------------------------------------------------------- pages and forms

    def _pages(self):
        return [sid for sid, s in self.ex.screens.items() if s.get("layout") == "page"]

    def _page_name(self, sid):
        """A form name from the page's file name: `/docs/userFAQ.xhtml` -> user_faq."""
        path = self.ex.screens[sid].get("path") or sid.split(":", 1)[-1]
        return snake(path.rsplit("/", 1)[-1].rsplit(".", 1)[0])

    def _screen_at(self, path):
        """The page screen a web path names: `screen:<path>`, else the one page whose path ends with it."""
        if not path or "<%" in path:
            return None
        sid = "screen:" + (path if path.startswith("/") else "/" + path)
        if sid in self.ex.screens:
            return sid
        tail = "/" + path.lstrip("/")
        hits = [x for x in self._pages() if (self.ex.screens[x].get("path") or "").endswith(tail)]
        return hits[0] if len(hits) == 1 else None

    def _cases(self, sid):
        """The navigation cases (faces-config, model.json `definitions.navigation`) from a page:
        [{outcome, action, to (screen or None), evidence}]."""
        nav = (self.ex.root.get("definitions") or {}).get("navigation") or {}
        path = self.ex.screens[sid].get("path") or ""
        out = []
        for key in (f"faces:{path}", "faces:*"):
            d = nav.get(key) or {}
            for st in d.get("statements") or []:
                out.append({"outcome": st.get("outcome"), "action": st.get("action"),
                            "to": self._screen_at(st.get("to")), "evidence": d.get("evidence")})
        return out

    def _folded(self):
        """{page: (what, [pages using it])} for the pages that are no form (spec §5): a page other pages include
        (or use as a template) that no link, command, form target or navigation case reaches, and a JSF composite
        component (a page under `resources/<library>/` declaring its interface), used by the pages writing its
        tag (codemap keeps the tag in the page's `other`)."""
        reached, used, tags = set(), {}, {}
        for sid in self._pages():
            s = self.ex.screens[sid]
            forms = s.get("forms") or []
            for x in [*(s.get("links") or []), *forms, *(c for f in forms for c in f.get("commands") or [])]:
                if (x.get("to") or "").startswith("screen:"):
                    reached.add(x["to"])
            reached |= {c["to"] for c in self._cases(sid) if c["to"]}
            for inc in s.get("includes") or []:
                t = None if inc.get("static") else self._screen_at(inc.get("path"))
                if t and t != sid:
                    used.setdefault(t, []).append(sid)
            for o in s.get("other") or []:
                tags.setdefault(local_tag(o.get("tag")), []).append(sid)
        out = {}
        for sid in self._pages():
            s = self.ex.screens[sid]
            path = (s.get("path") or "").lstrip("/")
            if _COMPOSITE_PATH.search(path) and any(local_tag(o.get("tag")) == "interface"
                                                    for o in s.get("other") or []):
                stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
                out[sid] = ("composite", [u for u in tags.get(stem, []) if u != sid])
            elif sid in used and sid not in reached:
                out[sid] = ("template", list(dict.fromkeys(used[sid])))
        return out

    def _parts(self, sid, folded):
        """The page and the folded pages whose elements are part of it (included or used, transitively)."""
        out, todo = [], [sid]
        while todo:
            cur = todo.pop(0)
            if cur in out:
                continue
            out.append(cur)
            for inc in self.ex.screens[cur].get("includes") or []:
                t = None if inc.get("static") else self._screen_at(inc.get("path"))
                if t in folded:
                    todo.append(t)
            todo += [t for t, (what, users) in folded.items() if what == "composite" and cur in users]
        return out

    def _type_of(self, mid):
        if mid in self.ex.fields:
            return self.ex.fields[mid].get("type")
        return ((self.jm.routines.get(mid) or {}).get("signature") or {}).get("returns")

    def _bind(self, beans, bd):
        """The model id of the property a binding `{bean, property}` names on a bean of the page (a field, else its
        getter; a dotted path followed through the property's class), or None."""
        if not isinstance(bd, dict) or not bd.get("bean") or not bd.get("property"):
            return None
        cls = (beans.get(bd["bean"]) or {}).get("class")
        if cls not in self.ex.units:
            return None
        props = bd["property"].split(".")
        fid = self._fields(cls).get(props[0])
        if len(props) > 1:
            return self._nested(fid, props[1:]) if fid else None
        getter = self._getter(cls, props[0])
        return fid or (getter["id"] if getter else None)

    def _prop_of(self, t, prop):
        """The model id of the property `prop` of the class a model type names (an element class for a
        collection), or None."""
        if isinstance(t, dict) and t.get("t") in ("collection", "array"):
            t = t.get("of")
        cls = t.get("ref") if isinstance(t, dict) and t.get("t") == "named" else None
        if cls not in self.ex.units:
            return None
        getter = self._getter(cls, prop)
        return self._fields(cls).get(prop) or (getter["id"] if getter else None)

    @staticmethod
    def _field_type(t):
        return FIELD_TYPES.get(t.get("t") if isinstance(t, dict) else None, "text")

    def _configures(self, rid):
        """A configuration routine: a static routine of a non-web class, reaching no stored data, that writes a
        static field of its class (the application's settings)."""
        r = self.jm.routines.get(rid)
        uid = self.jm._unit_id(rid)
        if r is None or not r.get("static") or self.jm._is_web(uid) or uid in self.entity_units \
                or self.jm._reaches_persistence(rid):
            return False
        return any(f.startswith(uid + "#") and (self.ex.fields.get(f) or {}).get("static")
                   and not (self.ex.fields.get(f) or {}).get("final") for f in r.get("writes") or [])

    def _reach(self, rid):
        """What a web routine a page runs reaches: (operation identities in call order, the web routines that
        call an HTTP client, [(configuration routine, call)], [(web routine, call)] every call of the web
        routines on the way)."""
        if rid in self._reached:
            return self._reached[rid]
        idents = list(dict.fromkeys(c["interface"] or c["routine"] for c in self.jm.service_calls(rid)))
        http, config, calls, seen, stack = [], [], [], set(), [rid]
        while stack:
            cur = stack.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            r = self.jm.routines.get(cur)
            if r is None or not self.jm._is_web(self.jm._unit_id(cur)):
                continue
            if self._uses_http(r):
                http.append(cur)
            for c in r.get("calls") or []:
                calls.append((cur, c))
                for t in [c.get("target")] + list(c.get("candidates") or []):
                    if not t or t.startswith("library:") or t in seen:
                        continue
                    if self.jm._is_web(self.jm._unit_id(t)):
                        stack.append(t)
                    elif self._configures(t) and t not in [x for x, _ in config]:
                        config.append((t, c))
        self._reached[rid] = (idents, http, config, calls)
        return self._reached[rid]

    def _page_draft(self, sid, folded):
        """One page with the folded pages it uses: its programs, fields, lists, entries (keyed by what they run:
        ("op", identity), ("http", web routine), ("action", servlet unit, the submit's parameter values)),
        buttons, links, rules, the action methods it runs and the questions about its form targets."""
        s = self.ex.screens[sid]
        d = {"sid": sid, "programs": [], "fields": [], "lists": [], "entries": {}, "actions": [], "links": [],
             "rules": [], "config": [], "routines": [], "asks": [], "keyed": [],
             "own_beans": bool(s.get("beans")), "own_content": any(s.get(k) for k in ("forms", "outputs", "tables"))}
        names, n_target = set(), 0

        def entry(key, kind, name, own):
            e = d["entries"].setdefault(key, {"key": key, "kind": kind, "name": name, "own": False})
            e["own"] = e["own"] or own
            return key

        def run(rid, own):
            """The entries a routine the page runs gives: its operations, else its HTTP calls (judged)."""
            idents, http, config, _ = self._reach(rid)
            keys = [entry(("op", i), None, None, own) for i in idents]
            keys += [entry(("http", h), "action", snake(self.jm.routines[h]["name"]), own) for h in http]
            if own:
                d["config"] += config
            return keys

        def add_field(field, rules):
            if field["name"] in names:
                return
            names.add(field["name"])
            lengths = [p["max"] for k, p, *_ in rules if k == "length" and isinstance(p.get("max"), int)]
            if lengths:
                field["length"] = min(lengths)
            d["fields"].append(field)
            for kind, params, msg, ev, mids in rules:
                if kind == "pattern":
                    example = regex_example(params["regex"])
                    if example is None or validate.pattern_problems(params["regex"], example,
                                                                    min(lengths) if lengths else None):
                        continue        # no example, or syntax JavaScript reads otherwise: the service checks it
                    params = {**params, "example": example}
                keyed = isinstance(msg, str) and re.search(r"\{[^{}]+\}", msg)
                if keyed:
                    msg = None          # a resource bundle key (or a value filled at run time): no client text
                rule = {"field": field["name"], "screen": sid, "kind": kind, "params": params, "message": msg,
                        "origin": "page", "model_ids": sorted(set(mids)), "evidence": _ev(ev),
                        "decided_by": "discovery"}
                if not any({k: v for k, v in r.items() if k not in ("model_ids", "evidence")}
                           == {k: v for k, v in rule.items() if k not in ("model_ids", "evidence")}
                           for r in d["rules"]):
                    d["rules"].append(rule)
                    if keyed:
                        d["keyed"].append((rule, keyed.group(0)))

        for part in self._parts(sid, folded):
            ps = self.ex.screens[part]
            pev = ps.get("evidence")
            own = part == sid
            beans = {b["name"]: b for b in ps.get("beans") or [] if b.get("name")}
            # judged: what the front controller's branch forwarding to this page read for it to show
            for ident in self.shows.get(part, []):
                entry(("op", ident), None, None, own)
            d["programs"] += [b["class"] for b in beans.values() if b.get("class") in self.ex.units]
            row_cmds = {cid for t in ps.get("tables") or [] for col in t.get("columns") or []
                        for cid in col.get("commands") or []}
            commands = {}
            for f in ps.get("forms") or []:
                fev = self._first(f.get("evidence"), pev)
                for x in f.get("fields") or []:
                    if x.get("component") in HIDDEN:
                        continue
                    bid = self._bind(beans, x.get("binding"))
                    prop = ((x.get("binding") or {}).get("property") or "").rsplit(".", 1)[-1]
                    xev = self._first(x.get("evidence"), fev)
                    rules = [(k, p, None, xev, [part]) for k, p in page_checks(x)]
                    if bid in self.ex.fields:
                        rules += [(k, p, m, self._first(ev, xev), [part, bid])
                                  for k, p, m, ev in bean_rules(self.jm.bean_validation(bid))]
                    add_field({"name": snake(prop or x.get("id") or x.get("name") or "field"), "screen": sid,
                               "element": x.get("id") or x.get("name"), "binding": bid,
                               "label": x.get("label") if isinstance(x.get("label"), str) and x["label"]
                               and "#{" not in x["label"] else None,
                               "type": self._field_type(self._type_of(bid)) if bid else "text", "input": True,
                               **({"state_to": self._kept_fields[bid]} if bid in self._kept_fields else {}),
                               "section": None, "model_ids": [part] + ([bid] if bid else []), "evidence": _ev(xev)},
                              rules)
                to = f.get("to")
                submits = [c for c in f.get("commands") or [] if not isinstance(c.get("action"), dict)
                           or not c["action"].get("method")] if to is not None or f.get("method") else []
                if (to or "").startswith("endpoint:") or ("method" in f and to is None):
                    n_target += 1
                    hit = None
                    if to:
                        verb, _, path = to[len("endpoint:"):].partition(" ")
                        m = self.jm._match(path, (f.get("method") or verb or "ANY").upper())
                        hit = (m[0][2], f"{m[0][0]} {m[0][1]}", m[1]) if m else None
                    elif (sid, n_target) in self.targets:
                        # judged: the form posts to the URL its page was reached at, that front controller's
                        unit = self.targets[(sid, n_target)]
                        served = next((f"{v} {pth}" for v, pth, u, _ in self.jm._served_list() if u == unit), unit)
                        hit = (unit, served, True)
                    if hit is None or not hit[2]:
                        d["asks"].append((n_target, hit[1] if hit else None, to, fev))
                    if hit:
                        unit = hit[0]
                        d["programs"].append(unit)
                        for c in submits or [{"id": f.get("id") or "submit", "label": None, "params": {},
                                              "evidence": fev}]:
                            values = tuple(dict.fromkeys(str(v) for v in [*(f.get("params") or {}).values(),
                                                                          *(c.get("params") or {}).values()]))
                            # its name: the first plain word among what the submit sends, a generic element id
                            # (command1, submit, action) aside
                            words = [*(c.get("params") or {}).values(), c.get("id"), *(f.get("params") or {}).values()]
                            word = next((str(v) for v in words if isinstance(v, str) and re.fullmatch(
                                r"[A-Za-z]\w*", v) and not GENERIC_ID.fullmatch(v)), None)
                            key = entry(("action", unit, values), "action", snake(word or "submit"), own)
                            if c is not None and (c.get("label") or c.get("id")) and submits:
                                d["actions"].append({"label": c.get("label") or c["id"], "key": key, "then": None,
                                                     "model_ids": [part], "evidence": self._first(c.get("evidence"),
                                                                                                fev)})
                elif (to or "").startswith("screen:"):
                    d["links"].append({"label": (submits[0].get("label") if submits else None) or f.get("id"),
                                       "to": to, "model_ids": [part], "evidence": fev})
                for c in f.get("commands") or []:
                    commands.setdefault(c.get("id"), c)
                    act = c.get("action") if isinstance(c.get("action"), dict) else {}
                    cev = self._first(c.get("evidence"), fev)
                    label = c.get("label") if isinstance(c.get("label"), str) and c["label"] \
                        and "#{" not in c["label"] else None
                    if act.get("bean") and act.get("method"):
                        cls = (beans.get(act["bean"]) or {}).get("class")
                        r = self._routine(cls, act["method"], len(act.get("args") or [])) if cls else None
                        if r is None:
                            continue
                        d["routines"].append(r["id"])
                        keys = run(r["id"], own)
                        then = next((x["to"] for x in self._cases(part) if x["to"] and x.get("action")
                                     and x["action"] == act.get("text")), None)
                        if keys and c.get("id") not in row_cmds:
                            d["actions"].append({"label": label or snake(act["method"]).replace("_", " "),
                                                 "key": keys[0], "then": then, "model_ids": [part, r["id"]],
                                                 "evidence": cev})
                        elif not keys and (c.get("to") or "").startswith("screen:"):
                            d["links"].append({"label": label or c.get("id"), "to": c["to"], "model_ids": [part],
                                               "evidence": cev})
                    elif act.get("text") and not (c.get("to") or "").startswith("endpoint:"):
                        target = c.get("to") if (c.get("to") or "").startswith("screen:") else next(
                            (x["to"] for x in self._cases(part) if x["to"] and x["outcome"] == act["text"]), None)
                        if target:
                            d["links"].append({"label": label or act["text"], "to": target, "model_ids": [part],
                                               "evidence": cev})
            # the values the page shows: their getters run when it is shown, as do the beans' @PostConstruct
            for o in ps.get("outputs") or []:
                bid = self._bind(beans, o.get("binding"))
                if bid:
                    prop = o["binding"]["property"].rsplit(".", 1)[-1]
                    add_field({"name": snake(prop), "screen": sid, "element": o["binding"].get("text") or prop,
                               "binding": bid, "label": None, "type": self._field_type(self._type_of(bid)),
                               "input": False, "section": None, "model_ids": [part, bid],
                               "evidence": _ev(self._first(o.get("evidence"), pev))}, [])
            shown = [x.get("binding") for f in ps.get("forms") or [] for x in f.get("fields") or []]
            shown += [o.get("binding") for o in ps.get("outputs") or []]
            shown += [t.get("value") for t in ps.get("tables") or []]
            for bd in shown:
                b = beans.get((bd or {}).get("bean")) if isinstance(bd, dict) else None
                if b and b.get("class") and bd.get("property"):
                    g = self._getter(b["class"], bd["property"].split(".")[0])
                    if g is not None:
                        run(g["id"], own)
            for b in beans.values():
                for u in self._supers(b.get("class")) if b.get("class") else []:
                    for r in self._unit(u).get("routines") or []:
                        if any(java_model.ann_name(a) == "PostConstruct" for a in r.get("annotations") or []):
                            run(r["id"], own)
            for t in ps.get("tables") or []:
                self._list(d, sid, part, ps, t, beans, commands, run)
            for ln in ps.get("links") or []:
                if (ln.get("to") or "").startswith("screen:"):
                    d["links"].append({"label": ln.get("label") or ln["to"].split(":", 1)[1], "to": ln["to"],
                                       "model_ids": [part], "evidence": self._first(ln.get("evidence"), pev)})
        d["programs"] = list(dict.fromkeys(d["programs"]))
        return d

    def _list(self, d, sid, part, ps, t, beans, commands, run):
        """A page table as a list: a column per bound value of the row variable, one for the commands of a
        column, whose commands are row actions when their argument names a column (the row's key)."""
        bid = self._bind(beans, t.get("value"))
        rtype = self._type_of(bid) if bid else None
        cols, rows, taken = [], [], set()
        tev = self._first(t.get("evidence"), ps.get("evidence"))
        for col in t.get("columns") or []:
            header = col.get("header") if isinstance(col.get("header"), str) and col["header"] \
                and "#{" not in col["header"] else None
            bd = col.get("binding")
            if isinstance(bd, dict) and bd.get("bean") == t.get("var") and bd.get("property"):
                prop = bd["property"].rsplit(".", 1)[-1]
                pid = self._prop_of(rtype, bd["property"].split(".")[0]) if rtype else None
                cols.append({"name": unique(snake(prop), taken), "label": header,
                             "type": self._field_type(self._type_of(pid)) if pid else "text", "input": False,
                             "_prop": bd["property"]})
            elif col.get("commands"):
                name = unique(snake(header) if header else "actions", taken)
                cols.append({"name": name, "label": header, "type": "text", "input": False, "_prop": None})
                for cid in col["commands"]:
                    c = commands.get(cid) or {}
                    act = c.get("action") if isinstance(c.get("action"), dict) else {}
                    cls = (beans.get(act.get("bean")) or {}).get("class")
                    r = self._routine(cls, act["method"], len(act.get("args") or [])) if cls and act.get("method") \
                        else None
                    if r is None:
                        continue
                    keys = run(r["id"], part == sid)
                    args = [a.split(".", 1)[1] for a in act.get("args") or [] if a.startswith(f"{t.get('var')}.")]
                    label = c.get("label") if isinstance(c.get("label"), str) and c["label"] \
                        and "#{" not in c["label"] else snake(act["method"]).replace("_", " ")
                    if keys and len(args) == 1:
                        rows.append({"column": name, "label": label, "key": keys[0], "_key_prop": args[0],
                                     "model_ids": [part, r["id"]],
                                     "evidence": _ev(self._first(c.get("evidence"), tev)),
                                     "decided_by": "discovery"})     # read from the page: no question
                    elif keys:
                        d["actions"].append({"label": label, "key": keys[0], "then": None,
                                             "model_ids": [part, r["id"]],
                                             "evidence": self._first(c.get("evidence"), tev)})
        if not cols:
            return
        actions = []
        for ra in rows:
            key_col = next((c["name"] for c in cols if c["_prop"] == ra["_key_prop"]), None)
            if key_col:
                actions.append({**{k: v for k, v in ra.items() if k != "_key_prop"}, "key_from": key_col})
        d["lists"].append({"name": snake(t.get("id") or ((t.get("value") or {}).get("property") or "list")),
                           "screen": sid, "columns": [{k: v for k, v in c.items() if k != "_prop"} for c in cols],
                           "_actions": actions, "model_ids": [part] + ([bid] if bid else []), "evidence": _ev(tev)})

    def _impls(self, rid):
        """The routines a call of `rid` may run (its dispatch candidates anywhere in the model)."""
        if self._candidates_of is None:
            self._candidates_of = {}
            for r in self.jm.routines.values():
                for c in r.get("calls") or []:
                    if c.get("target"):
                        self._candidates_of.setdefault(c["target"], set()).update(
                            t for t in c.get("candidates") or [] if t and not t.startswith("library:"))
        return sorted(self._candidates_of.get(rid, ()))

    def _accesses(self, op):
        """{entity unit: access letters} the store accesses of an operation's service method and the non-web
        routines it reaches state (R, C, U, D; entity constructors are not counted here)."""
        call = op["call"]
        stack = [call["routine"], *self._impls(call["routine"]),
                 *(self._impls(call["interface"]) if call.get("interface") else [])]
        seen, out = set(), {}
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
                if unit:
                    out.setdefault(unit, set()).update(x for x in st.get("ops") or "" if x in "RCUD")
            for c in r.get("calls") or []:
                stack += [t for t in [c.get("target")] + list(c.get("candidates") or [])
                          if t and not t.startswith("library:") and t not in seen
                          and not self.jm._is_web(self.jm._unit_id(t))]
        return out

    # ------------------------------------------------------------------------------------- the form pass

    def form_pass(self, docs):
        """The forms of the page variant, drafted again from the model and the drafts' operations: one form per
        page that is no template or composite component (those are left out, their elements part of the pages
        using them); pages that run the same operations (their commands, forms and shown values) merged into one
        form (`merge_*`), unless one links to the other; a
        form whose operations only rebuild data or change configuration marked admin (`admin_*`); a page reaching
        no operation, with no input field, a menu when it links to forms, else left out (`left_out_*`); the
        messages the action methods show. Pending entries (a form posting to a front controller, a call through an
        HTTP client) run the operations `self.linked` names for them: {("action", servlet unit, value) |
        ("routine", web routine): [operation identities]} (judgment; an empty list: the routine reaches none, its
        entry is dropped); a form whose target the page does not state posts to the front controller
        `self.targets` {(page, n): unit} names for it (judgment); a page a front controller forwards to shows what
        that branch ran, `self.shows` {page: [operation identities]} (judgment). Run again, it replaces what it
        drafted (forms, page entries of left_out, messages, its questions) and adds no question twice."""
        if self.page_state is None:
            # run again on its own (judgment's replay): the values pages type for later operations, from the model
            self.page_state, self.questions = {}, []
            self._operations(self._page_starts())
        self.questions = docs["decisions.json"]["questions"]
        self.questions[:] = [q for q in self.questions if not self._form_pass_question(q)]
        R, S = docs["resources.json"], docs["screens.json"]
        used = {prm["from"][len("state."):] for r in R["resources"] for o in r["operations"] if "call" in o
                for prm in o["call"]["params"] if isinstance(prm.get("from"), str) and prm["from"].startswith("state.")}
        self._kept_fields = {fid: name for fid, name in self.page_state.items() if name in used}
        refs = {}
        for r in R["resources"]:
            for o in r["operations"]:
                if "call" in o:
                    refs.setdefault(o["call"].get("interface") or o["call"]["routine"], (f"{r['name']}.{o['name']}", o))
        folded = self._folded()
        drafts = [self._page_draft(sid, folded) for sid in self._pages() if sid not in folded]

        def resolve(e):
            kind, *rest = e["key"]
            if kind == "op":
                idents = rest[:1]
            elif kind == "http":
                if self.linked.get(("routine", rest[0]), None) == []:
                    return []       # judged: the routine reaches no endpoint, the entry is no entry
                idents = self.linked.get(("routine", rest[0])) or []
            else:
                idents = [i for v in rest[1] for i in self.linked.get(("action", rest[0], v)) or []]
                if not idents and any(("action", rest[0], v) in self.linked for v in rest[1]):
                    return []       # judged: that branch calls no service, the entry is no entry
            got = [refs[i][0] for i in dict.fromkeys(idents) if i in refs]
            return got or ([None] if kind != "op" else [])

        for d in drafts:
            d["resolved"] = {k: resolve(e) for k, e in d["entries"].items()}
            d["own_ops"] = frozenset(x for k, e in d["entries"].items() if e["own"] for x in d["resolved"][k] if x)
            d["has_ops"] = any(d["resolved"].values())
            d["inputs"] = any(f["input"] for f in d["fields"])
            shell = not d["own_beans"] and not d["own_content"]
            d["kind"] = "form" if not shell and (d["has_ops"] or d["inputs"]) else None
        form_pages = {d["sid"] for d in drafts if d["kind"] == "form"}
        for d in drafts:
            if d["kind"] is None:
                # a menu has no fields and no lists: a page showing values stays a form (no entries, no buttons)
                d["kind"] = ("form" if d["fields"] or d["lists"] else "menu") \
                    if any(ln["to"] in form_pages for ln in d["links"]) else "left_out"

        # merge: the pages that run the same operations (their commands, forms and shown values), unless one
        # links to the other (pages navigating to one another are different pages of the application)
        links = {d["sid"]: {ln["to"] for ln in d["links"]} for d in drafts}
        groups = []
        for d in drafts:
            if d["kind"] == "left_out":
                continue
            key = d["own_ops"] if d["kind"] == "form" and d["own_ops"] else None
            group = next((g for k, g in groups if key is not None and k == key and not any(
                d["sid"] in links[x["sid"]] or x["sid"] in links[d["sid"]] for x in g)), None)
            if group is None:
                groups.append((key, [d]))
            else:
                group.append(d)
        taken, forms, form_of = set(), [], {}
        for _, pages in groups:
            lead = max(pages, key=lambda x: len(x["fields"]))     # max keeps the first of equal ones
            name = unique(self._page_name(lead["sid"]), taken)
            forms.append((name, lead, pages))
            for p in pages:
                form_of[p["sid"]] = name
        out, asks = [], []
        for name, lead, pages in forms:
            out.append(self._form(name, lead, pages, refs, form_of))
        others = {}
        for f in out:
            for e in f["entries"]:
                if e["operation"] and f["kind"] == "form":
                    others.setdefault(e["operation"], set()).add(f["name"])
        access = {ref: self._accesses(o) for ref, o in refs.values()}
        # an admin proposal compares a form with the others: with no other form it would say nothing
        several = sum(1 for f in out if f["kind"] == "form") > 1
        for i, (f, (name, lead, pages)) in enumerate(zip(out, forms)):
            if f["kind"] == "form" and several:
                why = self._admin(f, pages, access, others)
                if why:
                    f["admin"] = True
                    asks.append((f"admin_{name}", "other", "screens.json", f"/forms/{i}/admin",
                                 f"Form {name} ({', '.join(f['screens'])}): {why}. It is kept (v1 shows it like any "
                                 f"form) and marked admin, so a later version can restrict it: is it an "
                                 f"administration page?", True, f["screens"] + f["programs"], f["evidence"]))
        S["forms"] = out
        for i, (f, (name, lead, pages)) in enumerate(zip(out, forms)):
            self.ask(f"name_form_{name}", "name", "screens.json", f"/forms/{i}",
                     f"Form {name} ({', '.join(f['screens'])}): its name is the page's file name and its labels the "
                     f"page's (or none): confirm or correct them.",
                     {"name": name, "title": f["title"], "labels": {x["name"]: x["label"] for x in f["fields"]}},
                     f["model_ids"], f["evidence"])
            if len(pages) > 1:
                self.ask(f"merge_{name}", "grouping", "screens.json", f"/forms/{i}",
                         f"The pages {', '.join(f['screens'])} run the same operations: are they one web form "
                         f"(named after {lead['sid']}, the page with the most fields)?",
                         {"pages": f["screens"], "operations": sorted(lead["own_ops"])},
                         f["screens"], [x for p in pages for x in self.ex.screens[p["sid"]]["evidence"]])
        for a in asks:
            self.ask(*a)
        for i, (f, (name, lead, pages)) in enumerate(zip(out, forms)):
            for p in pages:
                for rule, key in p["keyed"]:
                    j = next(k for k, r in enumerate(f["rules"]) if r is rule)
                    self.ask(f"message_{name}_{rule['field']}", "rule", "screens.json", f"/forms/{i}/rules/{j}",
                             f"The {rule['kind']} check of {rule['field']} on {rule['screen']} names its message by "
                             f"the key {key} (a resource bundle text, or a value filled at run time): it is no client "
                             f"text. Proposed: the client shows no text of its own for this check; the message comes "
                             f"back as the application returns it.",
                             {"keep": True, "message": None, "shown": "server only, message shown as returned"},
                             rule["model_ids"], rule["evidence"])
        # the pages that are no form
        R["left_out"] = [x for x in R["left_out"] if "page" not in x]
        for sid, (what, users) in folded.items():
            reason = (f"a {'template' if what == 'template' else 'composite component'}: its elements are part of "
                      f"the pages using it ({', '.join(users)})" if users else
                      f"a {'template' if what == 'template' else 'composite component'} no page uses")
            R["left_out"].append({"page": sid, "reason": reason, "model_ids": [sid, *users],
                                  "evidence": _ev(self.ex.screens[sid].get("evidence"))})
        for d in drafts:
            if d["kind"] == "left_out":
                R["left_out"].append({"page": d["sid"], "reason": "it reaches no operation, has no input field and "
                                                                  "links to no form",
                                      "model_ids": [d["sid"]], "evidence": _ev(self.ex.screens[d["sid"]]["evidence"])})
                self.ask(f"left_out_{self._page_name(d['sid'])}", "other", "resources.json",
                         f"/left_out/{len(R['left_out']) - 1}",
                         f"{d['sid']} reaches no operation, has no input field and links to no form: is it left out "
                         f"of the web application?", True, [d["sid"]], self.ex.screens[d["sid"]]["evidence"])
        # the form targets that are not served as written
        for d in drafts:
            if d["kind"] == "left_out":
                continue
            i = next(k for k, f in enumerate(out) if d["sid"] in f["screens"])
            for n, proposal, to, ev in d["asks"]:
                self.ask(f"endpoint_{self._page_name(d['sid'])}_{n}", "other", "screens.json", f"/forms/{i}",
                         f"Form {n} of {d['sid']} posts to {to or 'a target the page does not state'}, which no "
                         f"endpoint of the application serves as written: which endpoint does it reach?"
                         + (f" Proposed: {proposal} (its path without the deployment's context root)."
                            if proposal else ""), proposal, [d["sid"]], ev or self.ex.screens[d["sid"]]["evidence"])
        self._messages(R, drafts, refs, form_of)
        return docs

    @staticmethod
    def _form_pass_question(q):
        return q["id"].startswith(FORM_PASS_PREFIXES) or (q["id"].startswith("endpoint_")
                                                          and q["document"] == "screens.json")

    def _form(self, name, lead, pages, refs, form_of):
        """The page-variant form of one page, or of pages merged into one."""
        entries, names, by_key = [], set(), {}
        for p in pages:
            for key, e in p["entries"].items():
                for ref in p["resolved"][key]:
                    k = ("ref", ref) if ref else key
                    if k in by_key:
                        by_key.setdefault((p["sid"], key), by_key[k])
                        continue
                    if ref:
                        op = next(o for r_, o in refs.values() if r_ == ref)
                        ename, kind = unique(ref.split(".", 1)[1], names), ENTRY_KINDS[op["kind"]]
                    else:
                        ename, kind = unique(e["name"], names), e["kind"]
                    entries.append({"name": ename, "kind": kind, "operation": ref})
                    by_key[k] = ename
                    by_key.setdefault((p["sid"], key), ename)
        resources = [e["operation"].split(".", 1)[0] for e in entries if e["operation"]]
        actions, navigation, lists = [], [], []
        for p in pages:
            for a in p["actions"]:
                ename = by_key.get((p["sid"], a["key"]))
                if ename is None:
                    continue
                act = {"label": a["label"], "entry": ename,
                       **({"then": {"does": "navigate", "target": form_of[a["then"]]}}
                          if a["then"] in form_of else {}),
                       "model_ids": sorted(set(a["model_ids"])), "evidence": _ev(a["evidence"])}
                # one button per label, entry and navigation (the same command on several pages or places)
                if (act["label"], act["entry"], act.get("then")) not in [(x["label"], x["entry"], x.get("then"))
                                                                         for x in actions]:
                    actions.append(act)
            for ln in p["links"]:
                if ln["to"] in form_of:
                    nav = {"label": ln["label"], "option": None, "to": form_of[ln["to"]],
                           "model_ids": sorted(set(ln["model_ids"])), "evidence": _ev(ln["evidence"])}
                    if (nav["label"], nav["to"]) not in [(x["label"], x["to"]) for x in navigation]:
                        navigation.append(nav)
            for lst in p["lists"]:
                rows = [{**{k: v for k, v in ra.items() if k != "key"}, "form": name,
                         "entry": by_key[(p["sid"], ra["key"])]} for ra in lst["_actions"]
                        if (p["sid"], ra["key"]) in by_key]
                lists.append({**{k: v for k, v in lst.items() if k != "_actions"}, **({"actions": rows} if rows else {})})
        lnames = set()
        for lst in lists:
            lst["name"] = unique(lst["name"], lnames)
        title = self.ex.screens[lead["sid"]].get("title")
        title = title if isinstance(title, str) and title.strip() and "#{" not in title else \
            name.replace("_", " ").capitalize()
        screens = [p["sid"] for p in pages]
        programs = list(dict.fromkeys(u for p in pages for u in p["programs"]))
        fields = [x for p in pages for x in p["fields"]]
        kind = "form" if lead["kind"] == "menu" and (fields or lists) else lead["kind"]   # a menu has neither
        return {"name": name, "title": title, "kind": kind, "layout": "page", "programs": programs,
                "screens": screens,
                "resource": max(dict.fromkeys(resources), key=resources.count) if resources else None,
                "sections": [], "fields": fields, "lists": lists,
                "entries": entries, "actions": actions, "navigation": navigation,
                "rules": [r for p in pages for r in p["rules"]], "model_ids": sorted(set(screens + programs)),
                "evidence": _ev([x for sid in screens for x in self.ex.screens[sid].get("evidence") or []]),
                "decided_by": "discovery-proposal"}

    def _admin(self, form, pages, access, others):
        """Why a form is an administration page (spec §5), or None: its operations only rebuild data (they create
        or delete rows of every entity of the application) or change data no other form's operation uses, or its
        commands set the application's configuration (static settings of a non-web class); never when one of its
        operations touches data the other forms use otherwise."""
        why, business = [], False
        entities = set(self.entity_units)
        touched = set()
        for ref, names in others.items():
            if names - {form["name"]}:
                touched |= set(access.get(ref) or {})
        for ref in dict.fromkeys(e["operation"] for e in form["entries"] if e["operation"]):
            acc = access.get(ref) or {}
            changed = {u for u, letters in acc.items() if letters & set("CUD")}
            if len(entities) > 1 and {u for u, letters in acc.items() if letters & set("CD")} == entities:
                why.append(f"{ref} creates or deletes rows of every entity (it rebuilds the data)")
            elif changed and not changed & touched:
                why.append(f"{ref} changes only data no other form's operation uses")
            elif acc:
                business = True
        configured = list(dict.fromkeys(t for p in pages for t, _ in p["config"]))
        if configured:
            why.append(f"its commands set the application's configuration ({', '.join(configured)})")
        return "; ".join(why) if why and not business else None

    def _messages(self, R, drafts, refs, form_of):
        """The literal texts the action methods a page runs show (a setter of a web-class property some page
        prints, called with a text), each with the operations that action method runs (else the forms running it),
        and a messages_<class> question (their conditions are judged). The model exports no library call sites
        (`new FacesMessage(..)`, `request.setAttribute(..)`) and no values assigned to fields or locals, so the
        messages it cannot show come from the judgment answers (Task 6, the answer's `messages` key), not from
        here."""
        shown = set()
        for sid in self._pages():
            s = self.ex.screens[sid]
            beans = {b["name"]: b.get("class") for b in s.get("beans") or [] if b.get("name")}
            for o in s.get("outputs") or []:
                bd = o.get("binding") or {}
                if beans.get(bd.get("bean")) and bd.get("property"):
                    shown.add((beans[bd["bean"]], bd["property"].split(".")[0]))
        found = {}
        for d in drafts:
            if d["kind"] == "left_out":
                continue
            for rid in d["routines"]:
                idents, _, _, calls = self._reach(rid)
                ops = [refs[i][0] for i in idents if i in refs]
                for caller, c in calls:
                    t = self.jm.routines.get(c.get("target") or "")
                    if t is None or not re.fullmatch(r"set[A-Z]\w*", t.get("name") or "") \
                            or len((t.get("signature") or {}).get("params") or []) != 1:
                        continue
                    cls = self.jm._unit_id(t["id"])
                    prop = t["name"][3].lower() + t["name"][4:]
                    # a property some page prints, on the setter's class or a page bean's class extending it
                    if not any(u == prop and cls in self._supers(c2) for c2, u in shown):
                        continue
                    args = args_of(c)
                    text = message_text(args[0]) if args and len(args) == 1 else None
                    if text is None:
                        continue
                    program = self.jm._unit_id(caller)
                    m = found.setdefault((program, text), {"field": self._fields(cls).get(prop), "operations": [],
                                                           "forms": [], "model_ids": [], "evidence": []})
                    m["operations"] += ops
                    m["forms"] += [] if ops else [form_of[d["sid"]]]
                    m["model_ids"].append(caller)
                    m["evidence"] += c.get("evidence") or []
        R["messages"] = [m for m in R["messages"] if m.get("decided_by") != "discovery-proposal"]
        ids = {m["id"] for m in R["messages"]}
        by_program = {}
        for (program, text), m in sorted(found.items(), key=lambda kv: (kv[0][0], min(
                self.order.get(x, (1e9, 0)) for x in kv[1]["model_ids"]), kv[1]["evidence"][:1])):
            cls = snake(self._unit(program).get("name") or program.rsplit(".", 1)[-1])
            ops = list(dict.fromkeys(m["operations"]))
            msg = {"id": unique(f"{cls}_{len(by_program.get(program, [])) + 1}", ids), "text": text,
                   "program": program, "field": m["field"], "condition": None, "operations": ops,
                   "forms": [] if ops else list(dict.fromkeys(m["forms"])),
                   "model_ids": sorted(set(m["model_ids"])), "evidence": _ev(m["evidence"]),
                   "decided_by": "discovery-proposal"}
            R["messages"].append(msg)
            by_program.setdefault(program, []).append(len(R["messages"]) - 1)
        for program, idx in by_program.items():
            cls = snake(self._unit(program).get("name") or program.rsplit(".", 1)[-1])
            mine = [R["messages"][i] for i in idx]
            self.ask(f"messages_{cls}", "condition", "resources.json", f"/messages/{idx[0]}",
                     f"The messages of {program} are the texts its action methods pass to a property a page prints, "
                     f"read without following the control flow, each attached to every operation the action method "
                     f"runs (or to its forms): keep, prune or re-attach each one, and give its condition.",
                     {"messages": [m["id"] for m in mine],
                      "operations": sorted({o for m in mine for o in m["operations"]}),
                      "forms": sorted({f for m in mine for f in m["forms"]})},
                     [program], [x for m in mine for x in m["evidence"]])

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
        self.page_state = {}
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
                             f"from (request.<name>, state.<name>, server.<routine id> or literal:<value>)?"
                             + (f" Proposed: {proposal}" + (" (a plain value the page could send)."
                                                            if proposal.startswith("request.") else ".")
                                if proposal else ""),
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
        self.form_pass(docs)
        if self.design is not None:
            discover.write_drafts(self.design, docs)
        return docs
