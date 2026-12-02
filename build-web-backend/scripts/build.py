#!/usr/bin/env python3
"""The backend of a web application from its approved design documents (Python: FastAPI).

    build.py [--lang python] --design <dir> --project <converted package dir> --out <dir>
             [--batch-project <converted batch package dir>]

Reads design-web-app's approved documents (`<design>/{resources,entities,screens,auth}.json`, `decisions.json`,
`openapi.yaml`), refuses them unless `decisions.json` is approved and every document's hash, openapi.yaml's
included (R41), is the approved one,
and writes the backend project into `--out`: `app/` (FastAPI app, settings, JWT, error model, the adapter protocol,
one router per resource following openapi.yaml's paths), `adapter/` (ScreenIO: each operation runs the converted
programs' conversation), `data/` (the tables of entities.json, the KeyedStore on
SQLAlchemy, the initial Alembic migration), `scripts/load.py` (the data loader), `design/` (the documents it was
built from), the converted package (copied, so the project runs on its own), `batch/` (the job runner, its data
sets and the batch window: references/batch.md) with the converted batch package (`--batch-project`, copied: the
programs the design's job steps run), `alembic.ini`, `compose.yaml` (a local MySQL 8) and `requirements.txt`
(pinned). The key order of the tables is the converted project's platform profile
(handlers.py `PROFILE` collation).

Exit 0 `BUILT: <out> (<n> resources, <n> routes, login <program or none>)` · 1 the documents are refused (one `path:
problem` line each, nothing written) · 2 unreadable or missing input (`NEED_SETTINGS: ...`, `design: ...`,
`project: ...`, `out: ...`, `lang: ...`).

What the generated project does: references/backend.md.
"""
import argparse
import ast
import hashlib
import json
import pprint
import re
import shutil
import sys
import tempfile
import types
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
    for name in DOCS + ["openapi.yaml"]:
        if name not in hashes:
            problems.append(f"decisions.json/approved_hash: no hash of {name} (approved before {name} was part of "
                            "the approval: run design-web-app's approve.py again)")
        elif hashes[name] != document_hash(docs[name]):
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


def _resolved(api, schema):
    """The property schema with its $refs followed (the outer keys kept over the referenced ones)."""
    out = dict(schema)
    while "$ref" in out:
        ref = out.pop("$ref")
        out = {**_ref(api, ref), **out}
    return out


def _wire(api, schema, at):
    """How a value goes on the wire (R40): "text", or "bytes" (base64 of its bytes: contentEncoding base64). Every
    value is a JSON string: the programs check what is typed (no server-side data-entry validation), so a number is
    its text as typed (leading zeros kept) and nothing is converted."""
    sch = _resolved(api, schema)
    t = sch.get("type", "string")
    types_ = [x for x in (t if isinstance(t, list) else [t]) if x != "null"]
    if types_ != ["string"]:
        raise Refused([f"{at}: type {t!r}: every value of the API is a string (write openapi.yaml again with "
                       "design-web-app's openapi.py)"])
    return "bytes" if sch.get("contentEncoding") == "base64" else "text"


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
            if ref is None and op.get("x-jobs"):
                continue        # the job routes (design D5) run no program: job_routes() reads them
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
                                  "wire": _wire(api, p.get("schema") or {}, f"{at}/parameters/{p['name']}")})
            body, version = [], False
            schema = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}) \
                .get("schema") or {}
            for name, prop in (schema.get("properties") or {}).items():
                if name == "version" and o.get("uses_version"):
                    version = True
                    continue
                body.append({"name": name, "request_field": prop.get("x-request-field") or name,
                             "wire": _wire(api, prop, f"{at}/requestBody/{name}")})
            ok = (((op.get("responses") or {}).get("200") or {}).get("content") or {}).get("application/json") \
                or {}
            props = (ok.get("schema") or {}).get("properties") or {}
            response = sorted(props.keys())
            response_bytes = sorted(n for n, x in props.items() if _resolved(api, x).get("contentEncoding") == "base64")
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
                "response": response,
                "response_bytes": response_bytes,
            }
    for ref in refs:
        if ref not in out:
            problems.append(f"openapi.yaml: no route for {ref} (write it again with design-web-app's openapi.py)")
    if problems:
        raise Refused(problems)
    return out


