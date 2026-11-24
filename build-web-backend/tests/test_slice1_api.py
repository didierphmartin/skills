"""Slice 1's API on its two applications, through the generated backend and its adapter running the converted
programs: CardDemo (its converted project, read-only, copied: conftest.CARDDEMO_PY) and the TXSeries order list
(tests/fixtures/project/converted_96befa1d721e).

The CardDemo tests are derived from the written cases of COSGN00C, COADM01C, COUSR00C-03C (codemap-java
oracle/cases/carddemo, conftest.CARDDEMO_CASES): each seeds the store with the case's `stores.before` rows, runs the
operation whose conversation ends on the case's exchange, and expects the case's message and its rows after
(`stores.after`, else `before`: same database rows, the password checked against its hash). The exchanges before
the last (a list's first page before its next one) are checked for no abend (R2)."""
import json

from conftest import CARDDEMO_CASES, case, run_api

USERS = "file:USRSEC"
FIELDS = ("SEC-USR-ID", "SEC-USR-FNAME", "SEC-USR-LNAME", "SEC-USR-TYPE")


def before(c):
    return c["stores"][USERS]["before"]


def after(c):
    s = c["stores"][USERS]
    return s.get("after") if s.get("after") is not None else s["before"]


def message(c):
    return (c["expect"].get("map_output") or {}).get("ERRMSG")


def program_rows(c):
    """The list rows the case's screen shows: (user id, first name, last name) of each row holding a user."""
    mo = c["expect"]["map_output"]
    return [(mo[f"USRID{i:02d}"], mo[f"FNAME{i:02d}"], mo[f"LNAME{i:02d}"]) for i in range(1, 11)
            if mo.get(f"USRID{i:02d}")]


def seeded(c, extra=""):
    """The body prefix: the case's users stored, a signed-on admin's headers `A` (a token issued for the case's
    admin claims, as the sign-on would) and a regular user's `U`."""
    return f"""
seed({USERS!r}, "SEC-USR-ID", {json.dumps(before(c))})
A = {{"Authorization": "Bearer " + auth.issue({{"user_id": "ADMIN001", "role": "A"}}, "tab-a")}}
U = {{"Authorization": "Bearer " + auth.issue({{"user_id": "USER0001", "role": "U"}}, "tab-u")}}
""" + extra


def stored(c):
    """The body suffix: the table's rows and, for each row the case expects after, whether its password verifies."""
    return f"""
out["rows"] = [{{k: v.rstrip(" ") for k, v in r.items() if k in {FIELDS!r}}} for r in rows({USERS!r})]
out["passwords"] = [password_ok({USERS!r}, r["SEC-USR-ID"], r["SEC-USR-PWD"]) for r in {json.dumps(after(c))}]
"""


def same_rows(got, c):
    want = [{k: r[k] for k in FIELDS} for r in sorted(after(c), key=lambda r: r["SEC-USR-ID"])]
    assert got["rows"] == want
    assert all(got["passwords"]), got["passwords"]


# --------------------------------------------------------------------------- sign-on (COSGN00C)


def test_sign_on_ok_issues_the_jwt_of_the_programs_commarea(venv, carddemo, tmp_path):
    adm, usr = case("COSGN00C", "enter-admin"), case("COSGN00C", "enter-user")
    got = run_api(venv, carddemo, tmp_path, seeded(adm) + f"""
r = api.post("/session", json={{"sec_usr_id": {adm["request"]["map_input"]["USERID"]!r},
                                "passwd": {adm["request"]["map_input"]["PASSWD"]!r}}})
out["admin"] = [r.status_code, r.json()]
r = api.post("/session", json={{"sec_usr_id": {usr["request"]["map_input"]["USERID"]!r},
                                "passwd": {usr["request"]["map_input"]["PASSWD"]!r}}})
out["user"] = [r.status_code, r.json()]
out["claims"] = auth.decode(out["admin"][1]["token"]).claims
""" + stored(adm))
    assert adm["expect"]["next"] == {"program": "COADM01C"} and usr["expect"]["next"] == {"program": "COMEN01C"}
    assert got["admin"][0] == 200 and got["admin"][1]["next"] == "admin_menu"
    assert got["user"][0] == 200 and got["user"][1]["next"] == "main_menu"
    assert got["claims"] == {"user_id": "ADMIN001", "role": "A"}       # the program upper-cased the typed id
    same_rows(got, adm)


