"""build.py: the FastAPI app, the JWT and the error model, generated from approved design documents.

The adapter that runs the converted programs is a protocol here: each test gives the app a spy and checks whether
and how it was called. CardDemo (sign-on + users) is the application with a login form, the order list the one
without.
"""
import json
import re
import runpy
import shutil
import sys
from pathlib import Path

import pytest
import yaml

import build
from conftest import DESIGNS, FIX, GATE, KEEPER, SECRET, SKILL, drive, make_package

DOCS = ["resources.json", "entities.json", "screens.json", "auth.json"]
DESIGN_WEB_APP = SKILL.parent / "design-web-app"


def copy_design(app, tmp):
    dst = tmp / "design"
    shutil.copytree(DESIGNS[app], dst)
    return dst


def approve_api(design, api):
    """Write an edited openapi.yaml and its hash into approved_hash (as if approved so: R41), so that the checks
    after the approval's see it."""
    p = design / "openapi.yaml"
    p.write_text(yaml.safe_dump(api, sort_keys=False))
    d = design / "decisions.json"
    D = json.loads(d.read_text())
    D["approved_hash"]["openapi.yaml"] = build.document_hash(yaml.safe_load(p.read_text()))
    d.write_text(json.dumps(D, indent=1))


def run_build(design, tmp, capsys):
    pkg = tmp / "src" / "conv_app"
    if not pkg.exists():
        make_package(tmp / "src", "conv_app")
    capsys.readouterr()
    code = build.main(["--design", str(design), "--project", str(pkg), "--out", str(tmp / "backend")])
    return code, capsys.readouterr().out.splitlines()


# --------------------------------------------------------------------------- approval


def test_refuses_a_document_changed_since_approval(tmp_path, capsys):
    design = copy_design("carddemo", tmp_path)
    p = design / "resources.json"
    R = json.loads(p.read_text())
    R["messages"][0]["text"] = R["messages"][0]["text"] + "!"
    p.write_text(json.dumps(R, indent=1))
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1
    assert "resources.json: does not match decisions.json approved_hash (changed since approval)" in out
    assert not (tmp_path / "backend").exists()


def test_refuses_documents_not_approved(tmp_path, capsys):
    design = copy_design("orders-list", tmp_path)
    p = design / "decisions.json"
    D = json.loads(p.read_text())
    D["approved"] = False
    p.write_text(json.dumps(D))
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and out[0].startswith("decisions.json/approved: false: the documents are not approved")
    D["approved"], D["approved_hash"] = True, None
    p.write_text(json.dumps(D))
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and out[0].startswith("decisions.json/approved_hash: missing")
    assert not (tmp_path / "backend").exists()


def test_a_reformatted_document_is_still_approved(tmp_path, capsys):
    """The hash is over the canonical JSON: indentation and key order do not change it."""
    design = copy_design("orders-list", tmp_path)
    p = design / "entities.json"
    E = json.loads(p.read_text())
    p.write_text(json.dumps(dict(reversed(list(E.items()))), indent=4))
    code, out = run_build(design, tmp_path, capsys)
    assert code == 0, out


def test_refuses_a_changed_openapi(tmp_path, capsys):
    """R41: openapi.yaml is part of the approval: one changed since, or approved before it joined, is refused."""
    design = copy_design("carddemo", tmp_path)
    p = design / "openapi.yaml"
    p.write_text(p.read_text().replace("CardDemo API", "Another API", 1))
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and out == ["openapi.yaml: does not match decisions.json approved_hash (changed since approval)"]
    d = design / "decisions.json"
    D = json.loads(d.read_text())
    del D["approved_hash"]["openapi.yaml"]
    d.write_text(json.dumps(D))
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and out[0].startswith("decisions.json/approved_hash: no hash of openapi.yaml")
    assert not (tmp_path / "backend").exists()


def test_refuses_an_api_document_not_written_from_the_approved_documents(tmp_path, capsys):
    design = copy_design("carddemo", tmp_path)
    p = design / "openapi.yaml"
    api = yaml.safe_load(p.read_text())
    del api["paths"]["/users/{key}"]["delete"]
    approve_api(design, api)
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and "openapi.yaml: no route for users.delete (write it again with design-web-app's openapi.py)" \
        in out
    api["info"]["version"] = "0.1+000000000000"
    approve_api(design, api)
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and any(line.startswith("openapi.yaml/info/version: ") for line in out)


