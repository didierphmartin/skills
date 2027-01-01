#!/usr/bin/env python3
"""Compile a simplified workflow JSON into the full Workflow DSL.

Usage:
    python compile.py -i /scratch/<name>.simple.json -o /outputs/<name>.json

Input (simplified language):
    {
      "name": "...",
      "description": "...",
      "start":  { "prompt": "...", "documents": [] },
      "agents": [
        { "id": "crypto", "name": "...", "provider": "kimi",
          "tools": [...], "instructions": "...", "skill": "...",
          "agent_template_id": null,
          "max_tokens": 4096, "temperature": 0.7 }
      ],
      "flow": [["start","crypto"], ["crypto","publisher"], ["publisher","output"]]
    }

Output: the full Workflow DSL JSON written to the path given by -o.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import defaultdict, deque
from pathlib import Path

ALLOWED_PROVIDERS = {
    "openai", "anthropic", "kimi", "grok", "deepseek", "gemini",
}

FORMAT_SKILL = {"pdf": "report-pdf", "html": "html", "docx": "docx", "md": None}
ALLOWED_FORMATS = set(FORMAT_SKILL)

PLAYBOOK_EXITS = ("done", "failed")
KINDS = ("agent", "dispatcher", "playbook", "component", "workflow", "output")
# A null agent_template_id means "no template", so it is tolerated.
WORKFLOW_KEYS = ("id", "kind", "workflow", "name", "max_loop_runs")


def _split_endpoint(ep):
    """'a.x' -> ('a', 'x'); 'a' -> ('a', None). Non-strings pass through."""
    if isinstance(ep, str) and "." in ep:
        base, exit_name = ep.split(".", 1)
        return base, exit_name
    return ep, None


def _kind(a) -> str:
    return (a.get("kind") or "agent") if isinstance(a, dict) else "agent"


def _playbook_input_field(a) -> str | None:
    """The input field a playbook node reads its playbook from ({"from_input": "<field>"}), else None."""
    pb = a.get("playbook") if isinstance(a, dict) else None
    if isinstance(pb, dict) and _is_nonempty_str(pb.get("from_input")):
        return pb["from_input"].strip()
    return None


def validate_output(simple: dict) -> list[str]:
    """Validate the optional top-level `output` block. Never raises — errors aggregated."""
    out = simple.get("output")
    if out is None:
        return []
    if not isinstance(out, dict):
        return ['root: "output" must be an object']
    errors: list[str] = []
    fmt = out.get("format", "md")
    if fmt not in ALLOWED_FORMATS:
        errors.append(
            f"output.format {fmt!r} is not allowed; use one of: "
            + ", ".join(sorted(ALLOWED_FORMATS))
        )
    folder = out.get("folder")
    if folder is not None:
        if not isinstance(folder, str) or not folder.strip():
            errors.append('output.folder must be a non-empty string')
        elif folder.startswith("/") or ".." in folder.split("/"):
            errors.append(
                f'output.folder {folder!r} must be a safe relative path (no leading "/", no "..")'
            )
    if not isinstance(out.get("store", False), bool):
        errors.append('output.store must be a boolean')
    return errors


# Path to the MCP catalog the app refreshes at startup. The file lists every
# MCP function this user can call, with the `mcp_` prefix already applied.
# Strict mode: any `mcp_*` reference in an agent's `tools` array that doesn't
# appear here is a compile error. This trains the LLM (via the retry loop)
# to only pick real functions instead of inventing plausible-looking names.
MCP_CATALOG_PATH = Path(__file__).resolve().parent.parent / "references" / "mcp-catalog.md"
_MCP_FUNC_RE = re.compile(r"`(mcp_[A-Za-z0-9_]+)`")

# Path to the components catalog the app refreshes at startup: the user's code components (with their exits),
# the Start options among them, the saved playbook keys and the saved workflows. Names in a workflow are checked
# against it, because the app resolves them by exact name and refuses the whole workflow when one is unknown.
# Missing file = no check.
COMPONENTS_CATALOG_PATH = Path(__file__).resolve().parent.parent / "references" / "components-catalog.md"
_CAT_ITEM_RE = re.compile(r'^- `([^`]+)`(?: \(shown as "([^"]*)"\))?(.*)$')
_CAT_EXITS_RE = re.compile(r"exits: ((?:`[^`]+`(?:, )?)+)")

# The engine's words (WorkflowGraphAnalyzer::LOOP_NEEDS).
LOOP_NEEDS = "a loop needs a code node with an exit out of it"
ONE_LINK_BACK = "only one link may come back into the loop's component; join the branches in one node first"
NO_NESTING = "a loop cannot be nested inside another (the engine runs one loop per component gate)"

DEFAULT_MAX_TOKENS = 4096
DEFAULT_TEMPERATURE = 0.7

BASE_X = 61
COL_WIDTH = 330
BASE_Y = 250
ROW_HEIGHT = 175


class ValidationError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("\n".join(errors))


def _is_nonempty_str(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def load_mcp_catalog() -> set[str]:
    """Parse references/mcp-catalog.md for valid mcp_* function names.

    The catalog is auto-generated at app startup by StartupTasksRunner.
    Returns the set of every backtick-wrapped `mcp_*` identifier found in
    the file. An empty result is legal (no MCP servers configured for this
    user); in that case any `mcp_*` reference in an agent's tools array
    will be rejected with a clear "no MCPs configured" error.
    """
    if not MCP_CATALOG_PATH.exists():
        # Catalog must exist for strict validation. The app refreshes it
        # post-login; if it's missing the user needs to reload to trigger
        # the StartupTasksRunner's refresh-workflow-compile-catalog task.
        raise FileNotFoundError(
            f"MCP catalog not found at {MCP_CATALOG_PATH}. "
            "The app should auto-generate this at startup (post-login). "
            "Reload the app to trigger the catalog refresh."
        )
    text = MCP_CATALOG_PATH.read_text()
    return set(_MCP_FUNC_RE.findall(text))


def load_components_catalog(path: Path | None = None) -> dict | None:
    """Parse references/components-catalog.md. None when the file is missing (names are then not checked).

    Returns {"components": {name: [exits]}, "start_options": {name: {"label", "exits"}}, "playbooks": set,
             "workflows": set}.
    """
    path = path or COMPONENTS_CATALOG_PATH
    if not path.exists():
        return None
    cat = {"components": {}, "start_options": {}, "playbooks": set(), "workflows": set()}
    section = None
    for line in path.read_text().splitlines():
        if line.startswith("## "):
            section = {"## Start options": "start_options", "## Components": "components",
                       "## Playbooks": "playbooks",
                       "## Workflows": "workflows"}.get(line.strip())
            continue
        m = _CAT_ITEM_RE.match(line)
        if not m or section is None:
            continue
        name, label, rest = m.group(1), m.group(2), m.group(3)
        if section in ("playbooks", "workflows"):
            cat[section].add(name)
            continue
        em = _CAT_EXITS_RE.search(rest)
        exits = re.findall(r"`([^`]+)`", em.group(1)) if em else []
        if section == "start_options":
            cat["start_options"][name] = {"label": label or "", "exits": exits}
        else:
            cat["components"][name] = exits
    return cat


def _suggest(name: str, choices) -> str:
    near = difflib.get_close_matches(name, sorted(choices), n=3, cutoff=0.4)
    return f" Did you mean: {', '.join(repr(n) for n in near)}?" if near else ""


def resolve_start_option(simple: dict, cat: dict | None) -> str | None:
    """The Start option's component name: start.option may be the name or the label the editor shows."""
    opt = (simple.get("start") or {}).get("option") if isinstance(simple.get("start"), dict) else None
    if not _is_nonempty_str(opt) or cat is None:
        return opt
    if opt in cat["start_options"] or opt in cat["components"]:
        return opt
    for name, o in cat["start_options"].items():
        if o["label"] and o["label"].strip().lower() == opt.strip().lower():
            return name
    return opt


