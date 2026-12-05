"""Shared helpers of every convert-to-<target> skill (the core: identical in each; tools/core_sync.py copies it).

Standard library only: the scripts run in the browser (Pyodide) in the chat and as plain subprocesses in a
workflow. Nothing here names a source language; what a source language means comes from the guides in the export.
"""
import argparse
import datetime as _dt
import json
import math
import posixpath
import re
import shutil
import sys
from pathlib import Path

SUPPORTED_MAJOR = 0
KNOWN_MINOR = 7
STATE = ".convert"
START_VALUES = ("cli", "rest", "both", "none")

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
        self.screens = {}      # screen id -> its document (schema 0.6: the screens a unit sends and receives)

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

    def unit_parts(self, unit_id):
        """The unit's items in assembly order: by `part.n` (schema 0.2: source order), else conversion order."""
        items = self.unit_items(unit_id)
        if items and all(self.items[i].get("part") for i in items):
            return sorted(items, key=lambda i: self.items[i]["part"]["n"])
        return items

    def part(self, item):
        """{n, of} of a split unit's item: the model's `part`, else its place in conversion order."""
        if item.get("part"):
            return {"n": item["part"]["n"], "of": item["part"]["of"]}
        order = self.unit_items(item["unit"])
        return {"n": order.index(item["id"]) + 1, "of": len(order)}

    def platform_profile(self):
        """model.json `platform_profile` (schema 0.7: the application's platform, read by the target's runtime), or
        None for an export that states none (before 0.7): the target then says which default it takes."""
        p = self.model.get("platform_profile")
        return dict(p) if isinstance(p, dict) else None

    def program_definitions(self):
        """model.json `program_definitions` (0.7): definition name -> {"unit": unit id | None, "evidence",
        "conflict"?}: a definition naming code by another name; {} when the export has none."""
        return dict(self.model.get("program_definitions") or {})

    def store_bindings(self):
        """{store id: {record, key_field}} the model states on store accesses (schema 0.2)."""
        out = {}
        for u in self.units.values():
            for r in u.get("routines", []):
                for x in r.get("stores") or []:
                    if x.get("record"):
                        b = out.setdefault(x["store"], {"record": x["record"], "key_field": None})
                        b["key_field"] = b["key_field"] or x.get("key")
        return out

    def tests_for(self, unit_id):
        """Test units (never work items) that use this unit."""
        tests = set(self.model.get("tests") or [])
        return [t for t in (self.units.get(unit_id, {}).get("tested_by") or []) if t in tests or t in self.units]

    def entry_points(self):
        return list(self.model.get("entry_points") or [])

    def start_routine(self, unit_id):
        """The routine a runnable unit starts at: the entry point's `starts`, else `interface.entry`, else its only
        public routine; None when the model does not say (the unit gets no start point and is reported)."""
        for e in self.entry_points():
            if e["unit"] == unit_id:
                for x in e.get("starts") or []:
                    if x.get("routine"):
                        return x["routine"]
        u = self.units.get(unit_id, {})
        entry = (u.get("interface") or {}).get("entry") or []
        if entry:
            return entry[0]
        public = [r for r in (u.get("interface") or {}).get("routines") or []
                  if self.all_routines().get(r, (None, {}))[1].get("kind") not in ("constructor", "destructor")]
        return public[0] if len(public) == 1 else None

    def start_params(self, unit_id, routine_id):
        """(inputs, outputs): the names a start point passes in and gets back, as the model writes them."""
        u = self.units.get(unit_id, {})
        params = (u.get("interface") or {}).get("params")
        returns = None
        if not params:
            r = self.all_routines().get(routine_id, (None, {}))[1]
            params = (r.get("signature") or {}).get("params") or []
            returns = (r.get("signature") or {}).get("returns")
        ins = [p["name"] for p in params if p.get("direction", "in") in ("in", "inout")]
        outs = [p["name"] for p in params if p.get("direction") in ("out", "inout")]
        if returns and returns.get("t") not in (None, "void"):
            outs.append("result")
        return ins, outs

    def starts(self):
        """Runnable units with a known start routine: [{unit, routine, runnable, run_as, kinds, inputs, outputs}];
        and the ids of runnable units whose start routine is unknown."""
        out, unknown = [], []
        for e in self.entry_points():
            uid = e["unit"]
            if uid not in self.units:
                continue
            r = self.start_routine(uid)
            if not r:
                unknown.append(uid)
                continue
            ins, outs = self.start_params(uid, r)
            out.append({"unit": uid, "routine": r, "runnable": e["runnable"], "run_as": e.get("run_as", ""),
                        "kinds": sorted({x.get("start", "other") for x in e.get("starts") or []}) or ["other"],
                        "inputs": ins, "outputs": outs})
        return out, unknown

    def blockers(self):
        return {b["unit"]: b for b in self.order.get("blockers", [])}

    def batch_units(self) -> set:
        """Units of a batch run: the batch main programs and every unit they call, directly or not."""
        out = set()
        todo = [st["unit"] for st in self.starts()[0] if "batch" in st["kinds"]]
        while todo:
            u = todo.pop()
            if u in out or u not in self.units:
                continue
            out.add(u)
            for r in self.units[u].get("routines") or []:
                for c in r.get("calls") or []:
                    todo += [t for t in [c.get("target"), *(c.get("candidates") or [])] if t in self.units]
        return out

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

    def guides_general(self, lang_kinds):
        """{guide language: its general converter section} for the guides these kinds point to (the facts that hold
        for every kind: value semantics, subscript base, transactions); a guide without such a section is left out."""
        out = {}
        for lang, rel in self.model.get("guides", {}).items():
            pointed = [k for k in self.model.get("plugin_kinds", []) if (k.get("guide") or "").partition("#")[0] == rel]
            if not any(k["lang_kind"] in lang_kinds for k in pointed) or lang not in self.guides:
                continue
            text = guide_general(self.guides[lang], [k["guide"].partition("#")[2] for k in pointed])
            if text:
                out[lang] = text
        return out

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
    for key, target in (("units", m.units), ("types", m.types), ("items", m.items), ("screens", m.screens)):
        for ident, rel in files.get(key, {}).items():
            target[ident] = _read_json(d / rel, rel)
    for lang, rel in m.model.get("guides", {}).items():
        try:
            m.guides[lang] = (d / rel).read_text(encoding="utf-8")
        except OSError:
            raise Unreadable(f"missing file in the model: {rel}")
    return m


