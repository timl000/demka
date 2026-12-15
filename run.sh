#!/bin/sh
# Демка: локальний сайт з 2D-реплеями твоїх демок CS2 → http://127.0.0.1:7370
cd "$(dirname "$(readlink -f "$0")")"
[ -d .venv ] || { python -m venv .venv && .venv/bin/pip install -q demoparser2 vpk lz4 pillow; }
if ! curl -s -o /dev/null http://127.0.0.1:7370/api/demos; then
  nohup .venv/bin/python server.py >/tmp/demka.log 2>&1 &
  for i in $(seq 30); do curl -s -o /dev/null http://127.0.0.1:7370/ && break; sleep 0.2; done
fi
[ "$1" = "--no-open" ] || xdg-open http://127.0.0.1:7370 >/dev/null 2>&1 &
