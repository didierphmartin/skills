# Java fixtures

Codemap model exports (without `model.html`; `items/` is kept, the validator reads evidence ids from it) of three
WebSphere applications and of a fourth Java EE application never used during development (the genericity check).
Regenerate with `./make.sh [name ...]` (no name: all; env: `CODEMAP_DIR`, `DAYTRADER7_DIR`, `PBW7_DIR`, `CAFE_DIR`,
`CARGO_DIR`).

| Fixture | Source | Commit |
|---|---|---|
| `daytrader7/model` | DayTrader 7 (`~/Documents/synergyAI/sources/sample.daytrader7`) | 643d04c (clean checkout) |
| `pbw/model` | Plants by WebSphere (`~/Documents/synergyAI/sources/sample.plantsbywebsphere`) | bf5f18b |
| `cafe/model` | websphere-cafe (`~/Documents/synergyAI/sources/websphere-cafe`) | 5171b4d |
| `cargotracker/model` | Eclipse Cargo Tracker (`~/Documents/synergyAI/sources/sample.cargotracker`, github.com/eclipse-ee4j/cargotracker; Jakarta EE 10, 23 pages, 112 classes) | 4d26b8f |

Exported with codemap at 1251912 (`feat/export-serves`; webpages plug-in 0.2.0: JSF component libraries such as PrimeFaces, view parameters and view actions; java plug-in 0.6.2: the unit documents carry `serves`, each call its full `args`, each routine its `locals` [{name, type, init, line, assigned}] and `writes_fields`), run from `htdocs/codemap-forms` through a temporary `CODEMAP_DIR` of symlinks (codemap-forms files plus codemap-java's `.venv`, made outside the repo).

Cargo Tracker has no reference answers (it is the unseen application): `tests/acceptance/test_java_apps.py` checks
what runs without judgment. Its PrimeFaces (`p:*`) pages are read by webpages 0.2.0 (fields, commands, view
parameters and actions).
