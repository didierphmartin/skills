---
name: workflow-compile
description: "Compile a multi-agent workflow FROM INTENT into the Workflow DSL the engine runs. USE scripts/compile.py whenever a request decomposes into multiple steps or independent sources — EVEN IF the user never says 'workflow' or 'agents'. Triggers: 'research X and Y [in parallel] then combine/synthesize', 'do A then B then C', 'fan out to researchers and merge', any research→write→publish pipeline, 'route each request to the right agent' (dispatcher), 'run my saved workflow X as a step', 'for each item…' (loop). RECOGNIZE PARALLELISM: for independent lookups then a merge, emit MULTIPLE edges from 'start' (fan-out) into a synthesizer (fan-in) — don't chain them. You author compact JSON (start prompt + nodes: agents, playbooks, components, dispatchers, saved workflows; flow edges, loops allowed); compile.py validates (reachability, loops, providers, MCP allowlist) and writes the DSL to /outputs/. Reserved ids 'start'/'output'. Do NOT use for: editing one agent's prompt, running a workflow, or non-workflow JSON."
license: MIT
requires-skills: []
metadata:
  version: 0.1.0
  origin: synergyAI custom
allowed-tools: run_skill_script
context-references: references/mcp-catalog.md, references/components-catalog.md
inject-default-provider: true
---

# workflow-compile

## CRITICAL — runtime contract (read first)

You MUST call `run_skill_script` with `scripts/compile.py` to produce the workflow file. Specifically:

- **Never claim a workflow was created unless you called `run_skill_script` and got `exit_code: 0`.** Pasting the simplified JSON in chat is not a deliverable — only the compiled DSL written to `/outputs/` is.
- **Write the simplified JSON yourself.** You compose it from the user's intent. Don't ask the user to write JSON.
- **Pass the output path in `read_outputs`** so the user sees the compiled DSL file.
- **If `compile.py` returns errors**, read them, fix the simplified JSON, and call again. Errors are aggregated — fix all in one revision, don't iterate one-at-a-time.

---

## What this skill does

You author a workflow in a **compact "simplified language"** (one JSON object with `start`, `agents`, `flow`). The script compiles it into the **full Workflow DSL** that the engine loads — positioned nodes, edges with ports, full agent configs, defaults, layout, the whole shape.

```
simplified JSON  ──▶  scripts/compile.py  ──▶  full DSL JSON  ──▶  /outputs/<name>.json
```

The user then imports the DSL into the workflow editor (or, later, the skill will POST it directly to the backend).

## Step-by-step

1. **Write the simplified JSON** to `/scratch/<name>.simple.json` based on the user's request. Use the shape in [References](#references) below.
2. **Assign MCP tools per agent.** For each agent (dispatchers take no tools), consult `references/mcp-catalog.md` and populate its `tools` array with every function whose description matches the agent's task (see [Tools](#tools--match-each-agent-to-the-mcp-functions-it-needs)). This is where a workflow gets its live-data capability — don't skip it.
3. **Call `run_skill_script`** with:
   - `script_path`: `scripts/compile.py`
   - `argv`: `["-i", "/scratch/<name>.simple.json", "-o", "/outputs/<name>.json"]`
   - `read_outputs`: `["/outputs/<name>.json"]`
4. **If it errors**, read the aggregated error list, rewrite the simplified JSON, call again. The error messages name the exact field and the fix.
5. **On success**, briefly tell the user the workflow has been saved and summarize the graph (1–3 bullets: number of agents, providers used, fan-out/fan-in structure). Don't paste the DSL.

## The simplified language

```jsonc
{
  "name": "...",                    // required
  "description": "...",             // optional
  "start": {
    "prompt": "...",                // required — user-facing kickoff prompt
    "documents": []                 // optional — paths or full doc objects
  },
  "agents": [                       // required, ≥1
    {
      "id": "researcher",           // required — referenced by flow edges; NOT "start" or "output"
      "name": "Research Agent",     // required — display name
      "description": "...",         // optional
      "provider": "deepseek",       // required — use the "Default provider" from the directive at the END of this skill unless the user names one
                                    //   allowed: openai, anthropic (=Claude), kimi, grok, deepseek, gemini — the ONLY supported providers
      "instructions": "...",        // required — system prompt
      "skill": "...",               // optional — inline procedure / output-format guidance
      "tools": [],                  // attach MCP functions matching this agent's task (see Tools); each entry must appear verbatim in references/mcp-catalog.md
      "skill_binding": "medium-format",  // optional — bind a folder-backed skill (string = dir_name)
      "agent_template_id": null,    // optional — int, if binding to an existing template
      "model": "",                  // optional — empty lets the engine pick the default
      "max_tokens": 4096,           // optional — default 4096
      "temperature": 0.7,           // optional — default 0.7
      "output_schema_id": null      // optional — int, if binding to a structured-output schema
    }
  ],
  "flow": [                         // required — directed edges
    ["start", "researcher"],
    ["researcher", "output"]
  ]
}
```