def test_sign_on_refused_is_401_with_the_programs_message(venv, carddemo, tmp_path):
    cases = [case("COSGN00C", n) for n in ("wrong-password", "user-not-found", "no-password", "no-user-id")]
    got = run_api(venv, carddemo, tmp_path, seeded(cases[0]) + f"""
out["r"] = []
for mi in {json.dumps([c["request"]["map_input"] for c in cases])}:
    r = api.post("/session", json={{"sec_usr_id": mi.get("USERID", ""), "passwd": mi.get("PASSWD", "")}})
    out["r"].append([r.status_code, r.json()])
""" + stored(cases[0]))
    assert got["r"] == [[401, {"code": "sign_on_refused", "message": message(c)}] for c in cases]
    same_rows(got, cases[0])


def test_the_placeholder_never_signs_on(venv, carddemo, tmp_path):
    """A typed value equal to the placeholder the reads show is no password."""
    c = case("COSGN00C", "enter-admin")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + """
r = api.post("/session", json={"sec_usr_id": "ADMIN001", "passwd": "\\u00ff" * 8})
out["r"] = [r.status_code, r.json()["code"]]
""")
    assert got["r"] == [401, "sign_on_refused"]


# --------------------------------------------------------------------------- access (COADM01C)


def test_admin_only_routes_refuse_a_regular_users_token(venv, carddemo, tmp_path):
    """COADM01C (the admin menu, the Users form) is offered to the admin type only: a regular user's token is 403 on
    every Users operation, the program never runs; the admin's runs."""
    c = case("COUSR00C", "first-entry")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + """
out["user"] = [api.get("/users", headers=U).status_code, api.get("/users/USER0001", headers=U).status_code,
               api.delete("/users/USER0001", headers=U).status_code,
               api.post("/users", headers=U, json={"sec_usr_id": "X"}).status_code]
out["admin"] = api.get("/users", headers=A).status_code
""")
    assert got["user"] == [403, 403, 403, 403] and got["admin"] == 200


# --------------------------------------------------------------------------- the users list (COUSR00C)


def test_list_first_page_next_and_previous(venv, carddemo, tmp_path):
    first, nxt, prev = case("COUSR00C", "first-entry"), case("COUSR00C", "pf8-next-page"), \
        case("COUSR00C", "pf7-previous-page")
    got = run_api(venv, carddemo, tmp_path, seeded(first) + """
p1 = api.get("/users", headers=A)
out["p1"] = [p1.status_code, p1.json()]
p2 = api.get("/users", headers=A, params={"cursor": p1.json()["next_cursor"]})
out["p2"] = [p2.status_code, p2.json()]
p3 = api.get("/users", headers=A, params={"cursor": p2.json()["previous_cursor"]})
out["p3"] = [p3.status_code, p3.json()]
""" + stored(first))
    for page, c in (("p1", first), ("p2", nxt), ("p3", prev)):
        status, body = got[page]
        assert status == 200, (page, body)
        assert [(r["user_id"], r["first_name"], r["last_name"]) for r in body["rows"]] == program_rows(c), page
        assert body["message"] == (message(c) or ""), page
    assert got["p1"][1]["previous_cursor"] is None and got["p1"][1]["next_cursor"]
    assert got["p2"][1]["next_cursor"] is None and got["p2"][1]["previous_cursor"]
    assert set(got["p1"][1]) == {"message", "rows", "next_cursor", "previous_cursor"}      # PAGENUM is screen state
    same_rows(got, first)


def test_list_from_a_typed_user_id(venv, carddemo, tmp_path):
    c = case("COUSR00C", "enter-from-user-id")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + f"""
r = api.get("/users", headers=A, params={{"sec_usr_id": {c["request"]["map_input"]["USRIDIN"]!r}}})
out["r"] = [r.status_code, r.json()]
""")
    assert got["r"][0] == 200
    assert [(r["user_id"], r["first_name"], r["last_name"]) for r in got["r"][1]["rows"]] == program_rows(c)
    assert got["r"][1]["message"] == message(c) and got["r"][1]["next_cursor"] is None


