"""Slice 2's API on CardDemo's accounts and cards, through the generated backend and its adapter running the converted
programs (conftest.CARDDEMO_PY, read-only, copied): COACTVWC (account view), COACTUPC (account update), COCRDLIC (card
list), COCRDSLC (card view), COCRDUPC (card update).

Each test is derived from the written cases of those programs (codemap-java oracle/cases/carddemo,
conftest.CARDDEMO_CASES), as test_slice1_api.py is (R2): the case's `stores.before` rows are seeded (an
alternate-index path's rows into its base table, the path then checked), the operation whose conversation ends on the
case's exchange runs with the case's typed values (as a client sends them: the operation's request fields, from the
map fields its exchanges type), and the case's message, information line and rows after (`stores.after`, else
`before`) are expected. An update's earlier exchange (the changes, before the save key) is checked through its
confirmation (C1): the save runs only when the program showed it. An update runs after the read that gives its
version token, over the stores the program's fetch case holds; the case's own `before` rows then stand for what
changed meanwhile (the concurrent change, the record gone).

Cases no operation of the design runs (the first entry and the entry from a menu show an empty form; PF3 goes back,
other keys are dropped from the forms; the list's selection checks are replaced by row actions; a state the API never
sends) are listed with the reason in SKIPPED_CASES and accounted for by test_every_written_case_is_run_or_explained.
"""
import base64
import json
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import yaml

from conftest import CARDDEMO_CASES, DESIGNS, case, run_api

DESIGN = DESIGNS["carddemo"]
RESOURCES = json.loads((DESIGN / "resources.json").read_text())
ENTITIES = json.loads((DESIGN / "entities.json").read_text())
AUTH = json.loads((DESIGN / "auth.json").read_text())
OPENAPI = yaml.safe_load((DESIGN / "openapi.yaml").read_text())
PATHS = {s for e in ENTITIES["entities"] for s in [p["store"] for p in e.get("paths") or []]}

PROGRAMS = ("COACTVWC", "COACTUPC", "COCRDLIC", "COCRDSLC", "COCRDUPC")
# every written case of the five programs, with the test that runs it or why no operation of the design does
NOT_RUN = {
    "first-entry": "the program's first entry (no COMMAREA) shows its empty form: the client shows the form",
    "from-menu": "the entry from a menu (CARDDEMO-COMMAREA only) shows the empty form: the client shows the form",
    "other-key": "a key the program maps to ENTER is no key of the form (answered does: null)",
    "pf3": "PF3 goes back to the calling program: the client's back key",
    "pf3-to-caller": "PF3 goes back to the calling program: the client's back key",
    "pf3-to-menu": "PF3 goes back to the menu: the client's back key",
    "pf3-to-list": "PF3 goes back to the list: the client's back key",
    "unexpected-context": "a COMMAREA context the API never sends (each exchange's state is the design's)",
    "after-update": "the entry after a finished update starts a new search: the API is stateless, the client shows "
                    "the form again",
    "after-update-new-search": "the entry after a finished update starts a new search: the client shows the form",
    "after-update-to-list": "the transfer back to the list after an update: the client's navigation",
}
NOT_RUN_LIST = {
    "enter-invalid-action": "the selection column is row actions (S and U only, one row per button): the program "
                            "cannot be sent another value (Task 5, cocrdlic_8 dropped)",
    "enter-two-selections": "one button is one row: two selections cannot be sent (Task 5, cocrdlic_7 dropped)",
    "enter-select-view": "the row action S opens the card view with the row's account and card (fill): "
                         "COCRDSLC from-list",
    "enter-select-update": "the row action U opens the card update with the row's account and card (fill): "
                           "COCRDUPC from-list",
    "pf7-first-page": "the first page has no previous cursor (S17): PF7 on it is never sent",
    "pf8-last-page": "the last page has no next cursor (the program's end flag, C5): PF8 on it is never sent",
}
SKIPPED_CASES = {(p, n): why for p in PROGRAMS for n, why in NOT_RUN.items()}
SKIPPED_CASES.update({("COCRDLIC", n): why for n, why in NOT_RUN_LIST.items()})
RUN = {
    ("COACTVWC", n): "test_account_view_cases" for n in
    ("enter-blank", "enter-cust-not-found", "enter-found", "enter-not-in-master", "enter-zero")}
RUN.update({("COACTVWC", "enter-not-in-xref"): "test_account_not_in_xref_gets_the_programs_message",
            ("COACTUPC", "enter-not-in-xref"): "test_account_not_in_xref_gets_the_programs_message"})
