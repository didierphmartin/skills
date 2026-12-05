"""The obligations of one work item: everything the model states that the converted code must handle explicitly.

Each obligation has a stable id `<category>:<element id>[:<key>]`. An answer must cover every one (in
`obligations`) or report it (in `reported`); those with test_required need a test whose text contains
`// covers: <id>`.
"""
import json
import core_common as common
from core_common import members_mode

TEST_REQUIRED = {"behavior", "resource", "transaction", "concurrency", "alter"}
# unresolved facts that make the item's code wrong if written as if they did not exist: the answer must report them
# (a record the model gives no layout for under the platform profile; a compile directive the model does not apply)
MUST_REPORT_UNRESOLVED = {"binary size", "compile directive"}


def _ob(out, category, element, key, text, evidence, test_required=None, **extra):
    """extra: `call` (text the code must contain, whitespace aside), `signature` (a `def` line to list in
    `signatures`), `must_report` (true: the answer must list it in `reported`, never answer it as written)."""
    oid = f"{category}:{element}" + (f":{key}" if key is not None else "")
    if any(o["id"] == oid for o in out):
        return
    if test_required is None:
        test_required = category in TEST_REQUIRED
    out.append({"id": oid, "category": category, "element": element, "text": text,
                "test_required": bool(test_required), "evidence": list(evidence or []), **extra})


def routines_in_scope(model, item):
    """(unit, routine) pairs the item converts."""
    units = [item["unit"]] + list(item.get("group") or [])
    if item.get("covers") == "whole":
        return [(model.units[u], r) for u in units if u in model.units for r in model.units[u].get("routines", [])]
    ids = [c["routine"] for c in item.get("covers", [])]
    allr = model.all_routines()
    return [allr[i] for i in ids if i in allr]


def covers_first_routine(model, item, unit):
    if item.get("covers") == "whole":
        return True
    rs = unit.get("routines", [])
    return bool(rs) and any(c.get("routine") == rs[0]["id"] for c in item.get("covers", []))


def covers_entry(model, item, unit):
    """True for a whole item, or the part that covers the unit's entry routine (else its first routine)."""
    if item.get("covers") == "whole":
        return True
    entry = set((unit.get("interface") or {}).get("entry") or [])
    if not entry and unit.get("routines"):
        entry = {unit["routines"][0]["id"]}
    return any(c.get("routine") in entry for c in item.get("covers", []))


def unsupported_reason(model, unit, c) -> str:
    """Why the model does not support a command for the platform profile: the reasons of the export's blockers that
    name the unit and the command (order.json `blockers`: each `commands` entry is the form, then the options its
    reason blocks; it names this command when its form is the command's and those options are among the command's
    unsupported ones), joined; else the options it refuses, else the profile."""
    form, refused = c.get("command") or "", set(c.get("unsupported") or [])
    why = []
    for b in model.order.get("blockers") or []:
        if b.get("unit") != unit.get("id") or not b.get("reason"):
            continue
        for entry in b.get("commands") or []:
            if (entry == form or entry.startswith(form + " ")) and set(entry[len(form):].split()) <= refused:
                why.append(b["reason"])
                break
    if why:
        return "; ".join(dict.fromkeys(why))
    opts = c.get("unsupported")
    if isinstance(opts, list) and opts:
        return "not supported under the platform profile: " + ", ".join(map(str, opts))
    return "not supported under the platform profile"


def _blocked(out, cat, element, line, text, ev, T, unit, c, why):
    """A command the answer must report; where it stands the code refuses the run, through the exact call the
    target renders (`cics_refuse_call`), so place checks it is written in place."""
    hook = getattr(T, "cics_refuse_call", None)
    call = hook(unit, c, why) if hook is not None else None
    if call:
        text += "; " + T.cics_text("refuse", call=call)
    _ob(out, cat, element, line, text, ev, test_required=False, must_report=True, **({"call": call} if call else {}))


