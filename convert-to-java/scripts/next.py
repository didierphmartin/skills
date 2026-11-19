"""next.py — the bundle for the next work item: everything one translation needs, and nothing else.

  next.py --repo <dir> [--item <id>] [--step <n>] [--mode chat|workflow]

Prints JSON with "status": ITEM (the bundle), ALL_DONE, STEP_DONE, WAITING (pending items listed), ALREADY_DONE,
BUDGET_REACHED. In chat mode a one-line summary comes first. Exit 0 · 1 refused · 2 unreadable.
"""
import json
import sys

import common
import target as tg
from common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail
from obligations import obligations
from place import needs_equivalence

CONTRACT = (
    "Fill answer_template and write it to /scratch/answer.json, then run place.py. Rules: use only this bundle; "
    "write no provenance comment (the script adds it); for a whole item put one file per target unit in `code` "
    "(path and package as given); for a part put only class members in `members` (methods, nested classes) "
    "and the imports they need: the script owns the class, its storage and its constructor, and names the "
    "collaborators in target.skeleton; every obligation gets `how` and `where`, or goes to `reported` with `why`; "
    "every obligation with test_required has a JUnit 5 test containing `// covers: <id>` (test helpers that are not tests go in `support`, under the same test folder); when the unit's observable has inputs and this item covers its entry, write `equivalence` (see answer_template); list in `signatures` "
    "every public or package method later items may call, exactly as written in the code; for each `binding` "
    "obligation set `bindings[<store>] = {record: <type id>, key: <Java type>}`.")


def emit(mode, data, summary=None):
    if mode == "chat" and summary:
        print(summary)
    print(json.dumps(data, ensure_ascii=False, indent=1))


def answer_template(model, st, item, tgt, obls):
    a = {"item": item["id"]}
    if tgt["part"] and len(tgt["units"]) > 1:
        a["members"] = {u["id"]: f"<class members of {u['name']}>" for u in tgt["units"]}
        a["imports"] = []
    elif tgt["part"]:
        a["members"] = "<class members for routines " + ", ".join(tgt["part"]["routines"]) + ">"
        a["imports"] = []
    else:
        a["code"] = [{"path": u["path"], "text": f"package {u['package']};\n\n... class {u['name']} ..."}
                     for u in tgt["units"]]
    test_name = tgt["units"][0]["name"] + (f"Part{tgt['part']['n']}" if tgt["part"] and tgt["part"]["of"] > 1 else "")
    a["tests"] = [{"path": f"{tgt['test_dir']}/{test_name}Test.java", "text": "..."}]
    a["support"] = []
    if needs_equivalence(model, item, model.units[item["unit"]]):
        name = tgt["units"][0]["name"]
        a["equivalence"] = {"path": f"{tgt['test_dir']}/{name}Equivalence.java",
                            "text": f"public final class {name}Equivalence {{ public static EquivalenceResult "
                                    f"run(EquivalenceCase c) {{ ... }} }}  (EquivalenceCase and EquivalenceResult "
                                    f"are in {st['package']}.support; the inputs and outputs are keyed by the "
                                    f"names in the unit's observable)"}
    a["obligations"] = [{"id": o["id"], "how": "", "where": ""} for o in obls]
    a["signatures"] = []
    if any(o["category"] == "binding" for o in obls):
        a["bindings"] = {o["element"]: {"record": "<type id>", "key": "<Java type>"}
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
        uid = tg.unit_of(model, c.get("id", ""))
        if uid:
            add_unit(uid)
    add_unit(item["unit"])  # earlier parts of a split unit
    return out


def support_api(base):
    """The generated support package, as the signatures an answer may use."""
    return {"package": base + ".support", "api": [
        "Decimals.rounding(String modelName) -> RoundingMode",
        "Decimals.fit(BigDecimal v, int precision, int scale, RoundingMode m) -> Decimals.Fit "
        "(record: BigDecimal value(), boolean sizeError(), boolean ok())",
        "Decimals.truncateHigh(BigDecimal v, int precision, int scale, RoundingMode m) -> BigDecimal",
        "Decimals.exact(BigDecimal v, int precision, int scale, RoundingMode m) -> BigDecimal (throws ArithmeticException)",
        "FixedText.fit(String v, int length, String padding) -> String; FixedText.spaces(int length) -> String",
        "Ref<T>(T value): T get(), void set(T value)  (out / inout parameters)",
        "KeyedStore<K, R>: StoreResult<R> read(K), readForUpdate(K) (locks), rewrite(K, R) (needs and releases the "
        "lock), write(K, R), delete(K); void unlock(K)",
        "StoreResult<R>(Resp resp, R record): boolean normal()",
        "enum Resp { NORMAL, NOT_FOUND, DUPLICATE, LOCKED, NOT_LOCKED, ERROR }",
        "Commit: void commit(), void rollback()  (SpringCommit in production)",
        "BlockerException(String blocker, String evidence)",
        "EquivalenceCase(String name, Map<String,Object> inputs, Map<String,Object> outputs, "
        "Map<String, Map<String, List<Map<String,Object>>>> stores, String raises)  "
        "(stores: store id -> {\"before\": rows, \"after\": rows}; a row maps field names as in the model to values)",
        "EquivalenceResult(Map<String,Object> outputs, Map<String, List<Map<String,Object>>> storesAfter, String raised)",
        "tests only: InMemoryKeyedStore<K, R>(UnaryOperator<R> copy): put(K, R), R get(K), boolean isLocked(K), "
        "boolean anyLocked(), void endOfTask(); InMemoryCommit: List<String> points, onEnd(Runnable)",
        "tests only, per blocker: Recording<Name> implements <Name> (List<List<Object>> calls)"]}


def generated_for(model, item, gen, tgt, ctx):
    want = set()
    for t in item.get("context", {}).get("types", []):
        want.add(ctx.names.get(t.get("id"), ""))
    want.add(ctx.fqn(item["unit"]) + "Storage")
    blockers = model.blockers()
    for c in item.get("context", {}).get("callees", []):
        if c.get("id") in blockers:
            want.add(ctx.blocker_fqn(c["id"]))
    return {fq: g for fq, g in gen.items() if fq in want}


def main(argv=None):
    ap = common.base_args("Bundle for the next work item")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--item")
    ap.add_argument("--step", type=int)
    a = common.parse(ap, argv)
    try:
        st, model = common.load_state(a.repo)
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
    tgt, ctx = tg.target(model, item, st, repo)
    gen = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    obls = obligations(model, item, tg.bindings(repo))
    guides = {lk: model.guide_for(lk) for lk in item.get("context", {}).get("plugin_kinds", [])}
    bundle = {"status": "ITEM", "step": steps[item["id"]], "steps": len(model.order["steps"]),
              "item": item, "target": tgt, "guides": guides,
              "signatures": signatures(model, item, done, gen, tgt, ctx),
              "generated": generated_for(model, item, gen, tgt, ctx),
              "support": support_api(st["package"]),
              "obligations": obls, "contract": CONTRACT,
              "answer_template": answer_template(model, st, item, tgt, obls)}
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


if __name__ == "__main__":
    sys.exit(main())