RUN.update({("COACTUPC", n): "test_account_update_read_cases" for n in ("enter-fetch", "enter-zero-account",
                                                                          "pf12-cancel")})
RUN.update({("COACTUPC", n): "test_account_update_cases" for n in ("pf5-update", "enter-changes",
                                                                     "enter-invalid-status", "enter-no-change")})
RUN.update({("COACTUPC", "pf5-changed-by-other"):
            "test_update_after_concurrent_change_gets_the_programs_message_on_a_real_program",
            ("COACTUPC", "pf5-lock-error"): "test_update_when_the_record_is_locked_gets_the_programs_message",
            ("COCRDUPC", "pf5-lock-error"): "test_update_when_the_record_is_locked_gets_the_programs_message"})
RUN.update({("COCRDLIC", n): "test_card_list_cases" for n in ("enter-account-filter", "enter-no-records",
                                                                "pf8-next-page", "pf7-previous-page")})
RUN.update({("COCRDSLC", n): "test_card_view_cases" for n in ("enter-blank", "enter-found", "enter-no-card",
                                                                "enter-not-found", "enter-zero-account",
                                                                "from-list")})
RUN.update({("COCRDUPC", n): "test_card_update_read_cases" for n in ("enter-blank-keys", "enter-fetch",
                                                                       "enter-not-found", "from-list",
                                                                       "pf12-cancel")})
RUN.update({("COCRDUPC", n): "test_card_update_cases" for n in ("pf5-update", "enter-changes",
                                                                  "enter-invalid-month", "enter-no-change",
                                                                  "pf5-changed-by-other")})

U_CLAIMS = {"user_id": "USER0001", "role": "U"}
A_CLAIMS = {"user_id": "ADMIN001", "role": "A"}

PRELUDE = f"""
U = {{"Authorization": "Bearer " + auth.issue({U_CLAIMS!r}, "tab-u")}}
A = {{"Authorization": "Bearer " + auth.issue({A_CLAIMS!r}, "tab-a")}}
_E = {ENTITIES['entities']!r}


def seed_all(stores):
    '''A case's stores: an alternate-index path's rows go into its base table (the path is then checked against it).'''
    for s, v in stores.items():
        base = next((e for e in _E if s in [p["store"] for p in e.get("paths") or []]), None)
        if base is not None and base["store"] not in stores:
            col = next(c for c in base["columns"] if c["name"] == base["primary_key"][0])
            seed(base["store"], col["field"].split("#", 1)[1], v.get("before") or [])
    seed_case(stores)


def clear(stores):
    '''The tables of a case's stores emptied (a path's: its base table's).'''
    with _Session(_schema.engine()) as s:
        for st in stores:
            e = _ents[st]
            s.execute(_sa.delete(e.table))
        s.commit()


def stored(stores):
    return {{s: rows(s) for s in stores if not isinstance(_ents.get(s), _schema.PathEntity)}}
"""


# --------------------------------------------------------------------------- the API call a case stands for

def operation(ref):
    name, op = ref.split(".")
    res = next(r for r in RESOURCES["resources"] if r["name"] == name)
    return next(o for o in res["operations"] if o["name"] == op)


def route(ref):
    for path, item in OPENAPI["paths"].items():
        for method, o in item.items():
            if isinstance(o, dict) and o.get("x-operation") == ref:
                return method, path, o
    raise AssertionError(f"no route for {ref}")


def call(ref, mi, extra=None):
    """(method, url, query, body) of the request a client sends for a case's typed values `mi` (map field ->
    text): each request field the operation's first exchange types into a map field gets that field's value (a
    value the case does not type is not sent); the key goes in the path (a blank one as a space)."""
    method, path, o = route(ref)
    typed = {f["from"].split(".", 1)[1]: f["map_field"]
             for f in operation(ref)["conversation"]["exchanges"][0]["fields_from"] if f["from"].startswith("request.")}

    def value(rf):
        return mi.get(typed[rf]) if rf in typed else None
    url, query, body = path, {}, {}
    for p in o.get("parameters") or []:
        if "name" not in p:
            continue
        v = value(p.get("x-request-field"))
        if p["in"] == "path":
            url = url.replace("{" + p["name"] + "}", quote(v if v else " ", safe=""))
        elif v is not None:
            query[p["name"]] = v
    if "requestBody" in o:
        for name, sch in o["requestBody"]["content"]["application/json"]["schema"]["properties"].items():
            v = value(sch.get("x-request-field"))
            if v is not None:
                body[name] = v
    body.update(extra or {})
    return method, url, query, body


