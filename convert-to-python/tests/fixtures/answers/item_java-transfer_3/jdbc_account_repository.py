from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Engine, Numeric, String, text
from sqlalchemy.exc import SQLAlchemyError

from converted_example_java_transfer.com.example.bank.account import Account


class JdbcAccountRepository:
    """AccountRepository on table ACCOUNT. Each statement runs in a `with` block that closes the connection and the
    result on every path (the old try-with-resources); a database failure is a RuntimeError for callers."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def find(self, id: str) -> Account | None:
        try:
            with self.engine.connect() as conn:
                row = conn.execute(text("SELECT ID, BALANCE FROM ACCOUNT WHERE ID = :id")
                                   .columns(ID=String, BALANCE=Numeric(15, 2)), {"id": id}).first()
        except SQLAlchemyError as e:
            raise RuntimeError("account lookup failed") from e
        return None if row is None else Account(row[0], Decimal(row[1]))

    def save(self, account: Account) -> None:
        try:
            with self.engine.begin() as conn:
                conn.execute(text("UPDATE ACCOUNT SET BALANCE = :balance WHERE ID = :id"),
                             {"balance": str(account.balance), "id": account.id})
        except SQLAlchemyError as e:
            raise RuntimeError("account save failed") from e
