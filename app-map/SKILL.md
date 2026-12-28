---
name: app-map
description: "Map and explain the structure of an application from its source folder (any language codemap has a plug-in for, e.g. COBOL, Java): a system diagram, one diagram per component, an explanation of every node, entry points, possibly unused code, CRUD matrix, gaps. USE THIS when the user asks to understand, map, document or diagram an application's structure; a source folder on the codemap server's machine (localhost works) is fine; do not refuse. ALSO USE THIS to prepare a conversion into another language: it indexes the source and writes codemap's transformation model with export_model to a folder a convert-to-LANGUAGE skill reads (a workflow's first agent). NEVER answer from memory or general knowledge of it, even a well-known one like CardDemo: every program, file and arrow comes from codemap tool results in this conversation; if no codemap tool is available, say so and stop. Do NOT use for writing the converted code (that is convert-to-LANGUAGE) or for a single-file question."
license: MIT
requires-skills: []
compatibility: Needs the codemap MCP server attached.
metadata:
  version: 0.6.0
  origin: synergyAI custom
allowed-tools: run_skill_script
---

# app-map

## CRITICAL: rules (read first)

0. **Start with a tool call, never with prose.** Your first action is `projects` or `index`. Do not describe the
   application from what you know about it: names you have not received from a tool do not exist for this report.
   If the codemap tools are not available in this chat, reply only that the codemap MCP server must be attached
   to the chat, and stop.
   **Earlier turns' tool results are not kept.** When you resume (the user says "continue", or you see only your
   own earlier prose), you have no facts: call the tools again (`index`, then what the report still needs) before
   writing anything. Never rebuild a report, an id, a letter or a diagram from earlier prose or from memory.
1. **The tools come from the attached codemap MCP server** (`projects`, `index`, `graph`, `outline`, `read`,
   `evidence`, `find`, `render_mermaid`, `entry_points`, `unreached`, `impact`, `crud_matrix`, `names`, `guides`,
   `export_model`; SynergyAI may show them with an `mcp_` prefix). This skill's one script, `scripts/check_report.py`, runs
   through `run_skill_script` and checks the report's citations before you show it (step 7).
2. **Never draw a diagram by hand.** Every diagram is the Mermaid text returned by `render_mermaid`, pasted
   as is. Mandatory: one `render_mermaid` call for the system view AND one call per component (with `focus` or
   that component's group); a component section without its own `render_mermaid` diagram is not finished.
3. **Never state a dependency the server did not return.** An edge with `how: pattern` is worded as likely
   ("probably calls"), `resolved-literal` and `parsed` as fact.
4. **Every node explanation cites at least one evidence id with file and lines** (get them from `evidence`) and
   states its confidence. **Evidence ids are copied character for character from tool results**: a real id is
   `ev:` followed by 12 hex characters (`ev:a1954d865245`). Never build one from a line number or a guess
   (`ev:514` does not exist); cite lines as `file:start-end` next to the id instead. Never present a candidate as validated; until the findings store exists, every entry is
   a candidate.
5. **Confirm the folder before step 2**, unless the run is unattended. On a large application, tell the user the
   component count first and offer to go component by component.
   **Unattended run** (a workflow node, a scheduled or robot run, or a message that says to run unattended, without
   confirmation, or in one go): nobody will answer, so never ask and never stop to wait. The folder is the one the
   message names (or the only project from `projects`; with several and none named, stop and say which names
   exist). Do every step through step 7 in one go, all components, and end with the checked report. If the
   report must be cut short, say at the top which sections are missing and why.
6. **Page only what the report needs.** When a list the report uses (`entry_points`, `unreached`, `crud_matrix` rows, `unresolved`, `names`'
   `unmapped`, a component's edges, `find` hits, `evidence`) has `cursor`, call again with it until it is absent,
   and never conclude from a partial page of that list. Lists returned capped with a total (`names`'
   `ambiguous`/`renamed`, `crud_matrix`'s `stores`/`no_readers`/`no_writers`): when the total (`total_ambiguous`,
   `total_renamed`, `total_stores`, `total_no_readers`, `total_no_writers`) exceeds the list, state the total
   and that the list shows the first ones. Never page the whole unfiltered `graph(level: "unit")` of a
   large application: narrow it with `types` or `focus` first.
7. **Read the language guides.** Right after `index`, call `guides(index_id)`: it returns one guide per language in
   the index, written by that language's codemap plug-in (its kinds, how its statements become edges and CRUD
   letters, its dynamic calls, what it does not extract yet). Follow the guide of a language whenever you explain its
   files; never explain a language from general knowledge where its guide says otherwise.
8. Write the report in the language of the user's latest message.
9. **Never retype a fact the server formats for you.**
   - **CRUD**: the CRUD section is the `markdown` of `crud_matrix(index_id, scope, format: "markdown")`, pasted
     verbatim (one call per component scope, or one unscoped call). Never rewrite a letter, a cell or a name.
   - **Counts** (units per kind) come from `index`'s `nodes_by_type` (and `missing_by_type` for referenced but
     absent ones). `counts_by_kind` counts source files per plug-in: never quote it as a count of units.
   - **Cycles** are described only from an `entry_points` `cycle_root` item's `members` (every unit in the
     cycle). The `id` of a `cycle_root` is only its representative: two `cycle_root` ids are two different cycles,
     never one cycle between them.
