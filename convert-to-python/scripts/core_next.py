"""The next step of every converter: the bundle for the next work item, everything one translation needs.

  next.py --repo <dir> [--item <id>] [--step <n>] [--all-in-step] [--prefix <file>] [--mode chat|workflow]

Prints JSON with "status": ITEM (the bundle, with its "hash"), STEP (--all-in-step: every ready bundle of the lowest
pending step), PREFIX (--prefix: the fixed prompt part written to a file), ALL_DONE, STEP_DONE, WAITING (pending
items listed), ALREADY_DONE, BUDGET_REACHED. Reported items count as resolved. In chat mode a one-line summary comes
first. Exit 0 · 1 refused · 2 unreadable.
"""
import json
import re
import sys
from pathlib import Path

import core_common as common
from core_common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail
from core_obligations import obligations
from core_place import needs_equivalence

def emit(mode, data, summary=None):
    if mode == "chat" and summary:
        print(summary)
    # a workflow node's model reads it as a tool result: no indentation (it is input tokens); chat shows it indented
    print(json.dumps(data, ensure_ascii=False, separators=(",", ":")) if mode == "workflow"
          else json.dumps(data, ensure_ascii=False, indent=1))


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


_DESC = re.compile(r" (\([^()]*\))( \[[^\]]*\])?$")


def compact_generated(gen, T, repeat=10):
    """The bundle's generated classes as the model reads them: each api compacted by the target (T.compact_api, when
    it has one), and a description repeated in `repeat` lines or more across them written once: its lines carry a mark
    (†1, †2, ...) and the notes ({mark: text}) give it. The generated records themselves are not changed."""
    fold = getattr(T, "compact_api", None)
    out = {fq: dict(g, api=fold(g.get("api") or []) if fold else list(g.get("api") or [])) for fq, g in gen.items()}
    seen = {}
    for g in out.values():
        for a in g["api"]:
            if m := _DESC.search(a):
                seen[m[1]] = seen.get(m[1], 0) + 1
    ranked = sorted(seen.items(), key=lambda kv: -kv[1])
    marks = {d: f"†{i}" for i, (d, n) in enumerate(ranked, 1) if n >= repeat}
    for g in out.values():
        g["api"] = [_DESC.sub(lambda m: f" {marks[m[1]]}{m[2] or ''}", a) if (m := _DESC.search(a)) and m[1] in marks
                    else a for a in g["api"]]
    return out, {mark: d[1:-1] for d, mark in marks.items()}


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


def platform_values(T, model, st, item):
    """The platform values the item's routines compare against (routine `platform_values`, schema 0.6), each with the
    runtime constant to write for it (`write`; null when the runtime has none): {note, values}, or None."""
    from core_obligations import routines_in_scope
    if T is None or not getattr(T, "cics_value", None):
        return None
    seen = {}
    for _, r in routines_in_scope(model, item):
        for x in r.get("platform_values") or []:
            e = seen.setdefault(x.get("name"), {"name": x.get("name"), "value": x.get("value"), "lines": [],
                                                "write": T.cics_value(x)})
            if x.get("line") not in e["lines"]:
                e["lines"].append(x.get("line"))
    if not seen:
        return None
    runtime = ", ".join(r["package"] for r in T.runtime_info(st["package"], model)) or "the runtime"
    return {"note": T.cics_text("values", runtime=runtime), "values": list(seen.values())}


