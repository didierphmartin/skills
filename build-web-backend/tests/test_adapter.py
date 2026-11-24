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


def test_return_transid_runs_the_next_program_and_xctl_chains_in_one_unit_of_work(venv, keeper, tmp_path):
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


def test_an_abend_in_an_xctl_target_rolls_back_the_whole_task(venv, keeper, tmp_path):
    """KPLOG abends after KPSTAMP rewrote the balance: one task, one unit of work: the rewrite is rolled back, and
    the session's TS queue too (its recoverability is not stated: taken as recoverable)."""
    got = run_api(venv, keeper, tmp_path, ACCTS + """
r = api.post("/accounts/A002/stamp", headers=S)
out["abend"] = [r.status_code, r.json().get("abend")]
out["accts"] = rows("file:ACCTS")
out["after"] = api.post("/accounts/A001/stamp", headers=S).json()["count"]
""")
    assert got["abend"] == [500, "KPLG"]
    assert got["accts"][1]["ACCT-BAL"] == "7"
    assert got["after"] == "0001"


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
