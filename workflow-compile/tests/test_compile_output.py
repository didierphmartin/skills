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

# --- dispatcher ---
def triage(**extra):
    return {
        "name": "D", "start": {"prompt": "go"},
        "agents": [
            {"id": "d", "kind": "dispatcher", "name": "Triage", "provider": "openai", "instructions": "route", **extra},
            {"id": "bill", "name": "Billing", "provider": "openai", "instructions": "x"},
            {"id": "tech", "name": "Tech support", "provider": "openai", "instructions": "x"},
        ],
        "flow": [["start", "d"], ["d", "bill"], ["d", "tech"], ["bill", "output"], ["tech", "output"]],
    }


def errors_of(w):
    try:
        c.compile_workflow(w)
    except c.ValidationError as e:
        return e.errors
    assert False, "expected ValidationError"


d = c.compile_workflow(triage(model="m1", max_tokens=100, temperature=0.1))
node = d["definition"]["nodes"][1]
cfg = node["config"]
assert node["node_type"] == node["type"] == cfg["type"] == "agent" and node["agent_id"] is None
assert node["agent_name"] == cfg["agent_name"] == "Triage"
assert cfg["agent_type"] == "dispatcher" and cfg["agent_provider"] == "openai" and cfg["instructions"] == "route"
assert cfg["tools"] == [] and cfg["bound_skill"] is None and cfg["skill_content"] == "" and cfg["model"] == "m1"
assert cfg["settings"] == {"max_tokens": 100, "temperature": 0.1}, cfg["settings"]   # no routing_mode, no unclear_branch
assert d["definition"]["edges"][1] == {"from": "2", "to": "3", "from_port": "output_1"}
assert d["definition"]["nodes"][2]["config"]["agent_type"] == "worker"
print("ok dispatcher shape")

for routing in ("llm", "typesafe"):
    s = c.compile_workflow(triage(routing=routing))["definition"]["nodes"][1]["config"]["settings"]
    assert s["routing_mode"] == routing and "unclear_branch" not in s, s
s = c.compile_workflow(triage(unclear="tech"))["definition"]["nodes"][1]["config"]["settings"]
assert s["unclear_branch"] == "Tech support" and "routing_mode" not in s, s
w = triage(unclear="k")
w["agents"].append({"id": "k", "kind": "component", "component": "ServiceNow: hand back"})
w["flow"] += [["d", "k"], ["k", "output"]]
assert c.compile_workflow(w)["definition"]["nodes"][1]["config"]["settings"]["unclear_branch"] == "ServiceNow: hand back"
print("ok dispatcher routing + unclear")

assert errors_of(triage(routing="llm", unclear="tech")) == [
    "dispatcher 'd': unclear applies only with a decision provider \u2014 drop it or drop \"routing\": \"llm\""]
s = c.compile_workflow(triage(routing="typesafe", unclear="tech"))["definition"]["nodes"][1]["config"]["settings"]
assert s["routing_mode"] == "typesafe" and s["unclear_branch"] == "Tech support", s
print("ok unclear needs a decision provider")

w = triage(); w["output"] = {"format": "pdf"}
w["flow"].append(["d", "output"])
assert c.compile_workflow(w)["definition"]["nodes"][1]["config"]["bound_skill"] is None
print("ok dispatcher gets no formatter skill")

for bad in ("nope", "d", "output"):
    errs = errors_of(triage(unclear=bad))
    assert any(x.startswith("dispatcher 'd': \"unclear\"") and repr(bad) in x and "bill, tech" in x for x in errs), errs
for key in ("unclear", "routing"):
    errs = errors_of(triage(**{key: ""}))
    assert any(f'"{key}" must be a non-empty string' in x for x in errs), errs
print("ok dispatcher bad unclear/routing")

