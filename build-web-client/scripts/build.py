#!/usr/bin/env python3
"""The React client of a web application from its approved design documents.

    build.py --design <dir> --out <dir> [--theme <name | folder>]

Reads design-web-app's approved documents (`<design>/{resources,entities,screens,auth}.json`, `decisions.json`,
`openapi.yaml`), refuses them unless `decisions.json` is approved and every document's hash, openapi.yaml's
included (R41), is the approved one (design-web-app's `validate.py` `document_hash`), and writes a Vite + React + TypeScript project into `--out`:
the generic runtime (templates/react: routes, guard, forms, lists, keys, the HTTP client and the error model),
`src/generated/app.json` (what the runtime shows: forms, screens, entries, keys, navigation, the operations'
routes, the login), `src/validation/<form>.ts` (the form's data-entry validators, with the original messages) and
their tests, `src/api/operations.ts` (one typed function per operation, over the types openapi-typescript writes
from `design/openapi.yaml` at `npm run build`), and `design/` (the documents it was built from).

The client depends on the design documents and openapi.yaml only, never on a backend.

`--theme`: a theme of this skill (`themes/<name>/`) or a theme folder: `theme.json` (layout choices and fonts,
schemas/theme.schema.json), `theme.css` (written as `src/styles/theme.css`, loaded after the defaults) and
`assets/` (copied to `public/theme/`), each but theme.json optional. Without it the client has the default look
(an empty theme.css).

Exit 0 `BUILT: <out> (<n> forms, <n> operations, login <form or none>)` · 1 the documents are refused (one `path:
problem` line each, nothing written; a bad theme: `THEME_INVALID: <path>: <message>`) · 2 unreadable or missing input (`NEED_SETTINGS: ...`, `design: ...`,
`out: ...`, `theme: ...`).

What the generated project does: references/client.md.
"""
import argparse
import html
import importlib.util
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import jsonschema
import yaml

SKILL = Path(__file__).resolve().parents[1]
TEMPLATE = SKILL / "templates" / "react"
VALIDATE = SKILL.parent / "design-web-app" / "scripts" / "validate.py"
DOCS = ["resources.json", "entities.json", "screens.json", "auth.json"]
MARKER = ".build-web-client.json"
THEMES = SKILL / "themes"
THEME_SCHEMA = SKILL / "schemas" / "theme.schema.json"
THEME_NAME = re.compile(r"^[a-z0-9-]+$")
# the colours the template's dark-scheme block sets: a theme sets them all, or the ones it leaves take the template's
# dark values in a dark-mode browser (theme.css wins per variable)
THEME_COLOURS = ["--bg", "--surface", "--text", "--muted", "--line", "--accent", "--accent-text", "--ok-bg",
                 "--ok-line", "--bad", "--bad-bg"]
METHODS = ("get", "post", "put", "delete", "patch")
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
# the order a screen's tab label is chosen in, by the kinds of the entries the screen offers
TAB_ORDER = ["list", "add", "edit", "delete", "action", "view"]
TAB_LABEL = {"list": "List", "add": "Add", "edit": "Edit", "delete": "Delete", "view": "View"}


class Refused(Exception):
    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


class InputError(Exception):
    pass


def _validate_module():
    """design-web-app's validate.py: the reference canonical JSON and approval hash."""
    if not VALIDATE.is_file():
        raise InputError(f"design: {VALIDATE} is missing (design-web-app must be beside this skill: its "
                         "validate.py gives the approval hash)")
    spec = importlib.util.spec_from_file_location("_design_web_app_validate", VALIDATE)
    mod = importlib.util.module_from_spec(spec)
    before = sys.dont_write_bytecode
    sys.dont_write_bytecode = True          # no __pycache__ written into design-web-app
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = before
    return mod


# ---------------------------------------------------------------- reading and checking the design

