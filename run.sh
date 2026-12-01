#!/usr/bin/env bash
# Управление сбором цен такси.
#   ./run.sh login   — войти в Яндекс (один раз, откроется окно браузера)
#   ./run.sh test    — пробный замер с выводом на экран
#   ./run.sh start   — включить фоновый сбор каждые 30 минут
#   ./run.sh stop    — выключить фоновый сбор
#   ./run.sh status  — работает ли сбор и последние записи журнала
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
LABEL="local.taxi-price-tracker"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
INTERVAL_SECONDS=1800

export PLAYWRIGHT_BROWSERS_PATH="$DIR/.browsers"
export PYTHONPATH="$DIR/src"
PYTHON="$DIR/.venv/bin/python"

usage() {
  sed -n '2,7p' "$0" | sed 's/^# //'
}

write_plist() {
  mkdir -p "$(dirname "$PLIST")" "$DIR/logs"
  cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$DIR/run.sh</string><string>collect</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>StartInterval</key><integer>$INTERVAL_SECONDS</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd.err</string>
</dict></plist>
EOF
}

case "${1:-}" in
  login | test | collect)
    cd "$DIR"
    exec "$PYTHON" -m taxi_price_tracker "$1"
    ;;
  start)
    write_plist
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    launchctl bootstrap "$DOMAIN" "$PLIST"
    echo "Сбор включён: каждые $((INTERVAL_SECONDS / 60)) минут. Данные: $DIR/data/prices_ГГГГ-ММ-ДД.csv"
    ;;
  stop)
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Сбор выключен."
    ;;
  status)
    if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
      echo "Сбор: включён"
    else
      echo "Сбор: выключен"
    fi
    tail -n 5 "$DIR/logs/collector.log" 2>/dev/null || echo "Журнал пока пуст."
    ;;
  *)
    usage
    ;;
esac