def bundle_hash(bundle) -> str:
    """sha256 of the bundle as compact JSON, without its status, step numbers and hash: what the answer depends on."""
    import hashlib
    core = {k: v for k, v in bundle.items() if k not in ("status", "step", "steps", "hash")}
    return hashlib.sha256(json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


def make_bundle(T, model, st, repo, item, steps=None) -> dict:
    """The bundle of one item, with its hash."""
    steps = steps or model.item_step()
    # only the items before it in the conversion order: the same set when the bundle is first built and when it is
    # rebuilt at resume (a later part of the same unit, placed since, does not change it)
    order = model.ordered_items()
    before = set(order[:order.index(item["id"])]) if item["id"] in order else set()
    done = {k: v for k, v in common.done_items(repo).items() if k in before}
    tgt, ctx = common.target(model, item, st, repo, T, before)
    gen = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    obls = obligations(model, item, common.bindings(repo, model, T, before), st.get("start"), T)
    kinds = item.get("context", {}).get("plugin_kinds", [])
    guides = {lk: model.guide_for(lk) for lk in kinds}
    generated, notes = compact_generated(generated_for(T, model, item, gen, tgt, ctx), T)
    bundle = {"status": "ITEM",
              "then": "answer this item, place it, then call next.py again: only ALL_DONE, WAITING or BUDGET_REACHED "
                      "from next.py end the loop; there is no other budget, time or size limit to stop for",
              "step": steps[item["id"]], "steps": len(model.order["steps"]),
              "item": item, "target": tgt, "guides": guides, "guide_general": model.guides_general(kinds),
              "signatures": signatures(model, item, done, gen, tgt, ctx),
              "generated": generated,
              "support": T.support_api(st["package"]), "tests": test_units(model, item),
              "obligations": obls, "contract": T.CONTRACT,
              "answer_template": answer_template(T, model, st, item, tgt, obls), **item_notes(model, item)}
    if notes or getattr(T, "API_LEGEND", None):
        bundle["generated_notes"] = {**({"how to read": T.API_LEGEND} if getattr(T, "API_LEGEND", None) else {}), **notes}
    runtime = T.runtime_info(st["package"], model)
    if runtime:
        bundle["runtime"] = runtime
    values = platform_values(T, model, st, item)
    if values:
        bundle["platform_values"] = values
    bundle["hash"] = bundle_hash(bundle)
    return bundle


def prefix_text(T, model) -> str:
    """The fixed part of every prompt: the skill's body, the answer format, the target reference and the API of the
    runtime the model's languages use. The same bytes for every item and every run (no date, no run id)."""
    skill = Path(T.TEMPLATES).resolve().parent.parent
    body = (skill / "SKILL.md").read_text(encoding="utf-8")
    if body.startswith("---"):
        body = body.split("---", 2)[2].lstrip("\n")
    parts = [body, (skill / "references" / "answer.md").read_text(encoding="utf-8"),
             (skill / "references" / f"{T.NAME}-target.md").read_text(encoding="utf-8")]
    for r in T.runtime_info("<package>", model):
        parts.append((skill / r["api"]).read_text(encoding="utf-8"))
    return "\n\n".join(x.rstrip("\n") for x in parts) + "\n"


def resolved(repo):
    """Items placed or reported: later items do not wait for them."""
    return set(common.done_items(repo)) | set(common.reported_items(repo))


def main(T, argv=None):
    ap = common.base_args("Bundle for the next work item")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--item")
    ap.add_argument("--step", type=int)
    ap.add_argument("--all-in-step", action="store_true",
                    help="every ready item of the lowest pending step, as one document (for a batch API)")
    ap.add_argument("--prefix", help="write the fixed prompt prefix to this file and stop")
    a = common.parse(ap, argv)
    try:
        st, model = common.load_state(a.repo, T)
    except Unreadable as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: {e}")
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    repo = common.Path(a.repo)
    log = common.Log(repo, st["run_id"], a.mode)
    if a.prefix:
        text = prefix_text(T, model)
        Path(a.prefix).write_text(text, encoding="utf-8")
        import hashlib
        emit(a.mode, {"status": "PREFIX", "file": a.prefix, "bytes": len(text.encode("utf-8")),
                      "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}, f"Prefix written to {a.prefix}.")
        return 0
    steps = model.item_step()
    done = common.done_items(repo)
    skip = resolved(repo)
    if a.item:
        if a.item not in model.items:
            fail(EXIT_CHECKS, f"REFUSED: {a.item} is not an item of this model")
        if a.item in done:
            emit(a.mode, {"status": "ALREADY_DONE", "item": a.item})
            return 0
        cand = [a.item]
    else:
        pending = [i for i in model.ordered_items() if i not in skip and (a.step is None or steps[i] == a.step)]
        if not pending:
            status = "STEP_DONE" if a.step else "ALL_DONE"
            log.event("next", status=status)
            emit(a.mode, {"status": status, "done": len(done), "items": len(model.items)},
                 f"{'Step ' + str(a.step) if a.step else 'All'} items done ({len(done)}/{len(model.items)}).")
            return 0
        current = min(steps[i] for i in pending)
        cand = [i for i in pending if steps[i] == current]
    ready = [i for i in cand if all(d in skip for d in model.items[i].get("depends_on", []))]
    if not ready:
        waiting = sorted({d for i in cand for d in model.items[i].get("depends_on", []) if d not in skip})
        log.event("next", status="WAITING", pending=waiting)
        emit(a.mode, {"status": "WAITING", "pending": waiting}, f"Waiting for {', '.join(waiting)}.")
        return 0
    chosen = ready if a.all_in_step else ready[:1]
    budget = st.get("budget")
    bundles = []
    for iid in chosen:
        item = model.items[iid]
        bundle = make_bundle(T, model, st, repo, item, steps)
        if a.item:  # the caller drives the loop: no "call next.py again" (the hash still covers it, as plan.py compares)
            bundle.pop("then", None)
        cost = common.tokens(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")))
        used = common.used_tokens(repo)
        if budget and used + cost > budget:
            if bundles:
                break
            log.event("next", status="BUDGET_REACHED", used=used, next_cost=cost, budget=budget)
            emit(a.mode, {"status": "BUDGET_REACHED", "used": used, "next_cost": cost, "budget": budget},
                 f"Budget reached: {used} tokens used, the next item needs ~{cost}, budget {budget}.")
            return 0
        common.append_jsonl(common.state_dir(repo) / "usage.jsonl", {"item": iid, "kind": "bundle", "tokens": cost})
        common.write_json_file(common.state_dir(repo) / "bundles" / (common.safe(iid) + ".json"), bundle)
        log.event("next", status="ITEM", item=iid, tokens=cost, obligations=len(bundle["obligations"]))
        bundles.append((bundle, cost))
    if a.all_in_step:
        emit(a.mode, {"status": "STEP", "step": bundles[0][0]["step"], "steps": bundles[0][0]["steps"],
                      "bundles": [b for b, _ in bundles]},
             f"Step {bundles[0][0]['step']}/{bundles[0][0]['steps']} · {len(bundles)} item(s) · "
             f"~{sum(c for _, c in bundles)} tokens")
        return 0
    bundle, cost = bundles[0]
    item = bundle["item"]
    unit = model.units[item["unit"]]
    tgt = bundle["target"]
    part = f" part {tgt['part']['n']}/{tgt['part']['of']}" if tgt["part"] else ""
    n_tests = sum(1 for o in bundle["obligations"] if o["test_required"])
    summary = (f"Step {bundle['step']}/{bundle['steps']} · {item['id']} · {unit['name']}{part} · "
               f"{len(bundle['obligations'])} obligations, {n_tests} need a test · ~{cost} tokens")
    emit(a.mode, bundle, summary)
    return 0
