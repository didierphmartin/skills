"""Deterministic Python generation: names, type annotations, record classes, blocker stubs, unit skeletons.

Works only on the model's shared vocabulary (type `t`, behavior, field attributes). Every generated module starts
with `from __future__ import annotations`, so annotations are never evaluated (forward references are free).
Paths returned are relative to src/.
"""
import json
from pathlib import Path
import keyword
import re
from decimal import Decimal, InvalidOperation
from typing import NamedTuple

from core_common import members_mode, words

RESERVED = set(keyword.kwlist) | set(keyword.softkwlist) | {"self", "copy", "cls"}


class Unmapped(Exception):
    pass


# --------------------------------------------------------------------------- names


def py_ident(name: str) -> str:
    s = "_".join(words(name))
    if s[0].isdigit():
        s = "p" + s
    if s in RESERVED:
        s += "_"
    return s


def py_class(name: str) -> str:
    s = "".join(x[:1].upper() + x[1:] for x in words(name))
    if s[0].isdigit():
        s = "P" + s
    return s


def default_package(index_id: str) -> str:
    return "converted_" + re.sub(r"[^a-z0-9]+", "_", index_id.lower()).strip("_")


def check_package(name: str):
    """Why a --package is not a Python package name (one identifier: the folder under src/), or None."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in RESERVED:
        return f"--package {name} is not a Python package name (one identifier, not a keyword, no digit first)"
    return None


def _segments(name: str):
    out = []
    for seg in name.split("."):
        seg = re.sub(r"[^a-z0-9_]+", "_", seg.lower()).strip("_") or "x"
        if seg[0].isdigit() or seg in RESERVED:
            seg = "p" + seg
        out.append(seg)
    return out


def unit_module(base: str, unit: dict) -> str:
    mod = unit.get("module")
    pkg = ".".join([base] + _segments(mod.split(":", 1)[-1])) if mod else base + ".app"
    return f"{pkg}.{py_ident(unit['name'])}"


class TypeCtx:
    """Maps model ids to `module.Class` names for one conversion."""

    def __init__(self, base: str, model):
        self.base = base
        self.model = model
        self.names, self.blockers = {}, {}
        taken = set()

        def unique(module, cls):
            m, c, k = module, cls, 2
            while f"{m}.{c}" in taken or m in {x.rsplit(".", 1)[0] for x in taken}:
                m, c, k = f"{module}_{k}", f"{cls}{k}", k + 1
            taken.add(f"{m}.{c}")
            return f"{m}.{c}"
        for tid in sorted(model.types):
            n = model.types[tid]["name"]
            self.names[tid] = unique(f"{base}.types.{py_ident(n)}", py_class(n))
        for uid in sorted(model.units):
            u = model.units[uid]
            self.names[uid] = unique(unit_module(base, u), py_class(u["name"]))
        for bid in sorted(model.blockers()):
            n = bid.split(":", 1)[-1]
            self.blockers[bid] = unique(f"{base}.blockers.{py_ident(n)}", py_class(n))

    def fqn(self, ident: str) -> str:
        if ident in self.names:
            return self.names[ident]
        if ident in self.blockers:
            return self.blockers[ident]
        raise Unmapped(f"no Python name for {ident}")

    def blocker_fqn(self, ident: str) -> str:
        return self.blockers[ident]


def split(fq: str):
    """(module, class) of a `module.Class` name."""
    return fq.rsplit(".", 1)


# --------------------------------------------------------------------------- type annotations


class Imports:
    def __init__(self):
        self.lines = set()

    def need(self, module, name=None):
        self.lines.add(f"from {module} import {name}" if name else f"import {module}")

    def render(self):
        return sorted(self.lines)


def py_type(t: dict, ctx: TypeCtx, imp: Imports = None) -> str:
    imp = imp or Imports()
    k = t.get("t")
    if k == "int":
        return "int"
    if k == "decimal":
        imp.need("decimal", "Decimal")
        return "Decimal"
    if k == "float":
        return "float"
    if k == "bool":
        return "bool"
    if k in ("char", "text"):
        return "str"
    if k in ("date", "time", "timestamp"):
        imp.need("datetime")
        return {"date": "datetime.date", "time": "datetime.time", "timestamp": "datetime.datetime"}[k]
    if k == "named":
        ref = t.get("ref", "")
        if ref.startswith("library:"):
            return "object"
        mod, cls = split(ctx.fqn(ref))
        imp.need(mod, cls)
        return cls
    if k == "array":
        return f"list[{py_type(t['of'], ctx, imp)}]"
    if k == "collection":
        kind = t.get("kind", "list")
        of = t.get("of") or {}
        if kind == "map":
            return f"dict[{py_type(t.get('key', {'t': 'text'}), ctx, imp)}, {py_type(of, ctx, imp) if of else 'object'}]"
        inner = py_type(of, ctx, imp) if of else "object"
        return f"{'set' if kind == 'set' else 'list'}[{inner}]"
    if k == "ref":
        inner = py_type(t["to"], ctx, imp) if t.get("to") else "object"
        return f"{inner} | None" if t.get("nullable") else inner
    if k == "function":
        imp.need("collections.abc", "Callable")
        params = ", ".join(py_type(p, ctx, imp) for p in t.get("params", []))
        return f"Callable[[{params}], {py_type(t.get('returns', {'t': 'void'}), ctx, imp)}]"
    if k == "param":
        return t.get("name", "object")
    if k == "void":
        return "None"
    if k == "record":
        raise Unmapped("an inline record needs a class name (record_class)")
    raise Unmapped(f"type {k!r} ({t.get('source_type', '')}) has no Python mapping: {t.get('reason', '')}".strip())


def _default(t, imp):
    k = t.get("t")
    if k == "decimal":
        imp.need("decimal", "Decimal")
        s = t.get("scale")
        return f'Decimal("0.{"0" * s}")' if s else 'Decimal("0")'
    if k == "text":
        n = t.get("length") if t.get("fixed") else None
        return f'" " * {n}' if n else '""'
    if k == "int":
        return "0"
    if k == "float":
        return "0.0"
    if k == "bool":
        return "False"
    if k == "char":
        return '" "'
    return "None"


def _is_number(v):
    try:
        Decimal(str(v))
        return True
    except InvalidOperation:
        return False


def _pstr(v):
    return json.dumps(str(v), ensure_ascii=False)


# Figurative constants by every spelling, to the one word each value is compared under (R5: SPACE is SPACES).
FIGURATIVE = {"SPACE": "SPACES", "SPACES": "SPACES", "ZERO": "ZERO", "ZEROS": "ZERO", "ZEROES": "ZERO",
              "LOW-VALUE": "LOW-VALUES", "LOW-VALUES": "LOW-VALUES", "HIGH-VALUE": "HIGH-VALUES",
              "HIGH-VALUES": "HIGH-VALUES", "QUOTE": "QUOTES", "QUOTES": "QUOTES", "NULL": "NULLS", "NULLS": "NULLS"}
# the value kinds that are bytes of the item, not characters (a figurative constant, X'..', ALL '<x>')
FILL_KINDS = ("figurative", "all", "hex")


class CondValue(NamedTuple):
    """One value of a named condition, as the model's 0.7 `{text, kind}` gives it (kinds: literal, figurative, all,
    hex, number, other; `of` "hex" for ALL X'..'; `thru` the high end of a range). shown: the value as the notes
    and comments print it."""
    text: str
    kind: str
    thru: object = None
    of: str | None = None
    shown: str = ""


def _legacy_value(s: str) -> CondValue:
    """A 0.6 condition value (a string) by the forms it has: a range (THRU), a quoted literal, a figurative constant,
    X'..', ALL '<x>', a number; N'..', G'..', Z'..' or a malformed X'..' are not read (other). Anything else is the
    item's characters as given, leading and trailing spaces kept (' 5' is text, not the number 5)."""
    raw = str(s)
    t = raw.strip()
    u = t.upper()
    if any(w in u.split() for w in ("THRU", "THROUGH")):
        low, high = (re.split(r"\s+(?:THRU|THROUGH)\s+", t, maxsplit=1, flags=re.I) + [""])[:2]
        return CondValue(low, "other", thru=CondValue(high, "other", shown=high), shown=raw)
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "'\"" and t == raw:
        return CondValue(t[1:-1].replace(t[0] * 2, t[0]), "literal", shown=raw)
    if u in FIGURATIVE and t == raw:
        return CondValue(FIGURATIVE[u], "figurative", shown=raw)
    m = re.match(r"^X(['\"])([0-9A-Fa-f]*)\1$", t)
    if m and len(m.group(2)) % 2 == 0 and m.group(2):
        return CondValue(m.group(2).upper(), "hex", shown=raw)
    m = re.match(r"^ALL\s+(['\"])(.+)\1$", t, re.I)
    if m:
        return CondValue(m.group(2).replace(m.group(1) * 2, m.group(1)), "all", shown=raw)
    if re.match(r"^(?:[XxNnGgZz]|ALL\s+)['\"]", t):
        return CondValue(t, "other", shown=raw)
    if t == raw and t and _is_number(t) and re.match(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$", t):
        return CondValue(t, "number", shown=raw)
    return CondValue(raw, "literal", shown=raw)


def cond_value(v) -> CondValue:
    """A condition value of either export: 0.7 `{text, kind[, of][, thru]}`, or a 0.6 string read by its form."""
    if not isinstance(v, dict):
        return _legacy_value(v)
    text, kind = str(v.get("text", "")), str(v.get("kind", "other"))
    if kind == "figurative":
        text = FIGURATIVE.get(text.upper(), text.upper())
        if text not in FIGURATIVE.values():
            kind = "other"
    if kind not in ("literal", "figurative", "all", "hex", "number", "other"):
        kind = "other"
    shown = {"literal": "'" + text.replace("'", "''") + "'", "hex": f"X'{text}'",
             "all": f"ALL X'{text}'" if v.get("of") == "hex" else "ALL '" + text.replace("'", "''") + "'"}.get(kind, text)
    thru = cond_value(v["thru"]) if v.get("thru") is not None else None
    return CondValue(text, kind, thru=thru, of=v.get("of"), shown=shown + (f" THRU {thru.shown}" if thru else ""))


def cond_values(vals) -> list:
    return [cond_value(v) for v in vals or []]


def shown_values(cvs) -> str:
    return ", ".join(c.shown for c in cvs)


def cond_problem(cvs) -> str | None:
    """Why no method is generated for these values whatever the item (a note), or None: a value the model does not
    interpret (kind other: refused, never guessed) or a range."""
    if any(c.kind == "other" and c.thru is None for c in cvs):
        return "a value the model does not interpret (kind other): refused, not guessed"
    if any(c.thru is not None for c in cvs):
        return "a range (THRU)"
    return None


def _not_text(c: CondValue) -> bool:
    """A condition value that is not plain text of the item: a figurative constant, ALL '<x>' (a fill) or X'..'.
    Text code would pad it as characters, so such a value is a note there."""
    return c.kind in FILL_KINDS


def _is_digit_overlay_part(t):
    if t.get("t") == "text" and t.get("fixed"):
        return True
    return t.get("t") == "decimal" and t.get("storage") in ("zoned", "text") and not t.get("signed") \
        and (t.get("scale") or 0) == 0


class _Scope:
    """Names already used in one class body."""

    def __init__(self, class_name):
        self.used = {class_name, "copy"}
        self.reserved = set()      # names the real items of the body take (reserve)

    def take(self, name):
        n, k = name, 2
        while n in self.used:
            n, k = f"{name}_{k}" if not name[:1].isupper() else f"{name}{k}", k + 1
        self.used.add(n)
        return n

    def reserve(self, nodes):
        """The names the real items of this body will take: a generated extra name never takes one of them."""
        self.reserved |= {py_ident(n.name) for n in nodes}

    def take_extra(self, name):
        """A name for a generated member (not a real item): never one a real item of the body is named."""
        n, k = name, 2
        while n in self.used or n in self.reserved:
            n, k = f"{name}_{k}", k + 1
        self.used.add(n)
        return n


# --------------------------------------------------------------------------- record classes


class _Gen:
    def __init__(self, ctx, imp):
        self.ctx, self.imp = ctx, imp
        self.notes = []

    def _element(self, f, el, scope, indent, nested, api):
        """(annotation, constructor expression) of an array element."""
        if el.get("t") == "record":
            ename = scope.take(py_class(f["name"]))
            sub = []
            nested.append(self.cls(ename, el["fields"], indent, sub))
            api += [f"{ename}: {x}" for x in sub]
            return ename, f"{ename}()"
        ann = py_type(el, self.ctx, self.imp)
        if el.get("t") == "named" and el.get("by") == "value":
            return ann, f"{ann}()"
        return ann, _default(el, self.imp)

    def cls(self, name, fields, indent, api):
        pad = "    " * indent
        p2 = pad + "    "
        scope = _Scope(name)
        consts, init, props, conds, nested = [], [], [], [], []
        by_id = {f.get("id"): f for f in fields if f.get("id")}
        idents, by_ident = {}, {}
        for n, f in enumerate(fields):
            if not f.get("overlays"):
                idents[n] = scope.take(py_ident(f["name"]))
                by_ident.setdefault(f.get("id"), idents[n])
        def unmade(f, what):
            """A condition no method is generated for is a note, never dropped."""
            for c in f.get("conditions") or []:
                why = "type not generated" if what == "field" else "no byte layout"
                self.notes.append(f"condition {c['name']} on {what} {f.get('id')}: write it by hand ({why})")

        for n, f in enumerate(fields):
            t = f["type"]
            k = t.get("t")
            ev = ", ".join(f.get("evidence", []))
            src = t.get("source_type", "")
            layout = ""
            if f.get("offset") is not None and f.get("length") is not None:
                layout = f"; layout: offset {f['offset']} length {f['length']}"
            doc = f"{p2}    # {f['name']}{': ' + src if src else ''}{' (' + ev + ')' if ev else ''}{layout}"
            if f.get("overlays"):
                unmade(f, "overlay")
                self.overlay(f, by_id.get(f["overlays"]), by_ident.get(f["overlays"]), props, api, scope, p2)
                continue
            ident = idents[n]
            if k == "record":
                unmade(f, "group")
                cname = scope.take(py_class(f["name"]))
                sub = []
                nested.append(self.cls(cname, t["fields"], indent + 1, sub))
                api += [f"{cname}: {x}" for x in sub]
                init += [doc, f"{p2}    self._{ident} = self.{cname}()"]
                props += [f"{p2}@property", f"{p2}def {ident}(self) -> {name}.{cname}:", f"{p2}    return self._{ident}",
                          f"{p2}@{ident}.setter", f"{p2}def {ident}(self, v: {name}.{cname}) -> None:",
                          f"{p2}    self._{ident} = v.copy()"]
                api.append(f"{ident}: {cname} (reading gives the live object; assignment copies)")
                continue
            if k == "array":
                unmade(f, "table")
                dims, el = [], t
                try:
                    while el.get("t") == "array":
                        cnt = el.get("count") or el.get("max")
                        if not cnt:
                            raise Unmapped(f"array {f.get('id')} has no count or max")
                        dims.append(cnt)
                        el = el["of"]
                    ann, ctor = self._element(f, el, scope, indent + 1, nested, api)
                except Unmapped as e:
                    self.notes.append(f"field {f.get('id')}: {e}")
                    continue
                if ctor.endswith("()") and el.get("t") == "record":
                    ctor = f"self.{ctor}"
                expr = ctor
                for d in reversed(dims):
                    expr = f"[{expr} for _ in range({d})]"
                full = ann
                for _ in dims:
                    full = f"list[{full}]"
                init += [doc, f"{p2}    self.{ident}: {full} = {expr}"]
                if t.get("count_from"):
                    init.append(f"{p2}    # occurrences in use: {t['count_from']}")
                api.append(f"{ident}: {full} (0-based, {dims[0]} elements)")
                continue
            try:
                ann = py_type(t, self.ctx, self.imp)
            except Unmapped as e:
                self.notes.append(f"field {f.get('id')}: {e}")
                unmade(f, "field")
                continue
            const = ident.upper()
            if k == "decimal" and t.get("precision") is not None:
                consts += [f"{p2}{const}_PRECISION = {t['precision']}", f"{p2}{const}_SCALE = {t.get('scale') or 0}"]
            fixed = k == "text" and t.get("fixed") and t.get("length")
            if fixed:
                consts.append(f"{p2}{const}_LENGTH = {t['length']}")
            api += [c.strip().replace(" = ", " = ", 1) for c in consts if c.strip().startswith(const + "_")]
            value = f"{ann}()" if k == "named" and t.get("by") == "value" else (
                "None" if k == "named" else _default(t, self.imp))
            if f.get("initial"):
                init.append(f"{p2}    # initial (source text): {f['initial']}")
            if fixed or (k == "named" and t.get("by") == "value"):
                init += [doc, f"{p2}    self._{ident}: {ann} = {value}"]
                if fixed:
                    self.imp.need(f"{self.ctx.base}.support", "fixed_text")
                    padding = (f.get("behavior") or {}).get("padding", "space-right")
                    setter = f"self._{ident} = fixed_text.fit(v, {t['length']}, {_pstr(padding)})"
                    api.append(f"{ident}: str (fixed {t['length']}: assignment pads or cuts, {padding})")
                else:
                    setter = f"self._{ident} = v.copy()"
                    api.append(f"{ident}: {ann} (reading gives the live object; assignment copies)")
                props += [f"{p2}@property", f"{p2}def {ident}(self) -> {ann}:", f"{p2}    return self._{ident}",
                          f"{p2}@{ident}.setter", f"{p2}def {ident}(self, v: {ann}) -> None:", f"{p2}    {setter}"]
            else:
                init += [doc, f"{p2}    self.{ident}: {ann} = {value}"]
                api.append(f"{ident}: {ann}")
            for c in f.get("conditions", []):
                cvs = cond_values(c.get("values"))
                vals = shown_values(cvs)
                if not cvs:
                    self.notes.append(f"condition {c['name']} on {f.get('id')} has no values: not generated")
                    continue
                why = cond_problem(cvs)
                if why:
                    self.notes.append(f"condition {c['name']} on {f.get('id')}: values {vals}: {why}: write it by hand")
                    continue
                if any(_not_text(v) for v in cvs):
                    self.notes.append(f"condition {c['name']} on {f.get('id')}: values {vals} are not plain "
                                      f"literals of its type (a figurative constant, ALL or X'..' needs the item's "
                                      f"bytes): write it by hand")
                    continue
                texts = [v.text for v in cvs]
                if k == "text":
                    ln = t.get("length")
                    lits = [f"fixed_text.fit({_pstr(v)}, {ln}, \"space-right\")" if fixed else _pstr(v) for v in texts]
                    first = _pstr(texts[0])
                elif k == "decimal" and all(v.kind == "number" and _is_number(v.text) for v in cvs):
                    lits = [f"Decimal({_pstr(v)})" for v in texts]
                    first = lits[0]
                elif k in ("int", "float") and all(v.kind == "number" and _is_number(v.text) for v in cvs):
                    lits = [str(v) for v in texts]
                    first = lits[0]
                elif k == "char" and all(len(v) == 1 for v in texts):
                    lits = [_pstr(v) for v in texts]
                    first = lits[0]
                elif k == "bool" and all(v.lower() in ("true", "false") for v in texts):
                    lits = [v.capitalize() for v in texts]
                    first = lits[0]
                else:
                    self.notes.append(f"condition {c['name']} on {f.get('id')}: values {vals} are not plain "
                                      f"literals of its type: write it by hand")
                    continue
                cid = scope.take(py_ident(c["name"]))
                shown = ", ".join(json.dumps(v.shown, ensure_ascii=False) for v in cvs)
                conds += [f"{p2}# condition {c['name']}: {shown}", f"{p2}def is_{cid}(self) -> bool:",
                          f"{p2}    return self.{ident} in ({', '.join(lits)},)",
                          f"{p2}def set_{cid}(self) -> None:", f"{p2}    self.{ident} = {first}"]
                api += [f"is_{cid}() -> bool", f"set_{cid}() -> None"]
        api.append("copy() -> a deep copy (records are values)")
        fields_ = [m.group(1) for x in init for m in [re.match(r"\s*self\._?(\w+):", x)] if m]
        api.append(f"{name}(field=value, ...) -> sets those fields as an assignment does; any other name is a TypeError")
        lines = [f"{pad}class {name}:", f"{p2}\"\"\"Record layout {name} (generated: assignment rules are the model's).\"\"\""]
        lines += consts
        lines.append(f"{p2}_FIELDS = {tuple(fields_)!r}")
        lines += nested
        lines += [f"{p2}def __init__(self, **values: object) -> None:"] + init + [
            f"{p2}    for k, v in values.items():",
            f"{p2}        if k not in self._FIELDS:",
            f"{p2}            raise TypeError(f\"{name}() has no field {{k!r}}; fields: {{', '.join(self._FIELDS)}}\")",
            f"{p2}        setattr(self, k, v)"]
        lines += props + conds
        lines += [f"{p2}def copy(self) -> {name}:", f"{p2}    return _copy.deepcopy(self)",
                  f"{p2}def __eq__(self, other: object) -> bool:",
                  f"{p2}    return type(other) is type(self) and vars(other) == vars(self)",
                  f"{p2}def __repr__(self) -> str:",
                  f"{p2}    return f\"{name}({{vars(self)}})\""]
        return "\n".join(lines)

    def overlay(self, f, base, b, props, api, scope, p2):
        t = f["type"]
        parts = t.get("fields", []) if t.get("t") == "record" else []
        ok = base is not None and b and _is_digit_overlay_part(base["type"]) and base.get("offset") is not None \
            and base.get("length") and parts and all(
                _is_digit_overlay_part(p["type"]) and p.get("offset") is not None and p.get("length") for p in parts)
        if not ok:
            self.notes.append(f"overlay {f.get('id')} over {f.get('overlays')}: only digit or fixed-text views are "
                              f"generated; write it by hand")
            return
        n = base["length"]
        if base["type"]["t"] == "text":
            digits, store = f"self.{b}", f"self.{b} = s"
        else:
            self.imp.need("decimal", "Decimal")
            digits, store = f"f\"{{abs(int(self.{b})):0{n}d}}\"", f"self.{b} = Decimal(s)"
        props.append(f"{p2}# {f['name']} overlays {base['name']}: the properties below read and write its characters")
        for p in parts:
            pi = scope.take(py_ident(p["name"]))
            a = p["offset"] - base["offset"]
            z = a + p["length"]
            if p["type"]["t"] == "text":
                self.imp.need(f"{self.ctx.base}.support", "fixed_text")
                ann, get, put = "str", f"{digits}[{a}:{z}]", f"fixed_text.fit(v, {p['length']}, \"space-right\")"
            else:
                self.imp.need("decimal", "Decimal")
                ann, get = "Decimal", f"Decimal({digits}[{a}:{z}])"
                put = f"f\"{{abs(int(v)):0{p['length']}d}}\"[-{p['length']}:]"
            props += [f"{p2}@property", f"{p2}def {pi}(self) -> {ann}:", f"{p2}    return {get}",
                      f"{p2}@{pi}.setter", f"{p2}def {pi}(self, v: {ann}) -> None:", f"{p2}    d = {digits}",
                      f"{p2}    s = d[:{a}] + {put} + d[{z}:]", f"{p2}    {store}"]
            api.append(f"{pi}: {ann} (a view of {b})")


def _module(header, imp, code):
    lines = [header, "from __future__ import annotations", "", "import copy as _copy"] + imp.render()
    return "\n".join(lines) + "\n\n\n" + code + "\n"


def record_class(name, fields, module, header, ctx):
    """A module holding a class for a record layout. Returns (source, api, notes)."""
    imp = Imports()
    g = _Gen(ctx, imp)
    api = []
    code = g.cls(name, fields, 0, api)
    own = f"from {module} import {name}"
    imp.lines.discard(own)
    return _module(header, imp, code), api, g.notes


# --------------------------------------------------------------------------- blockers


def blocker_signature(model, blocker_id):
    b = model.blockers().get(blocker_id, {})
    if b.get("signature"):
        return b["signature"]
    for it in model.items.values():
        for c in it.get("context", {}).get("callees", []):
            if c.get("id") == blocker_id and c.get("signature"):
                return c["signature"]
    return None


def _params(sig, ctx, imp, notes):
    out = []
    for p in sig.get("params", []):
        try:
            ann = py_type(p["type"], ctx, imp)
        except Unmapped as e:
            notes.append(f"parameter {p['name']}: {e}; typed object")
            ann = "object"
        if p.get("direction") in ("out", "inout"):
            imp.need(f"{ctx.base}.support.ref", "Ref")
            ann = f"Ref[{ann}]"
        out.append(f"{py_ident(p['name'])}: {ann}")
    return out


def provided_args(model, blocker_id, ctx):
    """Arguments for the runtime's hand-written implementation of a blocker (`provided.<NAME>`): each parameter's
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
        n = py_ident(p["name"])
        args.append(f"{n}.get().area()" if ref or p.get("direction") in ("inout", "out") else f"{n}.area()")
    return args


def blocker_files(model, blocker_id, ctx, header):
    """One module: the Protocol callers use, a stub that fails loudly, and a recording fake for tests."""
    b = model.blockers()[blocker_id]
    mod, name = split(ctx.blocker_fqn(blocker_id))
    notes, imp = [], Imports()
    sig = blocker_signature(model, blocker_id)
    if sig is None:
        notes.append("no signature in the model; call() takes no arguments")
        sig = {"params": [], "returns": {"t": "void"}}
    try:
        ret = py_type(sig.get("returns", {"t": "void"}), ctx, imp)
    except Unmapped as e:
        notes.append(f"return: {e}; typed object")
        ret = "object"
    params = ", ".join(["self"] + _params(sig, ctx, imp, notes))
    names = [py_ident(p["name"]) for p in sig.get("params", [])]
    ev = ", ".join(b.get("evidence", []))
    imp.need("typing", "Protocol")
    imp.need(f"{ctx.base}.support.blocker_error", "BlockerError")
    ret_stmt = "" if ret == "None" else "\n        return None  # type: ignore[return-value]"
    code = (f"class {name}(Protocol):\n"
            f"    \"\"\"Blocker {blocker_id}: {b.get('reason', '')}. Its source was not converted; callers use this.\"\"\"\n\n"
            f"    def call({params}) -> {ret}: ...\n\n\n"
            f"class {name}Stub:\n"
            f"    \"\"\"Stub for blocker {blocker_id} ({ev}): fails loudly until the unit is converted.\"\"\"\n\n"
            f"    def call({params}) -> {ret}:\n"
            f"        raise BlockerError({_pstr(blocker_id)}, {_pstr(ev)})\n\n\n"
            f"class Recording{name}:\n"
            f"    \"\"\"Test double for blocker {blocker_id}: records each call's arguments.\"\"\"\n\n"
            f"    def __init__(self) -> None:\n"
            f"        self.calls: list[list[object]] = []\n\n"
            f"    def call({params}) -> {ret}:\n"
            f"        self.calls.append([{', '.join(names)}]){ret_stmt}")
    args = provided_args(model, blocker_id, ctx)
    if args is not None:
        lang = model.model.get("languages")[0]
        routine = blocker_id.split(":", 1)[-1]
        imp.need(f"{ctx.base}.runtime.{lang}", "provided")
        code += (f"\n\n\nclass {name}Provided:\n"
                 f"    \"\"\"{blocker_id}, provided: the runtime's hand-written implementation (its source is not in the "
                 f"application), wired in place of the stub.\"\"\"\n\n"
                 f"    def call({params}) -> {ret}:\n"
                 f"        provided.{routine}({', '.join(args)})")
    path = mod.replace(".", "/") + ".py"
    method = f"call({params}) -> {ret}"
    return {path: _module(header, imp, code)}, [method], [f"blocker {blocker_id}: {n}" for n in notes]


# --------------------------------------------------------------------------- skeletons


RUNTIMES = Path(__file__).resolve().parent.parent / "runtimes"


def runtime_stores(model) -> set:
    """The kinds of store the runtime packs of the model's languages handle themselves (no collaborator) in a batch
    run (online programs reach their stores through collaborators)."""
    import core_common
    return core_common.runtime_platform_at(RUNTIMES, model.model.get("languages"))["stores"]


def platform_commands(lang):
    """The runtime pack's table for the platform commands of source language `lang`
    (runtimes/<lang>/python/commands.json: how each command is written on the runtime's collaborator), or None."""
    f = RUNTIMES / str(lang) / "python" / "commands.json"
    if not lang or not f.is_file():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def platform_collaborator(unit):
    """(the commands table, the collaborator {name, type, module}) of a unit run per request by the platform (its
    routines issue platform commands, or transactions run it) whose language's runtime pack writes them; else None."""
    import core_common
    pc = platform_commands(unit.get("language")) if core_common.command_unit(unit) else None
    return (pc, pc["collaborator"]) if pc else None


def resolve_callee(model, target):
    """The unit a platform call by name runs (a link or a transfer to a program name): the one unit the region's
    program definition of that name names (model.json `program_definitions`, 0.7: the definition decides, as the
    platform loads the program its definition names, even when a unit has that name; the name is the id after its
    kind prefix); None for a definition naming no unit or two (a conflict: never chosen); with no definition, the
    target itself when the model holds that unit, else None. A native call never goes through the definitions
    (its target stays the source's)."""
    if not target:
        return None
    uid = target.split("#")[0]
    d = model.program_definitions().get(uid.split(":", 1)[-1])
    if d is not None:
        unit = d.get("unit")
        return unit if unit in model.units and not d.get("conflict") else None
    return uid if uid in model.units else None


def definition_conflict(model, target):
    """The units a program definition of the target's name names when it names two (codemap's conflict), else None."""
    d = model.program_definitions().get((target or "").split("#")[0].split(":", 1)[-1]) or {}
    return list(d["conflict"]) if d.get("conflict") else None


def _platform_call_sites(unit, plat) -> set:
    """(line, target) of the unit's platform commands that run a program (the commands table's variants with
    `program`)."""
    if not plat:
        return set()
    forms = {k for k, vs in (plat[0].get("commands") or {}).items() if any(v.get("program") for v in vs)}
    return {(c.get("line"), c.get("target")) for r in unit.get("routines", []) for c in r.get("commands") or []
            if c.get("command") in forms}


def _factory_callees(unit, plat, model=None) -> set:
    """The units a request-run unit reaches only through platform commands that run a fresh program per call (the
    commands table's variants with `program`): each such call is that command at the same line. With the model, a
    target named through a program definition counts as the unit it names (resolve_callee)."""
    if not plat:
        return set()
    by_command, by_call = _platform_call_sites(unit, plat), {}
    for r in unit.get("routines", []):
        for c in r.get("calls", []):
            if c.get("target"):
                site = (c.get("line"), c["target"])
                callee = (resolve_callee(model, c["target"]) if model is not None and site in by_command else None) \
                    or c["target"].split("#")[0]
                by_call.setdefault(callee, set()).add(site)
    return {u for u, sites in by_call.items() if sites <= by_command}


def skeleton(model, unit, ctx, bindings=None):
    """What the script owns for a unit assembled from parts: class header, storage, collaborators.
    None for a unit written whole by one item."""
    if not members_mode(model, unit):
        return None
    bindings = bindings or {}
    mod, name = split(ctx.fqn(unit["id"]))
    collab, seen, keys, notes = [], {"ws", "self"}, set(), []
    imports = []

    def add(cname, ann, imp=None, **kw):
        key = next(iter(kw.items()))          # what it is: store, blocker, unit or transactions
        if key in keys:
            return
        keys.add(key)
        n, k = cname, 2
        while n in seen:
            n, k = f"{cname}_{k}", k + 1
        seen.add(n)
        collab.append({"name": n, "type": ann, **kw})
        if imp:
            imports.append(imp)

    handled = runtime_stores(model) if unit.get("id") in model.batch_units() else set()
    plat = platform_collaborator(unit)
    if plat:
        pc, co = plat
        add(co["name"], co["type"], f"from {ctx.base}.runtime.{unit['language']}.{co['module']} import {co['type']}",
            platform=unit["language"])
        handled = handled | set(pc.get("stores") or [])     # the platform collaborator reaches them
    for s in unit.get("stores", []):
        sid = s["store"]
        if sid.split(":", 1)[0] in handled:
            continue        # the runtime's file API: the program declares it from the source
        if sid.split(":", 1)[0] == "table":
            add("db", "Connection", "from sqlalchemy import Connection", store=sid)
            continue
        bnd = bindings.get(sid)
        if bnd:
            rmod, rcls = split(ctx.fqn(bnd["record"]))
            add(py_ident(sid.split(":", 1)[-1]), f"KeyedStore[{bnd['key']}, {rcls}]", f"from {rmod} import {rcls}",
                store=sid)
        else:
            add(py_ident(sid.split(":", 1)[-1]), "KeyedStore", None, store=sid)
    blockers = model.blockers()
    factories = _factory_callees(unit, plat, model)
    platform_sites = _platform_call_sites(unit, plat)
    for r in unit.get("routines", []):
        for c in r.get("calls", []):
            tgt = c.get("target")
            through = (c.get("line"), tgt) in platform_sites      # a platform call: the definitions decide
            callee = ((resolve_callee(model, tgt) if through else None) or tgt.split("#")[0]) if tgt else None
            if tgt in blockers:
                bmod, bcls = split(ctx.blocker_fqn(tgt))
                add(py_ident(tgt.split(":", 1)[-1]), bcls, f"from {bmod} import {bcls}", blocker=tgt)
            elif callee and callee in model.units and callee != unit["id"]:
                cmod, ccls = split(ctx.fqn(callee))
                if callee in factories:         # the platform builds a fresh one per call: a factory of it
                    add(py_ident(model.units[callee]["name"]), f"Callable[[], {ccls}]", f"from {cmod} import {ccls}",
                        unit=callee, factory=True)
                    imports.append("from typing import Callable")
                else:
                    add(py_ident(model.units[callee]["name"]), ccls, f"from {cmod} import {ccls}", unit=callee)
        if r.get("transactions") and not plat:     # the platform collaborator's task commits
            add("commit", "Commit", None, transactions=True)
    ti = unit.get("type_info") or {}
    decl = None
    if unit.get("kind") == "type":
        cat = ti.get("category", "class")
        bases = []
        for x in (ti.get("extends") or []) + (ti.get("implements") or []):
            if x.startswith("library:"):
                notes.append(f"base {x} is outside the source: no Python base generated; report it")
                continue
            try:
                bmod, bcls = split(ctx.fqn(x))
                bases.append(bcls)
                imports.append(f"from {bmod} import {bcls}")
            except Unmapped:
                notes.append(f"base {x}: not in the model; report it")
        if cat == "interface":
            imports.append("from typing import Protocol")
            bases = bases + ["Protocol"]
        if ti.get("abstract"):
            imports.append("from abc import ABC")
            bases.append("ABC")
        header = f"class {name}" + (f"({', '.join(bases)})" if bases else "") + ":"
        decl = {"category": cat, "bases": bases, "header": header}
    module = unit.get("kind") == "module"
    storage = module and bool(unit.get("fields"))
    if decl and decl["category"] == "interface":
        collab, ctor = [], None
    else:
        ctor = "def __init__(self" + "".join(f", {c['name']}: {c['type']}" for c in collab) + ") -> None"
    import core_common
    by_commands = core_common.command_stores(unit) if plat else set()     # their records are bytes: no binding asked
    if any(c["type"] == "KeyedStore" and c.get("store") not in by_commands for c in collab):
        notes.append("a KeyedStore collaborator without bindings: give its record and key in `bindings`")
    storage_fqn = f"{mod}_storage.{name}Storage" if storage else None
    return {"class_fqn": f"{mod}.{name}", "storage_fqn": storage_fqn, "storage_field": "ws" if storage else None,
            "storage_access": "attribute `self.ws` (a fresh storage object per instance)" if storage else None,
            "constructor": ctor, "one_instance_per_run": module, "notes": notes, "collaborators": collab,
            "declaration": decl, "imports": sorted(set(imports))}