def _folded(name: str) -> str:
    return " ".join(name.split()).casefold()


def _unknown_workflow(name: str, saved: set) -> str:
    """The app matches a workflow name exactly, so a case or spacing variant gets the real name back."""
    if not saved:
        return "catalog has no saved workflows — reload the app to refresh it"
    same = sorted(n for n in saved if _folded(n) == _folded(name))
    hint = f" Did you mean: {', '.join(map(repr, same))}?" if same else _suggest(name, saved)
    return f"workflow {name!r} is not in references/components-catalog.md.{hint}"


def validate_refs(simple: dict, agents: list[dict], flow: list, cat: dict | None,
                  warnings: list[str] | None = None) -> list[str]:
    """Component, Start option (with exits) and workflow names against the catalog; unknown playbook keys only
    warn (a skill may save the playbook right after compiling)."""
    if cat is None:
        return []
    errors: list[str] = []
    exits_of: dict[str, list[str]] = {}
    opt = resolve_start_option(simple, cat)
    if _is_nonempty_str(opt):
        known = {**{n: o["exits"] for n, o in cat["start_options"].items()}, **cat["components"]}
        if opt not in known:
            labels = [o["label"] for o in cat["start_options"].values() if o["label"]]
            errors.append(f"start.option {opt!r} is not a Start option in references/components-catalog.md."
                          + _suggest(opt, list(cat["start_options"]) + labels))
        else:
            exits_of["start"] = (cat["start_options"].get(opt) or {}).get("exits") or known[opt]
    for i, a in enumerate(agents):
        if not isinstance(a, dict):
            continue
        aid = a.get("id")
        match _kind(a):
            case "component" if _is_nonempty_str(a.get("component")):
                name = a["component"]
                if name in cat["components"]:
                    exits_of[aid] = cat["components"][name]
                else:
                    errors.append(f"agents[{i}] {aid!r}: component {name!r} is not in references/components-catalog.md."
                                  + _suggest(name, cat["components"]))
            case "playbook" if _is_nonempty_str(a.get("playbook")) and a["playbook"] not in cat["playbooks"]:
                if warnings is not None:
                    warnings.append(f"agents[{i}] {aid!r}: playbook {a['playbook']!r} is not saved yet; the app "
                                    f"refuses the workflow until it is." + _suggest(a["playbook"], cat["playbooks"]))
            case "workflow" if (_is_nonempty_str(a.get("workflow")) and a["workflow"] not in cat["workflows"]
                                and a["workflow"] != simple.get("name")):   # itself: already reported
                errors.append(f"agents[{i}] {aid!r}: " + _unknown_workflow(a["workflow"], cat["workflows"]))
    for i, edge in enumerate(flow):
        if not (isinstance(edge, list) and len(edge) == 2 and isinstance(edge[0], str)):
            continue
        base, exit_name = _split_endpoint(edge[0])
        if exit_name is not None and base in exits_of and exits_of[base] and exit_name not in exits_of[base]:
            errors.append(f"flow[{i}]: {base!r} has no exit {exit_name!r}; use one of: " + ", ".join(exits_of[base]))
    return errors