def job_routes(docs, ops):
    """The job routes of openapi.yaml (`x-jobs`, design D5), checked against resources.json jobs[] and auth.json:
    what app/jobs.py serves (None when the design has no jobs)."""
    api, R, A = docs["openapi.yaml"], docs["resources.json"], docs["auth.json"]
    jobs = sorted(j["name"] for j in R.get("jobs") or [])
    routes, problems = {}, []
    for path, items in api["paths"].items():
        for method, op in items.items():
            if method not in METHODS or not op.get("x-jobs"):
                continue
            at = f"openapi.yaml/paths/{_escape(path)}/{method}"
            params = re.findall(r"\{([^}]+)\}", path)
            kind = {0: "list", 1: "status", 2: "output"}.get(len(params))
            if method != "get" or kind is None or kind in routes:
                problems.append(f"{at}: a job route is GET /jobs, GET /jobs/{{id}} or GET /jobs/{{id}}/output/{{dd}}")
                continue
            if sorted(op["x-jobs"]) != jobs:
                problems.append(f"{at}/x-jobs: {sorted(op['x-jobs'])} is not resources.json jobs[] {jobs}")
            routes[kind] = (path, params, op, at)
    if not jobs and not routes:
        return None
    if set(routes) != {"list", "status", "output"}:
        problems.append(f"openapi.yaml: resources.json has jobs {jobs}, but not the three job routes (list, status, "
                        "output: write it again with design-web-app's openapi.py)")
        raise Refused(problems)
    login, access = A.get("login"), A.get("access") or []
    submits = [ref for ref, o in ops.items() if any(x.get("job") for r in R["resources"] if r["name"] == o["resource"]
                                                   for x in r["operations"] if x["name"] == o["name"])]
    roles = None
    if login and access:
        roles = [a["role"] for a in access if set(submits) & set(a.get("operations") or [])]
    for kind, (path, params, op, at) in routes.items():
        if roles is not None and op.get("x-roles") != roles:
            problems.append(f"{at}/x-roles: {op.get('x-roles')} is not {roles}, the roles auth.json access offers "
                            f"the submissions ({', '.join(submits) or 'none'})")
        elif roles is None and "x-roles" in op:
            problems.append(f"{at}/x-roles: {op['x-roles']}, but auth.json gives the jobs no role check")
    owner = None
    if login:
        owner = next((c["name"] for c in A.get("claims") or [] if c.get("from") == login.get("user_key")), None)
        if owner is None:
            problems.append("auth.json/claims: no claim holds the login's user id (user_key): the jobs could not be "
                            "kept per user (D5)")
    sid = routes["status"][1][0]
    out_params = routes["output"][1]
    if sid not in out_params:
        problems.append(f"openapi.yaml: the output route's parameters {out_params} do not name the job's {sid}")
    if problems:
        raise Refused(problems)
    return {"names": jobs, "roles": roles, "list": routes["list"][0], "status": routes["status"][0],
            "output": routes["output"][0], "id_param": sid,
            "dd_param": next(p for p in out_params if p != sid), "owner_claim": owner}