def test_missing_inputs_are_named(tmp_path, capsys):
    capsys.readouterr()
    assert build.main(["--design", str(DESIGNS["carddemo"])]) == 2
    assert "NEED_SETTINGS: --project" in capsys.readouterr().out
    design = copy_design("carddemo", tmp_path)
    (design / "auth.json").unlink()
    code, out = run_build(design, tmp_path, capsys)
    assert code == 2 and any(line.startswith("design: ") and "auth.json" in line for line in out)
    code = build.main(["--design", str(DESIGNS["carddemo"]), "--project", str(tmp_path / "nope"),
                       "--out", str(tmp_path / "o")])
    assert code == 2 and "project: " in capsys.readouterr().out
    other = tmp_path / "busy"
    other.mkdir()
    (other / "notes.txt").write_text("mine")
    pkg = make_package(tmp_path / "p", "conv")
    assert build.main(["--design", str(DESIGNS["carddemo"]), "--project", str(pkg), "--out", str(other)]) == 2
    assert "out: " in capsys.readouterr().out and (other / "notes.txt").read_text() == "mine"
    assert build.main(["--lang", "java", "--design", str(DESIGNS["carddemo"]), "--project", str(pkg),
                       "--out", str(tmp_path / "j")]) == 2


def test_canonical_json_is_the_documented_form():
    doc = {"b": [1.0, 2.5, True, None], "a": "é\n\"\\\x01", "c": {"z": 1, "y": -0.5}}
    assert build.canonical_json(doc) == ('{"a":"é\\n\\"\\\\\\u0001","b":[1,2.5,true,null],'
                                         '"c":{"y":-0.5,"z":1}}').encode("utf-8")


@pytest.mark.skipif(not DESIGN_WEB_APP.is_dir(), reason="design-web-app is not beside this skill")
def test_hash_agrees_with_design_web_app():
    sys.path.insert(0, str(DESIGN_WEB_APP / "scripts"))
    try:
        import validate
    finally:
        sys.path.remove(str(DESIGN_WEB_APP / "scripts"))
    docs = [json.loads((d / n).read_text()) for d in DESIGNS.values() for n in DOCS]
    docs += [{"x": [1.0, 1e20, 0.1, -3, "\x7f \U0001f600", {"é": None, "a": False}]}]
    for doc in docs:
        assert build.document_hash(doc) == validate.document_hash(doc)


@pytest.mark.skipif(not DESIGN_WEB_APP.is_dir(), reason="design-web-app is not beside this skill")
def test_fixtures_are_design_web_apps_approval(tmp_path):
    """The checked-in designs are what design-web-app's approve.py writes from its own fixtures today."""
    sys.path.insert(0, str(DESIGN_WEB_APP / "scripts"))
    try:
        import approve
        import discover
        import place
    finally:
        sys.path.remove(str(DESIGN_WEB_APP / "scripts"))
    dfx = DESIGN_WEB_APP / "tests" / "fixtures"
    for app in DESIGNS:
        design, model = tmp_path / app / "design", dfx / app / "model"
        batch = dfx / app / "batch"           # the converted batch project a submitted job's steps run, if any
        assert discover.main(["--model", str(model), "--project", str(dfx / app / "project"),
                              "--design", str(design), *(["--batch-project", str(batch)] if batch.is_dir() else [])]) == 0
        for f in sorted((dfx / "answers" / app).glob("*.json"), key=lambda f: int(f.name.split("_", 1)[0])):
            assert place.main(["--model", str(model), "--design", str(design), "-i", str(f)]) == 0
        answers = json.loads((dfx / "decisions" / f"{app}.json").read_text())["answers"]
        D = json.loads((design / "decisions.json").read_text())
        for q in D["questions"]:
            q["answer"] = answers.get(q["id"], q["answer"])
        D["approved"] = True
        (design / "decisions.json").write_text(json.dumps(D, indent=1))
        assert approve.main(["--model", str(model), "--design", str(design)]) == 0
        for n in DOCS + ["decisions.json", "openapi.yaml"]:
            assert (design / n).read_text() == (DESIGNS[app] / n).read_text(), f"{app}/{n}"