def validate_mcp_tools(agents: list[dict], catalog: set[str]) -> list[str]:
    """Strict-all validation: every entry in any agent's `tools` array
    must appear verbatim in the MCP catalog — with OR without the
    `mcp_` prefix. The catalog is the sole source of truth; inventing
    names (e.g. `web_search`, `api_call`, `data_retrieval`) is rejected
    regardless of whether the model uses the prefix.

    Errors include up to 3 closest-match suggestions so the LLM can
    correct on the retry without re-reading the catalog file.
    """
    errors: list[str] = []
    catalog_sorted = sorted(catalog)
    for i, a in enumerate(agents):
        if not isinstance(a, dict):
            continue
        aid = a.get("id", f"<no-id-{i}>")
        tools = a.get("tools", [])
        if not isinstance(tools, list):
            continue
        for t in tools:
            if not isinstance(t, str):
                continue
            if t in catalog:
                continue
            if not catalog:
                errors.append(
                    f"agents[{i}] {aid!r}: tool {t!r} is not a valid function — "
                    f"no MCP servers are configured for this user. "
                    f"Leave tools empty: \"tools\": []."
                )
                continue
            # Closest-match suggestions. Try direct fuzzy first; if nothing
            # matches (e.g. model dropped the prefix entirely), also try
            # adding `mcp_` and fuzzy-matching against catalog stems.
            suggestions = difflib.get_close_matches(t, catalog_sorted, n=3, cutoff=0.5)
            if not suggestions:
                suggestions = difflib.get_close_matches(
                    f"mcp_{t}", catalog_sorted, n=3, cutoff=0.4
                )
            if not suggestions:
                # Fallback: substring match anywhere in catalog entries.
                needle = t.lower().lstrip("mcp_")
                suggestions = [c for c in catalog_sorted if needle and needle in c.lower()][:3]
            hint = (
                f"Did you mean: {', '.join(suggestions)}?"
                if suggestions
                else f"See references/mcp-catalog.md for the full list ({len(catalog)} available)."
            )
            errors.append(
                f"agents[{i}] {aid!r}: tool {t!r} is not in the MCP catalog. {hint}"
            )
    return errors


