#!/usr/bin/env python3
"""The API document (design/openapi.yaml, OpenAPI 3.1) of approved design documents.

    openapi.py --model <export dir> --design <dir>

approve.py writes it at approval, and its hash joins `approved_hash` (R41); this command writes it again from the
approved documents (they must validate and match `approved_hash`) when what it generates is the approved API
document; one that differs (the generator changed, or the file was edited) is refused: approve again. Exit 0
`OPENAPI: <file> (<n> paths)` · 1 the documents do not validate, or the API document is not the approved one
(their `path: problem` lines) · 2 unreadable input (`model: ...` / `NEED_SETTINGS: ...`).

The API is resource-shaped (references/documents.md, "openapi.yaml"): list `GET /<resource>` (the `cursor` query
parameter), create `POST /<resource>`, read `GET /<resource>/{key}`, update `PUT /<resource>/{key}`, delete
`DELETE /<resource>/{key}`, any other action `POST /<resource>[/{key}]/<action>`, the sign-on `POST /session`.
Bodies of create and update are shaped by the stored record (`<resource>_record`, map lengths as hints); every
value is a JSON string (R40): a number is its text as typed (leading zeros kept; the program checks it), described
by `x-cobol-type` {numeric, digits, scale, signed} for the client; a bytes value is the base64 of its bytes
(`contentEncoding: base64`) both ways;
responses carry the result's fields, the program's message, the rows and cursors of a list, the version token of a
read that keeps values between its exchanges, the JWT and next form of the sign-on; the error model `{code,
message, fields}`; JWT bearer security unless there is no login form (then a session id header per browser tab),
`x-roles`, `x-messages` and `x-not-available`. COMMAREA values read back (`state_to`) stay on the server.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import validate  # noqa: E402

ERROR = {
    "type": "object",
    "description": "Every refusal: `code` names its kind: invalid_request (400: the request's shape, a text outside "
                   "latin-1, a missing session id), unauthenticated (401: no valid JWT), sign_on_refused (401: the "
                   "sign-on program refused, `message` is its own message), forbidden (403: the role is not offered "
                   "the operation), stale_version (409), the runtime refusal's kind (422: RefusedValue, "
                   "RefusedLookup, RefusedUnsupported), ABEND (500: the program abended, `abend` is the abend code), "
                   "internal_error (500), not_available (501: a command the translation does not run). `message` "
                   "says it; `fields` gives a message per request field it concerns.",
    "required": ["code", "message"],
    "properties": {
        "code": {"type": "string"},
        "message": {"type": "string"},
        "fields": {"type": "object", "additionalProperties": {"type": "string"}},
        "abend": {"type": "string", "description": "the abend code (code ABEND only)"},
    },
    "additionalProperties": False,
}
JOB_STATUS = ["held", "running", "ended", "jcl_error"]
KEYED = {"read": "get", "update": "put", "delete": "delete"}
UNKEYED = {"list": "get", "create": "post"}


def cobol_type(t, model_type=None):
    """x-cobol-type of a numeric column (R40): its digits, scale and sign, as the model's field type gives them."""
    m = model_type or {}
    if t.get("sql") == "decimal":
        digits, scale = t.get("precision"), t.get("scale") or 0
    else:
        pic = re.findall(r"9\((\d+)\)|(9+)", str(m.get("source_type") or "").split("V")[0].upper())
        digits = sum(int(a) if a else len(b) for a, b in pic) or None
        scale = 0
    return {"numeric": True, "digits": digits, "scale": scale,
            "signed": m["signed"] if isinstance(m.get("signed"), bool) else None}


