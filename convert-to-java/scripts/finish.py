"""finish.py — equivalence tests, one Git branch per step, the build, and the summary.

  finish.py --repo <dir> [--step <n>] [--no-git] [--no-build] [--mode chat|workflow]

- For every unit whose items are all placed and whose observable is not empty: writes
  src/test/resources/equivalence/<unit>.cases.json (only when absent: recorded cases are never overwritten) and
  <Unit>EquivalenceTest.java, which replays the recorded cases and is skipped while there are none.
- Git: stacked branches convert/step-<n>, a scaffold commit, then one commit per item in conversion order. Runs git
  when it is available and the repository is a Git working copy; otherwise writes .convert/git-steps.sh.
- Build: `mvn -q -B test` when Maven is available.
Exit 0 · 1 refused or build failed · 2 unreadable.
"""
import json
import subprocess
import sys
from pathlib import Path

import common
import target as tg
from common import EXIT_CHECKS, EXIT_UNREADABLE, Refused, Unreadable, fail
from place import needs_equivalence

TEMPLATES = Path(__file__).resolve().parent / "templates"
SCAFFOLD_MSG = "convert-to-java: scaffold"
FINAL_MSG = "convert-to-java: equivalence tests"


def equivalence(model, st, repo, done):
    written = []
    for uid, unit in model.units.items():
        items = model.unit_items(uid)
        if not items or any(i not in done for i in items):
            continue
        if not any(needs_equivalence(model, model.items[i], unit) for i in items):
            continue
        obs = unit.get("observable") or {}
        tgt, ctx = tg.target(model, model.items[items[0]], st, repo)
        u = next(x for x in tgt["units"] if x["id"] == uid)
        fname = common.safe(uid) + ".cases.json"
        cases = repo / "src/test/resources/equivalence" / fname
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
        header = (f"// convert-to-java: generated from {uid}; evidence {', '.join(common.all_evidence(obs)) or 'none'}; "
                  f"model {st['index_id']}@{st['index_version']}")
        src = ((TEMPLATES / "EquivalenceTest.java.tmpl").read_text().replace("@PKG@", u["package"])
               .replace("@BASE@", st["package"]).replace("@NAME@", u["name"]).replace("@UNIT_ID@", uid)
               .replace("@CASES@", f"/equivalence/{fname}"))
        test = repo / tgt["test_dir"] / f"{u['name']}EquivalenceTest.java"
        test.parent.mkdir(parents=True, exist_ok=True)
        test.write_text(header + "\n" + src, encoding="utf-8")
        written += [str(cases.relative_to(repo)), str(test.relative_to(repo))]
    return written


def scaffold_paths(repo, st):
    gen = common.read_json_file(common.state_dir(repo) / "generated.json", {})
    pkg = "src/main/java/" + st["package"].replace(".", "/")
    paths = ["pom.xml", ".gitignore", ".convert/state.json", ".convert/generated.json", ".convert/model",
             f"{pkg}/Application.java", f"{pkg}/support"]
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


def plan_git(model, st, repo, done, only_step):
    """[(branch, [(message, body, paths)])] for the steps that have placed items."""
    out = []
    steps = [s for s in model.order["steps"] if only_step is None or s["n"] == only_step]
    first = model.order["steps"][0]["n"] if model.order["steps"] else None
    for s in steps:
        commits = []
        if s["n"] == first:
            commits.append((SCAFFOLD_MSG, f"Maven project, support package and generated classes for model "
                                          f"{st['index_id']}@{st['index_version']}", scaffold_paths(repo, st)))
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