def validate_schema(simple: dict) -> tuple[list[str], list[dict], list[list[str]]]:
    """Return (errors, agents, flow). Never raises — errors collected for aggregation."""
    errors: list[str] = []

    if not isinstance(simple, dict):
        return ["root: workflow must be a JSON object"], [], []

    if not _is_nonempty_str(simple.get("name")):
        errors.append('root: missing required field "name" (non-empty string)')

    start = simple.get("start")
    if not isinstance(start, dict):
        errors.append('root: missing required field "start.prompt" (non-empty string)')
    else:
        has_option = start.get("option") is not None
        if has_option and not _is_nonempty_str(start.get("option")):
            errors.append('start.option must be a non-empty string (a component name)')
        if start.get("args") is not None and not isinstance(start.get("args"), dict):
            errors.append('start.args must be an object')
        if not has_option and not _is_nonempty_str(start.get("prompt")):
            errors.append('root: missing required field "start.prompt" (non-empty string)')

    agents = simple.get("agents")
    if not isinstance(agents, list) or len(agents) == 0:
        errors.append('root: "agents" must be a non-empty array')
        agents = []

    flow = simple.get("flow")
    if not isinstance(flow, list):
        errors.append('root: "flow" must be an array of [from, to] pairs')
        flow = []

    seen_ids: set[str] = set()
    for i, a in enumerate(agents):
        if not isinstance(a, dict):
            errors.append(f"agents[{i}]: entry must be an object")
            continue
        aid = a.get("id")
        if not _is_nonempty_str(aid):
            errors.append(f'agents[{i}]: missing required field "id" (non-empty string)')
        elif aid in ("start", "output"):
            errors.append(f'agents[{i}]: id {aid!r} is reserved')
        elif aid in seen_ids:
            errors.append(f"agents[{i}]: duplicate id {aid!r}")
        else:
            seen_ids.add(aid)
        kind = _kind(a)
        if kind not in KINDS:
            errors.append(
                f"agents[{i}] {aid!r}: kind {kind!r} is not one of: " + ", ".join(KINDS)
            )
            continue
        if "max_loop_runs" in a:   # how many passes the loop this component gates may make (engine default 200)
            runs = a["max_loop_runs"]
            if type(runs) is not int or runs < 1:
                errors.append(f'agents[{i}] {aid!r}: "max_loop_runs" must be a whole number of 1 or more, got {runs!r}')
        if kind == "output":
            for bad in ("tools", "provider", "instructions", "playbook", "component"):
                if a.get(bad):
                    errors.append(f'agents[{i}] {aid!r}: output node cannot have "{bad}"')
            continue
        if kind == "playbook":
            if not _is_nonempty_str(a.get("playbook")) and _playbook_input_field(a) is None:
                errors.append(f'agents[{i}] {aid!r}: playbook node needs "playbook": a key, '
                              f'or {{"from_input": "<field>"}} to take it from the input')
            for bad in ("tools", "provider", "instructions"):
                if a.get(bad):
                    errors.append(
                        f'agents[{i}] {aid!r}: playbook node cannot have "{bad}" '
                        f'(the playbook defines its own)'
                    )
            continue
        if kind == "component":
            if not _is_nonempty_str(a.get("component")):
                errors.append(f'agents[{i}] {aid!r}: component node needs "component" (non-empty string)')
            if a.get("args") is not None and not isinstance(a.get("args"), dict):
                errors.append(f'agents[{i}] {aid!r}: "args" must be an object')
            continue
        if kind == "workflow":
            if not _is_nonempty_str(a.get("workflow")):
                errors.append(f'agents[{i}] {aid!r}: workflow node needs "workflow" (a saved workflow\'s name)')
            elif a["workflow"] == simple.get("name"):
                errors.append(f"workflow {a['workflow']!r} cannot use itself")   # the app's words
            if "name" in a and not _is_nonempty_str(a["name"]):
                errors.append(f'agents[{i}] {aid!r}: "name" must be a non-empty string')
            for bad in a:
                if bad not in WORKFLOW_KEYS and not (bad == "agent_template_id" and a[bad] is None):
                    errors.append(f'agents[{i}] {aid!r}: workflow node cannot have "{bad}"')
            continue
        if not _is_nonempty_str(a.get("name")):
            errors.append(f'agents[{i}] {aid!r}: missing required field "name"')
        provider = a.get("provider")
        if not _is_nonempty_str(provider):
            errors.append(f'agents[{i}] {aid!r}: missing required field "provider"')
        elif provider not in ALLOWED_PROVIDERS:
            allowed = ", ".join(sorted(ALLOWED_PROVIDERS))
            errors.append(
                f"agents[{i}] {aid!r}: provider {provider!r} is not in allowed set ({allowed})"
            )
        if not _is_nonempty_str(a.get("instructions")):
            errors.append(f'agents[{i}] {aid!r}: missing required field "instructions"')
        if kind == "dispatcher":
            # Its tools and skills are not used, and a template would bring its own agent type.
            for bad in ("tools", "skill", "skill_binding", "agent_template_id"):
                if bad not in a:
                    continue
                match bad:   # no tools and no template are fine; a skill field is refused even when null
                    case "tools" if a[bad] in (None, []):
                        continue
                    case "agent_template_id" if a[bad] is None:
                        continue
                errors.append(f'agents[{i}] {aid!r}: dispatcher node cannot have "{bad}"')
            for key in ("routing", "unclear"):
                if key in a and not _is_nonempty_str(a[key]):
                    errors.append(f'agents[{i}] {aid!r}: "{key}" must be a non-empty string')
            if a.get("routing") == "llm" and _is_nonempty_str(a.get("unclear")):   # the engine never reads it
                errors.append(f'dispatcher {aid!r}: unclear applies only with a decision provider '
                              f'\u2014 drop it or drop "routing": "llm"')
            continue
        tools = a.get("tools", [])
        if not isinstance(tools, list) or any(not isinstance(t, str) for t in tools):
            errors.append(f"agents[{i}] {aid!r}: \"tools\" must be a list of strings")
        sb = a.get("skill_binding")
        if sb is not None and not isinstance(sb, (str, dict)):
            errors.append(
                f"agents[{i}] {aid!r}: \"skill_binding\" must be a string (skill dir_name) "
                f"or an object with name/dir_name/source"
            )

    valid_targets = seen_ids | {"start", "output"}
    kinds = {a.get("id"): _kind(a) for a in agents if isinstance(a, dict)}
    for i, edge in enumerate(flow):
        if not (isinstance(edge, list) and len(edge) == 2):
            errors.append(f"flow[{i}]: must be a [from, to] pair, got {edge!r}")
            continue
        f, t = edge
        if not _is_nonempty_str(f) or not _is_nonempty_str(t):
            errors.append(f"flow[{i}]: both endpoints must be non-empty strings")
            continue
        f_full = f
        f, exit_name = _split_endpoint(f)
        if exit_name is not None:
            k = kinds.get(f)
            if k == "playbook":
                if exit_name not in PLAYBOOK_EXITS:
                    errors.append(
                        f"flow[{i}]: playbook {f!r} has no exit {exit_name!r}; "
                        f"use one of: " + ", ".join(PLAYBOOK_EXITS)
                    )
            elif k != "component" and not (f == "start" and isinstance(start, dict) and start.get("option")):
                errors.append(
                    f"flow[{i}]: {f_full!r}: only playbook and component nodes, "
                    f"and a Start with an option, have named exits"
                )
        if f not in valid_targets:
            known = ", ".join(sorted(valid_targets))
            errors.append(f"flow[{i}]: unknown source id {f!r} — known ids: {known}")
        if t not in valid_targets:
            known = ", ".join(sorted(valid_targets))
            errors.append(f"flow[{i}]: unknown target id {t!r} — known ids: {known}")
        if f == "output" or kinds.get(f) == "output":
            errors.append(f"flow[{i}]: output {f!r} cannot be a source")
        if t == "start":
            errors.append(f"flow[{i}]: 'start' cannot be a target")

    return errors, agents, flow


