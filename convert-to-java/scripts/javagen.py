"""Deterministic Java generation: type expressions, record classes, blocker stubs, unit skeletons.

Works only on the model's shared vocabulary (type `t`, behavior, field attributes). Paths returned are relative to
src/main/java, or prefixed "test:" for src/test/java.
"""
import json
from pathlib import Path
import re
from decimal import Decimal, InvalidOperation

from core_common import members_mode  # noqa: F401  (used by skeleton)
from javanames import JAVA_KEYWORDS, java_class, java_ident, unit_package


class Unmapped(Exception):
    pass


BOX = {"int": "Integer", "long": "Long", "boolean": "Boolean", "double": "Double", "float": "Float",
       "char": "Character", "byte": "Byte", "short": "Short"}

IMPORTS = ["java.math.BigDecimal", "java.time.*", "java.util.*", "java.util.function.*"]


class TypeCtx:
    """Maps model ids to Java names for one conversion."""

    def __init__(self, base: str, model):
        self.base = base
        self.model = model
        self.names, self.blockers = {}, {}
        taken = set()

        def unique(fq):
            n, k = fq, 2
            while n in taken:
                n, k = f"{fq}{k}", k + 1
            taken.add(n)
            return n
        for tid in sorted(model.types):
            self.names[tid] = unique(f"{base}.types.{java_class(model.types[tid]['name'])}")
        for uid in sorted(model.units):
            u = model.units[uid]
            self.names[uid] = unique(f"{unit_package(base, u)}.{java_class(u['name'])}")
        for bid in sorted(model.blockers()):
            self.blockers[bid] = unique(f"{base}.blockers.{java_class(bid.split(':', 1)[-1])}")

    def fqn(self, ident: str) -> str:
        if ident in self.names:
            return self.names[ident]
        if ident in self.blockers:
            return self.blockers[ident]
        if ident.startswith("library:"):
            return ident.split(":", 1)[1]
        raise Unmapped(f"no Java name for {ident}")

    def blocker_fqn(self, ident: str) -> str:
        return self.blockers[ident]


def java_type(t: dict, ctx: TypeCtx, boxed: bool = False) -> str:
    k = t.get("t")
    if k == "int":
        j = "int" if t.get("bits", 32) <= 32 else "long"
    elif k == "decimal":
        j = "BigDecimal"
    elif k == "float":
        j = "float" if t.get("bits", 64) <= 32 else "double"
    elif k == "bool":
        j = "boolean"
    elif k == "char":
        j = "char"
    elif k == "text":
        j = "String"
    elif k == "date":
        j = "LocalDate"
    elif k == "time":
        j = "LocalTime"
    elif k == "timestamp":
        j = "LocalDateTime"
    elif k == "named":
        j = ctx.fqn(t["ref"])
        if t.get("args"):
            j += "<" + ", ".join(java_type(a, ctx, True) for a in t["args"]) + ">"
    elif k == "array":
        j = java_type(t["of"], ctx) + "[]"
    elif k == "collection":
        kind = t.get("kind", "list")
        of = java_type(t["of"], ctx, True)
        if kind == "map":
            j = f"Map<{java_type(t['key'], ctx, True)}, {of}>"
        else:
            j = f"{'Set' if kind == 'set' else 'List'}<{of}>"
    elif k == "ref":
        j = java_type(t["to"], ctx, boxed)
    elif k == "function":
        j = _function_type(t, ctx)
    elif k == "param":
        j = t["name"]
    elif k == "void":
        j = "void"
    elif k == "record":
        raise Unmapped("an inline record needs a class name (record_class)")
    else:
        raise Unmapped(f"type {k!r} ({t.get('source_type', '')}) has no Java mapping: {t.get('reason', '')}".strip())
    return BOX.get(j, j) if boxed else j


def _function_type(t, ctx):
    params = [java_type(p, ctx, True) for p in t.get("params", [])]
    ret = t.get("returns", {"t": "void"})
    if ret.get("t") == "void":
        if len(params) == 0:
            return "Runnable"
        if len(params) == 1:
            return f"Consumer<{params[0]}>"
        if len(params) == 2:
            return f"BiConsumer<{params[0]}, {params[1]}>"
    elif ret.get("t") == "bool" and len(params) == 1:
        return f"Predicate<{params[0]}>"
    else:
        r = java_type(ret, ctx, True)
        if len(params) == 0:
            return f"Supplier<{r}>"
        if len(params) == 1:
            return f"Function<{params[0]}, {r}>"
        if len(params) == 2:
            return f"BiFunction<{params[0]}, {params[1]}, {r}>"
    raise Unmapped(f"function type with {len(params)} parameters has no java.util.function mapping")


