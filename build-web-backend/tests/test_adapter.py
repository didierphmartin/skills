"""The generated adapter (templates/python/adapter/) on a small fictional application (tests/fixtures/project/keep_app,
tests/fixtures/design/keeper, written by hand in convert-to-python's and design-web-app's shapes): KPACCT shows an
account and keeps what it showed in its COMMAREA (KP-KEPT, the read's version), rewrites it on PF5 only when it is
still what was shown, writes the audit store (not recoverable) and abends KPAB when the new name is ABEND; its PF6
queues the account id in TS and returns TRANSID(KP02), whose program KPSTAMP counts the queue, ASSIGNs APPLID, adds
1 to the balance and XCTLs to KPLOG, which writes the audit store or abends KPLG for the account CHAINABEND.

Each test runs the generated backend in its venv (conftest.run_api: a fresh SQLite database, the real adapter)."""
from conftest import run_api

ACCTS = """
seed("file:ACCTS", "ACCT-ID", [{"ACCT-ID": "A001", "ACCT-NAME": "ALICE", "ACCT-BAL": "7"},
                               {"ACCT-ID": "A002", "ACCT-NAME": "CHAINABEND", "ACCT-BAL": "7"}])
S = {"X-Session-Id": "tab-1"}
"""


def test_read_returns_the_programs_fields_and_a_version_token(venv, keeper, tmp_path):
    got = run_api(venv, keeper, tmp_path, ACCTS + """
r = api.get("/accounts/A001", headers=S)
out["read"] = [r.status_code, {k: v for k, v in r.json().items() if k != "version"}, "version" in r.json()]
r = api.get("/accounts/A009", headers=S)
out["missing"] = [r.status_code, r.json()["message"]]
""")
    assert got["read"] == [200, {"message": "Press PF5 to save", "name": "ALICE", "balance": "00007"}, True]
    assert got["missing"] == [200, "Account not found"]


def test_update_after_concurrent_change_gets_the_programs_message(venv, keeper, tmp_path):
    """Review Focus 3 (R11): the read's version token carries what the program kept between its show and its
    update; an update replaying it after another change gets the program's own "changed" message and changes
    nothing. A token this server did not sign is 409."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
mine = api.get("/accounts/A001", headers=S).json()["version"]
theirs = api.get("/accounts/A001", headers={"X-Session-Id": "tab-2"}).json()["version"]
r = api.put("/accounts/A001", headers={"X-Session-Id": "tab-2"}, json={"name": "BOB", "version": theirs})
out["theirs"] = [r.status_code, r.json()]
r = api.put("/accounts/A001", headers=S, json={"name": "CAROL", "version": mine})
out["mine"] = [r.status_code, r.json()]
out["rows"] = rows("file:ACCTS")
r = api.put("/accounts/A001", headers=S, json={"name": "DAVE", "version": mine[:-2] + "xx"})
out["tampered"] = [r.status_code, r.json()["code"]]
r = api.put("/accounts/A002", headers=S, json={"name": "DAVE", "version": mine})
out["other_record"] = [r.status_code, r.json()["code"]]
""")
    assert got["theirs"] == [200, {"message": "Account A001 updated"}]
    assert got["mine"] == [200, {"message": "Record changed by someone else"}]
    assert got["rows"][0]["ACCT-NAME"].strip() == "BOB"
    assert got["tampered"] == [409, "stale_version"]
    assert got["other_record"] == [409, "stale_version"]


def test_an_abend_rolls_back_recoverable_stores_and_keeps_the_others(venv, keeper, tmp_path):
    """ACCTS is recoverable, AUDIT is not (entities.json): the abend after both writes is 500 ABEND with its code;
    the account's rewrite is rolled back, the audit record stays, as CICS backs out recoverable files only."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
v = api.get("/accounts/A001", headers=S).json()["version"]
r = api.put("/accounts/A001", headers=S, json={"name": "ABEND", "version": v})
out["abend"] = [r.status_code, r.json()]
out["accts"] = rows("file:ACCTS")
out["audit"] = rows("file:AUDIT")
""")
    assert got["abend"] == [500, {"code": "ABEND", "message": "the program abended with code KPAB", "abend": "KPAB"}]
    assert got["accts"][0]["ACCT-NAME"].strip() == "ALICE"
    assert [(r["AUD-ID"], r["AUD-TEXT"].strip()) for r in got["audit"]] == [("A001", "UPDATED ABEND")]


