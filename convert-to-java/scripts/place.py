"""place.py — check one item's answer, then file it with provenance, record its ledger, assemble split units.

  place.py --repo <dir> -i /scratch/answer.json [--mode chat|workflow]

Every problem is listed at once (exit 1: fix them all in one revision). On success the Java files get the
provenance header, .convert/items/<item>.json records what later items may call, and a unit written in parts is
assembled into one class when its last part lands (parts in conversion order, callee items first).
Exit 0 · 1 checks failed · 2 unreadable.
"""
import json
import re
import sys
from pathlib import Path

import common
import javagen
import target as tg
from common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail
from obligations import obligations, routines_in_scope

MARK = "// convert-to-java:"
DECL = r"(?:public\s+|protected\s+|abstract\s+|final\s+|sealed\s+|non-sealed\s+|static\s+)*" \
       r"(?:class|interface|enum|record|@interface)\s+{name}\b"


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def provenance_header(items, units, evidence, st):
    ev = ", ".join(sorted(set(evidence))) or "none"
    return (f"{MARK} items {', '.join(items)}; units {', '.join(units)}; evidence {ev}; "
            f"model {st['index_id']}@{st['index_version']}")


def needs_equivalence(model, item, unit):
    obs = unit.get("observable") or {}
    if not (obs.get("inputs") or obs.get("outputs") or obs.get("effects")):
        return False
    if item.get("covers") == "whole":
        return True
    entry = set((unit.get("interface") or {}).get("entry") or [])
    if not entry and unit.get("routines"):
        entry = {unit["routines"][0]["id"]}
    return any(c.get("routine") in entry for c in item.get("covers", []))