def runtime_platform(T, languages) -> dict:
    """What the target's runtime packs implement of the platform catalog: {"routines": {names},
    "constants": {group: {names}}, "stores": {store kinds}, "provided": {routines written by hand}}, from <skill>/runtimes/<language>/platform.json for each
    model language."""
    if T is None:
        return {"routines": set(), "constants": {}, "stores": set(), "provided": set()}
    return runtime_platform_at(Path(T.TEMPLATES).resolve().parent.parent / "runtimes", languages)


def runtime_platform_at(root, languages) -> dict:
    out = {"routines": set(), "constants": {}, "stores": set(), "provided": set()}
    for lang in languages or []:
        f = Path(root) / str(lang) / "platform.json"
        if not f.is_file():
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        out["routines"] |= set(d.get("routines") or [])
        out["stores"] |= set(d.get("stores") or [])
        out["provided"] |= set(d.get("provided") or [])
        for book, names in (d.get("constants") or {}).items():
            out["constants"].setdefault(book, set()).update(names)
    return out


def command_unit(unit) -> bool:
    """A unit the platform runs once per request (schema 0.6): transactions run it, or its routines issue platform
    commands (routine `commands`)."""
    return bool(unit.get("transactions")) or any(r.get("commands") for r in unit.get("routines") or [])


def routine_commands(item, routine) -> list:
    """The platform commands of a routine that an item converts: all of them, or, for an item holding a piece of the
    routine, those its `context.commands` lists."""
    cmds = list(routine.get("commands") or [])
    listed = (item.get("context") or {}).get("commands")
    if item.get("routine_part") and listed is not None:
        lines = {c.get("line") for c in listed}
        cmds = [c for c in cmds if c.get("line") in lines]
    return cmds


def _platform_file(T, language) -> dict:
    """<skill>/runtimes/<language>/platform.json ({} when there is none)."""
    if T is not None and language:
        f = Path(T.TEMPLATES).resolve().parent.parent / "runtimes" / str(language) / "platform.json"
        if f.is_file():
            return json.loads(f.read_text(encoding="utf-8"))
    return {}


