"""Slice 3's API on CardDemo's transactions and bill payment, through the generated backend and its adapter running
the converted programs (conftest.CARDDEMO_PY, read-only, copied): COTRN00C (transaction list), COTRN01C (transaction
view), COTRN02C (transaction add), COBIL00C (bill payment).

Each test is derived from the written cases of those programs (codemap-java oracle/cases/carddemo,
conftest.CARDDEMO_CASES), as test_slice2_api.py is (R2): the case's `stores.before` rows are seeded (an
alternate-index path's rows into its base table, the path then checked), the operation whose conversation ends on the
case's exchange runs with the case's typed values (the operation's request fields, from the map fields its exchanges
type; a typed confirmation such as CONFIRM is no request field: the conversation types it, D2), at the case's clock
(the RUNTIME_CLOCK setting, D7), and the case's message, shown fields and rows after (`stores.after`, else `before`)
are expected. An exchange the user confirms (D2 / S25) that the program does not confirm is 422 not_confirmed with
the program's message, nothing after it run.

Cases no operation of the design runs are listed with the reason in SKIPPED_CASES and accounted for by
test_every_written_case_is_run_or_explained. Some tests also run on the DATABASE_URL database (MySQL 8 / Postgres 16)
when it is set (the `database` fixture): the row locks and the concurrent adds are the database's.
"""
import json

from conftest import CARDDEMO_CASES, case, drive, SEED
from test_slice2_api import (A_CLAIMS, AUTH, DESIGN, PRELUDE, RESOURCES, call, mo, operation, route, same_rows, send,
                             shown, text)

PROGRAMS = ("COTRN00C", "COTRN01C", "COTRN02C", "COBIL00C")
NOT_RUN = {
    "first-entry": "the program's first entry (no own COMMAREA area) shows its empty form: the client shows the form",
    "no-commarea": "no COMMAREA (EIBCALEN 0) goes back to the sign-on: the API always sends the user's COMMAREA",
    "other-key": "a key the program answers 'Invalid key pressed' to is no key of the form",
    "pf3": "PF3 goes back to the menu: the client's back key",
    "pf3-to-caller": "PF3 goes back to the calling program: the client's back key",
    "pf3-to-menu": "PF3 goes back to the menu: the client's back key",
    "pf4-clear": "PF4 clears the screen: the client's clear key",
}
NOT_RUN_BY_PROGRAM = {
    "COTRN00C": {
        "first-entry": None,         # run: the list's first page (below)
        "enter-invalid-selection": "the selection column is a row action (S only): another value cannot be sent "
                                   "(cotrn00c_2 dropped)",
        "enter-select": "the row action S opens the transaction view with the row's id (fill): COTRN01C "
                        "first-entry-selected",
        "pf7-at-top": "the first page has no previous cursor (S17): PF7 on it is never sent",
        "pf8-at-bottom": "the last page has no next cursor (the program's end flag, paging.end_when): PF8 on it is "
                         "never sent",
    },
    "COTRN01C": {
        "first-entry-no-selection": "the first entry with no selected row shows the empty form: the client shows it",
        "pf5-to-list": "PF5 goes to the list: the form's list entry (the client's navigation)",
    },
    "COTRN02C": {
        "enter-confirm-invalid": "only the conversation types the confirmation field (literal Y, D2): another value "
                                 "cannot be sent (cotrn02c_3 dropped)",
        "pf5-copy-last": "PF5 (copy the last transaction) is not offered (question add_pf5_copy_last)",
    },
    "COBIL00C": {},
}
SKIPPED_CASES = {}
for _p in PROGRAMS:
    for _n, _why in NOT_RUN.items():
        SKIPPED_CASES[(_p, _n)] = _why
    for _n, _why in NOT_RUN_BY_PROGRAM[_p].items():
        if _why is None:
            SKIPPED_CASES.pop((_p, _n), None)
        else:
            SKIPPED_CASES[(_p, _n)] = _why
RUN = {("COTRN00C", n): "test_transaction_list_cases" for n in
       ("first-entry", "enter-from-tran-id", "enter-not-numeric", "pf8-next-page", "pf7-previous-page")}