# --------------------------------------------------------------------------- record classes


def _const(name):
    return java_ident(name)


def _upper(name):
    import re
    return re.sub(r"[^A-Za-z0-9]+", "_", name).upper().strip("_")


def _cap(s):
    return s[:1].upper() + s[1:]


def _default(t, jtype):
    k = t.get("t")
    if k == "decimal":
        return f"BigDecimal.ZERO.setScale({t['scale']})" if t.get("scale") is not None else "BigDecimal.ZERO"
    if k == "text":
        n = t.get("length") if t.get("fixed") else None
        return f"FixedText.spaces({n})" if n else '""'
    if k == "int":
        return "0" if jtype == "int" else "0L"
    if k == "float":
        return "0.0f" if jtype == "float" else "0.0"
    if k == "bool":
        return "false"
    if k == "char":
        return "' '"
    return "null"


def _is_digit_overlay_part(t):
    if t.get("t") == "text" and t.get("fixed"):
        return True
    return t.get("t") == "decimal" and t.get("storage") in ("zoned", "text") and not t.get("signed") \
        and (t.get("scale") or 0) == 0


class _Scope:
    """Names already used in one Java class body: fields, methods, nested classes, constants."""

    def __init__(self, class_name):
        self.used = {class_name}

    def take(self, name):
        n, k = name, 2
        while n in self.used or n.lower() in JAVA_KEYWORDS_LOWER:
            n, k = f"{name}{k}", k + 1
        self.used.add(n)
        return n


JAVA_KEYWORDS_LOWER = {"class", "enum", "record"}


def _jstr(v):
    """A Java string literal."""
    return json.dumps(str(v), ensure_ascii=False)


_FIG_WORDS = {"SPACE", "SPACES", "ZERO", "ZEROS", "ZEROES", "LOW-VALUE", "LOW-VALUES", "HIGH-VALUE", "HIGH-VALUES",
              "QUOTE", "QUOTES", "NULL", "NULLS"}


def needs_bytes(v) -> bool:
    """A condition value that is bytes of the item, not text: a 0.7 value of kind figurative, all, hex or other, or a
    0.6 string the byte generator reads as a fill (a figurative word, X'..', ALL '..'). The value-class generator
    has no bytes, so such a value is a note there."""
    if isinstance(v, dict):
        return v.get("kind") in ("figurative", "all", "hex", "other")
    t = str(v).strip()
    return t.upper() in _FIG_WORDS or bool(re.match(r"^(?:[XxNnGgZz]|ALL\s+)['\"]", t))


def cond_texts(vals, quote: bool):
    """The condition values as the generators read them (the 0.6 string forms), or None when one cannot be: a 0.7
    value of kind other (not interpreted: refused), a range (thru) or ALL X'..'. A 0.6 string passes as it is. A 0.7
    literal is its text, quoted (quote=True: the byte generator, which reads quotes) when its text would otherwise
    read as another form (a figurative word, a number, X'..', ALL, edge spaces)."""
    out = []
    for v in vals or []:
        if not isinstance(v, dict):
            out.append(v)
            continue
        kind, text = v.get("kind"), str(v.get("text", ""))
        if kind not in ("literal", "figurative", "all", "hex", "number") or v.get("thru") is not None \
                or (kind == "all" and v.get("of") == "hex"):
            return None
        if kind == "literal":
            t = text.strip().upper()
            odd = (text != text.strip() or t in _FIG_WORDS or _is_number(text) or t.startswith(("X'", 'X"', "ALL "))
                   or text[:1] in ("'", '"'))
            out.append("'" + text.replace("'", "''") + "'" if quote and odd else text)
        elif kind == "hex":
            out.append(f"X'{text}'")
        elif kind == "all":
            out.append("ALL '" + text.replace("'", "''") + "'")
        else:
            out.append(text)
    return out


def _is_number(v):
    try:
        Decimal(str(v))
        return True
    except InvalidOperation:
        return False


def _const_name(ident):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", ident).upper()


