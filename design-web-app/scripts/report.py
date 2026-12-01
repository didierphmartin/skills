#!/usr/bin/env python3
"""The review report: one self-contained HTML page a person reads before answering decisions.json.

    report.py --model <export dir> --project <dir> --design <dir> [-o <file>]

Per form: the original 3270 layout of each of its screens (the model's screen documents, the named fields checked
against the converted project's screen_layouts.py LAYOUTS, read as data), the proposed web form, its entries and
the operations they run, every validation rule with its COBOL lines and the operations it runs before, the
messages it shows, and every question about it. Then per resource its operations (conversations, paging, version)
and table, the login and access, and every other question. Questions are grouped per kind; each shows its
proposal, its answer (or that it is open), its evidence (the COBOL lines) and where it lands in the documents.

A Java design (the page variant: forms with `layout: "page"`, operations with `call`) shows each form's page
elements as a list instead of the 3270 grid, each operation with its service method (or the existing endpoint it
keeps) and its session / server-source markers, and the rules with their page lines; `--project` is not needed.

It reads the final documents once approved (decisions.json `approved: true` and <design>/resources.json present),
else the drafts (<design>/draft). Writes <design>/report.html unless -o is given; prints `REPORT: <file> (<n>
forms, <n> questions, <n> open)`. Exit 0 · 2 unreadable input (`model: ...` / `project: ...` / `design: ...` /
`NEED_SETTINGS: ...`).
"""
import argparse
import ast
import json
import re
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import judgment  # noqa: E402

SKILL = Path(__file__).resolve().parents[1]
TEMPLATE = SKILL / "templates" / "report.html"
DOCS = judgment.DOCS
EXCERPT_ALL = 40      # an evidence range up to this many lines is shown whole
EXCERPT_HEAD = 6      # else its first lines and the lines a question or rule names


class Unreadable(Exception):
    pass


def e(x):
    return escape("" if x is None else str(x))


def js(x):
    return escape(json.dumps(x, indent=1, ensure_ascii=False))


# ------------------------------------------------------------------------------------------- inputs

def read_layouts(path):
    """{(map, mapset): {field name: length}} of screen_layouts.py LAYOUTS, read as data (never imported)."""
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as err:
        raise Unreadable(f"project: cannot read {path}: {err}")
    out = {}
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else (
            node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None)
        if not (isinstance(target, ast.Name) and target.id == "LAYOUTS" and isinstance(node.value, ast.Dict)):
            continue
        for k, v in zip(node.value.keys, node.value.values):
            try:
                key = ast.literal_eval(k)
            except ValueError:
                continue
            fields = {}
            for kw in getattr(v, "keywords", []):
                if kw.arg == "fields" and isinstance(kw.value, (ast.Tuple, ast.List)):
                    for call in kw.value.elts:
                        if isinstance(call, ast.Call) and call.args and isinstance(call.args[0], ast.Constant):
                            length = next((ast.literal_eval(x.value) for x in call.keywords if x.arg == "length"),
                                          None)
                            fields[call.args[0].value] = length
            if isinstance(key, tuple) and len(key) == 2:
                out[key] = fields
    return out


