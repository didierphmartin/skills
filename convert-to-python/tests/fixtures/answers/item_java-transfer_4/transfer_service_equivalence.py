"""Runs transfer on one recorded case. inputs: fromId, toId, amount; stores: table:ACCOUNT rows {ID, BALANCE}."""
from decimal import Decimal

from in_memory_accounts import InMemoryAccounts
from converted_example_java_transfer.support.equivalence import EquivalenceCase, EquivalenceResult
from converted_example_java_transfer.com.example.bank.transfer_service import TransferService


def run(case: EquivalenceCase) -> EquivalenceResult:
    db = InMemoryAccounts()
    for r in (case.stores or {}).get("table:ACCOUNT", {}).get("before", []):
        db.with_(str(r["ID"]), str(r["BALANCE"]))
    raised = None
    try:
        TransferService(db).transfer(str(case.inputs.get("fromId")), str(case.inputs.get("toId")),
                                     Decimal(str(case.inputs.get("amount"))))
    except Exception as e:
        raised = type(e).__name__
    after = [{"ID": i, "BALANCE": str(b)} for i, b in db.rows.items()]
    return EquivalenceResult(outputs={}, stores_after={"table:ACCOUNT": after}, raised=raised)
