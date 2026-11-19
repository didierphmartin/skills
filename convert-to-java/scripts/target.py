"""Where an item's Java goes and what it may use: decided by the script, the same for next.py and place.py."""
import common
import javagen


def java_path(fqn: str, test=False) -> str:
    return ("src/test/java/" if test else "src/main/java/") + fqn.replace(".", "/") + ".java"


def bindings(repo):
    """Store bindings stated by placed items (kept in their ledgers, so parallel items never lose one)."""
    out = {}
    for led in common.done_items(repo).values():
        out.update(led.get("bindings") or {})
    return out


def target(model, item, st, repo):
    ctx = javagen.TypeCtx(st["package"], model)
    unit = model.units[item["unit"]]
    units = [item["unit"]] + [u for u in (item.get("group") or []) if u != item["unit"]]
    out = {"units": [], "part": None, "skeleton": None, "test_dir": None}
    for uid in units:
        fq = ctx.fqn(uid)
        out["units"].append({"id": uid, "class_fqn": fq, "path": java_path(fq), "name": fq.rsplit(".", 1)[1],
                             "package": fq.rsplit(".", 1)[0]})
    out["test_dir"] = "src/test/java/" + out["units"][0]["package"].replace(".", "/")
    if javagen.members_mode(model, unit):
        order = model.unit_items(unit["id"])
        routines = ([r["id"] for r in unit.get("routines", [])] if item.get("covers") == "whole"
                    else [c["routine"] for c in item["covers"]])
        if item.get("covers") == "whole":
            for g in units[1:]:
                routines += [r["id"] for r in model.units[g].get("routines", [])]
        out["part"] = {"n": order.index(item["id"]) + 1, "of": len(order), "routines": routines}
        b = bindings(repo)
        out["skeleton"] = javagen.skeleton(model, unit, ctx, b)
        out["skeletons"] = {uid: javagen.skeleton(model, model.units[uid], ctx, b) for uid in units}
    return out, ctx


def unit_of(model, ident):
    """The unit id an id belongs to (a unit, or a member `unit#name`)."""
    if ident in model.units:
        return ident
    base = ident.split("#", 1)[0]
    return base if base in model.units else None