def validate_dispatchers(agents: list, flow: list) -> list[str]:
    """A dispatcher's outgoing edges are the menu it picks ONE child from. Playbooks and outputs are never
    on the menu, so a playbook child, a menu left empty and an `unclear` off the menu are refused."""
    by_id = {a["id"]: a for a in agents if isinstance(a, dict) and _is_nonempty_str(a.get("id"))}
    errors: list[str] = []
    for did, a in by_id.items():
        if _kind(a) != "dispatcher":
            continue
        children = dict.fromkeys(   # ordered, no repeats
            e[1] for e in flow
            if isinstance(e, list) and len(e) == 2 and isinstance(e[1], str) and _split_endpoint(e[0])[0] == did)
        choices = []
        for child in children:
            if child not in by_id or child == did:
                continue   # the implicit "output", or an edge already reported
            match _kind(by_id[child]):
                case "playbook":
                    errors.append(f"dispatcher {did!r}: a playbook is never one of a dispatcher's choices "
                                  f"(edge to {child!r}); put an agent, a component or another dispatcher there")
                case "output":
                    pass
                case _:
                    choices.append(child)
        if not choices:
            errors.append(f"dispatcher {did!r}: has no choices; add an edge to an agent, a component "
                          f"or another dispatcher")
        # The engine picks from the menu by name (first match, ignoring case) and trims the saved unclear name.
        first_with: dict[str, str] = {}
        for child in choices:
            name = _display_name(by_id[child])
            if not isinstance(name, str) or not name.strip():
                continue   # a missing name is already reported
            if name != name.strip():
                errors.append(f"dispatcher {did!r}: choice {child!r} is named {name!r}; "
                              f"remove the spaces around the name")
            other = first_with.setdefault(name.strip().lower(), child)
            if other != child:
                errors.append(f"dispatcher {did!r}: choices {other!r} and {child!r} have the same name "
                              f'{name.strip()!r}; give each a distinct "name"')
        unclear = a.get("unclear")
        if _is_nonempty_str(unclear) and unclear not in choices:
            errors.append(f'dispatcher {did!r}: "unclear" {unclear!r} is not one of its choices; use one of: '
                          + (", ".join(choices) or "(none)"))
    return errors


def _reach(children: dict, first) -> set:
    """Every node reachable from the nodes in `first`, those included."""
    seen: set = set()
    todo = list(first)
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo.extend(children.get(n, ()))
    return seen


def _without(children: dict, cut: set) -> dict:
    return {f: [t for t in ts if (f, t) not in cut] for f, ts in children.items()}


def find_loops(node_ids: list[str], links: list[tuple[str, str]], component_ids: set[str]):
    """The engine's loop rule, ported from WorkflowGraphAnalyzer::loops(); node and link order matter.

    A depth-first walk from "start" meets a node still open: that link closes a loop, whose members are every
    node both ways connected to it. The loop can run when a component among them has a link leaving it; the
    link the engine then opens is the first member's link back into that component.
    Returns (loops as [(members, component the loop is opened at, or None when it cannot run)], links the engine opens).
    """
    children: dict[str, list[str]] = {n: [] for n in node_ids}
    for f, t in links:
        children[f].append(t)

    state: dict[str, str] = {}
    back: list[tuple[str, str]] = []

    def visit(n: str) -> None:
        state[n] = "open"
        for m in children[n]:
            if state.get(m) == "open":
                back.append((n, m))
            elif m not in state:
                visit(m)
        state[n] = "done"

    visit("start")

    loops: list[tuple[list[str], str | None]] = []
    opened: set[tuple[str, str]] = set()
    for source, head in back:
        # Same order as the engine's walk: it decides which component and which link are taken.
        order, todo = {head: None}, [head]
        while todo:
            for m in children[todo.pop()]:
                if m not in order:
                    order[m] = None
                    todo.append(m)
        members = [n for n in order if source in _reach(children, [n])]
        gate = next((n for n in members if n in component_ids and any(t not in members for t in children[n])), None)
        loops.append((members, gate))
        if gate is not None:
            opened.add(next(((n, gate) for n in members if gate in children[n]), (source, head)))
    return loops, opened


def validate_loops(node_ids: list[str], links: list[tuple[str, str]], component_ids: set[str],
                   limited_ids: list[str] = ()) -> list[str]:
    """One error per loop the engine would refuse or misrun.

    limited_ids: the nodes carrying max_loop_runs, which the runners read only from a loop's gating component.
    """
    loops, opened = find_loops(node_ids, links, component_ids)
    children: dict[str, list[str]] = defaultdict(list)
    for f, t in links:
        children[f].append(t)
    left = _without(children, opened)
    # What "start" no longer reaches once the loops are opened: a loop entered elsewhere than its component.
    cut_off = _reach(children, ["start"]) - _reach(left, ["start"])
    gates: dict[str, set] = defaultdict(set)   # loop (its members) -> the components it is opened at
    for members, gate in loops:
        gates[", ".join(sorted(members))].add(gate)
    errors: dict[str, None] = {}   # ordered, no repeats
    for names, at in gates.items():
        if None in at:
            errors[f"graph: cycle through {names} \u2014 {LOOP_NEEDS}"] = None
            continue
        members = names.split(", ")
        if cut_off.intersection(members):
            errors[f"graph: loop through {names} \u2014 a loop starts at its component: link into '{min(at)}' "
                   f"from outside the loop, and come back to it from the loop's last node"] = None
            continue
        # What still goes round once the engine has opened the loop.
        round_again = {n: _reach(left, left.get(n, ())) for n in members}
        for n, reached in round_again.items():
            if n not in reached:
                continue
            cycle = [m for m in reached if n in _reach(left, left.get(m, ()))]
            if at & set(cycle):   # a second link back into the component
                errors[f"graph: cycle through {names} \u2014 {ONE_LINK_BACK}"] = None
            else:                 # a loop of its own inside this one
                errors[f"graph: cycle through {', '.join(sorted(cycle))} \u2014 {NO_NESTING}"] = None
    gating = {gate for _, gate in loops}
    for n in limited_ids:
        if n not in gating:
            errors[f"'{n}': max_loop_runs goes on the loop's component "
                   f"(the code node the loop is entered at)"] = None
    return list(errors)