# --------------------------------------------------------------------------- the generated project


def test_generated_layout(built):
    b = built["carddemo"]
    for f in ["requirements.txt", "app/__init__.py", "app/main.py", "app/settings.py", "app/auth.py",
              "app/errors.py", "app/adapter.py", "app/routes.py", "app/api.py", "app/routers/__init__.py",
              "app/routers/users.py", "design/resources.json", "design/openapi.yaml", "design/decisions.json",
              "carddemo_app/handlers.py", "carddemo_app/runtime/__init__.py"]:
        assert (b / f).is_file(), f
    assert not (b / "carddemo_app" / "__pycache__").exists()
    assert sorted(p.name for p in (built["orders-list"] / "app" / "routers").glob("*.py")) == ["__init__.py",
                                                                                              "orders.py"]


def test_rebuild_replaces_the_generated_project(tmp_path, capsys):
    design = copy_design("orders-list", tmp_path)
    assert run_build(design, tmp_path, capsys)[0] == 0
    stale = tmp_path / "backend" / "app" / "routers" / "gone.py"
    stale.write_text("")
    code, out = run_build(design, tmp_path, capsys)
    assert code == 0 and not stale.exists()
    assert out[-1].startswith("BUILT: ") and "1 resources, 1 routes, login none" in out[-1]
    (tmp_path / "backend" / ".venv").mkdir()          # what the person adds is kept
    (tmp_path / "backend" / ".venv" / "mine").write_text("x")
    assert run_build(design, tmp_path, capsys)[0] == 0
    assert (tmp_path / "backend" / ".venv" / "mine").read_text() == "x"


def test_a_failed_rebuild_leaves_the_previous_build(tmp_path, capsys, monkeypatch):
    design = copy_design("orders-list", tmp_path)
    assert run_build(design, tmp_path, capsys)[0] == 0
    before = {p.relative_to(tmp_path): p.read_bytes() for p in (tmp_path / "backend").rglob("*") if p.is_file()}
    real = shutil.copytree

    def failing(src, dst, *a, **k):
        if Path(src).name == "conv_app":
            raise OSError("disk full")
        return real(src, dst, *a, **k)
    monkeypatch.setattr(build.shutil, "copytree", failing)
    code, out = run_build(design, tmp_path, capsys)
    assert code == 2 and "disk full" in out[0]
    after = {p.relative_to(tmp_path): p.read_bytes() for p in (tmp_path / "backend").rglob("*") if p.is_file()}
    assert after == before


def test_roles_come_from_the_approved_access(tmp_path, capsys):
    """x-roles in openapi.yaml must agree with auth.json access (both approved); the build uses access."""
    design = copy_design("carddemo", tmp_path)
    p = design / "openapi.yaml"
    text = p.read_text()
    api = yaml.safe_load(text)
    api["paths"]["/users"]["get"]["x-roles"] = ["admin", "user"]
    approve_api(design, api)
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and "openapi.yaml/paths/~1users/get/x-roles: ['admin', 'user'] is not ['admin'], the roles " \
        "auth.json access offers users.list" in out[0], out
    del api["paths"]["/users"]["get"]["x-roles"]
    approve_api(design, api)
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and out[0].startswith("openapi.yaml/paths/~1users/get/x-roles: missing"), out
    approve_api(design, yaml.safe_load(text))
    assert run_build(design, tmp_path, capsys)[0] == 0
    ops = runpy.run_path(str(tmp_path / "backend" / "app" / "api.py"))["OPERATIONS"]
    assert ops["users.list"]["roles"] == ["admin"] and ops["users.sign_on"]["roles"] is None


def test_role_values_are_trimmed_at_build():
    """auth.require reads the claim right-trimmed, so ROLES is keyed by the right-trimmed value."""
    auth = {"login": {"role": "role", "roles": [{"value": "A ", "name": "admin"}, {"value": "U", "name": "user"}]},
            "claims": [{"name": "role", "from": "role"}], "session": {"claim": "role"}}
    assert build.auth_settings({"auth.json": auth})["ROLES"] == {"A": "admin", "U": "user"}