def run_git(repo, plan, final_paths):
    """Commit what is not committed yet. Only the listed paths are added (never `git add -A`: the user's other
    work stays out), and a step branch is checked out only when it gets new commits."""
    made = []
    head = git(repo, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip()
    born = git(repo, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0
    prev = head if born else None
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
        prev = branch
    if plan and final_paths:
        last = plan[-1][0]
        if git(repo, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip() != last:
            git(repo, "checkout", "-q", last)
        existing = [p for p in final_paths if (repo / p).exists()]
        if existing:
            git(repo, "add", "--", *existing)
        if git(repo, "diff", "--cached", "--quiet", check=False).returncode != 0:
            git(repo, "commit", "-q", "-m", FINAL_MSG)
            made.append(f"{last}: {FINAL_MSG}")
    return made


def q(s):
    return "'" + s.replace("'", "'\\''") + "'"


def write_script(repo, plan, final_paths):
    lines = ["#!/bin/sh", "# convert-to-java: one branch per step, one commit per work item. Run in the repository.",
             "set -e", "cd \"$(dirname \"$0\")/..\"", "[ -d .git ] || git init -q"]
    prev = None
    for branch, commits in plan:
        start = f" {prev}" if prev else ""
        lines.append(f"git checkout {branch} 2>/dev/null || git checkout -b {branch}{start}")
        for msg, body, paths in commits:
            lines.append(f"git add -- {' '.join(q(p) for p in paths)} 2>/dev/null || true")
            lines.append(f"git diff --cached --quiet || git commit -q -m {q(msg)} -m {q(body)}")
        prev = branch
    if plan and final_paths:
        lines += [f"git add -- {' '.join(q(p) for p in final_paths)} 2>/dev/null || true",
                  f"git diff --cached --quiet || git commit -q -m {q(FINAL_MSG)}"]
    p = common.state_dir(repo) / "git-steps.sh"
    p.write_text("\n".join(lines) + "\n")
    return p


def build(repo):
    p = subprocess.run(["mvn", "-q", "-B", "test"], cwd=repo, capture_output=True, text=True)
    tail = (p.stdout + p.stderr).strip().splitlines()[-40:]
    return p.returncode == 0, tail


def main(argv=None):
    ap = common.base_args("Equivalence tests, Git branches and build")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--step", type=int)
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--no-build", action="store_true")
    a = common.parse(ap, argv)
    try:
        st, model = common.load_state(a.repo)
    except Unreadable as e:
        fail(EXIT_UNREADABLE, f"UNREADABLE: {e}")
    except Refused as e:
        fail(EXIT_CHECKS, f"REFUSED: {e}")
    repo = Path(a.repo)
    log = common.Log(repo, st["run_id"], a.mode)
    done = common.done_items(repo)
    pending = [i for i in model.ordered_items() if i not in done]
    eq = equivalence(model, st, repo, done)
    plan = plan_git(model, st, repo, done, a.step)
    lines = []
    git_line, git_state = "git: nothing to commit yet", "none"
    if plan:
        if not a.no_git and common.which("git") and (repo / ".git").exists():
            try:
                made = run_git(repo, plan, eq + [".gitignore"])
                git_line, git_state = f"git: {len(made)} commit(s) on {', '.join(b for b, _ in plan)}", "ok"
                for m in made:
                    log.event("git", commit=m)
            except RuntimeError as e:
                git_line, git_state = f"git failed: {e}", "failed"
                log.event("git", error=str(e))
        else:
            p = write_script(repo, plan, eq + [".gitignore"])
            git_state = "script"
            git_line = (f"git: not run here; run `sh {p.relative_to(repo)}` in the repository to create "
                        f"{', '.join(b for b, _ in plan)}")
    build_ok, build_state = True, "skipped"
    if a.no_build:
        build_line = "build: skipped (--no-build); run `mvn test` in the repository"
    else:
        build_line = "build: not run (no Maven here); run `mvn test` in the repository"
    if not a.no_build and common.which("mvn"):
        build_state = "run"
        build_ok, tail = build(repo)
        build_line = "build: mvn test passed" if build_ok else "build: mvn test FAILED"
        log.event("build", ok=build_ok, tail=tail)
        if not build_ok:
            lines += ["  " + x for x in tail[-15:]]
    reported = [(i, r.get("id") or r.get("what"), r.get("why")) for i, led in done.items() for r in led.get("reported", [])]
    blockers = model.order.get("blockers", [])
    covers = 0
    for f in (repo / "src/test/java").rglob("*.java") if (repo / "src/test/java").exists() else []:
        covers += f.read_text(encoding="utf-8").count("// covers: ")
    summary = [f"Converted {len(done)}/{len(model.items)} items into {repo}"]
    if pending:
        summary.append(f"Pending: {', '.join(pending)} (run next.py)")
    for b in blockers:
        summary.append(f"Blocker stubbed: {b['unit']} — {b.get('reason', '')}")
    for i, what, why in reported:
        summary.append(f"Reported ({i}): {what} — {why}")
    summary.append(f"Tests: {covers} obligation test(s); equivalence files: "
                   f"{', '.join(x for x in eq if x.endswith('.json')) or 'none yet'} (fill `cases` with recordings "
                   f"from the old system)")
    summary += [git_line, build_line] + lines
    summary.append(f"Budget used: {common.used_tokens(repo)} tokens" + (f" of {st['budget']}" if st.get("budget") else ""))
    for s in summary:
        log.event("finish", line=s)
    log.say("\n".join(summary))
    if a.mode == "workflow":
        log.terse(f"FINISH items={len(done)}/{len(model.items)} pending={','.join(pending) or 'none'} "
                  f"blockers={len(blockers)} reported={len(reported)} git={git_state} "
                  f"build={('ok' if build_ok else 'failed') if build_state == 'run' else 'skipped'} log={log.md}")
    return 0 if build_ok else EXIT_CHECKS


if __name__ == "__main__":
    sys.exit(main())
