---
name: app-map
description: "Map and explain the structure of a legacy application (COBOL first; C/C++ and Java later) from its source folder: a system diagram, one diagram per component, an explanation of every node, entry points, possibly dead code, CRUD matrix and gaps. USE THIS when the user asks to understand, map, document or diagram an application's structure; a source folder on the codemap server's machine (localhost works) is fine, do not refuse. Needs the codemap MCP server attached. Do NOT use for converting code or for a single-file question."
license: MIT
requires-skills: []
metadata:
  version: 0.1.0
  origin: synergyAI custom
context-references: references/languages.md
---

# app-map

## CRITICAL: rules (read first)

1. **The tools come from the attached codemap MCP server** (`projects`, `index`, `graph`, `outline`, `read`,
   `evidence`, `find`, `render_mermaid`; SynergyAI may show them with an `mcp_` prefix). This skill has no script.
2. **Never draw a diagram by hand.** Every diagram is the Mermaid text returned by `render_mermaid`.
3. **Never state a dependency the server did not return.** An edge with `how: pattern` is worded as likely
   ("probably calls"), `resolved-literal` and `parsed` as fact.
4. **Every node explanation cites at least one evidence id with file and lines** (get them from `evidence`) and
   states its confidence. Never present a candidate as validated; phase 1 has no validated findings, so every
   entry is a candidate.
5. **Confirm the folder before step 2.** On a large application, tell the user the component count first and
   offer to go component by component.
6. **Page only what the report needs.** When a list the report uses (calls for entry points, `unresolved`, a
   component's edges, `find` hits, `evidence`) has `cursor`, call again with it until it is absent, and never
   conclude from a partial page of that list. Never page the whole unfiltered `graph(level: "program")` of a
   large application: narrow it with `types` or `focus` first.
7. Read `references/languages.md` for the language of the files before explaining them.
8. Write the report in the language of the user's latest message.

## Procedure

1. **Index.** If the user names no folder, call `projects` and ask which one. Call `index(folder)`. Show the
   resolved path, the counts, files not recognized and extraction errors. Go on only when the user confirms it is
   the right folder (at once inside an unattended workflow, where the folder comes from the node's settings). The
   folder is a path on the machine where codemap runs.
2. **System view.** `graph(index_id, level: "folder")` gives the folders, their links, `missing` and `unresolved`
   (with `total_unresolved`). Entry points, for now: programs with no incoming `calls` edge in
   `graph(index_id, level: "program", types: ["calls"])` (page that list to the end). Group nodes into 8-25
   components named in business terms (folder names, header comments, `find`). `render_mermaid(index_id, groups)`
   gives the system diagram.
3. **Per component**, one at a time: `graph(index_id, focus, depth: 1)`, `outline` of its programs, `read` only
   the lines needed to state the business purpose. For each node: purpose, inputs, outputs, callers, and the evidence: call `evidence(index_id, ids)` with the
   evidence ids of its edges to get the file and lines to cite.
   `render_mermaid(index_id, groups, focus)` gives the component diagram.
4. **Modernization facts**: phase 2 (CRUD matrix, unreached code, impact). Until then write "not available yet"
   under those headings.
5. **Gaps.** `missing` (nodes called but not found) and `unresolved` (dynamic calls whose target is not, or only
   partly, known) from `graph(index_id, level: "folder")`; if `total_unresolved` is larger than the list, call
   `graph(index_id, level: "program", types: ["calls"])` and page it for the rest.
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

If the index version changes between calls (the source was re-indexed), say so and restart from step 2.