def sql_schema(t, model_type=None):
    """A stored value's schema. Every value is a string on the wire (R40): a number keeps the text typed or shown
    (leading zeros, the program's own checks), `x-cobol-type` tells the client its digits, scale and sign."""
    sql = t.get("sql")
    if sql in ("char", "varchar"):
        return {"type": "string", **({"maxLength": t["length"]} if t.get("length") else {})}
    if sql == "text":
        return {"type": "string"}
    if sql == "bytes":
        return {"type": "string", "contentEncoding": "base64", **({"x-max-bytes": t["length"]} if t.get("length")
                                                                   else {})}
    if sql in ("smallint", "integer", "bigint", "decimal"):
        return {"type": "string", "x-cobol-type": cobol_type(t, model_type)}
    if sql in ("date", "time"):
        return {"type": "string", "format": sql}
    if sql == "timestamp":
        return {"type": "string", "format": "date-time"}
    if sql == "double":         # page variant (Java double / float): a number
        return {"type": "number"}
    if sql == "boolean":        # page variant (Java boolean)
        return {"type": "boolean"}
    return {"type": "string"}


def text_schema(length, numeric=False):
    """A value shown in or typed into a map field: its text; the length when the map gives one."""
    s = {"type": "string"}
    if length:
        s["maxLength"] = length
    else:
        s["x-length"] = "unknown"
    if numeric:
        s["x-numeric"] = True
    return s


def used_request_fields(o):
    """The request fields the operation's exchanges (and its paging exchanges) take a value from."""
    c = o.get("conversation") or {}
    xs = list(c.get("exchanges") or [])
    for k in ("next_exchange", "previous_exchange"):
        if (o.get("paging") or {}).get(k):
            xs.append(o["paging"][k])
    out = set()
    for x in xs:
        for s in x["fields_from"] + x["state_from"]:
            if s["from"].startswith("request."):
                out.add(s["from"].split(".", 1)[1])
    return out