def command_obligations(out, model, item, unit, r, T, names):
    """One obligation per platform command of routine r (a command that is also a call, e.g. a link to another
    program, stays that call: its form is one of the platform's call commands, or a call at its line targets the
    command's target): the exact call the target renders, else the command written from its source text; a target
    that renders none says the runtime does not provide it yet. A call command the target renders as an exact call
    (the platform runs the called program, e.g. at its own handler level) gets that obligation too; the call edge
    stays the model's call. Blockers the answer must report: a command the target would write wrong on the platform
    profile (`cics_command_refusal` gives the reason); a call command the target does not write as its exact call
    (the model does not support it, `cics_call_refusal` gives the target's reason, e.g. a callee not named by a
    literal or not translated, else the target's `call_not_rendered` text: never left to a plain call); one the
    model does not support; and one whose form the target's runtime does not provide (`cics_not_provided` gives the
    reason)."""

    cat = common.command_category(T, unit.get("language"))
    call_forms = common.call_commands(T, unit.get("language"))
    render = getattr(T, "render_cics", None)
    calls = {(c.get("line"), c.get("target")) for c in r.get("calls") or []}
    for c in common.routine_commands(item, r):
        line = c.get("line", "?")
        head = f"{r['name']} line {line} ({c.get('command')})"
        ev = c.get("evidence") or r.get("evidence", [])
        refused = getattr(T, "cics_command_refusal", None)
        why = refused(model, unit, c, names) if refused is not None and render is not None else None
        if why:                 # the target would write it wrong on this profile: a blocker
            _blocked(out, cat, r["id"], line, f"{head}: " + T.cics_text("unsupported", text=c.get("text")) +
                     f" ({why})", ev, T, unit, c, why)
            continue
        if c.get("command") in call_forms:
            supported = c.get("supported") is not False and not c.get("unsupported")
            call = render(c, names) if render is not None and supported else None
            if call:
                _ob(out, cat, r["id"], line, f"{head}: " + T.cics_text("call", call=call), ev, test_required=False,
                    call=call)
                continue
            if render is None:  # the target renders no platform command: the model's call stays the call
                continue
            refusal = getattr(T, "cics_call_refusal", None)
            why = (unsupported_reason(model, unit, c) if not supported else
                   refusal(model, unit, c) if refusal is not None else None) \
                or T.cics_text("call_not_rendered", form=c.get("command"))
            # the target cannot write this call the way the platform runs it: a blocker, never a plain call
            _blocked(out, cat, r["id"], line, f"{head}: " + T.cics_text("unsupported", text=c.get("text")) +
                     f" ({why})", ev, T, unit, c, why)
            continue
        if c.get("target") and (line, c["target"]) in calls:
            continue
        if render is None:
            _ob(out, cat, r["id"], line,
                f"{head}: the platform command `{c.get('text')}`: not provided yet by the converted runtime: put this "
                f"obligation in `reported`, never write its behavior", ev, test_required=False)
        elif c.get("supported") is False or c.get("unsupported"):
            why = unsupported_reason(model, unit, c)
            _blocked(out, cat, r["id"], line, f"{head}: " + T.cics_text("unsupported", text=c.get("text")) +
                     f" ({why})", ev, T, unit, c, why)
        else:
            call = render(c, names)
            missing = getattr(T, "cics_not_provided", None)
            why = missing(c) if missing is not None and not call else None
            if call:
                _ob(out, cat, r["id"], line, f"{head}: " + T.cics_text("call", call=call), ev, test_required=False,
                    call=call)
            elif why:           # the model supports it, the runtime has no method for it yet: a blocker
                _blocked(out, cat, r["id"], line, f"{head}: " + T.cics_text("not_provided", text=c.get("text"),
                                                                          why=why), ev, T, unit, c, why)
            else:
                _ob(out, cat, r["id"], line, f"{head}: " + T.cics_text("fallback", text=c.get("text")), ev,
                    test_required=False)


