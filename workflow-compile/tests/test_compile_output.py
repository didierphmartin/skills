"""Standalone tests (no pytest needed): python3 tests/test_compile_output.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import compile as c  # workflow-compile/scripts/compile.py

# Tests never read the app-generated catalog: no catalog = names unchecked, unless a test pins one.
c.COMPONENTS_CATALOG_PATH = Path("/nonexistent/components-catalog.md")


def wf(output=None):
    w = {
        "name": "T", "start": {"prompt": "go"},
        "agents": [{"id": "a", "name": "A", "provider": "openai", "instructions": "x"}],
        "flow": [["start", "a"], ["a", "output"]],
    }
    if output is not None:
        w["output"] = output
    return w


def agent_node(dsl):
    return next(n for n in dsl["definition"]["nodes"] if n["node_type"] == "agent")


d = c.compile_workflow(wf({"store": True, "folder": "reports", "format": "pdf"}))
assert d["output_storage_enabled"] == 1, d["output_storage_enabled"]
assert d["output_folder"] == "reports", d["output_folder"]
assert agent_node(d)["config"]["bound_skill"]["dir_name"] == "report-pdf"
print("ok storage+format")

d = c.compile_workflow(wf())
assert d["output_storage_enabled"] == 0 and d["output_folder"] is None
assert agent_node(d)["config"]["bound_skill"] is None
print("ok defaults")

w = wf({"format": "pdf"}); w["agents"][0]["skill_binding"] = "html"
assert agent_node(c.compile_workflow(w))["config"]["bound_skill"]["dir_name"] == "html"
print("ok no-override")

try:
    c.compile_workflow(wf({"format": "xlsx"})); assert False, "expected ValidationError"
except c.ValidationError as e:
    assert any("format" in x for x in e.errors), e.errors
print("ok bad-format")

try:
    c.compile_workflow(wf({"folder": "../etc"})); assert False, "expected ValidationError"
except c.ValidationError as e:
    assert any("folder" in x for x in e.errors), e.errors
print("ok unsafe-folder")

def wf62():
    return {
        "name": "Job", "start": {"option": "ServiceNow: get new job",
                                 "args": {"tag": "okta-reset", "version": 1}},
        "agents": [
            {"id": "pb", "kind": "playbook", "playbook": "okta-reset", "name": "Okta reset"},
            {"id": "close", "kind": "component", "component": "ServiceNow: complete job"},
            {"id": "back", "kind": "component", "component": "ServiceNow: hand back",
             "args": {"group": "Service Desk"}},
        ],
        "flow": [["start", "pb"], ["pb.done", "close"], ["pb.failed", "back"],
                 ["close", "output"], ["back", "output"]],
    }


d = c.compile_workflow(wf62())
nodes = {n["id"]: n for n in d["definition"]["nodes"]}
assert nodes["1"]["config"]["start_option_ref"] == "ServiceNow: get new job"
assert nodes["1"]["config"]["start_args"] == {"tag": "okta-reset", "version": 1}
assert nodes["1"]["config"]["start_args"]["version"] == 1
pb = nodes["2"]
assert pb["node_type"] == "playbook" and pb["config"]["playbook_ref"] == "okta-reset"
assert pb["config"]["exits"] == ["done", "failed"] and pb["config"]["writes_enabled"] is True
assert pb["config"]["agent_provider"] == "claude" and pb["config"]["mcp_servers"] == []
assert pb["config"]["type"] == "playbook" and pb["config"]["node_type"] == "playbook"
assert pb["config"]["name"] == "Okta reset"
assert nodes["3"]["node_type"] == "code"
assert nodes["3"]["config"]["code_component_ref"] == "ServiceNow: complete job"
assert nodes["3"]["config"]["args"] == {}
assert nodes["4"]["config"]["args"] == {"group": "Service Desk"}
edges = d["definition"]["edges"]
assert {"from": "2", "to": "3", "from_port": "output_1"} in edges, edges   # playbook exits are fixed ports
assert {"from": "2", "to": "4", "from_port": "output_2"} in edges, edges
assert {"from": "1", "to": "2", "from_port": "output_1"} in edges, edges
assert nodes["3"]["position"]["x"] == nodes["4"]["position"]["x"]
print("ok workflow-62")

w = wf62(); w["flow"][1] = ["pb.maybe", "close"]
try:
    c.compile_workflow(w); assert False, "expected ValidationError"
except c.ValidationError as e:
    assert any("maybe" in x for x in e.errors), e.errors
print("ok bad-exit")

w = wf62(); w["agents"][0]["tools"] = ["mcp_x"]
try:
    c.compile_workflow(w); assert False, "expected ValidationError"
except c.ValidationError as e:
    assert any("tools" in x for x in e.errors), e.errors
print("ok playbook-tools")

import json, tempfile, os
with tempfile.TemporaryDirectory() as t:
    i, o = os.path.join(t, "i.json"), os.path.join(t, "o.json")
    json.dump(wf62(), open(i, "w"))
    assert c.main(["-i", i, "-o", o]) == 0 and os.path.exists(o)
print("ok main(argv)")

# --- components catalog, several outputs, Start exits, playbook from the input ---
CATALOG = """# Code Components and Playbooks

