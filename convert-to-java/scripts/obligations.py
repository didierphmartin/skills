"""The obligations of one work item: everything the model states that the converted code must handle explicitly.

Each obligation has a stable id `<category>:<element id>[:<key>]`. An answer must cover every one (in
`obligations`) or report it (in `reported`); those with test_required need a test whose text contains
`// covers: <id>`.
"""
import javagen

TEST_REQUIRED = {"behavior", "resource", "transaction", "concurrency"}


def _ob(out, category, element, key, text, evidence, test_required=None):
    oid = f"{category}:{element}" + (f":{key}" if key is not None else "")
    if any(o["id"] == oid for o in out):
        return
    if test_required is None:
        test_required = category in TEST_REQUIRED
    out.append({"id": oid, "category": category, "element": element, "text": text,
                "test_required": bool(test_required), "evidence": list(evidence or [])})


def routines_in_scope(model, item):
    """(unit, routine) pairs the item converts."""
    units = [item["unit"]] + list(item.get("group") or [])
    if item.get("covers") == "whole":
        return [(model.units[u], r) for u in units if u in model.units for r in model.units[u].get("routines", [])]
    ids = [c["routine"] for c in item.get("covers", [])]
    allr = model.all_routines()
    return [allr[i] for i in ids if i in allr]


def covers_first_routine(model, item, unit):
    if item.get("covers") == "whole":
        return True
    rs = unit.get("routines", [])
    return bool(rs) and any(c.get("routine") == rs[0]["id"] for c in item.get("covers", []))


def obligations(model, item, bindings):
    out = []
    blockers = model.blockers()
    for unit, r in routines_in_scope(model, item):
        rid = r["id"]
        ev = r.get("evidence", [])
        beh = r.get("behavior") or {}
        for k, v in beh.items():
            if k == "evidence":
                continue
            _ob(out, "behavior", rid, k, f"{r['name']}: {k} = {v} (stated by the model; never the Java default)",
                beh.get("evidence", ev))
        for n, x in enumerate(r.get("raises") or []):
            _ob(out, "raise", rid, n, f"{r['name']} raises {x.get('kind')} {x.get('name')}", x.get("evidence", ev))
        for n, x in enumerate(r.get("handles") or []):
            _ob(out, "handle", rid, n, f"{r['name']} handles {x.get('kind')} {x.get('name')}", x.get("evidence", ev))
        for n, x in enumerate(r.get("resources") or []):
            _ob(out, "resource", rid, n,
                f"{r['name']}: resource {x.get('resource')} (scope {x.get('scope')}), acquired by {x.get('acquire')},"
                f" released by {x.get('release')}", x.get("evidence", ev),
                test_required=x.get("scope") in ("manual", "routine", "object"))
        for n, x in enumerate(r.get("transactions") or []):
            desc = "; ".join(f"{k}: {v}" for k, v in x.items() if k != "evidence")
            _ob(out, "transaction", rid, n, f"{r['name']}: transaction {desc}", x.get("evidence", ev))
        if r.get("concurrency"):
            c = r["concurrency"]
            _ob(out, "concurrency", rid, None, f"{r['name']}: concurrency {c}",
                c.get("evidence", ev) if isinstance(c, dict) else ev)
        for x in r.get("stores") or []:
            _ob(out, "store", rid, f"{x['store']}:{x['ops']}",
                f"{r['name']}: {x['ops']} on {x['store']}" + (f" ({x['detail']})" if x.get("detail") else ""),
                x.get("evidence", ev))
            if x["store"].split(":", 1)[0] != "table" and javagen.members_mode(model, unit) \
                    and x["store"] not in bindings:
                _ob(out, "binding", x["store"], None,
                    f"state the record type (a type id) and the Java key type the code reads and writes "
                    f"through {x['store']}, from the source text", x.get("evidence", ev))
        for c in r.get("calls") or []:
            line = c.get("line", "?")
            tgt = c.get("target")
            if tgt in blockers:
                _ob(out, "blocker-call", rid, tgt,
                    f"{r['name']} calls blocker {tgt}: call it through its generated interface (the stub fails "
                    f"loudly); never write its behavior", c.get("evidence", ev), test_required=False)
            elif c.get("dispatch") != "static":
                cands = ", ".join(c.get("candidates") or []) or "none found (unresolved)"
                _ob(out, "dispatch", rid, line,
                    f"{r['name']} line {line}: {c.get('dispatch')} call to {tgt or c.get('expr')}; candidates {cands}",
                    c.get("evidence", ev))
            for k, v in (c.get("behavior") or {}).items():
                if k != "evidence":
                    _ob(out, "behavior", rid, f"{line}:{k}", f"{r['name']} line {line}: {k} = {v}",
                        c.get("evidence", ev))
    unit = model.units.get(item["unit"], {})
    generated_storage = unit.get("kind") == "module"
    if not generated_storage and covers_first_routine(model, item, unit):
        for f in unit.get("fields", []):
            for k, v in (f.get("behavior") or {}).items():
                if k != "evidence":
                    _ob(out, "behavior", f.get("id", f["name"]), k, f"field {f['name']}: {k} = {v}",
                        f.get("evidence", []))
    for lk in item.get("context", {}).get("plugin_kinds", []):
        if model.guide_for(lk) is None:
            _ob(out, "unknown-kind", lk, None,
                f"kind {lk} has no converter rule and its guide does not explain it: report it, never guess",
                [], test_required=False)
    for n, u in enumerate(item.get("unresolved") or []):
        _ob(out, "unresolved", item["id"], n, f"unresolved {u.get('type')}: {u.get('expr')} — {u.get('reason')}",
            u.get("evidence", []), test_required=False)
    return out