def test_return_transid_runs_the_next_program_and_xctl_chains_in_one_task(venv, keeper, tmp_path):
    """The action's second exchange runs the program the first one's RETURN TRANSID(KP02) names (resources.json
    transactions); KPSTAMP's XCTL to KPLOG runs in the same request; the TS queue is the session's, kept across
    requests (another session has its own); APPLID comes from the settings."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
out["one"] = api.post("/accounts/A001/stamp", headers=S).json()
out["two"] = api.post("/accounts/A001/stamp", headers=S).json()
out["other_tab"] = api.post("/accounts/A001/stamp", headers={"X-Session-Id": "tab-2"}).json()
out["accts"] = rows("file:ACCTS")
out["audit"] = rows("file:AUDIT")
""", env={"APPLID": "KEEPAPPL"})
    assert got["one"] == {"message": "Stamped", "applid": "KEEPAPPL", "count": "0001"}
    assert got["two"]["count"] == "0002" and got["other_tab"]["count"] == "0001"
    assert got["accts"][0]["ACCT-BAL"] == "10"
    assert [(r["AUD-ID"], r["AUD-TEXT"].strip()) for r in got["audit"]] == [("A001", "STAMPED")]


def test_an_abend_in_an_xctl_target_rolls_back_its_task_only(venv, keeper, tmp_path):
    """R27: one CICS task is one exchange and its XCTL chain, one unit of work committed at its end. The stamp's
    first task (KPACCT's PF6: the TS write, RETURN TRANSID) is committed; the second (KPSTAMP's rewrite of the
    balance, then KPLOG, which abends) is rolled back whole: the balance is unchanged, the queued item stays."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
r = api.post("/accounts/A002/stamp", headers=S)
out["abend"] = [r.status_code, r.json().get("abend")]
out["accts"] = rows("file:ACCTS")
out["after"] = api.post("/accounts/A001/stamp", headers=S).json()["count"]
""")
    assert got["abend"] == [500, "KPLG"]
    assert got["accts"][1]["ACCT-BAL"] == "7"
    assert got["after"] == "0002"


def test_a_refusal_rolls_back_by_each_resources_recoverability(venv, keeper, tmp_path):
    """I2: a runtime refusal ends the task as an abended one: the recoverable store (ACCTS) and the recoverable TS
    queue (KPQUEUE, resources.json queues) are rolled back; the non-recoverable store (AUDIT) and TS queue (KPNOTE)
    keep the task's writes. The refusal is 422 with its kind."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
v = api.get("/accounts/A001", headers=S).json()["version"]
r = api.put("/accounts/A001", headers=S, json={"name": "REFUSE", "version": v})
out["r"] = [r.status_code, r.json()["code"]]
out["accts"] = rows("file:ACCTS")
out["audit"] = rows("file:AUDIT")
out["ts"] = {k: [x.decode("latin-1") for x in q["items"]]
             for k, q in api.app.state.adapter.sessions.get("tab-1")["ts"].snapshot().items()}
""")
    assert got["r"] == [422, "RefusedUnsupported"]
    assert got["accts"][0]["ACCT-NAME"].strip() == "ALICE"
    assert [(r["AUD-ID"], r["AUD-TEXT"].strip()) for r in got["audit"]] == [("A001", "UPDATED REFUSE")]
    assert got["ts"] == {"KPNOTE": ["A001"]}


def test_a_syncpoint_commits_where_it_stands(venv, keeper, tmp_path):
    """KPACCT's PF7 renames the account, takes a SYNCPOINT, changes the balance and abends: the rename stays (it
    was committed), the balance is rolled back."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
r = api.post("/accounts/A001/sync", headers=S)
out["r"] = [r.status_code, r.json().get("abend")]
out["accts"] = rows("file:ACCTS")
""")
    assert got["r"] == [500, "KPSY"]
    assert (got["accts"][0]["ACCT-NAME"].strip(), got["accts"][0]["ACCT-BAL"]) == ("SYNCED", "7")


