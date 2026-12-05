"""The Python 3.12 target: everything the core asks of a target language.

The core (core_*.py, identical in every convert-to-<target> skill) calls only the names below.
"""
import ast
import json
import os
import re
import subprocess
import sys
import textwrap
import tokenize
from pathlib import Path

import core_common as common
import core_layout
import pybytes
import pygen
import pystart

NAME = "python"
COMMENT = "#"
SKILL = "convert-to-python"
BUILD_NAME = "pytest"
TEST_ROOT = "tests"
TEST_SUFFIX = ".py"
CASES_DIR = "tests/equivalence"
STORES_FILE = "stores.py"
BUILD_DIRS = {"__pycache__", ".pytest_cache", ".venv", "build", "dist"}   # never passed on as the node output
TEMPLATES = Path(__file__).resolve().parent / "templates"
ENTRY_SIGNATURE = "def start(self, inputs: dict[str, str]) -> dict[str, object]:"
BATCH_SIGNATURE = "def run(self, parm: str) -> int:"

CONTRACT = (
    "Fill answer_template and write it to /scratch/answer.json, then run place.py. Rules: use only this bundle; "
    "write no provenance comment (the script adds it); for a whole item put one module per target unit in `code` "
    "(path and class as given; the module defines the class); for a part put only the class's methods in "
    "`members` (written at any indentation; the script indents them) and the import lines they need in `imports`: "
    "the script owns the class, its storage (`self.ws`) and its `__init__`, and names the collaborators in "
    "target.skeleton; every obligation gets `how` and `where`, or goes to `reported` with `why`; every obligation "
    "with test_required has a pytest test containing `# covers: <id>` (test helpers that are not tests go in "
    "`support`, under the same test folder); when the unit's observable has inputs and this item covers its entry, "
    "write `equivalence` (see answer_template); list in `signatures` every method later items may call, its `def` "
    "line exactly as written in the code (without the body); for each `binding` obligation set "
    "`bindings[<store>] = {record: <type id>, key: <python type>}`.")

ident = pygen.py_ident
type_name = pygen.py_class
default_package = pygen.default_package
check_package = pygen.check_package
skeleton = pygen.skeleton


def make_ctx(package, model):
    return pygen.TypeCtx(package, model)


def module_of(fq: str) -> str:
    return fq.rsplit(".", 1)[0]


def unit_file(fq: str) -> str:
    return "src/" + module_of(fq).replace(".", "/") + ".py"


def test_dir(module: str) -> str:
    """tests/<the module's packages under the base package>: `b.app.intcalc` → tests/app."""
    mid = module.split(".")[1:-1]
    return "/".join([TEST_ROOT] + mid)


def storage_fqn(ctx, uid: str) -> str:
    mod, name = ctx.fqn(uid).rsplit(".", 1)
    return f"{mod}_storage.{name}Storage"


def key_type(model, record_id: str, key_field: str):
    fields = (model.types.get(record_id) or model.units.get(record_id) or {}).get("fields", [])

    def find(fs):
        for f in fs:
            if f.get("id") == key_field:
                return f
            inner = (f.get("type") or {}).get("fields")
            hit = find(inner) if inner else None
            if hit:
                return hit
        return None
    f = find(fields)
    if not f:
        return None
    try:
        return pygen.py_type(f["type"], make_ctx("x", model))
    except pygen.Unmapped:
        return None


# --------------------------------------------------------------------------- platform commands


def _command_tables() -> dict:
    """{language: the runtime pack's commands table} for every language whose runtime pack has one."""
    out = {}
    for d in sorted(RUNTIMES.iterdir()) if RUNTIMES.is_dir() else []:
        t = pygen.platform_commands(d.name)
        if t:
            out[d.name] = t
    return out


def _table_for(form):
    """(language, table) of the runtime pack that writes the command form, else (None, None)."""
    for lang, t in _command_tables().items():
        if form in (t.get("commands") or {}):
            return lang, t
    return None, None


def _any_table():
    tables = _command_tables()
    return next(iter(tables.values()), None)


def cics_text(key: str, **values) -> str:
    """A sentence of the runtime pack's commands table (`texts`), with its {placeholders} filled."""
    t = _any_table() or {}
    if key == "signature":
        return t.get("signature", "")
    return (t.get("texts") or {}).get(key, "").format(**values)


def cics_stores(unit) -> set:
    """Store kinds the platform collaborator of a request-run unit reaches itself (no collaborator, no binding)."""
    plat = pygen.platform_collaborator(unit)
    return set(plat[0].get("stores") or []) if plat else set()


def _operand(val, kind: str, names):
    """The Python text of one command operand for a parameter of `kind`, or None when it cannot be written."""
    if isinstance(val, dict) and val.get("unresolved"):
        return None
    if kind == "bool":
        return "True" if val is True else None
    if kind == "label?" and val is True:
        return "None"                               # the option given bare: no label
    if not isinstance(val, dict):
        return None
    if "field" in val and "(" in str(val.get("text") or ""):
        return None                                 # a subscript or reference modification: not a plain item
    if kind == "area":
        return names(val["field"], "area") if "field" in val else None
    if kind == "binary":                            # a numeric field the command reads or writes: its declared type too
        if "field" not in val:
            return None
        area, declared = names(val["field"], "area"), names(val["field"], "declared")
        return f"({area}, {json.dumps(declared)})" if area and declared else None
    if kind == "text":                              # a literal, or the item's bytes as they are
        if "literal" in val:
            return json.dumps(str(val["literal"]), ensure_ascii=False)
        return names(val["field"], "area") if "field" in val else None
    if kind == "str":
        if "literal" in val:
            return json.dumps(str(val["literal"]), ensure_ascii=False)
        return names(val["field"], "value") if "field" in val else None
    if kind == "int":
        if "length_of" in val:
            return str(val["bytes"]) if isinstance(val.get("bytes"), int) else None
        if "literal" in val:
            return str(val["literal"]) if re.fullmatch(r"-?\d+", str(val["literal"])) else None
        return names(val["field"], "value") if "field" in val else None
    if kind in ("label", "label?"):
        return names(val["label"], "label") if "label" in val else None
    return None


def _repeated_option(text: str, options: set) -> bool:
    """True when the command's source text names one of `options` twice (outside the parentheses of the values)."""
    top, depth = [], 0
    for ch in text:
        depth += ch == "("
        top.append(ch if depth == 0 else " ")
        depth -= ch == ")" and depth > 0
    words = [w.upper() for w in re.split(r"[\s(]+", "".join(top)) if w]
    return any(words.count(o) > 1 for o in options)


