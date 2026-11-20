"""The phase 4 scope on the CardDemo export: the batch programs (the model's batch entry points, plus CBACT04C,
which JCL starts with a PARM but the model gives no entry point) and everything they depend on."""
import os
from pathlib import Path

CARDDEMO = Path(os.environ.get("CARDDEMO_EXPORT", Path.home() / "Documents/synergyAI/model-exports/carddemo"))
EXTRA = {"prog:CBACT04C"}


def _refs(t, out):
    if not isinstance(t, dict):
        return
    if t.get("t") == "named" and t.get("ref"):
        out.add(t["ref"])
    for k in ("of", "to", "key"):
        _refs(t.get(k), out)
    for f in t.get("fields") or []:
        _refs(f.get("type"), out)
    for a in t.get("args") or []:
        _refs(a, out)


def scope(m) -> set:
    """Unit, type and blocker ids of the phase 4 items."""
    seeds = {e["unit"] for e in m.model.get("entry_points") or [] for s in e.get("starts") or []
             if s.get("start") == "batch"} | (EXTRA & set(m.units))
    blockers = set(m.blockers())
    ids, todo = set(), list(seeds)
    while todo:
        x = todo.pop()
        if x in ids:
            continue
        ids.add(x)
        u = m.units.get(x) or m.types.get(x)
        if not u:
            continue
        refs = set()
        for f in u.get("fields") or []:
            _refs(f.get("type"), refs)
        for r in u.get("routines") or []:
            for c in r.get("calls") or []:
                for t in [c.get("target"), *(c.get("candidates") or [])]:
                    if t and (t in m.units or t in blockers):
                        refs.add(t)
        for it in u.get("items") or []:
            for d in (m.items.get(it) or {}).get("depends_on") or []:
                refs.add(m.items[d]["unit"])
            for tid in ((m.items.get(it) or {}).get("context") or {}).get("types") or []:
                refs.add(tid if isinstance(tid, str) else tid.get("id"))
        todo += [r for r in refs if r]
    return ids


def in_scope(line: str, ids: set) -> bool:
    return any(f" {i}#" in line or f" {i}:" in line or f" {i} " in line or line.endswith(" " + i) for i in ids)
