# Java fixtures

Codemap model exports (without `model.html`; `items/` is kept, the validator reads evidence ids from it) of three
WebSphere applications. Regenerate with `./make.sh` (env: `CODEMAP_DIR`, `DAYTRADER7_DIR`, `PBW7_DIR`, `CAFE_DIR`).

| Fixture | Source | Commit |
|---|---|---|
| `daytrader7/model` | DayTrader 7 (`~/Documents/sample.daytrader7`) | 643d04c (clean checkout) |
| `pbw/model` | Plants by WebSphere (`~/Documents/sample.plantsbywebsphere`) | bf5f18b |
| `cafe/model` | websphere-cafe (`~/Documents/websphere-cafe`) | 5171b4d |

Exported with codemap (`codemap-java`) at a996134 (`feat/export-serves`; the unit documents carry `serves`).