def command_category(T, language) -> str:
    """The obligation category of a source language's platform commands: `command_obligation` in
    <skill>/runtimes/<language>/platform.json (`command` when it does not say)."""
    return _platform_file(T, language).get("command_obligation") or "command"


def call_commands(T, language) -> set:
    """The platform command forms that are calls of another unit (`call_commands` in platform.json): the call
    obligation of the same line covers them."""
    return set(_platform_file(T, language).get("call_commands") or [])


def request_unit(T, unit) -> bool:
    """A unit run once per request on a target whose runtime renders its platform commands: the runtime's task does
    what the unit's transaction points, stores and equivalence adapter would otherwise ask for."""
    return T is not None and getattr(T, "render_cics", None) is not None and command_unit(unit)


def command_stores(unit) -> set:
    """The stores the unit's platform commands name (their `target`)."""
    return {c.get("target") for r in unit.get("routines") or [] for c in r.get("commands") or [] if c.get("target")}


def set_cases(repo, folder) -> None:
    """The oracle cases folder (a path of this machine: kept out of the committed state, in .convert/cache)."""
    f = state_dir(repo) / "cache" / "cases"
    if folder is None:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(folder)


def cases(repo):
    f = state_dir(repo) / "cache" / "cases"
    return f.read_text().strip() if f.exists() else None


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


def _anchor(s: str) -> str:
    """A heading or name as an anchor: `lang.kind` and lang-kind compare equal."""
    return re.sub(r"[^a-z0-9]+", "-", s.replace("`", "").strip().lower()).strip("-")


def _heading(line):
    h = re.match(r"^(#+)\s+(.*)$", line)
    return (len(h.group(1)), h.group(2)) if h else None


def guide_general(text: str, kind_anchors):
    """The guide's general section for converters: the section holding the kind headings (else a heading naming
    converters), without its per-kind subsections. None when the guide has no such section."""
    lines = text.splitlines()
    kinds = {_anchor(a) for a in kind_anchors if a}
    parent = None
    for i, line in enumerate(lines):
        h = _heading(line)
        if h and _anchor(h[1]) in kinds:
            parent = next((j for j in range(i - 1, -1, -1)
                           if _heading(lines[j]) and _heading(lines[j])[0] < h[0]), None)
            break
    for i, line in enumerate(lines):
        h = _heading(line)
        holds = i == parent if parent is not None else bool(h) and "converter" in h[1].lower()
        if not h or not holds:
            continue
        out, skip = [line], None
        for nxt in lines[i + 1:]:
            h2 = _heading(nxt)
            if h2 and h2[0] <= h[0]:
                break
            if h2 and (skip is None or h2[0] <= skip):
                skip = h2[0] if _anchor(h2[1]) in kinds else None
            if skip is None:
                out.append(nxt)
        return "\n".join(out).strip() or None
    return None