class Evidence:
    """ev id -> (file, [from, to]) from the export's documents, and the source text of those lines from its items.

    An evidence id whose node names no lines (e.g. a key a program tests) takes the line of its test in its routine,
    else its routine's lines; the lines of a statement that only names its first line run to its end (END-EXEC or
    the period). A question whose evidence still names no lines shows the lines of its model ids."""

    def __init__(self, ex):
        self.where, self.pending, self.id_lines = {}, {}, {}
        for group in (ex.units, ex.screens, ex.types):
            for doc in group.values():
                self._walk(doc, doc.get("file"))
        self.text = {}
        for it in ex.items.values():
            for s in it.get("source") or []:
                if s.get("file") and isinstance(s.get("lines"), list) and isinstance(s.get("text"), str):
                    # the part's own lines only (a text ending with a newline gives no line past its last)
                    rows = s["text"].split("\n")[:max(1, s["lines"][1] - s["lines"][0] + 1)]
                    self.text.setdefault(s["file"], []).append((s["lines"][0], rows))
        self.unit_file = {uid: u.get("file") for uid, u in ex.units.items()}
        for x, (file, node) in self.pending.items():
            if x in self.where:
                continue
            routine = node.get("routine") if isinstance(node.get("routine"), str) else None
            got = self.id_lines.get(routine)
            if got and isinstance(node.get("test"), str):
                line = self.find(got[0], got[1], node["test"])
                if line:
                    got = (got[0], [line, line])
            if got:
                self.where[x] = got
        for x, (file, lines) in list(self.where.items()):
            if lines[0] == lines[1]:
                self.where[x] = (file, [lines[0], self.statement_end(file, lines[0])])

    def _walk(self, node, file):
        if isinstance(node, dict):
            ev = node.get("evidence")
            lines = node.get("lines") if isinstance(node.get("lines"), list) else (
                [node["line"], node["line"]] if isinstance(node.get("line"), int) else None)
            if lines and len(lines) == 2 and isinstance(node.get("id"), str):
                self.id_lines.setdefault(node["id"], (file, lines))
            if isinstance(ev, list):
                for x in ev:
                    if not isinstance(x, str):
                        continue
                    if lines and len(lines) == 2:
                        self.where.setdefault(x, (file, lines))
                    else:
                        self.pending.setdefault(x, (file, node))
            for v in node.values():
                self._walk(v, file)
        elif isinstance(node, list):
            for v in node:
                self._walk(v, file)

    def source(self, file, n):
        for start, text in self.text.get(file, []):
            if start <= n < start + len(text):
                return text[n - start]
        return None

    def find(self, file, lines, test):
        words = " ".join(test.split()).upper()
        for n in range(lines[0], lines[1] + 1):
            s = self.source(file, n)
            if s is not None and words in " ".join(s.split()).upper():
                return n
        return None

    def statement_end(self, file, n):
        """The last line of the statement starting at line n: its END-EXEC, its period, at most 15 lines on."""
        first = self.source(file, n)
        if first is None:
            return n
        code = first[6:72] if len(first) > 6 else first
        if "EXEC" in code.upper().split():
            for m in range(n, n + 15):
                s = self.source(file, m)
                if s is None:
                    return m - 1
                if "END-EXEC" in s.upper():
                    return m
            return n
        # a statement continued on the lines after it (more indented, until its period)
        indent = len(code) - len(code.lstrip())
        last = n
        for m in range(n + 1, n + 15):
            if (self.source(file, last) or "").rstrip().endswith("."):
                break
            s = self.source(file, m)
            body = (s[6:72] if s and len(s) > 6 else s or "")
            if not body.strip() or len(body) - len(body.lstrip()) <= indent or (len(s) > 6 and s[6] == "*"):
                break
            last = m
        return last

    def ranges(self, file, a, b, focus=()):
        """The lines to show of a..b: all of them up to EXCERPT_ALL lines, else the first lines and each focus range
        (with two lines around); (shown [(n, text)], cited lines hidden [(from, to)])."""
        span = set(range(a, b + 1))
        if len(span) <= EXCERPT_ALL:
            show = span
        else:
            # the first lines the export gives text for (an item may hold only the PROCEDURE DIVISION)
            head = next((n for n in range(a, b + 1) if self.source(file, n) is not None), a)
            show = set(range(head, min(b, head + EXCERPT_HEAD - 1) + 1))
            for x, y in focus:
                show |= set(range(max(a, x - 2), min(b, y + 2) + 1)) if y - x < EXCERPT_ALL else set(
                    range(x, x + EXCERPT_ALL))
        hidden = [(x, y) for x, y in focus if any(n in span and n not in show for n in range(x, y + 1))]
        got = [(n, self.source(file, n)) for n in sorted(show)]
        return [(n, s) for n, s in got if s is not None], hidden

    def excerpt(self, file, a, b, focus=()):
        got, hidden = self.ranges(file, a, b, focus)
        if not got:
            return ""
        out, prev = [], None
        for n, s in got:
            if prev is not None and n != prev + 1:
                out.append(f"  ... (lines {prev + 1}-{n - 1} not shown)")
            out.append(f"{n:>5}  {s.rstrip()}")
            prev = n
        if prev is not None and prev < b:
            out.append(f"  ... (lines {prev + 1}-{b} not shown)")
        flag = "".join(f'<p class="cut">The cited lines {x}-{y} are cut here.</p>' for x, y in hidden)
        return f'<pre class="src">{e(chr(10).join(out))}</pre>{flag}'

    def render(self, ids, focus=(), fallback=()):
        out, shown = [], False
        for x in ids or []:
            file, lines = self.where.get(x, (None, None))
            if not file:
                out.append(f'<div class="ev"><code>{e(x)}</code> <span class="muted">(no lines in the export)'
                           f'</span></div>')
                continue
            src = self.excerpt(file, lines[0], lines[1], focus)
            shown = shown or bool(src)
            out.append(f'<div class="ev"><code>{e(x)}</code> {e(file)} {lines[0]}-{lines[1]}{src}</div>')
        if not shown:
            for mid in fallback:
                file, lines = self.id_lines.get(mid, (None, None))
                src = self.excerpt(file, lines[0], lines[1], focus) if file else ""
                if src:
                    out.append(f'<div class="ev"><code>{e(mid)}</code> {e(file)} {lines[0]}-{lines[1]}{src}</div>')
                    break
        return "".join(out)


def cited(text):
    """The line ranges a question's text names ("line 112", "lines 198-203")."""
    out = []
    for m in re.finditer(r"\blines? (\d+)(?:\s*-\s*(\d+))?", text or ""):
        a = int(m.group(1))
        out.append((a, int(m.group(2) or a)))
    return out


# ------------------------------------------------------------------------------------------- the report