class _Gen:
    def __init__(self, ctx):
        self.ctx = ctx
        self.notes = []

    def _array(self, f, t, ident, scope, indent, nested, api):
        """(element type, dims, allocation, init loop lines, copy lines) for a possibly nested array."""
        dims, el = [], t
        while el.get("t") == "array":
            n = el.get("count") or el.get("max")
            if not n:
                raise Unmapped(f"array {f.get('id')} has no count or max")
            dims.append(n)
            el = el["of"]
        if el.get("t") == "record":
            ename = scope.take(java_class(f["name"]))
            sub = []
            nested.append(self.cls(ename, el["fields"], indent + 1, True, sub))
            api += [f"{ename}: {x}" for x in sub]
            init, ecopy = f"new {ename}()", "{e}.copy()"
        else:
            ename = java_type(el, self.ctx)
            init = _default(el, ename)
            ecopy = "{e}.copy()" if el.get("t") == "named" and el.get("by") == "value" else "{e}"
            if el.get("t") == "named" and el.get("by") == "value":
                init = f"new {ename}()"
        idx = [f"i{n}" for n in range(len(dims))]
        sub = "".join(f"[{i}]" for i in idx)
        loops = "".join(f"for (int {i} = 0; {i} < {d}; {i}++) " for i, d in zip(idx, dims))
        alloc = f"new {ename}" + "".join(f"[{d}]" for d in dims)
        primitive = ename in BOX
        init_line = None if primitive else f"{{ {loops}{ident}{sub} = {init}; }}"
        copy_line = f"{loops}c.{ident}{sub} = " + ecopy.format(e=f"this.{ident}{sub}") + ";"
        return ename, dims, alloc, init_line, copy_line

    def cls(self, name, fields, indent, static, api):
        pad = "    " * indent
        p2 = pad + "    "
        scope = _Scope(name)
        body, copies, nested = [], [], []
        by_id = {f.get("id"): f for f in fields if f.get("id")}
        idents, by_ident = {}, {}
        for n, f in enumerate(fields):
            if not f.get("overlays"):
                idents[n] = scope.take(java_ident(f["name"]))
                by_ident.setdefault(f.get("id"), idents[n])
        for n, f in enumerate(fields):
            t = f["type"]
            k = t.get("t")
            layout = ""
            if f.get("offset") is not None and f.get("length") is not None:
                layout = f"  // layout: offset {f['offset']} length {f['length']}"
            elif f.get("length") is not None:
                layout = f"  // layout: length {f['length']}"
            ev = ", ".join(f.get("evidence", []))
            src = t.get("source_type", "")
            doc = f"{p2}/** {f['name']}{': ' + src if src else ''}{' (' + ev + ')' if ev else ''} */"
            if f.get("overlays"):
                base = by_id.get(f["overlays"])
                self.overlay(f, base, by_ident.get(f["overlays"]), body, api, scope)
                continue
            ident = idents[n]
            cap = _cap(ident)
            if k == "record":
                cname = scope.take(java_class(f["name"]))
                sub = []
                nested.append(self.cls(cname, t["fields"], indent + 1, True, sub))
                api += [f"{cname}: {x}" for x in sub]
                body += [doc, f"{p2}private {cname} {ident} = new {cname}();{layout}",
                         f"{p2}public {cname} get{cap}() {{ return {ident}; }}",
                         f"{p2}public void set{cap}({cname} v) {{ this.{ident} = v.copy(); }}"]
                api += [f"{cname} get{cap}()", f"void set{cap}({cname} v)"]
                copies.append(f"{p2}    c.{ident} = this.{ident}.copy();")
                continue
            if k == "array":
                try:
                    ename, dims, alloc, init_line, copy_line = self._array(f, t, ident, scope, indent, nested, api)
                except Unmapped as e:
                    self.notes.append(f"field {f.get('id')}: {e}")
                    continue
                brackets = "[]" * len(dims)
                inner = "[]" * (len(dims) - 1)
                body += [doc, f"{p2}private {ename}{brackets} {ident} = {alloc};{layout}"]
                if init_line:
                    body.append(f"{p2}{init_line}")
                if t.get("count_from"):
                    body.append(f"{p2}// occurrences in use: {t['count_from']}")
                body += [f"{p2}/** 0-based index. */",
                         f"{p2}public {ename}{inner} get{cap}(int i) {{ return {ident}[i]; }}",
                         f"{p2}public void set{cap}(int i, {ename}{inner} v) {{ {ident}[i] = v; }}",
                         f"{p2}public int {ident}Length() {{ return {dims[0]}; }}"]
                api += [f"{ename}{inner} get{cap}(int i)", f"void set{cap}(int i, {ename}{inner} v)",
                        f"int {ident}Length()"]
                copies.append(f"{p2}    {copy_line}")
                continue
            try:
                jt = java_type(t, self.ctx)
            except Unmapped as e:
                self.notes.append(f"field {f.get('id')}: {e}")
                continue
            body.append(doc)
            const = _const_name(ident)
            if k == "decimal" and t.get("precision") is not None:
                body += [f"{p2}public static final int {const}_PRECISION = {t['precision']};",
                         f"{p2}public static final int {const}_SCALE = {t.get('scale') or 0};"]
            if k == "text" and t.get("fixed") and t.get("length"):
                body.append(f"{p2}public static final int {const}_LENGTH = {t['length']};")
            if k == "named":
                init = f"new {jt}()" if t.get("by") == "value" else "null"
            else:
                init = _default(t, jt)
            if f.get("initial"):
                body.append(f"{p2}// initial (source text): {f['initial']}")
            body.append(f"{p2}private {jt} {ident} = {init};{layout}")
            body.append(f"{p2}public {jt} get{cap}() {{ return {ident}; }}")
            if k == "text" and t.get("fixed") and t.get("length"):
                padding = (f.get("behavior") or {}).get("padding", "space-right")
                setter = f"this.{ident} = FixedText.fit(v, {t['length']}, {_jstr(padding)});"
            elif k == "named" and t.get("by") == "value":
                setter = f"this.{ident} = v.copy();"
            else:
                setter = f"this.{ident} = v;"
            body.append(f"{p2}public void set{cap}({jt} v) {{ {setter} }}")
            api += [f"{jt} get{cap}()", f"void set{cap}({jt} v)"]
            for c in f.get("conditions", []):
                if any(needs_bytes(v) for v in c.get("values", [])):
                    self.notes.append(f"condition {c['name']} on {f.get('id')}: a figurative constant, ALL, X'..' or "
                                      f"a value the model does not interpret needs the item's bytes: write it by hand")
                    continue
                vals = cond_texts(c.get("values", []), quote=False)
                if vals is None:
                    self.notes.append(f"condition {c['name']} on {f.get('id')}: a value the model does not interpret "
                                      f"(kind other), a range or ALL X'..': write it by hand")
                    continue
                if not vals:
                    self.notes.append(f"condition {c['name']} on {f.get('id')} has no values: not generated")
                    continue
                if k == "text":
                    ln = t.get("length")
                    lits = [f"FixedText.fit({_jstr(v)}, {ln}, \"space-right\")" if t.get("fixed") and ln
                            else _jstr(v) for v in vals]
                    test = " || ".join(f"{ident}.equals({x})" for x in lits)
                    first = _jstr(vals[0])
                elif k == "decimal" and all(_is_number(v) for v in vals):
                    test = " || ".join(f"{ident}.compareTo(new BigDecimal({_jstr(v)})) == 0" for v in vals)
                    first = f"new BigDecimal({_jstr(vals[0])})"
                elif k in ("int", "float") and all(_is_number(v) for v in vals):
                    test = " || ".join(f"{ident} == {v}" for v in vals)
                    first = f"({jt}) {vals[0]}"
                elif k == "char" and all(len(str(v)) == 1 for v in vals):
                    q = [json.dumps(str(v))[1:-1].replace("'", "\\'") for v in vals]
                    test = " || ".join(f"{ident} == '{v}'" for v in q)
                    first = f"'{q[0]}'"
                elif k == "bool" and all(str(v).lower() in ("true", "false") for v in vals):
                    test = " || ".join(f"{ident} == {str(v).lower()}" for v in vals)
                    first = str(vals[0]).lower()
                else:
                    self.notes.append(f"condition {c['name']} on {f.get('id')}: values {vals} are not plain "
                                      f"literals of its type (a range?): write it by hand")
                    continue
                cid = _cap(scope.take(java_ident(c["name"])))
                body += [f"{p2}/** condition {c['name']}: {', '.join(map(str, vals))} */",
                         f"{p2}public boolean is{cid}() {{ return {test}; }}",
                         f"{p2}public void set{cid}() {{ set{cap}({first}); }}"]
                api += [f"boolean is{cid}()", f"void set{cid}()"]
            copies.append(f"{p2}    c.{ident} = " + (f"this.{ident} == null ? null : this.{ident}.copy();"
                                                    if k == "named" and t.get("by") == "value"
                                                    else f"this.{ident};"))
        head = f"{pad}public {'static ' if static else ''}class {name} {{"
        copy = [f"{p2}/** A deep copy: records are values. */", f"{p2}public {name} copy() {{",
                f"{p2}    {name} c = new {name}();"] + copies + [f"{p2}    return c;", f"{p2}}}"]
        api.append(f"{name} copy()")
        return "\n".join([head] + body + [""] + copy + [""] + nested + [f"{pad}}}"])

    def overlay(self, f, base, b, body, api, scope):
        t = f["type"]
        parts = t.get("fields", []) if t.get("t") == "record" else []
        ok = base is not None and b and _is_digit_overlay_part(base["type"]) and base.get("offset") is not None \
            and base.get("length") and parts and all(
                _is_digit_overlay_part(p["type"]) and p.get("offset") is not None and p.get("length")
                for p in parts)
        if not ok:
            self.notes.append(f"overlay {f.get('id')} over {f.get('overlays')}: only digit or fixed-text views are "
                              f"generated; write it by hand")
            return
        bt = base["type"]
        n = base["length"]
        if bt["t"] == "text":
            digits = f"{b}"
            store = f"set{_cap(b)}(s)"
        else:
            digits = f'String.format("%0{n}d", {b}.unscaledValue().abs())'
            store = f"set{_cap(b)}(new BigDecimal(s))"
        p2 = "    "
        body.append(f"{p2}// {f['name']} overlays {base['name']}: the views below read and write its characters")
        for p in parts:
            pi = _cap(scope.take(java_ident(p["name"])))
            a = p["offset"] - base["offset"]
            z = a + p["length"]
            if p["type"]["t"] == "text":
                jt, get, put = "String", f"{digits}.substring({a}, {z})", f"FixedText.fit(v, {p['length']}, \"space-right\")"
            else:
                jt = "BigDecimal"
                get = f"new BigDecimal({digits}.substring({a}, {z}))"
                put = f'String.format("%0{p["length"]}d", v.toBigInteger().abs())'
                put = f"{put}.substring(Math.max(0, {put}.length() - {p['length']}))"
            body += [f"{p2}public {jt} get{pi}() {{ return {get}; }}",
                     f"{p2}public void set{pi}({jt} v) {{",
                     f"{p2}    String d = {digits};",
                     f"{p2}    String s = d.substring(0, {a}) + {put} + d.substring({z});",
                     f"{p2}    {store};",
                     f"{p2}}}"]
            api += [f"{jt} get{pi}()", f"void set{pi}({jt} v)"]