class Api:
    def __init__(self, docs, ex):
        self.docs, self.ex = docs, ex
        self.R, self.E, self.S, self.A = (docs[n] for n in ("resources.json", "entities.json", "screens.json",
                                                            "auth.json"))
        self.login = self.A.get("login")
        self.form_of = {}
        for f in self.S["forms"]:
            for p in f["programs"]:
                self.form_of.setdefault(p, f["name"])
        self.routes = {}
        self.tables = {}
        for e in self.E["entities"]:
            res = next((r for r in self.R["resources"] if r["store"] == e["store"] and r["record"] == e["record"]),
                       None)
            self.tables[res["name"] if res else e["table"]] = e

    # -- value schemas
    def record_name(self, r):
        return f"{r['name']}_record"

    def column(self, r, fid):
        e = self.tables.get(r["name"])
        return next((c for c in e["columns"] if c["field"] == fid), None) if e and fid else None

    def field_schema(self, fid):
        if fid in self.ex.fields:
            f = self.ex.fields[fid]
            return {**sql_schema(discover._sql(f.get("type") or {}, f, None), f.get("type")), "x-field": fid}
        return {"type": "string", "x-field": fid}

    def paging_state(self, o):
        """The map fields of a list's result that the program fills from its paging keys (e.g. a page number):
        the screen's paging state, not the resource; they are left out of the response (`x-screen-state`)."""
        keys = {k["field"] for k in (o.get("paging") or {}).get("cursor_keys") or []}
        if not keys:
            return set()
        p = discover.Program(self.ex, o["program"])
        out = set()
        for x in o["conversation"]["result"]["fields"]:
            for sid in p.map_screens:
                s = self.ex.screens[sid]
                for side, suffix in (("input", "I"), ("output", "O")):
                    rec = (s.get("symbolic") or {}).get(side)
                    for fid in self.ex.all_fields(rec) if rec else ():
                        if self.ex.fields[fid]["name"] == x["map_field"] + suffix and p.sources(fid) & keys:
                            out.add(x["map_field"])
        return out

    def shown_column(self, r, o, map_field):
        """The entity column of resource r whose value the program's map field shows (a field the program moves
        into the map's field), None when it shows none."""
        e = self.tables.get(r["name"])
        fields = {c["field"]: c for c in e["columns"] if c.get("field")} if e else {}
        p = discover.Program(self.ex, o["program"])
        for sid in sorted(p.map_screens):
            for side, suffix in (("input", "I"), ("output", "O")):
                rec = (self.ex.screens[sid].get("symbolic") or {}).get(side)
                for fid in self.ex.all_fields(rec) if rec else ():
                    if self.ex.fields[fid]["name"] == map_field + suffix:
                        hit = sorted(p.sources(fid) & set(fields))
                        if hit:
                            return fields[hit[0]]
        return None

    def map_field(self, program, map_field):
        for sid in sorted({s.get("screen") for s in self.ex.units[program].get("screens") or []
                           if s.get("layout") == "map" and s.get("screen")}):
            for f in (self.ex.screens.get(sid) or {}).get("fields") or []:
                if f.get("name") == map_field:
                    return f
        return None

    def form_field(self, ref, program, name):
        screens = {s.get("screen") for s in self.ex.units[program].get("screens") or []}
        for f in self.S["forms"]:
            if any(e["operation"] == ref for e in f["entries"]) or program in f["programs"]:
                for x in f["fields"]:
                    if x["name"] == name and x["screen"] in screens:
                        return x
        return None

    def is_password(self, o, x):
        lg = self.login
        return bool(lg) and (x["field"] == lg["password"] or
                             (o["program"] == lg["program"] and x["name"] == lg["password_field"]))

    def value(self, ref, r, o, x):
        """(API name, schema) of one request field: its record column when it fills one, else its map text."""
        ff = self.form_field(ref, o["program"], x["name"])
        length = ff["length"] if ff else None
        col = self.column(r, x["field"])
        if col is not None:
            s = {"$ref": f"#/components/schemas/{self.record_name(r)}/properties/{col['name']}",
                 "x-request-field": x["name"]}
            if length:
                s["x-map-length"] = length
            name = col["name"]
        else:
            s = {**text_schema(length, bool(ff) and ff["type"] == "numeric"), "x-request-field": x["name"]}
            if x["field"]:
                s["x-field"] = x["field"]
            name = x["name"]
        if self.is_password(o, x):
            s.update({"format": "password", "writeOnly": True})
        return name, s

    def filter_of(self, ref, request):
        """{form, list, field} of the list filter (screens.json lists[].filters) the request field of the list
        operation `ref` fills, or None."""
        for f in self.S["forms"]:
            if not any(e["operation"] == ref for e in f["entries"]):
                continue
            for lst in f["lists"]:
                for x in lst.get("filters") or []:
                    if x["query"] == request:
                        return {"form": f["name"], "list": lst["name"], "field": x["field"]}
        return None

    def key_field(self, r, o):
        """The request field that carries the resource's key, or None."""
        return next((x for x in o["request"] if r["key"] and x["field"] == r["key"]), None)

    def key_parameter(self, r):
        col = self.column(r, r["key"])
        schema = ({"$ref": f"#/components/schemas/{self.record_name(r)}/properties/{col['name']}"} if col
                  else self.field_schema(r["key"]))
        return {"name": "key", "in": "path", "required": True, "schema": schema,
                "description": f"the record's key ({r['key']})"}

    def response_schema(self, ref, r, o, sign_on):
        res = o["conversation"]["result"]
        props, required = {}, []
        state = self.paging_state(o) if o["kind"] == "list" else set()
        for x in res["fields"]:
            if x["map_field"] in state:
                continue
            mf = self.map_field(o["program"], x["map_field"])
            col = self.shown_column(r, o, x["map_field"])
            if col is not None and col["type"].get("sql") == "bytes":      # a bytes value is base64 both ways
                props[x["to"]] = {"type": "string", "contentEncoding": "base64",
                                  **({"x-max-bytes": col["type"]["length"]} if col["type"].get("length") else {})}
            else:
                props[x["to"]] = text_schema(mf.get("length") if mf else None,
                                             "NUM" in ((mf or {}).get("attrb") or []))
        if res["message"] and not sign_on:
            props["message"] = {"type": ["string", "null"], "description": f"the program's message "
                                f"({res['message']}); null when it sends none"}
        if res.get("info_message") and not sign_on:
            props["info_message"] = {"type": ["string", "null"], "description": f"the program's information line "
                                     f"({res['info_message']}); null when it shows none"}
        if o["kind"] == "list" and res.get("rows"):
            form = next((f for f in self.S["forms"] for lst in f["lists"] if lst["name"] == res["rows"]["list"]
                         and any(e["operation"] == ref for e in f["entries"])), None)
            lst = next(x for x in form["lists"] if x["name"] == res["rows"]["list"]) if form else {"columns": []}
            cols = {c["name"]: c for c in lst["columns"]}
            row = {c["to"]: (text_schema(cols[c["column"]]["length"], cols[c["column"]]["type"] == "numeric")
                             if c["column"] in cols else text_schema(None)) for c in res["rows"]["columns"]}
            items = {"type": "object", "properties": row, "required": list(row), "additionalProperties": False}
            size = (o.get("paging") or {}).get("page_size") or lst.get("rows")
            props["rows"] = {"type": "array", "items": items, **({"maxItems": size} if size else {})}
        if o["kind"] == "list":
            paging = o.get("paging") or {}
            props["next_cursor"] = {"type": ["string", "null"],
                                    "description": "the cursor of the next page; null at the end of the store"
                                                   + (" (when the program's end-of-list flag says so: x-paging "
                                                      "end_when)" if paging.get("end_when") else "")}
            if paging.get("previous_from") or paging.get("previous_exchange"):
                props["previous_cursor"] = {"type": ["string", "null"],
                                            "description": "the cursor of the previous page; null at the start"}
        if o["kind"] == "read" and o.get("version"):
            props["version"] = {"type": "string", "description": "the signed version token the update sends back"}
        if sign_on:
            props["token"] = {"type": "string", "description": "the JWT every other call sends"}
        if o.get("job"):
            props["job_id"] = {"type": ["string", "null"],
                               "description": f"the id of the {o['job']} job the program submitted in this call "
                                              f"(GET /{r['name']}/{{id}}); null when it submitted none"}
        nxt = res["next"]
        if isinstance(nxt, list):
            forms = [self.form_of.get(x["unit"]) for x in nxt]
            enum = list(dict.fromkeys(f for f in forms if f))
            nullable = None in forms
            props["next"] = {"type": ["string", "null"] if nullable else "string",
                             "enum": enum + ([None] if nullable else []),
                             "description": "the form the program transferred to (by the conditions of "
                                            "x-next-when)"}
        required = list(props)
        return {"type": "object", "properties": props, "required": required, "additionalProperties": False}

    # -- the document
    def generate(self):
        D = self.docs["decisions.json"]
        h = (D.get("approved_hash") or {}).get("resources.json") or ""
        api = {"openapi": "3.1.0",
               "info": {"title": f"{application_name(self.docs)} API",
                        "x-model": self.R["model"]["index_id"],
                        "version": f"0.1+{h[:12]}" if h else "0.1",
                        "description": "Generated by design-web-app from the approved design documents: each "
                                       "operation runs a screen program's conversation."},
               "paths": {},
               "components": {"schemas": {"Error": ERROR}, "parameters": {}, "responses": {}}}
        comp = api["components"]
        comp["responses"]["Error"] = {"description": "a refusal", "content": {"application/json": {
            "schema": {"$ref": "#/components/schemas/Error"}}}}
        if self.login:
            comp["securitySchemes"] = {"bearer": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}}
            api["security"] = [{"bearer": []}]
        else:
            comp["parameters"]["session_id"] = {
                "name": "X-Session-Id", "in": "header", "required": True, "schema": {"type": "string"},
                "description": "a random id the client makes per browser tab: it stands for the terminal id"}
        if any(o["kind"] == "list" for r in self.R["resources"] for o in r["operations"]):
            comp["parameters"]["cursor"] = {
                "name": "cursor", "in": "query", "required": False, "schema": {"type": "string"},
                "description": "opaque: absent for the first page, else the next_cursor or previous_cursor of the "
                               "page shown (it carries the direction)"}
        for name, e in self.tables.items():
            props = {}
            for c in e["columns"]:
                s = {**sql_schema(c["type"], (self.ex.fields.get(c["field"]) or {}).get("type")),
                     "x-field": c["field"]}
                if c.get("role") == "password_hash":
                    s["writeOnly"] = True
                props[c["name"]] = s
            comp["schemas"][f"{name}_record"] = {"type": "object", "title": f"{e['record']} stored in {e['store']}",
                                                 "properties": props, "x-primary-key": e["primary_key"]}
        for r in self.R["resources"]:
            for o in r["operations"]:
                ref = f"{r['name']}.{o['name']}"
                path, method, keyed = self.route(r, o)
                if method in api["paths"].get(path, {}):     # two operations on one route: each by its name
                    path = f"{path}/{o['name']}" if keyed is None and path.count("/") == 1 else \
                        f"/{r['name']}/{o['name']}" if keyed is None else f"/{r['name']}/{{key}}/{o['name']}"
                self.routes[ref] = (path, method)
                api["paths"].setdefault(path, {})[method] = self.operation(ref, r, o, keyed, method)
        for r in self.R["resources"]:
            if any(o.get("job") for o in r["operations"]):
                self.job_routes(api, r)
        if not comp["parameters"]:
            del comp["parameters"]
        return api

    def job_routes(self, api, r):
        """D5: the jobs submitted through the resource's queue: `GET /<resource>` (the caller's submissions; every
        one without a login), `GET /<resource>/{id}` (status, steps and condition codes, the JCL error) and
        `GET /<resource>/{id}/output/{dd}` (a SYSOUT or output data set, as bytes). A job is its submitter's: another
        user's id is 404."""
        names = [o["job"] for o in r["operations"] if o.get("job")]
        refs = [f"{r['name']}.{o['name']}" for o in r["operations"] if o.get("job")]
        jobs = {j["name"]: j for j in self.R.get("jobs") or []}
        comp = api["components"]["schemas"]
        comp["Job"] = {
            "type": "object", "required": ["id", "job", "status", "submitted", "steps", "error", "outputs"],
            "description": "a submitted job (D5): `held` waits for the batch window, `running`, `ended` (each step "
                           "with its condition code), `jcl_error` (the statement and the reason the job runner "
                           "refused it)",
            "properties": {
                "id": {"type": "string", "description": "opaque"},
                "job": {"type": "string", "enum": sorted(set(names))},
                "status": {"type": "string", "enum": JOB_STATUS},
                "submitted": {"type": "string", "format": "date-time"},
                "steps": {"type": "array", "items": {
                    "type": "object", "required": ["name", "condition_code"],
                    "properties": {"name": {"type": "string"},
                                   "condition_code": {"type": ["string", "null"], "pattern": "^[0-9]{1,4}$",
                                                      "description": "the step's condition code as decimal text "
                                                                     "(values are strings, R40); null until the "
                                                                     "step has run"}},
                    "additionalProperties": False}},
                "error": {"type": ["object", "null"], "required": ["statement", "reason"],
                          "properties": {"statement": {"type": "string"}, "reason": {"type": "string"}},
                          "additionalProperties": False},
                "outputs": {"type": "array", "description": "what GET .../output/{dd} downloads: each step's "
                                                            "SYSOUT and output data sets",
                            "items": {"type": "object", "required": ["dd", "step"],
                                      "properties": {"dd": {"type": "string"}, "step": {"type": "string"}},
                                      "additionalProperties": False}}},
            "additionalProperties": False}
        err = {"$ref": "#/components/responses/Error"}
        common = {"tags": [r["name"]], "x-jobs": {n: {"queue": jobs[n]["queue"],
                                                      "steps": [st["name"] for st in jobs[n]["steps"]]}
                                                  for n in names if n in jobs}}
        if self.login and self.A.get("access"):
            common["x-roles"] = [a["role"] for a in self.A["access"] if set(refs) & set(a["operations"])]
        session = [] if self.login else [{"$ref": "#/components/parameters/session_id"}]
        errors = {"400": dict(err), **({"401": dict(err), "403": dict(err)} if self.login else {}),
                  "500": dict(err), "default": dict(err)}
        missing = {"404": {"description": "no job of the caller has that id (`code` not_found)",
                           "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}}
        ident = {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}
        base = f"/{r['name']}"
        api["paths"].setdefault(base, {})["get"] = {
            **common, "operationId": f"{r['name']}_submitted", "summary": f"List the submitted {words(r['name'])}",
            "description": "the caller's submissions, newest first" if self.login else "every submission, newest "
                           "first (no login: no owner)",
            **({"parameters": session} if session else {}),
            "responses": {"200": {"description": "the submissions", "content": {"application/json": {"schema": {
                "type": "object", "required": ["jobs"], "additionalProperties": False,
                "properties": {"jobs": {"type": "array", "items": {"$ref": "#/components/schemas/Job"}}}}}}},
                **errors}}
        api["paths"].setdefault(f"{base}/{{id}}", {})["get"] = {
            **common, "operationId": f"{r['name']}_status", "summary": f"Read one of the submitted {words(r['name'])}",
            "parameters": [ident, *session],
            "responses": {"200": {"description": "the job", "content": {"application/json": {"schema": {
                "$ref": "#/components/schemas/Job"}}}}, **missing, **errors}}
        api["paths"].setdefault(f"{base}/{{id}}/output/{{dd}}", {})["get"] = {
            **common, "operationId": f"{r['name']}_output",
            "summary": f"Download an output of one of the submitted {words(r['name'])}",
            "parameters": [ident, {"name": "dd", "in": "path", "required": True, "schema": {"type": "string"},
                                   "description": "a `dd` of the job's outputs"}, *session],
            "responses": {"200": {"description": "the SYSOUT or data set's records", "content": {
                "application/octet-stream": {"schema": {"type": "string",
                                                        "contentMediaType": "application/octet-stream"}}}},
                **missing, **errors}}

    def route(self, r, o):
        """(path, method, key request field or None) of an operation (documents.md, "openapi.yaml")."""
        ref = f"{r['name']}.{o['name']}"
        if self.login and ref == self.login["operation"]:
            return "/session", "post", None
        if o.get("job"):                 # D4 / P2: a submission is POST /<the queue's resource>/<the job's name>
            return f"/{r['name']}/{o['job']}", "post", None
        # an operation's route depends on itself only: named as its kind, the plain route; else its name added
        plain = o["name"] == o["kind"]
        key = self.key_field(r, o)
        if o["kind"] in UNKEYED:
            return (f"/{r['name']}" if plain else f"/{r['name']}/{o['name']}"), UNKEYED[o["kind"]], None
        if o["kind"] in KEYED and key is not None:
            base = f"/{r['name']}/{{key}}"
            return (base if plain else f"{base}/{o['name']}"), KEYED[o["kind"]], key
        if key is not None:
            return f"/{r['name']}/{{key}}/{o['name']}", "post", key
        return f"/{r['name']}/{o['name']}", "post", None

    def operation(self, ref, r, o, keyed, method):
        res = o["conversation"]["result"]
        sign_on = bool(self.login) and ref == self.login["operation"]
        forms = [f["name"] for f in self.S["forms"] if any(e["operation"] == ref for e in f["entries"])]
        op = {"operationId": f"{r['name']}_{o['name']}", "tags": [r["name"]],
              "summary": summary(r, o, sign_on),
              "x-kind": o["kind"], "x-operation": ref, "x-program": o["program"], "x-forms": forms}
        if o.get("key_from"):
            op["x-key-from"] = o["key_from"]       # a create: `allocated` when the program gives the new key
        if o.get("job"):
            op["x-job"] = o["job"]
        params = []
        if keyed is not None:
            params.append({**self.key_parameter(r), "x-request-field": keyed["name"]})
        if not self.login:
            params.append({"$ref": "#/components/parameters/session_id"})
        if o["kind"] == "list":
            params.append({"$ref": "#/components/parameters/cursor"})
        others = [x for x in o["request"] if keyed is None or x is not keyed]
        props = {}
        if method in ("get", "delete"):
            # a read or delete takes the key in the path; a list's (or a read's) other inputs its exchanges use
            used = used_request_fields(o) if method == "delete" or o["kind"] == "read" else None
            for x in others:
                if used is not None and x["name"] not in used:
                    continue
                name, s = self.value(ref, r, o, x)
                param = {"name": name, "in": "query", "required": False, "schema": s, "x-request-field": x["name"]}
                flt = self.filter_of(ref, x["name"]) if o["kind"] == "list" else None
                if flt is not None:
                    param["description"] = ("optional filter: the program lists only the records matching it (its "
                                            "own filtering runs on the server; the form's rules check it first)")
                    param["x-filter"] = flt
                params.append(param)
        else:
            # an update's body: the request fields its exchanges take a value from (a field the program shows
            # protected while it updates comes back from the version, e.g. a key of the record it does not change)
            used = used_request_fields(o) if o["kind"] == "update" else None
            for x in others:
                if used is not None and x["name"] not in used:
                    continue
                name, s = self.value(ref, r, o, x)
                props[name] = s
        if params:
            op["parameters"] = params
        required = []
        if o.get("uses_version"):
            props["version"] = {"type": "string", "description": f"the version token {o['uses_version']} returned"}
            required.append("version")
        if props:
            body = {"type": "object", "properties": props, "additionalProperties": False}
            if required:
                body["required"] = required
            if o["kind"] in ("create", "update"):
                body["x-record"] = f"#/components/schemas/{self.record_name(r)}"
            op["requestBody"] = {"required": True, "content": {"application/json": {"schema": body}}}
        err = {"$ref": "#/components/responses/Error"}
        responses = {"200": {"description": "the program ran the conversation (its message, if any, says how)"
                             if not sign_on else "signed on: the JWT and the form the program transferred to",
                             "content": {"application/json": {"schema": self.response_schema(ref, r, o, sign_on)}}},
                     "400": dict(err)}
        if sign_on:
            op["security"] = []
            responses["401"] = {"description": "the sign-on is refused: `message` is the program's message (it "
                                               "stayed on its screen)",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}
        elif self.login:
            responses["401"] = dict(err)
            responses["403"] = dict(err)
        blocked = [n for n in self.R["not_available"] if ref in n["operations"]]
        if o.get("uses_version"):
            responses["409"] = dict(err)
        confirm = next((x for x in o["conversation"]["exchanges"] if x.get("confirms")), None)
        responses["422"] = {"description": "the runtime refused what the program asked: `code` is the refusal's kind"
                            + ("; or the program did not accept the exchange the user confirms (`code` not_confirmed, "
                               "`message` the program's message): nothing after it ran" if confirm else ""),
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}
        responses["500"] = {"description": "the program abended (`code` ABEND, `abend` the abend code) or the "
                                           "server failed (`code` internal_error)",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}
        if blocked:
            responses["501"] = dict(err)
        responses["default"] = dict(err)
        op["responses"] = responses
        if self.login and self.A.get("access") and not sign_on:
            op["x-roles"] = [a["role"] for a in self.A["access"] if ref in a["operations"]]
        op["x-messages"] = [{"id": m["id"], "text": m["text"], "condition": m["condition"], "field": m["field"]}
                            for m in self.R["messages"] if ref in m["operations"]]
        if confirm:
            m = next((m for m in self.R["messages"] if m["id"] == confirm["confirm_message"]["id"]), {})
            op["x-confirm"] = {"message": confirm["confirm_message"]["id"], "text": m.get("text"),
                               "map_field": confirm["confirm_message"]["map_field"]}
            if m.get("message_values"):
                op["x-confirm"]["message_values"] = m["message_values"]
        if o.get("stores"):
            op["x-stores"] = [{"store": x["store"], "access": x["access"]} for x in o["stores"]]
        nxt = res["next"]
        if isinstance(nxt, str):
            op["x-next"] = {"unit": nxt, "form": self.form_of.get(nxt)}
        elif isinstance(nxt, list):
            op["x-next-when"] = [{"when": x["when"], "unit": x["unit"], "form": self.form_of.get(x["unit"])}
                                 for x in nxt]
        if blocked:
            op["x-not-available"] = [{"program": n["program"], "commands": n["commands"], "reason": n["reason"]}
                                     for n in blocked]
        state = self.paging_state(o) if o["kind"] == "list" else set()
        if state:
            op["x-screen-state"] = [{"map_field": x["map_field"], "to": x["to"]} for x in res["fields"]
                                    if x["map_field"] in state]
        if o.get("paging"):
            op["x-paging"] = {"page_size": o["paging"]["page_size"], "order": o["paging"]["order"]}
            if o["paging"].get("end_when"):
                op["x-paging"]["end_when"] = {"field": o["paging"]["end_when"]["field"],
                                              "values": list(o["paging"]["end_when"]["values"])}
        return op


def words(name):
    return name.replace("_", " ")


def summary(r, o, sign_on):
    """A developer's summary: what the call does to the resource (program names stay in x- metadata)."""
    if sign_on:
        return "Sign on"
    res = words(r["name"])
    base = {"list": f"List {res}", "create": f"Create one of {res}", "read": f"Read one of {res}",
            "update": f"Update one of {res}", "delete": f"Delete one of {res}"}.get(o["kind"])
    if base is None:
        return f"{words(o['name']).capitalize()} ({res})"
    return base if o["name"] == o["kind"] else f"{base} ({words(o['name'])})"


def application_name(docs):
    """The application's name: the answer to decisions.json's application_name question (or its proposal)."""
    q = next((q for q in docs["decisions.json"]["questions"] if q["id"] == discover.APP_NAME), None)
    if q is None:
        return f"Model {docs['resources.json']['model']['index_id']}"
    a = q.get("answer")
    return a if isinstance(a, str) and a.strip() else str(q.get("proposal"))


def generate(docs, ex):
    return Api(docs, ex).generate()


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):      # every value written out in full, no YAML anchors
        return True


def dump(api):
    return yaml.dump(api, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=120, default_flow_style=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", help="the codemap model export folder")
    ap.add_argument("--design", help="the design folder holding the approved documents")
    a = ap.parse_args(argv)
    missing = [f"--{k}" for k in ("model", "design") if not getattr(a, k)]
    if missing:
        print(f"NEED_SETTINGS: {', '.join(missing)}")
        return 2
    try:
        model = validate.Model(a.model)
        ex = discover.Export(a.model)
    except (validate.ModelError, discover.InputError) as e:
        print(f"model: {e}")
        return 2
    design = Path(a.design)
    lines = validate.validate(design, model, api=False)
    if lines:
        for line in lines:
            print(line)
        return 1
    docs = {n: json.loads((design / n).read_text(encoding="utf-8")) for n in validate.DOCUMENTS}
    api = generate(docs, ex)
    approved = (docs["decisions.json"].get("approved_hash") or {}).get("openapi.yaml")
    if validate.document_hash(yaml.safe_load(dump(api))) != approved:
        print("openapi.yaml: what the approved documents give is not the approved API document (decisions.json "
              "approved_hash/openapi.yaml): approve again (approve.py), which writes it and its hash")
        return 1
    (design / "openapi.yaml").write_text(dump(api), encoding="utf-8")
    print(f"OPENAPI: {design / 'openapi.yaml'} ({len(api['paths'])} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