10. **Say "possibly unused", never "dead"**: `unreached` only means no known entry point reaches the item. When
   `entry_points`, `unreached` or `impact` returns `note` or `unresolved_note`, quote it verbatim next to the list.
   Test code is left out of `entry_points`, `unreached` and `crud_matrix` by default: when they return
   `tests_excluded`, say how many test units were left out in one line; pass `tests: true` only when the user asks
   about the tests.
11. **Conversion handoff.** When the request (or the workflow node) is to prepare, export or hand over an
   application for conversion into another language, or names an export folder, run the **Conversion handoff**
   procedure below instead of the report (both when both are asked: the handoff first). The export folder (`out`)
   is optional: give it only when the request or the node's settings name one (an absolute path on the machine where
   codemap runs, never inside the source folder; never invent one). Without it, `export_model` writes to codemap's own
   storage and returns that folder as `out`.
   The model is written by `export_model` only; never write, edit or summarize model files yourself.

## Conversion handoff

1. `index(folder)` (as procedure step 1; no confirmation in an unattended run).
2. `export_model(index_id)`, adding `out` only when a folder was named, `profile` when a platform is given, and
   `budget_tokens` only when the request gives one (the largest work item
   the converter's LLM may receive, in estimated tokens; codemap's default is 30000). If it fails, quote its error
   and stop; a folder that is not empty and holds no previous export is refused: ask for another folder (attended)
   or stop and say so (unattended).
3. End with this note, every value copied from the `export_model` result (never retyped from memory; `model`
   is not needed):

```
## Model exported for conversion
Folder: <out>  ·  schema <schema_version>  ·  index <index_id> version <index_version or version>
Source: <source_root>  ·  languages: <languages>
Counts: <counts: units, types, items, routines, tests, steps, blockers>
Coverage: <per language: mapped / total, then each unmapped `what` with its count>
Runs from: <entry_points: unit, runnable, each start kind (and method + route for http)>; "a library: no entry point" when empty
Blockers: <blockers: unit and reason>; "none" when empty
Next: convert-to-<language> with model folder <out>
```

In a workflow the exported files themselves are the node's output: `export_model` declares them, and SynergyAI
passes them to the next node (its scripts read them at `/scratch/input/<this node's name>/`) and shows them in the
Output tab. In a workflow, end with `pass_on(text = this note, data = the settings you were given)`: only what `pass_on`
passes reaches the next node, and the files are already passed by `export_model` (do not list them again).
Outside a workflow the note is your reply. Keep it short and exact.

## Procedure

1. **Index.** If the user names no folder, call `projects` and ask which one. Call `index(folder)`. Show the
   resolved path, the node counts from `nodes_by_type` (and `missing_by_type`), files not recognized and extraction errors. Go on only when the user confirms it is
   the right folder; in an unattended run (rule 5), go on at once. The
   folder is a path on the machine where codemap runs.
2. **System view.** `graph(index_id, level: "folder")` gives the folders, their links, `missing` and `unresolved`
   (with `total_unresolved`). `entry_points(index_id)` gives the entry points with their `kind` (`declared`;
   `root` = nothing uses it statically; `cycle_root` = a call cycle nothing outside calls; list its `members`, rule 9). Quote its
   `note` and `unresolved_note` verbatim under the entry-point list: a `root` may be reached through an unresolved
   dynamic call (the language guide says how such calls look). Group nodes into
   8-25 components named in business terms (folder names, header comments, `find`). `render_mermaid(index_id, groups)`
   gives the system diagram (mandatory, rule 2).
