#!/usr/bin/env bash
# Regenerates the Java model fixtures (codemap export_model, without model.html).
# Usage: ./make.sh [daytrader7|pbw|cafe|cargotracker ...]   (no argument: all of them)
# Each export is written to a fresh temp folder, then replaces the fixture folder.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CODEMAP_DIR="${CODEMAP_DIR:-/Applications/XAMPP/xamppfiles/htdocs/codemap-java}"
DAYTRADER7_DIR="${DAYTRADER7_DIR:-$HOME/Documents/synergyAI/sources/sample.daytrader7}"
PBW7_DIR="${PBW7_DIR:-$HOME/Documents/synergyAI/sources/sample.plantsbywebsphere}"
CAFE_DIR="${CAFE_DIR:-$HOME/Documents/synergyAI/sources/websphere-cafe}"
CARGO_DIR="${CARGO_DIR:-$HOME/Documents/synergyAI/sources/sample.cargotracker}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

export_one() {  # name source
  local name="$1" src="$2" data="$WORK/$1-data" out="$WORK/$1-out"
  mkdir -p "$data"
  (cd "$CODEMAP_DIR" && .venv/bin/python - "$src" "$data" "$out" <<'PY'
import sys
from pathlib import Path
from config import AppConfig
from handlers import Handlers
src, data, out = sys.argv[1:4]
h = Handlers(AppConfig(host="127.0.0.1", port=0, data_dir=Path(data), projects={}, plugin_dirs=[Path("plugins")], plugin_timeout=120))
ix = h.index({"folder": src})
assert ix["errors"]["total"] == 0, ix["errors"]
h.export_model({"index_id": ix["index_id"], "out": out})
PY
  )
  rm -f "$out/model.html"
  mkdir -p "$HERE/$name"
  [ -d "$HERE/$name/model" ] && mv "$HERE/$name/model" "$WORK/$name-old"
  mv "$out" "$HERE/$name/model"
}

[ $# -eq 0 ] && set -- daytrader7 pbw cafe cargotracker
for name in "$@"; do
  case "$name" in
    daytrader7) export_one daytrader7 "$DAYTRADER7_DIR" ;;
    pbw) export_one pbw "$PBW7_DIR" ;;
    cafe) export_one cafe "$CAFE_DIR" ;;
    cargotracker) export_one cargotracker "$CARGO_DIR" ;;
    *) echo "unknown fixture: $name" >&2; exit 2 ;;
  esac
done
echo "done"
