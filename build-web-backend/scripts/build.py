#!/usr/bin/env python3
"""The backend of a web application from its approved design documents (Python: FastAPI).

    build.py [--lang python] --design <dir> --project <converted package dir> --out <dir>

Reads design-web-app's approved documents (`<design>/{resources,entities,screens,auth}.json`, `decisions.json`,
`openapi.yaml`), refuses them unless `decisions.json` is approved and every document's hash is the approved one,
and writes the backend project into `--out`: `app/` (FastAPI app, settings, JWT, error model, the adapter protocol,
one router per resource following openapi.yaml's paths), `design/` (the documents it was built from), the converted
package (copied, so the project runs on its own) and `requirements.txt` (pinned).

Exit 0 `BUILT: <out> (<n> resources, <n> routes, login <program or none>)` · 1 the documents are refused (one `path:
problem` line each, nothing written) · 2 unreadable or missing input (`NEED_SETTINGS: ...`, `design: ...`,
`project: ...`, `out: ...`, `lang: ...`).

What the generated project does: references/backend.md.
"""
import argparse
import hashlib
import json
import pprint
import re
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

SKILL = Path(__file__).resolve().parents[1]
TEMPLATES = SKILL / "templates"
DOCS = ["resources.json", "entities.json", "screens.json", "auth.json"]
MARKER = ".build-web-backend.json"
METHODS = ("get", "post", "put", "delete", "patch")
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class Refused(Exception):
    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


class InputError(Exception):
    pass


# ---------------------------------------------------------------- canonical form (design-web-app documents.md)

def _normal(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _normal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normal(v) for v in value]
    return value