def _literal(path, name):
    """A module's top-level literal `name` (None when it has none)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError) as e:
        raise InputError(f"batch-project: {path}: {e}") from None
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else \
            node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None
        if isinstance(target, ast.Name) and target.id == name and node.value is not None:
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                raise InputError(f"batch-project: {path} {name} is not a literal") from None
    return None


def batch_settings(docs, batch, online_profile):
    """What batch/config.py holds: the converted batch package (its launcher batch.py: PROGRAMS, PROFILE), checked
    against the design's job steps: every `program:` step's program must be in it."""
    jobs = docs["resources.json"].get("jobs") or []
    if batch is None:
        return {"PACKAGE": None, "PROGRAMS": [], "PROFILE": online_profile}
    programs = _literal(batch / "batch.py", "PROGRAMS") or []
    profile_ = _literal(batch / "batch.py", "PROFILE") or online_profile
    problems = []
    for j in jobs:
        for st in j.get("steps") or []:
            run = st.get("run") or ""
            if run.startswith("program:") and run.split(":", 1)[1] not in programs:
                problems.append(f"resources.json/jobs/{j['name']}/steps/{st['name']}: {run.split(':', 1)[1]} is not a "
                                f"program of the batch project {batch} (PROGRAMS {programs})")
    if problems:
        raise Refused(problems)
    return {"PACKAGE": batch.name, "PROGRAMS": list(programs), "PROFILE": profile_}


def render_batch_config(settings_):
    return ('"""The converted batch project the job runner runs (generated by build-web-backend; do not edit): its\n'
            'package (None: no batch project, a program step ends its job jcl_error), its programs, and the platform\n'
            'profile the utilities compare by (its code page)."""\n\n'
            + "".join(f"{k} = {v!r}\n" for k, v in settings_.items()))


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
            "ROLES": {r["value"].rstrip(" "): r["name"] for r in login.get("roles") or []}}


# ---------------------------------------------------------------- the data layer

def _columns_module():
    """templates/python/data/columns.py: the storage rules the generated data layer follows (pure Python)."""
    path = TEMPLATES / "python" / "data" / "columns.py"
    mod = types.ModuleType("_backend_columns")
    mod.__file__ = str(path)
    sys.modules[mod.__name__] = mod          # executed from source: no __pycache__ in the skill's templates
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), mod.__dict__)
    return mod


def profile(project):
    """The converted project's platform profile (handlers.py `PROFILE`, a literal): {} when it states none."""
    try:
        tree = ast.parse((project / "handlers.py").read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError) as e:
        raise InputError(f"project: {project / 'handlers.py'}: {e}") from None
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else \
            node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None
        if isinstance(target, ast.Name) and target.id == "PROFILE" and node.value is not None:
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                raise InputError("project: handlers.py PROFILE is not a literal") from None
            return value if isinstance(value, dict) else {}
    return {}


def data_plans(docs, collation):
    """How each table is stored (data/columns.py), checked against auth.json: the password_hash column is the
    login's password field, and there is one exactly when there is a login."""
    C = _columns_module()
    try:
        plans = C.plans(docs["entities.json"], collation)
        if collation:
            C.collation_table(collation)
    except (ValueError, LookupError) as e:
        raise Refused([str(e)]) from None
    login = docs["auth.json"].get("login")
    hashed = [(p, p.password) for p in plans if p.password]
    problems = []
    if login and not hashed:
        problems.append(f"entities.json: no password_hash column, but auth.json has a login (its password "
                        f"{login.get('password')} is stored hashed)")
    if not login and hashed:
        problems.append(f"entities.json: {hashed[0][0].table}.{hashed[0][1].name} has role password_hash, but "
                        "auth.json has no login")
    if login and hashed:
        p, col = hashed[0]
        if len(hashed) > 1 or p.store != login.get("user_store") or \
                col.field != C.field_name(login.get("password") or ""):
            problems.append(f"entities.json: the password_hash column must be the field {login.get('password')} "
                            f"of the login's user store {login.get('user_store')} (found {p.table}.{col.name})")
    if problems:
        raise Refused(problems)
    return plans


def render_config(package, collation):
    return ('"""What the data layer needs from the converted project (generated by build-web-backend; do not edit):\n'
            'its package, and the collation of its platform profile (handlers.py PROFILE: the key order of the\n'
            'keyed stores; None: byte order)."""\n\n'
            f"PACKAGE = {package!r}\n"
            f"COLLATION = {collation!r}\n")


