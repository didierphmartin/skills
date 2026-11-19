"""plan.py — check the model, report what cannot be converted, and prepare the output repository.

  plan.py --model <export dir> [--repo <git working copy>] [--package <java.pkg>] [--budget <tokens>]
          [--mode chat|workflow]

Reads model.json and order.json, refuses an unknown major schema_version, reports blockers, unmapped kinds and the
guide section of every plug-in kind, then (once) copies the model into <repo>/.convert/model, scaffolds a Maven
project and generates the deterministic classes: shared record types, unit storage classes, blocker stubs.
Exit 0 ok · 1 refused (REFUSED / NEED_SETTINGS / MODEL_CHANGED) · 2 unreadable.
"""
import shutil
import sys
import uuid
from pathlib import Path

import common
import javagen
from common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail

TEMPLATES = Path(__file__).resolve().parent / "templates"


def header(ids, evidence, st):
    ev = ", ".join(evidence) if evidence else "none"
    return (f"// convert-to-java: generated from {', '.join(ids)}; evidence {ev}; "
            f"model {st['index_id']}@{st['index_version']}")


def write(repo: Path, rel: str, text: str):
    if rel.startswith("test:"):
        p = repo / "src/test/java" / rel[5:]
    else:
        p = repo / "src/main/java" / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def scaffold(repo: Path, st):
    pkg = st["package"]
    pkg_path = pkg.replace(".", "/")
    pom = repo / "pom.xml"
    if not pom.exists():
        txt = (TEMPLATES / "pom.xml").read_text()
        txt = (txt.replace("@PKG@", pkg).replace("@ARTIFACT@", f"{common.safe(st['index_id'])}-java")
               .replace("@INDEX_ID@", st["index_id"]).replace("@INDEX_VERSION@", st["index_version"]))
        pom.write_text(txt)
    gi = repo / ".gitignore"
    have = gi.read_text().splitlines() if gi.exists() else []
    add = [x for x in (TEMPLATES / "gitignore").read_text().splitlines() if x and x not in have]
    if add:
        gi.write_text("\n".join(have + add) + "\n")
    write(repo, f"{pkg_path}/Application.java", (TEMPLATES / "Application.java").read_text().replace("@PKG@", pkg))
    for f in sorted((TEMPLATES / "support").glob("*.java")):
        write(repo, f"{pkg_path}/support/{f.name}", f.read_text().replace("@PKG@", pkg))


def generate(repo: Path, m, st):
    ctx = javagen.TypeCtx(st["package"], m)
    gen, notes = {}, []
    for tid, t in m.types.items():
        fq = ctx.fqn(tid)
        pkg, name = fq.rsplit(".", 1)
        src, api, n = javagen.record_class(name, t["fields"], pkg, header([tid], common.all_evidence(t), st), ctx)
        rel = fq.replace(".", "/") + ".java"
        write(repo, rel, src)
        gen[fq] = {"kind": "type", "source_ids": [tid], "api": api, "files": ["src/main/java/" + rel]}
        notes += n
    for uid, u in m.units.items():
        if u.get("kind") == "module" and u.get("fields"):
            fq = ctx.fqn(uid) + "Storage"
            pkg, name = fq.rsplit(".", 1)
            ev = common.all_evidence(u["fields"])
            src, api, n = javagen.record_class(name, u["fields"], pkg, header([uid], ev, st), ctx)
            rel = fq.replace(".", "/") + ".java"
            write(repo, rel, src)
            gen[fq] = {"kind": "storage", "source_ids": [uid], "api": api, "files": ["src/main/java/" + rel]}
            notes += n
    for bid in m.blockers():
        files, api, n = javagen.blocker_files(m, bid, ctx, header([bid], m.blockers()[bid].get("evidence", []), st))
        notes += n
        paths = []
        for rel, src in files.items():
            write(repo, rel, src)
            paths.append(("src/test/java/" + rel[5:]) if rel.startswith("test:") else "src/main/java/" + rel)
        bq = ctx.blocker_fqn(bid)
        gen[bq] = {"kind": "blocker", "source_ids": [bid], "api": api, "files": paths, "stub": bq + "Stub",
                   "fake": bq.rsplit(".", 1)[0] + ".Recording" + bq.rsplit(".", 1)[1]}
    common.write_json_file(common.state_dir(repo) / "generated.json", gen)
    return notes


def main(argv=None):
    ap = common.base_args("Check a model and prepare the output repository")
    ap.add_argument("--model")
    ap.add_argument("--repo")
    ap.add_argument("--package")
    ap.add_argument("--budget", type=int)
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
    if not a.repo:
        if a.mode == "workflow":
            fail(EXIT_CHECKS, "NEED_SETTINGS: --repo <output Git working copy> is missing")
        a.repo = f"/outputs/convert/{common.safe(mm['index_id'])}-java"
    try:
        repo = common.resolve_repo(a.repo, m)
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    sd = common.state_dir(repo)
    st = common.read_json_file(sd / "state.json")
    if st and (st["index_id"], st["index_version"]) != (mm["index_id"], mm["index_version"]):
        fail(EXIT_CHECKS, [f"MODEL_CHANGED: {repo} was converted from {st['index_id']}@{st['index_version']}, "
                           f"this model is {mm['index_id']}@{mm['index_version']}.",
                           "Use a new output repository, or remove its .convert folder to start over."])
    if not st:
        st = {"index_id": mm["index_id"], "index_version": mm["index_version"],
              "schema_version": mm["schema_version"], "package": a.package or common.default_package(mm["index_id"]),
              "run_id": common.now().replace(":", "").replace("-", "") + "-" + uuid.uuid4().hex[:6],
              "created": common.now(), "budget": a.budget}
    elif a.budget is not None:
        st["budget"] = a.budget
    repo.mkdir(parents=True, exist_ok=True)
    if not (sd / "model" / "model.json").exists():
        shutil.copytree(m.dir, sd / "model", dirs_exist_ok=True)
    common.write_json_file(sd / "state.json", st)
    log = common.Log(repo, st["run_id"], a.mode)

    scaffold(repo, st)
    notes = generate(repo, m, st)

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
    lines += warnings
    if blockers:
        for b in blockers:
            lines.append(f"Blockers: {b['unit']} — {b.get('reason', '')} ({', '.join(b.get('evidence', []))}); "
                         f"stubbed, never invented")
    else:
        lines.append("Blockers: none")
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
                  f"unmapped={len(unmapped)} kinds_without_guide={sum(1 for k in kinds if not k[2])} "
                  f"log={log.md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
