"""The finish step of every converter: equivalence tests, one Git branch per step, the build, the summary.

  finish.py --repo <dir> [--step <n>] [--no-git] [--no-build] [--mode chat|workflow]

- For every unit whose items are all placed and whose observable is not empty: writes <cases dir>/<unit>.cases.json
  (only when absent: recorded cases are never overwritten) and the target's equivalence test, which replays the
  recorded cases and is skipped while there are none.
- Git: stacked branches convert/step-<n>, a scaffold commit, then one commit per item in conversion order; when an earlier step gets commits, the later
  existing step branches are rebased onto the one before (on a conflict the later step branches stay where they
  were; the earlier step keeps its new commits). Runs git
  when it is available and the repository is a Git working copy; otherwise writes .convert/git-steps.sh.
- Build: the target's test command when its tools are available.
Exit 0 · 1 refused or build failed · 2 unreadable.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import core_common as common
from core_common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail
from core_place import covers, needs_equivalence, norm


def scaffold_msg(T):
    return f"{T.SKILL}: scaffold"


def final_msg(T):
    return f"{T.SKILL}: equivalence tests"


def equivalence(T, model, st, repo, done):
    written = []
    for uid, unit in model.units.items():
        items = model.unit_items(uid)
        if not items or any(i not in done for i in items):
            continue
        if not any(needs_equivalence(model, model.items[i], unit, T) for i in items):
            continue
        obs = unit.get("observable") or {}
        tgt, ctx = common.target(model, model.items[items[0]], st, repo, T)
        u = next(x for x in tgt["units"] if x["id"] == uid)
        fname = common.safe(uid) + ".cases.json"
        cases = repo / T.CASES_DIR / fname
        if not cases.exists():
            stores = sorted({e["store"] for e in obs.get("effects", []) if e.get("store")})
            common.write_json_file(cases, {
                "unit": uid,
                "how": "Record each case on the old system: the inputs, the store records before and after, the "
                       "outputs, and what was raised (null for none). Decimals as exact strings (\"1234.56\"); fixed "
                       "text with its padding kept.",
                "inputs": obs.get("inputs", []), "outputs": obs.get("outputs", []),
                "stores": {s: {"before": [], "after": []} for s in stores},
                "raises": [r.get("name") for r in obs.get("raises", [])], "cases": []})
        header = (f"{T.COMMENT} {T.SKILL}: generated from {uid}; evidence {', '.join(common.all_evidence(obs)) or 'none'}; "
                  f"model {st['index_id']}@{st['index_version']}")
        rel, src = T.equivalence_test(st, u, uid, fname)
        test = repo / rel
        test.parent.mkdir(parents=True, exist_ok=True)
        test.write_text(header + "\n" + src, encoding="utf-8")
        written += [str(cases.relative_to(repo)), str(test.relative_to(repo))]
    return written


def wire(T, model, st, repo, done, start):
    """Start wiring for the started units that have their start method, the batch launcher, and the target's
    request handlers (units run once per request: never start-wired); files from an earlier run that are no longer
    wired are removed (the stores file stays: it is the user's)."""
    sd = common.state_dir(repo)
    prev = common.read_json_file(sd / "wired.json", [])
    wired, notes = [], []
    if start != "none":
        ready = []
        for x in model.starts()[0]:
            items = model.unit_items(x["unit"])
            if common.command_unit(model.units[x["unit"]]):
                continue        # run per request: the request handlers below
            if not items or any(i not in done for i in items):
                continue
            sigs = [norm(s) for led in done.values() for s in (led.get("signatures") or {}).get(x["unit"], [])]
            if norm(T.ENTRY_SIGNATURE) in sigs:
                ready.append(x)
            else:
                notes.append(f"{x['unit']}: placed without `{T.ENTRY_SIGNATURE}` (start was off when "
                             f"{', '.join(items)} were placed): not wired; place that item again with the start method")
        if ready:
            hdr = f"{T.COMMENT} {T.SKILL}: generated start wiring; model {st['index_id']}@{st['index_version']}"
            wired, more = T.wiring(repo, st, model, done, T.make_ctx(st["package"], model), ready, hdr)
            notes += more
    batch = []
    for x in model.starts()[0] if getattr(T, "BATCH_SIGNATURE", None) else []:
        items = model.unit_items(x["unit"])
        if "batch" not in x["kinds"] or not items or any(i not in done for i in items):
            continue
        sigs = [norm(s) for led in done.values() for s in (led.get("signatures") or {}).get(x["unit"], [])]
        if norm(T.BATCH_SIGNATURE) in sigs:
            batch.append(x)
        else:
            notes.append(f"{x['unit']}: placed without `{T.BATCH_SIGNATURE}`: not in the batch launcher")
    if batch:
        hdr = f"{T.COMMENT} {T.SKILL}: generated batch launcher; model {st['index_id']}@{st['index_version']}"
        root = common.cases(repo)
        made, more = T.batch(repo, st, model, done, T.make_ctx(st["package"], model), batch, hdr, root is not None)
        wired = wired + made
        notes += more
        if root:
            names = {u["name"]: uid for uid, u in model.units.items()}
            entries = {x["unit"] for x in model.starts()[0] if "batch" in x["kinds"]}
            for d in sorted(Path(root).iterdir()) if Path(root).is_dir() else []:
                uid = names.get(d.name)
                if d.is_dir() and uid and uid not in entries and not common.command_unit(model.units[uid]):
                    notes.append(f"{d.name}: its oracle cases are not run: the model gives it no batch entry point "
                                 f"(a model request)")
            for x in batch:
                name = model.units[x["unit"]]["name"]
                if not (Path(root) / name).is_dir():
                    notes.append(f"{name}: no oracle case (no folder {name} in the cases): checked by compiling and "
                                 f"its generated tests only")
    if getattr(T, "handlers", None):
        hdr = f"{T.COMMENT} {T.SKILL}: generated request handlers; model {st['index_id']}@{st['index_version']}"
        made, more = T.handlers(repo, st, model, done, T.make_ctx(st["package"], model), hdr, common.cases(repo))
        wired = wired + made
        notes += more
    kept = [p for p in prev if p.endswith(T.STORES_FILE) and (repo / p).exists()]
    for p in prev:
        if p not in wired and p not in kept and (repo / p).is_file():
            (repo / p).unlink()
    record = sorted(set(wired + kept))
    if record or prev:
        common.write_json_file(sd / "wired.json", record)
        wired = wired + [".convert/wired.json"]     # committed with the equivalence tests
    return wired, notes


def scaffold_paths(T, repo, st):
    gen = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    paths = [".gitignore", ".convert/state.json", ".convert/generated.json", ".convert/model"] \
        + T.scaffold_paths(repo, st)
    for g in gen.values():
        paths += g.get("files", [])
    return paths


def item_paths(repo, led):
    sd = ".convert"
    paths = list(led.get("files", [])) + [f"{sd}/items/{common.safe(led['item'])}.json"]
    part = Path(repo) / sd / "parts" / common.safe(led["unit"]) / (common.safe(led["item"]) + ".json")
    if part.exists():
        paths.append(str(part.relative_to(repo)))
    return paths


def commit_message(model, led):
    item = model.items[led["item"]]
    ev = ", ".join(item.get("evidence", []))
    return f"convert {led['item']} ({led['unit']})", f"Work item {led['item']}; units {', '.join(led['units'])}; evidence {ev}"


def plan_git(T, model, st, repo, done, only_step):
    """[(branch, [(message, body, paths)])] for the steps that have placed items."""
    out = []
    steps = [s for s in model.order["steps"] if only_step is None or s["n"] == only_step]
    first = model.order["steps"][0]["n"] if model.order["steps"] else None
    for s in steps:
        commits = []
        if s["n"] == first:
            commits.append((scaffold_msg(T), f"Project, support package and generated code for model "
                                             f"{st['index_id']}@{st['index_version']}", scaffold_paths(T, repo, st)))
        placed = [i for i in s["items"] if i in done]
        for i in placed:
            m, body = commit_message(model, done[i])
            commits.append((m, body, item_paths(repo, done[i])))
        if placed:
            out.append((f"convert/step-{s['n']}", commits))
    return out


def git(repo, *args, check=True):
    p = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip() or p.stdout.strip()}")
    return p