def check(model, st, repo, item, ans, tgt, obls, done, gen):
    errs = []
    iid = item["id"]
    if iid in done:
        return [f"ALREADY_DONE: {iid} was placed already"]
    missing = [d for d in item.get("depends_on", []) if d not in done]
    if missing:
        errs.append(f"depends_on not placed yet: {', '.join(missing)} (run next.py)")
    texts = []  # (where, text, is_main)
    unit = model.units[item["unit"]]
    if tgt["part"]:
        for uid, mem in members_by_unit(ans, tgt, errs).items():
            name = next(u["name"] for u in tgt["units"] if u["id"] == uid)
            where = "members" if len(tgt["units"]) == 1 else f"members[{uid}]"
            if not isinstance(mem, str) or not mem.strip():
                errs.append(f"{where}: missing — this item is part {tgt['part']['n']}/{tgt['part']['of']} of "
                            f"{name}: give class members only")
                continue
            if re.search(r"^\s*package\s", mem, re.M):
                errs.append(f"{where}: no package line (the script writes the class)")
            if re.search(DECL.format(name=re.escape(name)), mem):
                errs.append(f"{where}: no declaration of class {name} (the script writes the class)")
            texts.append((where, mem, True))
        if ans.get("code"):
            errs.append("code: not allowed for a part; put the members in `members`")
        for imp in ans.get("imports", []) or []:
            if not re.fullmatch(r"(static\s+)?[A-Za-z_][\w.]*(\.\*)?", str(imp)):
                errs.append(f"imports: {imp!r} is not an import name (write e.g. java.util.Objects)")
    else:
        code = ans.get("code") or []
        want = {u["path"]: u for u in tgt["units"]}
        got = {c.get("path"): c for c in code if isinstance(c, dict)}
        for p in want:
            if p not in got:
                errs.append(f"code: missing file {p}")
        for p, c in got.items():
            if p not in want:
                errs.append(f"code: {p} is not a target of this item (targets: {', '.join(want)})")
                continue
            u = want[p]
            t = c.get("text") or ""
            if not re.search(rf"^\s*package\s+{re.escape(u['package'])}\s*;", t, re.M):
                errs.append(f"{p}: first line must be `package {u['package']};`")
            if not re.search(r"\b" + DECL.format(name=re.escape(u["name"])), t):
                errs.append(f"{p}: must declare {u['name']}")
            texts.append((p, t, True))
    owned = owners(repo, gen)
    for c in list(ans.get("code") or []) + list(ans.get("tests") or []) + list(ans.get("support") or []) \
            + ([ans["equivalence"]] if isinstance(ans.get("equivalence"), dict) else []):
        p = str(c.get("path", ""))
        segs = p.split("/")
        if p.startswith("/") or "\\" in p or any(x in ("", ".", "..") for x in segs):
            errs.append(f"{p}: a path is relative, with no '.', '..' or empty parts")
        elif owned.get(p) not in (None, iid):
            errs.append(f"{p} was written by {owned[p]}: choose another file name")
    tests = ans.get("tests") or []
    for t in tests:
        p = t.get("path", "")
        if not p.startswith(tgt["test_dir"] + "/") or not p.endswith("Test.java"):
            errs.append(f"tests: {p} must be {tgt['test_dir']}/<Name>Test.java")
        texts.append((p, t.get("text", ""), False))
    for t in ans.get("support") or []:
        p = t.get("path", "")
        if not p.startswith(tgt["test_dir"] + "/") or not p.endswith(".java"):
            errs.append(f"support: {p} must be {tgt['test_dir']}/<Name>.java (test helpers only)")
        texts.append((p, t.get("text", ""), False))
    eq = ans.get("equivalence")
    if needs_equivalence(model, item, unit):
        name = tgt["units"][0]["name"] + "Equivalence"
        want_p = f"{tgt['test_dir']}/{name}.java"
        if not eq:
            errs.append(f"equivalence: missing — write {want_p} with "
                        f"`public static EquivalenceResult run(EquivalenceCase c)` (the unit's observable has inputs)")
        else:
            if eq.get("path") != want_p:
                errs.append(f"equivalence: path must be {want_p}")
            if "public static EquivalenceResult run(EquivalenceCase c)" not in (eq.get("text") or ""):
                errs.append("equivalence: must define `public static EquivalenceResult run(EquivalenceCase c)`")
    if eq:
        texts.append((eq.get("path", "equivalence"), eq.get("text", ""), False))
    for where, t, _ in texts:
        if MARK in t:
            errs.append(f"{where}: remove the `{MARK}` comment — the script writes provenance")
    for fq, g in gen.items():
        if g.get("kind") == "blocker":
            stub = g["stub"].rsplit(".", 1)[1]
            for where, t, main in texts:
                if main and re.search(rf"\b{stub}\b", t):
                    errs.append(f"{where}: call blocker {g['source_ids'][0]} through {fq.rsplit('.', 1)[1]}, "
                                f"never its stub")
    ids = {o["id"]: o for o in obls}
    answered = {}
    for o in ans.get("obligations") or []:
        oid = o.get("id")
        if oid not in ids:
            errs.append(f"obligations: unknown id {oid!r}")
        elif not (o.get("how") or "").strip():
            errs.append(f"obligations: {oid} has an empty `how`")
        else:
            answered[oid] = o
    for r in ans.get("reported") or []:
        rid = r.get("id") or r.get("what")
        if rid in ids:
            if not (r.get("why") or "").strip():
                errs.append(f"reported: {rid} needs a `why`")
            answered[rid] = r
    for oid, o in ids.items():
        if oid not in answered:
            errs.append(f"obligations: {oid} not covered ({o['text']}) — answer it or report it")
    test_text = "\n".join(t for _, t, main in texts if not main)
    for oid, o in ids.items():
        reported = any((r.get("id") or r.get("what")) == oid for r in ans.get("reported") or [])
        if o["test_required"] and not reported and f"// covers: {oid}" not in test_text:
            errs.append(f"tests: no test contains `// covers: {oid}`")
    main_text = norm("\n".join(t for _, t, main in texts if main))
    sigs = ans.get("signatures")
    if not isinstance(sigs, list):
        errs.append("signatures: must be a list (empty when nothing can be called)")
        sigs = []
    for s in sigs:
        if norm(s) not in main_text:
            errs.append(f"signatures: {s!r} does not occur in the code as written")
    binds = tg.bindings(repo)
    for o in obls:
        if o["category"] == "binding":
            b = (ans.get("bindings") or {}).get(o["element"])
            if not b or not b.get("record") or not b.get("key"):
                errs.append(f"bindings: {o['element']} needs {{record: <type id>, key: <Java type>}}")
            elif b["record"] not in model.types and b["record"] not in model.units:
                errs.append(f"bindings: {o['element']} record {b['record']!r} is not a type id of the model")
    for sid, b in (ans.get("bindings") or {}).items():
        if sid in binds and binds[sid] != b:
            errs.append(f"bindings: {sid} is already bound to {binds[sid]}; use the same")
    return errs


