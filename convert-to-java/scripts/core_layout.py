"""Byte layouts of records and unit storage, from the model's shared type vocabulary (core: names no source
language and no target).

A record type is one layout: its fields carry offsets from the record's start. Unit storage is a list of
top-level items, each its own storage starting at 0; an item that overlays another top-level item shares that
item's bytes (the slot is as long as the longest of them). Inside a group, offsets are made relative to the group;
inside an array element (whose fields carry no offsets), they accumulate in field order.
"""
from dataclasses import dataclass, field
from typing import Optional


def byte_length(t: dict) -> Optional[int]:
    """Bytes an elementary item of type `t` takes, from the type alone (None when the type does not say)."""
    k = t.get("t")
    if k == "text":
        return t.get("length")
    if k == "int" or k == "float":
        return (t.get("bits") or 0) // 8 or None
    if k == "decimal":
        p = t.get("precision")
        if p is None:
            return None
        s = t.get("storage")
        if s == "packed":
            return p // 2 + 1
        if s == "binary":
            return 2 if p <= 4 else 4 if p <= 9 else 8
        return p + (1 if t.get("sign_separate") else 0)
    return None


@dataclass
class Node:
    name: str
    id: str
    kind: str                      # elementary | group | array | named | ref | unknown
    type: dict
    offset: int = 0                # relative to the enclosing group (0 for a top-level item)
    length: Optional[int] = None
    children: list = field(default_factory=list)       # group
    overlays: Optional[str] = None                      # id of the item this one shares bytes with
    count: Optional[int] = None                         # array
    element: Optional["Node"] = None                    # array
    source: dict = field(default_factory=dict)          # the model field


def node(f: dict, base: int = 0) -> Node:
    """The layout node of model field `f`; `base` is the enclosing group's absolute offset."""
    t = f.get("type") or {}
    k = t.get("t")
    off = (f["offset"] - base) if f.get("offset") is not None else 0
    n = Node(name=f["name"], id=f.get("id") or f["name"], kind="elementary", type=t, offset=off,
             length=f.get("length"), overlays=f.get("overlays"), source=f)
    if k == "record":
        n.kind = "group"
        here = f["offset"] if f.get("offset") is not None else base
        n.children = _children(t.get("fields") or [], here)
        if n.length is None:
            n.length = _extent(n.children)
    elif k == "array":
        n.kind = "array"
        n.count = t.get("count") or t.get("max")
        of = t.get("of") or {}
        el = {"name": f["name"], "id": n.id, "type": of}
        if of.get("t") == "record":
            n.element = Node(name=f["name"], id=n.id, kind="group", type=of,
                             children=_accumulate(of.get("fields") or []))
            n.element.length = _extent(n.element.children)
        else:
            n.element = node(el)
            n.element.offset = 0
            if n.element.length is None:
                n.element.length = byte_length(of)
        if n.length is None and n.element.length is not None and n.count:
            n.length = n.element.length * n.count
    elif k == "named":
        n.kind = "named"
    elif k == "ref":
        n.kind = "ref"
    elif byte_length(t) is None and n.length is None:
        n.kind = "unknown"
    elif n.length is None:
        n.length = byte_length(t)
    return n


def _children(fields, base) -> list:
    """Children of a group whose fields carry absolute offsets (or none: then they accumulate)."""
    if fields and all(f.get("offset") is None for f in fields):
        return _accumulate(fields)
    return [node(f, base) for f in fields]


def _accumulate(fields) -> list:
    out, pos, by_id = [], 0, {}
    for f in fields:
        n = node(dict(f, offset=None))
        if n.overlays and n.overlays in by_id:
            n.offset = by_id[n.overlays].offset
        else:
            n.offset = pos
            pos += n.length or 0
        by_id[n.id] = n
        out.append(n)
    return out


def _extent(children) -> Optional[int]:
    if any(c.length is None for c in children if c.kind not in ("named",)):
        return None
    return max((c.offset + (c.length or 0) for c in children), default=0)


@dataclass
class Slot:
    """One top-level storage: an item and the items that overlay it."""
    base: Node
    overlays: list
    length: Optional[int]


def storage(fields) -> list:
    """The top-level slots of a unit's storage, in field order."""
    slots, by_id = [], {}
    for f in fields:
        n = node(f)
        n.offset = 0
        if n.overlays and n.overlays in by_id:
            s = by_id[n.overlays]
            s.overlays.append(n)
            if s.length is not None and n.length is not None:
                s.length = max(s.length, n.length)
            by_id[n.id] = s
            continue
        s = Slot(base=n, overlays=[], length=n.length)
        slots.append(s)
        by_id[n.id] = s
    return slots


def _known(n: Node) -> bool:
    if n.kind in ("named", "ref"):
        return True
    if n.kind == "unknown" or n.length is None:
        return False
    if n.kind == "group":
        return all(_known(c) for c in n.children)
    if n.kind == "array":
        return n.element is not None and _known(n.element)
    return True


def has_layout(fields) -> bool:
    """True when every item has a byte length (references and named types aside)."""
    return all(_known(node(f)) for f in fields)


def language_of(owner: dict) -> Optional[str]:
    """The source language of a unit or type: its `language`, else the prefix of its `lang_kind`."""
    if owner.get("language"):
        return owner["language"]
    lk = owner.get("lang_kind") or ""
    return lk.split(".", 1)[0] if "." in lk else None
