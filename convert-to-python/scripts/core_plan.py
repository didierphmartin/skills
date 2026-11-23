"""The plan step of every converter: check the model, report what cannot be converted, prepare the repository.

  plan.py --model <export dir> [--repo <git working copy>] [--package <name>] [--budget <tokens>]
          [--start cli|rest|both|none] [--mode chat|workflow]

Reads model.json and order.json, refuses an unknown major schema_version, reports blockers, unmapped kinds and the
guide section of every plug-in kind, then (once) copies the model into <repo>/.convert/model; the target scaffolds
its project and generates the deterministic code: shared record types, unit storage, blocker stubs.
Exit 0 ok · 1 refused (REFUSED / NEED_SETTINGS / MODEL_CHANGED) · 2 unreadable.
"""
import shutil
import sys
import uuid
from pathlib import Path

import core_common as common
from core_common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail

def header(T, ids, evidence, st):
    ev = ", ".join(evidence) if evidence else "none"
    return (f"{T.COMMENT} {T.SKILL}: generated from {', '.join(ids)}; evidence {ev}; "
            f"model {st['index_id']}@{st['index_version']}")


def files_hash(d: Path) -> str:
    """sha256 over the files of a model folder (their relative paths and bytes): what the facts are, whatever the
    index version says. Hidden files (.DS_Store, ...) are not facts."""
    import hashlib
    h = hashlib.sha256()
    d = Path(d)
    hidden = lambda p: any(x.startswith(".") for x in p.relative_to(d).parts)  # noqa: E731
    for f in sorted(p for p in d.rglob("*") if p.is_file() and not hidden(p)):
        h.update(f.relative_to(d).as_posix().encode("utf-8") + b"\0")
        h.update(f.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def resume(T, m, st, repo, old_version) -> list:
    """After re-planning with a new export of the same system: a placed item stays placed when its bundle has the
    same hash as when it was placed; any other is dropped (its ledger, parts and files) and is converted again.
    Items are checked in conversion order, so an item whose dependency was dropped gets a new bundle too."""
    from core_next import make_bundle
    sd = common.state_dir(repo)
    kept, redo = [], []
    order = {iid: n for n, iid in enumerate(m.ordered_items())}
    for iid, led in sorted(common.done_items(repo).items(), key=lambda kv: order.get(kv[0], -1)):
        same = iid in m.items and led.get("bundle_hash") and \
            make_bundle(T, m, st, repo, m.items[iid])["hash"] == led["bundle_hash"]
        if same:
            kept.append(iid)
            continue
        redo.append(iid)
        for f in led.get("files") or []:
            if (repo / f).is_file():
                (repo / f).unlink()
        unit = led.get("unit")
        part = sd / "parts" / common.safe(unit or "") / (common.safe(iid) + ".json")
        if unit and part.exists():
            part.unlink()
        common.ledger_path(repo, iid).unlink()
    return [f"Resumed from {st['index_id']}@{old_version}: kept {len(kept)} placed item(s) whose bundle is unchanged; "
            f"{len(redo)} to convert again" + (f": {', '.join(redo)}" if redo else ""),
            {"kept": len(kept), "redo": len(redo)}]


def main(T, argv=None):
    ap = common.base_args("Check a model and prepare the output repository")
    ap.add_argument("--model")
    ap.add_argument("--repo")
    ap.add_argument("--package")
    ap.add_argument("--budget", type=int)
    ap.add_argument("--start", choices=common.START_VALUES)
    ap.add_argument("--cases", help="the oracle's cases of this system (one folder per program); none: no oracle tests")
    a = common.parse(ap, argv)
    if not a.model:
        fail(EXIT_CHECKS, "NEED_SETTINGS: --model <export folder> is missing (where codemap exported the model)")
    try:
        m = common.load_model(a.model)
        warnings = common.check_version(m.model.get("schema_version", ""))
    except Unreadable as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: {e}")
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    mm = m.model
    bad = a.package and T.check_package(a.package)
    if bad:
        fail(EXIT_CHECKS, f"REFUSED: {bad}")
    if not a.repo:
        if a.mode == "workflow":
            fail(EXIT_CHECKS, "NEED_SETTINGS: --repo <output Git working copy> is missing")
        a.repo = f"/outputs/convert/{common.safe(mm['index_id'])}-{T.NAME}"
    try:
        repo = common.resolve_repo(a.repo, m)
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    sd = common.state_dir(repo)
    st = common.read_json_file(sd / "state.json")
    if a.cases:
        if a.cases != "none" and not Path(a.cases).is_dir():
            fail(EXIT_UNREADABLE, f"UNREADABLE: --cases {a.cases} is not a folder")
        common.set_cases(repo, None if a.cases == "none" else str(Path(a.cases).resolve()))
    starts, unknown_starts = m.starts()
    start = a.start or (st or {}).get("start")
    if not start:
        if not starts:
            start = "none"
        elif a.mode == "chat":
            fail(EXIT_CHECKS, ["NEED_SETTINGS start: the model says the application is started from "
                               + ", ".join(f"{x['unit']} ({', '.join(x['kinds'])})" for x in starts)
                               + ". Ask the user how the converted code should be started: cli, rest, both, none "
                               "(cli: a command per unit; rest: an HTTP endpoint per unit; both; none: a library).",
                               "Then run plan.py again with --start <value>."])
        else:
            start = "both"
    try:
        common.check_target(st, repo, T)
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    resumed_from = None
    if st and st["index_id"] != mm["index_id"]:
        fail(EXIT_CHECKS, [f"MODEL_CHANGED: {repo} was converted from {st['index_id']}@{st['index_version']}, "
                           f"this model is {mm['index_id']}@{mm['index_version']} (another system).",
                           "Use a new output repository, or remove its .convert folder to start over."])
    if st and T.check_package(st["package"]):
        fail(EXIT_CHECKS, [f"REFUSED: {repo} was planned by an older converter with the package {st['package']}, "
                           f"which is not a valid {T.NAME} package, so its code cannot build.",
                           "Use a new output repository, or remove its .convert folder (and the code it generated) "
                           "to start over."])
    # the kept copy of the model differs from this export although the version is the same: the export was made
    # again from the same sources (same index version, the source hash) by a model builder that found other facts
    facts_changed = bool(st) and st["index_version"] == mm["index_version"] \
        and (sd / "model" / "model.json").exists() and Path(m.dir).resolve() != (sd / "model").resolve() \
        and files_hash(m.dir) != files_hash(sd / "model")
    if st and (st["index_version"] != mm["index_version"] or st.get("schema_version") != mm["schema_version"]
               or facts_changed or any(not led.get("bundle_hash") for led in common.done_items(repo).values())):
        # the same system exported again, a new schema, changed facts, or items placed by an older converter:
        # re-plan, keeping the items whose bundle did not change
        resumed_from = st["index_version"] + ("" if st.get("schema_version") == mm["schema_version"]
                                              else f" (schema {st.get('schema_version')})")
        if facts_changed:
            warnings = warnings + [f"Model files changed: this export of {mm['index_id']}@{mm['index_version']} "
                                   f"differs from the copy kept in {sd / 'model'} although its version is the same; "
                                   "the copy is replaced and every placed item checked against the new facts."]
        shutil.rmtree(sd / "model", ignore_errors=True)
        st["index_version"] = mm["index_version"]
        st["schema_version"] = mm["schema_version"]
    if not st:
        st = {"index_id": mm["index_id"], "index_version": mm["index_version"],
              "schema_version": mm["schema_version"], "package": a.package or T.default_package(mm["index_id"]),
              "run_id": common.now().replace(":", "").replace("-", "") + "-" + uuid.uuid4().hex[:6],
              "created": common.now(), "budget": a.budget}
    elif a.budget is not None:
        st["budget"] = a.budget
    st["start"] = start
    st.setdefault("target", T.NAME)
    repo.mkdir(parents=True, exist_ok=True)
    if not (sd / "model" / "model.json").exists():
        shutil.copytree(m.dir, sd / "model", dirs_exist_ok=True)
    common.write_json_file(sd / "state.json", st)
    log = common.Log(repo, st["run_id"], a.mode)

    T.scaffold(repo, st, m)
    old = common.read_json_file(sd / "generated.json", {})
    hdr = lambda ids, ev: header(T, ids, ev, st)  # noqa: E731
    gen, notes = T.generate(repo, m, st, hdr)
    # a unit run once per request is started by its request handler (finish), not by a start point
    started = [x for x in starts if not common.command_unit(m.units[x["unit"]])] if start != "none" else []
    gen.update(T.start_points(repo, st, m, T.make_ctx(st["package"], m), started, hdr))
    keep = {f for g in gen.values() for f in g.get("files", [])}
    for g in old.values():
        for f in g.get("files", []):
            if g.get("kind") == "start" and f not in keep and (repo / f).is_file():
                (repo / f).unlink()
    common.write_json_file(sd / "generated.json", gen)
    resume_lines = resume(T, m, st, repo, resumed_from) if resumed_from else []
    resumed = resume_lines.pop() if resume_lines else None

    steps = m.order["steps"]
    blockers = m.order.get("blockers", [])
    unmapped = [(lang, u) for lang, c in mm.get("coverage", {}).items() for u in c.get("unmapped", [])]
    kinds = []
    for k in mm.get("plugin_kinds", []):
        found = m.guide_for(k["lang_kind"]) is not None
        kinds.append((k["lang_kind"], k.get("maps_to"), found))

    lines = [f"Model {mm['index_id']}@{mm['index_version']}, schema {mm['schema_version']}",
             f"Repository: {repo}  (package {st['package']})",
             f"Steps: {len(steps)} (" + ", ".join(f"step {s['n']}: {len(s['items'])} item(s)" for s in steps) + ")"]
    lines += warnings + resume_lines
    if blockers:
        for b in blockers:
            lines.append(f"Blockers: {b['unit']} — {b.get('reason', '')} ({', '.join(b.get('evidence', []))}); "
                         f"stubbed, never invented")
    else:
        lines.append("Blockers: none")
    eps = m.entry_points()
    for e in eps:
        kinds_ = ", ".join(sorted({x.get("start", "other") for x in e.get("starts") or []})) or "start not stated"
        lines.append(f"Entry points: {e['unit']} ({e['runnable']}, {kinds_}) — {e.get('run_as', '')}")
    if not eps:
        lines.append("Entry points: none (a library)")
    for uid in unknown_starts:
        lines.append(f"Entry points: {uid}: start routine unknown — no start point (reported; the model names "
                     f"neither a start routine nor a single public routine)")
    lines.append(f"Start: {start}" + ("" if start == "none" or starts else " (nothing to start: a library)"))
    if unmapped:
        for lang, u in unmapped:
            lines.append(f"Unmapped ({lang}): {u if isinstance(u, str) else u.get('kind', u)}")
    else:
        lines.append("Unmapped: none")
    for lk, to, found in kinds:
        lines.append(f"  {lk} → {to}: guide {'✓' if found else 'missing (reported, never guessed)'}")
    for n in notes:
        lines.append(f"Not generated: {n}")
    for line in lines:
        log.event("plan", line=line)
    log.say("\n".join(lines))
    if a.mode == "workflow":
        log.terse(f"PLAN ok steps={len(steps)} items={len(m.items)} blockers={len(blockers)} "
                  f"unmapped={len(unmapped)} kinds_without_guide={sum(1 for k in kinds if not k[2])} start={start} "
                  + (f"resumed=kept:{resumed['kept']},redo:{resumed['redo']} " if resumed else "") + f"log={log.md}")
    return 0