### Reserved ids and structural rules

- `"start"` is the implicit entry node (carries the user prompt + documents). It can only be a **source** in `flow`.
- `"output"` is the implicit terminus node. It can only be a **target** in `flow`.
- Exactly one start. One output by default; when paths must end separately, declare more (see below).
- A cycle is allowed only as a [loop](#loops) through a code component that has an exit out of it.
- Every agent must be **reachable from `"start"`** AND have a **path to `"output"`** — no orphans, no dead branches.
- At least one edge must end at `"output"` or at a declared output node.

### Playbook and component nodes, Start option, named exits, several outputs

**Names come from `references/components-catalog.md`** (Start options, components with their exits, saved playbook
keys, saved workflows). Copy them verbatim: the app looks them up by exact name and refuses the whole workflow if one is unknown.
The compiler checks them and suggests the closest real name.

- `{"id","kind":"playbook","playbook":"<key>","name"?}` runs a saved playbook; it needs no provider, instructions or tools (`tools` is an error). Its exits are `done` and `failed`.
- `{"id","kind":"playbook","playbook":{"from_input":"playbook"},"name"?}` runs the playbook **named in the input** (e.g. the job a Start option claimed) instead of a fixed one. Use it for "run the playbook named in the job/ticket/task".
- `{"id","kind":"component","component":"<name>","args"?:{}}` runs a code component; its exits are the ones the catalog lists.
- `start` may carry `"option":"<Start option>"` (its name, or the label shown in quotes) and `"args":{}` instead of a prompt (arg JSON types are kept).
- A flow source may be `"<id>.<exit>"`, e.g. `["pb.failed","back"]` or `["start.job","pb"]`; plain `"<id>"` uses the default port. Exits you don't connect simply end the run there.
- `{"id","kind":"output"}` declares an extra output node, for "each path ends at its own Output". It can only be a target. The implicit `"output"` is emitted only when an edge reaches it.

Example — a Start option, the playbook named in the job, separate ends:
```jsonc
{ "name": "ServiceNow jobs", "start": {"option": "ServiceNow: On New Job"},
  "agents": [
    {"id": "pb", "kind": "playbook", "playbook": {"from_input": "playbook"}, "name": "Playbook from the job"},
    {"id": "close", "kind": "component", "component": "ServiceNow: complete job"},
    {"id": "back", "kind": "component", "component": "ServiceNow: hand back"},
    {"id": "end_done", "kind": "output"}, {"id": "end_back", "kind": "output"}, {"id": "end_error", "kind": "output"}],
  "flow": [["start.job", "pb"], ["start.error", "end_error"], ["pb.done", "close"], ["pb.failed", "back"],
           ["close.closed", "end_done"], ["back.handed_back", "end_back"]] }
```

### Dispatchers, workflows as a step, loops

**Dispatcher** — an agent that reads its input and picks **ONE** of the nodes it has an edge to (not fan-out: the
others do not run).

- `{"id","kind":"dispatcher","name","provider","instructions","routing"?,"unclear"?,"model"?,"max_tokens"?,"temperature"?}`
- Its outgoing edges are its menu. The choice is made **by name**, so give each choice a distinct `name` (case is
  ignored) without surrounding spaces. A choice is an agent, a component, a saved workflow or another dispatcher; a
  playbook is never one.
- `"unclear"`: the **id** of the choice to take when none clearly fits. `"routing"`: `"llm"` or a decision-provider
  key; leave it out for the app's default.
- No `tools`, `skill`, `skill_binding` or `agent_template_id` (a dispatcher does not use them), and no named exits.
- `"unclear"` applies only with a decision provider: do not give it with `"routing": "llm"`.

```jsonc
"agents": [
  {"id": "triage", "kind": "dispatcher", "name": "Triage", "provider": "deepseek",
   "instructions": "Send billing questions to Billing, technical ones to Tech support.", "unclear": "tech"},
  {"id": "bill", "name": "Billing", "provider": "deepseek", "instructions": "Answer the billing question."},
  {"id": "tech", "name": "Tech support", "provider": "deepseek", "instructions": "Answer the technical question."}],
"flow": [["start", "triage"], ["triage", "bill"], ["triage", "tech"], ["bill", "output"], ["tech", "output"]]
```

**A saved workflow as a step** — `{"id","kind":"workflow","workflow":"<saved name>","name"?}` runs a workflow the
user has already saved; it can be a dispatcher's choice. It takes no other field (no
provider, instructions, tools or args), and `name`, when given, is a non-empty string.