def members_by_unit(ans, tgt, errs):
    """{unit id: members text}: a string for one unit, an object keyed by unit id for a group."""
    mem = ans.get("members")
    ids = [u["id"] for u in tgt["units"]]
    if len(ids) == 1:
        if isinstance(mem, dict):
            mem = mem.get(ids[0])
        return {ids[0]: mem}
    if not isinstance(mem, dict):
        errs.append(f"members: this item converts {len(ids)} units: give an object {{unit id: members}} for "
                    f"{', '.join(ids)}")
        return {}
    for k in mem:
        if k not in ids:
            errs.append(f"members: {k} is not a unit of this item")
    return {u: mem.get(u) for u in ids}


def owners(repo, gen):
    """Files already written: path -> the item (or 'plan.py') that wrote them."""
    own = {}
    for g in gen.values():
        for f in g.get("files", []):
            own[f] = "plan.py (generated)"
    for led in common.done_items(repo).values():
        for f in led.get("files", []):
            own.setdefault(f, led["item"])
    return own


def write_file(repo: Path, rel: str, text: str):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def with_header(header: str, text: str) -> str:
    return header + "\n" + text.lstrip("\n")


def assemble(model, st, repo, unit, ctx):
    """Write the class of a unit converted in parts, once every part is placed. Returns the path or None."""
    order = model.unit_items(unit["id"])
    pdir = common.state_dir(repo) / "parts" / common.safe(unit["id"])
    parts = [common.read_json_file(pdir / (common.safe(i) + ".json")) for i in order]
    if any(p is None for p in parts):
        return None
    sk = javagen.skeleton(model, unit, ctx, tg.bindings(repo))
    fq = sk["class_fqn"]
    pkg, name = fq.rsplit(".", 1)
    imports = list(dict.fromkeys(javagen.IMPORTS + [f"{st['package']}.support.*"]
                                 + [i for p in parts for i in p.get("imports", [])]))
    lines = [f"package {pkg};", ""] + [f"import {i};" for i in imports] + [""]
    lines.append(f"/** Converted unit {unit['id']} ({unit.get('lang_kind') or unit.get('kind')}), assembled from "
                 f"{', '.join(order)} in conversion order. */")
    decl = sk.get("declaration")
    lines.append((decl["header"] if decl else f"public class {name}") + " {")
    if sk.get("storage_fqn"):
        lines += [f"    /** The unit's data (one instance per run). */",
                  f"    final {sk['storage_fqn']} {sk['storage_field']} = new {sk['storage_fqn']}();"]
    for c in sk["collaborators"]:
        lines.append(f"    private final {c['type']} {c['name']};")
    if sk.get("constructor") and sk["collaborators"]:
        lines.append(f"    {sk['constructor']} {{")
        lines += [f"        this.{c['name']} = {c['name']};" for c in sk["collaborators"]]
        lines.append("    }")
    if sk.get("storage_fqn"):
        lines.append(f"    public {sk['storage_fqn']} storage() {{ return {sk['storage_field']}; }}")
    for n, p in enumerate(parts, 1):
        lines += ["", f"    // ---- part {n}/{len(parts)}: {p['item']} ({', '.join(p['routines'])})"]
        lines += ["    " + x if x.strip() else "" for x in p["members"].strip("\n").splitlines()]
    lines.append("}")
    header = provenance_header(order, [unit["id"]], [e for p in parts for e in p["evidence"]], st)
    rel = tg.java_path(fq)
    write_file(repo, rel, with_header(header, "\n".join(lines)))
    common.append_jsonl(common.state_dir(repo) / "provenance.jsonl",
                        {"file": rel, "items": order, "units": [unit["id"]],
                         "evidence": sorted({e for p in parts for e in p["evidence"]}),
                         "index_id": st["index_id"], "index_version": st["index_version"]})
    return rel