RUN[("COTRN00C", "enter-past-last-key")] = "test_a_start_past_the_last_key_is_the_programs_abend"
RUN.update({("COTRN01C", n): "test_transaction_view_cases" for n in
            ("enter-empty", "enter-found", "enter-not-found", "first-entry-selected")})
ADD_REFUSED = ("enter-account-not-found", "enter-account-not-numeric", "enter-amount-format", "enter-card-not-found",
               "enter-card-type-empty", "enter-merchant-not-numeric", "enter-no-key", "enter-orig-date-format",
               "enter-orig-date-invalid", "enter-type-not-numeric")
RUN.update({("COTRN02C", n): "test_transaction_add_cases" for n in ADD_REFUSED + ("enter-add", "enter-confirm-no")})
RUN.update({("COBIL00C", n): "test_bill_payment_cases" for n in
            ("enter-confirm-prompt", "enter-empty", "enter-nothing-to-pay", "enter-pay")})

U2_CLAIMS = {"user_id": "USER0002", "role": "U"}
PRELUDE3 = PRELUDE + f"""
U2 = {{"Authorization": "Bearer " + auth.issue({U2_CLAIMS!r}, "tab-u2")}}
"""
TS = "2026-11-22 09:08:07.000000"


def clock(c):
    """RUNTIME_CLOCK (D7) of a case's clock (`2026-11-22T09:08:07` -> `2026/11/22 09:08:07`)."""
    return {"RUNTIME_CLOCK": c["clock"].replace("-", "/").replace("T", " ")}


def fresh(url):
    """Body lines run before SEED: the database's tables (and Alembic's) dropped, so SEED's upgrade makes them
    again (the DATABASE_URL database is shared by the tests; a SQLite file may be used twice)."""
    return """
import sqlalchemy as _sa0
from data import schema as _s0
_e0 = _s0.engine()
_s0.metadata().drop_all(_e0)
with _e0.begin() as _c0:
    _c0.execute(_sa0.text("DROP TABLE IF EXISTS alembic_version"))
_e0.dispose()
"""


def run_on(venv, project, database, body, env=None):
    """`body` (after SEED and PRELUDE3) in the generated project over `database` (a fresh SQLite file, or the
    DATABASE_URL database with its tables made again)."""
    return drive(venv, project, fresh(database) + SEED + PRELUDE3 + body, env={"DATABASE_URL": database,
                                                                              **(env or {})})


def screen_is(ref, body, c, fields=True):
    """The program's message and (fields=True) the shown fields the response holds are the case's screen."""
    m = mo(c)
    res = operation(ref)["conversation"]["result"]
    body = shown(ref, body)
    assert body["message"] == text(m.get(res["message"])), (c["program"], body["message"], m.get(res["message"]))
    if fields:
        for f in res.get("fields") or []:
            if f["to"] in body:
                assert text(body[f["to"]]) == (text(m.get(f["map_field"])) or ""), (f, body[f["to"]])


def list_rows(ref, c):
    """The rows the case's screen shows, as the API names the columns (the screens.json list of the result)."""
    forms = json.loads((DESIGN / "screens.json").read_text())["forms"]
    res = operation(ref)["conversation"]["result"]["rows"]
    lst = next(lst for f in forms for lst in f.get("lists") or [] if lst["name"] == res["list"]
               and any(e["operation"] == ref for e in f["entries"]))
    cols = {col["name"]: col for col in lst["columns"]}
    m, out = mo(c), []
    for i in range(lst["rows"]):
        row = {x["to"]: text(m.get(cols[x["column"]]["map_fields"][i])) or "" for x in res["columns"]}
        if any(row.values()):
            out.append(row)
    return out


def api_rows(body):
    return [{k: text(v) for k, v in r.items()} for r in body["rows"]]


# --------------------------------------------------------------------------- the cases are accounted for


def test_every_written_case_is_run_or_explained():
    for p in PROGRAMS:
        folder = CARDDEMO_CASES / p
        if not folder.is_dir():
            case(p, "first-entry")          # skips when the cases are not there
        for d in sorted(x.name for x in folder.iterdir() if (x / "case.json").is_file()):
            assert (p, d) in RUN or (p, d) in SKIPPED_CASES, f"{p}/{d}: neither run nor explained"
            assert not ((p, d) in RUN and (p, d) in SKIPPED_CASES), f"{p}/{d}"
    names = {n for n in globals() if n.startswith("test_")}
    assert set(RUN.values()) <= names