def obligations(model, item, bindings, start=None, T=None):
    out = []
    mine = [item["unit"]] + list(item.get("group") or [])
    covered_ids = {r["id"] for _, r in routines_in_scope(model, item)}
    if T is not None:
        for st in model.starts()[0]:
            u = model.units[st["unit"]]
            if st["routine"] not in covered_ids or st["unit"] not in mine or not common.command_unit(u):
                continue
            how = (T.cics_text("entry", signature=T.cics_text("signature")) if getattr(T, "render_cics", None)
                   else "the converted runtime does not provide request handling yet: put this obligation in "
                        "`reported`")
            _ob(out, f"{common.command_category(T, u.get('language'))}-entry", st["unit"], None,
                f"{u['name']} is run once per request ({', '.join(st['kinds'])}; {st['run_as']}): {how}", [],
                test_required=False,
                **({"signature": T.cics_text("signature")} if getattr(T, "render_cics", None) else {}))
    if start and start != "none" and T is not None:
        covered = {r["id"] for _, r in routines_in_scope(model, item)}
        for st in model.starts()[0]:
            if common.command_unit(model.units[st["unit"]]):
                continue        # run per request: its entry is the request entry above
            if st["routine"] in covered and st["unit"] in [item["unit"]] + list(item.get("group") or []):
                _ob(out, "entry", st["unit"], None,
                    f"{model.units[st['unit']]['name']} is started from outside ({', '.join(st['kinds'])}; "
                    f"{st['run_as']}): write `{T.ENTRY_SIGNATURE}` in it and list it in `signatures`. `inputs` "
                    f"holds {', '.join(st['inputs']) or 'nothing'} (text: decimals as exact strings); it calls "
                    f"{st['routine']} and returns {', '.join(st['outputs']) or 'nothing'} by those names. An empty or "
                    f"missing input means that field's initial value (spaces, zero): accept it. The generated start "
                    f"points ({start}) call it", [], test_required=False)
    if T is not None and getattr(T, "BATCH_SIGNATURE", None):
        covered = {r["id"] for _, r in routines_in_scope(model, item)}
        for st in model.starts()[0]:
            if "batch" in st["kinds"] and st["routine"] in covered \
                    and st["unit"] in [item["unit"]] + list(item.get("group") or []):
                _ob(out, "batch-entry", st["unit"], None,
                    f"{model.units[st['unit']]['name']} is a batch main program ({st['run_as']}): write "
                    f"`{T.BATCH_SIGNATURE}` in it and list it in `signatures`. parm is the text of the run's parameter "
                    f"(empty when none; a procedure that takes the parameter receives it as the platform passes it); "
                    f"it runs {st['routine']} and returns the return code the program sets; ending the run (stop) goes "
                    f"through the runtime. The generated batch launcher and the oracle tests call it",
                    [], test_required=False)
    blockers = model.blockers()
    platform = {p.get("name"): p.get("behaviour") or p.get("behavior") for p in model.model.get("platform") or []}
    runtime = common.runtime_platform(T, model.model.get("languages"))
    batch_run = model.batch_units()
    names = {}           # unit id -> how the target names its items, for rendering platform commands
    handled = {}         # unit id -> store kinds the platform collaborator reaches (no binding)
    rp = item.get("routine_part")
    if rp:
        _ob(out, "routine-part", rp["routine"], rp["n"],
            f"this item holds piece {rp['n']} of {rp['of']} of {rp['routine']}: the pieces share the program's state; "
            f"write one routine across the pieces (piece 1 opens it, the last closes it, in order) or functions that "
            f"chain into each other", item.get("evidence", []), test_required=False)
    for unit, r in routines_in_scope(model, item):
        rid = r["id"]
        ev = r.get("evidence", [])
        request = common.request_unit(T, unit)
        if T is not None and r.get("commands"):
            if unit["id"] not in names:
                names[unit["id"]] = T.cics_names(model, unit) if getattr(T, "render_cics", None) else None
            command_obligations(out, model, item, unit, r, T, names[unit["id"]])
        if unit["id"] not in handled:
            handled[unit["id"]] = (T.cics_stores(unit) if T is not None and getattr(T, "cics_stores", None)
                                   else set())
        consts = sorted({x for x in r.get("reads") or [] if isinstance(x, str) and x.startswith("platform:")})
        if consts:
            have = [x for x in consts if x[len("platform:"):].partition("#")[2]
                    in runtime["constants"].get(x[len("platform:"):].partition("#")[0], set())]
            miss = [x for x in consts if x not in have]
            _ob(out, "platform-read", rid, None,
                f"{r['name']} reads constants of the source platform"
                + (f": {', '.join(have)} come from the runtime's platform constants" if have else "")
                + (f"; {', '.join(miss)} have no value in the runtime: report them, never guess a value"
                   if miss else ""), ev, test_required=False)
        if r.get("origin"):
            o = r["origin"]
            _ob(out, "origin", rid, None,
                f"{r['name']} comes from {o.get('file')} (copied at lines {o.get('lines')}): convert it as code of "
                f"this program, never as a shared class", ev, test_required=False)
        if r.get("alterable"):
            targets = (r["alterable"] or {}).get("targets") or []
            sets = [x for x in r.get("statement_behavior") or [] if x.get("kind") == "alter"]
            moves = "; ".join(f"line {x.get('line')}: set it to {x.get('to')}" for x in sets) or "no assignment here"
            _ob(out, "alter", rid, None,
                f"{r['name']}'s jump target changes at run time: keep the current target in a variable initialised "
                f"to {targets[0] if targets else 'none (no initial target)'}, dispatch on it where the jump stands "
                f"(targets: {', '.join(targets) or 'none'}); each alter assigns it ({moves})", ev)
        for x in r.get("statement_behavior") or []:
            if x.get("kind") == "alter" and not r.get("alterable"):
                _ob(out, "alter", rid, x.get("line"),
                    f"{r['name']} line {x.get('line')}: re-points a jump to {x.get('to')} "
                    f"({json.dumps(x, ensure_ascii=False)}): assign the target variable of the routine it names", ev)
        beh = r.get("behavior") or {}
        for k, v in beh.items():
            if k == "evidence":
                continue
            _ob(out, "behavior", rid, k, f"{r['name']}: {k} = {v} (stated by the model; never the target language's default)",
                beh.get("evidence", ev))
        for n, x in enumerate(r.get("raises") or []):
            _ob(out, "raise", rid, n, f"{r['name']} raises {x.get('kind')} {x.get('name')}", x.get("evidence", ev))
        for n, x in enumerate(r.get("handles") or []):
            _ob(out, "handle", rid, n, f"{r['name']} handles {x.get('kind')} {x.get('name')}", x.get("evidence", ev))
        for n, x in enumerate(r.get("resources") or []):
            _ob(out, "resource", rid, n,
                f"{r['name']}: resource {x.get('resource')} (scope {x.get('scope')}), acquired by {x.get('acquire')},"
                f" released by {x.get('release')}", x.get("evidence", ev),
                test_required=x.get("scope") in ("manual", "routine", "object"))
        for n, x in enumerate([] if request else r.get("transactions") or []):     # the runtime's task commits
            desc = "; ".join(f"{k}: {v}" for k, v in x.items() if k != "evidence")
            _ob(out, "transaction", rid, n, f"{r['name']}: transaction {desc}", x.get("evidence", ev))
        if r.get("concurrency"):
            c = r["concurrency"]
            _ob(out, "concurrency", rid, None, f"{r['name']}: concurrency {c}",
                c.get("evidence", ev) if isinstance(c, dict) else ev)
        for x in r.get("stores") or []:
            kind = x["store"].split(":", 1)[0]
            by_runtime = kind in runtime["stores"] and unit["id"] in batch_run
            _ob(out, "store", rid, f"{x['store']}:{x['ops']}",
                f"{r['name']}: {x['ops']} on {x['store']}" + (f" ({x['detail']})" if x.get("detail") else "")
                + (f": through the runtime's file API, declared from the file's declaration in the source (its "
                   f"organization, keys and record length; its assign name is the name the run maps to a path); the "
                   f"status every verb returns goes where the source keeps it" if by_runtime else ""),
                x.get("evidence", ev))
            if kind != "table" and not by_runtime and members_mode(model, unit) \
                    and x["store"] not in bindings and kind not in handled[unit["id"]] \
                    and not (request and x["store"] in common.command_stores(unit)):    # records as bytes
                _ob(out, "binding", x["store"], None,
                    f"state the record type (a type id) and the key type the code reads and writes "
                    f"through {x['store']}, from the source text", x.get("evidence", ev))
        if r.get("falls_into"):
            nxt = r["falls_into"]
            _ob(out, "fallthrough", rid, None,
                f"{r['name']}: when control reaches its end in sequence (not as a performed or called routine, whose "
                f"end returns), it continues with {nxt.split('#')[-1]} ({nxt}): where the source reaches it in "
                f"sequence, write that continuation explicitly; say in `how` which case holds", ev, test_required=False)
        for c in r.get("calls") or []:
            line = c.get("line", "?")
            tgt = c.get("target")
            text = (c.get("signature") or {}).get("text") or c.get("expr")
            as_written = f" (the whole call: `{text}`; take its arguments from there)" if text else ""
            if c.get("platform"):
                pnames = [x.split(":", 1)[1] for x in c.get("candidates") or [] if x.startswith("platform:")]
                what = "; ".join(f"{n}: {platform[n]}" for n in pnames if platform.get(n))
                done = bool(pnames) and all(n in runtime["routines"] for n in pnames)
                tail = (f". The runtime implements it: call the runtime's {' or '.join(pnames)}, never a stub, and "
                        f"never write its behavior again" if done else
                        f". The converted runtime does not provide it yet: put this obligation in `reported`, leave "
                        f"a call that fails loudly, and never write its behavior")
                _ob(out, "platform-call", rid, line,
                    f"{r['name']} line {line}: calls the platform routine {' or '.join(pnames) or tgt}{as_written}, "
                    f"a run-time routine of the source platform, not a blocker"
                    f"{' (' + what + ')' if what else ''}{tail}", c.get("evidence", ev), test_required=False)
                continue
            if tgt in blockers:
                _ob(out, "blocker-call", rid, tgt,
                    f"{r['name']} calls blocker {tgt}{as_written}: call it through its generated interface (the stub "
                    f"fails loudly); never write its behavior", c.get("evidence", ev), test_required=False)
            elif c.get("dispatch") != "static":
                cands = ", ".join(c.get("candidates") or []) or "none found (unresolved)"
                _ob(out, "dispatch", rid, line,
                    f"{r['name']} line {line}: {c.get('dispatch')} call to {tgt or c.get('expr')}; candidates {cands}",
                    c.get("evidence", ev))
            for k, v in (c.get("behavior") or {}).items():
                if k != "evidence":
                    _ob(out, "behavior", rid, f"{line}:{k}", f"{r['name']} line {line}: {k} = {v}",
                        c.get("evidence", ev))
    unit = model.units.get(item["unit"], {})
    generated_storage = unit.get("kind") == "module"
    if not generated_storage and covers_first_routine(model, item, unit):
        for f in unit.get("fields", []):
            for k, v in (f.get("behavior") or {}).items():
                if k != "evidence":
                    _ob(out, "behavior", f.get("id", f["name"]), k, f"field {f['name']}: {k} = {v}",
                        f.get("evidence", []))
    if covers_entry(model, item, unit):
        for uid in [item["unit"]] + list(item.get("group") or []):
            for t in model.tests_for(uid):
                _ob(out, "test", t, None,
                    f"test unit {t} checks {uid}: keep what it checks in this item's tests (see `tests` in the "
                    f"bundle), or report it", model.units.get(t, {}).get("evidence", []), test_required=False)
    for lk in item.get("context", {}).get("plugin_kinds", []):
        if model.guide_for(lk) is None:
            _ob(out, "unknown-kind", lk, None,
                f"kind {lk} has no converter rule and its guide does not explain it: report it, never guess",
                [], test_required=False)
    for n, u in enumerate(item.get("unresolved") or []):
        must = u.get("type") in MUST_REPORT_UNRESOLVED
        _ob(out, "unresolved", item["id"], n, f"unresolved {u.get('type')}: {u.get('expr')} — {u.get('reason')}"
            + (": put this obligation in `reported`; the program cannot run as the model states it" if must else ""),
            u.get("evidence", []), test_required=False, **({"must_report": True} if must else {}))
    return out