def render_cics(command: dict, names) -> str | None:
    """The exact call of one platform command on the runtime's collaborator, e.g. `self.<collaborator>.read(
    self.acctdat, into=self.ws.acct_record.area(), ridfld=self.ws.ws_acct_id_area(), update=True, resp=...)`, from
    the runtime pack's commands table; None when an operand or option cannot be written (unresolved, a subscript,
    an option with no parameter that is not a derived length, a store or label with no name; a label? option given
    bare is written None, a name option as its own name, positional). names(id, kind):
    the Python text of a model id: kind "area" (an item's bytes), "value" (an elementary item's value), "declared"
    (an elementary item's declared type as the source writes it, a plain string, not code), "label" (a
    routine: its bound method), "program" (a program unit a call command runs: its collaborator, a factory building
    a fresh one per call),
    "named" (a storage item given by its name: an option the command leaves out
    that the platform defaults to an item, the variant's `defaults`); a store id (kind "area") gives its
    collaborator."""
    lang, table = _table_for(command.get("command"))
    if table is None or command.get("supported") is False or command.get("unsupported"):
        return None
    opts = command.get("options") or {}
    variants = table["commands"][command["command"]]
    v = next((x for x in variants if x.get("when") and x["when"] in opts), None) \
        or next((x for x in variants if not x.get("when")), None)
    if v is None:
        return None
    if _repeated_option(command.get("text") or "", set(opts) | set(v.get("options") or {})):
        return None                                 # one option named twice: no call with a repeated keyword
    used, args = ({v["when"]} if v.get("when") else set()), []
    if v.get("program"):
        used.add(v["program"])
        callee = names(command["target"], "program") if command.get("target") else None
        if not callee:
            return None
        args.append(callee)
    if v.get("store"):
        used |= set(v["store"])
        store = names(command["target"], "area") if command.get("target") else None
        if not store:
            return None
        args.append(store)
    for opt, kind in v.get("args") or []:
        x = _operand(opts[opt], kind, names) if opt in opts else None
        if x is None:
            return None
        args.append(x)
        used.add(opt)
    keywords = []
    for opt, pattern in (v.get("defaults") or {}).items():
        if opt in opts:
            continue                                # given: written below like any option
        literals = {k: str(x["literal"]) for k, x in opts.items() if isinstance(x, dict) and "literal" in x}
        try:
            item = pattern.format(**literals)       # the item the platform takes when the option is left out
        except KeyError:
            return None                             # the name depends on an operand that is not a literal
        x = names(item, "named")
        if x is None:
            return None
        keywords.append(f"{v['options'][opt][0]}={x}")
    for opt, val in opts.items():
        if opt in used:
            continue
        spec = (v.get("options") or {}).get(opt)
        if spec is None:
            return None
        param, kind = spec
        if kind == "name":                          # the option's own name, positional (IGNORE CONDITION NOTFND)
            if val is not True:
                return None
            args.append(json.dumps(opt))
            continue
        if kind == "derived":
            if isinstance(val, dict) and "length_of" in val:
                continue
            return None
        x = _operand(val, kind, names)
        if x is None:
            return None
        keywords.append(f"{param}={x}")
    return f"self.{table['collaborator']['name']}.{v['method']}({', '.join(args + keywords)})"


def cics_not_provided(command: dict) -> str | None:
    """Why the runtime cannot run a command the model supports: no runtime pack's commands table has its form (a
    family of the platform not built yet). None when a table has it (the call is rendered, or written from the
    source text when an operand cannot be)."""
    form = command.get("command")
    if not form or _table_for(form)[1] is not None:
        return None
    return f"{form} is not provided by the runtime yet (its family is not built)"


def cics_refuse_call(unit, command: dict, why: str) -> str | None:
    """The exact call that refuses the run where a reported command stands: the runtime collaborator's `refuse`
    with the command's source text, its line, the reason and the program's name; None without a commands table or
    a line."""
    table = _any_table()
    line = command.get("line")
    if not table or not isinstance(line, int):
        return None
    return (f"self.{table['collaborator']['name']}.refuse({json.dumps(command.get('text') or command.get('command'))}, "
            f"{line}, {json.dumps(why)}, program={json.dumps(unit.get('name') or '')})")


def cics_call_refusal(model, unit, command: dict) -> str | None:
    """Why a call command the platform runs (a variant with `program`) cannot be written as its exact call, when the
    target knows: a program definition of its name names two programs; its callee is not named by a literal (no
    target: the runtime runs a call only through the callee's factory, dispatch by name is not built) or is not a
    program the model holds (not translated: no factory); its callee, a translated program the platform runs, is
    also called directly by the unit (one collaborator cannot be both a fresh program per platform call and a plain
    object). None otherwise (the caller gives its own reason)."""
    _lang, table = _table_for(command.get("command"))
    variants = (table or {}).get("commands", {}).get(command.get("command")) or []
    if not any(v.get("program") for v in variants):
        return None
    texts, form = table.get("texts") or {}, command.get("command")
    if not command.get("target"):
        return texts.get("call_by_name", "").format(form=form) or None
    two = pygen.definition_conflict(model, command.get("target"))
    if two:
        return (f"the program definition {command['target'].split(':', 1)[-1]} names two programs "
                f"({', '.join(two)}): never chosen")
    tgt = pygen.resolve_callee(model, command.get("target"))
    if not tgt or tgt not in model.units:
        return texts.get("call_untranslated", "").format(form=form, program=command["target"]) or None
    if not common.command_unit(model.units[tgt]) or tgt in pygen._factory_callees(unit,
                                                                                   pygen.platform_collaborator(unit),
                                                                                   model):
        return None
    return (table.get("texts") or {}).get("called_and_run") or "the callee is also called directly: not supported"


def cics_command_refusal(model, unit, command: dict, names) -> str | None:
    """Why a platform command would be written wrong on the model's platform profile, from the commands table's
    `native_binary` rule: an option it names (RESP, RESP2) whose item is declared native binary (COMP-5) while the
    profile's numbers.comp5 is not the byte order the runtime writes that option in. None otherwise."""
    lang, table = _table_for(command.get("command"))
    rule = (table or {}).get("native_binary")
    if not rule or names is None:
        return None
    prof, _note = platform_profile(model, lang)
    order = (prof.get("numbers") or {}).get(rule["profile"])
    if order == rule["order"]:
        return None
    for opt in rule["options"]:
        val = (command.get("options") or {}).get(opt)
        declared = names(val["field"], "declared") if isinstance(val, dict) and "field" in val else None
        if declared and re.search(rule["declared"], declared, re.I):
            return rule["reason"].format(option=opt, declared=declared, comp5=order)
    return None


def cics_names(model, unit):
    """names(id, kind) for render_cics, as the generated code names them: a storage item through `self.ws` (its
    bytes, or its value), an item of a record type through the one storage item of that type, the task's areas
    (the commands table's `areas`), a store through its skeleton collaborator, a routine through its method. None
    for an id it cannot name (the storage is not a byte layout of the runtime, or the item is ambiguous)."""
    lang = unit.get("language")
    table = pygen.platform_commands(lang) or {}
    ctx = make_ctx("x", model)
    fields = unit.get("fields") or []
    paths = {}
    if lang in runtime_languages(model) and core_layout.has_layout(fields):
        own = pybytes.field_paths(ctx, fields)
        paths.update(own)
        by_type = {}
        for fid, x in own.items():
            if x.get("type") and x["area"].count(".") == 1:     # a storage item of a record type
                by_type.setdefault(x["type"], []).append(x)
        for tid, holders in by_type.items():
            if len(holders) != 1 or tid not in model.types:
                continue
            prefix = holders[0]["area"][:-len(".area()")]
            for fid, x in pybytes.field_paths(ctx, t=model.types[tid]).items():
                paths.setdefault(fid, {"area": f"{prefix}.{x['area']}",
                                       "value": x["value"] and f"{prefix}.{x['value']}"})
    sk = pygen.skeleton(model, unit, ctx, {}) or {}
    stores = {c["store"]: c["name"] for c in sk.get("collaborators", []) if c.get("store")}
    factories = {c["unit"]: c["name"] for c in sk.get("collaborators", []) if c.get("unit") and c.get("factory")}
    rids = [r["id"] for r in unit.get("routines") or []]
    methods = common.method_names(model, [unit["id"]], set(rids), sys.modules[__name__])
    areas = table.get("areas") or {}
    by_name = {f.get("id"): f.get("name") for f in fields}
    declared = {}                                   # elementary item id -> its declared type (source_type)

    def walk(fs):
        for f in fs or []:
            t = f.get("type") or {}
            if t.get("source_type") and f.get("id"):
                declared[f["id"]] = t["source_type"]
            walk(t.get("fields"))
    walk(fields)
    for t in model.types.values():
        walk(t.get("fields"))
    ids_by_name = {}
    for fid, n in by_name.items():
        ids_by_name.setdefault(n, []).append(fid)

    def names(ident, kind="area"):
        if kind == "named":                         # a storage item by its name (one item of that name only)
            ids = ids_by_name.get(ident) or []
            return names(ids[0], "area") if len(ids) == 1 else None
        if kind == "label":
            return f"self.{methods[ident]}" if ident in methods else None
        if kind == "program":                       # a program a call command runs: its collaborator's factory
            ident = pygen.resolve_callee(model, ident) or ident     # a program definition's name: the unit it names
            return f"self.{factories[ident]}" if ident in factories else None
        if kind == "declared":
            return declared.get(ident) if ident in paths else None
        if ident in stores:
            return f"self.{stores[ident]}"
        if by_name.get(ident) in areas:
            return areas[by_name[ident]] if kind == "area" else None
        x = paths.get(ident)
        return f"self.ws.{x[kind]}" if x and x.get(kind) else None
    return names


