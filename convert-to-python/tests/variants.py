"""Edited copies of the 0.2 fixtures, for cases the examples do not show."""
import json
import shutil
from pathlib import Path


def _rw(path: Path, fn):
    data = json.loads(path.read_text())
    fn(data)
    path.write_text(json.dumps(data, indent=2))


def runnable(export_dir, out_dir, unit_id, runnable="yes", run_as="a transaction", start="transaction", entry=None):
    """A copy where `unit_id` is runnable, started at `entry` (a routine id, or None for unknown)."""
    dst = Path(out_dir) / ("variant-" + Path(export_dir).parent.name)
    shutil.copytree(export_dir, dst)
    m = json.loads((dst / "model.json").read_text())

    def unit(u):
        u["runnable"], u["run_as"] = runnable, run_as
        iface = u.setdefault("interface", {})
        if entry:
            iface["entry"] = [entry]
        else:
            iface.pop("entry", None)
    _rw(dst / m["files"]["units"][unit_id], unit)
    eps = [e for e in m.get("entry_points") or [] if e["unit"] != unit_id]
    eps.append({"unit": unit_id, "runnable": runnable, "run_as": run_as,
                "starts": [{"routine": entry, "start": start}]})
    m["entry_points"] = eps
    (dst / "model.json").write_text(json.dumps(m, indent=2))
    return dst