def canonical_json(doc):
    """The bytes a document's approval hash is taken over: keys sorted by code point, no whitespace, UTF-8 with
    only `"`, `\\` and control characters escaped, integral numbers as integers (documents.md, "Canonical JSON")."""
    return json.dumps(_normal(doc), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def document_hash(doc):
    return hashlib.sha256(canonical_json(doc)).hexdigest()


# ---------------------------------------------------------------- reading and checking the design

def read_design(folder):
    """The documents, decisions and API document of `folder`; InputError when one cannot be read."""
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
    """Problems that refuse the documents: not approved, or a hash that is not the approved one."""
    D = docs["decisions.json"]
    if D.get("approved") is not True:
        return ["decisions.json/approved: false: the documents are not approved (a person approves them in "
                "decisions.json, then design-web-app's approve.py writes them)"]
    hashes = D.get("approved_hash")
    if not isinstance(hashes, dict):
        return ["decisions.json/approved_hash: missing (run design-web-app's approve.py)"]
    problems = []
    for name in DOCS:
        if hashes.get(name) != document_hash(docs[name]):
            problems.append(f"{name}: does not match decisions.json approved_hash (changed since approval)")
    return problems


def _escape(segment):
    """A JSON pointer segment."""
    return segment.replace("~", "~0").replace("/", "~1")


def _ref(api, ref):
    node = api
    try:
        for part in ref.lstrip("#/").split("/"):
            node = node[part.replace("~1", "/").replace("~0", "~")]
    except (KeyError, TypeError, AttributeError):
        raise Refused([f"openapi.yaml: {ref} does not resolve"]) from None
    return node


def _json_type(api, schema):
    """string, number, integer or boolean: the JSON type of a property schema ($ref followed)."""
    while "$ref" in schema:
        schema = _ref(api, schema["$ref"])
    t = schema.get("type", "string")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    return t if t in ("string", "number", "integer", "boolean") else "string"


def operations(docs):
    """The routes of openapi.yaml, checked against resources.json and auth.json: {opRef: operation}."""
    api, R, A = docs["openapi.yaml"], docs["resources.json"], docs["auth.json"]
    problems = []
    if not isinstance(api, dict) or not isinstance(api.get("paths"), dict):
        raise Refused(["openapi.yaml: not an API document (write it again with design-web-app's openapi.py)"])
    want = f"0.1+{docs['decisions.json']['approved_hash']['resources.json'][:12]}"
    if (api.get("info") or {}).get("version") != want:
        problems.append(f"openapi.yaml/info/version: {(api.get('info') or {}).get('version')!r} is not {want!r}: "
                        "not written from the approved documents (write it again with design-web-app's openapi.py)")
    refs = {f"{r['name']}.{o['name']}": (r, o) for r in R["resources"] for o in r["operations"]}
    login = A.get("login")
    access = A.get("access") or []
    out = {}
    for path, ops in api["paths"].items():
        for method, op in ops.items():
            if method not in METHODS:
                continue
            at = f"openapi.yaml/paths/{_escape(path)}/{method}"
            ref = op.get("x-operation")
            if ref not in refs:
                problems.append(f"{at}: operation {ref!r} is not in resources.json")
                continue
            if ref in out:
                problems.append(f"{at}: {ref} has a second route")
                continue
            resource, o = refs[ref]
            params = [_ref(api, p["$ref"]) if "$ref" in p else p for p in op.get("parameters") or []]
            key = next((p for p in params if p.get("in") == "path"), None)
            query, cursor = [], False
            for p in params:
                if p.get("in") == "query" and p.get("name") == "cursor":
                    cursor = True
                elif p.get("in") == "query":
                    query.append({"name": p["name"], "request_field": p.get("x-request-field") or p["name"],
                                  "type": _json_type(api, p.get("schema") or {})})
            body, version = [], False
            schema = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}) \
                .get("schema") or {}
            for name, prop in (schema.get("properties") or {}).items():
                if name == "version" and o.get("uses_version"):
                    version = True
                    continue
                body.append({"name": name, "request_field": prop.get("x-request-field") or name,
                             "type": _json_type(api, prop)})
            sign_on = bool(login) and ref == login.get("operation")
            if login and not sign_on and op.get("security") == []:
                problems.append(f"{at}: {ref} has no security but is not the sign-on")
            # the roles come from auth.json access (approved, hashed); openapi.yaml's x-roles must say the same
            roles = None
            if login and not sign_on and access:
                roles = [a["role"] for a in access if ref in a.get("operations") or []]
                if "x-roles" not in op:
                    problems.append(f"{at}/x-roles: missing; auth.json access offers {ref} to {roles}")
                elif op["x-roles"] != roles:
                    problems.append(f"{at}/x-roles: {op['x-roles']} is not {roles}, the roles auth.json access "
                                    f"offers {ref}")
            elif "x-roles" in op:
                problems.append(f"{at}/x-roles: {op['x-roles']}, but auth.json gives {ref} no role check")
            out[ref] = {
                "operation": ref, "resource": resource["name"], "name": o["name"], "kind": o["kind"],
                "operation_id": op.get("operationId") or ref.replace(".", "_"),
                "method": method.upper(), "path": path, "sign_on": sign_on,
                "key": (key.get("x-request-field") or key["name"]) if key else None,
                "key_param": key["name"] if key else None,
                "query": query, "cursor": cursor, "body": body,
                "version": version,
                "roles": roles,
            }
    for ref in refs:
        if ref not in out:
            problems.append(f"openapi.yaml: no route for {ref} (write it again with design-web-app's openapi.py)")
    if problems:
        raise Refused(problems)
    return out


def auth_settings(docs):
    """What app/auth.py needs from auth.json: the claims, the session claim, the role claim and role names."""
    A = docs["auth.json"]
    login = A.get("login")
    if not login:
        return {"LOGIN": False, "CLAIMS": [], "SESSION_CLAIM": None, "ROLE_CLAIM": None, "ROLES": {}}
    claims = [c["name"] for c in A.get("claims") or []]
    session = (A.get("session") or {}).get("claim")
    if not session:
        raise Refused(["auth.json/session/claim: a login needs the session claim"])
    role_claim = None
    if login.get("role"):
        role_claim = next((c["name"] for c in A["claims"] if c.get("from") == login["role"]), None)
        if role_claim is None:
            raise Refused([f"auth.json/claims: no claim is taken from the role field {login['role']}: the role "
                           "checks would have nothing to read"])
    return {"LOGIN": True, "CLAIMS": claims, "SESSION_CLAIM": session, "ROLE_CLAIM": role_claim,
            "ROLES": {r["value"]: r["name"] for r in login.get("roles") or []}}


# ---------------------------------------------------------------- writing the project

def _route_order(op):
    """A concrete segment is matched before {key} (documents.md, "openapi.yaml")."""
    return op["path"].count("{")


