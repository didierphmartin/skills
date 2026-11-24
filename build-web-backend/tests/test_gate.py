"""The generated adapter on a small fictional application with a sign-on (tests/fixtures/project/gate_app,
tests/fixtures/design/gate, written by hand in convert-to-python's and design-web-app's shapes): GTSIGN signs a user
on, or records the refused attempt in a recoverable log store (GTLOG) and shows its message on its own screen;
GTUSER shows the signed-on user (a role of two characters, a numeric limit, a note kept as bytes) and saves what is
typed, checking it itself and echoing what it received.

Each test runs the generated backend in its venv (conftest.run_api: a fresh SQLite database, the real adapter)."""
from conftest import run_api

USERS = """
import base64
seed("file:GTUSERS", "GU-ID", [{"GU-ID": "U001", "GU-PWD": "SECRET1", "GU-ROLE": "A", "GU-LIMIT": "12",
                                "GU-NOTE": "hi"}])


def sign_on(pw="SECRET1"):
    return api.post("/session", json={"gu_id": "U001", "passwd": pw})


def bearer():
    return {"Authorization": "Bearer " + sign_on().json()["token"]}
"""


def test_a_refused_sign_on_commits_the_programs_work(venv, gate, tmp_path):
    """C1 / R35: a refused sign-on ends normally on its own screen: what the program did (here: it records the
    attempt in GTLOG, a recoverable store) is committed, then the API answers 401 with the program's message."""
    got = run_api(venv, gate, tmp_path, USERS + """
r = sign_on("WRONG")
out["first"] = [r.status_code, r.json()]
out["log1"] = rows("file:GTLOG")
r = sign_on("WRONG2")
out["second"] = r.status_code
out["log2"] = rows("file:GTLOG")
""")
    assert got["first"] == [401, {"code": "sign_on_refused", "message": "Wrong user or password"}]
    assert [(r["GL-ID"], r["GL-TEXT"].strip()) for r in got["log1"]] == [("U001", "REFUSED")]
    assert got["second"] == 401
    assert [(r["GL-ID"], r["GL-TEXT"].strip()) for r in got["log2"]] == [("U001", "REFUSED AGAIN")]


def test_claims_are_read_back_trimmed_and_padded_again(venv, gate, tmp_path):
    """I3 / R37: the role field (GC-ROLE, two characters) holds "A": the JWT's claim is "A" (trailing space
    dropped), so the role check finds the role "A" names; the COMMAREA gets it padded again ("A ")."""
    got = run_api(venv, gate, tmp_path, USERS + """
import jwt
tok = sign_on().json()["token"]
out["claims"] = {k: v for k, v in jwt.decode(tok, options={"verify_signature": False}).items()
                 if k in ("user_id", "role")}
r = api.post("/users/gt_show", headers={"Authorization": "Bearer " + tok})
out["show"] = [r.status_code, r.json()]
""")
    assert got["claims"] == {"user_id": "U001", "role": "A"}
    assert got["show"] == [200, {"gt_limit": "0012", "gt_note": base64("hi"), "gt_role": "A", "message": "Hello U001"}]


def base64(text: str) -> str:
    import base64 as b
    return b.b64encode(text.encode("latin-1")).decode("ascii")