PB = "dispatcher 'd': a playbook is never one of a dispatcher's choices"
w = triage(unclear="pb")
w["agents"].append({"id": "pb", "kind": "playbook", "playbook": "k"})
w["flow"] += [["d", "pb"], ["pb.done", "output"]]
errs = errors_of(w)
assert any(x.startswith(PB) and "'pb'" in x for x in errs), errs
assert any('"unclear"' in x for x in errs), errs
w = triage()
w["agents"] = [w["agents"][0], {"id": "p1", "kind": "playbook", "playbook": "k"},
               {"id": "p2", "kind": "playbook", "playbook": "k2"}]
w["flow"] = [["start", "d"], ["d", "p1"], ["d", "p2"], ["p1.done", "output"], ["p2.done", "output"]]
errs = errors_of(w)
assert sum(x.startswith(PB) for x in errs) == 2, errs
w = triage(); w["agents"] = w["agents"][:1]; w["flow"] = [["start", "d"], ["d", "output"]]
errs = errors_of(w)
assert any(x.startswith("dispatcher 'd': has no choices") for x in errs), errs
print("ok dispatcher playbook children + no choices")

for key, value in (("tools", ["mcp_x"]), ("tools", "x"), ("tools", {}), ("skill", "s"), ("skill_binding", "html"),
                   ("agent_template_id", 3)):
    errs = errors_of(triage(**{key: value}))
    assert any(x.startswith("agents[0] 'd': dispatcher node cannot have") and f'"{key}"' in x for x in errs), errs
w = triage(); w["flow"][1] = ["d.x", "bill"]
errs = errors_of(w)
assert any("'d.x'" in x and "named exits" in x for x in errs), errs
for key in ("name", "provider", "instructions"):
    w = triage(); del w["agents"][0][key]
    errs = errors_of(w)
    assert any(x.startswith("agents[0] 'd'") and f'"{key}"' in x for x in errs), errs
print("ok dispatcher refused fields, exits, required fields")

def two(first, second):   # triage() with the two choices renamed (None = unnamed component)
    w = triage(unclear="tech")
    for i, name in ((1, first), (2, second)):
        if name is None:
            w["agents"][i] = {"id": w["agents"][i]["id"], "kind": "component", "component": "ServiceNow: hand back"}
        else:
            w["agents"][i]["name"] = name
    return w


for first, second in ((None, None), ("Same", "Same"), ("Same", "SAME")):
    errs = errors_of(two(first, second))
    assert any(x.startswith("dispatcher 'd': choices 'bill' and 'tech' have the same name")
               and 'distinct "name"' in x for x in errs), errs
w = two("Same", "Same"); del w["agents"][0]["unclear"]
assert any("same name" in x for x in errors_of(w))
print("ok dispatcher choices have distinct names")

for bad_name in ("A ", " A"):
    errs = errors_of(two("Billing", bad_name))
    assert any(x.startswith("dispatcher 'd': choice 'tech'") and repr(bad_name) in x and "spaces" in x
               for x in errs), errs
print("ok dispatcher choice name without surrounding spaces")

for tools in ([], None):
    cfg = c.compile_workflow(triage(tools=tools))["definition"]["nodes"][1]["config"]
    assert cfg["tools"] == [] and cfg["agent_type"] == "dispatcher", cfg
print("ok dispatcher empty tools tolerated")

for key in ("skill", "skill_binding"):
    errs = errors_of(triage(**{key: None}))
    assert any("dispatcher node cannot have" in x and f'"{key}"' in x for x in errs), errs
c.compile_workflow(triage(agent_template_id=None))
print("ok dispatcher refused fields are refused when null")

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

# --- a saved workflow as a step ---
def step(saved="Sub-workflow test B", **extra):
    return {
        "name": "S", "start": {"prompt": "go"},
        "agents": [{"id": "s", "kind": "workflow", "workflow": saved, **extra}],
        "flow": [["start", "s"], ["s", "output"]],
    }