class Report:
    def __init__(self, ex, layouts, docs, decisions, final):
        self.ex, self.layouts, self.docs, self.D, self.final = ex, layouts, docs, decisions, final
        self.R, self.E, self.S, self.A = (docs[n] for n in DOCS)
        self.page = is_page(docs)
        self.ev = Evidence(ex)
        self.placed = {}
        self.form_of = {}
        for f in self.S["forms"]:
            for p in f["programs"]:
                self.form_of.setdefault(p, f["name"])
        self.where = self.place_questions()

    # -- which section shows each question
    def place_questions(self):
        rendered = {("form", f["name"]) for f in self.S["forms"]} | {("resource", r["name"])
                                                                    for r in self.R["resources"]}
        rendered |= {("auth", ""), ("other", "")}
        out = {}
        for q in self.D["questions"]:
            where = self.section_of(q)
            out[q["id"]] = where if where in rendered else ("other", "")
        return out

    def section_of(self, q):
        t = judgment.tokens_of(q["path"])
        doc = q["document"]
        if doc == "screens.json" and len(t) >= 2 and t[0] == "forms" and t[1].isdigit() \
                and int(t[1]) < len(self.S["forms"]):
            return ("form", self.S["forms"][int(t[1])]["name"])
        if doc == "resources.json" and len(t) >= 2 and t[0] == "resources" and t[1].isdigit() \
                and int(t[1]) < len(self.R["resources"]):
            return ("resource", self.R["resources"][int(t[1])]["name"])
        if doc == "resources.json" and len(t) >= 2 and t[0] == "messages" and t[1].isdigit() \
                and int(t[1]) < len(self.R["messages"]):
            m = self.R["messages"][int(t[1])]
            if m["program"] in self.form_of:
                return ("form", self.form_of[m["program"]])
        if doc == "resources.json" and len(t) >= 2 and t[0] == "not_available" and t[1].isdigit() \
                and int(t[1]) < len(self.R["not_available"]):
            n = self.R["not_available"][int(t[1])]
            if n["forms"]:
                return ("form", n["forms"][0])
            if n["operations"]:
                return ("resource", n["operations"][0].split(".")[0])
        if doc == "entities.json" and len(t) >= 2 and t[0] == "entities" and t[1].isdigit() \
                and int(t[1]) < len(self.E["entities"]):
            ent = self.E["entities"][int(t[1])]
            r = next((r for r in self.R["resources"] if r["store"] == ent["store"]), None)
            if r:
                return ("resource", r["name"])
        if doc == "auth.json":
            return ("auth", "")
        for mid in q["model_ids"]:
            for f in self.S["forms"]:
                if mid in f["screens"] or mid in f["programs"]:
                    return ("form", f["name"])
        return ("other", "")

    def lands(self, q):
        """Where the answer lands: the document, the pointer and what the entry is."""
        target = judgment.resolve(self.docs.get(q["document"]), q["path"]) if q["path"] else None
        what = ""
        if isinstance(target, dict):
            for k in ("name", "id", "table", "role", "form", "program", "field"):
                if isinstance(target.get(k), str):
                    what = f"{k} {target[k]}"
                    break
        elif target is not None:
            what = f"value {json.dumps(target, ensure_ascii=False)[:80]}"
        return f"{q['document']}{q['path']}" + (f" ({what})" if what else "") if q["path"] else \
            f"{q['document']} (the whole document)"

    def question(self, q):
        open_ = q["answer"] is None
        state = '<span class="pill open">open</span>' if open_ else '<span class="pill done">answered</span>'
        ans = '<p class="muted">No answer yet: write it in decisions.json (<code>answer</code>); <code>true</code>' \
              ' accepts the proposal.</p>' if open_ else f'<h4>Answer</h4><pre>{js(q["answer"])}</pre>'
        return (f'<div class="card question{"" if open_ else " answered"}" id="q-{e(q["id"])}" '
                f'data-question-kind="{e(q["kind"])}">'
                f'<div>{state}<span class="pill">{e(q["kind"])}</span><code>{e(q["id"])}</code></div>'
                f'<p>{e(q["question"])}</p>'
                f'<p class="muted">Lands in <code>{e(self.lands(q))}</code>; about '
                f'{", ".join(f"<code>{e(m)}</code>" for m in q["model_ids"])}</p>'
                f'<h4>Proposal</h4><pre>{js(q["proposal"])}</pre>{ans}'
                f'<details><summary>Evidence ({len(q["evidence"])})</summary>{self.ev.render(q["evidence"], cited(q["question"]), q["model_ids"])}'
                f'</details></div>')

    def questions_of(self, section, name):
        qs = [q for q in self.D["questions"] if self.where[q["id"]] == (section, name)]
        if not qs:
            return '<p class="muted">No question.</p>'
        out = []
        for kind in judgment.QUESTION_KINDS:
            mine = [q for q in qs if q["kind"] == kind]
            if mine:
                out.append(f"<h4>{e(kind)} ({len(mine)})</h4>" + "".join(self.question(q) for q in mine))
        return "".join(out)

    # -- the 3270 screen
    def screen3270(self, sid):
        s = self.ex.screens.get(sid) or {}
        rows = (s.get("size") or {}).get("rows") or 24
        cols = (s.get("size") or {}).get("cols") or 80
        layout = self.layouts.get((s.get("map"), s.get("mapset")))
        grid = [[None] * cols for _ in range(rows)]   # each cell: (char, span-key) or None
        spans = {}
        for n, f in enumerate(s.get("fields") or []):
            r, c, length = (f.get("row") or 1) - 1, (f.get("col") or 1) - 1, f.get("length") or 0
            if not (0 <= r < rows):
                continue
            if f.get("name"):
                text = f["initial"].ljust(length)[:length] if (f.get("initial") or "").strip() else \
                    ("_" if f.get("input") else ".") * length
                if layout is not None and f["name"] not in layout:
                    cls, attr = "missing", f'data-missing="{e(f["name"])}"'
                else:
                    cls, attr = ("in" if f.get("input") else "out"), f'data-layout="{e(f["name"])}"'
                spans[n] = (cls, attr, f'{f["name"]} ({length}{", input" if f.get("input") else ""})')
            else:
                text = f.get("initial") or ""
                spans[n] = ("t", "", None)
            for k, ch in enumerate(text):
                if c + k < cols:
                    grid[r][c + k] = (ch, n)
        lines = []
        for row in grid:
            out, cur = [], None
            for cell in row:
                key = cell[1] if cell else None
                if key != cur:
                    if cur is not None:
                        out.append("</span>")
                    if key is not None:
                        cls, attr, title = spans[key]
                        out.append(f'<span class="{cls}" {attr}' + (f' title="{e(title)}"' if title else "") + ">")
                    cur = key
                out.append(e(cell[0]) if cell else " ")
            if cur is not None:
                out.append("</span>")
            lines.append("".join(out).rstrip())
        note = "" if layout is not None else \
            '<p class="muted">This map is not in the converted project\'s screen_layouts.py.</p>'
        return (f'<div class="scroll"><div class="screen3270" data-screen="{e(sid)}" '
                f'aria-label="3270 screen {e(sid)}">' + "\n".join(lines) + f"</div></div>{note}")

    # -- the web form
    def webform(self, f):
        parts = [f'<div class="webform" data-form="{e(f["name"])}"><strong>{e(f["title"])}</strong>']
        by_section = {}
        for x in f["fields"]:
            by_section.setdefault(x["section"], []).append(x)
        titles = {s["name"]: s["title"] for s in f["sections"]}
        for sec, xs in by_section.items():
            if sec:
                parts.append(f"<h4>{e(titles.get(sec, sec))}</h4>")
            for x in xs:
                if len(f["screens"]) > 1:
                    where = f' <span class="muted">({e(x["screen"].split(":", 1)[-1])})</span>'
                else:
                    where = ""
                parts.append(f'<label>{e(x["label"] or x["name"])}{where}'
                             f'<input disabled maxlength="{x["length"]}" placeholder="{e(x["name"])} · '
                             f'{e(x["type"])} · {x["length"]}{"" if x["input"] else " · shown only"}"></label>')
        for lst in f["lists"]:
            head = "".join(f"<th>{e(c['label'] or c['name'])}</th>" for c in lst["columns"])
            parts.append(f'<h4>List {e(lst["name"])} ({lst["rows"]} rows)</h4><div class="scroll"><table>'
                         f'<tr>{head}</tr><tr>' + "".join(f"<td class='muted'>{e(c['type'])} {c['length']}"
                                                         f"{'' if c['input'] else ' (shown)'}</td>"
                                                         for c in lst["columns"]) + "</tr></table></div>")
            if lst.get("actions"):
                parts.append("<p>Row actions: " + "; ".join(
                    f"{e(a['column'])} {e(' / '.join(a['values']))} → <b>{e(a['label'])}</b> (opens "
                    f"{e(a['form'])} / {e(a['entry'])} with the row's {e(a['key_from'])}"
                    + "".join(f", its {e(x['column'])} in {e(x['field'])}" for x in a.get("fill") or [])
                    + f"; <code>{e(a['lines']['unit'])}</code> lines {a['lines']['from']}-{a['lines']['to']})"
                    for a in lst["actions"]) + "</p>")
            if lst.get("filters"):
                parts.append("<p>Filters: " + "; ".join(
                    f"{e(x['field'])} → query <code>{e(x['query'])}</code> (the program filters: "
                    f"<code>{e(x['lines']['unit'])}</code> lines {x['lines']['from']}-{x['lines']['to']})"
                    for x in lst["filters"]) + "</p>")
        keys = "".join(f'<button disabled title="{e(k["aid"])}: {e(k["does"])}'
                       f'{(" " + e(k["target"])) if k.get("target") else ""}'
                       f'{(" on " + e(k["screen"])) if k.get("screen") else ""}">{e(k["label"])}</button>'
                       for k in f["keys"])
        parts.append(f'<div class="keys">{keys}</div></div>')
        return "".join(parts)

    def page_elements(self, f):
        """A page form: its elements as a list (no 3270 grid), its lists and its buttons."""
        parts = ["<h3>The page elements</h3>"]
        if f["fields"]:
            parts.append('<div class="scroll"><table class="elements"><tr><th>element</th><th>label</th>'
                         '<th>bound to</th><th>type</th><th>input</th></tr>' + "".join(
                             f'<tr><td><code>{e(x.get("element"))}</code></td><td>{e(x.get("label") or x["name"])}</td>'
                             f'<td><code>{e(x.get("binding") or "")}</code></td><td>{e(x["type"])}'
                             f'{" " + e(x["length"]) if x.get("length") else ""}</td>'
                             f'<td>{"yes" if x["input"] else "shown only"}</td></tr>' for x in f["fields"])
                         + "</table></div>")
        else:
            parts.append('<p class="muted">No field element.</p>')
        for lst in f["lists"]:
            parts.append(f'<h4>List {e(lst["name"])}</h4><ul>' + "".join(
                f'<li><code>{e(c["name"])}</code> {e(c.get("label") or "")} · {e(c["type"])}'
                f'{"" if c["input"] else " (shown)"}</li>' for c in lst["columns"]) + "</ul>")
            if lst.get("actions"):
                parts.append("<p>Row actions: " + "; ".join(
                    f"{e(a['column'])} → <b>{e(a['label'])}</b> (opens {e(a['form'])} / {e(a['entry'])} "
                    f"with the row's {e(a['key_from'])})" for a in lst["actions"]) + "</p>")
            if lst.get("filters"):
                parts.append("<p>Filters: " + "; ".join(
                    f"{e(x['field'])} → query <code>{e(x['query'])}</code>" for x in lst["filters"]) + "</p>")
        if f.get("actions"):
            parts.append("<h4>Buttons</h4><ul>" + "".join(
                f"<li><b>{e(a['label'])}</b> runs entry <code>{e(a['entry'])}</code>"
                + (f", then {e(a['then'].get('does'))} <a href=\"#form-{e(a['then'].get('target'))}\">"
                   f"{e(a['then'].get('target'))}</a>" if a.get("then") else ", the page stays") + "</li>"
                for a in f["actions"]) + "</ul>")
        return "".join(parts)

    def rules(self, f):
        if not f["rules"]:
            return '<p class="muted">No validation rule.</p>'
        rows = []
        for r in f["rules"]:
            if r["origin"] == "program":
                ln = r["lines"]
                unit = ln["unit"].split(":", 1)[-1]
                src = self.ev.excerpt(self.ev.unit_file.get(ln["unit"]), ln["from"], ln["to"],
                                      [(ln["from"], ln["to"])])
                where = f'<code>{e(unit)} {ln["from"]}-{ln["to"]}</code>{src}'
                scope = ", ".join(f"<code>{e(x)}</code>" for x in r["operations"]) or \
                    '<span class="muted">every submit of the screen</span>'
            else:
                where = '<span class="muted">the page</span>' if r["origin"] == "page" else \
                    '<span class="muted">the map</span>'
                scope = '<span class="muted">every submit</span>'
            rows.append(f'<tr class="rule"><td><code>{e(r["field"])}</code>'
                        f'{"<br><span class=muted>" + e(r["screen"]) + "</span>" if r.get("screen") else ""}</td>'
                        f'<td>{e(r["kind"])}</td><td><code>{e(json.dumps(r["params"], ensure_ascii=False))}</code>'
                        f'</td><td>{e(r["message"]) if r["message"] else "<span class=muted>none</span>"}</td>'
                        f'<td>{e(r["origin"])}</td><td>{where}</td><td>{scope}</td>'
                        f'<td>{e(r["decided_by"])}</td></tr>')
        return ('<div class="scroll"><table><tr><th>field</th><th>kind</th><th>params</th><th>message</th>'
                f'<th>origin</th><th>{"source" if self.page else "COBOL"} lines</th><th>runs before</th><th>decided by</th></tr>'
                + "".join(rows) + "</table></div>")

    def op_by_ref(self, ref):
        for r in self.R["resources"]:
            for o in r["operations"]:
                if f"{r['name']}.{o['name']}" == ref:
                    return r, o
        return None, None

    @staticmethod
    def callee(o):
        if not o:
            return ""
        if o.get("call"):
            return o["call"]["routine"]
        return o.get("program") or ""

    def entries(self, f):
        if not f["entries"]:
            return '<p class="muted">No entry (navigation only).</p>'
        rows = []
        for x in f["entries"]:
            _, o = self.op_by_ref(x["operation"])
            rows.append(f'<tr><td><code>{e(x["name"])}</code></td><td>{e(x["kind"])}</td>'
                        f'<td>' + (f'<a href="#op-{e(x["operation"])}"><code>{e(x["operation"])}</code></a>'
                                   if x["operation"] else '<span class="muted">not linked yet</span>') + '</td>'
                        f'<td>{e(self.callee(o))}</td></tr>')
        return (f'<table><tr><th>entry</th><th>kind</th><th>operation</th><th>{"program / service method" if self.page else "program"}</th></tr>'
                + "".join(rows) + "</table>")

    def navigation(self, f):
        if not f["navigation"]:
            return ""
        items = "".join(f'<li>{e(n["option"]) + " · " if n["option"] else ""}{e(n["label"])} → '
                        f'<a href="#form-{e(n["to"])}">{e(n["to"])}</a>'
                        f'{(" (" + e(n["entry"]) + ")") if n.get("entry") else ""}</li>' for n in f["navigation"])
        return f"<h3>Navigation</h3><ul>{items}</ul>"

    def form_messages(self, f):
        ms = [m for m in self.R["messages"] if f["name"] in m["forms"]]
        if not ms:
            return ""
        return "<h3>Messages shown on the page</h3>" + self.message_table(ms)

    def message_table(self, ms):
        return ('<div class="scroll"><table><tr><th>id</th><th>text</th><th>condition</th><th>field</th>'
                '<th>decided by</th></tr>' + "".join(
                    f'<tr><td><code>{e(m["id"])}</code></td><td>{e(m["text"])}</td>'
                    f'<td>{e(m["condition"]) if m["condition"] else "<span class=muted>not judged</span>"}</td>'
                    f'<td><code>{e(m["field"])}</code></td><td>{e(m["decided_by"])}</td></tr>' for m in ms)
                + "</table></div>")

    def form(self, f):
        parts = [f'<section id="form-{e(f["name"])}"><h2>Form {e(f["name"])} · {e(f["title"])}</h2>',
                 f'<p><span class="pill">{e(f["kind"])}</span><span class="pill">{e(f["decided_by"])}</span>'
                 f'programs {", ".join(f"<code>{e(p)}</code>" for p in f["programs"])}; resource '
                 f'{("<a href=#res-" + e(f["resource"]) + ">" + e(f["resource"]) + "</a>") if f["resource"] else "none"}'
                 + (f'; first failure only: {", ".join(e(u) for u in f["first_failure_only"])}'
                    if f.get("first_failure_only") else "") + "</p>"]
        if f.get("layout") == "page":
            parts.append("<h3>The page</h3><p>" + (", ".join(f"<code>{e(x)}</code>" for x in f["screens"])
                                                    or '<span class="muted">no page screen</span>') + "</p>")
            parts.append(self.page_elements(f))
        else:
            parts.append("<h3>The 3270 screens</h3>" if f["screens"] else
                         '<p class="muted">No screen: a page offering the operations of a program without a map.</p>')
            for sid in f["screens"]:
                parts.append(f"<h4>{e(sid)}</h4>{self.screen3270(sid)}")
            parts.append("<h3>The proposed web form</h3>" + self.webform(f))
        parts.append("<h3>Entries</h3>" + self.entries(f))
        parts.append(self.navigation(f))
        parts.append(f"<h3>Validation rules ({len(f['rules'])})</h3>" + self.rules(f))
        parts.append(self.form_messages(f))
        parts.append("<h3>Questions</h3>" + self.questions_of("form", f["name"]) + "</section>")
        return "".join(parts)

    # -- resources
    def exchange(self, x):
        typed = ", ".join(f"{e(s['map_field'])} ← {e(s['from'])}" for s in x["fields_from"]) or "nothing typed"
        state = ", ".join(f"{e(s['field'])} ← {e(s['from'])}" for s in x["state_from"])
        return (f"<li><strong>{e(x['aid'])}</strong>: {typed}" + (f"; COMMAREA {state}" if state else "")
                + f"<br><span class=muted>ends when {e(x['ends_when'])}</span></li>")

    def call_operation(self, r, o):
        """An operation of the page variant: the service method it calls (or the endpoint it keeps), no conversation."""
        ref = f"{r['name']}.{o['name']}"
        c = o["call"]
        marks = ""
        if c.get("session"):
            marks += '<span class="pill">session</span>'
        if o.get("endpoint"):
            marks += '<span class="pill">existing endpoint</span>'
        parts = [f'<div class="card" id="op-{e(ref)}"><strong><code>{e(ref)}</code></strong> '
                 f'<span class="pill">{e(o["kind"])}</span><span class="pill">{e(o["decided_by"])}</span>{marks}',
                 f'<p>Calls <code>{e(c["routine"])}</code> of <code>{e(c["unit"])}</code>'
                 + (f' (through the interface <code>{e(c["interface"])}</code>)' if c.get("interface") else "")
                 + (": the service keeps per-user state, the client sends back the server's session cookie"
                    if c.get("session") else "") + "</p>"]
        if o.get("endpoint"):
            ep = o["endpoint"]
            parts.append(f'<p>Keeps the endpoint <code>{e(ep["method"])} {e(ep["path"])}</code></p>')
        if c.get("params"):
            rows = []
            for p in c["params"]:
                src = p.get("from")
                mark = ""
                if isinstance(src, str) and src.startswith("server."):
                    mark = ' <span class="pill">server source</span>'
                elif isinstance(src, str) and src.startswith("state."):
                    mark = ' <span class="pill">client state</span>'
                rows.append(f'<tr><td><code>{e(p["name"])}</code></td><td>{e(p["type"])}</td>'
                            f'<td>{"<code>" + e(src) + "</code>" if src else "<span class=muted>not sent</span>"}'
                            f'{mark}</td></tr>')
            parts.append('<h4>Parameters</h4><table><tr><th>name</th><th>type</th><th>from</th></tr>'
                         + "".join(rows) + "</table>")
        ret = c.get("returns")
        if ret:
            parts.append(f'<p>Returns {"a collection of " if ret.get("collection") else ""}'
                         f'<code>{e(ret.get("type"))}</code></p>')
        if o.get("state_to"):
            parts.append("<p>The client keeps: " + ", ".join(f"{e(x['name'])} = <code>{e(x['from'])}</code>"
                                                            for x in o["state_to"]) + "</p>")
        if o.get("stores"):
            parts.append("<p>Stores: " + ", ".join(f"<code>{e(x['store'])}</code> ({e(x['access'])})"
                                                  for x in o["stores"]) + "</p>")
        ms = [m for m in self.R["messages"] if ref in m["operations"]]
        if ms:
            parts.append("<h4>Messages</h4>" + self.message_table(ms))
        parts.append(f"<details><summary>Evidence ({len(o['evidence'])})</summary>{self.ev.render(o['evidence'])}"
                     f"</details></div>")
        return "".join(parts)

    def operation(self, r, o):
        if o.get("call"):
            return self.call_operation(r, o)
        ref = f"{r['name']}.{o['name']}"
        c = o.get("conversation")
        parts = [f'<div class="card" id="op-{e(ref)}"><strong><code>{e(ref)}</code></strong> '
                 f'<span class="pill">{e(o["kind"])}</span><span class="pill">{e(o["decided_by"])}</span> '
                 f'program <code>{e(o["program"])}</code>',
                 "<h4>Request</h4><p>" + (", ".join(f"<code>{e(x['name'])}</code>"
                                                    + (f" ({e(x['field'])})" if x["field"] else "")
                                                    for x in o["request"]) or "nothing") + "</p>"]
        if c is None:
            parts.append('<p class="muted">Conversation not judged yet.</p>')
        else:
            parts.append("<h4>Conversation</h4><ol>" + "".join(self.exchange(x) for x in c["exchanges"]) + "</ol>")
            res = c["result"]
            fields = ", ".join(f"{e(x['map_field'])} → {e(x['to'])}" for x in res["fields"]) or "none"
            nxt = res["next"]
            if isinstance(nxt, list):
                nxt = "; ".join(f"{e(json.dumps(x['when'], ensure_ascii=False)) if x['when'] else 'otherwise'} → "
                                f"{e(x['unit'])}" for x in nxt)
            else:
                nxt = e(nxt) if nxt else "stays"
            parts.append(f"<p>Result: fields {fields}; message <code>{e(res['message'])}</code>; next {nxt}"
                         + (f"; rows of list <code>{e(res['rows']['list'])}</code> → "
                            + ", ".join(f"{e(x['column'])} → {e(x['to'])}" for x in res["rows"]["columns"])
                            if res.get("rows") else "")
                         + ("; COMMAREA back " + ", ".join(f"{e(x['field'])} → {e(x['to'])}"
                                                           for x in res["state_to"]) if res["state_to"] else "")
                         + "</p>")
        if o.get("paging"):
            p = o["paging"]
            parts.append(f"<p>Paging: {p['page_size']} rows, order "
                         + ", ".join(f"{e(x['field'])} {e(x['direction'])}" for x in p["order"])
                         + "; cursor " + ", ".join(f"{e(x['name'])} = {e(x['field'])}" for x in p["cursor_keys"])
                         + (f"; the list ends when {e(p['end_when']['field'])} holds "
                            + ", ".join(e(repr(v)) for v in p["end_when"]["values"]) if p.get("end_when") else "")
                         + "</p>")
        if o.get("version"):
            parts.append("<p>Version token: " + ", ".join(f"{e(x['name'])} = {e(x['field'])}" for x in o["version"])
                         + "</p>")
        if o.get("uses_version"):
            parts.append(f"<p>Sends back the version of <code>{e(o['uses_version'])}</code></p>")
        ms = [m for m in self.R["messages"] if ref in m["operations"]]
        if ms:
            parts.append("<h4>Messages</h4>" + self.message_table(ms))
        parts.append(f"<details><summary>Evidence ({len(o['evidence'])})</summary>{self.ev.render(o['evidence'])}"
                     f"</details></div>")
        return "".join(parts)

    def resource(self, r):
        ent = next((x for x in self.E["entities"] if x["store"] == r["store"] and x["record"] == r["record"]), None)
        parts = [f'<section id="res-{e(r["name"])}"><h2>Resource {e(r["name"])}</h2>',
                 f'<p><span class="pill">{e(r["decided_by"])}</span>store <code>{e(r["store"])}</code>, record '
                 f'<code>{e(r["record"])}</code>, key <code>{e(r["key"])}</code></p>']
        parts += [self.operation(r, o) for o in r["operations"]]
        if ent:
            cols = "".join(f'<tr><td><code>{e(c["name"])}</code></td><td>{e(json.dumps(c["type"]))}</td>'
                           f'<td><code>{e(c["field"])}</code></td><td>{e(c.get("role") or "")}</td></tr>'
                           for c in ent["columns"])
            parts.append(f'<h3>Table {e(ent["table"])}</h3><p>primary key {e(ent["primary_key"])}; recoverable '
                         f'{e(ent["recoverable"])}</p><div class="scroll"><table><tr><th>column</th><th>type</th>'
                         f'<th>field</th><th>role</th></tr>{cols}</table></div>')
            if ent["decisions"]:
                parts.append("<p>" + "<br>".join(f"{e(d['field'])} ({e(d['kind'])}): {e(d['choice'])}"
                                                 for d in ent["decisions"]) + "</p>")
            if ent["indexes"]:
                parts.append("<p>" + "<br>".join(
                    f"index <code>{e(ix['name'])}</code> on {e(', '.join(ix['columns']))}"
                    f"{' (unique)' if ix['unique'] else ' (not unique)'}" for ix in ent["indexes"]) + "</p>")
            for pa in ent.get("paths") or []:
                parts.append(f'<div class="path"><p><span class="pill">{e(pa["decided_by"])}</span>path '
                             f'<code>{e(pa["store"])}</code>: no table of its own, it reads {e(ent["table"])} '
                             f'through the index <code>{e(pa["index"])}</code>'
                             f'{" (unique)" if pa["unique"] else " (not unique)"}</p>'
                             f'<details><summary>Evidence ({len(pa["evidence"])})</summary>'
                             f'{self.ev.render(pa["evidence"], (), pa["model_ids"])}</details></div>')
        parts.append("<h3>Questions</h3>" + self.questions_of("resource", r["name"]) + "</section>")
        return "".join(parts)

    def auth(self):
        A = self.A
        parts = ['<section id="auth"><h2>Login and access</h2>']
        if A.get("login"):
            lg = A["login"]
            parts.append(f'<p>The login form is <a href="#form-{e(lg["form"])}">{e(lg["form"])}</a> '
                         f'(<code>{e(lg["program"])}</code>, <code>{e(lg["screen"])}</code>, sign-on '
                         f'<code>{e(lg["operation"])}</code>): user id <code>{e(lg["user_id_field"])}</code>, '
                         f'password <code>{e(lg["password_field"])}</code> checked against '
                         f'<code>{e(lg["password"])}</code> of <code>{e(lg["user_store"])}</code> (stored as a hash); '
                         f'role <code>{e(lg["role"])}</code> '
                         + ", ".join(f"{e(x['value'])} = {e(x['name'])}" for x in lg["roles"])
                         + f'. Every other page and API call needs its JWT. <span class="pill">'
                           f'{e(lg["decided_by"])}</span></p>'
                         + f'<details><summary>Evidence</summary>{self.ev.render(lg["evidence"])}</details>')
            ca = lg.get("compare_as")
            if ca:
                parts.append(f'<p>The program compares the typed password <b>{e(ca["transform"])}</b> (lines '
                             f'{e(str(ca["lines"]["from"]))}-{e(str(ca["lines"]["to"]))} of '
                             f'<code>{e(ca["lines"]["unit"])}</code>): the backend verifies the hash of that value.</p>'
                             f'<details><summary>Evidence</summary>{self.ev.render(ca["evidence"])}</details>')
            else:
                parts.append("<p>How the program compares the typed password is not judged yet.</p>")
        else:
            parts.append("<p>No login form: no page and no API call is authenticated.</p>")
        if A.get("claims"):
            parts.append("<h3>JWT claims</h3><ul>" + "".join(
                f"<li><code>{e(c['name'])}</code> fills <code>{e(c['commarea_field'])}</code> from "
                f"<code>{e(c['from'])}</code></li>" for c in A["claims"]) + "</ul>")
        if A.get("access"):
            parts.append("<h3>Access per role</h3><table><tr><th>role</th><th>forms</th><th>operations</th>"
                         "<th>decided by</th></tr>" + "".join(
                             f"<tr><td>{e(a['role'])}</td><td>{e(', '.join(a['forms']))}</td>"
                             f"<td>{e(', '.join(a['operations']))}</td><td>{e(a['decided_by'])}</td></tr>"
                             for a in A["access"]) + "</table>")
        parts.append(f"<p>Session: {e(A['session']['scope'])}"
                     + (f" (claim <code>{e(A['session']['claim'])}</code>)" if A["session"].get("claim") else "")
                     + "</p>")
        parts.append("<h3>Questions</h3>" + self.questions_of("auth", "") + "</section>")
        return "".join(parts)

    def outside(self):
        R = self.R
        parts = ['<section id="other"><h2>Programs left out, commands not available, other questions</h2>']
        if R["left_out"]:
            parts.append("<h3>Left out</h3><ul>" + "".join(
                f"<li><code>{e(x.get('program') or x.get('page'))}</code>: {e(x['reason'])}</li>"
                for x in R["left_out"]) + "</ul>")
        if R["not_available"]:
            parts.append("<h3>Not available</h3><ul>" + "".join(
                f"<li><code>{e(x['program'])}</code> {e(', '.join(x['commands']))}: {e(x['reason'])}; operations "
                f"{e(', '.join(x['operations']) or 'none')}, forms {e(', '.join(x['forms']) or 'none')}"
                + (f"; options shown disabled: {e(', '.join(o['option'] + ' ' + o['label'] for o in x['options']))}"
                   if x.get("options") else "") + "</li>"
                for x in R["not_available"]) + "</ul>")
        parts.append("<h3>Other questions</h3>" + self.questions_of("other", "") + "</section>")
        return "".join(parts)

    def summary(self):
        qs = self.D["questions"]
        open_ = [q for q in qs if q["answer"] is None]
        approved = self.D.get("approved") is True and self.final
        state = ('<span class="pill done">approved</span>' if approved else
                 '<span class="pill open">drafts: not approved</span>')
        kinds = []
        for kind in judgment.QUESTION_KINDS:
            mine = [q for q in qs if q["kind"] == kind]
            if mine:
                links = ", ".join(f'<a href="#q-{e(q["id"])}">{e(q["id"])}</a>' for q in mine)
                kinds.append(f'<tr data-kind="{e(kind)}" data-count="{len(mine)}"><td>{e(kind)}</td>'
                             f'<td>{len(mine)}</td><td>{len([q for q in mine if q["answer"] is None])}</td>'
                             f'<td>{links}</td></tr>')
        nav = "".join(f'<li><a href="#form-{e(f["name"])}">Form {e(f["name"])}</a></li>' for f in self.S["forms"])
        nav += "".join(f'<li><a href="#res-{e(r["name"])}">Resource {e(r["name"])}</a></li>'
                       for r in self.R["resources"])
        nav += '<li><a href="#auth">Login and access</a></li><li><a href="#other">Other</a></li>'
        return (f"<h1>Design review</h1><p>{state} Model <code>{e(self.R['model']['index_id'])}</code>; "
                f"{len(self.S['forms'])} forms, {len(self.R['resources'])} resources, "
                f"{sum(len(r['operations']) for r in self.R['resources'])} operations; {len(qs)} questions, "
                f"{len(open_)} open.</p>"
                "<p class=muted>Answer each question in decisions.json (<code>answer</code>: <code>true</code> "
                "accepts the proposal, otherwise a value shaped like it), set <code>approved</code> to true, then "
                "run approve.py.</p>"
                f"<nav><ul>{nav}</ul></nav><h3>Questions per kind</h3><div class=scroll><table><tr><th>kind</th>"
                f"<th>questions</th><th>open</th><th></th></tr>{''.join(kinds)}</table></div>")

    def html(self):
        body = [self.summary()]
        body += [self.form(f) for f in self.S["forms"]]
        body += [self.resource(r) for r in self.R["resources"]]
        body += [self.auth(), self.outside()]
        template = TEMPLATE.read_text(encoding="utf-8")
        return template.replace("{{title}}", e(f"Design review · {self.R['model']['index_id']}")) \
            .replace("{{body}}", "\n".join(body))