def _file(pkg, header, extra_imports, code):
    imports = "\n".join(f"import {i};" for i in IMPORTS + extra_imports)
    return f"{header}\npackage {pkg};\n\n{imports}\n\n{code}\n"


def record_class(name, fields, pkg, header, ctx):
    """A class for a record layout. Returns (source, api, notes)."""
    g = _Gen(ctx)
    api = []
    code = g.cls(name, fields, 0, False, api)
    return _file(pkg, header, [f"{ctx.base}.support.*"], code), api, g.notes


# --------------------------------------------------------------------------- blockers


def blocker_signature(model, blocker_id):
    """The blocker's signature: blockers[].signature when the model has it, else a caller's context.callees."""
    b = model.blockers().get(blocker_id, {})
    if b.get("signature"):
        return b["signature"]
    for it in model.items.values():
        for c in it.get("context", {}).get("callees", []):
            if c.get("id") == blocker_id and c.get("signature"):
                return c["signature"]
    return None


def _params(sig, ctx, notes):
    out = []
    for p in sig.get("params", []):
        try:
            jt = java_type(p["type"], ctx)
        except Unmapped as e:
            notes.append(f"parameter {p['name']}: {e}; typed Object")
            jt = "Object"
        if p.get("direction") in ("out", "inout"):
            jt = f"Ref<{BOX.get(jt, jt)}>"
        out.append(f"{jt} {java_ident(p['name'])}")
    return out