WORKFLOWS = """# Code Components and Playbooks

## Components
- `ServiceNow: hand back` — exits: `handed_back`, `error`. Hands it back.

## Playbooks
- `okta-reset` — Okta MFA reset

## Workflows

> For `{"kind": "workflow", "workflow": "<name>"}`.

- `Sub-workflow test B` — what it does
- `Other`
"""
NO_SECTION = WORKFLOWS.split("## Workflows")[0]
RELOAD = "catalog has no saved workflows — reload the app to refresh it"

d = c.compile_workflow(step())   # no catalog file: the name is not checked
node = d["definition"]["nodes"][1]
assert node == {
    "id": "2", "node_type": "workflow", "type": "workflow", "agent_id": None, "agent_name": "Sub-workflow test B",
    "config": {"type": "workflow", "name": "Sub-workflow test B", "workflow_ref": "Sub-workflow test B"},
    "position": node["position"], "pos_x": node["position"]["x"], "pos_y": node["position"]["y"],
}, node
named = c.compile_workflow(step(name="Check", agent_template_id=None))["definition"]["nodes"][1]
assert named["agent_name"] == named["config"]["name"] == "Check"
assert named["config"]["workflow_ref"] == "Sub-workflow test B"
print("ok workflow step shape")

with tempfile.TemporaryDirectory() as t:
    cp = Path(t) / "components-catalog.md"; cp.write_text(WORKFLOWS)
    c.COMPONENTS_CATALOG_PATH = cp
    cat = c.load_components_catalog()
    assert cat["workflows"] == {"Sub-workflow test B", "Other"}, cat["workflows"]
    assert cat["playbooks"] == {"okta-reset"} and list(cat["components"]) == ["ServiceNow: hand back"]
    for saved in ("Sub-workflow test B", "Other"):
        c.compile_workflow(step(saved))
    errs = errors_of(step("Sub-workflow tset B"))
    assert errs == ["agents[0] 's': workflow 'Sub-workflow tset B' is not in references/components-catalog.md."
                    " Did you mean: 'Sub-workflow test B'?"], errs
    for variant in ("SUB-WORKFLOW TEST B", "Sub-workflow test B ", " sub-workflow  test b"):
        errs = errors_of(step(variant))
        assert len(errs) == 1 and errs[0].endswith("Did you mean: 'Sub-workflow test B'?"), errs
    print("ok workflow names checked exactly")

    for text in (NO_SECTION, NO_SECTION + "\n## Workflows\n\n_No saved workflows._\n"):
        cp.write_text(text)
        errs = errors_of(step())
        assert errs == [f"agents[0] 's': {RELOAD}"], errs
        c.compile_workflow(wf())   # no workflow step: such a catalog is fine
    print("ok catalog without saved workflows")
    c.COMPONENTS_CATALOG_PATH = Path("/nonexistent/components-catalog.md")

for key, value in (("provider", "openai"), ("instructions", "x"), ("tools", []), ("skill", "s"),
                   ("skill_binding", "html"), ("agent_template_id", 3), ("args", {})):
    errs = errors_of(step(**{key: value}))
    assert any(x.startswith("agents[0] 's': workflow node cannot have") and f'"{key}"' in x for x in errs), errs
for saved in ("", None, 3):
    errs = errors_of(step(saved))
    assert any(x.startswith("agents[0] 's': workflow node needs \"workflow\"") for x in errs), errs
w = step(); w["flow"][1] = ["s.done", "output"]
assert any("named exits" in x for x in errors_of(w))
print("ok workflow step refused fields")

for bad in (5, ["x"], "  ", "", None):
    assert errors_of(step(name=bad)) == ["agents[0] 's': \"name\" must be a non-empty string"], bad
print("ok workflow step name")