# --------------------------------------------------------------------------- the transaction list (COTRN00C)


def test_transaction_list_cases(venv, carddemo, tmp_path):
    """The first page (first-entry's rows), the next one from its cursor (pf8-next-page: the last two transactions,
    the program's "bottom" message, no next cursor: end_when), back to the first (pf7-previous-page, no previous
    cursor: S17); a start key typed (enter-from-tran-id: the browse starts there) or one that is no number
    (enter-not-numeric: the program's message)."""
    first, nxt, prev = case("COTRN00C", "first-entry"), case("COTRN00C", "pf8-next-page"), \
        case("COTRN00C", "pf7-previous-page")
    frm, bad = case("COTRN00C", "enter-from-tran-id"), case("COTRN00C", "enter-not-numeric")
    got = run_on(venv, carddemo, f"sqlite:///{tmp_path / 'app.db'}", f"""
seed_all({json.dumps(first["stores"])})
p1 = api.get("/transactions", headers=U)
out["p1"] = [p1.status_code, p1.json()]
p2 = api.get("/transactions", headers=U, params={{"cursor": p1.json()["next_cursor"]}})
out["p2"] = [p2.status_code, p2.json()]
p3 = api.get("/transactions", headers=U, params={{"cursor": p2.json()["previous_cursor"]}})
out["p3"] = [p3.status_code, p3.json()]
""" + send("frm", "transactions.list", frm["request"]["map_input"])
        + send("bad", "transactions.list", bad["request"]["map_input"]) + f"""
out["stored"] = stored({json.dumps(list(first["stores"]))})
""", env=clock(first))
    for page, c in (("p1", first), ("p2", nxt), ("p3", prev), ("frm", frm), ("bad", bad)):
        status, body = got[page]
        assert status == 200, (page, body)
        assert api_rows(body) == list_rows("transactions.list", c), page
        screen_is("transactions.list", body, c, fields=False)
    assert got["p1"][1]["previous_cursor"] is None and got["p1"][1]["next_cursor"]
    assert got["p2"][1]["next_cursor"] is None and got["p2"][1]["previous_cursor"]
    assert got["p3"][1]["previous_cursor"] is None and got["p3"][1]["next_cursor"]
    assert len(got["p1"][1]["rows"]) == 10 and len(got["p2"][1]["rows"]) == 2
    same_rows(got["stored"], first["stores"])


def test_a_start_past_the_last_key_is_the_programs_abend(venv, carddemo, tmp_path):
    """enter-past-last-key: a start key after the last transaction; the program's STARTBR finds nothing, its ENDBR
    then has no browse and the task abends AEIP (INVREQ), as on CICS: 500 ABEND with that code, nothing written."""
    c = case("COTRN00C", "enter-past-last-key")
    assert c["expect"]["abend"] == "AEIP"
    got = run_on(venv, carddemo, f"sqlite:///{tmp_path / 'app.db'}", f"""
seed_all({json.dumps(c["stores"])})
""" + send("r", "transactions.list", c["request"]["map_input"]) + f"""
out["stored"] = stored({json.dumps(list(c["stores"]))})
""", env=clock(c))
    status, body = got["r"]
    assert status == 500 and body["code"] == "ABEND" and body["abend"] == "AEIP", got
    same_rows(got["stored"], c["stores"])


# --------------------------------------------------------------------------- the transaction view (COTRN01C)


def test_transaction_view_cases(venv, carddemo, tmp_path):
    """The view reads a transaction by the id typed; first-entry-selected is the list's row action S, which types the
    row's id (S18 fill) and so is the same read of that row."""
    stores = case("COTRN01C", "enter-found")["stores"]
    for name in ("enter-empty", "enter-found", "enter-not-found", "first-entry-selected"):
        c = case("COTRN01C", name)
        mi = c["request"]["map_input"] or {"TRNIDIN": mo(c)["TRNIDIN"]}
        (tmp_path / name).mkdir()
        got = run_on(venv, carddemo, f"sqlite:///{tmp_path / name / 'app.db'}", f"""
seed_all({json.dumps(stores)})
""" + send("r", "transactions.read", mi) + f"""
out["stored"] = stored({json.dumps(list(stores))})
""", env=clock(c))
        status, body = got["r"]
        assert status == 200, (name, body)
        screen_is("transactions.read", body, c, fields=name in ("enter-found", "first-entry-selected"))
        same_rows(got["stored"], stores)