def send(var, ref, mi, headers="U", version=None):
    """Body lines: the case's request sent, its [status, json] in out[var]."""
    method, url, query, body = call(ref, mi)
    if version:
        body_src = f"dict({json.dumps(body)}, version={version})"
    else:
        body_src = json.dumps(body)
    kw = f"params={json.dumps(query)}" + (f", json={body_src}" if method in ("put", "post") else "")
    return f"""
r = api.{method}({url!r}, headers={headers}, {kw})
out[{var!r}] = [r.status_code, r.json()]
"""


def response_props(ref):
    _, _, o = route(ref)
    return o["responses"]["200"]["content"]["application/json"]["schema"]["properties"]


def shown(ref, body):
    """A response's values as the screen shows them (a bytes field's base64 decoded)."""
    props = response_props(ref)
    out = {}
    for k, v in body.items():
        if isinstance(v, str) and props.get(k, {}).get("contentEncoding") == "base64":
            v = base64.b64decode(v).decode("latin-1")
        out[k] = v
    return out


def mo(c):
    return c["expect"].get("map_output") or {}


def text(v):
    return None if v is None else v.rstrip(" ")


def same_screen(ref, body, c, fields=True):
    """The program's message, its information line and (fields=True) the shown fields the response holds are the
    case's screen."""
    m = mo(c)
    op = operation(ref)
    res = op["conversation"]["result"]
    body = shown(ref, body)
    assert body["message"] == text(m.get(res["message"])), (c["program"], body["message"], m.get(res["message"]))
    assert body["info_message"] == text(m.get(res["info_message"])), (body["info_message"], m.get("INFOMSG"))
    if fields:
        for f in res.get("fields") or []:
            if f["to"] in body:
                assert text(body[f["to"]]) == (text(m.get(f["map_field"])) or ""), (f, body[f["to"]])


def same_value(a, b):
    if text(a) == text(b):
        return True
    try:
        return Decimal(a) == Decimal(b)
    except (InvalidOperation, TypeError):
        return False


def same_rows(got, stores, which="after"):
    """The tables hold the case's rows after (else before), every field the case names."""
    for s, v in stores.items():
        if s in PATHS:
            continue
        want = v.get(which) if v.get(which) is not None else v.get("before") or []
        have = got[s]
        assert len(have) == len(want), (s, have, want)
        key = next(iter(want[0])) if want else None
        for w in want:
            h = next((h for h in have if same_value(h[key], w[key])), None)
            assert h is not None, (s, w)
            bad = {k: (h.get(k), x) for k, x in w.items() if not same_value(h.get(k), x)}
            assert not bad, (s, w[key], bad)


def program_rows(c):
    """The card list's rows the case's screen shows: (account, card, status)."""
    m = mo(c)
    return [(m[f"ACCTNO{i}"], m[f"CRDNUM{i}"], m[f"CRDSTS{i}"]) for i in range(1, 8) if m.get(f"CRDNUM{i}")]


def rows_of(body):
    return [(r["account_id"], r["card_number"], r["active"]) for r in body["rows"]]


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


# --------------------------------------------------------------------------- the account view (COACTVWC)


def test_account_view_cases(venv, carddemo, tmp_path):
    for name in ("enter-blank", "enter-cust-not-found", "enter-found", "enter-not-in-master", "enter-zero"):
        c = case("COACTVWC", name)
        got = run_api(venv, carddemo, tmp_path / name, PRELUDE + f"""
seed_all({json.dumps(c.get("stores") or {})})
""" + send("r", "accounts.read", c["request"]["map_input"]) + f"""
out["stored"] = stored({json.dumps(list(c.get("stores") or {}))})
""")
        status, body = got["r"]
        assert status == 200, (name, body)
        same_screen("accounts.read", body, c, fields=name == "enter-found")
        same_rows(got["stored"], c.get("stores") or {})


def test_account_not_in_xref_gets_the_programs_message(venv, carddemo, tmp_path):
    """Review Focus 3: an account with no record in the cross-reference (read through its alternate-index path):
    the view and the update's read answer the program's own message (COACTVWC and COACTUPC enter-not-in-xref)."""
    view, upd = case("COACTVWC", "enter-not-in-xref"), case("COACTUPC", "enter-not-in-xref")
    got = run_api(venv, carddemo, tmp_path, PRELUDE + f"""
seed_all({json.dumps(view["stores"])})
""" + send("view", "accounts.read", view["request"]["map_input"])
        + send("upd", "accounts.read_for_update", upd["request"]["map_input"]))
    assert got["view"][0] == 200 and got["upd"][0] == 200
    same_screen("accounts.read", got["view"][1], view, fields=False)
    same_screen("accounts.read_for_update", got["upd"][1], upd, fields=False)
    assert "not found in Cross ref file" in got["view"][1]["message"]
    assert "version" in got["upd"][1]               # every read for update gives one; the update replays it