def test_a_state_from_never_overwrites_a_claim(venv, gate, tmp_path):
    """I4 / R38: the claims are put in the COMMAREA after the exchange's state_from: a design whose state_from
    targets a claim's COMMAREA field (validate.py refuses one) still cannot change who the user is."""
    got = run_api(venv, gate, tmp_path, USERS + """
import os, json as j, shutil, pathlib
from adapter.design import Design, DESIGN
from adapter.screen_io import ScreenIO
d = pathlib.Path(os.environ["TMP_DESIGN"])
shutil.copytree(DESIGN, d)
r = j.loads((d / "resources.json").read_text())
show = next(o for o in r["resources"][0]["operations"] if o["name"] == "gt_show")
show["conversation"]["exchanges"][0]["state_from"] = [{"field": "cpy:GTCOMM#GC-ROLE", "from": "literal:ZZ"},
                                                      {"field": "cpy:GTCOMM#GC-USER", "from": "literal:U999"}]
(d / "resources.json").write_text(j.dumps(r))
api.app.state.adapter = ScreenIO(Design(d))
r = api.post("/users/gt_show", headers=bearer())
out["show"] = [r.status_code, r.json()["gt_role"], r.json()["message"]]
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    assert got["show"] == [200, "A", "Hello U001"]


def test_values_are_strings_the_program_checks(venv, gate, tmp_path):
    """I6 / R40: every value is a string on the wire and nothing is converted: "0012" reaches the program as typed
    (its message echoes it) and comes back with its leading zeros; "" and "abc" reach the program, whose own
    messages answer; a JSON number is not the operation's shape (400)."""
    got = run_api(venv, gate, tmp_path, USERS + """
h = bearer()
for typed in ("0012", "", "abc"):
    r = api.post("/users/gt_save", headers=h, json={"gu_limit": typed})
    out[typed or "empty"] = [r.status_code, r.json()]
out["shown"] = api.post("/users/gt_show", headers=h).json()["gt_limit"]
r = api.post("/users/gt_save", headers=h, json={"gu_limit": 12})
out["number"] = [r.status_code, r.json()["code"]]
""")
    assert got["0012"] == [200, {"message": "Saved limit 0012"}]
    assert got["empty"] == [200, {"message": "Limit is required"}]
    assert got["abc"] == [200, {"message": "Limit abc is not numeric"}]
    assert got["shown"] == "0012"
    assert got["number"] == [400, "invalid_request"]


def test_a_bytes_field_round_trips_as_base64(venv, gate, tmp_path):
    """R40: GU-NOTE is stored as bytes: the request's base64 is decoded into the bytes the program receives, the
    response's value is the base64 of the bytes it shows; text that is not base64 is 400."""
    got = run_api(venv, gate, tmp_path, USERS + """
h = bearer()
sent = base64.b64encode(b"\\x01A\\xffB").decode("ascii")
r = api.post("/users/gt_save", headers=h, json={"gu_limit": "7", "gu_note": sent})
out["save"] = [r.status_code, r.json()]
out["back"] = [api.post("/users/gt_show", headers=h).json()["gt_note"], sent]
out["stored"] = rows("file:GTUSERS")[0]["GU-NOTE"]
r = api.post("/users/gt_save", headers=h, json={"gu_limit": "7", "gu_note": "not base64!"})
out["bad"] = [r.status_code, r.json()]
""")
    assert got["save"] == [200, {"message": "Saved limit 7"}]
    assert got["back"][0] == got["back"][1]
    assert got["stored"].startswith("\x01A\xffB")
    assert got["bad"][0] == 400 and got["bad"][1]["fields"] == {"gu_note": "not base64 (a bytes field)"}


def test_terminal_ids_are_unique_among_live_sessions(venv, gate, tmp_path):
    """I5 / R39: a session's terminal id is 4 characters allocated when it starts, never one a live session
    holds (a clash is drawn again), freed when the session is evicted."""
    got = run_api(venv, gate, tmp_path, """
from adapter.work import Sessions
draws = iter(["AAAA", "AAAA", "BBBB", "AAAA"])
t = [0.0]
s = Sessions(None, {}, idle_seconds=10, limit=100, clock=lambda: t[0], new_termid=lambda: next(draws))
with s.use("one") as a, s.use("two") as b:
    out["two"] = [a["termid"], b["termid"]]
t[0] = 100.0
with s.use("three") as c:            # one and two are evicted (idle): AAAA is free again
    out["three"] = [c["termid"], len(s)]
from adapter.work import random_termid
ids = {random_termid() for _ in range(50)}
out["random"] = all(len(x) == 4 and set(x) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for x in ids)
real = Sessions(None, {}, limit=5000)
held = set()
for n in range(2000):
    with real.use(f"s{n}") as st:
        held.add(st["termid"])
out["unique"] = len(held)
""")
    assert got["two"] == ["AAAA", "BBBB"]
    assert got["three"] == ["AAAA", 1]
    assert got["random"] is True
    assert got["unique"] == 2000


def test_an_update_verifies_a_given_password_as_the_sign_on_compares_it(venv, gate, tmp_path):
    """Minor 2: on an update of the login's user store that gives a password, the password is verified as the
    sign-on program compares it (auth.json compare_as: here, a design whose sign-on upper-cases)."""
    got = run_api(venv, gate, tmp_path, USERS + """
import os, json as j, shutil, pathlib
from adapter.design import Design, DESIGN
from adapter import screen_io
d = pathlib.Path(os.environ["TMP_DESIGN"])
shutil.copytree(DESIGN, d)
a = j.loads((d / "auth.json").read_text())
a["login"]["compare_as"]["transform"] = "upper"
(d / "auth.json").write_text(j.dumps(a))
r = j.loads((d / "resources.json").read_text())
save = next(o for o in r["resources"][0]["operations"] if o["name"] == "gt_save")
save["kind"] = "update"
save["request"].append({"name": "pw", "field": "cpy:GTUSER#GU-PWD"})
(d / "resources.json").write_text(j.dumps(r))
seen = []
real = screen_io.SignOn
def spy(store, typed):
    seen.append(typed)
    return real(store, typed)
screen_io.SignOn = spy
io = screen_io.ScreenIO(Design(d))
io.run(adapter.Call(operation="users.gt_save", request={"gt_limit": "1", "pw": "secret1"},
                    claims={"user_id": "U001", "role": "A"}, session_id="s1", cursor=None, version=None))
out["seen"] = seen
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    assert got["seen"] == ["SECRET1"]


def test_a_write_rolls_back_on_sqlite(venv, gate, tmp_path):
    """Found with C1: pysqlite opened no transaction before a WRITE's SAVEPOINT, whose RELEASE then committed the
    write at once. data/schema.engine() begins the transaction itself: a rolled-back WRITE leaves nothing."""
    got = run_api(venv, gate, tmp_path, """
with _Session(_schema.engine()) as s:
    st, rec = _Store(s, _ents["file:GTLOG"]), _h.RECORDS["file:GTLOG"]
    row = {"GL-ID": "U009", "GL-TEXT": "X"}
    out["write"] = st.write(rec.key(row, "GL-ID"), rec.to_bytes(row)).resp.name
    s.rollback()
out["rows"] = rows("file:GTLOG")
""")
    assert got == {"write": "NORMAL", "rows": []}