def render_migration(docs, plans):
    """The initial Alembic revision: one create_table per entity, typed by data/types.py."""
    tag = docs["decisions.json"]["approved_hash"]["entities.json"][:12]
    C = _columns_module()
    up, down = [], []
    for p in plans:
        cols = []
        for c in p.columns:
            spec = ", ".join(f"{k}={v!r}" for k, v in c._asdict().items())
            cols.append(f"        sa.Column({c.name!r}, types.sql_type(Column({spec})), "
                        f"primary_key={c.role == 'key'}, nullable={bool(c.nullable and c.role is None)}),")
        for kind, name, names in C.constraints(p):      # the same as data/schema.py constraints()
            listed = ", ".join(repr(n) for n in names)
            cols.append(f"        sa.UniqueConstraint({listed}, name={name!r})," if kind == "unique" else
                        f"        sa.Index({name!r}, {listed}),")
        up.append(f"    op.create_table(\n        {p.table!r},\n" + "\n".join(cols) + "\n    )")
        down.insert(0, f"    op.drop_table({p.table!r})")
    return (f'"""The tables of design/entities.json (approved entities.json {tag}; generated by build-web-backend; '
            'do not edit).\n\nA later design change needs a revision of its own (not generated yet)."""\n'
            "from alembic import op\nimport sqlalchemy as sa\n\nfrom data import types\n"
            "from data.columns import Column\n\n"
            f"revision = {('initial_' + tag)!r}\ndown_revision = None\nbranch_labels = None\ndepends_on = None\n\n\n"
            "def upgrade() -> None:\n" + ("\n".join(up) or "    pass") + "\n\n\n"
            "def downgrade() -> None:\n" + ("\n".join(down) or "    pass") + "\n")


# ---------------------------------------------------------------- writing the project

def _route_order(op):
    """A concrete segment is matched before {key} (documents.md, "openapi.yaml")."""
    return op["path"].count("{")


def render_api(docs, ops, package, jobs=None):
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
        "JOB_ROUTES": jobs,
    }
    lines = ['"""What the routes and the JWT need from the approved design documents (generated by build-web-backend '
             'from design/; do not edit)."""', ""]
    for k, v in data.items():
        lines.append(f"{k} = {pprint.pformat(v, width=116, sort_dicts=False)}")
        lines.append("")
    return "\n".join(lines)


GENERATED = ["app", "data", "scripts", "adapter", "batch", "design", "requirements.txt", "alembic.ini", "compose.yaml", MARKER]