def cics_value(entry: dict) -> str | None:
    """The runtime constant a platform value (routine `platform_values`) is written as, e.g. `dfh.RESP["NOTFND"]`
    for DFHRESP(NOTFND); None when the runtime has none (the value has no number or character in the model, or the
    name is not a constant the runtime lists)."""
    if entry.get("value") is None:
        return None
    for lang, t in _command_tables().items():
        consts = set().union(*common.runtime_platform_at(RUNTIMES, [lang])["constants"].values() or [set()])
        for rule in t.get("values") or []:
            m = re.match(rule["match"], str(entry.get("name", "")))
            if m and (not rule.get("constant") or entry["name"] in consts):
                return m.expand(rule["write"])
    return None


# --------------------------------------------------------------------------- compact generated APIs (bundles)

API_LEGEND = ("The generated classes' api lists are compact. A field line `<f>: <type> [<source name>, length <n>]` also "
              "has display_<f>(), <f>_area() and initialize_<f>(replacing=None) (python-target.md), and the "
              "constant <F>_LENGTH = <n> when a length is shown. `<Class>: record class [standard record methods]` "
              "stands for <Class>(field=value, ...), <Class>(area), initialize(replacing=None), area(), to_bytes(), "
              "from_bytes(b) and copy(). A mark †<n> stands for the text generated_notes gives it.")
_PFX = r"(?:[A-Z][A-Za-z0-9_]*: )*"
_FIELD = re.compile(rf"^(?P<p>{_PFX})(?P<f>[a-z_][a-z0-9_]*): (?P<rest>.+)$")
_INIT = re.compile(rf"^(?P<p>{_PFX})initialize_(?P<f>[a-z_][a-z0-9_]*)\(replacing=None\) -> None \(INITIALIZE of (?P<n>[^()]+)\)$")
_LENGTH = re.compile(rf"^(?P<p>{_PFX})(?P<F>[A-Z_][A-Z0-9_]*)_LENGTH = (?P<n>.+)$")
_RECORD = re.compile(rf"^(?P<p>{_PFX})(?P<c>[A-Z][A-Za-z0-9_]*): (?P=c)\(field=value, \.\.\.\)")
_RECORD_METHODS = ["{c}(field=value, ...) -> new bytes (X'00', then initial values), then those fields set",
                   "{c}(area) -> a view over existing bytes",
                   "initialize(replacing=None) -> None (INITIALIZE by IBM's rules; replacing: {{category: value}})",
                   "area() -> Area", "to_bytes() -> bytes", "from_bytes(b) -> None", "copy() -> {c} (its own bytes)"]


def compact_api(api: list) -> list:
    """One generated class's api lines for a bundle, the methods every field and record class has folded away
    (API_LEGEND says how to read the result): a field's display_<f>(), <f>_area() and initialize_<f>() lines go, its
    source name and <F>_LENGTH join its line in [...]; a record class's seven standard methods become one line where
    the first stood. A field folds only when both display_<f>() and <f>_area() are listed; any other line is kept."""
    have = set(api)
    inits, lengths = {}, {}
    for a in api:
        m = _INIT.match(a)
        if m:
            inits[(m["p"], m["f"])] = (a, m["n"])
        m = _LENGTH.match(a)
        if m:
            lengths[(m["p"], m["F"])] = (a, m["n"])
    drop, fold, at = set(), {}, {}
    for a in api:
        m = _FIELD.match(a)
        if not m or m["rest"].startswith("Area"):
            continue
        p, f = m["p"], m["f"]
        disp, area = f"{p}display_{f}() -> str", f"{p}{f}_area() -> Area (its bytes)"
        if disp not in have or area not in have:
            continue
        drop |= {disp, area}
        extra = []
        for found, label in ((inits.get((p, f)), ""), (lengths.get((p, f.upper())), "length ")):
            if found:
                drop.add(found[0])
                extra.append(label + found[1])
        fold[a] = a + (" [" + ", ".join(extra) + "]" if extra else "")
    for a in api:
        m = _RECORD.match(a)
        if m:
            std = [f"{m['p']}{m['c']}: " + s.format(c=m["c"]) for s in _RECORD_METHODS]
            if all(s in have for s in std):
                drop |= set(std)
                at[std[0]] = f"{m['p']}{m['c']}: record class [standard record methods]"
    return [at[a] if a in at else fold.get(a, a) for a in api if a in at or a not in drop]


# --------------------------------------------------------------------------- answers


def code_template(u) -> str:
    return f"class {u['name']}:\n    ..."


def test_file(tgt) -> str:
    part = tgt["part"]
    name = ident(tgt["units"][0]["name"]) + (f"_part{part['n']}" if part and part["of"] > 1 else "")
    return f"{tgt['test_dir']}/test_{name}.py"


def normalize_members(mem: str) -> str:
    """Members at any indentation, tabs or spaces: dedented, tabs expanded."""
    return textwrap.dedent(mem.expandtabs(4)).strip("\n")


def check_members(mem: str, name: str, sk=None) -> list:
    errs = []
    text = normalize_members(mem)
    if re.search(rf"^class\s+{re.escape(name)}\b", text, re.M):
        errs.append(f"no `class {name}` line (the script writes the class)")
    if re.search(r"^(from\s+\S+\s+import|import)\s", text, re.M):
        errs.append("no import lines in the members: put them in `imports`")
    reserved = {"__init__"}
    if sk:
        reserved |= {c["name"] for c in sk.get("collaborators", [])}
        if sk.get("storage_field"):
            reserved.add(sk["storage_field"])
    for r in sorted(reserved):
        if re.search(rf"^def\s+{re.escape(r)}\s*\(", text, re.M):
            errs.append(f"`{r}` is reserved by the skeleton (the script writes it)")
    try:
        compile("class _Members:\n" + textwrap.indent(text, "    ") + "\n", "members", "exec")
    except SyntaxError as e:
        errs.append(f"not valid Python as class members: line {e.lineno}: {e.msg}")
    return errs


IMPORT_RE = re.compile(r"(from\s+\.?[\w.]+\s+import\s+[\w, ]+|import\s+[\w.]+(\s+as\s+\w+)?)")


def check_imports(imports) -> list:
    return [f"imports: {imp!r} is not an import line (write e.g. `from decimal import Decimal`)"
            for imp in imports or [] if not IMPORT_RE.fullmatch(str(imp).strip())]


def check_code(path: str, text: str, u) -> list:
    errs = []
    if not re.search(rf"^class\s+{re.escape(u['name'])}\b", text, re.M):
        errs.append(f"{path}: must define `class {u['name']}` at the top level")
    try:
        compile(text, path, "exec")
    except SyntaxError as e:
        errs.append(f"{path}: not valid Python: line {e.lineno}: {e.msg}")
    return errs


def test_path_rule(p: str, tdir: str):
    base = p.rsplit("/", 1)[-1]
    if not p.startswith(tdir + "/") or "/" in p[len(tdir) + 1:] or not (base.startswith("test_") and base.endswith(".py")):
        return f"tests: {p} must be {tdir}/test_<name>.py"
    return None


def support_path_rule(p: str, tdir: str):
    base = p.rsplit("/", 1)[-1]
    if not p.startswith(tdir + "/") or not base.endswith(".py") or base.startswith("test_") or base == "conftest.py":
        return f"support: {p} must be {tdir}/<name>.py, not test_*.py or conftest.py (test helpers only)"
    return None


def equivalence_answer(name: str, tdir: str, base: str) -> dict:
    mod = f"{ident(name)}_equivalence"
    return {"path": f"{tdir}/{mod}.py", "required": "def run(case: EquivalenceCase) -> EquivalenceResult:",
            "template": f"from {base}.support.equivalence import EquivalenceCase, EquivalenceResult\n\n\n"
                        f"def run(case: EquivalenceCase) -> EquivalenceResult:\n    ...  (inputs and outputs are "
                        f"keyed by the names in the unit's observable; decimals as exact strings)"}


