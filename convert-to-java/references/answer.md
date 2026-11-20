# The answer: what you write for one work item

Write it as one JSON object to `/scratch/answer.json` (in `input_files` of the `place.py` call). Start from the
bundle's `answer_template`: it already has the item id, the file paths and every obligation id.

| key | required | content |
|---|---|---|
| `item` | yes | the bundle's item id |
| `code` | whole items | one entry per unit in `target.units`: `path` exactly as given, `text` the whole Java file starting with `package <target package>;` and declaring the unit's class |
| `members` | parts (`target.part` is set) | only class members: methods, nested classes, constants. No `package`, no class declaration, no constructor: the script assembles the class from all parts in order, with the storage field `ws` and the collaborators of `target.skeleton` as constructor parameters |
| ↳ several units | parts of a group (`target.units` has more than one) | `members` is an object `{"<unit id>": "<members>"}`, one entry per unit; each unit is assembled with its own skeleton from `target.skeletons` |
| `imports` | parts | import names the members need (`java.math.RoundingMode`); the common ones are already there |
| `tests` | when an obligation has `test_required` | JUnit 5 files in `target.test_dir`, named `<Name>Test.java` (a part: the name in the template, e.g. `<Unit>Part2Test.java`; a file another item wrote is refused); each required obligation appears in a test as `// covers: <id>` |
| `support` | optional | test helpers that are not tests (fakes, builders), in `target.test_dir` |
| `equivalence` | when the template has it | `<Unit>Equivalence.java` with `public static EquivalenceResult run(EquivalenceCase c)`: runs the unit on one recorded case, keyed by the names in the unit's `observable` |
| ↳ case shape | | `c.inputs()` and `c.outputs()` are keyed by the strings of the unit's `observable.inputs` / `outputs`; `c.stores()` maps a store id to `{"before": rows, "after": rows}`, a row maps field names as in the model (`ACCOUNT-ID`) to values; decimals are exact strings. Return the same keys in `EquivalenceResult` |
| `obligations` | yes | for every bundle obligation: `{id, how, where}`: what the code does about it and in which method. A `test:<test unit>` obligation: keep what that source test checks (bundle `tests`: its test routines, what they call and raise) in this item's tests, and say which test does; a `fallthrough:<routine>` obligation: the explicit call you wrote; an `entry:<unit>` obligation: write `public Map<String, Object> start(Map<String, String> inputs)` exactly (the inputs by their model names, as text; it calls the start routine and returns the outputs by their model names) and list it in `signatures` |
| `bindings` | only when a `binding` obligation is listed (the model states no record layout for that store) | `{"<store id>": {"record": "<type id>", "key": "<Java type>"}}`: the record layout and key type the code reads and writes through that store, taken from the source text |
| `signatures` | yes (may be empty) | every method later items may call, copied exactly from your code (`public void save(Account account)`) |
| `reported` | yes (may be empty) | `{id or what, why}`: an obligation you cannot honor, or anything the bundle does not explain |

The script refuses: a missing obligation, a required test without its `// covers:` line, a path outside the
target, a `// convert-to-java:` comment (it writes provenance itself), a call to a blocker's stub class, a signature
that does not occur in the code, a binding to an id that is not a type of the model.

## Example (a whole item; shortened where it says `...`)

