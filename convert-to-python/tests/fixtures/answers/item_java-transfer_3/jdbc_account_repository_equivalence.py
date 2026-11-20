"""Runs find or save on one recorded case against an in-memory ACCOUNT table. inputs: "op" (find|save), "id",
"balance" (save); stores: table:ACCOUNT rows {ID, BALANCE}."""
from decimal import Decimal

from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from converted_example_java_transfer.support.equivalence import EquivalenceCase, EquivalenceResult
from converted_example_java_transfer.com.example.bank.account import Account
from converted_example_java_transfer.com.example.bank.jdbc_account_repository import JdbcAccountRepository


def run(case: EquivalenceCase) -> EquivalenceResult:
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as c:
        c.execute(text("CREATE TABLE ACCOUNT (ID VARCHAR(20) PRIMARY KEY, BALANCE TEXT)"))
        for r in (case.stores or {}).get("table:ACCOUNT", {}).get("before", []):
            c.execute(text("INSERT INTO ACCOUNT VALUES (:i, :b)"), {"i": r["ID"], "b": str(r["BALANCE"])})
    repo = JdbcAccountRepository(engine)
    out, raised = {}, None
    try:
        ident = str(case.inputs.get("id"))
        if case.inputs.get("op") == "save":
            repo.save(Account(ident, Decimal(str(case.inputs.get("balance")))))
        else:
            a = repo.find(ident)
            out["find"] = None if a is None else str(a.balance)
    except Exception as e:
        raised = type(e).__name__
    with engine.connect() as c:
        after = [{"ID": i, "BALANCE": str(b)} for i, b in c.execute(text("SELECT ID, BALANCE FROM ACCOUNT ORDER BY ID"))]
    return EquivalenceResult(outputs=out, stores_after={"table:ACCOUNT": after}, raised=raised)