def support_api(base):
    return {"package": base + ".support", "api": [
        "decimals.rounding(model_name: str) -> mode  ('half-up', 'half-even', 'truncate', 'none')",
        "decimals.fit(v: Decimal, precision: int, scale: int, mode) -> Fit (value: Decimal | None, size_error: bool, "
        "ok: bool)",
        "decimals.truncate_high(v, precision, scale, mode) -> Decimal",
        "decimals.exact(v, precision, scale, mode) -> Decimal (raises ArithmeticError)",
        "decimals.unsigned(v) -> Decimal",
        "fixed_text.fit(v: str, length: int, padding='space-right') -> str; fixed_text.spaces(length) -> str",
        "ref.Ref(value): .value, get(), set(value)  (out / inout parameters)",
        "keyed_store.KeyedStore[K, R] (Protocol): read(key), read_for_update(key) (locks), rewrite(key, record) "
        "(needs and releases the lock), write(key, record), delete(key) -> StoreResult; unlock(key) (does nothing when the "
        "key is not locked: safe at the end of a task on every path); browse (one per store): "
        "startbr(key, gteq=True), readnext(), readprev() (StoreResult with key), endbr()",
        "keyed_store.StoreResult(resp: Resp, record: R | None, key): .normal (key: of the record a browse returned)",
        "keyed_store.Resp: NORMAL, NOT_FOUND, DUPLICATE, LOCKED, NOT_LOCKED, ERROR, ENDFILE, INVREQ, LENGERR (an enum: a numeric response field "
        "of the source keeps the member's position, list(Resp).index(r.resp); NORMAL is 0)",
        "commit.Commit (Protocol): commit(), rollback()",
        "blocker_error.BlockerError(blocker: str, evidence: str)",
        "equivalence.EquivalenceCase(name, inputs: dict, outputs: dict, stores: {store id: {'before': rows, "
        "'after': rows}}, raises: str | None)",
        "equivalence.EquivalenceResult(outputs: dict, stores_after: {store id: rows}, raised: str | None)",
        "tests and default wiring: keyed_store.InMemoryKeyedStore(copy=None, collation=None) (copy: how records are "
        "copied in and out, default deepcopy; collation: a code page whose byte order a browse follows, default the "
        "keys' own order): put(key, record), get(key), is_locked(key), any_locked(), end_of_task(), .records "
        "(dict key -> record); commit.InMemoryCommit(): .points (list of 'commit' / 'rollback'), on_end(f)",
        "per blocker, in its module: Recording<Name> (.calls: list of argument lists)"]}


# --------------------------------------------------------------------------- plan: project and generated code


def write(repo: Path, rel: str, text: str):
    """Write src/<rel> and give every package directory under src/ an __init__.py."""
    p = repo / "src" / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    d = p.parent
    while d != repo / "src":
        (d / "__init__.py").touch(exist_ok=True)
        d = d.parent
    return p


def _deps(st, model):
    deps = []
    if any(x["store"].startswith("table:") for u in model.units.values() for x in u.get("stores", [])):
        deps.append("sqlalchemy>=2.0")
    if (st.get("start") or "none") in ("rest", "both"):
        deps += ["fastapi>=0.110", "httpx>=0.27"]
    return deps


def _pyproject(repo, st, model):
    txt = (TEMPLATES / "pyproject.toml.tmpl").read_text()
    deps = "".join(f'\n    "{d}",' for d in _deps(st, model))
    pkg = st["package"]
    scripts = ""
    if (st.get("start") or "none") in ("cli", "both") and model.starts()[0]:
        scripts = f'\n[project.scripts]\n{pkg.replace("_", "-")} = "{pkg}.__main__:main"\n'
    txt = (txt.replace("@NAME@", pkg.replace("_", "-")).replace("@PKG@", pkg).replace("@DEPS@", deps)
           .replace("@SCRIPTS@", scripts).replace("@INDEX_ID@", st["index_id"])
           .replace("@INDEX_VERSION@", st["index_version"]))
    (repo / "pyproject.toml").write_text(txt)


RUNTIMES = Path(__file__).resolve().parent.parent / "runtimes"


def runtime_languages(model) -> list:
    """Source languages of the model that have a runtime pack in this skill."""
    return [x for x in (model.model.get("languages") or []) if (RUNTIMES / str(x) / "python").is_dir()]


def runtime_package(base: str, lang: str) -> str:
    return f"{base}.runtime.{lang}"


CI_FILES = {"Dockerfile": "Dockerfile", ".dockerignore": "dockerignore", ".github/workflows/build.yml": "build.yml"}


def scaffold_ci(repo: Path):
    """A Dockerfile that builds and tests the project from a clean checkout, and a CI workflow; written once (the
    user may edit them), with no host path and no key."""
    for rel, name in CI_FILES.items():
        f = repo / rel
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text((TEMPLATES / "ci" / name).read_text())


def runtime_info(base: str, model) -> list:
    """The runtime packs the converted code calls: their package and the API reference to read (relative to the
    skill folder)."""
    return [{"package": runtime_package(base, lang), "api": f"runtimes/{lang}/python/API.md"}
            for lang in runtime_languages(model)]


def scaffold(repo: Path, st, model):
    scaffold_ci(Path(repo))
    pkg = st["package"]
    langs = runtime_languages(model)
    if langs:
        write(repo, f"{pkg}/runtime/__init__.py", '"""Runtime packs of the source languages (copied by the converter)."""\n')
    for lang in langs:
        for f in sorted((RUNTIMES / lang / "python").glob("*.py")):
            write(repo, f"{pkg}/runtime/{lang}/{f.name}", f.read_text())
        if (RUNTIMES / lang / "python" / "profiles.json").exists():     # the runtime's data (profiles.py reads it)
            write(repo, f"{pkg}/runtime/{lang}/profiles.json",
                  (RUNTIMES / lang / "python" / "profiles.json").read_text(encoding="utf-8"))
    _pyproject(repo, st, model)
    gi = repo / ".gitignore"
    have = gi.read_text().splitlines() if gi.exists() else []
    add = [x for x in (TEMPLATES / "gitignore").read_text().splitlines() if x and x not in have]
    if add:
        gi.write_text("\n".join(have + add) + "\n")
    write(repo, f"{pkg}/__init__.py", f'"""Converted from codemap model {st["index_id"]} by convert-to-python."""\n')
    for f in sorted((TEMPLATES / "support").glob("*.py")):
        write(repo, f"{pkg}/support/{f.name}", f.read_text())
    (repo / TEST_ROOT).mkdir(parents=True, exist_ok=True)
    (repo / TEST_ROOT / "conftest.py").write_text((TEMPLATES / "conftest.py").read_text())


def scaffold_paths(repo, st) -> list:
    return list(CI_FILES) + _scaffold_paths(repo, st)


def _scaffold_paths(repo, st) -> list:
    return ["pyproject.toml", f"src/{st['package']}/__init__.py", f"src/{st['package']}/support",
            f"src/{st['package']}/runtime", f"{TEST_ROOT}/conftest.py"]