def test_list_past_the_end_returns_the_programs_message(venv, carddemo, tmp_path):
    """Review Focus 5: a store of exactly one page: the first page is full (a next cursor), the page after it is the
    program's own end-of-file message (pf8-at-bottom's), an empty page and no next cursor."""
    c = case("COUSR00C", "pf8-at-bottom")
    ten = [r for r in before(c)][:10]
    got = run_api(venv, carddemo, tmp_path, f"""
seed({USERS!r}, "SEC-USR-ID", {json.dumps(ten)})
A = {{"Authorization": "Bearer " + auth.issue({{"user_id": "ADMIN001", "role": "A"}}, "tab-a")}}
p1 = api.get("/users", headers=A)
out["p1"] = [p1.status_code, len(p1.json()["rows"]), p1.json()["next_cursor"] is not None]
p2 = api.get("/users", headers=A, params={{"cursor": p1.json()["next_cursor"]}})
out["p2"] = [p2.status_code, p2.json()]
""")
    assert got["p1"] == [200, 10, True]
    status, body = got["p2"]
    assert status == 200 and body["message"] == message(c) == "You are already at the bottom of the page..."
    assert body["rows"] == [] and body["next_cursor"] is None


def test_list_from_past_the_last_key_abends_as_the_program_does(venv, carddemo, tmp_path):
    """enter-past-last-key: STARTBR past the last key, then ENDBR with no browse: the program abends AEIP; the API
    answers 500 with the code and the rows are unchanged."""
    c = case("COUSR00C", "enter-past-last-key")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + f"""
r = api.get("/users", headers=A, params={{"sec_usr_id": {c["request"]["map_input"]["USRIDIN"]!r}}})
out["r"] = [r.status_code, r.json()]
""" + stored(c))
    assert got["r"] == [500, {"code": "ABEND", "message": f"the program abended with code {c['expect']['abend']}",
                              "abend": c["expect"]["abend"]}]
    same_rows(got, c)


def test_a_cursor_this_server_did_not_sign_is_refused(venv, carddemo, tmp_path):
    c = case("COUSR00C", "first-entry")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + """
r = api.get("/users", headers=A, params={"cursor": "eyJ4Ijox.abc"})
out["r"] = [r.status_code, r.json()["code"]]
""")
    assert got["r"] == [400, "invalid_request"]


# --------------------------------------------------------------------------- add (COUSR01C)


def _create(c):
    mi = c["request"]["map_input"]
    return json.dumps({"sec_usr_fname": mi["FNAME"], "sec_usr_lname": mi["LNAME"], "sec_usr_id": mi["USERID"],
                       "sec_usr_pwd": mi["PASSWD"], "sec_usr_type": mi["USRTYPE"]})


def test_add_ok_duplicate_and_missing_field(venv, carddemo, tmp_path):
    for name in ("enter-add", "enter-duplicate", "enter-no-last-name", "enter-no-user-type"):
        c = case("COUSR01C", name)
        got = run_api(venv, carddemo, tmp_path / name, seeded(c) + f"""
r = api.post("/users", headers=A, json={_create(c)})
out["r"] = [r.status_code, r.json()]
""" + stored(c))
        assert got["r"] == [200, {"message": message(c)}], name
        same_rows(got, c)


# --------------------------------------------------------------------------- read and update (COUSR02C)


def test_read_found_and_not_found(venv, carddemo, tmp_path):
    found, missing = case("COUSR02C", "enter-found"), case("COUSR02C", "enter-not-found")
    got = run_api(venv, carddemo, tmp_path, seeded(found) + f"""
out["found"] = api.get("/users/{found["request"]["map_input"]["USRIDIN"]}", headers=A).json()
out["missing"] = api.get("/users/{missing["request"]["map_input"]["USRIDIN"]}", headers=A).json()
""")
    mo = found["expect"]["map_output"]
    assert got["found"] == {"message": message(found), "first_name": mo["FNAME"], "last_name": mo["LNAME"],
                            "user_type": mo["USRTYPE"]}
    assert "version" not in got["found"]          # R11: COUSR02C keeps nothing between its show and its update
    assert got["missing"]["message"] == message(missing)


def _update(c):
    mi = c["request"]["map_input"]
    return mi["USRIDIN"], json.dumps({"sec_usr_fname": mi["FNAME"], "sec_usr_lname": mi["LNAME"],
                                      "sec_usr_pwd": mi["PASSWD"], "sec_usr_type": mi["USRTYPE"]})


