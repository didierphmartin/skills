class InsufficientFundsException(RuntimeError):
    def __init__(self, account_id: str) -> None:
        super().__init__(f"insufficient funds in {account_id}")