def layout_links(node_ids: list[str], links: list[tuple[str, str]], component_ids: set[str]) -> list:
    """The links that set the columns: all but the closing ones, so a loop's body sits right of its component."""
    _, opened = find_loops(node_ids, links, component_ids)
    return [[f, t] for f, t in links if (f, t) not in opened]


def validate_graph(agent_ids: list[str], flow: list[list[str]], output_ids: set[str] | None = None,
                   component_ids: set[str] | None = None, limited_ids: list[str] = ()) -> list[str]:
    """Structural graph checks. Returns aggregated errors; never raises.

    output_ids: the declared output nodes (kind "output"); they and the implicit "output" are the termini.
    """
    errors: list[str] = []
    terminals = {"output"} | set(output_ids or ())

    valid_nodes = set(agent_ids) | {"start", "output"}
    out_edges: dict[str, list[str]] = defaultdict(list)
    in_edges: dict[str, list[str]] = defaultdict(list)
    clean_flow: list[tuple[str, str]] = []
    for edge in flow:
        if not (isinstance(edge, list) and len(edge) == 2):
            continue
        f, t = edge
        if not (isinstance(f, str) and isinstance(t, str)):
            continue
        f = _split_endpoint(f)[0]
        if f not in valid_nodes or t not in valid_nodes:
            continue
        clean_flow.append((f, t))
        out_edges[f].append(t)
        in_edges[t].append(f)

    if not any(t in terminals for _, t in clean_flow):
        errors.append('graph: no edge ends at "output" (or an output node) — workflow must have a terminus')

    # Loops, walked in the saved graph's node order. Unreachable ones are reported as unreachable below.
    node_order = list(dict.fromkeys(["start", *agent_ids, "output"]))
    errors += validate_loops(node_order, clean_flow, set(component_ids or ()), limited_ids)

    # Reachability from start
    reachable_from_start: set[str] = set()
    stack = ["start"]
    while stack:
        n = stack.pop()
        if n in reachable_from_start:
            continue
        reachable_from_start.add(n)
        stack.extend(out_edges[n])
    for aid in agent_ids:
        if aid not in reachable_from_start:
            errors.append(
                f'graph: agent {aid!r} is not reachable from "start" — '
                f'add an edge that leads to it'
            )

    # Path to output (reverse reachability)
    reaches_output: set[str] = set()
    stack = list(terminals)
    while stack:
        n = stack.pop()
        if n in reaches_output:
            continue
        reaches_output.add(n)
        stack.extend(in_edges[n])
    for aid in agent_ids:
        if aid not in reaches_output and aid not in terminals:
            errors.append(
                f'graph: agent {aid!r} has no path to "output" — '
                f'add an edge from {aid!r} (directly or via other agents) to "output"'
            )

    return errors


def compute_levels(node_ids: list[str], flow: list[list[str]]) -> dict[str, int]:
    """Longest path from any source = column for left-to-right layout."""
    out_edges: dict[str, list[str]] = defaultdict(list)
    in_edges: dict[str, list[str]] = defaultdict(list)
    for f, t in flow:
        out_edges[f].append(t)
        in_edges[t].append(f)

    in_deg = {n: len(in_edges[n]) for n in node_ids}
    queue = deque(n for n in node_ids if in_deg[n] == 0)
    topo: list[str] = []
    while queue:
        n = queue.popleft()
        topo.append(n)
        for m in out_edges[n]:
            in_deg[m] -= 1
            if in_deg[m] == 0:
                queue.append(m)

    level = {n: 0 for n in node_ids}
    for n in topo:
        for m in out_edges[n]:
            if level[n] + 1 > level[m]:
                level[m] = level[n] + 1
    return level


def compute_positions(
    node_ids: list[str], levels: dict[str, int], declaration_order: list[str]
) -> dict[str, dict[str, int]]:
    """Place by column (level) and distribute siblings vertically.

    Within a column, siblings keep their declaration order (top to bottom).
    """
    order_index = {n: i for i, n in enumerate(declaration_order)}
    by_level: dict[int, list[str]] = defaultdict(list)
    for n, lvl in levels.items():
        by_level[lvl].append(n)

    positions: dict[str, dict[str, int]] = {}
    for lvl, ns in by_level.items():
        ns_sorted = sorted(ns, key=lambda n: order_index.get(n, 0))
        x = BASE_X + lvl * COL_WIDTH
        n_rows = len(ns_sorted)
        for i, n in enumerate(ns_sorted):
            offset = i - (n_rows - 1) / 2.0
            y = int(round(BASE_Y + offset * ROW_HEIGHT))
            positions[n] = {"x": x, "y": y}
    return positions


def build_start_node(node_id: str, simple: dict, position: dict) -> dict:
    s = simple["start"]
    return {
        "id": node_id,
        "node_type": "start",
        "type": "start",
        "agent_id": None,
        "agent_name": None,
        "config": {
            "agent_type": None,
            "type": "start",
            "prompt": s.get("prompt", ""),
            "documents": s.get("documents", []),
            **(
                {"start_option_ref": s["option"], "start_args": s.get("args") or {}}
                if s.get("option") else {}
            ),
        },
        "position": position,
        "pos_x": position["x"],
        "pos_y": position["y"],
    }


def build_output_node(node_id: str, position: dict) -> dict:
    return {
        "id": node_id,
        "node_type": "output",
        "type": "output",
        "agent_id": None,
        "agent_name": None,
        "config": {
            "agent_type": None,
            "type": "output",
        },
        "position": position,
        "pos_x": position["x"],
        "pos_y": position["y"],
    }