def _write(dst, docs, ops, design, project, plans, collation, jobs=None, batch=None, batch_cfg=None):
    """Every generated file, into the empty folder `dst`; returns {resource: [opRef]}."""
    package = project.name
    py = TEMPLATES / "python"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.tmpl")
    for d in ("app", "data", "scripts", "adapter", "batch"):
        shutil.copytree(py / d, dst / d, ignore=ignore)
    for f in ("requirements.txt", "alembic.ini", "compose.yaml"):
        shutil.copy2(py / f, dst / f)
    (dst / "data" / "config.py").write_text(render_config(package, collation))
    (dst / "data" / "migrations" / "versions").mkdir(parents=True, exist_ok=True)
    (dst / "data" / "migrations" / "versions" / "initial.py").write_text(render_migration(docs, plans))
    (dst / "app" / "api.py").write_text(render_api(docs, ops, package, jobs))
    (dst / "batch" / "config.py").write_text(render_batch_config(batch_cfg or {"PACKAGE": None, "PROGRAMS": [],
                                                                               "PROFILE": {}}))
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
    if batch is not None:
        shutil.copytree(batch, dst / batch.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (dst / MARKER).write_text(json.dumps({"package": package, "batch_package": batch.name if batch else None,
                                          "approved_hash": docs["decisions.json"]["approved_hash"]}, indent=1) + "\n")
    return names


def write_project(out, docs, ops, design, project, plans, collation, jobs=None, batch=None, batch_cfg=None):
    """Writes the project into a temporary folder inside `out`, then swaps it in: a failed build leaves the
    previous one as it was. Only what a build writes is replaced (a venv, the runner's var/ or other files the
    person adds stay)."""
    package = project.name
    prev = None
    if out.exists():
        if (out / MARKER).is_file():
            prev = json.loads((out / MARKER).read_text())
        elif any(out.iterdir()):
            raise InputError(f"out: {out} is not empty and was not written by build-web-backend")
    old_pkg = prev.get("package") if prev and isinstance(prev.get("package"), str) and IDENT.match(prev["package"]) \
        else None
    old_batch = prev.get("batch_package") if prev and isinstance(prev.get("batch_package"), str) and \
        IDENT.match(prev["batch_package"]) else None
    if (out / package).exists() and package not in (old_pkg, old_batch):
        raise InputError(f"out: {out / package} exists and was not written by build-web-backend")
    if batch is not None and (out / batch.name).exists() and batch.name not in (old_pkg, old_batch):
        raise InputError(f"out: {out / batch.name} exists and was not written by build-web-backend")
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".build-new-", dir=out))
    try:
        names = _write(tmp, docs, ops, design, project, plans, collation, jobs, batch, batch_cfg)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    new = GENERATED + [package] + ([batch.name] if batch is not None else [])
    trash = Path(tempfile.mkdtemp(prefix=".build-old-", dir=out))
    for rel in dict.fromkeys(new + [p for p in (old_pkg, old_batch) if p]):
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
    ap.add_argument("--batch-project")
    a = ap.parse_args(argv)
    for flag in ("design", "project", "out"):
        if not getattr(a, flag):
            print(f"NEED_SETTINGS: --{flag}")
            return 2
    if page_variant(Path(a.design)):
        # Nothing to build yet for a Java design: the node passes its input on (a passthrough), it does not fail.
        print("SKIPPED: page variant (Java source) not supported yet (P4)")
        return 0
    if a.lang != "python":
        print(f"lang: {a.lang!r}: only python is generated (the Java backend comes later from the same documents)")
        return 2
    design, project, out = Path(a.design), Path(a.project), Path(a.out)
    if not (project / "handlers.py").is_file():
        print(f"project: {project} has no handlers.py (give the converted package folder, src/<package>/)")
        return 2
    if not IDENT.match(project.name) or project.name in ("app", "data", "scripts", "design", "adapter", "batch"):
        print(f"project: the package name {project.name!r} cannot be imported beside app/")
        return 2
    batch = Path(a.batch_project) if a.batch_project else None
    if batch is not None:
        if not (batch / "batch.py").is_file():
            print(f"batch-project: {batch} has no batch.py (give the converted batch package folder, src/<package>/)")
            return 2
        if not IDENT.match(batch.name) or batch.name in ("app", "data", "scripts", "design", "adapter", "batch",
                                                         project.name):
            print(f"batch-project: the package name {batch.name!r} cannot be imported beside app/ and "
                  f"{project.name}")
            return 2
    try:
        docs = read_design(design)
        problems = check_approval(docs)
        if problems:
            raise Refused(problems)
        ops = operations(docs)
        jobs = job_routes(docs, ops)
        auth_settings(docs)
        online_profile = profile(project)
        collation = online_profile.get("collation") or None
        plans = data_plans(docs, collation)
        batch_cfg = batch_settings(docs, batch, online_profile)
        names = write_project(out, docs, ops, design, project, plans, collation, jobs, batch, batch_cfg)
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
    jobs_note = f", jobs {len(jobs['names'])} (batch project {batch.name if batch else 'none'})" if jobs else ""
    print(f"BUILT: {out} ({len(names)} resources, {len(ops)} routes, login "
          f"{login['program'] if login else 'none'}{jobs_note})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
