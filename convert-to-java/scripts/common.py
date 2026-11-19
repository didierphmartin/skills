"""Shared helpers for the convert-to-java scripts.

Standard library only: the scripts run in the browser (Pyodide) in the chat and as plain subprocesses in a
workflow. Nothing here names a source language; what a source language means comes from the guides in the export.
"""
import argparse
import datetime as _dt
import json
import math
import re
import shutil
import sys
from pathlib import Path

SUPPORTED_MAJOR = 0
KNOWN_MINOR = 1
STATE = ".convert"

EXIT_OK, EXIT_CHECKS, EXIT_UNREADABLE = 0, 1, 2


class Refused(Exception):
    """The run must stop: the checks say so (exit 1)."""


class Unreadable(Exception):
    """An argument or a file could not be read (exit 2)."""


# --------------------------------------------------------------------------- model


class Model:
    def __init__(self, d: Path):
        self.dir = Path(d)
        self.model = {}
        self.order = {}
        self.units, self.types, self.items, self.guides = {}, {}, {}, {}

    # conversion order: item id -> step number
    def item_step(self):
        return {i: s["n"] for s in self.order["steps"] for i in s["items"]}

    def ordered_items(self):
        return [i for s in self.order["steps"] for i in s["items"]]

    def unit_items(self, unit_id):
        """The unit's work items in conversion order (callee items first)."""
        mine = [i for i in self.ordered_items()
                if self.items[i]["unit"] == unit_id or unit_id in (self.items[i].get("group") or [])]
        return mine

    def blockers(self):
        return {b["unit"]: b for b in self.order.get("blockers", [])}

    def lang_kinds(self):
        return {k["lang_kind"]: k for k in self.model.get("plugin_kinds", [])}

    def guide_for(self, lang_kind):
        """Guide section text for a plug-in kind, or None when the guide does not explain it."""
        k = self.lang_kinds().get(lang_kind)
        if not k or not k.get("guide"):
            return None
        path, _, anchor = k["guide"].partition("#")
        text = None
        for lang, rel in self.model.get("guides", {}).items():
            if rel == path:
                text = self.guides.get(lang)
        if text is None:
            return None
        return guide_section(text, anchor) if anchor else text

    def all_routines(self):
        out = {}
        for u in self.units.values():
            for r in u.get("routines", []):
                out[r["id"]] = (u, r)
        return out


def _read_json(path: Path, rel: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Unreadable(f"missing file in the model: {rel}")
    except (OSError, ValueError) as e:
        raise Unreadable(f"cannot read {rel}: {e}")


def load_model(d) -> Model:
    d = Path(d)
    m = Model(d)
    m.model = _read_json(d / "model.json", "model.json")
    files = m.model.get("files", {})
    m.order = _read_json(d / files.get("order", "order.json"), files.get("order", "order.json"))
    for key, target in (("units", m.units), ("types", m.types), ("items", m.items)):
        for ident, rel in files.get(key, {}).items():
            target[ident] = _read_json(d / rel, rel)
    for lang, rel in m.model.get("guides", {}).items():
        try:
            m.guides[lang] = (d / rel).read_text(encoding="utf-8")
        except OSError:
            raise Unreadable(f"missing file in the model: {rel}")
    return m


def check_version(v: str):
    """Refuse an unknown major version; return warnings for a newer minor."""
    try:
        major, minor = (int(x) for x in str(v).split(".")[:2])
    except ValueError:
        raise Refused(f"schema_version {v!r} is not MAJOR.MINOR")
    if major != SUPPORTED_MAJOR:
        raise Refused(f"schema_version {v} is not supported (this converter reads {SUPPORTED_MAJOR}.x)")
    if minor > KNOWN_MINOR:
        return [f"schema_version {v} is newer than {SUPPORTED_MAJOR}.{KNOWN_MINOR}: unknown fields are ignored"]
    return []


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9.-]+", "-", s.strip().lower()).strip("-")


def guide_section(text: str, anchor: str):
    """The guide's section for an anchor: a heading whose slug is the anchor, else the top-level bullet whose
    backticked names include it. None when the guide has neither."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        h = re.match(r"^(#+)\s+(.*)$", line)
        if h and _slug(h.group(2).replace("`", "")) == anchor:
            level = len(h.group(1))
            out = [line]
            for nxt in lines[i + 1:]:
                h2 = re.match(r"^(#+)\s", nxt)
                if h2 and len(h2.group(1)) <= level:
                    break
                out.append(nxt)
            return "\n".join(out).strip()
    for i, line in enumerate(lines):
        if line.startswith("- "):
            head = line.split(":", 1)[0]
            if anchor in re.findall(r"`([^`]+)`", head):
                out = [line]
                for nxt in lines[i + 1:]:
                    if nxt.startswith("- ") or nxt.startswith("#") or not nxt.strip():
                        break
                    out.append(nxt)
                return "\n".join(out)
    return None


def safe(ident: str) -> str:
    """The export's file-name rule for an id."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", ident)


