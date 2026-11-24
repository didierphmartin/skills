"""The place step of every converter: check one item's answer, file it with provenance, assemble split units.

  place.py --repo <dir> -i /scratch/answer.json [--mode chat|workflow]

Every problem is listed at once (exit 1: fix them all in one revision). On success the files get the provenance
header, .convert/items/<item>.json records what later items may call, and a unit written in parts is assembled
into one class when its last part lands (part 1 first).
Exit 0 · 1 checks failed · 2 unreadable.
"""
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import core_common as common
from core_common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail
from core_obligations import obligations, routines_in_scope

def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def contains(T, code_tokens: list, needle: str) -> bool:
    """The needle's tokens occur contiguously in the code's tokens (comments and layout are not tokens; a string is
    one token, so a call written in a comment or inside a string does not count)."""
    n = T.code_tokens(needle)
    return bool(n) and any(code_tokens[i:i + len(n)] == n for i in range(len(code_tokens) - len(n) + 1))


def mark(T):
    return f"{T.COMMENT} {T.SKILL}:"


def covers(T, oid=""):
    return f"{T.COMMENT} covers: {oid}"


def provenance_header(T, items, units, evidence, st):
    ev = ", ".join(sorted(set(evidence))) or "none"
    return (f"{mark(T)} items {', '.join(items)}; units {', '.join(units)}; evidence {ev}; "
            f"model {st['index_id']}@{st['index_version']}")


def oracle_replaces_equivalence(model, unit, T) -> bool:
    """A batch main program converted onto a runtime is checked against the oracle's recorded runs (the oracle
    cases test), a request-run unit by its request cases through the generated handlers; neither through the
    generic equivalence adapter."""
    if common.request_unit(T, unit):
        return True
    if T is None or not getattr(T, "BATCH_SIGNATURE", None):
        return False
    if not common.runtime_platform(T, model.model.get("languages"))["stores"]:
        return False
    return any(st["unit"] == unit.get("id") and "batch" in st["kinds"] for st in model.starts()[0])


def needs_equivalence(model, item, unit, T=None):
    if oracle_replaces_equivalence(model, unit, T):
        return False
    obs = unit.get("observable") or {}
    if not (obs.get("inputs") or obs.get("outputs") or obs.get("effects")):
        return False
    if item.get("covers") == "whole":
        return True
    entry = set((unit.get("interface") or {}).get("entry") or [])
    if not entry and unit.get("routines"):
        entry = {unit["routines"][0]["id"]}
    return any(c.get("routine") in entry for c in item.get("covers", []))