def guide_section(text: str, anchor: str):
    """The guide's section for an anchor: a heading whose slug is the anchor, else the top-level bullet whose
    backticked names include it. None when the guide has neither."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        h = re.match(r"^(#+)\s+(.*)$", line)
        if h and (_slug(h.group(2).replace("`", "")) == anchor or _anchor(h.group(2)) == _anchor(anchor)):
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
            if _anchor(anchor) in [_anchor(n) for n in re.findall(r"`([^`]+)`", head)]:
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


def words(name: str):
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


LOST_ROOTS = ("/scratch", "/node-output")   # the script's own folders in the browser: gone when the run ends


def lost_when_run_ends(path) -> bool:
    """True for a path under /scratch or /node-output: they exist only while a script runs."""
    p = posixpath.normpath(str(path).replace("\\", "/"))
    return any(p == r or p.startswith(r + "/") for r in LOST_ROOTS)


def resolve_repo(repo, model: Model) -> Path:
    if lost_when_run_ends(repo):
        raise Refused(f"the output repository {repo} is under {'/'.join(str(repo).split('/')[:2])}, which exists only "
                      f"while a script runs: a finished conversion there is lost. Use a folder under /outputs/ "
                      f"(e.g. /outputs/convert/<name>)")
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


def check_target(st, repo, T):
    """Refused when another convert-to-* skill planned this repository (two converters never share one)."""
    if T is not None and st and st.get("target") and st["target"] != T.NAME:
        raise Refused(f"{repo} holds a {st['target']} conversion (convert-to-{st['target']}): give this converter "
                      f"its own --repo")


def load_state(repo: Path, T=None):
    """The state written by plan.py, and the model copy it made. Refused when plan.py has not run, or when another
    converter planned this repository."""
    st = read_json_file(state_dir(repo) / "state.json")
    if not st:
        raise Refused(f"no conversion state in {repo}: run plan.py first")
    check_target(st, repo, T)
    return st, load_model(state_dir(repo) / "model")


def ledger_path(repo: Path, item_id: str) -> Path:
    return state_dir(repo) / "items" / (safe(item_id) + ".json")


def reported_items(repo) -> dict:
    """Items given up on (place.py --report): {item: {why, at}}."""
    return read_json_file(state_dir(Path(repo)) / "reported.json", {}) or {}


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


# --------------------------------------------------------------------------- targets of an item


def members_mode(model, unit) -> bool:
    """A unit converted as members the script assembles: a module, or a unit spread over several items."""
    return unit.get("kind") == "module" or len(model.unit_items(unit["id"])) > 1


def bindings(repo, model=None, T=None, only=None):
    """Store bindings {store: {record, key}}: what the model states (key typed by the target), else what placed
    items stated (kept in their ledgers, so parallel items never lose one); `only`: just those items' ledgers."""
    out = {}
    for iid, led in done_items(repo).items():
        if only is None or iid in only:
            out.update(led.get("bindings") or {})
    if model is not None and T is not None:
        for sid, b in model.store_bindings().items():
            key = T.key_type(model, b["record"], b["key_field"]) if b["key_field"] else None
            if key:
                out[sid] = {"record": b["record"], "key": key}
    return out


def unit_of(model, ident):
    """The unit id an id belongs to (a unit, or a member `unit#name`)."""
    if ident in model.units:
        return ident
    base = ident.split("#", 1)[0]
    return base if base in model.units else None


def method_name(name: str) -> str:
    """A routine's name for a method: leading number-only parts dropped (`2000-ADD-INTEREST` → `ADD-INTEREST`)."""
    parts = re.split(r"([^A-Za-z0-9]+)", name)
    while len(parts) > 2 and parts[0].isdigit():
        parts = parts[2:]
    return "".join(parts)


def method_names(model, units, routines, T):
    """{routine id: method name}: the routine's name without its leading number when that stays unique in its
    unit (`2000-ADD-INTEREST` → add_interest), else with it (`2000-EXIT`, `3000-EXIT` stay apart)."""
    out = {}
    for uid in units:
        rs = model.units[uid].get("routines", [])
        short = [T.ident(method_name(r["name"])) for r in rs]
        for r, sname in zip(rs, short):
            if r["id"] in routines:
                out[r["id"]] = sname if short.count(sname) == 1 else T.ident(r["name"])
    return out


def target(model, item, st, repo, T, only=None):
    """Where an item's code goes and what it may use: the same answer for next, place and finish."""
    ctx = T.make_ctx(st["package"], model)
    unit = model.units[item["unit"]]
    units = [item["unit"]] + [u for u in (item.get("group") or []) if u != item["unit"]]
    out = {"units": [], "part": None, "skeleton": None, "test_dir": None}
    for uid in units:
        fq = ctx.fqn(uid)
        out["units"].append({"id": uid, "class_fqn": fq, "path": T.unit_file(fq), "name": fq.rsplit(".", 1)[1],
                             "package": fq.rsplit(".", 1)[0]})
    out["test_dir"] = T.test_dir(out["units"][0]["package"])
    if members_mode(model, unit):
        routines = ([r["id"] for r in unit.get("routines", [])] if item.get("covers") == "whole"
                    else [c["routine"] for c in item["covers"]])
        if item.get("covers") == "whole":
            for g in units[1:]:
                routines += [r["id"] for r in model.units[g].get("routines", [])]
        out["part"] = dict(model.part(item), routines=routines, methods=method_names(model, units, routines, T))
        b = bindings(repo, model, T, only)
        out["skeleton"] = T.skeleton(model, unit, ctx, b)
        out["skeletons"] = {uid: T.skeleton(model, model.units[uid], ctx, b) for uid in units}
    return out, ctx
