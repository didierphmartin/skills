"""Record classes and unit storage as views over bytes (an Area of the source language's runtime pack): every
item, whatever overlays it, reads and writes its own bytes through a Field of the runtime, so overlaid views,
group moves and the bytes of a file record are exact. Used when the model gives a byte layout and the skill has a
runtime pack for the source language; javagen's value classes otherwise. Same accessor names and Java types as
javagen, plus area(), toBytes(), fromBytes(byte[]) and copy()."""
import json

import core_layout as L
from javagen import _Scope, _cap, _const_name, _is_number, cond_texts, java_type, Unmapped
from javanames import java_class, java_ident

JAVA_INT = {"int", "long"}


def _jstr(v) -> str:
    return json.dumps(str(v), ensure_ascii=False)


def _literal(text: str):
    """('text', s) | ('number', s) | ('fill', byte) | ('all', s) | None, from an initial value's source text."""
    s = str(text).strip()
    u = s.upper()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        return "text", s[1:-1].replace(s[0] * 2, s[0])
    if u in ("SPACE", "SPACES"):
        return "fill", 0x20
    if u in ("ZERO", "ZEROS", "ZEROES"):
        return "zero", None
    if u in ("LOW-VALUE", "LOW-VALUES"):
        return "fill", 0x00
    if u in ("HIGH-VALUE", "HIGH-VALUES"):
        return "fill", 0xFF
    if u in ("QUOTE", "QUOTES"):
        return "fill", 0x22
    if u.startswith("X'") and s.endswith("'") and len(s) > 3:
        try:
            return "hex", bytes.fromhex(s[2:-1])
        except ValueError:
            return None
    if u.startswith("ALL ") and len(s) > 5 and s[4] in "'\"" and s[-1] == s[4]:
        return "all", s[5:-1]
    if _is_number(s):
        return "number", s
    return None


def _text_of(v) -> str:
    """A text condition value's characters: a quoted literal without its quotes, anything else as given."""
    s = str(v)
    t = s.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "'\"":
        return t[1:-1].replace(t[0] * 2, t[0])
    return s


