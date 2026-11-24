#!/usr/bin/env python3
"""The API document (design/openapi.yaml, OpenAPI 3.1) of approved design documents.

    openapi.py --model <export dir> --design <dir>

approve.py writes it at approval; this command writes it again from the approved documents (they must validate and
match `approved_hash`). Exit 0 `OPENAPI: <file> (<n> paths)` · 1 the documents do not validate (their `path:
problem` lines) · 2 unreadable input (`model: ...` / `NEED_SETTINGS: ...`).

What it holds (references/documents.md, "openapi.yaml"): one POST path `/<resource>/<operation>` per operation, the
request body from the operation's `request` (and the version token of an update), the response from its `result`
(response fields, the message, the rows and the list's cursors, the version token of a read, the JWT of the
sign-on, the form opened next when the program transfers by a condition), the error model `{code, message,
fields}`, JWT bearer security unless there is no login form (then a session id header per browser tab), the roles
that may call it (`x-roles`), the program's messages with their conditions (`x-messages`) and the commands the
translation refuses on its way (`x-not-available`); a schema per stored record (`<resource>_record`).
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover  # noqa: E402
import validate  # noqa: E402

ERROR = {
    "type": "object",
    "description": "Every refusal: `code` names its kind (e.g. invalid_request, unauthenticated, forbidden, "
                   "not_available, stale_version, program_abend), `message` says it, `fields` gives a message per "
                   "request field it concerns.",
    "required": ["code", "message"],
    "properties": {
        "code": {"type": "string"},
        "message": {"type": "string"},
        "fields": {"type": "object", "additionalProperties": {"type": "string"}},
    },
    "additionalProperties": False,
}


def sql_schema(t):
    sql = t.get("sql")
    if sql in ("char", "varchar"):
        return {"type": "string", "maxLength": t.get("length") or 1}
    if sql == "text":
        return {"type": "string"}
    if sql == "bytes":
        return {"type": "string", "contentEncoding": "base64", "x-max-bytes": t.get("length") or 1}
    if sql in ("smallint", "integer", "bigint"):
        return {"type": "integer", "format": "int64" if sql == "bigint" else "int32"}
    if sql == "decimal":
        return {"type": "number", "x-precision": t.get("precision"), "x-scale": t.get("scale")}
    if sql in ("date", "time"):
        return {"type": "string", "format": sql}
    if sql == "timestamp":
        return {"type": "string", "format": "date-time"}
    return {"type": "string"}


class Api:
    def __init__(self, docs, ex):
        self.docs, self.ex = docs, ex
        self.R, self.E, self.S, self.A = (docs[n] for n in ("resources.json", "entities.json", "screens.json",
                                                            "auth.json"))
        self.login = self.A.get("login")
        self.columns = {c["field"]: c for e in self.E["entities"] for c in e["columns"]}
        self.form_of = {}
        for f in self.S["forms"]:
            for p in f["programs"]:
                self.form_of.setdefault(p, f["name"])

    # -- value schemas
    def field_schema(self, fid):
        """The schema of a record or COMMAREA field's value (its column's type when it is stored)."""
        if fid in self.columns:
            s = sql_schema(self.columns[fid]["type"])
        elif fid in self.ex.fields:
            f = self.ex.fields[fid]
            s = sql_schema(discover._sql(f.get("type") or {}, f, None))
        else:
            s = {"type": "string"}
        return {**s, "x-field": fid}

    def map_schema(self, length, kind, fid=None):
        """A value typed into or shown in a map field: the text of the field (its length; digits for numeric)."""
        s = {"type": "string", "maxLength": length}
        if kind == "numeric":
            s["x-numeric"] = True
        if fid:
            s["x-field"] = fid
        return s

    def map_field(self, program, map_field):
        for sid in sorted({s.get("screen") for s in self.ex.units[program].get("screens") or []
                           if s.get("layout") == "map" and s.get("screen")}):
            for f in (self.ex.screens.get(sid) or {}).get("fields") or []:
                if f.get("name") == map_field:
                    return f
        return None

    def form_field(self, ref, program, name):
        for f in self.S["forms"]:
            if any(e["operation"] == ref for e in f["entries"]) or program in f["programs"]:
                for x in f["fields"]:
                    if x["name"] == name and self.screen_of_program(x["screen"], program):
                        return x
        return None

    def screen_of_program(self, sid, program):
        return any(s.get("screen") == sid for s in self.ex.units[program].get("screens") or [])

    def request_schema(self, ref, o, uses):
        props, required = {}, []
        for x in o["request"]:
            ff = self.form_field(ref, o["program"], x["name"])
            if ff is not None:
                s = self.map_schema(ff["length"], ff["type"], x["field"])
            elif x["field"]:
                s = self.field_schema(x["field"])
            else:
                s = {"type": "string"}
            if self.login and (x["field"] == self.login["password"] or
                               (o["program"] == self.login["program"] and x["name"] == self.login["password_field"])):
                s = {**s, "format": "password", "writeOnly": True}
            props[x["name"]] = s
        if uses:
            props["version"] = {"type": "string", "description": f"the version token {uses} returned"}
            required.append("version")
        out = {"type": "object", "properties": props, "additionalProperties": False}
        if required:
            out["required"] = required
        return out

    def response_schema(self, ref, r, o):
        res = o["conversation"]["result"]
        props = {}
        for x in res["fields"]:
            mf = self.map_field(o["program"], x["map_field"])
            props[x["to"]] = self.map_schema(mf.get("length") or 1,
                                             "numeric" if "NUM" in (mf.get("attrb") or []) else "text") \
                if mf else {"type": "string"}
        for x in res["state_to"]:
            props[x["to"]] = self.field_schema(x["field"])
        if res["message"]:
            props["message"] = {"type": ["string", "null"], "description": f"the program's message "
                                f"({res['message']}); null when it sends none"}
        if o["kind"] == "list" and res.get("rows"):
            form = next((f for f in self.S["forms"] for lst in f["lists"] if lst["name"] == res["rows"]["list"]
                         and any(e["operation"] == ref for e in f["entries"])), None)
            lst = next(x for x in form["lists"] if x["name"] == res["rows"]["list"]) if form else {"columns": []}
            cols = {c["name"]: c for c in lst["columns"]}
            row = {c["to"]: (self.map_schema(cols[c["column"]]["length"], cols[c["column"]]["type"])
                             if c["column"] in cols else {"type": "string"}) for c in res["rows"]["columns"]}
            props["rows"] = {"type": "array", "maxItems": (o.get("paging") or {}).get("page_size") or lst.get("rows"),
                             "items": {"type": "object", "properties": row, "required": list(row),
                                       "additionalProperties": False}}
        if o["kind"] == "list":
            paging = o.get("paging") or {}
            props["next_cursor"] = {"type": ["string", "null"],
                                    "description": "the cursor of the next page; null at the end of the store"}
            if paging.get("previous_from") or paging.get("previous_exchange"):
                props["previous_cursor"] = {"type": ["string", "null"],
                                            "description": "the cursor of the previous page; null at the start"}
        if o["kind"] == "read" and o.get("version"):
            props["version"] = {"type": "string", "description": "the signed version token the update sends back"}
        if self.login and ref == self.login["operation"]:
            props["token"] = {"type": ["string", "null"],
                              "description": "the JWT every other call sends (null when the sign-on fails)"}
        nxt = res["next"]
        if isinstance(nxt, list):
            forms = [self.form_of.get(x["unit"]) for x in nxt]
            enum = list(dict.fromkeys(f for f in forms if f))
            nullable = None in forms
            props["next"] = {"type": ["string", "null"] if nullable else "string",
                             "enum": enum + ([None] if nullable else []),
                             "description": "the form the program transferred to (by the conditions of "
                                            "x-next-when)"}
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    # -- the document
    def generate(self):
        D = self.docs["decisions.json"]
        h = (D.get("approved_hash") or {}).get("resources.json") or ""
        api = {"openapi": "3.1.0",
               "info": {"title": f"Web API of the model {self.R['model']['index_id']}",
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
                               "page shown"}
        for e in self.E["entities"]:
            res = next((r for r in self.R["resources"] if r["store"] == e["store"] and r["record"] == e["record"]),
                       None)
            name = f"{res['name'] if res else e['table']}_record"
            props = {}
            for c in e["columns"]:
                s = {**sql_schema(c["type"]), "x-field": c["field"]}
                if c.get("role") == "password_hash":
                    s["writeOnly"] = True
                props[c["name"]] = s
            comp["schemas"][name] = {"type": "object", "title": f"{e['record']} stored in {e['store']}",
                                     "properties": props, "x-primary-key": e["primary_key"]}
        for r in self.R["resources"]:
            for o in r["operations"]:
                ref = f"{r['name']}.{o['name']}"
                api["paths"][f"/{r['name']}/{o['name']}"] = {"post": self.operation(ref, r, o)}
        if not comp["parameters"]:
            del comp["parameters"]
        return api

    def operation(self, ref, r, o):
        res = o["conversation"]["result"]
        forms = [f["name"] for f in self.S["forms"] if any(e["operation"] == ref for e in f["entries"])]
        op = {"operationId": f"{r['name']}_{o['name']}", "tags": [r["name"]],
              "summary": f"{o['kind']} {r['name']} ({o['program']})",
              "x-kind": o["kind"], "x-program": o["program"], "x-forms": forms}
        params = []
        if not self.login:
            params.append({"$ref": "#/components/parameters/session_id"})
        if o["kind"] == "list":
            params.append({"$ref": "#/components/parameters/cursor"})
        if params:
            op["parameters"] = params
        op["requestBody"] = {"required": True, "content": {"application/json": {
            "schema": self.request_schema(ref, o, o.get("uses_version"))}}}
        err = {"$ref": "#/components/responses/Error"}
        responses = {"200": {"description": "the program ran the conversation (its message, if any, says how)",
                             "content": {"application/json": {"schema": self.response_schema(ref, r, o)}}},
                     "400": err}
        blocked = [n for n in self.R["not_available"] if ref in n["operations"]]
        if self.login and ref == self.login["operation"]:
            op["security"] = []
        elif self.login:
            responses["401"] = err
            responses["403"] = err
        if o.get("uses_version"):
            responses["409"] = err
        if blocked:
            responses["501"] = err
        responses["default"] = err
        op["responses"] = responses
        roles = [a["role"] for a in self.A.get("access") or [] if ref in a["operations"]]
        if self.login and self.A.get("access") and not (ref == self.login["operation"]):
            op["x-roles"] = roles
        op["x-messages"] = [{"id": m["id"], "text": m["text"], "condition": m["condition"], "field": m["field"]}
                            for m in self.R["messages"] if ref in m["operations"]]
        nxt = res["next"]
        if isinstance(nxt, str):
            op["x-next"] = {"unit": nxt, "form": self.form_of.get(nxt)}
        elif isinstance(nxt, list):
            op["x-next-when"] = [{"when": x["when"], "unit": x["unit"], "form": self.form_of.get(x["unit"])}
                                 for x in nxt]
        if blocked:
            op["x-not-available"] = [{"program": n["program"], "commands": n["commands"], "reason": n["reason"]}
                                     for n in blocked]
        if o.get("paging"):
            op["x-paging"] = {"page_size": o["paging"]["page_size"], "order": o["paging"]["order"]}
        return op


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
    lines = validate.validate(design, model)
    if lines:
        for line in lines:
            print(line)
        return 1
    docs = {n: json.loads((design / n).read_text(encoding="utf-8")) for n in validate.DOCUMENTS}
    api = generate(docs, ex)
    (design / "openapi.yaml").write_text(dump(api), encoding="utf-8")
    print(f"OPENAPI: {design / 'openapi.yaml'} ({len(api['paths'])} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