def render_api(docs, ops, package):
    api = docs["openapi.yaml"]
    data = {
        "TITLE": (api.get("info") or {}).get("title") or "API",
        "VERSION": (api.get("info") or {}).get("version") or "0.1",
        "ISSUER": f"{(api.get('info') or {}).get('title') or 'API'} {(api.get('info') or {}).get('version') or ''}"
                  .strip(),
        "PACKAGE": package,
        "APPROVED_HASH": docs["decisions.json"]["approved_hash"],
        **auth_settings(docs),
        "RESOURCES": [r["name"] for r in docs["resources.json"]["resources"]
                      if any(o["resource"] == r["name"] for o in ops.values())],
        "OPERATIONS": dict(sorted(ops.items(), key=lambda kv: _route_order(kv[1]))),
    }
    lines = ['"""What the routes and the JWT need from the approved design documents (generated by build-web-backend '
             'from design/; do not edit)."""', ""]
    for k, v in data.items():
        lines.append(f"{k} = {pprint.pformat(v, width=116, sort_dicts=False)}")
        lines.append("")
    return "\n".join(lines)


def _write(dst, docs, ops, design, project):
    """Every generated file, into the empty folder `dst`; returns {resource: [opRef]}."""
    package = project.name
    py = TEMPLATES / "python"
    shutil.copytree(py / "app", dst / "app", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.tmpl"))
    shutil.copy2(py / "requirements.txt", dst / "requirements.txt")
    (dst / "app" / "api.py").write_text(render_api(docs, ops, package))
    router = (py / "app" / "routers" / "resource.py.tmpl").read_text()
    names = {}
    for ref, op in sorted(ops.items(), key=lambda kv: _route_order(kv[1])):
        names.setdefault(op["resource"], []).append(ref)
    for resource, refs in names.items():
        (dst / "app" / "routers" / f"{resource}.py").write_text(
            router.replace("{{resource}}", resource).replace("{{operations}}", repr(refs)))
    (dst / "design").mkdir()
    for name in DOCS + ["decisions.json", "openapi.yaml"]:
        shutil.copy2(design / name, dst / "design" / name)
    shutil.copytree(project, dst / package, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (dst / MARKER).write_text(json.dumps({"package": package, "approved_hash": docs["decisions.json"]
                                          ["approved_hash"]}, indent=1) + "\n")
    return names


def write_project(out, docs, ops, design, project):
    """Writes the project into a temporary folder inside `out`, then swaps it in: a failed build leaves the
    previous one as it was. Only what a build writes is replaced (a venv or other files the person adds stay)."""
    package = project.name
    prev = None
    if out.exists():
        if (out / MARKER).is_file():
            prev = json.loads((out / MARKER).read_text())
        elif any(out.iterdir()):
            raise InputError(f"out: {out} is not empty and was not written by build-web-backend")
    old_pkg = prev.get("package") if prev and isinstance(prev.get("package"), str) and IDENT.match(prev["package"]) \
        else None
    if (out / package).exists() and package != old_pkg:
        raise InputError(f"out: {out / package} exists and was not written by build-web-backend")
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".build-new-", dir=out))
    try:
        names = _write(tmp, docs, ops, design, project)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    new = ["app", "design", package, "requirements.txt", MARKER]
    trash = Path(tempfile.mkdtemp(prefix=".build-old-", dir=out))
    for rel in dict.fromkeys(new + ([old_pkg] if old_pkg else [])):
        if (out / rel).exists():
            (out / rel).rename(trash / rel)
    for rel in new:
        (tmp / rel).rename(out / rel)
    shutil.rmtree(trash, ignore_errors=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return names


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--lang", default="python")
    ap.add_argument("--design")
    ap.add_argument("--project")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    for flag in ("design", "project", "out"):
        if not getattr(a, flag):
            print(f"NEED_SETTINGS: --{flag}")
            return 2
    if a.lang != "python":
        print(f"lang: {a.lang!r}: only python is generated (the Java backend comes later from the same documents)")
        return 2
    design, project, out = Path(a.design), Path(a.project), Path(a.out)
    if not (project / "handlers.py").is_file():
        print(f"project: {project} has no handlers.py (give the converted package folder, src/<package>/)")
        return 2
    if not IDENT.match(project.name) or project.name in ("app", "design"):
        print(f"project: the package name {project.name!r} cannot be imported beside app/")
        return 2
    try:
        docs = read_design(design)
        problems = check_approval(docs)
        if problems:
            raise Refused(problems)
        ops = operations(docs)
        auth_settings(docs)
        names = write_project(out, docs, ops, design, project)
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
    login = docs["auth.json"].get("login")
    print(f"BUILT: {out} ({len(names)} resources, {len(ops)} routes, login "
          f"{login['program'] if login else 'none'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