# --------------------------------------------------------------------------- the transaction add (COTRN02C)


def test_transaction_add_cases(venv, carddemo, tmp_path):
    """D1 / D2: POST /transactions carries no key; one call runs the check exchange (ENTER, the confirmation field
    blank) and, when the program asks to confirm ("Confirm to add this transaction...": enter-confirm-no, where N is
    blank to the program), the add (ENTER with CONFIRM Y): the program allocates the next id (the last one + 1) and
    its message carries it as it wrote it (enter-add). An input its own checks refuse is 422 not_confirmed with its
    message, nothing written (S25)."""
    add = case("COTRN02C", "enter-add")
    confirm = next(x for x in operation("transactions.create")["conversation"]["exchanges"] if x.get("confirms"))
    confirm_text = next(m["text"] for m in RESOURCES["messages"] if m["id"] == confirm["confirm_message"]["id"])
    for name in ADD_REFUSED + ("enter-add", "enter-confirm-no"):
        c = case("COTRN02C", name)
        (tmp_path / name).mkdir()
        got = run_on(venv, carddemo, f"sqlite:///{tmp_path / name / 'app.db'}", f"""
seed_all({json.dumps(c["stores"])})
""" + send("r", "transactions.create", c["request"]["map_input"]) + f"""
out["stored"] = stored({json.dumps(list(c["stores"]))})
""", env=clock(c))
        status, body = got["r"]
        if name == "enter-add":
            assert status == 200, body
            screen_is("transactions.create", body, c)
            assert body["message"] == "Transaction added successfully.  Your Tran ID is 0000000000000013."
            same_rows(got["stored"], c["stores"])
        elif name == "enter-confirm-no":
            # N is blank to the program: its screen is the confirmation the check exchange waits for; the add ran
            assert text(mo(c)[confirm["confirm_message"]["map_field"]]) == text(confirm_text)
            assert status == 200 and body["message"] == text(mo(add)["ERRMSG"]), body
            same_rows(got["stored"], add["stores"])
        else:
            assert [status, body] == [422, {"code": "not_confirmed", "message": text(mo(c)["ERRMSG"])}], name
            same_rows(got["stored"], c["stores"])
    assert "x-key-from" in route("transactions.create")[2]
    body_props = route("transactions.create")[2]["requestBody"]["content"]["application/json"]["schema"]["properties"]
    assert not any(p.get("x-request-field") == "trnid" for p in body_props.values())


def add_seed_and_patch(c):
    """Body lines: enter-add's stores seeded and the TRANSACT store's ENDBR patched to call `other_add()` once, right
    after the first add's browse found the last id (its WRITE of the next id comes after)."""
    return f"""
seed_all({json.dumps(c["stores"])})
from data import keyed_store as _ks
_endbr = _ks.SqlKeyedStore.endbr
_raced = []
def _patched(self, *a, **k):
    r = _endbr(self, *a, **k)
    if not _raced and self.entity.store == "file:TRANSACT":
        _raced.append(1)
        other_add(self)
    return r
_ks.SqlKeyedStore.endbr = _patched
"""