def test_path_parameters_given_by_reference(tmp_path, capsys):
    design = copy_design("carddemo", tmp_path)
    p = design / "openapi.yaml"
    api = yaml.safe_load(p.read_text())
    ops = api["paths"]["/users/{key}"]
    api["components"].setdefault("parameters", {})["users_key"] = ops["get"]["parameters"][0]
    for op in ops.values():
        op["parameters"] = [{"$ref": "#/components/parameters/users_key"}]
    approve_api(design, api)
    assert run_build(design, tmp_path, capsys)[0] == 0
    o = runpy.run_path(str(tmp_path / "backend" / "app" / "api.py"))["OPERATIONS"]
    assert o["users.read"]["key"] == "usridin" and o["users.read"]["key_param"] == "key"


def test_only_the_version_token_is_required(venv, built):
    got = drive(venv, built["carddemo"], """
from app import routes
out["ops"] = [sorted(op) for op in __import__("app.api", fromlist=["x"]).OPERATIONS.values()][0]
op = {"operation_id": "x", "body": [{"name": "a", "request_field": "a", "type": "string"}], "version": True}
m = routes.body_model(op)
out["required"] = sorted(n for n, f in m.model_fields.items() if f.is_required())
""")
    assert got["required"] == ["version"] and "body_required" not in got["ops"]


def test_the_adapter_is_a_setting(venv, built, tmp_path):
    """ADAPTER=<module>:<factory> plugs an adapter in without editing the generated files."""
    b = built["orders-list"]
    (b / "plugged_adapter.py").write_text("def make():\n    class A:\n        def run(self, call):\n"
                                          "            return {'from': 'plugged'}\n    return A()\n")
    try:
        got = drive(venv, b, """
r = TestClient(main.create_app(), raise_server_exceptions=False).post("/orders/count", headers={"X-Session-Id": "t"})
out["plugged"] = [r.status_code, r.json()]
import os
os.environ["ADAPTER"] = "none"
r = TestClient(main.create_app(), raise_server_exceptions=False).post("/orders/count", headers={"X-Session-Id": "t"})
out["none"] = [r.status_code, r.json()["code"]]
for bad in ("nomodule_here:make", "plugged_adapter:nothing", "no-colon"):
    os.environ["ADAPTER"] = bad
    try:
        main.create_app()
        out[bad] = "started"
    except RuntimeError as e:
        out[bad] = str(e)
""", env={"ADAPTER": "plugged_adapter:make"})
    finally:
        (b / "plugged_adapter.py").unlink()
    assert got["plugged"] == [200, {"from": "plugged"}]
    assert got["none"] == [501, "not_available"]
    assert all(got[k].startswith("ADAPTER: ") for k in ("nomodule_here:make", "plugged_adapter:nothing", "no-colon"))