# --------------------------------------------------------------------------- the account update (COACTUPC)


def test_account_update_read_cases(venv, carddemo, tmp_path):
    """The read for update shows the account and its customer for changes (enter-fetch), or the program's message
    (enter-zero-account). PF12 (cancel) re-runs that read: pf12-cancel's screen is the fetched one."""
    fetch = case("COACTUPC", "enter-fetch")
    for name in ("enter-fetch", "enter-zero-account", "pf12-cancel"):
        c = case("COACTUPC", name)
        stores = c.get("stores") or fetch["stores"]
        got = run_api(venv, carddemo, tmp_path / name, PRELUDE + f"""
seed_all({json.dumps(stores)})
""" + send("r", "accounts.read_for_update", c["request"]["map_input"]) + f"""
out["stored"] = stored({json.dumps(list(stores))})
""")
        status, body = got["r"]
        assert status == 200, (name, body)
        same_screen("accounts.read_for_update", body, c, fields=name != "enter-zero-account")
        same_rows(got["stored"], stores)


def update_body(prog, ref_read, ref_update, c, then=""):
    """Body lines: the program's fetch case's stores seeded and read for update (its version token kept), then the
    case's own `before` rows put in place of them (what changed meanwhile; none: as fetched), `then`, and the case's
    typed values sent as the update with that version."""
    fetch = case(prog, "enter-fetch")
    key_call = call(ref_read, fetch["request"]["map_input"])
    return PRELUDE + f"""
seed_all({json.dumps(fetch["stores"])})
r = api.get({key_call[1]!r}, headers=U, params={json.dumps(key_call[2])})
out["read"] = r.status_code
V = r.json()["version"]
""" + (f"""
clear({json.dumps(list(c["stores"]))})
seed_all({json.dumps(c["stores"])})
""" if c.get("stores") else "") + then + send("r", ref_update, c["request"]["map_input"], version="V") + f"""
out["stored"] = stored({json.dumps(list(c.get("stores") or fetch["stores"]))})
"""


def test_account_update_cases(venv, carddemo, tmp_path):
    """C1: one PUT runs the changes exchange (ENTER) and, when the program shows its confirmation ("Changes
    validated.Press F5 to save", enter-changes), the save (PF5) in one task chain (R27). pf5-update: the account and
    its customer are rewritten as the case expects (C3: both stores), with the program's information line (S14).
    A change the program's own checks refuse (enter-invalid-status) or no change at all (enter-no-change): 422
    not_confirmed with the program's message, nothing written."""
    fetch = case("COACTUPC", "enter-fetch")
    for name in ("pf5-update", "enter-changes", "enter-invalid-status", "enter-no-change"):
        c = case("COACTUPC", name)
        got = run_api(venv, carddemo, tmp_path / name,
                      update_body("COACTUPC", "accounts.read_for_update", "accounts.update", c))
        assert got["read"] == 200
        status, body = got["r"]
        if name == "pf5-update":
            assert status == 200, body
            same_screen("accounts.update", body, c)
            assert body["info_message"] == "Changes committed to database"          # S14
            same_rows(got["stored"], c["stores"])
        elif name == "enter-changes":
            # the confirmation the first exchange checks is the case's information line; the save then ran
            confirm = next(x for x in operation("accounts.update")["conversation"]["exchanges"] if x.get("confirms"))
            text_ = next(m["text"] for m in RESOURCES["messages"] if m["id"] == confirm["confirm_message"]["id"])
            assert text(mo(c)[confirm["confirm_message"]["map_field"]]) == text_.rstrip(" ")
            assert status == 200 and body["info_message"] == "Changes committed to database", body
        else:
            assert [status, body] == [422, {"code": "not_confirmed", "message": text(mo(c)["ERRMSG"])}], name
            same_rows(got["stored"], fetch["stores"])


def test_update_after_concurrent_change_gets_the_programs_message_on_a_real_program(venv, carddemo, tmp_path):
    """Review Focus 1: the account changed by someone else between the read and the save (pf5-changed-by-other: the
    balance is 1300.00, the version holds 1250.75): the program's own "changed" message, nothing written; the card
    update the same (COCRDUPC pf5-changed-by-other)."""
    for prog, res in (("COACTUPC", "accounts"), ("COCRDUPC", "cards")):
        c = case(prog, "pf5-changed-by-other")
        got = run_api(venv, carddemo, tmp_path / prog,
                      update_body(prog, f"{res}.read_for_update", f"{res}.update", c))
        status, body = got["r"]
        assert status == 200, body
        same_screen(f"{res}.update", body, c, fields=False)
        assert body["message"].startswith("Record changed by some one else")
        same_rows(got["stored"], c["stores"], which="before")