def test_two_adds_racing_for_one_key_get_the_programs_duplicate_message(venv, carddemo, database):
    """D1: two adds browse to the same last id and both write the next one. The second WRITE is DUPREC in its
    savepoint (the transaction goes on) and the program answers its own "Tran ID already exist..." (200: its own
    screen), as two CICS tasks would; the first add's transaction stays as it wrote it. On the DATABASE_URL database
    the other add is a second API call made while the first one is between its browse and its WRITE (another session,
    committed first); SQLite has one writer at a time, so there the other add's row is put in place at that moment
    through the first add's own session, and only the first add's answer and what is stored are checked."""
    c = case("COTRN02C", "enter-add")
    method, url, query, body = call("transactions.create", c["request"]["map_input"])
    other = dict(body, tran_desc="The other add")
    nested = database.startswith("sqlite") is False
    got = run_on(venv, carddemo, database, f"""
def other_add(store):
    if {nested!r}:
        r = api.post({url!r}, headers=U2, json={json.dumps(other)})
        out["other"] = [r.status_code, r.json()]
    else:
        rec = _h.RECORDS["file:TRANSACT"]
        row = dict({json.dumps(c["stores"]["file:TRANSACT"]["before"][-1])}, **{{"TRAN-ID": "0000000000000013",
                                                                              "TRAN-DESC": "The other add"}})
        store.write(rec.key(row, "TRAN-ID"), rec.to_bytes(row))
""" + add_seed_and_patch(c) + send("r", "transactions.create", c["request"]["map_input"]) + """
out["stored"] = rows("file:TRANSACT")
""", env=clock(c))
    if nested:          # the other add's own answer exists only where it is a real API call (not on SQLite)
        assert got["other"] == [200, {"message": "Transaction added successfully.  Your Tran ID is "
                                                 "0000000000000013."}]
    else:
        assert "other" not in got
    assert got["r"] == [200, {"message": "Tran ID already exist..."}], got["r"]
    ids = [r["TRAN-ID"] for r in got["stored"]]
    assert len(ids) == 13 and ids[-1] == "0000000000000013"
    assert got["stored"][-1]["TRAN-DESC"].rstrip() == "The other add"


# --------------------------------------------------------------------------- the bill payment (COBIL00C)


def test_bill_payment_cases(venv, carddemo, tmp_path):
    """The form's ENTER shows the balance and asks to confirm (enter-confirm-prompt) or says why not (enter-empty):
    accounts.read_balance. The pay button runs the check exchange (ENTER, CONFIRM blank: the same screen) and, when
    the program asks to confirm, the payment (ENTER with CONFIRM Y): a transaction of the whole balance written at
    the runtime's clock, the account rewritten with the balance less it (enter-pay). Nothing to pay
    (enter-nothing-to-pay) is 422 not_confirmed with the program's message, nothing written."""
    for name, ref in (("enter-confirm-prompt", "accounts.read_balance"), ("enter-empty", "accounts.read_balance"),
                      ("enter-nothing-to-pay", "accounts.pay"), ("enter-pay", "accounts.pay")):
        c = case("COBIL00C", name)
        (tmp_path / name).mkdir()
        got = run_on(venv, carddemo, f"sqlite:///{tmp_path / name / 'app.db'}", f"""
seed_all({json.dumps(c["stores"])})
""" + send("r", ref, c["request"]["map_input"]) + f"""
out["stored"] = stored({json.dumps(list(c["stores"]))})
""", env=clock(c))
        status, body = got["r"]
        if name == "enter-nothing-to-pay":
            assert [status, body] == [422, {"code": "not_confirmed", "message": text(mo(c)["ERRMSG"])}], name
        else:
            assert status == 200, (name, body)
            screen_is(ref, body, c, fields=name != "enter-empty")
        same_rows(got["stored"], c["stores"])
        if name == "enter-pay":
            assert body["message"] == "Payment successful.  Your Transaction ID is 0000000000000013."


def test_payment_rows_carry_the_runtime_clock(venv, carddemo, database):
    """D7: the program stamps the payment with ASKTIME / FORMATTIME, the runtime's clock, which is the
    RUNTIME_CLOCK setting on every run: at the case's clock the new transaction's TRAN-ORIG-TS and TRAN-PROC-TS are
    the case's 2026-11-22 09:08:07.000000; at another setting, that other time."""
    c = case("COBIL00C", "enter-pay")
    want = next(r for r in c["stores"]["file:TRANSACT"]["after"] if r["TRAN-ID"] == "0000000000000013")
    assert want["TRAN-ORIG-TS"] == want["TRAN-PROC-TS"] == TS
    stamps = {}
    for at, env in (("case", clock(c)), ("other", {"RUNTIME_CLOCK": "2027/01/02 03:04:05"})):
        got = run_on(venv, carddemo, database, f"""
seed_all({json.dumps(c["stores"])})
""" + send("r", "accounts.pay", c["request"]["map_input"]) + """
out["new"] = [r for r in rows("file:TRANSACT") if r["TRAN-ID"] == "0000000000000013"]
""", env=env)
        assert got["r"][0] == 200, got
        stamps[at] = [(r["TRAN-ORIG-TS"], r["TRAN-PROC-TS"]) for r in got["new"]]
    assert stamps["case"] == [(TS, TS)]
    assert stamps["other"] == [("2027-01-02 03:04:05.000000", "2027-01-02 03:04:05.000000")]