- Copy the name **exactly** (case and spaces included) from `## Workflows` in `references/components-catalog.md`;
  the app writes the user's saved workflows there at start-up. A workflow cannot be written inline.
- A workflow cannot use itself: `workflow` must differ from the top-level `name`.
- When saving, the app refuses an unknown name (`workflow '<name>'` under `unknown references:`) and a workflow that
  uses itself (`workflow '<name>' cannot use itself`).

```jsonc
"agents": [{"id": "check", "kind": "workflow", "workflow": "Sub-workflow test B"}],
"flow": [["start", "check"], ["check", "output"]]
```

#### Loops

Draw the edge back. The engine's rule: **a loop needs a code node with an exit out of it** — a `component` in the
cycle with at least one exit whose edge leaves the cycle (to `output` is fine). That exit ends the loop.

- A loop is **entered at its component**: the link from outside the loop goes into the component, and the loop's
  last node links back to it. A loop entered at another node is refused (the component would run with no input).
- Only **one** link may come back into that component: when the body branches, join the branches in one node first.
- A loop cannot be nested inside another.
- `"max_loop_runs": <whole number ≥ 1>` (only on the loop's component) limits the passes; the
  engine's default is 200.

```jsonc
"agents": [
  {"id": "each", "kind": "component", "component": "Enumerator", "max_loop_runs": 20},
  {"id": "work", "name": "Process item", "provider": "deepseek", "instructions": "Process the item."},
  {"id": "report", "name": "Report", "provider": "deepseek", "instructions": "Report on all the items."}],
"flow": [["start", "each"], ["each.item", "work"], ["work", "each"], ["each.end", "report"], ["report", "output"]]
```

`Enumerator` (exits `item`, `end`) is an example: use a component of the user's catalog that has an exit to carry on
and an exit to stop. If none exists, say so instead of inventing one.

[`references/example-dispatch-loop.simple.json`](references/example-dispatch-loop.simple.json) puts all three
together.

### Fan-out and fan-in

- **Fan-out (parallel execution)**: multiple edges from the same source. Example: `["start","crypto"], ["start","pubmed"]` → both agents run in parallel after start.
- **Fan-in (merge)**: multiple edges into the same target. Example: `["crypto","publisher"], ["pubmed","publisher"]` → publisher receives both outputs (merged with `merge_strategy: "labeled"` automatically).

You don't need to declare these — just write the edges; the compiler infers parallelism and merging from the graph shape.

### Tools — match each agent to the MCP functions it needs

**This is a first-class authoring step, not an afterthought.** An agent without the right tools can only guess from training data; an agent with them pulls live data. For **every** agent, do this before compiling (dispatchers take no tools):

1. **Read `references/mcp-catalog.md`.** It groups every function this user can call under its server, each with a description and the exact `mcp_`-prefixed identifier (e.g. `mcp_battery_news_get_all`, `mcp_pubmed_search`, `mcp_get_crypto_news`).
2. **Match the agent's job to the tool descriptions and attach what fits.** A battery agent gets the battery functions; a biomedical/PubMed agent gets the pubmed functions; a metals agent gets the metals functions. Attach *every* function whose description fits the agent's task — copy the identifier **verbatim**, `mcp_` prefix included.
3. **Leave `tools: []` empty ONLY when the catalog genuinely has nothing relevant** to that agent (a pure writing/formatting agent, or a topic no server covers). Empty is valid, but it must be a deliberate "nothing fits" — never the lazy default.

Example — a battery-research agent and a biomedical-research agent:
```jsonc
{ "id": "battery_researcher", "name": "Battery Researcher", "provider": "deepseek",
  "instructions": "Research the latest battery and EV developments…",
  "tools": ["mcp_battery_news_get_all", "mcp_battery_news_search"] },
{ "id": "biomed_researcher", "name": "Biomedical Researcher", "provider": "anthropic",
  "instructions": "Find peer-reviewed research on the topic…",
  "tools": ["mcp_pubmed_search", "mcp_pubmed_build_query"] }
```

**Hard rules (the compiler enforces these):**
- Every entry in `tools` must appear **verbatim** in `references/mcp-catalog.md` — `mcp_` prefix and all.
- **Inventing names is forbidden — with or without the `mcp_` prefix.** Generic guesses like `mcp_search`, `web_search`, `api_call`, `data_retrieval`, `mcp_lookup` are all rejected. There is no escape hatch via dropping the prefix — the catalog is the only authority, and there is no non-MCP built-in tool set.
- On a mismatch the compiler names the closest real entries — pick one, or leave the array empty:
```
agents[i] 'x': tool 'mcp_search' is not in the MCP catalog. Did you mean: mcp_search_arxiv, mcp_pubmed_search, mcp_search_metals_news?
```

### `skill` vs `skill_binding` — important distinction

- **`skill`** — *inline* procedure text the agent prepends to its system prompt. Use this for ad-hoc procedure / output-format guidance that lives inside the workflow definition.
- **`skill_binding`** — a *reference* to an external folder-backed skill (under `~/Documents/synergyAI/skills/`). Use this when the agent should call a Python script from a skill (e.g., `medium-format`, `html`, `docx`). String form is the skill's dir_name; the compiler expands it. Distinct from inline `skill`.

Both can coexist on one agent.

## Validation errors — how to read them

If `compile.py` exits non-zero, stderr contains a numbered list of all problems found. Common patterns:

| Error | What it means | Fix |
|---|---|---|
| `agents[i] 'x': provider 'foo' is not in allowed set (...)` | Unknown provider | Use one from the list shown |
| `flow[i]: unknown source id 'foo' — known ids: ...` | Typo in an edge endpoint | Use an id from the known list |
| `graph: cycle through a, b — a loop needs a code node with an exit out of it` | No component in the cycle has an exit leaving it | Close the loop through a component and connect one of its exits outside the loop, or remove the back-edge |
| `graph: cycle through a, b, enum — only one link may come back into the loop's component; join the branches in one node first` | Several links return to the loop's component | Join the branches in one node, and link only that node back |
| `graph: cycle through i, w — a loop cannot be nested inside another (the engine runs one loop per component gate)` | A loop inside a loop | Flatten it, or put the inner loop in its own saved workflow used as a step |
| `graph: loop through enum, work — a loop starts at its component: link into 'enum' from outside the loop, and come back to it from the loop's last node` | The loop is entered at another node than its component | Point the incoming link at the component, and link the loop's last node back to it |
| `'x': max_loop_runs goes on the loop's component (the code node the loop is entered at)` | The limit is on a node that gates no loop | Move it to the loop's component, or remove it |
| `agents[i] 'x': "max_loop_runs" must be a whole number of 1 or more, got 0` | Bad loop limit | Use an integer ≥ 1, or remove it |
| `dispatcher 'd': a playbook is never one of a dispatcher's choices (edge to 'pb'); put an agent, a component or another dispatcher there` | Playbook on the menu | Route to an agent, a component, a saved workflow or a dispatcher; put the playbook after it |
| `dispatcher 'd': has no choices; add an edge to an agent, a component or another dispatcher` | Nothing to pick from | Add edges from `d` to its choices |
| `dispatcher 'd': "unclear" 'x' is not one of its choices; use one of: bill, tech` | `unclear` is not a child | Use the id of a node `d` has an edge to |
| `dispatcher 'd': choices 'bill' and 'tech' have the same name 'Same'; give each a distinct "name"` | The choice is made by name | Rename one |
| `dispatcher 'd': choice 'tech' is named 'A '; remove the spaces around the name` | Space-padded name | Trim it |
| `agents[i] 'd': dispatcher node cannot have "tools"` (non-empty `tools`; also `skill`, `skill_binding`, `agent_template_id`) | A dispatcher does not use them | Remove the field |
| `dispatcher 'd': unclear applies only with a decision provider — drop it or drop "routing": "llm"` | `unclear` with LLM routing is never used | Remove one of the two |
| `agents[i] 'd': "unclear" must be a non-empty string` (also `"routing"`) | Empty or non-string value | Give a value or remove the field |
| `flow[i]: 'd.x': only playbook and component nodes, and a Start with an option, have named exits` | Named exit on a dispatcher, agent or workflow step | Use the plain id |
| `agents[i] 's': workflow node needs "workflow" (a saved workflow's name)` | Name missing | Add `"workflow"` |
| `agents[i] 's': workflow node cannot have "provider"` (any field but `id`, `kind`, `workflow`, `name`) | The saved workflow defines its own | Remove the field |
| `workflow 'x' cannot use itself` | The step names the workflow being compiled | Use another saved workflow, or rename this one |
| `agents[i] 's': "name" must be a non-empty string` | Empty or non-string step name | Give a name or remove the field |
| `agents[i] 's': workflow 'x' is not in references/components-catalog.md. Did you mean: 'X'?` | Unknown name (match is exact) | Copy the name verbatim from `## Workflows` |
| `agents[i] 's': catalog has no saved workflows — reload the app to refresh it` | The catalog lists none (or predates this section) | Ask the user to save the workflow and reload the app |
| `agents[i] 'x': kind 'foo' is not one of: agent, dispatcher, playbook, component, workflow, output` | Unknown kind | Use one of those |
| `graph: agent 'x' has no path to "output"` | Dead branch | Add an edge from `x` (directly or via others) to `"output"` |
| `graph: agent 'x' is not reachable from "start"` | Orphan | Add an edge from `"start"` (directly or via others) to `x` |
| `graph: no edge ends at "output"` | Forgot the terminus | Add `["last_agent", "output"]` |
| `agents[i] 'x': tool 'foo' is not in the MCP catalog. Did you mean: ...` | Hallucinated name (with or without `mcp_` prefix) | Use a name verbatim from `references/mcp-catalog.md`, or leave `tools: []` empty |
| `agents[i] 'x': tool 'foo' is not a valid function — no MCP servers are configured...` | No functions available for this user | Leave `tools: []` empty |
| `catalog: MCP catalog not found at ...` | Catalog file missing | The app should auto-generate it at startup; ask the user to reload |
| `component 'x' is not in references/components-catalog.md. Did you mean: ...` | Guessed component / Start option name | Copy the name verbatim from the catalog |
| `'x' has no exit 'y'; use one of: ...` | Exit name not on that component | Use an exit the error lists |
| `warning: playbook 'x' is not saved yet` (exit 0) | Playbook key unknown | Use a key from the catalog, `{"from_input": ...}`, or save the playbook first |

All errors come at once — fix them all, then recompile. Do not iterate one-at-a-time.

## References

Read these directly when authoring a workflow:

| File | Purpose |
|---|---|
| `references/schema.json` | Machine-readable JSON Schema for the simplified language |
| `references/example-newspaper.simple.json` | Branching example (fan-out + fan-in): start → [crypto ∥ pubmed] → publisher → output |
| `references/example-newspaper.dsl.json` | The full DSL output for the above (study to learn what the compiler produces) |
| `references/example-dispatch-loop.simple.json` / `.dsl.json` | A component loop, a dispatcher inside it and a saved workflow as a step |
| `references/example-sequential.simple.json` | Minimal linear example: start → researcher → writer → output |
| `references/example-medium-format.simple.json` | Single agent with a skill_binding + start document object |
| `references/example-medium-format.dsl.json` | The full DSL output for the above |
| `references/providers-and-defaults.md` | Allowed providers, default settings, hard-coded DSL fields |
| `references/mcp-catalog.md` | **MCP functions — strict allowlist for `tools: ["mcp_*"]`.** Auto-refreshed at app startup. Every name must be copied verbatim. |
| `references/skills-catalog.md` | Installed skills (dir_name + description) — for `skill_binding` choices. Auto-refreshed at app startup. |
| `references/components-catalog.md` | Start options, code components (with exits), saved playbook keys and saved workflows — for `start.option`, `component`, `playbook`, `workflow`. Auto-refreshed at app startup. |

## scripts/compile.py — the compiler

```bash
python scripts/compile.py -i /scratch/<name>.simple.json -o /outputs/<name>.json
```

What it does:
1. **Schema validation** — required fields, types, provider enum, duplicate-id detection.
2. **Graph validation** — loop rule, dispatcher menus, reachability from start, path to output, terminus existence.
3. **MCP catalog validation** — every `mcp_*` entry in any agent's `tools` array is checked against `references/mcp-catalog.md`. Unknown names are rejected with closest-match suggestions.
4. **Layout** — topological columns (a loop's closing link is ignored), left-to-right (start at x=61, columns 330px apart, siblings stacked 175px apart around y=250).
5. **Emit** — full DSL with numeric ids, `output_1` ports, `merge_strategy: "labeled"`, runtime-mode batch, defaults.
6. **Write** to the output path. Errors aggregated on stderr if any.

Exit codes: `0` success, `1` validation failure, `2` input file missing or not JSON.