def test_routes_follow_the_api_document(venv, built):
    for app, b in built.items():
        api = yaml.safe_load((DESIGNS[app] / "openapi.yaml").read_text())
        want = sorted((path, m.upper()) for path, ops in api["paths"].items() for m in ops)
        got = drive(venv, b, "out['routes'] = [[r.path, sorted(r.methods)[0]] for r in "
                             "main.create_app(adapter=Spy()).routes if getattr(r, 'include_in_schema', False)]")
        assert sorted(map(tuple, got["routes"])) == want, app


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_bad_or_insufficient_token_never_runs_a_program(venv, built):
    """Review focus 4: an expired, tampered, foreign or missing token is 401, a role the menus do not offer the
    operation to is 403, and the adapter is never called."""
    api = yaml.safe_load((DESIGNS["carddemo"] / "openapi.yaml").read_text())
    # the secured operations the regular users' role is not offered (the admin's user pages): every token below
    # but a valid admin one is refused before a program runs
    calls = [(m.upper(), path.replace("{key}", "USER0001"), "x-roles" in op)
             for path, ops in api["paths"].items() for m, op in ops.items()
             if op.get("security") != [] and "user" not in op.get("x-roles", [])]
    assert len(calls) == 6
    got = drive(venv, built["carddemo"], f"""
import jwt
calls = {calls!r}
spy = Spy()
c = client(spy)
now = int(time.time())
good = {{"user_id": "USER0001", "role": "A", "session_id": "s1", "iat": now, "exp": now + 600, "iss": auth.ISSUER}}
KEY = settings.key("jwt")       # the JWT's own key (HKDF from JWT_SECRET): a token signed with the secret itself is refused
tokens = {{
    "missing": None,
    "garbage": "not.a.jwt",
    "expired": jwt.encode({{**good, "iat": now - 7200, "exp": now - 3600}}, KEY, algorithm="HS256"),
    "tampered": jwt.encode(good, KEY, algorithm="HS256")[:-2] + "AA",
    "raw_secret": jwt.encode(good, {SECRET!r}, algorithm="HS256"),
    "foreign": jwt.encode(good, "another-secret-0123456789abcdef0123456789", algorithm="HS256"),
    "unsigned": jwt.encode(good, None, algorithm="none"),
    "no_exp": jwt.encode({{k: v for k, v in good.items() if k != "exp"}}, KEY, algorithm="HS256"),
    "no_claim": jwt.encode({{k: v for k, v in good.items() if k != "role"}}, KEY, algorithm="HS256"),
    "no_session": jwt.encode({{k: v for k, v in good.items() if k != "session_id"}}, KEY, algorithm="HS256"),
    "no_iss": jwt.encode({{k: v for k, v in good.items() if k != "iss"}}, KEY, algorithm="HS256"),
    "other_iss": jwt.encode({{**good, "iss": "another API"}}, KEY, algorithm="HS256"),
    "regular_user": auth.issue({{"user_id": "USER0002", "role": "U"}}),
    "unknown_role": auth.issue({{"user_id": "USER0003", "role": "Z"}}),
}}
for name, tok in tokens.items():
    for method, path, roles in calls:
        h = {{}} if tok is None else {{"Authorization": "Bearer " + tok}}
        r = c.request(method, path, headers=h, json={{}} if method in ("POST", "PUT") else None)
        out[f"{{name}} {{method}} {{path}}"] = [r.status_code, r.json(), r.headers.get("www-authenticate")]
out["basic"] = c.get("/users", headers={{"Authorization": "Basic dXNlcjpwdw=="}}).status_code
out["calls"] = len(spy.calls)
""")
    assert got.pop("calls") == 0
    assert got.pop("basic") == 401
    assert len(got) == 14 * 6
    for k, (status, body, www) in got.items():
        name = k.split()[0]
        if name in ("regular_user", "unknown_role"):
            assert status == 403 and body["code"] == "forbidden", k
        else:
            assert status == 401 and body["code"] == "unauthenticated" and www == "Bearer", k
        assert set(body) <= {"code", "message", "fields"} and body["message"], k
    assert "expired" in got["expired GET /users"][1]["message"]


def test_sign_on_issues_the_jwt_that_opens_the_roles_operations(venv, built):
    got = drive(venv, built["carddemo"], """
import jwt
spy = Spy(result={"claims": {"user_id": "ADMIN001", "role": "A"}, "next": "admin_menu"})
c = client(spy)
r = c.post("/session", json={"sec_usr_id": "ADMIN001", "passwd": "PASSWORD"})
out["sign_on"] = [r.status_code, r.json()]
tok = r.json()["token"]
out["claims"] = jwt.decode(tok, options={"verify_signature": False})
out["issuer"] = auth.ISSUER
out["sign_on_call"] = [spy.calls[0].operation, spy.calls[0].request, spy.calls[0].claims, spy.calls[0].session_id]
spy.result = {"message": None, "rows": [], "next_cursor": None, "previous_cursor": None}
r = c.get("/users", params={"sec_usr_id": "USER0001", "cursor": "abc"}, headers={"Authorization": "Bearer " + tok})
out["list"] = [r.status_code, r.json()]
k = spy.calls[1]
out["list_call"] = [k.operation, k.request, k.cursor, k.claims, k.session_id, k.version]
spy.result = {"message": "User USER0001 has been deleted ..."}
r = c.delete("/users/USER0001", headers={"Authorization": "Bearer " + tok})
out["delete"] = [r.status_code, r.json(), spy.calls[2].request]
""")
    status, body = got["sign_on"]
    assert status == 200 and set(body) == {"token", "next"} and body["next"] == "admin_menu"
    claims = got["claims"]
    assert claims["user_id"] == "ADMIN001" and claims["role"] == "A"
    assert re.fullmatch(r"[A-Za-z0-9_-]{16,}", claims["session_id"])
    assert claims["exp"] - claims["iat"] == 3600
    assert got["sign_on_call"] == ["users.sign_on", {"userid": "ADMIN001", "passwd": "PASSWORD"}, {},
                                   claims["session_id"]]
    assert claims["iss"] == got["issuer"]
    assert got["list"] == [200, {"message": None, "rows": [], "next_cursor": None, "previous_cursor": None}]
    assert got["list_call"] == ["users.list", {"usridin": "USER0001"}, "abc",
                                {"user_id": "ADMIN001", "role": "A"}, claims["session_id"], None]
    assert got["delete"] == [200, {"message": "User USER0001 has been deleted ..."}, {"usridin": "USER0001"}]