def test_the_clock_setting_is_checked_and_given_to_every_run(venv, carddemo, tmp_path):
    """D7: RUNTIME_CLOCK is read with the other settings: a value that is not `YYYY/MM/DD HH:MM:SS` stops the start
    (named), never a failure inside a program; set, every handlers.run is given a clock at that time (unset: none,
    the runtime's real clock)."""
    c = case("COBIL00C", "enter-confirm-prompt")
    got = run_on(venv, carddemo, f"sqlite:///{tmp_path / 'app.db'}", f"""
import os
from adapter.screen_io import ScreenIO
seed_all({json.dumps(c["stores"])})
out["bad"] = {{}}
for bad in ("2026-11-22 09:08:07", "2026/11/22", "2026/13/22 09:08:07"):
    os.environ["RUNTIME_CLOCK"] = bad
    try:
        main.create_app()
        out["bad"][bad] = "started"
    except RuntimeError as e:
        out["bad"][bad] = str(e)
seen = {{}}
for value in ("2026/11/22 09:08:07", ""):
    os.environ["RUNTIME_CLOCK"] = value
    settings.get.cache_clear()
    io = ScreenIO()
    run = io.handlers.run
    def spy(program, **kw):
        seen.setdefault(value, []).append(None if kw.get("clock") is None else str(kw["clock"]()))
        return run(program, **kw)
    io.handlers.run = spy
    try:
        r = TestClient(main.create_app(io), raise_server_exceptions=False).get(
            "/accounts/00000000001/read_balance", headers=U)
        out.setdefault("status", []).append(r.status_code)
    finally:
        io.handlers.run = run
out["seen"] = seen
""")
    assert all(v.startswith("RUNTIME_CLOCK: ") for v in got["bad"].values()), got["bad"]
    assert got["status"] == [200, 200]
    assert got["seen"] == {"2026/11/22 09:08:07": ["2026-11-22 09:08:07"], "": [None]}, got["seen"]


def test_a_payment_sent_twice_pays_once(venv, carddemo, database):
    """The same payment sent twice: the first pays the whole balance (one transaction written, the balance 0); the
    second finds nothing to pay, the program's own check (422 not_confirmed "You have nothing to pay..."), nothing
    written."""
    c = case("COBIL00C", "enter-pay")
    got = run_on(venv, carddemo, database, f"""
seed_all({json.dumps(c["stores"])})
""" + send("a", "accounts.pay", c["request"]["map_input"]) + send("b", "accounts.pay", c["request"]["map_input"])
        + f"""
out["stored"] = stored({json.dumps(list(c["stores"]))})
""", env=clock(c))
    assert got["a"][0] == 200 and got["a"][1]["message"].startswith("Payment successful."), got["a"]
    assert got["b"] == [422, {"code": "not_confirmed", "message": "You have nothing to pay..."}], got["b"]
    same_rows(got["stored"], c["stores"])


def test_view_takes_no_lasting_lock(venv, carddemo, database):
    """COTRN01C reads the transaction FOR UPDATE and never rewrites it; COBIL00C's balance (read_balance) reads the
    account FOR UPDATE too. The lock is the task's: it ends with the call (the task's end, its transaction
    committed), so a later update of each record from another session is not blocked (a short lock wait: an error if
    it were)."""
    view, bal = case("COTRN01C", "enter-found"), case("COBIL00C", "enter-confirm-prompt")
    stores = dict(bal["stores"], **view["stores"])
    got = run_on(venv, carddemo, database, f"""
seed_all({json.dumps(stores)})
""" + send("view", "transactions.read", view["request"]["map_input"])
        + send("bal", "accounts.read_balance", bal["request"]["map_input"]) + f"""
from data.keyed_store import SqlKeyedStore as _S
out["after"] = {{}}
for store, field, key in (("file:TRANSACT", "TRAN-ID", {view["request"]["map_input"]["TRNIDIN"]!r}),
                          ("file:ACCTDAT", "ACCT-ID", {bal["request"]["map_input"]["ACTIDIN"]!r})):
    eng = _schema.engine()
    with _Session(eng) as s:
        if eng.dialect.name == "mysql":
            s.execute(_sa.text("SET SESSION innodb_lock_wait_timeout = 1"))
        elif eng.dialect.name == "postgresql":
            s.execute(_sa.text("SET lock_timeout = '1s'"))
        else:
            s.execute(_sa.text("PRAGMA busy_timeout = 1000"))
        st = _S(s, _ents[store])
        k = key.encode("latin-1")
        try:
            r = st.read_for_update(k)
            w = st.rewrite(k, r.record)
            s.commit()
            out["after"][store] = [r.resp.name, w.resp.name]
        except _sa.exc.OperationalError as e:
            out["after"][store] = ["blocked", str(e)[:200]]
""", env=clock(view))
    assert got["view"][0] == 200 and got["bal"][0] == 200, got
    assert got["bal"][1]["message"] == "Confirm to make a bill payment..."
    assert got["after"] == {"file:TRANSACT": ["NORMAL", "NORMAL"], "file:ACCTDAT": ["NORMAL", "NORMAL"]}, got