def provided_args(model, blocker_id, ctx):
    """Arguments for the runtime's hand-written implementation of a blocker (`Provided.<NAME>`): each parameter's
    bytes. None when the runtime has none for it, or a parameter is not a generated record over bytes."""
    import core_common
    name = blocker_id.split(":", 1)[-1]
    if name not in core_common.runtime_platform_at(RUNTIMES, model.model.get("languages")).get("provided", set()):
        return None
    sig = blocker_signature(model, blocker_id)
    if sig is None or (sig.get("returns") or {"t": "void"}).get("t") != "void":
        return None
    args = []
    for p in sig.get("params", []):
        t = p.get("type") or {}
        ref = t.get("t") == "ref"
        inner = t.get("to") if ref else t
        if (inner or {}).get("t") != "named" or (inner.get("ref") not in model.types):
            return None
        n = java_ident(p["name"])
        args.append(f"{n}.get().area()" if ref or p.get("direction") in ("inout", "out") else f"{n}.area()")
    return args


def blocker_files(model, blocker_id, ctx, header):
    b = model.blockers()[blocker_id]
    fq = ctx.blocker_fqn(blocker_id)
    pkg, name = fq.rsplit(".", 1)
    notes = []
    sig = blocker_signature(model, blocker_id)
    if sig is None:
        notes.append("no signature in the model; call() takes no arguments")
        sig = {"params": [], "returns": {"t": "void"}}
    try:
        ret = java_type(sig.get("returns", {"t": "void"}), ctx)
    except Unmapped as e:
        notes.append(f"return: {e}; typed Object")
        ret = "Object"
    params = ", ".join(_params(sig, ctx, notes))
    ev = ", ".join(b.get("evidence", []))
    reason = b.get("reason", "")
    method = f"{ret} call({params})"
    path = pkg.replace(".", "/")
    sup = [f"{ctx.base}.support.*"]
    iface = (f"/** Blocker {blocker_id}: {reason}. Its source was not converted; callers use this interface. */\n"
             f"public interface {name} {{\n    {method};\n}}")
    stub = (f"/** Stub for blocker {blocker_id} ({ev}): fails loudly until the unit is converted. */\n"
            f"@org.springframework.stereotype.Component\n"
            f"public class {name}Stub implements {name} {{\n"
            f"    @Override public {method} {{\n"
            f"        throw new BlockerException(\"{blocker_id}\", \"{ev}\");\n    }}\n}}")
    names = [java_ident(p["name"]) for p in sig.get("params", [])]
    rec_args = ", ".join(f"(Object) {n}" for n in names) if names else ""
    ret_stmt = "" if ret == "void" else f"\n        return {'null' if ret == 'Object' else _default(sig['returns'], ret)};"
    fake = (f"/** Test double for blocker {blocker_id}: records each call's arguments. */\n"
            f"public class Recording{name} implements {name} {{\n"
            f"    public final List<List<Object>> calls = new ArrayList<>();\n"
            f"    @Override public {method} {{\n"
            f"        calls.add(Arrays.asList({rec_args}));{ret_stmt}\n    }}\n}}")
    files = {f"{path}/{name}.java": _file(pkg, header, sup, iface),
             f"{path}/{name}Stub.java": _file(pkg, header, sup, stub),
             f"test:{path}/Recording{name}.java": _file(pkg, header, sup, fake)}
    args = provided_args(model, blocker_id, ctx)
    if args is not None:
        lang = model.model.get("languages")[0]
        routine = blocker_id.split(":", 1)[-1]
        prov = (f"/** {blocker_id}, provided: the runtime's hand-written implementation (its source is not in the "
                f"application), wired in place of the stub. */\n"
                f"@org.springframework.context.annotation.Primary\n@org.springframework.stereotype.Component\n"
                f"public class {name}Provided implements {name} {{\n"
                f"    @Override public {method} {{\n"
                f"        {ctx.base}.runtime.{lang}.Provided.{routine}({', '.join(args)});\n    }}\n}}")
        files[f"{path}/{name}Provided.java"] = _file(pkg, header, sup, prov)
    return files, [method], [f"blocker {blocker_id}: {n}" for n in notes]