SELF = "workflow 'S' cannot use itself"
assert errors_of(step("S")) == [SELF]
with tempfile.TemporaryDirectory() as t:
    cp = Path(t) / "components-catalog.md"; cp.write_text(WORKFLOWS)
    c.COMPONENTS_CATALOG_PATH = cp
    assert errors_of(step("S")) == [SELF]   # not saved yet: not also an unknown name
    c.COMPONENTS_CATALOG_PATH = Path("/nonexistent/components-catalog.md")
c.compile_workflow(step("s"))   # the match is exact, as in the app
print("ok workflow cannot use itself")

w = triage(unclear="s")
w["agents"][2] = {"id": "s", "kind": "workflow", "workflow": "Other"}
w["flow"] = [["start", "d"], ["d", "bill"], ["d", "s"], ["bill", "output"], ["s", "output"]]
d = c.compile_workflow(w)
assert d["definition"]["nodes"][1]["config"]["settings"]["unclear_branch"] == "Other"
assert d["definition"]["edges"][2] == {"from": "2", "to": "4", "from_port": "output_1"}
w["agents"][1]["name"] = "other"
errs = errors_of(w)
assert any(x.startswith("dispatcher 'd': choices 'bill' and 's' have the same name") for x in errs), errs
print("ok dispatcher chooses a workflow step")

# --- loops ---
LOOP_NEEDS = "a loop needs a code node with an exit out of it"


def agent(i, **extra):
    return {"id": i, "name": i.upper(), "provider": "openai", "instructions": "x", **extra}


def comp(i="enum", **extra):
    return {"id": i, "kind": "component", "component": "Enumerator", **extra}


def graph(agents, flow):
    return {"name": "L", "start": {"prompt": "go"}, "agents": agents, "flow": flow}


def pos(dsl):
    """Column of every node, by canvas name ("start"/"output" included)."""
    return {n["agent_name"] or n["node_type"]: n["position"]["x"] for n in dsl["definition"]["nodes"]}


def enumerate_wf(**extra):
    return graph([comp(**extra), agent("work"), agent("next")],
                 [["start", "enum"], ["enum.item", "work"], ["work", "enum"],
                  ["enum.end", "next"], ["next", "output"]])


d = c.compile_workflow(enumerate_wf())
x = pos(d)
assert x["start"] < x["Enumerator"] < x["WORK"] and x["Enumerator"] < x["NEXT"] < x["output"], x
assert {"from": "3", "to": "2", "from_port": "output_1"} in d["definition"]["edges"]
assert all("max_loop_runs" not in n["config"] for n in d["definition"]["nodes"])
print("ok loop through a component exit")

# The body declared and linked first: the columns do not depend on declaration order.
w = enumerate_wf()
w["agents"].reverse(); w["flow"].reverse()
x = pos(c.compile_workflow(w))
assert x["start"] < x["Enumerator"] < x["WORK"], x
print("ok loop columns, reversed declaration")

# The exit out of the loop goes straight to output.
d = c.compile_workflow(graph([comp(), agent("work")],
                             [["start", "enum"], ["enum.item", "work"], ["work", "enum"], ["enum.end", "output"]]))
x = pos(d)
assert x["start"] < x["Enumerator"] < min(x["WORK"], x["output"]), x
print("ok loop exit straight to output")

# A component that loops on itself.
d = c.compile_workflow(graph([comp("pager")], [["start", "pager"], ["pager.item", "pager"], ["pager.end", "output"]]))
x = pos(d)
assert x["start"] < x["Enumerator"] < x["output"], x
print("ok self-loop")

# The engine runs a loop from its component: one entered elsewhere would start the component with no input.
ENTRY = ("a loop starts at its component: link into 'enum' from outside the loop, "
         "and come back to it from the loop's last node")
assert errors_of(graph([agent("work"), comp()],
                       [["start", "work"], ["work", "enum"], ["enum.item", "work"], ["enum.end", "output"]])) == [
    "graph: loop through enum, work \u2014 " + ENTRY]