def is_page(docs):
    """True for a design of the page variant (Java source): a form with `layout: page` or an operation with `call`."""
    return any(f.get("layout") == "page" for f in docs["screens.json"]["forms"]) or \
        any(o.get("call") for r in docs["resources.json"]["resources"] for o in r["operations"])


def load(design):
    design = Path(design)
    try:
        decisions = json.loads((design / "decisions.json").read_text(encoding="utf-8"))
        final = decisions.get("approved") is True and all((design / n).exists() for n in DOCS)
        folder = design if final else design / "draft"
        docs = {n: json.loads((folder / n).read_text(encoding="utf-8")) for n in DOCS}
    except FileNotFoundError as err:
        raise Unreadable(f"design: {err.filename} not found (run discover.py first)")
    except (OSError, ValueError) as err:
        raise Unreadable(f"design: cannot read {design}: {err}")
    return docs, decisions, final


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", help="the codemap model export folder")
    ap.add_argument("--project", help="the converted project's package folder (screen_layouts.py); not for a Java design")
    ap.add_argument("--design", help="the design folder")
    ap.add_argument("-o", "--out", help="the HTML file (default <design>/report.html)")
    a = ap.parse_args(argv)
    missing = [f"--{k}" for k in ("model", "design") if not getattr(a, k)]
    if missing:
        print(f"NEED_SETTINGS: {', '.join(missing)}")
        return 2
    try:
        ex = discover.Export(a.model)
    except discover.InputError as err:
        print(f"model: {err}")
        return 2
    try:
        docs, decisions, final = load(a.design)
        if is_page(docs):
            layouts = {}          # a page has no map: no screen_layouts.py is read
        elif not a.project:
            print("NEED_SETTINGS: --project")
            return 2
        else:
            layouts = read_layouts(Path(a.project) / "screen_layouts.py")
    except Unreadable as err:
        print(str(err))
        return 2
    rep = Report(ex, layouts, docs, decisions, final)
    out = Path(a.out) if a.out else Path(a.design) / "report.html"
    out.write_text(rep.html(), encoding="utf-8")
    qs = decisions["questions"]
    print(f"REPORT: {out} ({len(docs['screens.json']['forms'])} forms, {len(qs)} questions, "
          f"{len([q for q in qs if q['answer'] is None])} open)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