def generate(repo: Path, m, st, header) -> tuple:
    ctx = make_ctx(st["package"], m)
    gen, notes = {}, []
    langs = set(runtime_languages(m))

    def bytes_for(owner, fields):
        lang = core_layout.language_of(owner)
        return runtime_package(st["package"], lang) if lang in langs and core_layout.has_layout(fields) else None
    for tid, t in m.types.items():
        fq = ctx.fqn(tid)
        mod, name = fq.rsplit(".", 1)
        rt = bytes_for(t, t["fields"])
        if rt:
            src, api, n = pybytes.record_class(name, t, mod, header([tid], common.all_evidence(t)), ctx, rt)
        else:
            src, api, n = pygen.record_class(name, t["fields"], mod, header([tid], common.all_evidence(t)), ctx)
        rel = mod.replace(".", "/") + ".py"
        write(repo, rel, src)
        gen[fq] = {"kind": "type", "source_ids": [tid], "api": api, "files": ["src/" + rel]}
        notes += n
    for uid, u in m.units.items():
        if u.get("kind") == "module" and u.get("fields"):
            fq = storage_fqn(ctx, uid)
            mod, name = fq.rsplit(".", 1)
            rt = bytes_for(u, u["fields"])
            if rt:
                src, api, n = pybytes.storage_class(name, u["fields"], mod,
                                                    header([uid], common.all_evidence(u["fields"])), ctx, rt)
            else:
                src, api, n = pygen.record_class(name, u["fields"], mod,
                                                 header([uid], common.all_evidence(u["fields"])), ctx)
            rel = mod.replace(".", "/") + ".py"
            write(repo, rel, src)
            gen[fq] = {"kind": "storage", "source_ids": [uid], "api": api, "files": ["src/" + rel]}
            notes += n
    for bid in m.blockers():
        files, api, n = pygen.blocker_files(m, bid, ctx, header([bid], m.blockers()[bid].get("evidence", [])))
        notes += n
        paths = []
        for rel, src in files.items():
            write(repo, rel, src)
            paths.append("src/" + rel)
        bq = ctx.blocker_fqn(bid)
        mod, name = bq.rsplit(".", 1)
        gen[bq] = {"kind": "blocker", "source_ids": [bid], "api": api, "files": paths, "stub": f"{mod}.{name}Stub",
                   "fake": f"{mod}.Recording{name}"}
        if pygen.provided_args(m, bid, ctx) is not None:
            gen[bq]["provided"] = f"{mod}.{name}Provided"
    return gen, notes


# --------------------------------------------------------------------------- place: assembling a split unit


def default_imports(base):
    return ["from decimal import Decimal",
            f"from {base}.support import decimals, fixed_text",
            f"from {base}.support.blocker_error import BlockerError",
            f"from {base}.support.commit import Commit",
            f"from {base}.support.keyed_store import KeyedStore, Resp, StoreResult",
            f"from {base}.support.ref import Ref"]


def assemble_text(model, st, unit, ctx, parts, sk, order) -> tuple:
    fq = sk["class_fqn"]
    mod, name = fq.rsplit(".", 1)
    imports = default_imports(st["package"]) + list(sk.get("imports", []))
    if sk.get("storage_fqn"):
        smod, scls = sk["storage_fqn"].rsplit(".", 1)
        imports.append(f"from {smod} import {scls}")
    imports += [i for p in parts for i in p.get("imports", [])]
    imports = list(dict.fromkeys(i.strip() for i in imports))
    decl = sk.get("declaration")
    lines = ["from __future__ import annotations", ""] + imports + ["", ""]
    lines.append(decl["header"] if decl else f"class {name}:")
    lines.append(f'    """Converted unit {unit["id"]} ({unit.get("lang_kind") or unit.get("kind")}), assembled from '
                 f'{", ".join(order)}, part 1 first."""')
    if sk.get("constructor"):
        lines += ["", f"    {sk['constructor']}:"]
        body = []
        if sk.get("storage_fqn"):
            body.append(f"        self.{sk['storage_field']} = {sk['storage_fqn'].rsplit('.', 1)[1]}()"
                        f"  # the unit's data (one instance per run)")
        body += [f"        self.{c['name']} = {c['name']}" for c in sk["collaborators"]]
        lines += body or ["        pass"]
    for n, p in enumerate(parts, 1):
        lines += ["", f"    # ---- part {n}/{len(parts)}: {p['item']} ({', '.join(p['routines'])})"]
        lines += [textwrap.indent(normalize_members(p["members"]), "    ")]
    return unit_file(fq), "\n".join(lines)


# --------------------------------------------------------------------------- finish


def equivalence_test(st, u, uid, cases_name) -> tuple:
    adapter = f"{ident(u['name'])}_equivalence.py"
    src = ((TEMPLATES / "test_equivalence.py.tmpl").read_text().replace("@PKG@", st["package"])
           .replace("@UNIT_ID@", uid).replace("@CASES@", cases_name).replace("@ADAPTER@", adapter))
    return f"{test_dir(u['package'])}/test_{ident(u['name'])}_equivalence.py", src


def start_points(repo, st, model, ctx, starts, header) -> dict:
    """__main__.py (cli) and api.py (rest) for --start; the wiring comes in finish."""
    start = st.get("start") or "none"
    _pyproject(repo, st, model)
    if start == "none" or not starts:
        return {}
    files = pystart.plan_files(st["package"], start, header([x["unit"] for x in starts], []))
    for rel, src in files.items():
        write(repo, rel, src)
    return {f"{st['package']}.(start)": {"kind": "start", "source_ids": [x["unit"] for x in starts], "api": [],
                                         "files": ["src/" + rel for rel in files]}}


def wiring(repo, st, model, done, ctx, starts, header) -> tuple:
    """wiring.py (regenerated), stores.py (written once: the place to plug real data in), the smoke test."""
    if not starts:
        return [], []
    pkg = st["package"]
    w = pystart.Wiring(model, ctx, done, common.bindings(repo, model, sys.modules[__name__]))
    sp = repo / "src" / pkg / "stores.py"
    wsrc, ssrc, tsrc, notes = pystart.finish_files(pkg, st.get("start"), starts, w, header, sp.exists(),
                                                   sp.read_text() if sp.exists() else "")
    write(repo, f"{pkg}/wiring.py", wsrc)
    written = [f"src/{pkg}/wiring.py"]
    if ssrc is not None:
        write(repo, f"{pkg}/stores.py", ssrc)
        written.append(f"src/{pkg}/stores.py")
    (repo / TEST_ROOT).mkdir(parents=True, exist_ok=True)
    (repo / TEST_ROOT / "test_start_smoke.py").write_text(tsrc, encoding="utf-8")
    written.append(f"{TEST_ROOT}/test_start_smoke.py")
    return written, notes


def project_python():
    """The interpreter that runs the converted project's tests: $CONVERT_PYTHON, else this one."""
    return os.environ.get("CONVERT_PYTHON") or sys.executable


BATCH = '''"""The batch programs: each runs as a run unit (RETURN-CODE from 0, STOP RUN ends it, files closed at the
end). `python -m @PKG@.batch <program> [parm]`: the exit status is RETURN-CODE modulo 256."""
from __future__ import annotations

import sys

from @RT@ import profiles as _profiles
from @RT@ import program as _program
@IMPORTS@

PROGRAMS = @PROGRAMS@
# the application's platform profile (model.json `platform_profile`): every program runs under it
PROFILE: dict = @PROFILE@


def run(name: str, parm: str = "") -> int:
    """Runs program `name` with the run's parameter text; returns RETURN-CODE."""
    def body() -> None:
@BRANCHES@
        raise ValueError(f"unknown program {name}; known: {PROGRAMS}")
    with _profiles.use(PROFILE):
        return _program.run(body)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    return _program.exit_status(run(args[0] if args else "", args[1] if len(args) > 1 else ""))


if __name__ == "__main__":
    sys.exit(main())
'''

ORACLE_TEST = '''"""Every recorded case of the original programs (ORACLE_CASES: one folder per program, one per case): rc, stdout,
stderr and each output file must be identical. Skipped when ORACLE_CASES is not set."""
import os
from pathlib import Path

import pytest

from @PKG@ import batch
from @RT@ import oracle_case

ROOT = os.environ.get("ORACLE_CASES")
NO_ENTRY = @NO_ENTRY@   # programs with no batch entry point in the model: their cases cannot run yet
CASES = sorted((d.name, c) for d in (sorted(Path(ROOT).iterdir()) if ROOT else []) if d.is_dir()
               for c in sorted(d.iterdir()) if (c / "case.json").exists())


@pytest.mark.skipif(not ROOT, reason="ORACLE_CASES is not set: no oracle case runs")
@pytest.mark.parametrize("program,case", CASES or [("", Path("."))], ids=[f"{p}/{c.name}" for p, c in CASES] or ["none"])
def test_oracle_case(program, case):
    if not program:
        pytest.skip("no recorded case")
    if program not in batch.PROGRAMS:
        pytest.skip(f"{program}: " + ("no batch entry in the model" if program in NO_ENTRY else "not converted yet"))
    run = oracle_case.run(case, lambda parm: batch.run(program, parm), profile=batch.PROFILE)
    assert oracle_case.compare(case, run) == []
'''


