"""The next step of every converter: the bundle for the next work item, everything one translation needs.

  next.py --repo <dir> [--item <id>] [--step <n>] [--mode chat|workflow]

Prints JSON with "status": ITEM (the bundle), ALL_DONE, STEP_DONE, WAITING (pending items listed), ALREADY_DONE,
BUDGET_REACHED. In chat mode a one-line summary comes first. Exit 0 · 1 refused · 2 unreadable.
"""
import json
import sys

import core_common as common
from core_common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail
from core_obligations import obligations
from core_place import needs_equivalence

def emit(mode, data, summary=None):
    if mode == "chat" and summary:
        print(summary)
    print(json.dumps(data, ensure_ascii=False, indent=1))


def answer_template(T, model, st, item, tgt, obls):
    a = {"item": item["id"]}
    if tgt["part"] and len(tgt["units"]) > 1:
        a["members"] = {u["id"]: f"<class members of {u['name']}>" for u in tgt["units"]}
        a["imports"] = []
    elif tgt["part"]:
        a["members"] = "<class members for routines " + ", ".join(tgt["part"]["routines"]) + ">"
        a["imports"] = []
    else:
        a["code"] = [{"path": u["path"], "text": T.code_template(u)} for u in tgt["units"]]
    a["tests"] = [{"path": T.test_file(tgt), "text": "..."}]
    a["support"] = []
    if needs_equivalence(model, item, model.units[item["unit"]], T):
        eq = T.equivalence_answer(tgt["units"][0]["name"], tgt["test_dir"], st["package"])
        a["equivalence"] = {"path": eq["path"], "text": eq["template"]}
    a["obligations"] = [{"id": o["id"], "how": "", "where": ""} for o in obls]
    a["signatures"] = []
    if any(o["category"] == "binding" for o in obls):
        a["bindings"] = {o["element"]: {"record": "<type id>", "key": f"<{T.NAME} type>"}
                         for o in obls if o["category"] == "binding"}
    a["reported"] = []
    return a


def signatures(model, item, done, gen, tgt, ctx):
    out = {}

    def add_unit(uid):
        for led in done.values():
            if uid in led.get("signatures", {}):
                e = out.setdefault(uid, {"class_fqn": ctx.fqn(uid), "api": []})
                for s in led["signatures"][uid]:
                    if s not in e["api"]:
                        e["api"].append(s)

    for dep in item.get("depends_on", []):
        led = done.get(dep)
        if led:
            for uid in led.get("signatures", {}):
                add_unit(uid)
    for c in item.get("context", {}).get("callees", []):
        uid = common.unit_of(model, c.get("id", ""))
        if uid:
            add_unit(uid)
    add_unit(item["unit"])  # earlier parts of a split unit
    return out


def generated_for(T, model, item, gen, tgt, ctx):
    want = set()
    for t in item.get("context", {}).get("types", []):
        want.add(ctx.names.get(t.get("id"), ""))
    want.add(T.storage_fqn(ctx, item["unit"]))
    blockers = model.blockers()
    for c in item.get("context", {}).get("callees", []):
        if c.get("id") in blockers:
            want.add(ctx.blocker_fqn(c["id"]))
    return {fq: g for fq, g in gen.items() if fq in want}


def test_units(model, item):
    """The test units that check the item's units (when it covers the entry): what they test, with evidence."""
    from core_obligations import covers_entry
    out = []
    if not covers_entry(model, item, model.units[item["unit"]]):
        return out
    for uid in [item["unit"]] + list(item.get("group") or []):
        for t in model.tests_for(uid):
            tu = model.units.get(t, {})
            out.append({"id": t, "tests": uid, "file": tu.get("file"), "lines": tu.get("lines"),
                        "reason": tu.get("test"), "source": tu.get("source"),
                        "routines": [{"name": r["name"], "signature": (r.get("signature") or {}).get("text"),
                                      "annotations": r.get("annotations", []),
                                      "calls": [c.get("target") for c in r.get("calls", [])],
                                      "raises": r.get("raises", []), "evidence": r.get("evidence", [])}
                                     for r in tu.get("routines", [])]})
    return out


