#!/usr/bin/env bash
# Serve the Lineguard C2 mock-up on the LAN.
# Usage: ./serve.sh [port]   (default 8080; Fedora Workstation's firewall allows 1025-65535 by default)
set -euo pipefail
cd "$(dirname "$0")/c2_system"
PORT="${1:-8080}"
[ -f data/timeline_single_power.json ] || python3 sim/simulate.py
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo "Lineguard C2:  http://localhost:${PORT}   LAN: http://${IP:-<this-ip>}:${PORT}"
exec python3 -m http.server "$PORT" --bind 0.0.0.0