## Start options
- `ServiceNow: get new job` (shown as "ServiceNow: On New Job") — exits: `job`, `no_job`, `error`. Claims a task.

## Components
- `ServiceNow: get new job` — exits: `job`, `no_job`, `error`. Claims a task.
- `ServiceNow: complete job` — exits: `closed`, `already_handed_back`, `error`. Closes it.
- `ServiceNow: hand back` — exits: `handed_back`, `error`. args: `group`. Hands it back.

## Playbooks
- `okta-reset` — Okta MFA reset
"""
with tempfile.TemporaryDirectory() as t:
    cp = Path(t) / "components-catalog.md"; cp.write_text(CATALOG)
    c.COMPONENTS_CATALOG_PATH = cp
    cat = c.load_components_catalog()
    assert cat["start_options"]["ServiceNow: get new job"]["label"] == "ServiceNow: On New Job"
    assert cat["components"]["ServiceNow: hand back"] == ["handed_back", "error"]
    assert cat["playbooks"] == {"okta-reset"}
    print("ok catalog-parse")

    def by_job():   # the current wf 62
        return {
            "name": "A code node test",
            "start": {"option": "ServiceNow: On New Job"},
            "agents": [
                {"id": "pb", "kind": "playbook", "playbook": {"from_input": "playbook"}},
                {"id": "close", "kind": "component", "component": "ServiceNow: complete job"},
                {"id": "back", "kind": "component", "component": "ServiceNow: hand back"},
                {"id": "end_done", "kind": "output"},
                {"id": "end_back", "kind": "output"},
                {"id": "end_error", "kind": "output"},
            ],
            "flow": [["start.job", "pb"], ["start.error", "end_error"], ["pb.done", "close"], ["pb.failed", "back"],
                     ["close.closed", "end_done"], ["close.already_handed_back", "end_done"],
                     ["back.handed_back", "end_back"]],
        }
    d = c.compile_workflow(by_job())
    nodes = {n["id"]: n for n in d["definition"]["nodes"]}
    assert nodes["1"]["config"]["start_option_ref"] == "ServiceNow: get new job"   # label → component name
    pb = nodes["2"]["config"]
    assert pb["playbook_source"] == "input" and pb["playbook_input_field"] == "playbook"
    assert pb["playbook_id"] is None and "playbook_ref" not in pb and pb["name"] == "Playbook from playbook"
    outs = [n for n in d["definition"]["nodes"] if n["node_type"] == "output"]
    assert len(outs) == 3, outs   # no implicit "output": nothing reaches it
    edges = d["definition"]["edges"]
    assert {"from": "1", "to": "2", "from_port_name": "job"} in edges, edges
    assert {"from": "1", "to": "7", "from_port_name": "error"} in edges, edges
    print("ok several-outputs + start exits + playbook-from-input")

    w = by_job(); w["agents"][1]["component"] = "ServiceNow complete job"; w["flow"][4] = ["close.done", "end_done"]
    w["start"]["option"] = "On new ServiceNow job"
    try:
        c.compile_workflow(w); assert False, "expected ValidationError"
    except c.ValidationError as e:
        assert any("'ServiceNow complete job'" in x and "'ServiceNow: complete job'" in x for x in e.errors), e.errors
        assert any("start.option" in x for x in e.errors), e.errors
    w = by_job(); w["flow"][4] = ["close.done", "end_done"]
    try:
        c.compile_workflow(w); assert False, "expected ValidationError"
    except c.ValidationError as e:
        assert any("no exit 'done'" in x and "closed" in x for x in e.errors), e.errors
    print("ok unknown-names + bad component exit")

    warns = []
    w = by_job(); w["agents"][0]["playbook"] = "okta-rest"
    c.compile_workflow(w, warns)
    assert warns and "okta-rest" in warns[0] and "okta-reset" in warns[0], warns
    print("ok unsaved-playbook warns")

    w = by_job(); w["flow"].append(["end_done", "close"])
    try:
        c.compile_workflow(w); assert False, "expected ValidationError"
    except c.ValidationError as e:
        assert any("cannot be a source" in x for x in e.errors), e.errors
    w = by_job(); w["start"] = {"prompt": "go"}; w["flow"][0] = ["start.job", "pb"]
    try:
        c.compile_workflow(w); assert False, "expected ValidationError"
    except c.ValidationError as e:
        assert any("named exits" in x for x in e.errors), e.errors
    print("ok output-not-source + start exits need an option")
    c.COMPONENTS_CATALOG_PATH = Path("/nonexistent/components-catalog.md")

print("ALL PASS")