3. **Per component**, one at a time: `graph(index_id, focus, depth: 1)`, `outline` of its units, `read` only
   the lines needed to state the business purpose. For each node: purpose, inputs, outputs, callers, and the evidence: call `evidence(index_id, ids)` with the
   evidence ids of its edges to get the file and lines to cite.
   `render_mermaid(index_id, groups, focus)` (or with only that component's group) gives the component
   diagram: one call per component, mandatory (rule 2).
4. **Modernization facts.**
   - `crud_matrix(index_id, scope: [<component's folders or ids>], format: "markdown")`: paste its `markdown`
     verbatim as that component's CRUD table (it already holds the table and the legend line); when it says
     `truncated`, narrow the scope and call again rather than retyping rows. Then one unscoped
     `crud_matrix(index_id, format: "markdown")` (or use it alone instead of the per-component calls on a small
     application): its "Never read" / "Never written" lines are the store flags; paste them verbatim ("written,
     never read in this folder" / "read, never written in this folder", probably fed from outside). To cite
     CRUD evidence, take the ids from the `rows` format (`crud_matrix(index_id, scope)`; when `evidence_total`
     is present, say how many sites there are in all). A unit
     defined in several files (`names` `ambiguous`) appears in the scope of its first file only: say so for it.
     State the coverage under the first CRUD table, as each language's guide words it (its "Coverage" section:
     what is extracted, and what is not yet, with the condition under which to say it).
   - `unreached(index_id)`: the "Possibly unused code" section, each item with its `reason`, plus `note` and
     `unresolved_note` quoted verbatim.
   - `impact(index_id, node, direction: "dependents")` only for the stores or units the user names: what is
     affected, with `distance` and `path`; quote `unresolved_note` if present.
5. **Gaps.** `missing` (nodes called but not found) and `unresolved` (dynamic calls whose target is not, or only
   partly, known) from `graph(index_id, level: "folder")`; if `total_unresolved` is larger than the list, call
   `graph(index_id, level: "unit", types: ["calls"])` and page it for the rest. Then `names(index_id)`:
   `ambiguous` (the same name defined in several files: say which files), `unmapped` (referenced, no source:
   list the callers; when `candidates` is not empty, name those files as the ones to look at (a same-name file
   no plug-in read); with none, say its source was not supplied; the language guide lists names that are
   usually system or vendor modules), `renamed` (the name a unit declares differs from its file name).
6. **Report** (Markdown, shown in the right pane):

```
# <Application> — structure
Source: <folder> · index version <version> · <date>
## Overview          (system diagram + one paragraph per component)
## <Component> …     (diagram + one entry per node, each marked candidate + confidence)
## Entry points
## Data: CRUD matrix
## Possibly unused code
## Gaps
```

7. **Check, then show.** Put the whole report in `input_files` as `/scratch/report.md` and call
   `run_skill_script` with `script`: `scripts/check_report.py`, `argv`: `["/scratch/report.md"]` (no
   `read_outputs`; the result is on stdout; if the tool asks for `dir_name`, it is `app-map`). It prints
   `cited_ids`, `malformed` and `evidence_call`. Never write `ev:` except as part of a copied id.
   - Exit 1: every `malformed` token is not a real evidence id. Replace each with the id copied from a tool
     result, or remove it; then run the check again.
   - Exit 0: call `evidence(index_id, ids)` with `evidence_call.ids`, at most 200 ids per call (split the list
     into batches of 200). Every id the server does not return, correct (copy the right one from a tool result)
     or remove, together with the claim it supported if no other evidence backs it.
   - Exit 2: the file or the argv could not be read; resend the exact call shape once.
   - The script cannot run at all (tool error): still call `evidence` with every `ev:` id you cited, apply the
     same corrections, and say in one line at the top that the citation check script could not run.
   Show the report only after the check passes and every cited id came back from `evidence`. Show exactly the
   text you checked, with only the corrections the check required; any other change means checking again.

If the index version changes between calls (the source was re-indexed), say so and restart from step 2.