def test_refused_sign_on_is_401_with_the_programs_message(venv, built):
    got = drive(venv, built["carddemo"], """
spy = Spy(raises=errors.SignOnRefused("Wrong Password. Try again ..."))
r = client(spy).post("/session", json={"sec_usr_id": "ADMIN001", "passwd": "WRONG"})
out["r"] = [r.status_code, r.json()]
""")
    assert got["r"] == [401, {"code": "sign_on_refused", "message": "Wrong Password. Try again ..."}]


def test_no_login_form_routes_are_open(venv, built):
    """No login form: no route has an authentication dependency; the per-tab session id stands for the terminal."""
    got = drive(venv, built["orders-list"], """
spy = Spy(result={})
c = client(spy)
r = c.post("/orders/count", headers={"X-Session-Id": "tab-1"})
out["open"] = [r.status_code, r.json(), spy.calls[0].session_id, spy.calls[0].claims]
r = c.post("/orders/count", headers={"X-Session-Id": "tab-2", "Authorization": "Bearer whatever"})
out["header_ignored"] = r.status_code
r = c.post("/orders/count")
out["no_session"] = [r.status_code, r.json()]
out["calls"] = len(spy.calls)
deps = []
for route in main.create_app(adapter=spy).routes:
    if hasattr(route, "dependant"):
        stack = list(route.dependant.dependencies)
        while stack:
            d = stack.pop()
            deps.append(getattr(d.call, "__qualname__", ""))
            stack += d.dependencies
out["deps"] = deps
out["login"] = auth.LOGIN
out["started_without_secret"] = True
""", env={"JWT_SECRET": ""})
    assert got["open"] == [200, {}, "tab-1", {}]
    assert got["header_ignored"] == 200
    assert got["no_session"][0] == 400 and got["no_session"][1]["code"] == "invalid_request"
    assert got["calls"] == 2
    assert got["login"] is False and not any("require" in d for d in got["deps"]), got["deps"]