def test_update_when_the_record_is_locked_gets_the_programs_message(venv, carddemo, tmp_path):
    """Review Focus 2: the READ UPDATE at save time fails (pf5-lock-error: the record is gone, NOTFND): the program's
    lock message comes back with its information line, as a program that stayed on its screen (200), nothing
    written, no abend (COACTUPC and COCRDUPC)."""
    for prog, res in (("COACTUPC", "accounts"), ("COCRDUPC", "cards")):
        c = case(prog, "pf5-lock-error")
        got = run_api(venv, carddemo, tmp_path / prog,
                      update_body(prog, f"{res}.read_for_update", f"{res}.update", c))
        status, body = got["r"]
        assert status == 200, body
        same_screen(f"{res}.update", body, c, fields=False)
        assert body["message"].startswith("Could not lock")
        same_rows(got["stored"], c["stores"], which="before")


def test_bad_amount_reaches_the_program(venv, carddemo, tmp_path):
    """Review Focus 4: a client that skips its rules sends a credit limit that is no amount: the value reaches the
    program as typed (R40: no server-side data-entry validation, never a 400 of the request's shape) and the program's
    own message comes back, 422 not_confirmed, nothing written."""
    c = case("COACTUPC", "pf5-update")
    fetch = case("COACTUPC", "enter-fetch")
    mi = dict(c["request"]["map_input"], ACRDLIM="12,34x.5")
    bad = dict(c, stores={}, request=dict(c["request"], map_input=mi))
    got = run_api(venv, carddemo, tmp_path, update_body("COACTUPC", "accounts.read_for_update", "accounts.update",
                                                        bad))
    status, body = got["r"]
    assert status == 422 and body["code"] == "not_confirmed", body
    texts = {m["text"].rstrip(" ") for m in RESOURCES["messages"] if m["program"] == "prog:COACTUPC"}
    assert "Credit Limit" in body["message"] and body["message"] not in ("", None), body
    assert any(t.replace("{WS-EDIT-VARIABLE-NAME}", "Credit Limit") == body["message"] for t in texts), body
    same_rows(got["stored"], fetch["stores"])


# --------------------------------------------------------------------------- the card list (COCRDLIC)


def test_card_list_cases(venv, carddemo, tmp_path):
    """The first page (first-entry's rows), the next one (pf8-next-page: the last two cards, "NO MORE RECORDS TO
    SHOW"), back to the first (pf7-previous-page: the program's own "NO PREVIOUS PAGES TO DISPLAY", no previous
    cursor: S17); typed filters (C4) go in through the exchange's fields (enter-account-filter, enter-no-records): the
    program filters."""
    first, nxt, prev = case("COCRDLIC", "first-entry"), case("COCRDLIC", "pf8-next-page"), \
        case("COCRDLIC", "pf7-previous-page")
    flt, none = case("COCRDLIC", "enter-account-filter"), case("COCRDLIC", "enter-no-records")
    got = run_api(venv, carddemo, tmp_path, PRELUDE + f"""
seed_all({json.dumps(first["stores"])})
p1 = api.get("/cards", headers=U)
out["p1"] = [p1.status_code, p1.json()]
p2 = api.get("/cards", headers=U, params={{"cursor": p1.json()["next_cursor"]}})
out["p2"] = [p2.status_code, p2.json()]
p3 = api.get("/cards", headers=U, params={{"cursor": p2.json()["previous_cursor"]}})
out["p3"] = [p3.status_code, p3.json()]
""" + send("flt", "cards.list", flt["request"]["map_input"]) + send("none", "cards.list", none["request"]["map_input"])
        + f"""
out["stored"] = stored({json.dumps(list(first["stores"]))})
""")
    for page, c in (("p1", first), ("p2", nxt), ("p3", prev), ("flt", flt), ("none", none)):
        status, body = got[page]
        assert status == 200, (page, body)
        assert rows_of(body) == program_rows(c), page
        same_screen("cards.list", body, c, fields=False)
    assert got["p1"][1]["previous_cursor"] is None and got["p1"][1]["next_cursor"]
    assert got["p2"][1]["next_cursor"] is None and got["p2"][1]["previous_cursor"]
    assert got["p3"][1]["previous_cursor"] is None and got["p3"][1]["next_cursor"]         # back on the first page
    assert got["flt"][1]["next_cursor"] is None and got["flt"][1]["previous_cursor"] is None
    same_rows(got["stored"], first["stores"])