def batch(repo, st, model, done, ctx, starts, header, with_cases) -> tuple:
    """<package>/batch.py (the batch programs: run(program, parm) as a run unit, and main), and, with oracle cases,
    tests/test_oracle_cases.py (one test per recorded case of each program). Returns (written paths, notes)."""
    langs = runtime_languages(model)
    if not langs:
        return [], [f"{', '.join(x['unit'] for x in starts)}: no runtime pack for {model.model.get('languages')}: "
                    f"no batch launcher"]
    pkg = st["package"]
    rt = runtime_package(pkg, langs[0])
    w = pystart.Wiring(model, ctx, done, common.bindings(repo, model, sys.modules[__name__]))
    names = [model.units[x["unit"]]["name"] for x in starts]
    branches = [f"        if name == {n!r}:\n            _program.set_return_code({w.build(x['unit'])}.run(parm))\n"
                f"            return" for n, x in zip(names, starts)]
    prof, note = platform_profile(model, langs[0])
    src = (BATCH.replace("@PKG@", pkg).replace("@RT@", rt).replace("@IMPORTS@", "\n".join(sorted(w.imports)))
           .replace("@PROGRAMS@", repr(names)).replace("@BRANCHES@", "\n".join(branches))
           .replace("@PROFILE@", repr(prof)))
    write(repo, f"{pkg}/batch.py", header + "\n" + src)
    paths = [f"src/{pkg}/batch.py"]
    if with_cases:
        t = repo / TEST_ROOT / "test_oracle_cases.py"
        t.parent.mkdir(parents=True, exist_ok=True)
        batch_units = {x["unit"] for x in model.starts()[0] if "batch" in x["kinds"]}
        no_entry = sorted(u["name"] for uid, u in model.units.items() if uid not in batch_units)
        t.write_text(header + "\n" + ORACLE_TEST.replace("@PKG@", pkg).replace("@RT@", rt)
                     .replace("@NO_ENTRY@", repr(no_entry)), encoding="utf-8")
        paths.append(f"{TEST_ROOT}/test_oracle_cases.py")
    return paths, list(w.problems) + ([note] if note else []) + [profile_summary(prof, note)]


# --------------------------------------------------------------------------- request handlers (finish)


def _elementary(t: dict):
    """(name -> (offset, length)) of the elementary items of a record type, at absolute offsets; an item inside a
    table, or a name used twice, is left out (it has no one offset)."""
    out, dup = {}, set()

    def walk(nodes, base):
        for n in nodes:
            if n.kind == "group":
                walk(n.children, base + n.offset)
            elif n.kind == "elementary" and n.length is not None:
                if n.name in out or n.name in dup:
                    dup.add(n.name)
                    out.pop(n.name, None)
                else:
                    out[n.name] = (base + n.offset, n.length)
    walk([core_layout.node(f) for f in t.get("fields") or []], 0)
    return out


def screen_layouts(model, suffixes: dict) -> tuple:
    """([(map, mapset, input length, output length, [(name, length_at, attr_at, data_at, length, out_at, color_at)])],
    notes): one layout per screen document, from its symbolic records' byte offsets; a screen whose records the model
    does not hold, or a named field without its symbolic items, is left out and named in the notes."""
    out, notes = [], []
    for sid, sc in sorted(model.screens.items()):
        sym = sc.get("symbolic") or {}
        tin, tout = model.types.get(sym.get("input")), model.types.get(sym.get("output"))
        if not tin or not tout:
            notes.append(f"{sid}: no symbolic record type document ({sym.get('input')}, {sym.get('output')}): left "
                         f"out of the screen layouts")
            continue
        flat = [t for t in (tin, tout) if not core_layout.has_layout(t.get("fields") or [])
                or any(f.get("offset") is None for f in t.get("fields") or [])]
        if flat:
            notes.append(f"{sid}: the model gives {', '.join(t['id'] for t in flat)} no byte layout (offsets and "
                         f"lengths): left out of the screen layouts")
            continue
        ins, outs = _elementary(tin), _elementary(tout)
        fields, missing = [], []
        for f in sc.get("fields") or []:
            name = f.get("name")
            if not name:
                continue
            ln, data, o = ins.get(name + suffixes["length"]), ins.get(name + suffixes["input"]), \
                outs.get(name + suffixes["output"])
            attr = ins.get(name + suffixes["attr"]) or ins.get(name + suffixes["flag"])
            color = outs.get(name + suffixes["color"])
            if None in (ln, data, o, attr):
                missing.append(name)
                continue
            fields.append((name, ln[0], attr[0], data[0], data[1], o[0], color[0] if color else None))
        if missing:
            notes.append(f"{sid}: field(s) {', '.join(missing)} have no symbolic items in {sym.get('input')} / "
                         f"{sym.get('output')}: left out of the screen layouts")
            continue
        lengths = [t.get("length") or core_layout._extent([core_layout.node(x) for x in t.get("fields") or []])
                   for t in (tin, tout)]
        out.append((sc["map"], sc["mapset"], lengths[0], lengths[1], fields))
    return out, notes


def _row_fields(ctx, t: dict) -> tuple:
    """(name -> (value path, area path), numbers, overlays) of a record type's elementary items, for rows.Record."""
    paths = pybytes.field_paths(ctx, t=t)
    found, dup, numbers, overlays = {}, set(), set(), set()

    def walk(nodes, over):
        for n in nodes:
            o = over or bool(n.overlays)
            if n.kind == "group":
                walk(n.children, o)
                continue
            p = paths.get(n.id) or {}
            if n.kind != "elementary" or n.type.get("t") not in ("text", "int", "decimal") or not p.get("value"):
                continue
            if n.name in found or n.name in dup:
                dup.add(n.name)
                found.pop(n.name, None)
                continue
            found[n.name] = (p["value"], p["area"])
            if n.type.get("t") != "text":
                numbers.add(n.name)
            if o:
                overlays.add(n.name)
    walk([core_layout.node(f) for f in t.get("fields") or []], False)
    return found, numbers & set(found), overlays & set(found)


def builtin_profiles(lang: str) -> dict:
    """The platform profiles the language's runtime pack knows by name (its profiles.json)."""
    f = RUNTIMES / lang / "python" / "profiles.json"
    return json.loads(f.read_text(encoding="utf-8"))["profiles"] if f.exists() else {}


def platform_profile(model, lang: str) -> tuple:
    """(the platform profile the converted programs run under, a note or None): model.json's `platform_profile`
    (schema 0.7) as it is; an export that states none (before 0.7) gets the runtime pack's default profile (its
    commands table `handlers.profile`, a built-in name), marked "source": "default", and a note saying so."""
    p = model.platform_profile()
    if p is not None:
        return p, None
    name = pygen.platform_commands(lang)["handlers"]["profile"]
    return ({**builtin_profiles(lang)[name], "source": "default"},
            f"the model states no platform profile (schema {model.model.get('schema_version')}): the converted "
            f"programs run under the built-in {name} profile")


def profile_summary(prof: dict, note) -> str:
    """finish's summary line naming the platform profile every converted program runs under."""
    where = ("the runtime's built-in default: the model states none" if note else
             "codemap's default: the export was given none" if prof.get("source") == "default" else
             f"codemap's built-in {prof.get('name')} profile, in model.json" if prof.get("source") == "builtin" else
             "model.json")
    nums = prof.get("numbers") or {}
    keys = ", ".join(f"{k} {'none' if v is None else v}" for k, v in prof.items()
                     if k not in ("name", "source", "numbers", "defaults") and not k.startswith("_"))
    dflt = (f"; defaults (not stated for the application): {', '.join(prof['defaults'])}"
            if prof.get("defaults") else "")
    return (f"platform profile: {prof.get('name')} ({where}): {keys}, numbers "
            + " / ".join(f"{k} {v}" for k, v in nums.items()) + dflt + "; every converted program runs under it")