def main(argv=None):
    ap = common.base_args("Check and place one item's answer")
    ap.add_argument("--repo", required=True)
    ap.add_argument("-i", "--input", required=True)
    a = common.parse(ap, argv)
    try:
        st, model = common.load_state(a.repo)
        raw = Path(a.input).read_text(encoding="utf-8")
        ans = json.loads(raw)
    except Unreadable as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: {e}")
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    except (OSError, ValueError) as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: answer {a.input}: {e}")
    repo = Path(a.repo)
    log = common.Log(repo, st["run_id"], a.mode)
    iid = ans.get("item")
    if iid not in model.items:
        fail(EXIT_CHECKS, f"INVALID: answer.item {iid!r} is not an item of this model")
    item = model.items[iid]
    tgt, ctx = tg.target(model, item, st, repo)
    obls = obligations(model, item, tg.bindings(repo))
    done = common.done_items(repo)
    gen = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    errs = check(model, st, repo, item, ans, tgt, obls, done, gen)
    if errs:
        log.event("place", item=iid, status="INVALID", errors=errs)
        fail(EXIT_CHECKS, [f"INVALID {iid}: {len(errs)} problem(s) — fix all of them, then run place.py again"]
             + [f"- {e}" for e in errs])

    unit = model.units[item["unit"]]
    evidence = set(item.get("evidence", []))
    for _, r in routines_in_scope(model, item):
        evidence.update(common.all_evidence(r))
    units = [u["id"] for u in tgt["units"]]
    header = provenance_header([iid], units, evidence, st)
    files = []
    for c in ans.get("code") or []:
        write_file(repo, c["path"], with_header(header, c["text"]))
        files.append(c["path"])
    for t in (ans.get("tests") or []) + (ans.get("support") or []) + ([ans["equivalence"]] if ans.get("equivalence") else []):
        write_file(repo, t["path"], with_header(header, t["text"]))
        files.append(t["path"])
    for f in files:
        common.append_jsonl(common.state_dir(repo) / "provenance.jsonl",
                            {"file": f, "items": [iid], "units": units, "evidence": sorted(evidence),
                             "index_id": st["index_id"], "index_version": st["index_version"]})
    sigs = {}
    for s in ans.get("signatures") or []:
        owner = units[0]
        for c in ans.get("code") or []:
            if norm(s) in norm(c["text"]):
                owner = next(u["id"] for u in tgt["units"] if u["path"] == c["path"])
                break
        sigs.setdefault(owner, []).append(s)
    assembled = []
    if tgt["part"]:
        for uid, mem in members_by_unit(ans, tgt, []).items():
            routines = [r for r in tgt["part"]["routines"] if r.split("#", 1)[0] == uid] or \
                [r["id"] for r in model.units[uid].get("routines", [])]
            common.write_json_file(common.state_dir(repo) / "parts" / common.safe(uid) / (common.safe(iid) + ".json"),
                                   {"item": iid, "n": tgt["part"]["n"], "routines": routines, "members": mem,
                                    "imports": ans.get("imports", []), "evidence": sorted(evidence)})
    cost = common.tokens(json.dumps(ans))
    common.append_jsonl(common.state_dir(repo) / "usage.jsonl", {"item": iid, "kind": "answer", "tokens": cost})
    common.write_json_file(common.ledger_path(repo, iid), {
        "item": iid, "unit": item["unit"], "units": units, "step": model.item_step()[iid], "files": files,
        "signatures": sigs, "obligations": ans.get("obligations", []), "reported": ans.get("reported", []),
        "bindings": ans.get("bindings", {}), "tokens": cost, "placed": common.now()})
    if tgt["part"]:
        for u in tgt["units"]:
            a_path = assemble(model, st, repo, model.units[u["id"]], ctx)
            if a_path:
                assembled.append(a_path)
        if assembled:
            led = common.read_json_file(common.ledger_path(repo, iid))
            led["files"] += assembled
            common.write_json_file(common.ledger_path(repo, iid), led)
    done_n = len(common.done_items(repo))
    tests_n = sum(1 for o in obls if o["test_required"])
    part = f" part {tgt['part']['n']}/{tgt['part']['of']}" if tgt["part"] else ""
    msg = (f"✓ {iid} · {unit['name']}{part} · {len(obls)} obligations, {tests_n} tested, "
           f"{len(ans.get('reported') or [])} reported · {done_n}/{len(model.items)} items done")
    for a_path in assembled:
        msg += f"\n  assembled {a_path}"
    for r in ans.get("reported") or []:
        msg += f"\n  reported: {r.get('id') or r.get('what')} — {r.get('why')}"
    log.event("place", item=iid, status="PLACED", files=files, assembled=assembled, tokens=cost)
    log.say(msg)
    if a.mode == "workflow":
        log.terse(f"PLACED {iid} done={done_n}/{len(model.items)}"
                  + (f" assembled={','.join(assembled)}" if assembled else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
