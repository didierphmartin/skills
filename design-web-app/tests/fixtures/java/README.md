# Java fixtures

Codemap model exports (without `model.html`; `items/` is kept, the validator reads evidence ids from it) of three
WebSphere applications and of a fourth Java EE application never used during development (the genericity check).
Regenerate with `./make.sh [name ...]` (no name: all; env: `CODEMAP_DIR`, `DAYTRADER7_DIR`, `PBW7_DIR`, `CAFE_DIR`,
`CARGO_DIR`).

| Fixture | Source | Commit |
|---|---|---|
| `daytrader7/model` | DayTrader 7 (`~/Documents/sample.daytrader7`) | 643d04c (clean checkout) |
| `pbw/model` | Plants by WebSphere (`~/Documents/sample.plantsbywebsphere`) | bf5f18b |
| `cafe/model` | websphere-cafe (`~/Documents/websphere-cafe`) | 5171b4d |
| `cargotracker/model` | Eclipse Cargo Tracker (`~/Documents/sample.cargotracker`, github.com/eclipse-ee4j/cargotracker; Jakarta EE 10, 23 pages, 112 classes) | 4d26b8f |

Exported with codemap at c46823a (`feat/export-serves`, java plug-in 0.6.1: the unit documents carry `serves`, each call its full `args`), run from `htdocs/codemap-forms` through a temporary `CODEMAP_DIR` of symlinks (codemap-forms files plus codemap-java's `.venv`, made outside the repo).

Cargo Tracker has no reference answers (it is the unseen application): `tests/acceptance/test_java_apps.py` checks
what runs without judgment. Its pages are PrimeFaces (`p:*`) components, which the java plug-in 0.6.1 records only
as `other` tags (no binding, action or value): the export holds no field and no command on any of its pages.
