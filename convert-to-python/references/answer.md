# The answer: what you write for one work item

Write it as one JSON object to `/scratch/answer.json` (in `input_files` of the `place.py` call). Start from the
bundle's `answer_template`: it already has the item id, the file paths and every obligation id.

| key | required | content |
|---|---|---|
| `item` | yes | the bundle's item id |
| `code` | whole items | one entry per unit in `target.units`: `path` exactly as given, `text` the whole module, defining `class <name>` at the top level (`target.units[].name`); imports of other converted units use the module of their `class_fqn` (`from <module> import <Class>`) |
| `members` | parts (`target.part` is set) | the class's methods, named as `target.part.methods` says (and nested classes or class constants), at any indentation: no `class` line, no `__init__`, no import lines. The script assembles the class from all parts, part 1 first, with `self.ws` (the unit's storage) and the collaborators of `target.skeleton` set in `__init__`; do not redefine those names |
| ↳ several units | parts of a group (`target.units` has more than one) | `members` is an object `{"<unit id>": "<members>"}`, one entry per unit; each unit is assembled with its own skeleton from `target.skeletons` |
| `imports` | parts | the import lines the members need (`from decimal import ROUND_DOWN, localcontext`); `Decimal`, `decimals`, `fixed_text`, `Ref`, `KeyedStore`, `Resp`, `StoreResult`, `Commit`, `BlockerError`, the storage class and the collaborators' classes are already imported |
| `tests` | when an obligation has `test_required` | pytest modules in `target.test_dir`, named `test_<name>.py` (a part: the name in the template, e.g. `test_<unit>_part2.py`; a file another item wrote is refused); each required obligation appears in a test as `# covers: <id>` |
| `support` | optional | test helpers that are not tests (fakes, builders), `<name>.py` in `target.test_dir`; tests import them by module name (`from in_memory_accounts import InMemoryAccounts`) |
| `equivalence` | when the template has it | `<unit>_equivalence.py` with `def run(case: EquivalenceCase) -> EquivalenceResult:` running the unit on one recorded case |
| ↳ case shape | | `case.inputs` and `case.outputs` are keyed by the strings of the unit's `observable.inputs` / `outputs`; `case.stores` maps a store id to `{"before": rows, "after": rows}`, a row maps field names as in the model (`ACCT-ID`) to values: elementary fields only (no overlay views; a table field as a list of rows), fixed text with its padding kept, decimals as exact strings. Return the same keys in `EquivalenceResult(outputs=..., stores_after=..., raised=<exception class name or None>)` |
| `obligations` | yes | for every bundle obligation: `{id, how, where}`: what the code does about it and in which method. A `test:<test unit>` obligation: keep what that source test checks (bundle `tests`) in this item's tests and say which test does; a `fallthrough:<routine>` obligation: the explicit call you wrote; an `entry:<unit>` obligation: write `def start(self, inputs: dict[str, str]) -> dict[str, object]:` exactly (inputs keyed by the parameter names the obligation lists — not the `observable` strings that key equivalence cases, which may add a group name in front — as text; it calls the start routine and returns the outputs by their model names) and list it in `signatures`; a `<category>-entry:<unit>` obligation (a unit run once per request): the `def` line it gives, listed in `signatures`; an obligation that says "write exactly": that call, as given |
| `bindings` | only when a `binding` obligation is listed (the model states no record layout for that store) | `{"<store id>": {"record": "<type id>", "key": "<python type>"}}`, taken from the source text |
| `signatures` | yes (may be empty) | every method later items may call: its `def` line copied exactly from your code, without the body (`def save(self, account: Account) -> None:`) |
| `reported` | yes (may be empty) | `{id or what, why}`: an obligation you cannot honor, or anything the bundle does not explain |

The script refuses: a missing obligation, a required test without its `# covers:` line, a path outside the
target, a `# convert-to-python:` comment (it writes provenance itself), a call to a blocker's stub class, a
signature that does not occur in the code, code or members that are not valid Python, a binding to an id that is
not a type of the model.

## Example (a part, shortened where it says `...`)

```json
{
  "item": "item:cobol-interest:2",
  "members": "def add_interest(self) -> None:\n    \"\"\"2000-ADD-INTEREST ...\"\"\"\n    self.ws.set_ws_ok()\n    rec = self.ws.acct_record\n    with localcontext() as c:\n        c.prec, c.rounding = 34, ROUND_DOWN\n        raw = rec.acct_balance * rec.acct_rate / Decimal(12)\n    self.ws.ws_interest = decimals.truncate_high(raw, IntcalcStorage.WS_INTEREST_PRECISION, IntcalcStorage.WS_INTEREST_SCALE, decimals.rounding(\"half-up\"))\n    total = decimals.fit(rec.acct_balance + self.ws.ws_interest, AcctRecord.ACCT_BALANCE_PRECISION, AcctRecord.ACCT_BALANCE_SCALE, decimals.rounding(\"truncate\"))\n    if total.size_error:\n        self.ws.set_ws_overflow()\n        self.ws.dfhcommarea.ca_result = \"OV\"\n    else:\n        rec.acct_balance = total.value\n    ...\n\ndef rewrite_account(self) -> None:\n    ...\n",
  "imports": ["from decimal import ROUND_DOWN, localcontext",
              "from converted_example_cobol_interest.types.acct_record import AcctRecord"],
  "tests": [{"path": "tests/app/test_intcalc_interest.py",
             "text": "from decimal import Decimal\n...\n\ndef test_interest_is_rounded_half_up():\n    # covers: behavior:prog:INTCALC#2000-ADD-INTEREST:rounding\n    ...\n"}],
  "obligations": [
    {"id": "behavior:prog:INTCALC#2000-ADD-INTEREST:rounding", "how": "decimals.rounding('half-up') when WS-INTEREST is set to scale 2", "where": "add_interest"},
    {"id": "behavior:prog:INTCALC#2000-ADD-INTEREST:overflow", "how": "decimals.fit on the ADD: a size error keeps ACCT-BALANCE and sets CA-RESULT 'OV'", "where": "add_interest"}
  ],
  "signatures": ["def add_interest(self) -> None:", "def rewrite_account(self) -> None:"],
  "reported": []
}
```