# --------------------------------------------------------------------------- access, the start, the notation


def test_admin_has_no_transaction_routes(venv, carddemo, tmp_path):
    """R12: the admin menu offers none of the transaction and bill payment programs, so the admin role holds none of
    their operations: 403 on every route, the program never runs; the regular user's main menu offers them."""
    access = {a["role"]: a for a in AUTH["access"]}
    ours = ["transactions.list", "transactions.read", "transactions.create", "accounts.pay", "accounts.read_balance"]
    admin = next(r for r, a in access.items() if "users.list" in a["operations"])
    user = next(r for r in access if r != admin)
    assert not set(ours) & set(access[admin]["operations"]) and set(ours) <= set(access[user]["operations"])
    calls = [(ref, *call(ref, {"TRNIDIN": "0000000000000001", "ACTIDIN": "00000000001"})) for ref in ours]
    got = run_on(venv, carddemo, f"sqlite:///{tmp_path / 'app.db'}", f"""
out["r"] = {{}}
for ref, method, url, query, body in {json.dumps(calls)}:
    kw = {{"params": query}}
    if method in ("put", "post"):
        kw["json"] = body
    out["r"][ref] = getattr(api, method)(url, headers=A, **kw).status_code
""")
    assert got["r"] == {ref: 403 for ref in ours}
    assert A_CLAIMS["role"] != "U"