# --------------------------------------------------------------------------- skeletons


RUNTIMES = Path(__file__).resolve().parent.parent / "runtimes"


def runtime_stores(model) -> set:
    """The kinds of store the runtime packs of the model's languages handle themselves (no collaborator) in a batch
    run (online programs reach their stores through collaborators)."""
    import core_common
    return core_common.runtime_platform_at(RUNTIMES, model.model.get("languages"))["stores"]


def skeleton(model, unit, ctx, bindings=None):
    """What the script owns for a unit assembled from parts: class header, storage class, collaborators.
    None for a unit written whole by one item."""
    if not members_mode(model, unit):
        return None
    bindings = bindings or {}
    fq = ctx.fqn(unit["id"])
    name = fq.rsplit(".", 1)[1]
    collab, seen, keys, notes = [], {"ws"}, set(), []

    def add(cname, jtype, **kw):
        key = next(iter(kw.items()))          # what it is: store, blocker, unit or transactions
        if key in keys:
            return
        keys.add(key)
        n, k = cname, 2
        while n in seen:
            n, k = f"{cname}{k}", k + 1
        seen.add(n)
        collab.append({"name": n, "type": jtype, **kw})

    handled = runtime_stores(model) if unit.get("id") in model.batch_units() else set()
    for s in unit.get("stores", []):
        sid = s["store"]
        if sid.split(":", 1)[0] in handled:
            continue        # the runtime's file API: the program declares it from the source
        if sid.split(":", 1)[0] == "table":
            add("jdbc", "org.springframework.jdbc.core.JdbcTemplate", store=sid)
            continue
        bnd = bindings.get(sid)
        jt = f"KeyedStore<{bnd['key']}, {ctx.fqn(bnd['record'])}>" if bnd else "KeyedStore<?, ?>"
        add(java_ident(sid.split(":", 1)[-1]), jt, store=sid)
    blockers = model.blockers()
    for r in unit.get("routines", []):
        for c in r.get("calls", []):
            tgt = c.get("target")
            if tgt in blockers:
                add(java_ident(tgt.split(":", 1)[-1]), ctx.blocker_fqn(tgt), blocker=tgt)
            elif tgt and "#" not in tgt and tgt in model.units and tgt != unit["id"]:
                add(java_ident(model.units[tgt]["name"]), ctx.fqn(tgt), unit=tgt)
            elif tgt and "#" in tgt and tgt.split("#")[0] != unit["id"] and tgt.split("#")[0] in model.units:
                callee = tgt.split("#")[0]
                add(java_ident(model.units[callee]["name"]), ctx.fqn(callee), unit=callee)
        if r.get("transactions"):
            add("commit", "Commit", transactions=True)
    ti = unit.get("type_info") or {}
    decl = None
    if unit.get("kind") == "type":
        cat = ti.get("category", "class")
        ext = [ctx.fqn(x) for x in ti.get("extends", [])]
        imp = [ctx.fqn(x) for x in ti.get("implements", [])]
        gen = f"<{', '.join(ti['type_params'])}>" if ti.get("type_params") else ""
        if cat == "interface":
            header = f"public interface {name}{gen}" + (f" extends {', '.join(ext)}" if ext else "")
        else:
            if cat not in ("class", "struct", "union"):
                notes.append(f"a {cat} cannot be assembled from parts: it is written as a class; report it")
            if len(ext) > 1:
                notes.append(f"several bases ({', '.join(ext)}): Java extends only {ext[0]}; make the others "
                             f"interfaces or fields, and report it")
            mods = ("abstract " if ti.get("abstract") else "") + ("final " if ti.get("final") else "")
            header = (f"public {mods}class {name}{gen}" + (f" extends {ext[0]}" if ext else "")
                      + (f" implements {', '.join(imp)}" if imp else ""))
        decl = {"category": cat, "extends": ext, "implements": imp, "header": header}
    module = unit.get("kind") == "module"
    storage = module and bool(unit.get("fields"))
    if decl and decl["category"] == "interface":
        collab = []
        ctor = None
    else:
        ctor = f"public {name}(" + ", ".join(f"{c['type']} {c['name']}" for c in collab) + ")"
    if any(c["type"] == "KeyedStore<?, ?>" for c in collab):
        notes.append("a KeyedStore<?, ?> collaborator gets its real type from your `bindings`; write tests with "
                     "the bound types")
    return {"class_fqn": fq, "storage_fqn": fq + "Storage" if storage else None,
            "storage_field": "ws" if storage else None,
            "storage_access": "package-private field `ws`, and `public <Storage> storage()`" if storage else None,
            "constructor": ctor, "one_instance_per_run": module, "notes": notes,
            "collaborators": collab, "declaration": decl}