def test_update_found_not_found_and_no_change(venv, carddemo, tmp_path):
    for name in ("pf5-update", "pf5-not-found", "pf5-no-change"):
        c = case("COUSR02C", name)
        key, body = _update(c)
        got = run_api(venv, carddemo, tmp_path / name, seeded(c) + f"""
r = api.put("/users/{key}", headers=A, json={body})
out["r"] = [r.status_code, r.json()]
""" + stored(c))
        assert got["r"] == [200, {"message": message(c)}], name
        same_rows(got, c)


def test_update_with_an_empty_password_keeps_the_current_one(venv, carddemo, tmp_path):
    """The declared exception: the update form shows the password empty; empty keeps the stored hash (the program
    is given the placeholder, so it finds the password unchanged), a new value replaces it (hashed). pf5-update's
    change of last name, its password left empty."""
    c = case("COUSR02C", "pf5-update")
    key, body = _update(c)
    empty = {**json.loads(body), "sec_usr_pwd": ""}
    got = run_api(venv, carddemo, tmp_path, seeded(c) + f"""
r = api.put("/users/{key}", headers=A, json={json.dumps(empty)})
out["r"] = [r.status_code, r.json()]
""" + stored(c) + f"""
r = api.put("/users/{key}", headers=A, json={json.dumps({**empty, "sec_usr_pwd": "NEWPASS"})})
out["new"] = [r.status_code, password_ok({USERS!r}, {key!r}, "NEWPASS")]
""")
    assert got["r"] == [200, {"message": message(c)}]
    same_rows(got, c)                              # the stored password still verifies
    assert got["new"] == [200, True]


# --------------------------------------------------------------------------- delete (COUSR03C)


def test_delete_ok_and_not_found(venv, carddemo, tmp_path):
    for name in ("pf5-delete", "pf5-not-found"):
        c = case("COUSR03C", name)
        got = run_api(venv, carddemo, tmp_path / name, seeded(c) + f"""
r = api.delete("/users/{c["request"]["map_input"]["USRIDIN"]}", headers=A)
out["r"] = [r.status_code, r.json()]
""" + stored(c))
        assert got["r"] == [200, {"message": message(c)}], name
        same_rows(got, c)


# --------------------------------------------------------------------------- the order list (no login)

ORDERS = [{"ORD-KEY": "A1", "ORD-TEXT": "FIRST ORDER"}, {"ORD-KEY": "B2", "ORD-TEXT": "SECOND ORDER"},
          {"ORD-KEY": "C3", "ORD-TEXT": "THIRD ORDER"}]


def test_order_app_pages_open_without_a_token(venv, orders, tmp_path):
    """No login form: the operation runs with the tab's session id and no token; ORDLIST browses the orders and
    writes its count to the extrapartition queue OLOG (kept with the session's queues), as its written case
    browse-three-orders expects, then transfers to ORDMENU, which the converted project does not hold (the task
    ends there)."""
    got = run_api(venv, orders, tmp_path, f"""
seed("file:ORDERS", "ORD-KEY", {json.dumps(ORDERS)})
r = api.post("/orders/count", headers={{"X-Session-Id": "tab-1"}})
out["r"] = [r.status_code, r.json()]
out["olog"] = [x.decode("latin-1") for x in api.app.state.adapter.sessions.get("tab-1")["written"]["OLOG"]]
r = api.post("/orders/count", headers={{"X-Session-Id": "tab-1", "Authorization": "Bearer nonsense"}})
out["token_ignored"] = r.status_code
r = api.post("/orders/count")
out["no_session"] = [r.status_code, r.json()["code"]]
""")
    assert got["r"] == [200, {}]
    assert got["olog"] == ["ORDERS LISTED0003"]
    assert got["token_ignored"] == 200
    assert got["no_session"] == [400, "invalid_request"]


def test_a_command_the_translation_refuses_is_an_error_naming_it(venv, orders, tmp_path):
    """An empty ORDERS: STARTBR is NOTFND and ORDLIST reaches its DUMP TRANSACTION, a command the translation does
    not run (resources.json not_available): the request is refused with the runtime refusal's kind (422), never a
    silent success."""
    got = run_api(venv, orders, tmp_path, """
r = api.post("/orders/count", headers={"X-Session-Id": "tab-1"})
out["r"] = [r.status_code, r.json()]
""")
    status, body = got["r"]
    assert status == 422 and body["code"].startswith("Refused") and "DUMP TRANSACTION" in body["message"].upper()