def check(model, st, repo, item, ans, tgt, obls, done, gen, T):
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
            sk = (tgt.get("skeletons") or {}).get(uid) or tgt.get("skeleton")
            errs += [f"{where}: {e}" for e in T.check_members(mem, name, sk)]
            texts.append((where, mem, True))
        if ans.get("code"):
            errs.append("code: not allowed for a part; put the members in `members`")
        errs += T.check_imports(ans.get("imports", []) or [])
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
            errs += T.check_code(p, t, u)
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
        rule = T.test_path_rule(p, tgt["test_dir"])
        if rule:
            errs.append(rule)
        texts.append((p, t.get("text", ""), False))
    for t in ans.get("support") or []:
        p = t.get("path", "")
        rule = T.support_path_rule(p, tgt["test_dir"])
        if rule:
            errs.append(rule)
        texts.append((p, t.get("text", ""), False))
    eq = ans.get("equivalence")
    if needs_equivalence(model, item, unit, T):
        spec = T.equivalence_answer(tgt["units"][0]["name"], tgt["test_dir"], st["package"])
        want_p = spec["path"]
        if not eq:
            errs.append(f"equivalence: missing — write {want_p} with "
                        f"`{spec['required']}` (the unit's observable has inputs)")
        else:
            if eq.get("path") != want_p:
                errs.append(f"equivalence: path must be {want_p}")
            if spec["required"] not in (eq.get("text") or ""):
                errs.append(f"equivalence: must define `{spec['required']}`")
    if eq:
        texts.append((eq.get("path", "equivalence"), eq.get("text", ""), False))
    for where, t, _ in texts:
        if mark(T) in t:
            errs.append(f"{where}: remove the `{mark(T)}` comment — the script writes provenance")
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
        if o["test_required"] and not reported and covers(T, oid) not in test_text:
            errs.append(f"tests: no test contains `{covers(T, oid)}`")
    main_tokens, unread = read_main(T, texts)
    errs += unread
    sigs = ans.get("signatures")
    if not isinstance(sigs, list):
        errs.append("signatures: must be a list (empty when nothing can be called)")
        sigs = []
    for s in sigs:
        if not contains(T, main_tokens, s):
            errs.append(f"signatures: {s!r} does not occur in the code as written")
    for o in obls:
        reported = any((r.get("id") or r.get("what")) == o["id"] for r in ans.get("reported") or [])
        if o["category"] == "entry" and not reported and not any(norm(x) == norm(T.ENTRY_SIGNATURE) for x in sigs):
            errs.append(f"{o['id']}: write `{T.ENTRY_SIGNATURE}` and list it in `signatures`")
        if o["category"] == "batch-entry" and not reported \
                and not any(norm(x) == norm(T.BATCH_SIGNATURE) for x in sigs):
            errs.append(f"{o['id']}: write `{T.BATCH_SIGNATURE}` and list it in `signatures`")
        if o.get("signature") and not reported and not any(norm(x) == norm(o["signature"]) for x in sigs):
            errs.append(f"{o['id']}: write `{o['signature']}` and list it in `signatures`")
    for o in obls:
        if o.get("must_report") and not any((r.get("id") or r.get("what")) == o["id"]
                                            for r in ans.get("reported") or []):
            errs.append(f"obligations: {o['id']} must be in `reported`, never written ({o['text']})")
    for o in obls:
        if o.get("call") and not contains(T, main_tokens, o["call"]):
            errs.append(f"obligations: {o['id']} call missing or changed (write exactly `{o['call']}`)")
    binds = common.bindings(repo, model, T)
    for o in obls:
        if o["category"] == "binding":
            b = (ans.get("bindings") or {}).get(o["element"])
            if not b or not b.get("record") or not b.get("key"):
                errs.append(f"bindings: {o['element']} needs {{record: <type id>, key: <{T.NAME} type>}}")
            elif b["record"] not in model.types and b["record"] not in model.units:
                errs.append(f"bindings: {o['element']} record {b['record']!r} is not a type id of the model")
    for sid, b in (ans.get("bindings") or {}).items():
        if sid in binds and binds[sid] != b:
            errs.append(f"bindings: {sid} is already bound to {binds[sid]}; use the same")
    return errs


def read_main(T, texts):
    """(tokens, errors) of the main texts, each tokenized on its own (one unreadable text does not hide the calls of
    the others): `<where>: code not readable after line <n>` for each text that stops early."""
    tokens, errs = [], []
    for where, t, main in texts:
        if main:
            stop = []
            tokens += T.code_tokens(t, stop)
            if stop:
                errs.append(f"{where}: code not readable after line {stop[0]}")
    return tokens, errs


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


def assemble(T, model, st, repo, unit, ctx):
    """Write the class of a unit converted in parts, once every part is placed. Returns the path or None."""
    order = model.unit_parts(unit["id"])
    pdir = common.state_dir(repo) / "parts" / common.safe(unit["id"])
    parts = [common.read_json_file(pdir / (common.safe(i) + ".json")) for i in order]
    if any(p is None for p in parts):
        return None
    sk = T.skeleton(model, unit, ctx, common.bindings(repo, model, T))
    rel, text = T.assemble_text(model, st, unit, ctx, parts, sk, order)
    header = provenance_header(T, order, [unit["id"]], [e for p in parts for e in p["evidence"]], st)
    write_file(repo, rel, with_header(header, text))
    common.append_jsonl(common.state_dir(repo) / "provenance.jsonl",
                        {"file": rel, "items": order, "units": [unit["id"]],
                         "evidence": sorted({e for p in parts for e in p["evidence"]}),
                         "index_id": st["index_id"], "index_version": st["index_version"]})
    return rel