def _expand_skill_binding(sb) -> dict | None:
    """Accept string (dir_name) or full object; emit canonical bound_skill or None."""
    if sb is None:
        return None
    if isinstance(sb, str):
        name = sb.strip()
        if not name:
            return None
        return {"id": f"local:{name}", "name": name, "source": "local", "dir_name": name}
    if isinstance(sb, dict):
        name = sb.get("name") or sb.get("dir_name")
        source = sb.get("source", "local")
        dir_name = sb.get("dir_name") or name
        sb_id = sb.get("id") or f"{source}:{name}"
        return {"id": sb_id, "name": name, "source": source, "dir_name": dir_name}
    return None


def build_agent_node(node_id: str, agent: dict, position: dict) -> dict:
    template_id = agent.get("agent_template_id")
    bound = _expand_skill_binding(agent.get("skill_binding"))
    return {
        "id": node_id,
        "node_type": "agent",
        "type": "agent",
        "agent_id": template_id,
        "agent_name": agent.get("name", ""),
        "config": {
            "agent_type": "worker",
            "type": "agent",
            "model": agent.get("model", ""),
            "tools": agent.get("tools", []),
            "agent_id": template_id,
            "settings": {
                "max_tokens": agent.get("max_tokens", DEFAULT_MAX_TOKENS),
                "temperature": agent.get("temperature", DEFAULT_TEMPERATURE),
            },
            "agent_name": agent.get("name", ""),
            "isTemplate": False,
            "bound_skill": bound,
            "description": agent.get("description", ""),
            "instructions": agent.get("instructions", ""),
            "output_schema": None,
            "skill_content": agent.get("skill", ""),
            "agent_provider": agent.get("provider", ""),
            "merge_strategy": "labeled",
            "output_schema_id": agent.get("output_schema_id"),
        },
        "position": position,
        "pos_x": position["x"],
        "pos_y": position["y"],
    }


def build_dispatcher_node(node_id: str, agent: dict, position: dict, by_id: dict) -> dict:
    """An agent node the engine routes from. `unclear` is saved as the child's NAME (node ids change on save)."""
    node = build_agent_node(node_id, agent, position)
    config = node["config"]
    config["agent_type"] = "dispatcher"
    config["tools"] = []
    if "routing" in agent:
        config["settings"]["routing_mode"] = agent["routing"]
    if "unclear" in agent:
        config["settings"]["unclear_branch"] = _display_name(by_id[agent["unclear"]])
    return node


def build_playbook_node(node_id: str, agent: dict, position: dict) -> dict:
    field = _playbook_input_field(agent)
    name = agent.get("name") or (f"Playbook from {field}" if field else agent["playbook"])
    source = ({"playbook_id": None, "playbook_source": "input", "playbook_input_field": field}
              if field else {"playbook_ref": agent["playbook"]})
    return {
        "id": node_id,
        "node_type": "playbook",
        "type": "playbook",
        "agent_id": None,
        "agent_name": name,
        "config": {
            "type": "playbook",
            "node_type": "playbook",
            "name": name,
            **source,
            "exits": list(PLAYBOOK_EXITS),
            "writes_enabled": True,
            "agent_provider": "claude",
            "mcp_servers": [],
        },
        "position": position,
        "pos_x": position["x"],
        "pos_y": position["y"],
    }


def _display_name(a: dict) -> str:
    """The name a node carries on the canvas and on a dispatcher's menu."""
    match _kind(a):
        case "component":
            return a.get("name") or a.get("component", "")
        case "workflow":
            return a.get("name") or a.get("workflow", "")
        case _:
            return a.get("name", "")


def build_component_node(node_id: str, agent: dict, position: dict) -> dict:
    name = _display_name(agent)
    return {
        "id": node_id,
        "node_type": "code",
        "type": "code",
        "agent_id": None,
        "agent_name": name,
        "config": {
            "type": "code",
            "name": name,
            "code_component_ref": agent["component"],
            "args": agent.get("args") or {},
        },
        "position": position,
        "pos_x": position["x"],
        "pos_y": position["y"],
    }


def build_workflow_node(node_id: str, agent: dict, position: dict) -> dict:
    """A saved workflow run as one step. The app turns workflow_ref into workflow_id when it saves."""
    name = _display_name(agent)
    return {
        "id": node_id,
        "node_type": "workflow",
        "type": "workflow",
        "agent_id": None,
        "agent_name": name,
        "config": {
            "type": "workflow",
            "name": name,
            "workflow_ref": agent["workflow"],
        },
        "position": position,
        "pos_x": position["x"],
        "pos_y": position["y"],
    }