def _profile_note(prof: dict, note) -> str:
    if note:
        return f"The model states no platform profile: this is the runtime's built-in {prof['name']} profile."
    if prof.get("source") == "default":
        return (f"The export was given no profile: this is codemap's default ({prof['name']}), as model.json states "
                f"it.")
    dflt = (f" Its defaults (not stated for the application): {', '.join(prof['defaults'])}."
            if prof.get("defaults") else "")
    if prof.get("source") == "builtin":
        return f"From model.json (codemap's built-in {prof['name']} profile).{dflt}"
    return f"From model.json (the application's profile file, {prof['name']}).{dflt}"


def program_definitions(model, notes: list | None = None) -> dict:
    """model.json `program_definitions` as the runtime reads them: name -> {"program": the name of the unit it names,
    or None}, with "conflict" (the units it names) when it names two: nothing is chosen. A unit the model does not
    hold (or holds with no name) is never named by guess: the definition names no program (an XCTL to it is the
    platform's program-not-available condition) and `notes` says so."""
    out = {}
    for name, d in sorted(model.program_definitions().items()):
        uid = d.get("unit")
        prog = (model.units.get(uid) or {}).get("name") if uid else None
        if uid and not prog and notes is not None:
            notes.append(f"program definition {name}: its unit {uid} is not a unit of the model with a name: it names "
                         f"no program here (a transfer to {name} finds no program)")
        e = {"program": prog or None}
        if d.get("conflict"):
            e["conflict"] = list(d["conflict"])
        out[name] = e
    return out


def td_definitions(model, lang: str) -> dict:
    """The region's TD queues as the request handlers read them, from model.json `definitions` (0.7): the runtime
    pack's `handlers.td_queues` names the definition type and attributes (the scripts name no platform): each queue
    whose kind attribute is the TD value -> its destination type (None when not given, or definitions disagree:
    a conflict entry keeps no attributes; the handlers refuse every command on such a queue, never take it as one
    kind)."""
    spec = ((_command_tables().get(lang) or {}).get("handlers") or {}).get("td_queues") or {}
    if not spec:
        return {}
    defs = (model.model.get("definitions") or {}).get(spec["definition"]) or {}
    out = {}
    for name, d in sorted(defs.items()):
        if d.get("conflict"):
            out[name] = None
        elif (d.get("attributes") or {}).get(spec["kind"]) == spec["value"]:
            out[name] = d["attributes"].get(spec["dest_type"])
    return out


def known_programs(model) -> list:
    """The names of every program the model knows: its program units (modules) and the programs its transactions
    start (model.json `transactions`: transaction id -> unit id), sorted."""
    names = {u["name"] for u in model.units.values() if u.get("kind") == "module" and u.get("name")}
    for uid in (model.model.get("transactions") or {}).values():
        names.add((model.units.get(uid) or {}).get("name") or str(uid).rsplit(":", 1)[-1])
    return sorted(names)


def _sig(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _template(lang: str, name: str) -> str:
    return (RUNTIMES / lang / "python" / "templates" / name).read_text(encoding="utf-8")


def handlers(repo, st, model, done, ctx, header, cases_root) -> tuple:
    """The programs run per request (their runtime pack's commands table has `handlers`): <package>/screen_layouts.py
    (the map layouts), <package>/handlers.py (PROGRAMS, RECORDS, run: the request entry) and, with oracle cases, the
    test running each request case. Returns (written paths, notes)."""
    units = {uid: u for uid, u in model.units.items() if common.command_unit(u)
             and (pygen.platform_commands(u.get("language")) or {}).get("handlers")}
    if not units:
        return [], []
    lang = next(iter(units.values()))["language"]
    table = pygen.platform_commands(lang)
    spec = table["handlers"]
    pkg, rt = st["package"], runtime_package(st["package"], lang)
    written, notes = [], []
    layouts, more = screen_layouts(model, spec["map_suffixes"])
    notes += more
    rows = []
    for mp, ms, n_in, n_out, fields in layouts:
        fs = "".join(f"\n        MapField({nm!r}, length_at={a}, attr_at={b}, data_at={c}, length={d}, out_at={e}, "
                     f"color_at={g}),"for nm, a, b, c, d, e, g in fields)
        rows.append(f"    ({mp!r}, {ms!r}): MapLayout({mp!r}, {ms!r}, input_record_length={n_in}, "
                    f"output_record_length={n_out}, fields=({fs}\n    )),")
    mod, tmpl = spec["layouts"]
    write(repo, f"{pkg}/{mod}.py", header + "\n" + _template(lang, tmpl).replace("@RT@", rt)
          .replace("@LAYOUTS@", "\n".join(rows)))
    written.append(f"src/{pkg}/{mod}.py")

    w = pystart.Wiring(model, ctx, done, common.bindings(repo, model, sys.modules[__name__]))
    sig = _sig(table["signature"])

    def placed(x):
        items = model.unit_items(x)
        return bool(items) and all(i in done for i in items)

    def request_unit(x):
        return common.command_unit(model.units[x]) and sig in [
            _sig(s) for led in done.values() for s in (led.get("signatures") or {}).get(x, [])]

    def request_args(uid):
        """The constructor arguments of a program run on the task `t`: the task, its stores, and for a program it
        runs through the platform (a factory collaborator) a function building a fresh one from _BUILD."""
        sk = pygen.skeleton(model, model.units[uid], ctx, common.bindings(repo, model, sys.modules[__name__])) or {}
        args = []
        for c in sk.get("collaborators") or []:
            if c.get("platform"):
                args.append("t")
            elif c.get("store"):
                args.append(f"_store(stores, {c['store']!r})")
                if c["store"] not in store_ids:
                    store_ids.append(c["store"])
            elif c.get("factory") and placed(c["unit"]) and request_unit(c["unit"]):
                # a fresh program per call, built when called (_BUILD is looked up then: no depth, cycles too)
                args.append(f"lambda: _BUILD[{model.units[c['unit']]['name']!r}](t, stores)")
            elif c.get("factory"):
                notes.append(f"{uid}: its collaborator {c['name']} ({c['type']}) is not a translated request program: "
                             f"build it by hand")
                args.append(f"_missing({c['name']!r})")
            else:
                before = set(w.stores)
                expr = w.build(c["unit"]) if c.get("unit") else None
                if c.get("blocker"):
                    bmod, bcls = ctx.blocker_fqn(c["blocker"]).rsplit(".", 1)
                    kind = "Provided" if pygen.provided_args(model, c["blocker"], ctx) is not None else "Stub"
                    w.imports.add(f"from {bmod} import {bcls}{kind}")
                    expr = f"{bcls}{kind}()"
                if expr is None or set(w.stores) != before:
                    notes.append(f"{uid}: its collaborator {c['name']} ({c['type']}) is not built by the request "
                                 f"handlers: build it by hand")
                    expr = f"_missing({c['name']!r})"
                args.append(expr)
        return args
    progs, build, store_ids, lengths = [], [], [], []
    for uid, u in sorted(units.items(), key=lambda kv: kv[1]["name"]):
        items = model.unit_items(uid)
        if not items or any(i not in done for i in items):
            continue
        if sig not in [_sig(s) for led in done.values() for s in (led.get("signatures") or {}).get(uid, [])]:
            notes.append(f"{uid}: placed without `{table['signature']}`: not in the request handlers")
            continue
        args = request_args(uid)
        progs.append((u["name"], w.cls(uid)))
        area = next((f for f in u.get("fields") or [] if f.get("name") == spec.get("request_area")), None)
        if area is not None:
            n = core_layout.node(area).length
            if n is None:
                notes.append(f"{uid}: {area['id']} has no byte length: read only as far as EIBCALEN")
            else:
                lengths.append(f"    {u['name']!r}: {n},")
        build.append(f"    {u['name']!r}: lambda t, stores: {w.cls(uid)}({', '.join(args)}),")
    if not progs:
        return written, notes
    records = []
    binds = model.store_bindings()
    for sid in store_ids:
        tid = (binds.get(sid) or {}).get("record")
        t = model.types.get(tid)
        if not t or not core_layout.has_layout(t.get("fields") or []):
            notes.append(f"{sid}: the model gives it no record type with a byte layout: its rows cannot be read")
            continue
        fields, numbers, overlays = _row_fields(ctx, t)
        cls = w.cls(tid)
        fs = "".join(f"\n        {n!r}: {v!r}," for n, v in fields.items())
        records.append(f"    {sid!r}: Record({cls}, {{{fs}\n    }}, numbers=frozenset({sorted(numbers)!r}), "
                       f"overlays=frozenset({sorted(overlays)!r})),")
    mod, tmpl = spec["module"]
    prof, note = platform_profile(model, lang)
    if note:
        notes.append(note)
    notes.append(profile_summary(prof, note))
    src = (_template(lang, tmpl).replace("@RT@", rt).replace("@PKG@", pkg)
           .replace("@IMPORTS@", "\n".join(sorted(w.imports)))
           .replace("@PROFILE_NOTE@", _profile_note(prof, note))
           .replace("@PROFILE@", repr(prof)).replace("@KNOWN@", repr(known_programs(model)))
           .replace("@DEFINITIONS@", repr(program_definitions(model, notes)))
           .replace("@TD_DEFINITIONS@", repr(td_definitions(model, lang)))
           .replace("@COMMAREA_LENGTHS@", "\n".join(lengths))
           .replace("@PROGRAMS@", "\n".join(f"    {n!r}: {c}," for n, c in progs))
           .replace("@RECORDS@", "\n".join(records)).replace("@BUILD@", "\n".join(build)))
    write(repo, f"{pkg}/{mod}.py", header + "\n" + src)
    written.append(f"src/{pkg}/{mod}.py")
    if cases_root:
        name, tmpl = spec["cases_test"]
        t = Path(repo) / TEST_ROOT / name
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(header + "\n" + _template(lang, tmpl).replace("@RT@", rt).replace("@PKG@", pkg), encoding="utf-8")
        written.append(f"{TEST_ROOT}/{name}")
        for n, _ in progs:
            if not (Path(cases_root) / n).is_dir():
                notes.append(f"{n}: no request case (no folder {n} in the cases): checked by compiling and its "
                             f"generated tests only")
    return written, notes


def build(repo, skip=False, env=None) -> tuple:
    if skip:
        return "skipped", "build: skipped (--no-build); run `python -m pytest` in the repository", []
    py = project_python()
    need = ["pytest"]
    txt = (Path(repo) / "pyproject.toml").read_text() if (Path(repo) / "pyproject.toml").exists() else ""
    need += [m for m, dep in (("sqlalchemy", "sqlalchemy"), ("fastapi", "fastapi"), ("httpx", "httpx")) if f'"{dep}' in txt]
    try:
        p = subprocess.run([py, "-c", f"import {', '.join(need)}"], capture_output=True, text=True)
    except OSError:
        return "skipped", f"build: not run ({py} cannot run); run `python -m pytest` in the repository", []
    if p.returncode != 0:
        missing = (p.stderr.strip().splitlines() or ["?"])[-1]
        return "skipped", (f"build: not run ({missing} in {py}); install the project's dependencies and run "
                           f"`python -m pytest` in the repository"), [missing]
    p = subprocess.run([py, "-m", "pytest", "-q"], cwd=repo, capture_output=True, text=True,
                       env=dict(os.environ, **(env or {})))
    tail = (p.stdout + p.stderr).strip().splitlines()[-40:]
    if p.returncode == 0:
        return "ok", "build: pytest passed", tail
    return "failed", "build: pytest FAILED", tail


_MODULE_NAMES = {"__file__", "__name__", "__doc__", "__spec__", "__loader__", "__package__", "__builtins__",
                 "__path__", "__annotations__", "__dict__"}


def _undefined(tree, text: str, rel: str, shift: int = 0) -> list:
    """Names a function, class or the module reads that nothing defines: not assigned or imported at module level,
    not a builtin. A module with a star import is not checked (its names cannot be known here)."""
    try:
        import builtins
        import symtable
    except ImportError:
        return []
    top = symtable.symtable(text, rel, "exec")
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree)):
        return []
    defined = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    known = defined | set(dir(builtins)) | _MODULE_NAMES
    missing = {s.get_name() for s in top.get_symbols() if s.is_referenced() and s.get_name() not in known}

    def walk(t):
        for c in t.get_children():
            for s in c.get_symbols():
                if s.is_referenced() and s.is_global() and not s.is_declared_global() and s.get_name() not in known:
                    missing.add(s.get_name())
            walk(c)
    walk(top)
    if not missing:
        return []
    first = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in missing:
            first[n.id] = min(first.get(n.id, n.lineno - shift), n.lineno - shift)
    return [f"{rel}:{first.get(x, '?')}: name '{x}' is not defined" for x in sorted(missing, key=lambda x: (first.get(x, 0), x))]