def item_notes(model, item) -> dict:
    """What the bundle states about the item beyond its source: the routine piece it holds, the unit's compiler
    directives (only when there are some), and the output room for an item the model flags as large."""
    notes = {}
    if item.get("routine_part"):
        notes["routine_part"] = item["routine_part"]
    unit = model.units.get(item["unit"], {})
    if unit.get("directives") or unit.get("dialect"):
        notes["directives"] = {"dialect": unit.get("dialect"), "directives": unit.get("directives") or []}
    if any(u.get("type") == "size" for u in item.get("unresolved") or []):
        notes["output_room"] = model.model.get("part_source_tokens") or 10000
    return notes


def main(T, argv=None):
    ap = common.base_args("Bundle for the next work item")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--item")
    ap.add_argument("--step", type=int)
    a = common.parse(ap, argv)
    try:
        st, model = common.load_state(a.repo, T)
    except Unreadable as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: {e}")
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    repo = common.Path(a.repo)
    log = common.Log(repo, st["run_id"], a.mode)
    done = common.done_items(repo)
    steps = model.item_step()
    if a.item and a.item not in model.items:
        fail(EXIT_CHECKS, f"REFUSED: unknown item {a.item}")
    if a.item:
        if a.item in done:
            emit(a.mode, {"status": "ALREADY_DONE", "item": a.item})
            return 0
        cand = [a.item]
    else:
        pending = [i for i in model.ordered_items() if i not in done and (a.step is None or steps[i] == a.step)]
        if not pending:
            status = "STEP_DONE" if a.step else "ALL_DONE"
            log.event("next", status=status)
            emit(a.mode, {"status": status, "done": len(done), "items": len(model.items)},
                 f"{'Step ' + str(a.step) if a.step else 'All'} items done ({len(done)}/{len(model.items)}).")
            return 0
        current = min(steps[i] for i in pending)
        cand = [i for i in pending if steps[i] == current]
    ready = [i for i in cand if all(d in done for d in model.items[i].get("depends_on", []))]
    if not ready:
        waiting = sorted({d for i in cand for d in model.items[i].get("depends_on", []) if d not in done})
        log.event("next", status="WAITING", pending=waiting)
        emit(a.mode, {"status": "WAITING", "pending": waiting}, f"Waiting for {', '.join(waiting)}.")
        return 0
    item = model.items[ready[0]]
    tgt, ctx = common.target(model, item, st, repo, T)
    gen = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    obls = obligations(model, item, common.bindings(repo, model, T), st.get("start"), T)
    kinds = item.get("context", {}).get("plugin_kinds", [])
    guides = {lk: model.guide_for(lk) for lk in kinds}
    bundle = {"status": "ITEM", "step": steps[item["id"]], "steps": len(model.order["steps"]),
              "item": item, "target": tgt, "guides": guides, "guide_general": model.guides_general(kinds),
              "signatures": signatures(model, item, done, gen, tgt, ctx),
              "generated": generated_for(T, model, item, gen, tgt, ctx),
              "support": T.support_api(st["package"]), "tests": test_units(model, item),
              "obligations": obls, "contract": T.CONTRACT,
              "answer_template": answer_template(T, model, st, item, tgt, obls), **item_notes(model, item)}
    runtime = T.runtime_info(st["package"], model)
    if runtime:
        bundle["runtime"] = runtime
    text = json.dumps(bundle, ensure_ascii=False, indent=1)
    cost = common.tokens(text)
    budget = st.get("budget")
    used = common.used_tokens(repo)
    if budget and used + cost > budget:
        log.event("next", status="BUDGET_REACHED", used=used, next_cost=cost, budget=budget)
        emit(a.mode, {"status": "BUDGET_REACHED", "used": used, "next_cost": cost, "budget": budget},
             f"Budget reached: {used} tokens used, the next item needs ~{cost}, budget {budget}.")
        return 0
    common.append_jsonl(common.state_dir(repo) / "usage.jsonl", {"item": item["id"], "kind": "bundle", "tokens": cost})
    common.write_json_file(common.state_dir(repo) / "bundles" / (common.safe(item["id"]) + ".json"), bundle)
    unit = model.units[item["unit"]]
    part = f" part {tgt['part']['n']}/{tgt['part']['of']}" if tgt["part"] else ""
    n_tests = sum(1 for o in obls if o["test_required"])
    summary = (f"Step {bundle['step']}/{bundle['steps']} · {item['id']} · {unit['name']}{part} · "
               f"{len(obls)} obligations, {n_tests} need a test · ~{cost} tokens")
    log.event("next", status="ITEM", item=item["id"], tokens=cost, obligations=len(obls))
    emit(a.mode, bundle, summary)
    return 0

