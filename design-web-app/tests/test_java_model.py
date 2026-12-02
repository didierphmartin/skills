"""java_model.py: the read-only query layer over a codemap Java export (web tier, service methods, endpoints,
entities, Bean Validation)."""
import sys

import pytest

from conftest import CAFE, DT7, FIX, JAVA_FIX, PBW, SKILL

sys.path.insert(0, str(SKILL / "scripts"))
import discover  # noqa: E402
import java_model  # noqa: E402

DTP = "cls:com.ibm.websphere.samples.daytrader."
SYN = JAVA_FIX / "synthetic"


def _model(folder):
    return java_model.JavaModel(discover.Export(folder))


def test_source_of():
    assert java_model.source_of(discover.Export(DT7)) == "java"
    assert java_model.source_of(discover.Export(FIX / "carddemo" / "model")) == "cobol"
    merged = discover.Export(DT7)
    merged.units.update(discover.Export(FIX / "carddemo" / "model").units)
    with pytest.raises(discover.InputError) as e:
        java_model.source_of(merged)
    assert f"{e.value.what}: {e.value}" == "model: mixed sources (cobol and java) are not supported"


def test_service_call_through_facade():
    calls = _model(DT7).service_calls(DTP + "web.jsf.TradeAppJSF#register()")
    reg = [c for c in calls if c["routine"].endswith("#register(String,String,String,String,String,String,BigDecimal)")]
    assert len(reg) == 1
    assert reg[0]["routine"] == DTP + "TradeAction#register(String,String,String,String,String,String,BigDecimal)"
    assert reg[0]["interface"] == DTP + "TradeServices#register(String,String,String,String,String,String,BigDecimal)"
    assert reg[0]["line"] == 93 and reg[0]["evidence"] and reg[0]["via"] == [DTP + "web.jsf.TradeAppJSF#register()"]
    # register() calls login() of the same bean: followed, so the login service method is reached too
    login = [c for c in calls if "#login(" in c["routine"]]
    assert login and login[0]["via"] == [DTP + "web.jsf.TradeAppJSF#register()", DTP + "web.jsf.TradeAppJSF#login()"]
    routines = [c["routine"] for c in calls]
    assert len(routines) == len(set(routines))
    # no bean getters (no parameter) or setters, constructors, library ids, logging utilities; a service method
    # named get… with parameters is kept (Java bean convention)
    assert not any(r.endswith("()") and "#get" in r or "#set" in r or "#TradeAction(" in r
                   or r.startswith("library:") for r in routines)
    assert DTP + "TradeAction#getAccountProfileData(String)" in routines
    assert not any(".util.Log#" in r for r in routines)


def test_endpoints_served():
    eps = _model(CAFE).endpoints()
    assert {(e["method"], e["path"]) for e in eps} == {
        ("GET", "/coffees"), ("POST", "/coffees"), ("GET", "/coffees/{id}"), ("DELETE", "/coffees/{id}")}
    by = {(e["method"], e["path"]): e for e in eps}
    assert by[("GET", "/coffees/{id}")]["routine"] == "cls:cafe.web.rest.CafeResource#getCoffeeById(Long)"
    assert all(e["evidence"] for e in eps)


def test_entities():
    cafe = _model(CAFE).entities()
    assert [e["unit"] for e in cafe] == ["cls:cafe.model.entity.Coffee"]
    cols = {c["name"]: c for c in cafe[0]["columns"]}
    assert cols["id"]["id"] is True and cols["id"]["generated"] is True
    assert "serialVersionUID" not in cols and set(cols) == {"id", "name", "price"}
    assert cafe[0]["table"] == "Coffee"
    dt7 = _model(DT7).entities()
    assert sorted(e["table"] for e in dt7) == ["accountejb", "accountprofileejb", "holdingejb", "orderejb",
                                               "quoteejb"]
    acct = next(e for e in dt7 if e["table"] == "accountejb")
    cols = {c["name"]: c for c in acct["columns"]}
    assert cols["ACCOUNTID"]["id"] and cols["ACCOUNTID"]["generated"]
    assert cols["ACCOUNTID"]["field"] == DTP + "entities.AccountDataBean#accountID"
    assert "profileID" not in cols and "PROFILEID" not in cols          # @Transient
    rel = {r["field"].rsplit("#", 1)[1]: r for r in acct["relations"]}
    assert rel["profile"]["kind"] == "OneToOne" and rel["orders"]["kind"] == "OneToMany"
    assert rel["profile"]["target"] == DTP + "entities.AccountProfileDataBean"


def test_overloads_are_distinct():
    calls = _model(SYN / "overloads" / "model").service_calls("cls:app.web.Page#save()")
    assert [(c["routine"], c["interface"], c["line"]) for c in calls] == [
        ("cls:app.svc.Store#put(String)", "cls:app.svc.StoreApi#put(String)", 10),
        ("cls:app.svc.Store#put(String,int)", None, 11)]


def test_call_cycle_terminates():
    m = _model(SYN / "cycle" / "model")
    calls = m.service_calls("cls:app.web.Front#go()")
    assert [(c["routine"], c["via"]) for c in calls] == [
        ("cls:app.svc.Ledger#run()", ["cls:app.web.Front#go()", "cls:app.web.Back#back()"])]
    assert m.service_calls("cls:app.web.Back#back()")[0]["routine"] == "cls:app.svc.Ledger#run()"