def compile_workflow(simple: dict, warnings: list[str] | None = None) -> dict:
    """warnings: when a list, receives the problems the app may still refuse (an unsaved playbook key)."""
    schema_errors, agents, flow = validate_schema(simple)

    # Graph validation runs on whatever made it through schema, ignoring malformed
    # entries. Errors from both phases are aggregated so the LLM sees the full picture.
    valid_agent_ids = [
        a["id"] for a in agents
        if isinstance(a, dict) and _is_nonempty_str(a.get("id"))
        and a.get("id") not in ("start", "output")
    ]
    # Drop duplicates (already flagged by schema validator).
    seen = set()
    agent_ids: list[str] = []
    for aid in valid_agent_ids:
        if aid not in seen:
            seen.add(aid)
            agent_ids.append(aid)

    output_ids = {a["id"] for a in agents if isinstance(a, dict) and _kind(a) == "output" and a.get("id") in seen}
    component_ids = {a["id"] for a in agents
                     if isinstance(a, dict) and _kind(a) == "component" and a.get("id") in seen}
    limited_ids = list(dict.fromkeys(
        a["id"] for a in agents if isinstance(a, dict) and "max_loop_runs" in a and a.get("id") in seen))
    graph_errors = validate_graph(agent_ids, flow, output_ids, component_ids, limited_ids)

    # Strict MCP function-name validation. Catalog missing → hard fail
    # (the app refreshes it at startup; if it's gone, something upstream
    # is broken). Catalog present but empty → fine, but any mcp_* in
    # tools will be rejected with a "no MCPs configured" error.
    try:
        mcp_catalog = load_mcp_catalog()
        mcp_errors = validate_mcp_tools(agents, mcp_catalog)
    except FileNotFoundError as e:
        mcp_errors = [f"catalog: {e}"]

    output_errors = validate_output(simple)
    components_catalog = load_components_catalog()
    ref_errors = validate_refs(simple, agents, flow, components_catalog, warnings)
    dispatcher_errors = validate_dispatchers(agents, flow)
    all_errors = schema_errors + graph_errors + dispatcher_errors + mcp_errors + output_errors + ref_errors
    if all_errors:
        raise ValidationError(all_errors)

    # The implicit "output" exists when an edge reaches it, or when no output node is declared.
    uses_output = any(t == "output" for _, t in flow) or not output_ids
    declaration_order = ["start", *agent_ids] + (["output"] if uses_output else [])
    node_ids = list(declaration_order)
    base_flow = [[_split_endpoint(f)[0], t] for f, t in flow]
    levels = compute_levels(node_ids, layout_links(node_ids, [tuple(e) for e in base_flow], component_ids))
    positions = compute_positions(node_ids, levels, declaration_order)

    # Numeric DSL ids in declaration order: 1=start, 2..N+1=agents, N+2=output.
    dsl_id = {"start": "1"}
    for i, aid in enumerate(agent_ids, start=2):
        dsl_id[aid] = str(i)
    if uses_output:
        dsl_id["output"] = str(len(agent_ids) + 2)

    # Optional output block: auto-bind a formatter skill on terminal agents (edge -> "output").
    out_cfg = simple.get("output") or {}
    formatter = FORMAT_SKILL.get(out_cfg.get("format", "md"))
    if formatter:
        terminal_ids = {f for f, t in base_flow if t == "output"}
        for a in agents:
            if isinstance(a, dict) and _kind(a) == "agent" and a.get("id") in terminal_ids and not a.get("skill_binding"):
                a["skill_binding"] = formatter

    start_option = resolve_start_option(simple, components_catalog)
    nodes = [build_start_node(dsl_id["start"], {**simple, "start": {**simple["start"], **(
        {"option": start_option} if start_option else {})}}, positions["start"])]
    by_id = {a["id"]: a for a in agents}
    for a in agents:
        builder = {"playbook": build_playbook_node, "component": build_component_node,
                   "workflow": build_workflow_node,
                   "dispatcher": lambda nid, ag, pos: build_dispatcher_node(nid, ag, pos, by_id),
                   "output": lambda nid, _a, pos: build_output_node(nid, pos)}.get(_kind(a), build_agent_node)
        node = builder(dsl_id[a["id"]], a, positions[a["id"]])
        if "max_loop_runs" in a:
            node["config"]["max_loop_runs"] = a["max_loop_runs"]
        nodes.append(node)
    if uses_output:
        nodes.append(build_output_node(dsl_id["output"], positions["output"]))
    kind_of = {a["id"]: _kind(a) for a in agents if isinstance(a, dict)}

    edges = []
    for f, t in flow:
        base, exit_name = _split_endpoint(f)
        e = {"from": dsl_id[base], "to": dsl_id[t]}
        if exit_name is not None and kind_of.get(base) == "playbook":
            e["from_port"] = f"output_{PLAYBOOK_EXITS.index(exit_name) + 1}"   # fixed exits: no lookup needed
        elif exit_name is not None:
            e["from_port_name"] = exit_name
        else:
            e["from_port"] = "output_1"
        edges.append(e)

    return {
        "name": simple["name"],
        "description": simple.get("description", ""),
        "definition": {
            "runtime_mode": "batch",
            "nodes": nodes,
            "edges": edges,
        },
        "triggers": {"schedule": {"enabled": False}},
        "output_storage_enabled": 1 if out_cfg.get("store", False) else 0,
        "output_folder": (out_cfg.get("folder") or None),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Compile a simplified workflow JSON into the full Workflow DSL."
    )
    p.add_argument("-i", "--input", required=True, help="path to simplified workflow JSON")
    p.add_argument("-o", "--output", required=True, help="path to write the DSL JSON")
    args = p.parse_args(argv)

    try:
        simple = json.loads(Path(args.input).read_text())
    except FileNotFoundError:
        print(f"error: input file not found: {args.input}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: input is not valid JSON: {e}", file=sys.stderr)
        return 2

    warnings: list[str] = []
    try:
        dsl = compile_workflow(simple, warnings)
    except ValidationError as e:
        print(
            f"compile error: {len(e.errors)} problem(s) found\n\n  - "
            + "\n  - ".join(e.errors),
            file=sys.stderr,
        )
        return 1

    Path(args.output).write_text(json.dumps(dsl, indent=2))
    n_nodes = len(dsl["definition"]["nodes"])
    n_edges = len(dsl["definition"]["edges"])
    print(f"wrote {args.output} ({n_nodes} nodes, {n_edges} edges)")
    for w in warnings:
        print(f"warning: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