def test_error_model(venv, built):
    got = drive(venv, built["carddemo"], """
class RuntimeRefusal(Exception):
    pass
class RefusedUnsupported(RuntimeRefusal, NotImplementedError):
    pass
tok = auth.issue({"user_id": "ADMIN001", "role": "A"})
h = {"Authorization": "Bearer " + tok}
cases = {
    "refusal": RefusedUnsupported("SEND MAP CURSOR(position): the map layout has no screen positions"),
    "abend": errors.ProgramAbend("ASRA"),
    "unknown": KeyError("secret detail"),
    "unicode": UnicodeEncodeError("latin-1", "\\u20ac", 0, 1, "ordinal not in range(256)"),
}
for name, exc in cases.items():
    r = client(Spy(raises=exc)).get("/users", headers=h)
    out[name] = [r.status_code, r.json()]
spy = Spy()
c = client(spy)
r = c.post("/users", headers=h, json={"sec_usr_fname": "Ren\\u00e9e", "sec_usr_lname": "\\u20ac uro"})
out["latin1"] = [r.status_code, r.json()]
r = c.post("/users", headers=h, json={"sec_usr_fname": 12})
out["type"] = [r.status_code, r.json()]
r = c.post("/users", headers=h, json={"nope": "x"})
out["extra"] = [r.status_code, r.json()]
r = c.post("/users", headers={**h, "Content-Type": "application/json"}, content=b"{not json")
out["bad_json"] = [r.status_code, r.json()]
r = c.get("/users/\\u20ac", headers=h)
out["latin1_key"] = r.status_code
r = c.get("/users", headers=h, params={"what": "x"})
out["unknown_query"] = [r.status_code, r.json()]
out["calls"] = len(spy.calls)
spy2 = Spy(result={"message": "x" * 300})
r = client(spy2).post("/users", headers=h, json={"sec_usr_fname": "A" * 80})
out["no_length_check"] = [r.status_code, spy2.calls[0].request]
""")
    err = yaml.safe_load((DESIGNS["carddemo"] / "openapi.yaml").read_text())["components"]["schemas"]["Error"]
    for k, v in got.items():
        if isinstance(v, list) and isinstance(v[-1], dict) and "code" in v[-1]:
            assert set(v[-1]) <= set(err["properties"]) and set(err["required"]) <= set(v[-1]), k
    assert got["refusal"] == [422, {"code": "RefusedUnsupported",
                                    "message": "SEND MAP CURSOR(position): the map layout has no screen positions"}]
    assert got["abend"][0] == 500 and got["abend"][1]["code"] == "ABEND" and got["abend"][1]["abend"] == "ASRA"
    assert "ASRA" in got["abend"][1]["message"]
    assert got["unknown"][0] == 500 and got["unknown"][1]["code"] == "internal_error"
    assert "secret detail" not in json.dumps(got["unknown"])
    assert got["unicode"][0] == 400 and got["unicode"][1]["code"] == "invalid_request"
    status, body = got["latin1"]
    assert status == 400 and body["code"] == "invalid_request" and set(body["fields"]) == {"sec_usr_lname"}
    assert "latin-1" in body["fields"]["sec_usr_lname"]
    assert got["type"][0] == 400 and set(got["type"][1]["fields"]) == {"sec_usr_fname"}
    assert got["extra"][0] == 400 and set(got["extra"][1]["fields"]) == {"nope"}
    assert got["bad_json"][0] == 400 and got["bad_json"][1]["code"] == "invalid_request"
    assert got["latin1_key"] == 400
    assert got["unknown_query"][0] == 400 and set(got["unknown_query"][1]["fields"]) == {"what"}
    assert got["calls"] == 0
    # the translated programs keep their own checks: the server adds no data-entry validation (length included)
    assert got["no_length_check"] == [200, {"fname": "A" * 80}]


def test_settings(venv, built):
    body = """
tok = auth.issue({"user_id": "U1", "role": "U"})
import jwt
c = jwt.decode(tok, options={"verify_signature": False})
s = settings.load()
out["r"] = [c["exp"] - c["iat"], s.DATABASE_URL, s.JWT_TTL_SECONDS]
"""
    assert drive(venv, built["carddemo"], body)["r"][0] == 3600
    got = drive(venv, built["carddemo"], body, env={"JWT_TTL_SECONDS": "120", "DATABASE_URL": "mysql+pymysql://x"})
    assert got["r"] == [120, "mysql+pymysql://x", 120]


def test_a_login_app_does_not_start_without_a_strong_secret(venv, built):
    body = """
for secret in ("", "short"):
    import os
    os.environ["JWT_SECRET"] = secret
    try:
        main.create_app(adapter=Spy())
        out[secret] = "started"
    except RuntimeError as e:
        out[secret] = str(e)
"""
    got = drive(venv, built["carddemo"], body)
    assert all(v.startswith("JWT_SECRET: ") for v in got.values()), got


# --------------------------------------------------------------------------- generic