```json
{
  "item": "item:java-transfer:4",
  "code": [
    {
      "path": "src/main/java/converted/example_java_transfer/com/example/bank/TransferService.java",
      "text": "package converted.example_java_transfer.com.example.bank;\n\nimport java.math.BigDecimal;\nimport java.math.RoundingMode;\nimport java.util.List;\nimport java.util.function.Predicate;\nimport org.springframework.stereotype.Service;\n\n/** Moves money between accounts. Kept as in the model: one transfer at a time per instance (synchronized), and\n *  no transaction around the two saves (none was declared). */\n@Service\npublic class TransferService {\n    private final AccountRepository accounts;\n\n    public TransferService(AccountRepository accounts) {\n        this.accounts = accounts;\n    }\n\n    /** Moves amount from one account to another; amounts are rounded half-up to the cent. */\n    public synchronized void transfer(String fromId, String toId, BigDecimal amount) {\n        BigDecimal cents = amount.setScale(2, RoundingMode.HALF_UP);\n        Account from = accounts.find(fromId).orElseThrow(() -> new IllegalArgumentException(fromId));\n        Account to = accounts.find(toId).orElseThrow(() -> new IllegalArgumentException(toId));\n        if (from.getBalance().compareTo(cents) < 0) {\n            throw new InsufficientFundsException(fromId);\n        }\n        from.setBalance(from.getBalance().subtract(cents));\n        to.setBalance(to.getBalance().add(cents));\n        accounts.save(from);\n        accounts.save(to);\n    }\n\n    public static <T> long count(List<T> items, Predicate<T> test) {\n        return items.stream().filter(test).count();\n    }\n}\n"
    }
  ],
  "tests": [
    {
      "path": "src/test/java/converted/example_java_transfer/com/example/bank/TransferServiceTest.java",
      "text": "package converted.example_java_transfer.com.example.bank;\n\nimport static org.junit.jupiter.api.Assertions.*;\n\nimport java.math.BigDecimal;\nimport java.util.List;\nimport java.util.concurrent.*;\nimport org.junit.jupiter.api.Test;\n\nclass TransferServiceTest {\n    @Test\n    void amountIsRoundedHalfUpToTheCent() {\n        // covers: behavior:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):rounding\n        InMemoryAccounts db = new InMemoryAccounts().with(\"A\", \"100.00\").with(\"B\", \"0.00\");\n        new TransferService(db).transfer(\"A\", \"B\", new BigDecimal(\"10.005\"));\n        assertEquals(new BigDecimal(\"89.99\"), db.rows.get(\"A\"));\n        assertEquals(new BigDecimal(\"10.01\"), db.rows.get(\"B\"));\n    }\n    // ... one test per obligation with test_required ...\n}\n"
    }
  ],
  "support": [
    {
      "path": "src/test/java/converted/example_java_transfer/com/example/bank/InMemoryAccounts.java",
      "text": "package converted.example_java_transfer.com.example.bank;\n... class InMemoryAccounts implements AccountRepository { ... }\n"
    }
  ],
  "equivalence": {
    "path": "src/test/java/converted/example_java_transfer/com/example/bank/TransferServiceEquivalence.java",
    "text": "package converted.example_java_transfer.com.example.bank;\n...\npublic final class TransferServiceEquivalence {\n    public static EquivalenceResult run(EquivalenceCase c) { ... }\n}\n"
  },
  "obligations": [
    {
      "id": "behavior:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):rounding",
      "how": "amount.setScale(2, RoundingMode.HALF_UP), as stated",
      "where": "transfer"
    },
    {
      "id": "raise:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):0",
      "how": "throws InsufficientFundsException(fromId) when the balance is below the amount",
      "where": "transfer"
    },
    {
      "id": "raise:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):1",
      "how": "throws IllegalArgumentException(id) when an account is not found",
      "where": "transfer"
    },
    {
      "id": "transaction:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):0",
      "how": "no transaction added: the model says none is declared and the two saves are separate",
      "where": "transfer"
    },
    {
      "id": "concurrency:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal)",
      "how": "the method stays synchronized on the service instance (a Spring singleton)",
      "where": "transfer"
    },
    {
      "id": "dispatch:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):18",
      "how": "accounts.find(fromId): called through the declared type; Spring injects the implementation (JdbcAccountRepository)",
      "where": "transfer"
    }
  ],
  "signatures": [
    "public TransferService(AccountRepository accounts)",
    "public synchronized void transfer(String fromId, String toId, BigDecimal amount)",
    "public static <T> long count(List<T> items, Predicate<T> test)"
  ],
  "reported": []
}
```