# --------------------------------------------------------------------------- naming

JAVA_KEYWORDS = set("""abstract assert boolean break byte case catch char class const continue default do double
else enum extends final finally float for goto if implements import instanceof int interface long native new
package private protected public return short static strictfp super switch synchronized this throw throws
transient try void volatile while var record yield true false null""".split())


def _words(name: str):
    name = name.split("#")[-1].split("(")[0]
    parts = re.split(r"[^A-Za-z0-9]+", name)
    out = []
    for p in parts:
        if not p:
            continue
        if p.isupper() or p.isdigit():
            out.append(p.lower())
        else:  # keep existing camel case: split on case changes
            out.extend(w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z0-9]+|[0-9]+", p))
    return out or ["x"]


def java_ident(name: str) -> str:
    w = _words(name)
    s = w[0] + "".join(x[:1].upper() + x[1:] for x in w[1:])
    if s[0].isdigit():
        s = "p" + s
    if s in JAVA_KEYWORDS:
        s += "_"
    return s


def java_class(name: str) -> str:
    s = "".join(x[:1].upper() + x[1:] for x in _words(name))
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


def all_evidence(obj) -> list:
    """Every evidence id inside a model element, sorted, without duplicates."""
    out = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "evidence" and isinstance(v, list):
                    out.update(x for x in v if isinstance(x, str))
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return sorted(out)


def tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


# --------------------------------------------------------------------------- repo and state


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def resolve_repo(repo, model: Model) -> Path:
    r = Path(repo).expanduser().resolve()
    export = model.dir.resolve()
    if _inside(r, export) or _inside(export, r):
        raise Refused(f"the output repository {r} must not contain or be inside the model export {export}")
    src = (model.dir / model.model.get("source_root", "")).resolve() if model.model.get("source_root") else None
    if src and src.is_dir() and (_inside(r, src) or _inside(src, r)):
        raise Refused(f"the output repository {r} must not contain or be inside the source folder {src}")
    return r


def state_dir(repo: Path) -> Path:
    return Path(repo) / STATE


def read_json_file(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json_file(p: Path, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)


def append_jsonl(p: Path, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False) + "\n")


def read_jsonl(p: Path):
    try:
        return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
    except FileNotFoundError:
        return []


def load_state(repo: Path):
    """The state written by plan.py, and the model copy it made. Refused when plan.py has not run."""
    st = read_json_file(state_dir(repo) / "state.json")
    if not st:
        raise Refused(f"no conversion state in {repo}: run plan.py first")
    return st, load_model(state_dir(repo) / "model")


def ledger_path(repo: Path, item_id: str) -> Path:
    return state_dir(repo) / "items" / (safe(item_id) + ".json")


def done_items(repo: Path):
    d = state_dir(repo) / "items"
    out = {}
    if d.is_dir():
        for f in sorted(d.glob("*.json")):
            led = read_json_file(f)
            out[led["item"]] = led
    return out


def used_tokens(repo: Path) -> int:
    return sum(x.get("tokens", 0) for x in read_jsonl(state_dir(repo) / "usage.jsonl"))


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- output


class Log:
    """Chat: say() prints for the user. Workflow: nothing printed but the final terse lines; everything goes to
    .convert/log/<run>.jsonl (machine) and .md (developer)."""

    def __init__(self, repo, run_id: str, mode: str):
        self.mode = mode
        d = state_dir(Path(repo)) / "log"
        d.mkdir(parents=True, exist_ok=True)
        self.jsonl = d / f"{run_id}.jsonl"
        self.md = d / f"{run_id}.md"

    def event(self, kind: str, **fields):
        rec = {"t": now(), "kind": kind, **fields}
        append_jsonl(self.jsonl, rec)
        detail = " ".join(f"{k}={v}" for k, v in fields.items())
        with self.md.open("a", encoding="utf-8") as f:
            f.write(f"- {rec['t']} **{kind}** {detail}\n")

    def say(self, text: str):
        with self.md.open("a", encoding="utf-8") as f:
            for line in text.splitlines():
                f.write(f"  {line}\n")
        if self.mode == "chat":
            print(text)

    def terse(self, text: str):
        """The few lines a workflow node returns (printed in both modes)."""
        print(text)

    def close(self):
        pass


def base_args(desc: str):
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument("--mode", choices=["chat", "workflow"], default="chat")
    return ap


def parse(ap, argv=None):
    try:
        return ap.parse_args(argv)
    except SystemExit as e:
        if e.code not in (0, None):
            sys.exit(EXIT_UNREADABLE)
        raise


def fail(code: int, lines):
    for line in ([lines] if isinstance(lines, str) else lines):
        print(line)
    sys.exit(code)


def which(cmd: str):
    try:
        return shutil.which(cmd)
    except Exception:
        return None