def test_an_operation_whose_commarea_cannot_be_placed_answers_500_and_the_others_serve(venv, carddemo, tmp_path):
    """The account update keeps its own COMMAREA area after the shared one (DFHCOMMAREA(LENGTH OF ... + 1:)), which
    the adapter does not place yet: that operation answers 500 naming the fields, the start is not stopped and the
    users' operations serve (the adapter on accounts is slice 2's next step)."""
    c = case("COUSR00C", "first-entry")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + """
r = api.get("/accounts/00000000001/read_for_update", headers=U)
out["update_read"] = [r.status_code, r.json()]
out["users"] = api.get("/users", headers=A).status_code
""")
    status, body = got["update_read"]
    assert status == 500 and body["code"] == "internal_error" and "COACTUPC" in body["message"], body
    assert "ACUP-OLD-ACCT-ID-X" in body["message"]
    assert got["users"] == 200


def test_the_account_view_returns_the_programs_message_and_information_line(venv, carddemo, tmp_path):
    """S14: COACTVWC (the account view, offered to the regular role) runs: an account in no cross-reference record
    gets the program's message (COACTVWC case enter-not-in-xref) and its information line."""
    c = case("COUSR00C", "first-entry")
    v = json.loads((CARDDEMO_CASES / "COACTVWC" / "enter-not-in-xref" / "case.json").read_text())
    got = run_api(venv, carddemo, tmp_path, seeded(c) + """
r = api.get("/accounts/00000000099", headers=U)
out["view"] = [r.status_code, r.json()]
""")
    status, body = got["view"]
    mo = v["expect"]["map_output"]
    assert status == 200, body
    assert body["message"] == mo["ERRMSG"].rstrip(" ") and body["info_message"] == mo["INFOMSG"].rstrip(" ")


def test_a_bad_token_never_runs_an_account_operation(venv, carddemo, tmp_path):
    """A tampered or expired token on an operation the regular role holds is 401; the program never runs."""
    c = case("COUSR00C", "first-entry")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + """
import jwt, time
KEY = settings.key("jwt")
now = int(time.time())
good = {"user_id": "USER0001", "role": "U", "session_id": "s1", "iat": now, "exp": now + 600, "iss": auth.ISSUER}
expired = jwt.encode({**good, "iat": now - 7200, "exp": now - 3600}, KEY, algorithm="HS256")
tampered = U["Authorization"][:-2] + "AA"
out["expired"] = [api.get("/accounts/00000000001", headers={"Authorization": "Bearer " + expired}).status_code]
out["tampered"] = [api.get("/accounts/00000000001", headers={"Authorization": tampered}).status_code,
                   api.put("/accounts/00000000001", headers={"Authorization": tampered}, json={}).status_code]
""")
    assert got["expired"] == [401] and got["tampered"] == [401, 401]


def test_card_operations_whose_commarea_cannot_be_placed_answer_500(venv, carddemo, tmp_path):
    """S11 on the card programs: the list keeps its paging keys and the update its fetched values in their own
    COMMAREA area after the shared one (DFHCOMMAREA(LENGTH OF ... + 1:)), which the adapter does not place yet: those
    operations answer 500 naming the fields, and the start is not stopped (Task 6 places the area)."""
    c = case("COUSR00C", "first-entry")
    got = run_api(venv, carddemo, tmp_path, seeded(c) + """
r = api.get("/cards", headers=U)
out["list"] = [r.status_code, r.json()]
r = api.get("/cards/4000000000000001/read_for_update", headers=U, params={"acctsid": "00000000001"})
out["update_read"] = [r.status_code, r.json()]
out["users"] = api.get("/users", headers=A).status_code
out["admin_cards"] = api.get("/cards", headers=A).status_code
""")
    status, body = got["list"]
    assert status == 500 and body["code"] == "internal_error" and "COCRDLIC" in body["message"], body
    assert "WS-CA-NEXT-PAGE-IND" in body["message"]
    status, body = got["update_read"]
    assert status == 500 and "COCRDUPC" in body["message"] and "CCUP-OLD-ACCTID" in body["message"], body
    assert got["users"] == 200
    assert got["admin_cards"] == 403                     # S3: the admin menu offers no card program