def _value_bytes(value, length: int):
    """The bytes an item of `length` holds for a condition value (None when the value is not a known literal)."""
    lit = _literal(value)
    if lit is None:
        return None
    kind, v = lit
    if kind == "text":
        return v.encode("latin-1")[:length].ljust(length, b" ")
    if kind == "fill":
        return bytes([v]) * length
    if kind == "zero":
        return b"0" * length
    if kind == "all":
        p = v.encode("latin-1")
        return (p * (length // max(1, len(p)) + 1))[:length]
    if kind == "hex":
        return v[:length].ljust(length, b" ")
    return str(v).encode("latin-1")[:length].ljust(length, b" ")


class _Class:
    """One generated class body: a view over `area`."""

    def __init__(self, name, ctx, runtime, notes, var="area", scope=None, enclosing=()):
        self.name, self.ctx, self.runtime, self.notes, self.var = name, ctx, runtime, notes, var
        self.enclosing = set(enclosing) | {name}       # a nested class may not share an enclosing class's name
        self.scope = scope or _Scope(name)
        self.scope.used |= self.enclosing
        self.consts, self.body, self.nested, self.init, self.api = [], [], [], [], []

    def field_const(self, n, delta_expr=None):
        c = self.scope.take("F_" + _const_name(java_ident(n.name)))
        src = n.type.get("source_type") or ""
        self.consts.append(f"    private static final Field {c} = Field.of({_jstr(src)}, {n.offset}, {n.length});")
        return c

    def initial(self, n, target, value):
        lit = _literal(value)
        if lit is None:
            self.notes.append(f"initial {value!r} of {n.id}: not a literal this generator knows; set it by hand")
            return
        kind, v = lit
        if kind == "fill":
            self.init.append(f"        {target}.fill((byte) 0x{v:02X});")
        elif kind == "all":
            self.init.append(f"        {{ byte[] p = {_jstr(v)}.getBytes(java.nio.charset.StandardCharsets.ISO_8859_1);"
                             f" Area t = {target}; for (int i = 0; i < t.length(); i++) t.put(i, p[i % p.length]); }}")
        elif kind == "zero":
            self.init.append(f"        {target}.fill((byte) '0');" if n.kind != "elementary" or n.type.get("t") == "text"
                             else None)
        self.init = [x for x in self.init if x]
        return lit

    def elementary(self, n):
        base = self.var
        t = n.type
        k = t.get("t")
        ident = self.scope.take(java_ident(n.name))
        cap = _cap(ident)
        if not t.get("source_type") or n.length is None:
            self.raw(n, ident)
            return
        c = self.field_const(n)
        src = t.get("source_type")
        doc = f"    /** {n.name}: {src} (offset {n.offset}, {n.length} bytes) */"
        self.body.append(doc)
        const = _const_name(ident)
        if k == "decimal" and t.get("precision") is not None:
            self.body += [f"    public static final int {const}_PRECISION = {t['precision']};",
                          f"    public static final int {const}_SCALE = {t.get('scale') or 0};"]
            self.api += [f"static int {const}_PRECISION = {t['precision']}", f"static int {const}_SCALE = {t.get('scale') or 0}"]
        if k == "text" and t.get("length"):
            self.body.append(f"    public static final int {const}_LENGTH = {t['length']};")
            self.api.append(f"static int {const}_LENGTH = {t['length']}")
        if k == "decimal":
            jt = "BigDecimal"
            self.body += [f"    public BigDecimal get{cap}() {{ return {c}.number({base}); }}",
                          f"    public void set{cap}(BigDecimal v) {{ {c}.set({base}, v); }}"]
        elif k == "int":
            jt = "int" if (t.get("bits") or 32) <= 32 else "long"
            get = "intValue" if jt == "int" else "longValue"
            self.body += [f"    public {jt} get{cap}() {{ return {c}.{get}({base}); }}",
                          f"    public void set{cap}({jt} v) {{ {c}.set({base}, v); }}"]
        elif k == "text":
            jt = "String"
            self.body += [f"    public String get{cap}() {{ return {c}.text({base}); }}",
                          f"    public void set{cap}(String v) {{ {c}.set({base}, v); }}",
                          f"    /** MOVE of a number: digits, or the edited picture. */",
                          f"    public void set{cap}(BigDecimal v) {{ {c}.set({base}, v); }}"]
            self.api.append(f"void set{cap}(BigDecimal v)")
        else:
            self.consts.pop()
            self.body.pop()
            self.raw(n, ident)
            return
        self.body.append(f"    public String display{cap}() {{ return {c}.display({base}); }}")
        self.api += [f"{jt} get{cap}()", f"void set{cap}({jt} v)", f"String display{cap}()"]
        if n.source.get("initial") is not None:
            lit = self.initial(n, f"{c}.in({base})", n.source["initial"])
            if lit and lit[0] == "text":
                self.init.append(f"        {c}.set({base}, {_jstr(lit[1])});")
            elif lit and lit[0] == "number":
                self.init.append(f"        {c}.set({base}, new BigDecimal({_jstr(lit[1])}));")
            elif lit and lit[0] == "zero" and k != "text":
                self.init.append(f"        {c}.set({base}, BigDecimal.ZERO);")
        self.cond_const = c
        self.conditions(n, cap, k, jt)

    def conditions(self, n, cap, k, jt):
        for cnd in n.source.get("conditions") or []:
            vals = cond_texts(cnd.get("values") or [], quote=True)
            if vals is None:
                self.notes.append(f"condition {cnd['name']} on {n.id}: a value the model does not interpret (kind "
                                  f"other), a range or ALL X'..': write it by hand")
                continue
            if not vals:
                self.notes.append(f"condition {cnd['name']} on {n.id} has no values: not generated")
                continue
            plain = all((_literal(v) or ("?",))[0] in ("text", "number") for v in vals)
            if not plain and all(_value_bytes(v, n.length) is not None for v in vals):
                c = self.cond_const
                hexes = [_value_bytes(v, n.length).hex().upper() for v in vals]
                test = " || ".join(f"java.util.Arrays.equals({c}.in({self.var}).bytes(), "
                                   f"java.util.HexFormat.of().parseHex({_jstr(h)}))" for h in hexes)
                cid = _cap(self.scope.take(java_ident(cnd["name"])))
                self.body += [f"    /** condition {cnd['name']}: {', '.join(map(str, vals))} (compared as bytes) */",
                              f"    public boolean is{cid}() {{ return {test}; }}",
                              f"    public void set{cid}() {{ {c}.in({self.var}).bytes(java.util.HexFormat.of()"
                              f".parseHex({_jstr(hexes[0])})); }}"]
                self.api += [f"boolean is{cid}()", f"void set{cid}()"]
                continue
            if k == "text":
                ln = n.length
                vals = [_text_of(v) for v in vals]
                lits = [_jstr(str(v)[:ln].ljust(ln)) for v in vals]
                test = " || ".join(f"get{cap}().equals({x})" for x in lits)
                first = _jstr(vals[0])
            elif k in ("decimal", "int") and all(_is_number(v) for v in vals):
                test = " || ".join(f"new BigDecimal(String.valueOf(get{cap}())).compareTo(new BigDecimal({_jstr(v)})) == 0"
                                   for v in vals)
                first = (f"new BigDecimal({_jstr(vals[0])})" if k == "decimal" else f"({jt}) {vals[0]}")
            else:
                self.notes.append(f"condition {cnd['name']} on {n.id}: values {vals} are not plain literals of its "
                                  f"type (a range?): write it by hand")
                continue
            cid = _cap(self.scope.take(java_ident(cnd["name"])))
            self.body += [f"    /** condition {cnd['name']}: {', '.join(map(str, vals))} */",
                          f"    public boolean is{cid}() {{ return {test}; }}",
                          f"    public void set{cid}() {{ set{cap}({first}); }}"]
            self.api += [f"boolean is{cid}()", f"void set{cid}()"]

    def raw(self, n, ident):
        if n.length is None:
            if n.kind == "ref":
                cap = _cap(ident)
                self.body += [f"    /** {n.name}: a reference (no bytes in this storage) */",
                              f"    private Object {ident};",
                              f"    public Object get{cap}() {{ return {ident}; }}",
                              f"    public void set{cap}(Object v) {{ this.{ident} = v; }}"]
                self.api += [f"Object get{cap}()", f"void set{cap}(Object v)"]
                return
            self.notes.append(f"field {n.id}: no byte length in the model: not generated")
            return
        self.body += [f"    /** {n.name}: {n.type.get('source_type') or n.type.get('t')} — raw bytes (offset {n.offset}, "
                      f"{n.length} bytes) */",
                      f"    public Area {ident}Area() {{ return {self.var}.slice({n.offset}, {n.length}); }}"]
        self.api.append(f"Area {ident}Area()")

    def group(self, n, nested_static=True):
        cname = self.scope.take(java_class(n.name))
        sub = _Class(cname, self.ctx, self.runtime, self.notes, enclosing=self.enclosing)
        sub.members(n.children)
        if n.source.get("initial") is not None:
            sub.initial(n, "area", n.source["initial"])
        self.nested.append(sub.render(n.length, static=nested_static, view_only=True))
        self.api += [f"{cname}: {x}" for x in sub.api]
        return cname, sub

    def member(self, n):
        if n.kind == "elementary":
            self.elementary(n)
        elif n.kind == "group":
            cname, sub = self.group(n)
            ident = self.scope.take(java_ident(n.name))
            cap = _cap(ident)
            v = self.var
            self.body += [f"    /** {n.name} (offset {n.offset}, {n.length} bytes) */",
                          f"    public {cname} get{cap}() {{ return new {cname}({v}.slice({n.offset}, {n.length})); }}",
                          f"    public void set{cap}({cname} x) {{ {v}.slice({n.offset}, {n.length}).moveFrom(x.area()); }}"]
            self.api += [f"{cname} get{cap}()", f"void set{cap}({cname} v)"]
            if sub.init:
                self.init.append(f"        new {cname}({v}.slice({n.offset}, {n.length})).init();")
        elif n.kind == "array":
            self.array(n)
        elif n.kind == "named":
            self.named(n)
        else:
            self.raw(n, self.scope.take(java_ident(n.name)))

    def array(self, n):
        el, cnt = n.element, n.count
        ident = self.scope.take(java_ident(n.name))
        cap = _cap(ident)
        if el is None or el.length is None or not cnt:
            self.notes.append(f"field {n.id}: a table without a count or element length: not generated")
            return
        if n.type.get("count_from"):
            self.body.append(f"    // occurrences in use: {n.type['count_from']}")
        if el.kind == "group":
            cname, sub = self.group(el)
            self.body += [f"    /** {n.name}: {cnt} occurrences of {el.length} bytes; 0-based index. */",
                          f"    public {cname} get{cap}(int i) {{ return new {cname}({self.var}.slice({n.offset} + i * {el.length}, {el.length})); }}",
                          f"    public int {ident}Length() {{ return {cnt}; }}"]
            self.api += [f"{cname} get{cap}(int i)", f"int {ident}Length()"]
            if sub.init:
                self.init.append(f"        for (int i = 0; i < {cnt}; i++) get{cap}(i).init();")
            return
        t = el.type
        if not t.get("source_type"):
            self.notes.append(f"field {n.id}: a table of items with no source text: not generated")
            return
        el.offset = n.offset
        c = self.field_const(el)
        k = t.get("t")
        jt = "BigDecimal" if k == "decimal" else ("int" if (t.get("bits") or 32) <= 32 else "long") if k == "int" \
            else "String"
        get = {"BigDecimal": "number", "int": "intValue", "long": "longValue", "String": "text"}[jt]
        self.body += [f"    /** {n.name}: {cnt} occurrences of {el.length} bytes; 0-based index. */",
                      f"    public {jt} get{cap}(int i) {{ return {c}.at(i * {el.length}).{get}({self.var}); }}",
                      f"    public void set{cap}(int i, {jt} v) {{ {c}.at(i * {el.length}).set({self.var}, v); }}",
                      f"    public int {ident}Length() {{ return {cnt}; }}"]
        self.api += [f"{jt} get{cap}(int i)", f"void set{cap}(int i, {jt} v)", f"int {ident}Length()"]
        if el.source.get("initial") is not None or n.source.get("initial") is not None:
            lit = _literal(el.source.get("initial") or n.source.get("initial"))
            if lit and lit[0] in ("text", "number"):
                v = _jstr(lit[1]) if lit[0] == "text" else f"new BigDecimal({_jstr(lit[1])})"
                self.init.append(f"        for (int i = 0; i < {cnt}; i++) {c}.at(i * {el.length}).set({self.var}, {v});")
            elif lit and lit[0] == "fill":
                self.init.append(f"        {self.var}.slice({n.offset}, {n.length}).fill((byte) 0x{lit[1]:02X});")
            elif lit and lit[0] == "zero":
                self.init.append(f"        for (int i = 0; i < {cnt}; i++) {c}.at(i * {el.length}).set({self.var}, BigDecimal.ZERO);"
                                 if k != "text" else f"        {self.var}.slice({n.offset}, {n.length}).fill((byte) '0');")

    def named(self, n):
        try:
            jt = java_type(n.type, self.ctx)
        except Unmapped as e:
            self.notes.append(f"field {n.id}: {e}")
            return
        ident = self.scope.take(java_ident(n.name))
        cap = _cap(ident)
        if n.source.get("offset") is not None:
            v = self.var
            self.body += [f"    /** {n.name}: {n.type.get('source_type', '')} (offset {n.offset}) */",
                          f"    public {jt} get{cap}() {{ return new {jt}({v}.slice({n.offset}, {jt}.LENGTH)); }}",
                          f"    public void set{cap}({jt} x) {{ {v}.slice({n.offset}, {jt}.LENGTH).moveFrom(x.area()); }}"]
        else:
            self.body += [f"    /** {n.name}: {n.type.get('source_type', '')} */",
                          f"    private final {jt} {ident} = new {jt}();",
                          f"    public {jt} get{cap}() {{ return {ident}; }}",
                          f"    public void set{cap}({jt} v) {{ {ident}.area().moveFrom(v.area()); }}"]
        self.api += [f"{jt} get{cap}()", f"void set{cap}({jt} v)"]
        return ident

    def members(self, nodes):
        for n in nodes:
            self.member(n)

    def render(self, length, static=False, view_only=False, top_init=True):
        name = self.name
        head = [f"public {'static ' if static else ''}class {name} {{"]
        if length is not None:
            head.append(f"    public static final int LENGTH = {length};")
        head += self.consts
        ctor = [f"    private final Area area;", ""]
        if length is not None:
            ctor += [f"    /** New storage: X'00' bytes, then the initial values. */",
                     f"    public {name}() {{ this(Area.of(LENGTH)); init(); }}"]
        ctor += [f"    /** A view over existing bytes. */",
                 f"    public {name}(Area area) {{ this.area = area; }}",
                 f"    public Area area() {{ return area; }}",
                 f"    public byte[] toBytes() {{ return area.bytes(); }}",
                 f"    public void fromBytes(byte[] b) {{ area.bytes(java.util.Arrays.copyOf(b, area.length())); }}",
                 f"    /** A copy with its own bytes. */",
                 f"    public {name} copy() {{ return new {name}(Area.wrap(area.bytes())); }}",
                 f"    /** The initial values (VALUE clauses as the model states them). */",
                 f"    void init() {{"] + self.init + ["    }", ""]
        self.api += ([f"{name}()"] if length is not None else []) + [f"{name}(Area area)", "Area area()", "byte[] toBytes()",
                     "void fromBytes(byte[] b)", f"{name} copy()"]
        out = head + [""] + ctor + self.body + [""] + ["\n".join("    " + x if x else x for x in s.splitlines())
                                                       for s in self.nested] + ["}"]
        return "\n".join(out)


def record_class(name, t, pkg, header, ctx, runtime):
    """A record type as a byte view. Returns (source, api, notes)."""
    notes = []
    c = _Class(name, ctx, runtime, notes)
    nodes = [L.node(f) for f in t.get("fields") or []]
    c.members(nodes)
    length = t.get("length") or L._extent(nodes)
    code = c.render(length)
    return _file(pkg, header, runtime, code), c.api, notes


def storage_class(name, fields, pkg, header, ctx, runtime):
    """A unit's storage: one Area per top-level item; the items that overlay it are views over the same bytes."""
    notes = []
    scope = _Scope(name)
    slots, consts, body, nested, init, api = [], [], [], [], [], []
    for s in L.storage(fields):
        var = None
        if s.length is not None and s.base.kind not in ("named", "ref"):
            var = scope.take(java_ident(s.base.name) + "Bytes")
            slots.append(f"    private final Area {var} = Area.of({s.length});")
        for n in [s.base] + s.overlays:
            c = _Class(name, ctx, runtime, notes, var=var or "area", scope=scope)
            if n is s.base and n.kind == "named":
                ident = c.named(n)
                var = f"{ident}.area()" if ident else None
            elif var is None:
                c.raw(n, scope.take(java_ident(n.name)))
            else:
                c.member(n)
            if n is not s.base and n.kind == "group":
                body.append(f"    // {n.name} shares the bytes of {s.base.name}")
            consts += c.consts
            body += c.body
            nested += c.nested
            api += c.api
            if n is s.base:
                init += c.init
    code = "\n".join([f"public class {name} {{"] + consts + [""] + slots + [""] +
                     ["    /** New storage: X'00' bytes, then the initial values. */", f"    public {name}() {{"] + init +
                     ["    }", ""] + body + [""] +
                     ["\n".join("    " + x if x else x for x in s.splitlines()) for s in nested] + ["}"])
    api.append(f"{name}()")
    return _file(pkg, header, runtime, code), api, notes


def _file(pkg, header, runtime, code):
    imports = ["java.math.BigDecimal", f"{runtime}.Area", f"{runtime}.Field"]
    return f"{header}\npackage {pkg};\n\n" + "\n".join(f"import {i};" for i in imports) + f"\n\n{code}\n"
