"""Java names: identifiers, class names and packages from model names."""
import re

from core_common import words

JAVA_KEYWORDS = set("""abstract assert boolean break byte case catch char class const continue default do double
else enum extends final finally float for goto if implements import instanceof int interface long native new
package private protected public return short static strictfp super switch synchronized this throw throws
transient try void volatile while var record yield true false null""".split())


def java_ident(name: str) -> str:
    w = words(name)
    s = w[0] + "".join(x[:1].upper() + x[1:] for x in w[1:])
    if s[0].isdigit():
        s = "p" + s
    if s in JAVA_KEYWORDS:
        s += "_"
    return s


def java_class(name: str) -> str:
    s = "".join(x[:1].upper() + x[1:] for x in words(name))
    if s[0].isdigit():
        s = "P" + s
    return s


def default_package(index_id: str) -> str:
    return "converted." + re.sub(r"[^a-z0-9]+", "_", index_id.lower()).strip("_")


def _pkg_segments(name: str):
    segs = []
    for seg in name.split("."):
        seg = re.sub(r"[^a-z0-9_]+", "_", seg.lower()).strip("_") or "x"
        if seg[0].isdigit() or seg in JAVA_KEYWORDS:
            seg = "p" + seg
        segs.append(seg)
    return segs


def unit_package(base: str, unit: dict) -> str:
    mod = unit.get("module")
    if not mod:
        return base + ".app"
    name = mod.split(":", 1)[-1]
    return ".".join([base] + _pkg_segments(name))
