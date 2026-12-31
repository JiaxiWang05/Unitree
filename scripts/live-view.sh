#!/usr/bin/env bash
# Open the live page on this computer: both cameras, what the robot heard, what it is waiting for and why.
#   bash scripts/live-view.sh                     the lab's Ubuntu laptop, by cable to the robot
#   bash scripts/live-view.sh 192.168.123.164     another robot address
# Start the greeter first (scripts/robot-session.sh turns the page on: GREETER_LIVE_VIEW=8080).
set -euo pipefail
[[ -n ${G1_PANEL:-} ]] && exit 0 # started from the control page (panel/), which shows the live page itself
HOST=${1:-192.168.123.164}; HOST=${HOST#*@}; URL="http://$HOST:${2:-8080}"
echo "waiting for $URL (is the greeter running, and the cable in?) ..."
for _ in $(seq 90); do
  if python3 -c 'import sys, urllib.request as u; u.build_opener(u.ProxyHandler({})).open(sys.argv[1], timeout=2)' "$URL/" 2>/dev/null; then
    echo "open: $URL"
    if command -v xdg-open >/dev/null; then xdg-open "$URL" >/dev/null 2>&1 || true
    elif command -v open >/dev/null; then open "$URL"; fi
    exit 0
  fi
  sleep 1
done
echo "no answer. On the robot: .venv/bin/python -m greeter --live-view 8080 (or GREETER_LIVE_VIEW=8080 in ~/.config/g1-greeter/greeter.env)" >&2
exit 1
