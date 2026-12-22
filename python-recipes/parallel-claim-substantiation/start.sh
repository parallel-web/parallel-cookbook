#!/bin/sh
# Start the demo on http://127.0.0.1:8870
cd "$(dirname "$0")"
set -a; [ -f .env ] && . ./.env; set +a
exec python3 server.py "${1:-8870}"
