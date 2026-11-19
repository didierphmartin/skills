from __future__ import annotations

from typing import Protocol

from converted_example_java_transfer.com.example.bank.account import Account


class AccountRepository(Protocol):
    def find(self, id: str) -> Account | None: ...

    def save(self, account: Account) -> None: ...