def test_card_list_ends_when_the_program_says_so(venv, carddemo, tmp_path):
    """S17 / C5: exactly 7 cards (one full page): the program sets its end-of-list flag (CA-NEXT-PAGE-NOT-EXISTS,
    paging.end_when) and the first page has no next cursor, where the short-page rule would offer one."""
    c = case("COCRDLIC", "first-entry")
    seven = dict(c["stores"])
    seven["file:CARDDAT"] = dict(seven["file:CARDDAT"], before=seven["file:CARDDAT"]["before"][:7])
    got = run_api(venv, carddemo, tmp_path, PRELUDE + f"""
seed_all({json.dumps(seven)})
p1 = api.get("/cards", headers=U)
out["p1"] = [p1.status_code, len(p1.json()["rows"]), p1.json()["next_cursor"], p1.json()["previous_cursor"]]
""")
    assert got["p1"] == [200, 7, None, None]
    flag = operation("cards.list")["paging"]["end_when"]
    assert flag["field"].endswith("#WS-CA-NEXT-PAGE-IND") and flag["values"] == ["\u0000"]


def test_a_filtered_card_list_pages_both_ways(venv, carddemo, tmp_path):
    """C5 / C4: a list started from a typed account (9 cards of that account, 3 of another between them) pages next
    and back with the filter kept in its cursor keys: page 2 holds the account's last 2 cards, page 2 has a previous
    cursor, and back on page 1 the account's first 7 cards again with no previous cursor (S17); the other account's
    cards never show."""
    c = case("COCRDLIC", "first-entry")
    tpl = c["stores"]["file:CARDDAT"]["before"][0]
    mine, other = "00000000007", "00000000008"
    cards = [dict(tpl, **{"CARD-NUM": f"41000000000000{n:02d}", "CARD-ACCT-ID": other if n in (3, 6, 9) else mine})
             for n in range(1, 13)]
    stores = {"file:CARDDAT": {"key": "CARD-NUM", "before": cards}}
    want = [x["CARD-NUM"] for x in cards if x["CARD-ACCT-ID"] == mine]
    got = run_api(venv, carddemo, tmp_path, PRELUDE + f"""
seed_all({json.dumps(stores)})
p1 = api.get("/cards", headers=U, params={{"acctsid": {mine!r}}})
out["p1"] = [p1.status_code, p1.json()]
p2 = api.get("/cards", headers=U, params={{"cursor": p1.json()["next_cursor"]}})
out["p2"] = [p2.status_code, p2.json()]
p3 = api.get("/cards", headers=U, params={{"cursor": p2.json()["previous_cursor"]}})
out["p3"] = [p3.status_code, p3.json()]
""")
    for page in ("p1", "p2", "p3"):
        assert got[page][0] == 200, got[page]
        assert {r["account_id"] for r in got[page][1]["rows"]} == {mine}, page
    cards_of = {p: [r["card_number"] for r in got[p][1]["rows"]] for p in ("p1", "p2", "p3")}
    assert cards_of["p1"] == want[:7] and cards_of["p2"] == want[7:] and cards_of["p3"] == want[:7]
    assert got["p1"][1]["previous_cursor"] is None and got["p1"][1]["next_cursor"]
    assert got["p2"][1]["previous_cursor"] and got["p2"][1]["next_cursor"] is None
    assert got["p3"][1]["previous_cursor"] is None and got["p3"][1]["next_cursor"]


def test_card_list_as_a_regular_user_follows_the_program(venv, carddemo, tmp_path):
    """Review Focus 5: a regular user's list is what COCRDLIC shows that user. COCRDLIC filters by the typed account
    and card only (9500-FILTER-RECORDS on FLG-ACCTFILTER-ISVALID / FLG-CARDFILTER-ISVALID, set from the typed inputs
    in 2210/2220); it never reads CDEMO-USER-ID or CDEMO-USER-TYPE and SETs CDEMO-USRTYP-USER itself, while the
    backend re-applies the JWT's claims after the state (R38). So the regular user sees every card (first-entry's
    rows), filtered only by what they type (enter-account-filter's); the admin role is offered no card form (403)."""
    first, flt = case("COCRDLIC", "first-entry"), case("COCRDLIC", "enter-account-filter")
    got = run_api(venv, carddemo, tmp_path, PRELUDE + f"""
seed_all({json.dumps(first["stores"])})
""" + send("all", "cards.list", {}) + send("flt", "cards.list", flt["request"]["map_input"])
        + send("admin", "cards.list", {}, headers="A"))
    assert got["all"][0] == 200 and rows_of(got["all"][1]) == program_rows(first)
    assert got["flt"][0] == 200 and rows_of(got["flt"][1]) == program_rows(flt)
    assert {r[0] for r in program_rows(flt)} == {flt["request"]["map_input"]["ACCTSID"]}
    assert got["admin"][0] == 403