# The same loop entered at its component.
x = pos(c.compile_workflow(graph([agent("work"), comp()],
                                 [["start", "enum"], ["enum.item", "work"], ["work", "enum"],
                                  ["enum.end", "output"]])))
assert x["start"] < x["Enumerator"] < min(x["WORK"], x["output"]), x
print("ok loop entered at its component")

assert errors_of(graph([agent("a"), agent("b")],
                       [["start", "a"], ["a", "b"], ["b", "a"], ["b", "output"]])) == [
    "graph: cycle through a, b \u2014 " + LOOP_NEEDS]
assert errors_of(graph([agent("a")], [["start", "a"], ["a", "a"], ["a", "output"]])) == [
    "graph: cycle through a \u2014 " + LOOP_NEEDS]
# A component whose exits all stay inside the loop does not open it.
assert errors_of(graph([comp(), agent("work"), agent("next")],
                       [["start", "enum"], ["enum.item", "work"], ["work", "enum"], ["work", "next"],
                        ["next", "output"]])) == ["graph: cycle through enum, work \u2014 " + LOOP_NEEDS]
# Two loops, both reported; one message per loop however many links close it.
assert errors_of(graph([agent("a"), agent("b"), agent("d"), agent("e"), agent("f")],
                       [["start", "a"], ["a", "b"], ["b", "a"], ["b", "d"], ["d", "e"], ["e", "f"], ["f", "d"],
                        ["f", "e"], ["f", "output"]])) == [
    "graph: cycle through a, b \u2014 " + LOOP_NEEDS, "graph: cycle through d, e, f \u2014 " + LOOP_NEEDS]
print("ok agent cycles refused")

# The engine opens one link back into a loop's component: a second one is refused, as it refuses it.
assert errors_of(graph([comp(), agent("a"), agent("b")],
                       [["start", "enum"], ["enum.item", "a"], ["enum.item", "b"], ["a", "enum"], ["b", "enum"],
                        ["enum.end", "output"]])) == [
    "graph: cycle through a, b, enum \u2014 only one link may come back into the loop's component; "
    "join the branches in one node first"]
c.compile_workflow(graph([comp(), agent("a"), agent("b"), agent("j")],
                         [["start", "enum"], ["enum.item", "a"], ["enum.item", "b"], ["a", "j"], ["b", "j"],
                          ["j", "enum"], ["enum.end", "output"]]))
print("ok one link back")

# A loop inside a loop: the engine gates both on the outer component, so the inner one stays closed.
NESTED = "a loop cannot be nested inside another (the engine runs one loop per component gate)"
assert errors_of(graph([comp("o"), comp("i"), agent("w")],
                       [["start", "o"], ["o.item", "i"], ["i.item", "w"], ["w", "i"], ["i.end", "o"],
                        ["o.end", "output"]])) == ["graph: cycle through i, w \u2014 " + NESTED]
# The inner loop is an agent's link to itself.
assert errors_of(graph([comp(), agent("a")],
                       [["start", "enum"], ["enum.item", "a"], ["a", "a"], ["a", "enum"],
                        ["enum.end", "output"]])) == ["graph: cycle through a \u2014 " + NESTED]
print("ok nested loop refused")

# A dispatcher inside a loop, `unclear` on the child that closes it.
d = c.compile_workflow(graph(
    [comp(), {**agent("d"), "kind": "dispatcher", "unclear": "back"}, agent("back"), agent("side")],
    [["start", "enum"], ["enum.item", "d"], ["d", "back"], ["d", "side"], ["back", "enum"], ["side", "back"],
     ["enum.end", "output"]]))
settings = next(n for n in d["definition"]["nodes"] if n["agent_name"] == "D")["config"]["settings"]
assert settings["unclear_branch"] == "BACK", settings
x = pos(d)
assert x["start"] < x["Enumerator"] < x["D"] < x["SIDE"] < x["BACK"], x
print("ok dispatcher inside a loop")