def test_no_fixture_name_in_the_skill():
    """No program, copybook, map, map set, file or resource name of the test applications appears in the skill's
    SKILL.md, scripts, templates or references (application names live in tests and fixtures only)."""
    names = set()
    for d in [*DESIGNS.values(), KEEPER, GATE]:
        text = "\n".join((d / n).read_text() for n in DOCS)
        for mid in re.findall(r'"((?:prog|cpy|screen|file):[^"]+)"', text):
            names |= set(re.split(r"[:.#]", mid)[1:])
        R = json.loads((d / "resources.json").read_text())
        names |= {r["name"] for r in R["resources"]}
        names |= {f["name"] for f in json.loads((d / "screens.json").read_text())["forms"]}
    names |= {"CardDemo", "carddemo", "ORDERS", "orders", "keeper", "keep_app", "KPQUEUE", "KEEPAPPL", "gate_app"}
    # "transactions": CICS's own word (the model's transactions, resources.json transactions[]), also a resource here;
    # "jobs": the design's name for every queue's submissions (D4: the resource `jobs`, openapi x-jobs, jobs[])
    names = {n for n in names if len(n) > 3 and n not in ("TERMINAL", "sign_on", "transactions", "jobs")}
    files = [SKILL / "SKILL.md", *(SKILL / "scripts").rglob("*.py"), *(SKILL / "references").rglob("*.md"),
             *[f for f in (SKILL / "templates").rglob("*") if f.is_file()]]
    for f in files:
        text = f.read_text()
        for n in names:
            assert not re.search(rf"\b{re.escape(n)}\b", text, re.IGNORECASE), f"{f.relative_to(SKILL)} names {n}"


# --------------------------------------------------------------------------- the batch project (the job steps)


def batch_package(root, programs):
    """A converted batch package as convert-to-python lays one out (src/<package>/batch.py: PROGRAMS, PROFILE)."""
    pkg = root / "jobs_batch"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "batch.py").write_text(f"PROGRAMS = {programs!r}\nPROFILE: dict = {{'encoding': 'cp037', "
                                  "'collation': 'cp037'}\n")
    return pkg


def test_the_batch_project_is_copied_and_its_programs_checked(tmp_path, capsys):
    """--batch-project: the converted batch package is copied beside the online one and named in batch/config.py;
    a job step whose program it does not hold refuses the documents (exit 1, nothing written); without it a build
    still runs (a program step then ends its job jcl_error, naming the missing batch project)."""
    design = copy_design("carddemo", tmp_path)
    make_package(tmp_path / "src", "conv_app")
    want = next(s["run"].split(":", 1)[1] for s in json.loads((design / "resources.json").read_text())["jobs"][0]
                ["steps"] if s["run"].startswith("program:"))
    bad = batch_package(tmp_path / "bad", ["OTHER"])
    argv = ["--design", str(design), "--project", str(tmp_path / "src" / "conv_app"), "--out", str(tmp_path / "b")]
    capsys.readouterr()
    assert build.main(argv + ["--batch-project", str(bad)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and out[0].startswith("resources.json/jobs/") and want in out[0], out
    assert not (tmp_path / "b").exists()
    good = batch_package(tmp_path / "good", [want])
    assert build.main(argv + ["--batch-project", str(good)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1].endswith("jobs 1 (batch project jobs_batch))"), out
    assert (tmp_path / "b" / "jobs_batch" / "batch.py").is_file()
    cfg = runpy.run_path(str(tmp_path / "b" / "batch" / "config.py"))
    assert cfg["PACKAGE"] == "jobs_batch" and cfg["PROGRAMS"] == [want] and cfg["PROFILE"]["encoding"] == "cp037"
    assert build.main(argv) == 0                       # rebuilt without it: the copy goes
    assert "batch project none" in capsys.readouterr().out
    assert not (tmp_path / "b" / "jobs_batch").exists()
    assert runpy.run_path(str(tmp_path / "b" / "batch" / "config.py"))["PACKAGE"] is None


def test_the_job_routes_follow_the_design(tmp_path, capsys):
    """The x-jobs routes are served for resources.json jobs[]: their x-roles must be the roles auth.json offers the
    submissions; a route missing refuses the documents."""
    design = copy_design("carddemo", tmp_path)
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    api["paths"]["/jobs"]["get"]["x-roles"] = ["admin"]
    del api["paths"]["/jobs/{id}/output/{dd}"]
    approve_api(design, api)
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1
    assert any("three job routes" in ln for ln in out), out
    api["paths"]["/jobs/{id}/output/{dd}"] = yaml.safe_load((DESIGNS["carddemo"] / "openapi.yaml").read_text())[
        "paths"]["/jobs/{id}/output/{dd}"]
    approve_api(design, api)
    code, out = run_build(design, tmp_path, capsys)
    assert code == 1 and out == ["openapi.yaml/paths/~1jobs/get/x-roles: ['admin'] is not ['user'], the roles auth.json "
                                 "access offers the submissions (jobs.submit)"], out