# --------------------------------------------------------------------------- the card view (COCRDSLC)


def test_card_view_cases(venv, carddemo, tmp_path):
    """The view reads a card by the account and card typed; from-list is the list's row action S, which types the
    row's account and card (S18 fill) and so is the same read of that row."""
    stores = case("COCRDSLC", "enter-found")["stores"]
    for name in ("enter-blank", "enter-found", "enter-no-card", "enter-not-found", "enter-zero-account",
                 "from-list"):
        c = case("COCRDSLC", name)
        mi = c["request"]["map_input"] or {k: mo(c)[k] for k in ("ACCTSID", "CARDSID")}
        got = run_api(venv, carddemo, tmp_path / name, PRELUDE + f"""
seed_all({json.dumps(stores)})
""" + send("r", "cards.read", mi) + f"""
out["stored"] = stored({json.dumps(list(stores))})
""")
        status, body = got["r"]
        assert status == 200, (name, body)
        same_screen("cards.read", body, c, fields=name in ("enter-found", "from-list"))
        same_rows(got["stored"], stores)


# --------------------------------------------------------------------------- the card update (COCRDUPC)


def test_card_update_read_cases(venv, carddemo, tmp_path):
    """The read for update (enter-fetch, enter-not-found, enter-blank-keys); from-list is the row action U (fill);
    PF12 (cancel) re-runs this read (pf12-cancel)."""
    stores = case("COCRDUPC", "enter-fetch")["stores"]
    for name in ("enter-blank-keys", "enter-fetch", "enter-not-found", "from-list", "pf12-cancel"):
        c = case("COCRDUPC", name)
        mi = c["request"]["map_input"] or {k: mo(c)[k] for k in ("ACCTSID", "CARDSID")}
        got = run_api(venv, carddemo, tmp_path / name, PRELUDE + f"""
seed_all({json.dumps(stores)})
""" + send("r", "cards.read_for_update", mi) + f"""
out["stored"] = stored({json.dumps(list(stores))})
""")
        status, body = got["r"]
        assert status == 200, (name, body)
        same_screen("cards.read_for_update", body, c, fields=name in ("enter-fetch", "from-list", "pf12-cancel"))
        same_rows(got["stored"], stores)


def test_card_update_cases(venv, carddemo, tmp_path):
    """C1 on the card: the PUT runs the changes (ENTER: "Changes validated.Press F5 to save", enter-changes) and the
    save (PF5); pf5-update rewrites the card as the case expects; an expiry month the program refuses
    (enter-invalid-month) and no change (enter-no-change) are 422 not_confirmed with the program's message, nothing
    written. S19: the account and the expiry day come from the version token, the PUT carries neither."""
    fetch = case("COCRDUPC", "enter-fetch")
    for name in ("pf5-update", "enter-changes", "enter-invalid-month", "enter-no-change"):
        c = case("COCRDUPC", name)
        got = run_api(venv, carddemo, tmp_path / name,
                      update_body("COCRDUPC", "cards.read_for_update", "cards.update", c))
        assert got["read"] == 200
        status, body = got["r"]
        if name == "pf5-update":
            assert status == 200, body
            same_screen("cards.update", body, c)
            assert body["info_message"] == "Changes committed to database"
            same_rows(got["stored"], c["stores"])
        elif name == "enter-changes":
            assert text(mo(c)["INFOMSG"]) == "Changes validated.Press F5 to save"
            assert status == 200 and body["info_message"] == "Changes committed to database", body
        else:
            assert [status, body] == [422, {"code": "not_confirmed", "message": text(mo(c)["ERRMSG"])}], name
            same_rows(got["stored"], fetch["stores"])
    assert "acctsid" not in route("cards.update")[2]["requestBody"]["content"]["application/json"]["schema"][
        "properties"]