def pending_parts(model, repo) -> list:
    """Units converted in parts with some parts placed and others not: their class does not exist yet, so the
    project cannot compile until the last part is placed."""
    out = []
    for uid in model.units:
        order = model.unit_parts(uid)
        if len(order) < 2:
            continue
        pdir = common.state_dir(repo) / "parts" / common.safe(uid)
        have = sum((pdir / (common.safe(i) + ".json")).exists() for i in order)
        if 0 < have < len(order):
            out.append(uid)
    return out


def touched_paths(ans, tgt) -> list:
    """What placing this answer can write: its files and the assembled class of its units (.convert is kept whole)."""
    paths = [str(c.get("path", "")) for c in list(ans.get("code") or []) + list(ans.get("tests") or [])
             + list(ans.get("support") or []) + ([ans["equivalence"]] if isinstance(ans.get("equivalence"), dict) else [])]
    paths += [u["path"] for u in tgt["units"] if u.get("path")]
    return [x for x in paths if x]


def snapshot(repo: Path, paths) -> Path:
    """A copy of what this placement can change (.convert and `paths`), to restore when it is rejected."""
    dst = Path(tempfile.mkdtemp(prefix="convert-place-")) / "repo"
    dst.mkdir(parents=True)
    if (repo / common.STATE).is_dir():
        shutil.copytree(repo / common.STATE, dst / common.STATE, symlinks=True)
    for rel in paths:
        src = repo / rel
        if src.is_file() and not src.is_symlink():
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / rel)
    return dst


def restore(repo: Path, snap: Path, paths):
    """Puts back exactly what snapshot() kept: .convert as it was, each path as it was (or absent)."""
    state = repo / common.STATE
    if state.is_symlink() or state.is_file():
        state.unlink()
    elif state.is_dir():
        shutil.rmtree(state)
    if (snap / common.STATE).is_dir():
        shutil.copytree(snap / common.STATE, state, symlinks=True)
    for rel in paths:
        cur, old = repo / rel, snap / rel
        if old.is_file():
            cur.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old, cur)
        elif cur.is_file() or cur.is_symlink():
            cur.unlink()

def report_item(T, a):
    """place.py --report <item> --why <text>: the item is given up on; next.py goes on without it, finish lists it."""
    try:
        st, model = common.load_state(a.repo, T)
    except (Unreadable, Refused) as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: {e}")
    if a.report not in model.items:
        fail(EXIT_CHECKS, f"INVALID: {a.report!r} is not an item of this model")
    if not (a.why or "").strip():
        fail(EXIT_CHECKS, "INVALID: --report needs --why <why the item is given up on>")
    repo = Path(a.repo)
    if a.report in common.done_items(repo):
        fail(EXIT_CHECKS, f"INVALID: {a.report} is placed already")
    rep = common.reported_items(repo)
    rep[a.report] = {"why": a.why.strip(), "at": common.now()}
    common.write_json_file(common.state_dir(repo) / "reported.json", rep)
    log = common.Log(repo, st["run_id"], a.mode)
    log.event("place", item=a.report, status="REPORTED", why=a.why.strip())
    log.say(f"Reported {a.report}: {a.why.strip()} — next.py goes on without it")
    if a.mode == "workflow":
        log.terse(f"REPORTED {a.report}")
    return 0


def main(T, argv=None):
    ap = common.base_args("Check and place one item's answer")
    ap.add_argument("--repo", required=True)
    ap.add_argument("-i", "--input")
    ap.add_argument("--report", metavar="ITEM", help="give up on this item: record it as reported (with --why)")
    ap.add_argument("--why")
    a = common.parse(ap, argv)
    if a.report:
        return report_item(T, a)
    if not a.input:
        fail(EXIT_UNREADABLE, "UNREADABLE: -i <answer.json> is missing (or --report <item> --why <text>)")
    try:
        st, model = common.load_state(a.repo, T)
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
    tgt, ctx = common.target(model, item, st, repo, T)
    obls = obligations(model, item, common.bindings(repo, model, T), st.get("start"), T)
    done = common.done_items(repo)
    gen = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    errs = check(model, st, repo, item, ans, tgt, obls, done, gen, T)
    if errs:
        log.event("place", item=iid, status="INVALID", errors=errs)
        fail(EXIT_CHECKS, [f"INVALID {iid}: {len(errs)} problem(s) — fix all of them, then run place.py again"]
             + [f"- {e}" for e in errs])

    paths = touched_paths(ans, tgt)
    snap = snapshot(repo, paths)
    try:
        return _place(T, a, repo, st, model, log, item, iid, ans, tgt, ctx, obls, snap, paths)
    except SystemExit:
        raise                  # a rejection: _place restored the repository already
    except BaseException:
        try:
            restore(repo, snap, paths)
            shutil.rmtree(snap.parent, ignore_errors=True)
        except Exception as e:
            print(f"place.py stopped and could not restore {repo}: {e}; the copy taken before is in {snap}",
                  file=sys.stderr)
        raise