def test_unstated_recoverability_is_recoverable_and_logged(venv, keeper, tmp_path):
    got = run_api(venv, keeper, tmp_path, """
import json as j, logging, shutil, pathlib
from adapter.design import Design, DESIGN
d = pathlib.Path(os.environ["TMP_DESIGN"])
shutil.copytree(DESIGN, d)
e = j.loads((d / "entities.json").read_text())
e["entities"][1]["recoverable"] = None
(d / "entities.json").write_text(j.dumps(e))
seen = []
class H(logging.Handler):
    def emit(self, rec):
        seen.append(rec.getMessage())
logging.getLogger("adapter").addHandler(H())
out["recoverable"] = Design(d).recoverable
out["log"] = seen
""".replace("import json as j", "import os, json as j"), env={"TMP_DESIGN": str(tmp_path / "design")})
    assert got["recoverable"] == {"file:ACCTS": True, "file:AUDIT": True}
    assert any("file:AUDIT" in m and "treated as recoverable" in m for m in got["log"]), got["log"]


def test_a_program_started_by_two_transactions_stops_the_start(venv, keeper, tmp_path):
    got = run_api(venv, keeper, tmp_path, """
import os, json as j, shutil, pathlib
from adapter.design import Design, DESIGN
from adapter.screen_io import ScreenIO
d = pathlib.Path(os.environ["TMP_DESIGN"])
shutil.copytree(DESIGN, d)
r = j.loads((d / "resources.json").read_text())
r["transactions"].append({"transid": "KP09", "program": "prog:KPACCT", "model_ids": ["prog:KPACCT"],
                          "evidence": ["ev:000000000001"]})
(d / "resources.json").write_text(j.dumps(r))
try:
    ScreenIO(Design(d))
    out["r"] = "started"
except RuntimeError as e:
    out["r"] = str(e)
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    assert "KP01, KP09" in got["r"] and "which one" in got["r"]


def test_sessions_are_bounded_and_a_request_without_one_gets_its_own(venv, keeper, tmp_path):
    got = run_api(venv, keeper, tmp_path, """
from adapter.work import Sessions
t = [0.0]
s = Sessions(None, {}, idle_seconds=10, limit=2, clock=lambda: t[0])
for sid in ("a", "b"):
    with s.use(sid) as st:
        st["td"]["x"] = [sid]
t[0] = 1.0
with s.use("a"):
    pass
with s.use("c"):
    pass
out["lru"] = sorted(k for k in ("a", "b", "c") if s.get(k) is not None)
t[0] = 100.0
with s.use("d"):
    pass
out["idle"] = sorted(k for k in ("a", "b", "c", "d") if s.get(k) is not None)
with s.use(None) as one, s.use(None) as two:
    out["own"] = [one is not two, len(s)]
""")
    assert got["lru"] == ["a", "c"]           # the limit evicts the least recently used
    assert got["idle"] == ["d"]               # idle longer than idle_seconds: evicted
    assert got["own"] == [True, 1]            # no session id: a state of its own, never kept


def test_session_limit_above_the_terminal_id_capacity_stops_the_start(venv, keeper, tmp_path):
    got = run_api(venv, keeper, tmp_path, """
import os
from adapter.work import Sessions
for limit in (839808, 839809):
    os.environ["SESSION_LIMIT"] = str(limit)
    try:
        main.create_app()
        out[limit] = "started"
    except RuntimeError as e:
        out[limit] = str(e)
""")
    assert got["839808"] == "started"
    assert "SESSION_LIMIT" in got["839809"] and "839809" in got["839809"] and "839808" in got["839809"], got


def test_the_session_id_is_required_without_a_login(venv, keeper, tmp_path):
    got = run_api(venv, keeper, tmp_path, ACCTS + """
r = api.get("/accounts/A001")
out["r"] = [r.status_code, r.json()["code"]]
""")
    assert got["r"] == [400, "invalid_request"]


def test_the_adapter_does_not_start_without_a_token_secret(venv, keeper, tmp_path):
    """The cursors and version tokens are signed with JWT_SECRET: no strong secret, no start (named)."""
    got = run_api(venv, keeper, tmp_path, """
import os
os.environ["JWT_SECRET"] = "short"
try:
    main.create_app()
    out["r"] = "started"
except RuntimeError as e:
    out["r"] = str(e)
""", env={"JWT_SECRET": "x" * 40})
    assert got["r"].startswith("JWT_SECRET: ")


def test_a_response_that_cannot_be_read_rolls_the_task_back(venv, keeper, tmp_path):
    """I1: the last task's response is read before its commit: when reading it fails (here: forced), the task's
    work is rolled back and the error is 500, never a 500 over committed work."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
v = api.get("/accounts/A001", headers=S).json()["version"]
from adapter.screen_io import ScreenIO
def fail(self, *a, **k):
    raise errors.ApiError("the response cannot be read")
ScreenIO.respond = fail
r = api.put("/accounts/A001", headers=S, json={"name": "BOB", "version": v})
out["r"] = [r.status_code, r.json()]
out["accts"] = rows("file:ACCTS")
""")
    assert got["r"] == [500, {"code": "internal_error", "message": "the response cannot be read"}]
    assert got["accts"][0]["ACCT-NAME"].strip() == "ALICE"


# A design variant whose stamp's later exchange (TRANSID(KP02) -> KPSTAMP) names a COMMAREA field and KPSTAMP's
# COMMAREA is given parts its storage does not hold (WS-NOPE): KPSTAMP's COMMAREA cannot be placed. `cited` keeps
# KPSTAMP among the stamp's model_ids (the programs it reaches) or drops it.
UNPLACEABLE_LATER = """
import os, json as j, shutil, pathlib
from adapter.design import Design, DESIGN
from adapter.screen_io import ScreenIO
d = pathlib.Path(os.environ["TMP_DESIGN"])
shutil.copytree(DESIGN, d)
r = j.loads((d / "resources.json").read_text())
stamp = next(o for x in r["resources"] for o in x["operations"] if o["name"] == "stamp")
stamp["conversation"]["exchanges"][1]["state_from"] = [{"field": "cpy:KPCOMM#KP-CTX", "from": "literal:2"}]
if not CITED:
    stamp["model_ids"] = [m for m in stamp["model_ids"] if m != "prog:KPSTAMP"]
r["commareas"] = [{"program": "prog:KPSTAMP", "parts": [{"field": "cpy:KPCOMM#KP-COMM", "offset": 0, "length": 20},
                                                       {"field": "prog:KPSTAMP#WS-NOPE", "offset": 20, "length": 4}],
                   "model_ids": ["prog:KPSTAMP"], "evidence": ["ev:000000000001"]}]
(d / "resources.json").write_text(j.dumps(r))
"""


def test_a_later_exchanges_program_that_cannot_be_placed_stops_the_start(venv, keeper, tmp_path):
    """S31 / S23: a program the operation reaches by RETURN TRANSID (a transaction's program its model_ids cite,
    run by a later exchange) has its COMMAREA placed at the start, with that exchange's state_from fields and the
    claims': when it cannot be placed the backend does not start, naming the operation, the program and the
    fields."""
    got = run_api(venv, keeper, tmp_path, "CITED = True\n" + UNPLACEABLE_LATER + """
try:
    ScreenIO(Design(d))
    out["r"] = "started"
except RuntimeError as e:
    out["r"] = str(e)
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    assert got["r"].startswith("accounts.stamp: "), got
    assert "KPSTAMP" in got["r"] and "WS-NOPE" in got["r"] and "KP-CTX" in got["r"], got


def test_a_later_exchanges_program_that_cannot_be_placed_at_run_time_is_a_named_500(venv, keeper, tmp_path):
    """backend.md: a COMMAREA that cannot be placed when a later exchange reaches a program the start did not place
    (one the operation's model_ids do not cite) answers 500 naming the operation, the program and the fields,
    never an anonymous internal error; the task that failed is rolled back, the earlier exchange's is kept (R27)."""
    got = run_api(venv, keeper, tmp_path, ACCTS + "CITED = False\n" + UNPLACEABLE_LATER + """
io = ScreenIO(Design(d))
api2 = TestClient(main.create_app(io), raise_server_exceptions=False)
r = api2.post("/accounts/A001/stamp", headers=S)
out["r"] = [r.status_code, r.json()]
out["accts"] = rows("file:ACCTS")
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    status, body = got["r"]
    assert status == 500 and body["code"] == "internal_error", got
    assert body["message"].startswith("accounts.stamp: ") and "KPSTAMP" in body["message"], got
    assert "WS-NOPE" in body["message"] and "KP-CTX" in body["message"], got
    assert got["accts"][0]["ACCT-BAL"] == "7"            # KPSTAMP never ran