def test_card_update_takes_the_account_from_the_version(venv, carddemo, tmp_path):
    """S19: PUT /cards/{key} carries no account (an unknown field is 400) and a version token that is tampered with,
    or was read for another card, is the slice-1 token error (409), the program never runs: the card is unchanged."""
    c = case("COCRDUPC", "pf5-update")
    fetch = case("COCRDUPC", "enter-fetch")
    method, url, query, body = call("cards.update", c["request"]["map_input"])
    other = url.replace(c["request"]["map_input"]["CARDSID"], "4000000000000002")
    got = run_api(venv, carddemo, tmp_path, PRELUDE + f"""
seed_all({json.dumps(fetch["stores"])})
r = api.get("/cards/{c["request"]["map_input"]["CARDSID"]}/read_for_update", headers=U,
            params={{"acctsid": {c["request"]["map_input"]["ACCTSID"]!r}}})
V = r.json()["version"]
B = {json.dumps(body)}
out["account"] = api.put({url!r}, headers=U, json=dict(B, version=V, acctsid="00000000002")).status_code
out["tampered"] = api.put({url!r}, headers=U, json=dict(B, version=V[:-3] + "AAA")).json()["code"]
out["other"] = api.put({other!r}, headers=U, json=dict(B, version=V)).json()["code"]
out["stored"] = stored({json.dumps(list(fetch["stores"]))})
""")
    assert got["account"] == 400
    assert got["tampered"] == "stale_version" and got["other"] == "stale_version"
    same_rows(got["stored"], fetch["stores"])


# --------------------------------------------------------------------------- access and the start


def test_admin_has_no_account_routes(venv, carddemo, tmp_path):
    """S3 / R12: the role mapping the menus give. The admin menu (COADM01C) offers none of the account and card
    programs, so the admin role holds none of their operations: 403 on every account and card route, the program
    never runs; the regular user's main menu offers them (auth.json access)."""
    access = {a["role"]: a for a in AUTH["access"]}
    ours = [ref for ref in (f"{r['name']}.{o['name']}" for r in RESOURCES["resources"] for o in r["operations"])
            if ref.split(".")[0] in ("accounts", "cards")]
    admin = next(r for r, a in access.items() if "users.list" in a["operations"])
    user = next(r for r in access if r != admin)
    assert not set(ours) & set(access[admin]["operations"]) and set(ours) <= set(access[user]["operations"])
    calls = []
    for ref in ours:
        method, url, query, body = call(ref, {"ACCTSID": "00000000001", "CARDSID": "4000000000000001"})
        if method == "put":
            body["version"] = "x"
        calls.append((ref, method, url, query, body))
    got = run_api(venv, carddemo, tmp_path, PRELUDE + f"""
out["r"] = {{}}
for ref, method, url, query, body in {json.dumps(calls)}:
    kw = {{"params": query}}
    if method in ("put", "post"):
        kw["json"] = body
    out["r"][ref] = getattr(api, method)(url, headers=A, **kw).status_code
""")
    assert got["r"] == {ref: 403 for ref in ours}


def test_a_commarea_that_cannot_be_placed_stops_the_start(venv, carddemo, tmp_path):
    """S11 undone: the account update's own COMMAREA area after the shared one is placed through the design's
    `commareas` (it reads DFHCOMMAREA(LENGTH OF CARDDEMO-COMMAREA + 1:...) into WS-THIS-PROGCOMMAREA); without that
    entry its fields are in no single item of its storage and the backend does not start, naming the operation and
    the fields (fail-fast, as before S11)."""
    got = run_api(venv, carddemo, tmp_path, """
import os, json as j, shutil, pathlib
from adapter.design import Design, DESIGN
from adapter.screen_io import ScreenIO
d = pathlib.Path(os.environ["TMP_DESIGN"])
shutil.copytree(DESIGN, d)
r = j.loads((d / "resources.json").read_text())
r["commareas"] = [c for c in r["commareas"] if c["program"] != "prog:COACTUPC"]
(d / "resources.json").write_text(j.dumps(r))
try:
    ScreenIO(Design(d))
    out["r"] = "started"
except RuntimeError as e:
    out["r"] = str(e)
out["placed"] = ScreenIO().layout("COACTUPC", frozenset({"prog:COACTUPC#ACUP-OLD-ACCT-ID-X",
                                                         "cpy:COCOM01Y#CDEMO-USER-ID"})).place(
    "prog:COACTUPC#ACUP-OLD-ACCT-ID-X").offset
""", env={"TMP_DESIGN": str(tmp_path / "design")})
    assert got["r"].startswith("accounts.") and "COACTUPC" in got["r"] and "ACUP-OLD-ACCT-ID-X" in got["r"], got
    parts = next(c["parts"] for c in RESOURCES["commareas"] if c["program"] == "prog:COACTUPC")
    assert [p["offset"] for p in parts] == [0, 160]
    assert got["placed"] >= 160                      # in the program's own area, after the shared one