def _place(T, a, repo, st, model, log, item, iid, ans, tgt, ctx, obls, snap, paths):
    unit = model.units[item["unit"]]
    evidence = set(item.get("evidence", []))
    for _, r in routines_in_scope(model, item):
        evidence.update(common.all_evidence(r))
    units = [u["id"] for u in tgt["units"]]
    header = provenance_header(T, [iid], units, evidence, st)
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
        "bindings": ans.get("bindings", {}), "tokens": cost, "placed": common.now(),
        "bundle_hash": (common.read_json_file(common.state_dir(repo) / "bundles" / (common.safe(iid) + ".json"), {})
                        or {}).get("hash")})
    rep = common.reported_items(repo)
    if iid in rep:
        rep.pop(iid)
        common.write_json_file(common.state_dir(repo) / "reported.json", rep)
    if tgt["part"]:
        for u in tgt["units"]:
            a_path = assemble(T, model, st, repo, model.units[u["id"]], ctx)
            if a_path:
                assembled.append(a_path)
        if assembled:
            led = common.read_json_file(common.ledger_path(repo, iid))
            led["files"] += assembled
            common.write_json_file(common.ledger_path(repo, iid), led)
    own = set(files) | set(assembled)
    if any(u["id"] in pending_parts(model, repo) for u in tgt["units"]):
        compiled, cerrs = "skipped", []        # this item's own unit is still being assembled: no class to compile yet
    else:
        compiled, cerrs = T.compile_check(repo)
    elsewhere = []
    if compiled == "failed" and cerrs and not any(e.split(":", 1)[0] in own for e in cerrs) \
            and all(":" in e for e in cerrs):
        # only files other items placed fail (a unit still being assembled, an earlier mistake): not this item's to fix
        compiled, elsewhere = "others", cerrs
    if compiled == "failed":
        restore(repo, snap, paths)
        shutil.rmtree(snap.parent, ignore_errors=True)
        log.event("place", item=iid, status="INVALID", errors=cerrs)
        fail(EXIT_CHECKS, [f"INVALID {iid}: {len(cerrs)} compile error(s) — fix all of them, then run place.py again"]
             + [f"- compile: {e}" for e in cerrs])
    shutil.rmtree(snap.parent, ignore_errors=True)
    done_n = len(common.done_items(repo))
    tests_n = sum(1 for o in obls if o["test_required"])
    part = f" part {tgt['part']['n']}/{tgt['part']['of']}" if tgt["part"] else ""
    msg = (f"✓ {iid} · {unit['name']}{part} · {len(obls)} obligations, {tests_n} tested, "
           f"{len(ans.get('reported') or [])} reported · {done_n}/{len(model.items)} items done · compile {compiled}")
    for a_path in assembled:
        msg += f"\n  assembled {a_path}"
    for r in ans.get("reported") or []:
        msg += f"\n  reported: {r.get('id') or r.get('what')} — {r.get('why')}"
    for e in elsewhere:
        msg += f"\n  compile error in a file of another item (not this item's to fix): {e}"
    log.event("place", item=iid, status="PLACED", files=files, assembled=assembled, tokens=cost)
    log.say(msg)
    if a.mode == "workflow":
        log.terse(f"PLACED {iid} done={done_n}/{len(model.items)} compile={compiled}"
                  + (f" assembled={','.join(assembled)}" if assembled else ""))
    return 0