def _header_lines(text: str) -> int:
    """Lines the script put before the answer's text (the provenance comment), so errors count the answer's lines."""
    return 1 if text.startswith(f"{COMMENT} {SKILL}:") else 0


def compile_check(repo) -> tuple:
    """("ok" | "failed" | "skipped", errors): every file of src/ and tests/ compiles and reads no undefined name;
    every module of src/ imports (when a subprocess can run; the browser has none)."""
    repo = Path(repo)
    errs, modules, paths = [], [], {}
    for d in ("src", TEST_ROOT):
        for p in sorted((repo / d).rglob("*.py")):
            if set(p.relative_to(repo).parts) & BUILD_DIRS:
                continue
            rel = str(p.relative_to(repo))
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError as e:
                errs.append(f"{rel}:0: not UTF-8 text ({e.reason})")
                continue
            shift = _header_lines(text)
            try:
                tree = ast.parse(text, rel)
                compile(tree, rel, "exec")
            except SyntaxError as e:
                errs.append(f"{rel}:{(e.lineno or 0) - shift}: {e.msg}")
                continue
            errs += _undefined(tree, text, rel, shift)
            if d == "src":
                parts = p.relative_to(repo / "src").with_suffix("").parts
                modules.append(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
                paths[modules[-1]] = rel
    if errs:
        return "failed", errs
    if not modules:
        return "ok", []
    probe = ("import importlib, sys\nfor m in sys.argv[1:]:\n    try:\n        importlib.import_module(m)\n"
             "    except BaseException as e:\n        print(f'{m}: {type(e).__name__}: {e}')\n")
    env = dict(os.environ, PYTHONPATH=str(repo / "src"), PYTHONDONTWRITEBYTECODE="1")
    try:
        p = subprocess.run([project_python(), "-c", probe, *sorted(set(modules))], cwd=repo, env=env,
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "skipped", ["the import check timed out"]
    except (OSError, subprocess.SubprocessError):
        return "ok", []
    bad = []
    for x in p.stdout.splitlines():
        if x.strip():
            mod, _, why = x.partition(": ")
            bad.append(f"{paths.get(mod, mod)}:0: import failed: {why}")
    if p.returncode != 0 and not bad:
        bad = [f"import check: {x}" for x in p.stderr.strip().splitlines()[-5:]]
    return ("failed", bad) if bad else ("ok", [])


def code_tokens(text: str, stop: list | None = None) -> list:
    """The code's tokens without comments and layout; a string (an f-string whole) is one token, and a comma right
    before `)` is dropped. A fragment that does not tokenize to the end gives the tokens read so far, and appends to
    `stop` (when given) the line of the last token read."""
    out, depth, f, line = [], 0, [], 0
    try:
        for t in tokenize.generate_tokens(iter(text.splitlines(True)).__next__):
            if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
                line = t.start[0]
            if t.type == getattr(tokenize, "FSTRING_START", -1):
                depth += 1
            if depth:
                f.append(t.string)
                if t.type == getattr(tokenize, "FSTRING_END", -1):
                    depth -= 1
                    if not depth:
                        out.append("".join(f))
                        f = []
                continue
            if t.type in (tokenize.COMMENT, tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT,
                          tokenize.ENDMARKER):
                continue
            if t.string == ")" and out and out[-1] == ",":
                out.pop()
            out.append(t.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        if stop is not None:
            stop.append(line)
    return out