d = c.compile_workflow(enumerate_wf(max_loop_runs=5))
cfg = {n["agent_name"]: n["config"] for n in d["definition"]["nodes"]}
assert cfg["Enumerator"]["max_loop_runs"] == 5 and "max_loop_runs" not in cfg["WORK"]
GATE = "max_loop_runs goes on the loop's component (the code node the loop is entered at)"
for extra in ({"id": "n", "kind": "workflow", "workflow": "W"}, agent("n"), {**agent("n"), "kind": "dispatcher"},
              {"id": "n", "kind": "playbook", "playbook": "k"}, comp("n"), {"id": "n", "kind": "output"}):
    flow = [["start", "n"]]
    if extra.get("kind") == "dispatcher":
        flow += [["n", "t"], ["t", "output"]]
    elif extra.get("kind") != "output":
        flow += [["n", "output"]]
    agents = [{**extra, "max_loop_runs": 5}] + ([agent("t")] if extra.get("kind") == "dispatcher" else [])
    assert errors_of(graph(agents, flow)) == ["'n': " + GATE], extra   # no loop: nothing reads it
# In a loop, but not its component: an agent, and a second component that gates nothing.
for body in (agent("work", max_loop_runs=5), comp("work", max_loop_runs=5)):
    assert errors_of(graph([comp(), body],
                           [["start", "enum"], ["enum.item", "work"], ["work", "enum"],
                            ["enum.end", "output"]])) == ["'work': " + GATE], body
c.compile_workflow(graph([comp("pager", max_loop_runs=5)],
                         [["start", "pager"], ["pager.item", "pager"], ["pager.end", "output"]]))
for bad in (0, -1, "5", 2.5, True, None):
    assert errors_of(enumerate_wf(max_loop_runs=bad)) == [
        f"agents[0] 'enum': \"max_loop_runs\" must be a whole number of 1 or more, got {bad!r}"], bad
print("ok max_loop_runs")

# Reachability and path to output are still checked in a looped graph.
errs = errors_of(graph([comp(), agent("work"), agent("lost"), agent("dead")],
                       [["start", "enum"], ["enum.item", "work"], ["work", "enum"], ["enum.end", "output"],
                        ["enum.end", "dead"], ["lost", "output"]]))
assert any("'lost' is not reachable" in x for x in errs), errs
assert any("'dead' has no path" in x for x in errs), errs
assert not any("cycle" in x for x in errs), errs
print("ok looped graph keeps the other checks")

# --- the examples in references/ compile, and their .dsl.json is what compile.py produces now ---
REFS = Path(__file__).resolve().parent.parent / "references"
examples = sorted(REFS.glob("*.simple.json"))
assert REFS / "example-dispatch-loop.simple.json" in examples, examples
assert (REFS / "example-dispatch-loop.dsl.json").exists()
with tempfile.TemporaryDirectory() as t:
    # The app's catalogs differ per install: names are unchecked here, so the MCP catalog lists the mcp_ names used.
    used = sorted({x for p in examples for a in json.loads(p.read_text())["agents"]
                   for x in a.get("tools", []) if x.startswith("mcp_")})
    mp = Path(t) / "mcp-catalog.md"; mp.write_text("".join(f"- `{x}`\n" for x in used))
    real_mcp, c.MCP_CATALOG_PATH = c.MCP_CATALOG_PATH, mp
    for p in examples:
        try:
            d = c.compile_workflow(json.loads(p.read_text()))
        except c.ValidationError as e:
            assert False, f"{p.name}: {e.errors}"
        dsl = p.with_name(p.name.replace(".simple.json", ".dsl.json"))
        if dsl.exists():
            assert d == json.loads(dsl.read_text()), f"{dsl.name} is stale: regenerate it with compile.py"
    c.MCP_CATALOG_PATH = real_mcp
print("ok examples compile")

print("ALL PASS")
