# Java fixtures

Codemap model exports (without `model.html`; `items/` is kept, the validator reads evidence ids from it) of three
WebSphere applications. Regenerate with `./make.sh` (env: `CODEMAP_DIR`, `DAYTRADER7_DIR`, `PBW7_DIR`, `CAFE_DIR`).

| Fixture | Source | Commit |
|---|---|---|
| `daytrader7/model` | DayTrader 7 (`~/Documents/sample.daytrader7`) | 643d04c (clean checkout) |
| `pbw/model` | Plants by WebSphere (`~/Documents/sample.plantsbywebsphere`) | bf5f18b |
| `cafe/model` | websphere-cafe (`~/Documents/websphere-cafe`) | 5171b4d |

Exported with codemap at c46823a (`feat/export-serves`, java plug-in 0.6.1: the unit documents carry `serves`, each call its full `args`), run from `htdocs/codemap-forms` through a temporary `CODEMAP_DIR` of symlinks (codemap-forms files plus codemap-java's `.venv`, made outside the repo).