def page_variant(folder):
    """True when the design is design-web-app's page variant (a Java source): a form with `layout: page` or an
    operation with `call`. A document that cannot be read is not judged here (read_design reports it)."""
    try:
        S = json.loads((folder / "screens.json").read_text(encoding="utf-8"))
        R = json.loads((folder / "resources.json").read_text(encoding="utf-8"))
        forms = S.get("forms") or []
        ops = [o for r in R.get("resources") or [] for o in r.get("operations") or []]
        return any(f.get("layout") == "page" for f in forms) or any("call" in o for o in ops)
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def read_design(folder):
    docs = {}
    for name in DOCS + ["decisions.json"]:
        p = folder / name
        try:
            docs[name] = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise InputError(f"design: {p} is missing (run design-web-app's approve.py)") from None
        except (OSError, ValueError) as e:
            raise InputError(f"design: {p}: {e}") from None
    p = folder / "openapi.yaml"
    try:
        docs["openapi.yaml"] = yaml.safe_load(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InputError(f"design: {p} is missing (run design-web-app's openapi.py)") from None
    except (OSError, yaml.YAMLError) as e:
        raise InputError(f"design: {p}: {e}") from None
    return docs


def check_approval(docs):
    D = docs["decisions.json"]
    if D.get("approved") is not True:
        return ["decisions.json/approved: false: the documents are not approved (a person approves them in "
                "decisions.json, then design-web-app's approve.py writes them)"]
    hashes = D.get("approved_hash")
    if not isinstance(hashes, dict):
        return ["decisions.json/approved_hash: missing (run design-web-app's approve.py)"]
    document_hash = _validate_module().document_hash
    problems = []
    for name in DOCS + ["openapi.yaml"]:
        if name not in hashes:
            problems.append(f"decisions.json/approved_hash: no hash of {name} (approved before {name} was part of "
                            "the approval: run design-web-app's approve.py again)")
        elif hashes[name] != document_hash(docs[name]):
            problems.append(f"{name}: does not match decisions.json approved_hash (changed since approval)")
    return problems


def _wire(api, prop):
    """How a value goes on the wire (R40, every value a string): `bytes` (base64 of its bytes, contentEncoding
    base64) and `cobol` (a number's x-cobol-type {numeric, digits, scale, signed}, or null) for the client's own
    formatting; nothing is converted."""
    sch = {**_ref(api, prop), **{k: v for k, v in prop.items() if k != "$ref"}}
    return {"bytes": sch.get("contentEncoding") == "base64", "cobol": sch.get("x-cobol-type")}


def _ref(api, node):
    while isinstance(node, dict) and "$ref" in node:
        target = api
        try:
            for part in node["$ref"].lstrip("#/").split("/"):
                target = target[part.replace("~1", "/").replace("~0", "~")]
        except (KeyError, TypeError):
            raise Refused([f"openapi.yaml: {node['$ref']} does not resolve"]) from None
        node = target
    return node


def _json(node):
    return ((node or {}).get("content") or {}).get("application/json") or {}


def api_operations(docs):
    """The operations of openapi.yaml as the client calls them: {opRef: route, inputs and response}."""
    api, R, A = docs["openapi.yaml"], docs["resources.json"], docs["auth.json"]
    if not isinstance(api, dict) or not isinstance(api.get("paths"), dict):
        raise Refused(["openapi.yaml: not an API document (write it again with design-web-app's openapi.py)"])
    problems = []
    want = f"0.1+{docs['decisions.json']['approved_hash']['resources.json'][:12]}"
    if (api.get("info") or {}).get("version") != want:
        problems.append(f"openapi.yaml/info/version: {(api.get('info') or {}).get('version')!r} is not {want!r}: "
                        "not written from the approved documents (write it again with design-web-app's openapi.py)")
    known = {f"{r['name']}.{o['name']}": o for r in R["resources"] for o in r["operations"]}
    login = A.get("login")
    out, job_routes = {}, {}
    for path, item in api["paths"].items():
        for method, op in item.items():
            if method not in METHODS:
                continue
            ref = op.get("x-operation")
            if ref is None and op.get("x-jobs"):
                # D5: the job routes run no program: the jobs page calls them (the caller's list, one job, an output)
                held = re.findall(r"\{([^}]+)\}", path)
                kind = {0: "list", 1: "status", 2: "output"}.get(len(held)) if method == "get" else None
                if kind is None or kind in job_routes:
                    problems.append(f"openapi.yaml/paths/{path}/{method}: a job route the jobs page does not know "
                                    "(GET /jobs, GET /jobs/{id}, GET /jobs/{id}/output/{dd}, once each)")
                    continue
                job_routes[kind] = {"path": path, "roles": list(op.get("x-roles") or []),
                                    "names": sorted(op["x-jobs"]) if isinstance(op["x-jobs"], dict) else []}
                continue
            if ref not in known:
                problems.append(f"openapi.yaml/paths/{path}/{method}: operation {ref!r} is not in resources.json")
                continue
            params, cursor, session = [], False, False
            for p in op.get("parameters") or []:
                p = _ref(api, p)
                if p.get("in") == "header":
                    session = session or p.get("name", "").lower() == "x-session-id"
                elif p.get("in") == "query" and p.get("name") == "cursor":
                    cursor = True
                elif p.get("in") in ("path", "query"):
                    params.append({"in": p["in"], "name": p["name"],
                                   "request": p.get("x-request-field") or p["name"], "password": False,
                                   "required": p["in"] == "path" or bool(p.get("required")),
                                   **_wire(api, p.get("schema") or {})})
            schema = _ref(api, _json(op.get("requestBody")).get("schema") or {})
            version = False
            for name, prop in (schema.get("properties") or {}).items():
                if name == "version" and known[ref].get("uses_version"):
                    version = True
                    continue
                params.append({"in": "body", "name": name, "request": prop.get("x-request-field") or name,
                               "password": prop.get("format") == "password"
                                           or _ref(api, prop).get("format") == "password",
                               "required": name in (schema.get("required") or []), **_wire(api, prop)})
            ok = _ref(api, _json((op.get("responses") or {}).get("200")).get("schema") or {})
            response = sorted((ok.get("properties") or {}).keys())
            response_bytes = sorted(n for n, x in (ok.get("properties") or {}).items() if _wire(api, x)["bytes"])
            nxt = op.get("x-next") or {}
            confirm = op.get("x-confirm")
            if confirm is not None:
                # C1 / S30: the dialog shows the program's own words; without them the call would go unconfirmed
                text = shown_message(confirm.get("text"), None) if isinstance(confirm, dict) else None
                # D3: a {NAME} whose literal the input typed chooses (x-confirm message_values) is the client's to
                # fill: passed on with its cases (the dialog's choice of the literal is slice 3 Task 7's)
                chosen = confirm.get("message_values") if isinstance(confirm, dict) else None
                if text is None and chosen and isinstance(confirm.get("text"), str):
                    holes = {h[1:-1] for h in HOLE.findall(confirm["text"])}
                    if holes <= {v.get("placeholder") for v in chosen}:
                        text = confirm["text"]
                if not isinstance(confirm, dict) or not isinstance(confirm.get("text"), str) \
                        or not confirm["text"].strip():
                    problems.append(f"openapi.yaml/paths/{path}/{method}/x-confirm: {ref} confirms with no text: the "
                                    "program's confirmation message is needed before the call")
                    confirm = None
                elif text is None:
                    problems.append(f"openapi.yaml/paths/{path}/{method}/x-confirm: the confirmation of {ref} holds a "
                                    f"value the program fills at run time ({confirm['text']!r}): the client cannot "
                                    "show it")
                    confirm = None
                else:
                    confirm = {"message": confirm.get("message"), "text": text,
                               **({"message_values": chosen} if chosen else {})}
            out[ref] = {
                "operation": ref, "operation_id": op.get("operationId") or ref.replace(".", "_"),
                "method": method.upper(), "path": path, "kind": op.get("x-kind") or known[ref]["kind"],
                "sign_on": bool(login) and ref == login.get("operation"),
                "session_header": session, "params": params, "cursor": cursor, "version": version,
                "response": response, "response_bytes": response_bytes, "next": nxt.get("form"),
                "next_when": [{"when": x.get("when"), "form": x.get("form")} for x in op.get("x-next-when") or []],
                "not_available": [x.get("reason") for x in op.get("x-not-available") or []],
                # C1: the program's own confirmation message, shown in a dialog before the call (cancel: no call)
                "confirm": confirm,
                # D1: the program allocates the new record's key (the add sends none); D4: the job it submits
                "key_from": op.get("x-key-from"), "job": op.get("x-job"),
            }
    for ref in known:
        if ref not in out:
            problems.append(f"openapi.yaml: no route for {ref} (write it again with design-web-app's openapi.py)")
    submits = sorted(r for r, o in out.items() if o["job"])
    if (submits or job_routes) and set(job_routes) != {"list", "status", "output"}:
        problems.append(f"openapi.yaml: the jobs page needs GET /jobs, GET /jobs/{{id}} and GET /jobs/{{id}}/output/"
                        f"{{dd}} (x-jobs){' for ' + ', '.join(submits) if submits else ''}; "
                        f"{', '.join(sorted(job_routes)) or 'none'} given (write it again with design-web-app's "
                        "openapi.py)")
    if problems:
        raise Refused(problems)
    jobs = None
    if job_routes:
        jobs = {k: job_routes[k]["path"] for k in ("list", "status", "output")}
        jobs.update({"roles": job_routes["list"]["roles"], "names": job_routes["list"]["names"]})
    return out, jobs


# ---------------------------------------------------------------- the client model

def humanize(name):
    return name.replace("_", " ").strip().capitalize()


def _exchanges(op):
    conv = op.get("conversation") or {}
    paging = op.get("paging") or {}
    return [*(conv.get("exchanges") or []), *[x for x in (paging.get("next_exchange"), paging.get("previous_exchange"))
                                                if x]]


def _resource_ops(R):
    return {f"{r['name']}.{o['name']}": o for r in R["resources"] for o in r["operations"]}


def entry_screen(form, entry, op):
    """The screen an entry shows: the screen of a key that runs it, else the screen holding every map field its
    exchanges type into, else the form's first screen (None for a form with no screen)."""
    for k in form["keys"]:
        if k["does"] == "entry" and k.get("target") == entry["name"] and k.get("screen"):
            return k["screen"]
    typed = {f["map_field"] for x in _exchanges(op) for f in x.get("fields_from") or []}
    for s in form["screens"]:
        on = {f["map_field"] for f in form["fields"] if f["screen"] == s}
        if typed and typed <= on:
            return s
    return form["screens"][0] if form["screens"] else None


def _field_of(form, screen, map_field):
    """The web field of `form` for a map field, on `screen` first."""
    hits = [f for f in form["fields"] if f["map_field"] == map_field]
    hit = next((f for f in hits if f["screen"] == screen), hits[0] if hits else None)
    return hit["name"] if hit else None


def entry_model(form, entry, op, api_op, screen):
    """What the runtime needs to run an entry: each API input with the form field it is typed in, where each
    response field goes (form fields, list rows), and what comes back."""
    typed = {}
    for x in _exchanges(op):
        for f in x.get("fields_from") or []:
            if f["from"].startswith("request."):
                typed.setdefault(f["from"][len("request."):], f["map_field"])
    params = [{**p, "field": _field_of(form, screen, typed[p["request"]]) if p["request"] in typed else None}
              for p in api_op["params"]]
    result = (op.get("conversation") or {}).get("result") or {}
    fill = {}
    for f in result.get("fields") or []:
        names = sorted({x["name"] for x in form["fields"] if x["map_field"] == f["map_field"]})
        if names and f["to"] in api_op["response"]:
            fill[f["to"]] = names
    rows = None
    if result.get("rows") and "rows" in api_op["response"]:
        rows = {"list": result["rows"]["list"], "columns": {c["to"]: c["column"] for c in result["rows"]["columns"]}}
    return {"name": entry["name"], "kind": entry["kind"], "operation": entry["operation"], "screen": screen,
            "label": humanize(entry["name"]), "params": params, "fill": fill, "rows": rows,
            "message": "message" in api_op["response"], "notes": api_op["not_available"]}


def confirm_values(form, screen, api_op, at, problems):
    """D3: the literal each {NAME} of the operation's confirmation takes, as the form chooses it: each case's
    condition on the map input named by the form field it is typed in (on the entry's screen). A map input no input
    field of the form holds is refused (the literal could not be chosen)."""
    out = []
    for v in ((api_op.get("confirm") or {}).get("message_values") or []):
        cases = []
        for c in v.get("cases") or []:
            when = c["when"]
            field = next((f["name"] for f in form["fields"] if f["map_field"] == when["field"] and f["input"]
                          and f["screen"] == screen), None) or next(
                (f["name"] for f in form["fields"] if f["map_field"] == when["field"] and f["input"]), None)
            if field is None:
                problems.append(f"{at}: the confirmation of {api_op['operation']} chooses {{{v['placeholder']}}} by "
                                f"{when['field']}, which is no input field of the form {form['name']}")
                continue
            cases.append({"when": {**when, "field": field}, "literal": c["literal"]})
        out.append({"placeholder": v["placeholder"], "cases": cases})
    return out


DEFAULT_MESSAGE = {
    "required": lambda p: "Required",
    "numeric": lambda p: "Digits only",
    "length": lambda p: (f"At least {p['min']} and at most {p['max']} characters" if p.get("min")
                         else f"At most {p['max']} characters"),
    "decimal": lambda p: f"A number with at most {p['precision'] - p['scale']} digits and {p['scale']} decimals",
    "date": lambda p: f"A date as {p['format']}",
    "in": lambda p: "One of " + ", ".join(p["values"]),
    "range": lambda p: f"From {p['min']} to {p['max']}",
    "pattern": lambda p: "Not in the expected form",
    "custom": lambda p: p.get("description") or "Checked by the server",
}


def with_values(text, values):
    """A rule message with each {NAME} replaced by the literal the design gives it (`message_values`)."""
    if text is None:
        return None
    for v in values or []:
        text = text.replace("{" + v["name"] + "}", v["value"].strip())
    return text


# a {NAME} left in a message: a value the program computes at run time, which the client cannot show (S13)
HOLE = re.compile(r"\{[A-Za-z0-9][A-Za-z0-9_-]*\}")


def shown_message(text, values):
    """The message the client shows for a rule: its {NAME}s replaced (S12); None when one is left (a run-time
    value: the program's own message comes back from the server instead)."""
    text = with_values(text, values)
    return None if text is None or HOLE.search(text) else text


def form_rules(form, ops):
    """The form's data-entry rules as the client runs them: each distinct (field, screen, kind, params, message)
    once, a program rule with the operations it runs before (R13: the union of its copies' operations; a copy with
    none runs it before every submit) and its chain when its program shows only the first failure."""
    chains = set(form.get("first_failure_only") or [])
    seen, rules = {}, []
    for r in form["rules"]:
        # the literal the program moves into each {NAME} of its message on the path to the check (S12); a message
        # with a run-time value left is not the client's (S13: of a date rule's failure messages only those it can show)
        mv = r.get("message_values")
        messages = r["params"].get("messages")
        r = {**r, "message": shown_message(r["message"], mv),
             "params": {**r["params"], **({"messages": {k: m for k, t in messages.items()
                                                       if (m := shown_message(t, mv)) is not None}}
                                          if isinstance(messages, dict) else {})}}
        key = json.dumps([r["field"], r.get("screen"), r["kind"], r["params"], r["message"], r.get("when")],
                         sort_keys=True)
        program = r["origin"] == "program"
        operations = [o for o in r.get("operations") or [] if o in ops] if program else None
        if key in seen:
            kept = seen[key]
            if r.get("id") and r["id"] not in kept["ids"]:
                kept["ids"].append(r["id"])         # a filter may name either copy (S21)
            if program and kept["operations"]:
                kept["operations"] = kept["operations"] + [o for o in operations if o not in kept["operations"]] \
                    if operations else []
            continue
        unit = (r.get("lines") or {}).get("unit") if program else None
        seen[key] = {
            "field": r["field"], "screen": r.get("screen"), "kind": r["kind"], "params": r["params"],
            "message": r["message"] if r["message"] is not None else DEFAULT_MESSAGE[r["kind"]](r["params"]),
            "origin": r["origin"], "operations": operations, "chain": unit if unit in chains else None,
            "lines": r.get("lines"), "ids": [r["id"]] if r.get("id") else [],
            # P14: the conditions on other inputs under which the program runs the check (null: always)
            "when": r.get("when") or None,
        }
        rules.append(seen[key])
    return rules


def form_model(form, docs, api_ops, at, problems):
    R = docs["resources.json"]
    rops = _resource_ops(R)
    entries = []
    for j, e in enumerate(form["entries"]):
        op = rops[e["operation"]]
        screen = entry_screen(form, e, op)
        en = entry_model(form, e, op, api_ops[e["operation"]], screen)
        values = confirm_values(form, screen, api_ops[e["operation"]], f"{at}/entries/{j}", problems)
        if values:
            en["confirm_values"] = values
        for p in en["params"]:
            if p["required"] and p["field"] is None:
                problems.append(f"{at}/entries/{j}: {e['name']} sends the required {p['in']} input {p['name']} "
                                f"(request field {p['request']}), which no field of the form {form['name']} fills "
                                "(the operation's exchanges type it into no map field of the form)")
        entries.append(en)
    passwords = sorted({p["field"] for en in entries for p in en["params"] if p["password"] and p["field"]})
    login = docs["auth.json"].get("login")
    if login and login.get("form") == form["name"]:
        passwords = sorted(set(passwords) | {login["password_field"]})
    filled = {n for en in entries for names in en["fill"].values() for n in names}
    modes = field_modes(form, entries)
    screens = []
    for sid in form["screens"] or [None]:
        on = [en for en in entries if en["screen"] == sid]
        kinds = {en["kind"] for en in on}
        main = next((k for k in TAB_ORDER if k in kinds), None)
        primary = next((en for en in on if en["kind"] == main), None)
        keys = [{"aid": k["aid"], "label": k["label"], "does": k["does"], "target": k.get("target"),
                 "then": k.get("then")} for k in form["keys"] if k.get("screen") in (None, sid)]
        targeted = {k["target"] for k in keys if k["does"] == "entry"}
        screens.append({
            "id": sid,
            "label": (TAB_LABEL.get(main) or primary["label"]) if primary else form["title"],
            "primary": primary["name"] if primary else None,
            "fields": [{"name": f["name"], "label": f["label"] or humanize(f["name"]), "length": f["length"],
                        "type": f["type"], "input": f["input"], "row": f["row"], "col": f["col"],
                        "section": f["section"], "password": f["name"] in passwords,
                        "mode": modes.get((f["name"], sid), modes.get((f["name"], None)))}
                       for f in sorted(form["fields"], key=lambda f: (f["row"], f["col"]))
                       if f["screen"] == sid and (f["input"] or f["name"] in filled)],
            "lists": [list_model(li) for li in form["lists"] if li["screen"] == sid and _list_is_used(li, entries)],
            "keys": keys,
            "buttons": [en["name"] for en in on if en["name"] not in targeted],
        })
    for j, r in enumerate(form["rules"]):
        if r["kind"] == "pattern" and not isinstance(r["params"].get("example"), str):
            problems.append(f"{at}/rules/{j}/params: form {form['name']}, field {r['field']}: a pattern rule needs "
                            "an example (S29: a value it accepts, which the generated tests check)")
    for s in screens:
        for li in s["lists"]:
            lister = next((en for en in entries if en["rows"] and en["rows"]["list"] == li["name"]), None)
            queried = {p["field"] for p in (lister or {}).get("params") or [] if p["in"] == "query" and p["field"]}
            ids = {r.get("id") for r in form["rules"] if r.get("id")}
            for j, x in enumerate(li["filters"]):
                if x["field"] not in queried:
                    problems.append(f"{at}/lists/{li['name']}/filters/{j}: {x['field']} is no query parameter the "
                                    "list's operation takes from the form: the filter would not be sent")
                problems += [f"{at}/lists/{li['name']}/filters/{j}: rule {r!r} is not a rule of the form"
                             for r in x["rules"] if r not in ids]
    default = next((en["name"] for en in entries if en["kind"] == "list"), entries[0]["name"] if entries else None)
    # the menu options the translation cannot reach (R30): shown disabled with their label (no program name)
    unavailable = [{"option": o["option"], "label": o["label"]} for na in R.get("not_available") or []
                   if form["name"] in na["forms"] for o in na.get("options") or []]
    return {
        "name": form["name"], "title": form["title"], "kind": form["kind"], "resource": form["resource"],
        "sections": [{"name": s["name"], "title": s["title"]} for s in form["sections"]],
        "screens": screens, "entries": {en["name"]: en for en in entries}, "default_entry": default,
        "navigation": [{"label": n["label"], "option": n.get("option"), "to": n["to"], "entry": n.get("entry")}
                       for n in form["navigation"]],
        "unavailable": unavailable,
    }


def _mode(numeric, scale, signed):
    """The keyboard a number is typed on (inputMode): digits, digits and a decimal point, or the full keyboard when a
    sign may be typed (a phone's number pads have no minus)."""
    if not numeric or signed:
        return None
    return "decimal" if scale else "numeric"


def field_modes(form, entries):
    """The keyboard of each field ({(field, screen): inputMode}): from the x-cobol-type of the API input it is sent
    as (digits, scale, sign), else from its rules (decimal; numeric, a range of whole numbers from 0), else from its
    map type; None: text."""
    modes = {}
    for f in form["fields"]:
        if f["type"] in ("numeric", "decimal"):
            modes[(f["name"], f["screen"])] = f["type"]
    for r in form["rules"]:
        if r["kind"] == "decimal":
            modes[(r["field"], r.get("screen"))] = _mode(True, r["params"]["scale"], r["params"].get("signed"))
        elif (r["kind"] == "numeric" or (r["kind"] == "range" and all(
                isinstance(r["params"].get(b), int) and r["params"][b] >= 0 for b in ("min", "max")))) \
                and (r["field"], r.get("screen")) not in modes:
            modes[(r["field"], r.get("screen"))] = "numeric"     # digits, or a whole number from 0 up
    for en in entries:
        for p in en["params"]:
            c = p.get("cobol") or {}
            if p["field"] and c.get("numeric"):
                modes[(p["field"], en["screen"])] = _mode(True, c.get("scale") or 0, c.get("signed"))
    return modes


def list_model(li):
    """A list as the client shows it: the selection column of its row actions (R31) becomes the actions' buttons."""
    actions = li.get("actions") or []
    hidden = {a["column"] for a in actions}
    return {"name": li["name"], "rows": li["rows"],
            "columns": [{"name": c["name"], "label": c["label"] or humanize(c["name"]), "length": c["length"],
                         "type": c["type"], "input": c["input"]} for c in li["columns"] if c["name"] not in hidden],
            "actions": [{"label": a["label"], "values": a["values"], "form": a["form"], "entry": a["entry"],
                         "key_from": a["key_from"], "field": None,
                         "fill": [{"column": x["column"], "field": x["field"]} for x in a.get("fill") or []]}
                        for a in actions],
            # C4 / S21: the inputs the list program filters its rows by, with the ids of the rules that check them
            "filters": [{"field": x["field"], "query": x["query"], "rules": list(x.get("rules") or [])}
                        for x in li.get("filters") or []]}


def link_row_actions(forms, problems):
    """Each row action's target field: the form field its entry's key (path input, else its first input) is typed
    in; refused when the entry takes none, and when a `fill` field is not an input its entry sends (S18: the value
    would be dropped), or a `fill` or key column is not a column the list's rows bring."""
    by_name = {f["name"]: f for f in forms}
    for i, f in enumerate(forms):
        for s in f["screens"]:
            for li in s["lists"]:
                at = f"screens.json/forms/{i}/lists/{li['name']}"
                shown = {c["name"] for c in li["columns"]}
                for k, a in enumerate(li["actions"]):
                    en = by_name.get(a["form"], {}).get("entries", {}).get(a["entry"])
                    params = [p for p in (en or {}).get("params") or [] if p["field"]]
                    key = next((p for p in params if p["in"] == "path"), params[0] if params else None)
                    if key is None:
                        problems.append(f"{at}/actions/{k}: the entry "
                                        f"{a['form']}/{a['entry']} takes no input the row's {a['key_from']} can fill")
                        continue
                    a["field"] = key["field"]
                    target = next((sc for sc in by_name[a["form"]]["screens"] if sc["id"] == en["screen"]), None)
                    inputs = {x["name"] for x in (target or {}).get("fields") or [] if x["input"]}
                    sent = {p["field"] for p in params}
                    for j, x in enumerate(a["fill"]):
                        if x["field"] not in inputs or x["field"] not in sent:
                            problems.append(f"{at}/actions/{k}/fill/{j}: {x['field']} is not an input of the screen "
                                            f"of {a['form']}/{a['entry']} that the entry sends: the row's "
                                            f"{x['column']} would be dropped")
                    for col in [a["key_from"], *[x["column"] for x in a["fill"]]]:
                        if col not in shown:
                            problems.append(f"{at}/actions/{k}: {col} is not a column the list shows: the row "
                                            "brings no value for it")


def _list_is_used(li, entries):
    """A list is shown when an entry fills its rows, or when it has an input column (e.g. a selection); a menu's
    own option table, which no operation fills, is shown as the navigation instead."""
    return any(en["rows"] and en["rows"]["list"] == li["name"] for en in entries) or \
        any(c["input"] for c in li["columns"])


def login_model(docs, api_ops):
    A = docs["auth.json"]
    login = A.get("login")
    if not login:
        return None
    by_field = {c["commarea_field"]: c["name"] for c in A.get("claims") or []}
    role_claim = next((c["name"] for c in A.get("claims") or [] if login.get("role") and c["from"] == login["role"]),
                      None)
    op = api_ops[login["operation"]]
    next_when = []
    for x in op["next_when"]:
        w = x["when"]
        claim = None if w is None else w.get("claim") or by_field.get(w.get("field"))
        next_when.append({"claim": claim, "values": None if w is None else w.get("values"),
                          "unknown": w is not None and claim is None, "form": x["form"]})
    return {
        "form": login["form"], "operation": login["operation"],
        "user_id_field": login["user_id_field"], "password_field": login["password_field"],
        "role_claim": role_claim, "roles": {r["value"]: r["name"] for r in login.get("roles") or []},
        "access": {a["role"]: a["forms"] for a in A.get("access") or []},
        "next": op["next"], "next_when": next_when,
    }


def client_model(docs):
    api_ops, jobs = api_operations(docs)
    S = docs["screens.json"]
    problems = []
    forms = [form_model(f, docs, api_ops, f"screens.json/forms/{i}", problems) for i, f in enumerate(S["forms"])]
    link_row_actions(forms, problems)
    login = login_model(docs, api_ops)
    problems += [f"screens.json: form name {f['name']!r} cannot be a route" for f in forms if not NAME.match(f["name"])]
    if problems:
        raise Refused(problems)
    title = (docs["openapi.yaml"].get("info") or {}).get("title") or "Application"
    title = re.sub(r"\s+API$", "", title)
    menus = [f["name"] for f in forms if f["kind"] == "menu"]
    others = [f["name"] for f in forms if f["kind"] != "login"]
    return {
        "title": title,
        "approved_hash": docs["decisions.json"]["approved_hash"],
        "login": login,
        "session": docs["auth.json"].get("session") or {"scope": "browser_tab", "claim": None},
        "landing": (menus or others or [f["name"] for f in forms] or [None])[0],
        "forms": forms,
        "operations": api_ops,
        "jobs": jobs,
    }


# ---------------------------------------------------------------- generated sources

def ts(value):
    return json.dumps(value, ensure_ascii=False)


CHECKS = {
    "required": lambda p: "required()",
    "numeric": lambda p: f"numeric({ts(bool(p.get('allow_blank')))}, {ts(p.get('size'))})",
    "length": lambda p: f"length({ts(p['max'])}, {ts(p.get('min', 0))}, {ts(bool(p.get('allow_blank')))})",
    "decimal": lambda p: f"decimal({ts(p['precision'])}, {ts(p['scale'])}, {ts(bool(p.get('allow_blank')))}, "
                         f"{ts(bool(p.get('signed')))}, {ts(p.get('format'))}, {ts(p.get('currency', '$'))}, "
                         f"{ts(p.get('decimal_point', '.'))})",
    "date": lambda p: f"date({ts(p['format'])}, {ts(bool(p.get('allow_blank')))}, {ts(p.get('messages') or {})})",
    "in": lambda p: f"oneOf({ts(p['values'])}, {ts(bool(p.get('allow_blank')))})",
    "range": lambda p: f"range({ts(p['min'])}, {ts(p['max'])}, {ts(bool(p.get('allow_blank')))})",
    "pattern": lambda p: f"pattern({ts(p['regex'])}, {ts(bool(p.get('allow_blank')))})",
    "custom": lambda p: "serverOnly()",
}


def render_validation(form, rules):
    """src/validation/<form>.ts: one validator per rule, with its original message."""
    used = sorted({CHECKS[r["kind"]](r["params"]).split("(")[0] for r in rules})
    lines = [f"// The data-entry rules of the form {form['name']} (generated by build-web-client from "
             "design/screens.json; do not edit).",
             "// A program rule runs only before the operations it lists (none: before every submit of its screen).",
             f"import {{ {', '.join(used + ['type Rule']) if used else 'type Rule'} }} from '../runtime/rules';",
             "", "export const rules: Rule[] = ["]
    for r in rules:
        where = f"{r['lines']['unit']} lines {r['lines']['from']}-{r['lines']['to']}" if r["lines"] else "the map"
        lines.append(f"  // {r['field']}: {r['kind']} ({where})")
        lines.append(f"  {{ field: {ts(r['field'])}, screen: {ts(r['screen'])}, kind: {ts(r['kind'])}, "
                     f"origin: {ts(r['origin'])}, operations: {ts(r['operations'])}, chain: {ts(r['chain'])},")
        lines.append(f"    ids: {ts(r['ids'])}, parts: {ts(r['params'].get('parts'))}, "
                     f"params: {ts(r['params'])},")
        if r.get("when"):
            lines.append(f"    when: {ts(r['when'])},")
        lines.append(f"    message: {ts(r['message'])}, test: {CHECKS[r['kind']](r['params'])} }},")
    lines += ["];", ""]
    return "\n".join(lines)


def _date_sample(fmt, year="2024", month="01", day="31"):
    out = fmt
    for token, value in (("CCYY", year), ("YYYY", year), ("YY", year[-2:]), ("MM", month), ("DD", day)):
        out = out.replace(token, value)
    return out


# a date rule's failure kinds (S13): the date each gives, and the year it is in
DATE_FAILURES = {"day_31": ("2024", "04", "31"), "february_30": ("2024", "02", "30"),
                 "february_29": ("2023", "02", "29")}


def _decimal_samples(p):
    """Values a decimal rule accepts and refuses for its sign, its form (numval / numval-c) and its notation (P9: the
    program's currency sign and decimal point; with a comma point the period separates the thousands), within its
    digits."""
    point, currency = p.get("decimal_point", "."), p.get("currency", "$")
    sep = "." if point == "," else ","
    whole = "1" if p["precision"] - p["scale"] >= 1 else ""
    num = whole + (point + "5" * p["scale"] if p["scale"] else "")
    if not num:
        return [], []
    good, bad = [num, f" {num} "], [num + "x"]
    (good if p.get("signed") else bad).append("-" + num)
    if p.get("format") in ("numval", "numval-c"):
        (good if p.get("signed") else bad).append(num + "-")
    if p.get("format") == "numval-c":
        good.append(currency + num)
        (good if p.get("signed") else bad).append(num + "CR")
        if p["precision"] - p["scale"] >= 4:
            good.append("1" + sep + "000" + num[len(whole):])
            if p["scale"]:
                bad.append("1" + point + "5" + sep + "5")       # no thousands separator after the point
    else:
        bad.append(currency + num)
    bad.append("9" * (p["precision"] - p["scale"] + 1))
    return good, bad


def samples(rule):
    """A value the rule refuses and one it accepts (None: no value can be made from the rule alone)."""
    k, p = rule["kind"], rule["params"]
    if k == "required":
        return "", "x"
    if k == "numeric":
        return "x", "1" * (p.get("size") or 1)
    if k == "length":
        return "x" * (p["max"] + 1), "x" * max(p["max"], p.get("min", 0))
    if k == "decimal":
        return "x", "0"
    if k == "date":
        return "x", _date_sample(p["format"])
    if k == "in":
        return next(v + "#" for v in p["values"]), p["values"][0]
    if k == "range":
        return str(p["max"] + 1), str(p["min"])
    if k == "pattern" and isinstance(p.get("example"), str):
        # S29: the example the design gives is accepted; a refused value is drawn when Python's reading of the
        # (portable) regex refuses one
        regex = re.compile(p["regex"])
        bad = next((v for v in ["\n", p["example"] + "\n", "#", "x", "0", ""] if not regex.fullmatch(v)
                    and not (p.get("allow_blank") and not v.strip())), None)
        return bad, p["example"]
    return None


def _condition_value(c, hold):
    """A value making the condition (P14 `when`) hold, or fail."""
    if c["test"] == "filled":
        return "x" if hold else ""
    if c["test"] == "blank":
        return "" if hold else "x"
    return c["value"] if hold else c["value"] + "#"


def render_validation_test(form, rules, screen_ops):
    """src/validation/<form>.test.ts: each rule's validator gives its message on a value it refuses and none on one
    it accepts; a program rule runs before the operations it lists only (R13)."""
    lines = [f"// Generated by build-web-client from design/screens.json (form {form['name']}); do not edit.",
             "import { describe, expect, it } from 'vitest';",
             "import { " + ", ".join((["applies"] if any(r.get("when") for r in rules) else []) + ["checkRule"] + (
                 ["rulesFor"] if any(r["origin"] == "program" and r["operations"] for r in rules) else []))
             + " } from '../runtime/rules';",
             f"import {{ rules }} from './{form['name']}';", "",
             f"describe({ts('validators of ' + form['name'])}, () => {{"]
    if not rules:
        lines[2] = ""
        lines.append("  it('has no rules', () => expect(rules).toEqual([]));")
    for i, r in enumerate(rules):
        s = samples(r)
        title = f"#{i} {r['field']} {r['kind']}"
        if r["kind"] == "custom":
            lines.append(f"  it({ts(title + ' is left to the server')}, () => "
                         f"expect(checkRule(rules[{i}], '')).toBeNull());")
        elif s is not None:
            bad, good = s
            lines.append(f"  it({ts(title + ' gives its message')}, () => {{")
            if bad is not None:
                lines.append(f"    expect(checkRule(rules[{i}], {ts(bad)})).toBe({ts(r['message'])});")
            lines.append(f"    expect(checkRule(rules[{i}], {ts(good)})).toBeNull();")
            lines.append("  });")
        if r["kind"] == "decimal":
            goods, bads = _decimal_samples(r["params"])
            lines.append(f"  it({ts(title + ' takes its sign and form only')}, () => {{")
            lines += [f"    expect(checkRule(rules[{i}], {ts(v)})).toBeNull();" for v in goods]
            lines += [f"    expect(checkRule(rules[{i}], {ts(v)})).toBe({ts(r['message'])});" for v in bads]
            lines.append("  });")
        if r["kind"] == "numeric" and (r["params"].get("size") or 0) > 1:
            # the program's class test on the field as typed: a shorter number is no number there
            lines.append(f"  it({ts(title + ' takes every position as a digit')}, () => {{")
            lines.append(f"    expect(checkRule(rules[{i}], {ts('1' * (r['params']['size'] - 1))})).toBe({ts(r['message'])});")
            lines.append(f"    expect(checkRule(rules[{i}], {ts(' ' + '1' * (r['params']['size'] - 1))})).toBe({ts(r['message'])});")
            lines.append("  });")
        if r["kind"] == "date" and r["params"].get("messages"):
            lines.append(f"  it({ts(title + ' gives the program message of each failure kind')}, () => {{")
            for kind, text in sorted(r["params"]["messages"].items()):
                if kind in DATE_FAILURES:
                    lines.append(f"    expect(checkRule(rules[{i}], {ts(_date_sample(r['params']['format'], *DATE_FAILURES[kind]))}))"
                                 f".toBe({ts(text)});")
            lines.append("  });")
        if r.get("when"):
            # P14: the rule runs when every condition holds, and not when any one of them fails
            hold = {c["field"]: _condition_value(c, True) for c in r["when"]}
            if all(_condition_value(c, True) == hold[c["field"]] for c in r["when"]):
                lines.append(f"  it({ts(title + ' runs only when its condition holds')}, () => {{")
                lines.append(f"    expect(applies(rules[{i}], {ts(hold)})).toBe(true);")
                for c in r["when"]:
                    lines.append(f"    expect(applies(rules[{i}], {ts({**hold, c['field']: _condition_value(c, False)})}))"
                                 ".toBe(false);")
                lines.append("  });")
        if r["origin"] == "program" and r["operations"]:
            here = screen_ops.get(r["screen"], []) if r["screen"] else [o for v in screen_ops.values() for o in v]
            others = sorted(set(here) - set(r["operations"]))
            lines.append(f"  it({ts(title + ' runs before its operations only')}, () => {{")
            for o in r["operations"]:
                lines.append(f"    expect(rulesFor(rules, {{ screen: {ts(r['screen'])}, operation: {ts(o)} }}))"
                             f".toContain(rules[{i}]);")
            for o in others:
                lines.append(f"    expect(rulesFor(rules, {{ screen: {ts(r['screen'])}, operation: {ts(o)} }}))"
                             f".not.toContain(rules[{i}]);")
            lines.append("  });")
    lines += ["});", ""]
    return "\n".join(lines)


def render_validation_index(forms):
    lines = ["// The validators of every form (generated by build-web-client; do not edit).",
             "import type { Rule } from '../runtime/rules';"]
    for f in forms:
        lines.append(f"import {{ rules as {f['name']} }} from './{f['name']}';")
    lines += ["", "export const validators: Record<string, Rule[]> = {"]
    lines += [f"  {f['name']}," for f in forms]
    lines += ["};", ""]
    return "\n".join(lines)


def render_operations(api_ops):
    """src/api/operations.ts: one typed function per operation of openapi.yaml (types: src/api/schema.d.ts,
    written by openapi-typescript), and the table the runtime calls them through."""
    lines = ["// The API's operations (generated by build-web-client from design/openapi.yaml; do not edit).",
             "// Types: src/api/schema.d.ts, written by `npm run gen:api` (openapi-typescript).",
             "import type { paths } from './schema';",
             "import { request, type AnyInput, type Input, type Ok, type Body, type Params } from '../runtime/http';",
             "", "type Call = (input: AnyInput) => Promise<unknown>;", ""]
    names = []
    for ref, op in sorted(api_ops.items()):
        fn = re.sub(r"\W", "_", op["operation_id"])
        names.append((ref, fn))
        o = f"paths[{ts(op['path'])}][{ts(op['method'].lower())}]"
        lines.append(f"/** {op['method']} {op['path']} ({ref}) */")
        lines.append(f"export function {fn}(input: Input<Params<{o}>, Body<{o}>>): Promise<Ok<{o}>> {{")
        lines.append(f"  return request({ts(ref)}, input) as Promise<Ok<{o}>>;")
        lines.append("}")
        lines.append("")
    lines.append("export const operations: Record<string, Call> = {")
    lines += [f"  {ts(ref)}: {fn} as unknown as Call," for ref, fn in names]
    lines += ["};", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- the theme

def _theme_folder(arg):
    """A bare name: the skill's themes/<name>/; anything with a path separator: that folder."""
    if "/" in arg or "\\" in arg:
        folder = Path(arg)
    elif THEME_NAME.fullmatch(arg):
        folder = THEMES / arg
        if not folder.is_dir():
            have = sorted(p.name for p in THEMES.iterdir() if p.is_dir()) if THEMES.is_dir() else []
            raise InputError(f"theme: {arg} is not a theme of build-web-client (themes/: {', '.join(have) or 'none'})")
    else:
        raise InputError(f"theme: {arg} is neither a theme name ([a-z0-9-]+) nor a folder")
    if not (folder / "theme.json").is_file():
        raise InputError(f"theme: {folder} has no theme.json")
    return folder


def _inside(path, folder):
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


def read_theme(arg):
    """The theme `arg` names: {"theme": theme.json, "css": theme.css's text, "assets": [(path, file)]}. Only the
    theme folder is read. Raises Refused (THEME_INVALID lines) for a bad theme, InputError for a missing one."""
    folder = _theme_folder(arg)
    if not _inside(folder / "theme.json", folder):
        raise Refused(["THEME_INVALID: theme.json: outside the theme folder"])
    try:
        theme = json.loads((folder / "theme.json").read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise Refused([f"THEME_INVALID: theme.json: not JSON ({e})"])
    schema = json.loads(THEME_SCHEMA.read_text(encoding="utf-8"))
    problems = []
    for err in sorted(jsonschema.Draft202012Validator(schema).iter_errors(theme), key=lambda e: list(e.path)):
        where = "/".join(["theme.json", *(str(p) for p in err.path)])
        problems.append(f"THEME_INVALID: {where}: {err.message}")
    if not problems and "logo" in theme:
        logo = folder / theme["logo"]
        if not logo.is_file() or not _inside(logo, folder):
            problems.append(f"THEME_INVALID: theme.json/logo: {theme['logo']} is not a file of the theme")
    assets = []
    if (folder / "assets").is_dir():
        for p in sorted((folder / "assets").rglob("*")):
            rel = p.relative_to(folder).as_posix()
            if not _inside(p, folder):
                problems.append(f"THEME_INVALID: {rel}: outside the theme folder")
            elif p.is_file():
                assets.append((p.relative_to(folder / "assets"), p))
    css = folder / "theme.css"
    if css.is_symlink() and not _inside(css, folder):
        problems.append("THEME_INVALID: theme.css: outside the theme folder")
    if problems:
        raise Refused(problems)
    text = css.read_text(encoding="utf-8") if css.is_file() else ""
    named = set(re.findall(r"(--[A-Za-z0-9-]+)\s*:", text))
    have = [c for c in THEME_COLOURS if c in named]
    warnings = []
    if have and len(have) < len(THEME_COLOURS):
        warnings.append(f"THEME_WARNING: theme.css sets {', '.join(have)} but not "
                        f"{', '.join(c for c in THEME_COLOURS if c not in named)}: in a dark-mode browser those "
                        "take the default dark values (set every colour variable together)")
    return {"theme": theme, "css": text, "assets": assets, "warnings": warnings}


def themed_index(text, theme):
    """index.html with the theme's layout choices on <html> (data-labels, data-columns, data-form, data-button,
    data-logo) and a stylesheet link per font."""
    attrs = {k: theme[k] for k in ("labels", "columns", "form", "button")}
    if "logo" in theme:
        attrs["logo"] = "theme/" + theme["logo"][len("assets/"):]
    tag = '<html lang="en"'
    assert text.count(tag) == 1, "the template's index.html has one <html lang=\"en\">"
    text = text.replace(tag, tag + "".join(f' data-{k}="{html.escape(str(v))}"' for k, v in attrs.items()))
    links = "".join(f'    <link rel="stylesheet" href="{html.escape(u)}" />\n' for u in theme.get("fonts", []))
    return text.replace("  </head>", links + "  </head>", 1)


# ---------------------------------------------------------------- writing the project

TEMPLATE_FILES = ["src", "index.html", "package.json", "package-lock.json", "tsconfig.json", "vite.config.ts",
                  ".gitignore"]
GENERATED = TEMPLATE_FILES + ["design", MARKER, "public/theme"]


def _write(dst, docs, design, model, theme=None):
    ignore = shutil.ignore_patterns("node_modules", "dist", "schema.d.ts", ".DS_Store")
    for name in TEMPLATE_FILES:
        src = TEMPLATE / ("gitignore" if name == ".gitignore" else name)
        if src.is_dir():
            shutil.copytree(src, dst / name, ignore=ignore)
        else:
            shutil.copy2(src, dst / name)
    if theme:
        index = dst / "index.html"
        index.write_text(themed_index(index.read_text(encoding="utf-8"), theme["theme"]), encoding="utf-8")
        (dst / "src" / "styles" / "theme.css").write_text(theme["css"], encoding="utf-8")
        for rel, src in theme["assets"]:
            (dst / "public" / "theme" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst / "public" / "theme" / rel)
    gen = dst / "src" / "generated"
    gen.mkdir(parents=True, exist_ok=True)
    (gen / "app.json").write_text(json.dumps(model, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    val = dst / "src" / "validation"
    val.mkdir(parents=True, exist_ok=True)
    S = {f["name"]: f for f in docs["screens.json"]["forms"]}
    for f in model["forms"]:
        rules = form_rules(S[f["name"]], model["operations"])
        screen_ops = {}
        for en in f["entries"].values():
            screen_ops.setdefault(en["screen"], []).append(en["operation"])
        (val / f"{f['name']}.ts").write_text(render_validation(f, rules), encoding="utf-8")
        (val / f"{f['name']}.test.ts").write_text(render_validation_test(f, rules, screen_ops), encoding="utf-8")
    (val / "index.ts").write_text(render_validation_index(model["forms"]), encoding="utf-8")
    (dst / "src" / "api").mkdir(parents=True, exist_ok=True)
    (dst / "src" / "api" / "operations.ts").write_text(render_operations(model["operations"]), encoding="utf-8")
    (dst / "design").mkdir()
    for name in DOCS + ["decisions.json", "openapi.yaml"]:
        shutil.copy2(design / name, dst / "design" / name)
    (dst / MARKER).write_text(json.dumps({"approved_hash": model["approved_hash"]}, indent=1) + "\n")


def write_project(out, docs, design, model, theme=None):
    """Writes into a temporary folder inside `out`, then swaps it in: a failed build leaves the previous one as it
    was; only what a build writes is replaced (node_modules, dist and other files the person adds stay)."""
    if out.exists() and not (out / MARKER).is_file() and any(out.iterdir()):
        raise InputError(f"out: {out} is not empty and was not written by build-web-client")
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".build-new-", dir=out))
    try:
        _write(tmp, docs, design, model, theme)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    trash = Path(tempfile.mkdtemp(prefix=".build-old-", dir=out))
    for rel in GENERATED:
        if (out / rel).exists():
            (trash / rel).parent.mkdir(parents=True, exist_ok=True)
            (out / rel).rename(trash / rel)
    for rel in GENERATED:
        if (tmp / rel).exists():
            (out / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).rename(out / rel)
    if (trash / "public").is_dir() and (out / "public").is_dir() and not any((out / "public").iterdir()):
        (out / "public").rmdir()            # the public/ an earlier theme's assets made, now empty
    shutil.rmtree(trash, ignore_errors=True)
    shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--design")
    ap.add_argument("--out")
    ap.add_argument("--theme", help="a theme of this skill (themes/<name>) or a theme folder")
    a = ap.parse_args(argv)
    for flag in ("design", "out"):
        if not getattr(a, flag):
            print(f"NEED_SETTINGS: --{flag}")
            return 2
    if page_variant(Path(a.design)):
        # Nothing to build yet for a Java design: the node passes its input on (a passthrough), it does not fail.
        print("SKIPPED: page variant (Java source) not supported yet (P5)")
        return 0
    design, out = Path(a.design), Path(a.out)
    try:
        docs = read_design(design)
        problems = check_approval(docs)
        if problems:
            raise Refused(problems)
        theme = read_theme(a.theme) if a.theme else None
        model = client_model(docs)
        write_project(out, docs, design, model, theme)
    except Refused as e:
        for p in e.problems:
            print(p)
        return 1
    except InputError as e:
        print(e)
        return 2
    except OSError as e:
        print(f"out: {e} (the previous build, if any, is unchanged)")
        return 2
    for w in theme["warnings"] if theme else []:
        print(w)
    login = model["login"]
    print(f"BUILT: {out} ({len(model['forms'])} forms, {len(model['operations'])} operations, login "
          f"{login['form'] if login else 'none'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
