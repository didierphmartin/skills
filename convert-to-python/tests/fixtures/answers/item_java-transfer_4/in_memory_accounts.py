"""In-memory AccountRepository for tests: stores balances by id; can fail the n-th save."""
from decimal import Decimal

from converted_example_java_transfer.com.example.bank.account import Account


class InMemoryAccounts:
    def __init__(self) -> None:
        self.rows: dict[str, Decimal] = {}
        self.fail_on_save = -1
        self.saves = 0

    def with_(self, ident: str, balance: str) -> "InMemoryAccounts":
        self.rows[ident] = Decimal(balance)
        return self

    def find(self, id: str) -> Account | None:
        b = self.rows.get(id)
        return None if b is None else Account(id, b)

    def save(self, account: Account) -> None:
        self.saves += 1
        if self.saves == self.fail_on_save:
            raise RuntimeError("account save failed")
        self.rows[account.id] = account.balance