def step_branches(repo):
    """[(n, branch)] of the existing convert/step-<n> branches, in step order."""
    out = git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/convert/", check=False).stdout.split()
    steps = [(int(b.rsplit("-", 1)[1]), b) for b in out if b.startswith("convert/step-") and b.rsplit("-", 1)[1].isdigit()]
    return sorted(steps)


def rebasing(repo):
    """A rebase is in progress (stopped on a conflict)."""
    return any((repo / git(repo, "rev-parse", "--git-path", d).stdout.strip()).exists()
               for d in ("rebase-merge", "rebase-apply"))


def restack(repo, first, origin):
    """Rebase every existing step branch after step `first` onto the branch before it, so each stays stacked on its
    predecessor. Nothing is touched when the working tree has uncommitted changes (refused). When a rebase fails:
    abort it, detach HEAD (so no checked-out branch is moved under its working tree), put every branch back where it
    was before this restack, check `origin` (the branch checked out before finish ran) out again and refuse. Never
    forced, never reset."""
    steps = step_branches(repo)
    def behind(below, b):
        return git(repo, "merge-base", "--is-ancestor", below, b, check=False).returncode != 0

    todo = [(below, b) for (_, below), (n, b) in zip(steps, steps[1:]) if n > first]
    if not any(behind(below, b) for below, b in todo):
        return []
    if git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise Refused("step branches not restacked: the working tree has uncommitted changes; "
                      "commit or stash them and run finish again")
    start = {b: git(repo, "rev-parse", f"refs/heads/{b}").stdout.strip() for _, b in steps}
    here = git(repo, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip()
    made = []
    for below, b in todo:
        if not behind(below, b):  # asked again: an earlier rebase moves the branch before this one
            continue
        p = git(repo, "rebase", "-q", below, b, check=False)
        if p.returncode != 0:
            conflict = rebasing(repo)
            if conflict:
                git(repo, "rebase", "--abort", check=False)
            git(repo, "checkout", "-q", "--detach", check=False)
            failed = []
            for other, sha in start.items():
                r = git(repo, "update-ref", f"refs/heads/{other}", sha, check=False)
                if r.returncode != 0:
                    failed.append(f"{other}: {r.stderr.strip()}")
            if origin or here:
                git(repo, "checkout", "-q", origin or here, check=False)
            if failed:
                raise Refused("step branches not restacked and not restored: " + "; ".join(failed))
            if conflict:
                raise Refused(f"step branches not restacked: {b} conflicts with {below}; run: "
                              f"git checkout {b} && git rebase {below}")
            raise Refused(f"step branches not restacked: git rebase {below} {b} failed: "
                          f"{p.stderr.strip() or p.stdout.strip()}")
        made.append(f"restacked {b} onto {below}")
    if here and git(repo, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip() != here:
        git(repo, "checkout", "-q", here)
    return made


def run_git(T, repo, plan, final_paths):
    """Commit what is not committed yet. Only the listed paths are added (never `git add -A`: the user's other
    work stays out), and a step branch is checked out only when it gets new commits."""
    made = []
    head = git(repo, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip()
    born = git(repo, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0
    prev = head if born else None
    changed = []
    for branch, commits in plan:
        exists = git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False).returncode == 0
        subjects = set(git(repo, "log", "--format=%s", branch, check=False).stdout.splitlines()) if exists else set()
        pending = [c for c in commits if c[0] not in subjects]
        if pending:
            if exists:
                git(repo, "checkout", "-q", branch)
            elif prev:
                git(repo, "checkout", "-q", "-b", branch, prev)
            else:
                git(repo, "checkout", "-q", "-b", branch)
            for msg, body, paths in pending:
                existing = [p for p in paths if (repo / p).exists()]
                if existing:
                    git(repo, "add", "--", *existing)
                if git(repo, "diff", "--cached", "--quiet", check=False).returncode != 0:
                    git(repo, "commit", "-q", "-m", msg, "-m", body)
                    made.append(f"{branch}: {msg}")
                    changed.append(branch)
        prev = branch
    if plan and final_paths:
        last = plan[-1][0]
        if git(repo, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip() != last:
            git(repo, "checkout", "-q", last)
        existing = [p for p in final_paths if (repo / p).exists()]
        if existing:
            git(repo, "add", "--", *existing)
        if git(repo, "diff", "--cached", "--quiet", check=False).returncode != 0:
            git(repo, "commit", "-q", "-m", final_msg(T))
            made.append(f"{last}: {final_msg(T)}")
            changed.append(last)
    if changed:
        made += restack(repo, min(int(b.rsplit("-", 1)[1]) for b in changed), head)
    return made


def q(s):
    return "'" + s.replace("'", "'\\''") + "'"


def write_script(T, repo, plan, final_paths):
    lines = ["#!/bin/sh", f"# {T.SKILL}: one branch per step, one commit per work item. Run in the repository.",
             "# A rebase conflict while restacking is aborted and the script stops; branches already restacked stay so.",
             "set -e", "cd \"$(dirname \"$0\")/..\"", "[ -d .git ] || git init -q"]
    prev = None
    for branch, commits in plan:
        start = f" {prev}" if prev else ""
        lines.append(f"git checkout {branch} 2>/dev/null || git checkout -b {branch}{start}")
        for msg, body, paths in commits:
            lines.append(f"git add -- {' '.join(q(p) for p in paths)} 2>/dev/null || true")
            lines.append(f"git diff --cached --quiet || git commit -q -m {q(msg)} -m {q(body)}")
        prev = branch
    # an earlier step that got commits leaves the later ones behind: put each back on its predecessor
    names = [b for b, _ in plan]
    for below, b in zip(names, names[1:]):
        lines.append(f"git merge-base --is-ancestor {below} {b} || git rebase -q {below} {b} || "
                     f"{{ git rebase --abort 2>/dev/null || true; echo {q(f'step branches not restacked: {b} conflicts with {below}; run: git checkout {b} && git rebase {below}')} >&2; exit 1; }}")
    if names:
        lines.append(f"git checkout -q {names[-1]}")
    if plan and final_paths:
        lines += [f"git add -- {' '.join(q(p) for p in final_paths)} 2>/dev/null || true",
                  f"git diff --cached --quiet || git commit -q -m {q(final_msg(T))}"]
    p = common.state_dir(repo) / "git-steps.sh"
    p.write_text("\n".join(lines) + "\n")
    return p


NODE_OUTPUT_MAX = 20 * 1024 * 1024
SKIP_DIRS = {".git", common.STATE}


def project_files(T, repo: Path):
    """The project's files (relative paths), as Git sees them when it can (its .gitignore applies), without the
    conversion state."""
    skip = SKIP_DIRS | set(T.BUILD_DIRS)
    if common.which("git") and (repo / ".git").exists():
        p = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=repo,
                           capture_output=True)
        if p.returncode == 0:
            rels = [r for r in p.stdout.decode("utf-8", "replace").split("\0") if r]
            return sorted(r for r in rels if not set(Path(r).parts) & skip and (repo / r).is_file())
    out = []
    for f in repo.rglob("*"):
        rel = f.relative_to(repo)
        if f.is_file() and not set(rel.parts) & skip:
            out.append(rel.as_posix())
    return sorted(out)


def node_output(T, repo: Path, summary_line: str, report):
    """Declare the workflow node's output in /node-output/ (when it exists): _summary.txt, index.md (the report the
    Output tab shows) and the project's files under project/, unless they are too big to pass on."""
    out = Path(os.environ.get("CONVERT_NODE_OUTPUT", "/node-output"))
    if not out.is_dir():
        return
    limit = int(os.environ.get("CONVERT_NODE_OUTPUT_MAX", NODE_OUTPUT_MAX))
    files = project_files(T, repo)
    size = sum((repo / r).stat().st_size for r in files)
    view = ["# Conversion", "", f"Repository: `{repo}`", ""] + [f"- {x}" for x in report] + [""]
    if size <= limit:
        for r in files:
            dst = out / "project" / r
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes((repo / r).read_bytes())
        view.append(f"The project's {len(files)} files are in `project/`.")
    else:
        view.append(f"The project's {len(files)} files ({size // 1024} KB) are not copied here (over "
                    f"{limit // 1024} KB): open the repository above.")
    (out / "index.md").write_text("\n".join(view) + "\n", encoding="utf-8")
    (out / "_summary.txt").write_text(summary_line + "\n", encoding="utf-8")


def handed_out(log, repo):
    """The item of this run's last next.py ITEM, when it is neither placed nor reported (None otherwise)."""
    last = None
    if log.jsonl.exists():
        for line in log.jsonl.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line) if line.strip() else {}
            if rec.get("kind") == "next":
                last = rec
    item = last and last.get("status") == "ITEM" and last.get("item")
    resolved = set(common.done_items(repo)) | set(common.reported_items(repo))
    return item if item and item not in resolved else None


def main(T, argv=None):
    ap = common.base_args("Equivalence tests, Git branches and build")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--step", type=int)
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--no-build", action="store_true")
    a = common.parse(ap, argv)
    try:
        st, model = common.load_state(a.repo, T)
    except Unreadable as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: {e}")
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    repo = Path(a.repo)
    log = common.Log(repo, st["run_id"], a.mode)
    if a.mode == "workflow":
        open_item = handed_out(log, repo)
        if open_item:
            fail(EXIT_CHECKS, f"NOT_FINISHED: next.py handed out {open_item}, which is neither placed nor reported: "
                              "answer it and place it, then call next.py again (or give it up with "
                              f"place.py --report {open_item} --why <text>); call finish.py only after next.py "
                              "says ALL_DONE, WAITING or BUDGET_REACHED")
    done = common.done_items(repo)
    pending = [i for i in model.ordered_items() if i not in done]
    eq = equivalence(T, model, st, repo, done)
    start = st.get("start") or "none"
    wired, wiring_notes = wire(T, model, st, repo, done, start)
    eq = eq + wired
    plan = plan_git(T, model, st, repo, done, a.step)
    lines = []
    git_line, git_state = "git: nothing to commit yet", "none"
    if plan:
        if not a.no_git and common.which("git") and (repo / ".git").exists():
            try:
                made = run_git(T, repo, plan, eq + [".gitignore"])
                git_line, git_state = f"git: {len(made)} commit(s) on {', '.join(b for b, _ in plan)}", "ok"
                for m in made:
                    log.event("git", commit=m)
            except Refused as e:
                fail(EXIT_CHECKS, f"REFUSED: {e}")
            except RuntimeError as e:
                git_line, git_state = f"git failed: {e}", "failed"
                log.event("git", error=str(e))
        else:
            p = write_script(T, repo, plan, eq + [".gitignore"])
            git_state = "script"
            git_line = (f"git: not run here; run `sh {p.relative_to(repo)}` in the repository to create "
                        f"{', '.join(b for b, _ in plan)}")
    root = common.cases(repo)
    build_state, build_line, tail = T.build(repo, skip=a.no_build, env={"ORACLE_CASES": root} if root else None)
    build_ok = build_state != "failed"
    if build_state != "skipped":
        log.event("build", ok=build_ok, tail=tail)
    if build_state == "failed":
        lines += ["  " + x for x in tail[-15:]]
    reported = [(i, r.get("id") or r.get("what"), r.get("why")) for i, led in done.items() for r in led.get("reported", [])]
    blockers = model.order.get("blockers", [])
    n_covers = 0
    troot = repo / T.TEST_ROOT
    for f in troot.rglob("*" + T.TEST_SUFFIX) if troot.exists() else []:
        n_covers += f.read_text(encoding="utf-8").count(covers(T))
    summary = [f"Converted {len(done)}/{len(model.items)} items into {repo}"]
    if pending:
        summary.append(f"Pending: {', '.join(pending)} (run next.py)")
    gen_all = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    provided = {g["source_ids"][0] for g in gen_all.values() if g.get("kind") == "blocker" and g.get("provided")}
    for b in blockers:
        if b["unit"] in provided:
            summary.append(f"Blocker provided: {b['unit']} — the runtime's hand-written implementation is wired")
        else:
            summary.append(f"Blocker stubbed: {b['unit']} — {b.get('reason', '')}")
    for i, what, why in reported:
        summary.append(f"Reported ({i}): {what} — {why}")
    for i, r in common.reported_items(repo).items():
        summary.append(f"Item given up ({i}): {r.get('why')}")
    summary.append(f"Tests: {n_covers} obligation test(s); equivalence files: "
                   f"{', '.join(x for x in eq if x.endswith('.json') and not x.startswith(common.STATE)) or 'none yet'} (fill `cases` with recordings "
                   f"from the old system)")
    if start != "none":
        summary.append(f"Start ({start}): " + (", ".join(wired) if wired else "nothing wired yet"))
    summary += [f"Start: {n}" for n in dict.fromkeys(wiring_notes)]     # one line per note (batch and handlers)
    summary += [git_line, build_line] + lines
    summary.append(f"Budget used: {common.used_tokens(repo)} tokens" + (f" of {st['budget']}" if st.get("budget") else ""))
    for s in summary:
        log.event("finish", line=s)
    log.say("\n".join(summary))
    if a.mode == "workflow":          # the chat ignores /node-output/ (the app creates it for every script run)
        node_output(T, repo, f"{T.SKILL}: {len(done)}/{len(model.items)} items converted, build {build_state}, in {repo}",
                    summary)
    if a.mode == "workflow":
        log.terse(f"FINISH items={len(done)}/{len(model.items)} pending={','.join(pending) or 'none'} "
                  f"blockers={len(blockers)} reported={len(reported)} git={git_state} "
                  f"build={build_state} log={log.md}")
    return 0 if build_ok else EXIT_CHECKS