def test_every_transaction_target_is_placed_at_start(venv, carddemo, tmp_path):
    """Slice-2 recommendation (b), S31 as worded: for each later exchange the start places every program a
    transaction of resources.json starts (a RETURN TRANSID may name any), not only those the operation's model_ids
    cite, each with the claims' fields and the exchange's state fields its storage holds (fix round 1).
    - A later exchange setting a field of the operation program's own area (COBIL00C's CDEMO-CB00-TRN-SELECTED,
      which COBIL00C itself, running pay's second exchange, holds) starts: the programs whose storage has no such
      field cannot be the one running it, and nothing is refused for them.
    - A program that can run the exchange (its storage holds the field) but whose COMMAREA cannot be placed (here a
      menu program given a COMMAREA part its storage does not have) stops the start, naming the operation, that
      program and the fields."""
    got = run_on(venv, carddemo, f"sqlite:///{tmp_path / 'app.db'}", """
import os, json as j, shutil, pathlib
from adapter.design import Design, DESIGN
from adapter.screen_io import ScreenIO
io = ScreenIO()
out["placed"] = sorted({p for p, _ in io._layouts})
out["programs"] = sorted(set(io.design.transactions.values()) & set(io.handlers.PROGRAMS))


def variant(name, change):
    d = pathlib.Path(os.environ["TMP_DESIGN"]) / name
    shutil.copytree(DESIGN, d)
    r = j.loads((d / "resources.json").read_text())
    change(r, next(o for x in r["resources"] for o in x["operations"] if o["name"] == "pay"))
    (d / "resources.json").write_text(j.dumps(r))
    try:
        started = ScreenIO(Design(d))
        out[name] = ["started", sorted(f for p, fs in started._layouts if p == "COBIL00C" for f in fs)]
    except RuntimeError as e:
        out[name] = str(e)


def own_field(r, pay):
    pay["conversation"]["exchanges"][1]["state_from"] = [{"field": "prog:COBIL00C#CDEMO-CB00-TRN-SELECTED",
                                                          "from": "literal:X"}]


def unplaceable(r, pay):
    pay["conversation"]["exchanges"][1]["state_from"] = [{"field": "cpy:COCOM01Y#CDEMO-PGM-CONTEXT",
                                                          "from": "literal:1"}]
    r["commareas"].append({"program": "prog:COMEN01C",
                           "parts": [{"field": "prog:COMEN01C#CARDDEMO-COMMAREA", "offset": 0, "length": 160},
                                     {"field": "prog:COMEN01C#WS-NOPE", "offset": 160, "length": 4}],
                           "model_ids": ["prog:COMEN01C"], "evidence": ["ev:000000000001"]})


variant("own", own_field)
variant("bad", unplaceable)
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    assert got["placed"] == got["programs"], got
    cited = {m.split(":", 1)[1] for r in RESOURCES["resources"] for o in r["operations"]
             if len(o["conversation"]["exchanges"]) > 1 for m in o["model_ids"] if m.startswith("prog:")}
    assert set(got["programs"]) - cited, "the design's later exchanges cite every transaction program"
    assert got["own"][0] == "started" and "prog:COBIL00C#CDEMO-CB00-TRN-SELECTED" in got["own"][1], got["own"]
    assert got["bad"].startswith("accounts.pay: a later exchange runs COMEN01C "), got["bad"]
    assert "WS-NOPE" in got["bad"] and "CDEMO-PGM-CONTEXT" in got["bad"], got["bad"]


def test_a_number_is_read_in_the_programs_notation(venv, carddemo, tmp_path):
    """P9: a number a request field gives into a numeric COMMAREA field is read in the notation of the decimal rule
    on the form field it is typed into (the program's CURRENCY SIGN and DECIMAL-POINT): with `decimal_point` "," a
    "." groups thousands and "$" is the currency sign; without a rule, "." is the decimal point."""
    got = run_on(venv, carddemo, f"sqlite:///{tmp_path / 'app.db'}", """
import os, json as j, shutil, pathlib
from adapter.design import Design, DESIGN
from adapter.screen_io import ScreenIO
from app.adapter import Call
d = pathlib.Path(os.environ["TMP_DESIGN"])
shutil.copytree(DESIGN, d)
r = j.loads((d / "resources.json").read_text())
lst = next(o for x in r["resources"] if x["name"] == "transactions" for o in x["operations"] if o["name"] == "list")
page = "prog:COTRN00C#CDEMO-CT00-PAGE-NUM"
lst["conversation"]["exchanges"][0]["state_from"].append({"field": page, "from": "request.trnidin"})
(d / "resources.json").write_text(j.dumps(r))
plain = ScreenIO(Design(d))
s = j.loads((d / "screens.json").read_text())
form = next(f for f in s["forms"] if any(e["operation"] == "transactions.list" for e in f["entries"]))
form["rules"].append({"field": "trnidin", "kind": "decimal", "params": {"precision": 8, "scale": 0,
                      "format": "numval-c", "currency": "$", "decimal_point": ","}, "message": None})
(d / "screens.json").write_text(j.dumps(s))
comma = ScreenIO(Design(d))
op = comma.design.operations["transactions.list"]
x = op.exchanges[0]
ctx = {"cursor": {}, "version": {}}
out["r"] = {}
for name, io in (("plain", plain), ("comma", comma)):
    for typed in ("1.234", "$1.234", "12,0"):
        c = Call(operation="transactions.list", request={"trnidin": typed}, claims={"user_id": "USER0001",
                 "role": "U"}, session_id="t")
        try:
            ca = io.commarea(op, "COTRN00C", x, c, ctx, None)
            out["r"][name + " " + typed] = io.layout("COTRN00C", io._fields(op, "COTRN00C", x)).read(
                ca, page).decode("latin-1")
        except Exception as e:
            out["r"][name + " " + typed] = type(e).__name__
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    assert got["r"] == {"plain 1.234": "00000001", "plain $1.234": "InvalidRequest", "plain 12,0": "InvalidRequest",
                        "comma 1.234": "00001234", "comma $1.234": "00001234", "comma 12,0": "00000012"}, got
