"""Raised by the stub of a unit that could not be converted (a blocker in the model)."""


class BlockerError(RuntimeError):
    def __init__(self, blocker: str, evidence: str = "") -> None:
        super().__init__(f"{blocker} is not converted (blocker; evidence {evidence or 'none'})")
        self.blocker = blocker
        self.evidence = evidence