def test_web_classes():
    web = _model(DT7).web_classes()
    for cls in ("web.TradeAppServlet", "web.OrdersAlertFilter", "web.jsf.TradeAppJSF", "web.jsf.OrderDataJSF",
                "web.websocket.MarketSummaryWebSocket"):
        assert DTP + cls in web
    assert DTP + "TradeAction" not in web and DTP + "entities.AccountDataBean" not in web
    assert "cls:cafe.web.rest.CafeResource" in _model(CAFE).web_classes()


def test_front_controllers_and_context_root():
    dt7 = _model(DT7)
    assert dt7.front_controllers() == [DTP + "web.TradeAppServlet", DTP + "web.TradeConfigServlet"]
    assert dt7.match_endpoint("/app") == ("ANY /app", True)
    assert dt7.match_endpoint("/nowhere") is None
    pbw = _model(PBW)
    assert pbw.match_endpoint("/PlantsByWebSphere/servlet/AdminServlet") == ("ANY /servlet/AdminServlet", False)
    assert pbw.front_controllers() == ["cls:com.ibm.websphere.samples.pbw.war.AdminServlet"]
    cafe = _model(CAFE)
    assert cafe.match_endpoint("/coffees", "DELETE") is None
    assert cafe.match_endpoint("/coffees/{id}", "DELETE") == ("DELETE /coffees/{id}", True)


def test_bean_validation():
    m = _model(DT7)
    got = m.bean_validation(DTP + "entities.AccountDataBean#loginCount")
    assert [g["kind"] for g in got] == ["NotNull"] and got[0]["evidence"]
    assert m.bean_validation(DTP + "entities.AccountDataBean#balance") == []
    pbw = _model(PBW)
    sized = [(f, r) for f in pbw.export.fields for r in pbw.bean_validation(f) if r["kind"] == "Size"]
    assert sized and all(isinstance(r["params"].get("min"), int) for _, r in sized)
    pat = [r for f in pbw.export.fields for r in pbw.bean_validation(f) if r["kind"] == "Pattern"]
    assert pat and all(isinstance(r["params"]["regexp"], str) for r in pat)


def test_servlet_helper_is_web_tier():
    """A class typed by the servlet / JSF / JAX-RS / WebSocket APIs (a parameter, a return or a field) is web tier:
    the controller servlet's walk goes through its helper to the service class."""
    m = _model(DT7)
    web = m.web_classes()
    assert DTP + "web.TradeServletAction" in web
    assert DTP + "TradeAction" not in web and DTP + "direct.TradeDirect" not in web
    calls = m.service_calls(DTP + "web.TradeAppServlet#performTask(HttpServletRequest,HttpServletResponse)")
    routines = [c["routine"] for c in calls]
    assert not any(".web." in r for r in routines)
    # the helper calls through its TradeServices field (dispatch `interface`, candidates TradeAction, TradeDirect,
    # the session bean): the routine actually called is the interface's, never replaced by one implementation
    sig = "#register(String,String,String,String,String,String,BigDecimal)"
    reg = next(c for c in calls if c["routine"].endswith(sig))
    assert reg["routine"] == reg["interface"] == DTP + "TradeServices" + sig
    assert reg["via"][0] == DTP + "web.TradeAppServlet#performTask(HttpServletRequest,HttpServletResponse)"
    assert reg["via"][-1].startswith(DTP + "web.TradeServletAction#doRegister(")


def test_service_getter_is_kept():
    """The bean-convention skip applies to web-class routines only: a non-web getter is judged by the service
    test (the market summary operation)."""
    m = _model(DT7)
    calls = m.service_calls(DTP + "web.jsf.MarketSummaryJSF#getMarketSummary()")
    assert DTP + "TradeAction#getMarketSummary()" in [c["routine"] for c in calls]


def test_persistence_parameter_makes_a_service():
    """An unannotated class whose routine takes a JDBC Connection reaches persistence: it is a service."""
    calls = _model(SYN / "jdbc" / "model").service_calls("cls:app.web.Screen#show()")
    assert [(c["routine"], c["line"]) for c in calls] == [("cls:app.data.Dao#save(Connection,String)", 7)]


def test_scopes_kept_across_requests():
    """A web bean whose scope keeps it across requests (CDI/JSF session, flow, conversation, view; Spring session
    scope), read from its annotations; javax or jakarta, simple or qualified names."""
    m = _model(SYN / "identity" / "model")
    assert m.keeps_across_requests("cls:app.web.Login") and m.keeps_across_requests("cls:app.web.Wizard")
    assert not m.keeps_across_requests("cls:app.web.Profile")
    for anns, kept in ((['@jakarta.enterprise.context.ConversationScoped'], True), (['@ViewScoped'], True),
                       (['@Scope("session")'], True), (['@Scope(value = "session")'], True),
                       (['@Scope("prototype")'], False), (['@ApplicationScoped'], False), (['@Stateful'], False)):
        m.export.units["cls:app.web.Profile"]["type_info"]["annotations"] = anns
        assert m.keeps_across_requests("cls:app.web.Profile") is kept, anns
