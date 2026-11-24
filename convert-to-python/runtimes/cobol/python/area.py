"""Bytes of storage: a whole record or a view of part of one. Views share the bytes (REDEFINES, groups)."""
from __future__ import annotations


class Area:
    __slots__ = ("buf", "off", "len")

    def __init__(self, buf: bytearray, off: int = 0, length: int | None = None):
        n = len(buf) - off if length is None else length
        if off < 0 or n < 0 or off + n > len(buf):
            raise IndexError(f"area {off}+{n} outside {len(buf)} bytes")
        self.buf, self.off, self.len = buf, off, n

    @classmethod
    def of(cls, length: int) -> "Area":
        """New storage of `length` bytes, every byte X'00' (storage no VALUE sets, as the oracle compiles)."""
        return cls(bytearray(length))

    @classmethod
    def wrap(cls, data: bytes) -> "Area":
        return cls(bytearray(data))

    @classmethod
    def text(cls, s: str) -> "Area":
        return cls(bytearray(s.encode("latin-1")))

    def slice(self, offset: int, length: int) -> "Area":
        return Area(self.buf, self.off + offset, length)

    def __len__(self) -> int:
        return self.len

    def get(self, i: int) -> int:
        return self.buf[self.off + i]

    def put(self, i: int, b: int) -> None:
        self.buf[self.off + i] = b

    def bytes(self) -> bytes:
        return bytes(self.buf[self.off:self.off + self.len])

    def set_bytes(self, data: bytes) -> None:
        if len(data) != self.len:
            raise ValueError(f"{len(data)} bytes for an area of {self.len}")
        self.buf[self.off:self.off + self.len] = data

    def fill(self, b: int) -> None:
        self.buf[self.off:self.off + self.len] = bytes([b]) * self.len

    def spaces(self) -> None:
        self.fill(0x20)

    def move_from(self, src: "Area") -> None:
        """Group move: the source bytes, cut or padded with spaces on the right."""
        data = src.bytes()[:self.len]
        self.set_bytes(data + b" " * (self.len - len(data)))

    def string(self) -> str:
        return self.bytes().decode("latin-1")

    __str__ = string


class NoLayout:
    """The bytes of a record the model gives no layout for (its binary items take another size under the platform
    profile, numbers.binary_size, and that layout is not computed): any use of it (a field, its bytes, a MOVE of the
    record, a view over it) is refused, naming why; the unit's other items work."""
    __slots__ = ("why",)

    def __init__(self, why: str):
        self.why = why

    def _refuse(self):
        from .cics import RuntimeRefusal
        raise RuntimeRefusal(f"no layout: {self.why}")

    def __getattr__(self, name: str):
        self._refuse()

    def __len__(self) -> int:
        self._refuse()

