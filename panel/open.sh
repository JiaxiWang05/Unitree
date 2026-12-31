#!/usr/bin/env bash
# What the icon does: starts the control page if it is not running, then opens it in the browser. No terminal needed.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
URL=http://127.0.0.1:${G1_PANEL_PORT:-8790}; LOG=~/.config/g1-menu/panel.log; mkdir -p ~/.config/g1-menu
ping_page() { python3 -c 'import json, sys, urllib.request as u; d = json.load(u.build_opener(u.ProxyHandler({})).open(sys.argv[1] + "/ping", timeout=2)); print(d["version"], int(d["busy"]), d["pid"])' "$URL" 2>/dev/null; }
say() { echo "$1"; command -v zenity >/dev/null && [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] && [[ ! -t 1 ]] && zenity --error --title "G1 robot" --text "$1" 2>/dev/null; }
read -r version busy pid <<<"$(ping_page)"
if [[ -n ${version:-} && $busy == 0 && $version != "$(git -C "$HERE" log -1 --format=%h 2>/dev/null)" ]]; then kill "$pid"; sleep 1; version=""; fi # updated by hand: start the new one
if [[ -z ${version:-} ]]; then
  setsid_=$(command -v setsid || true)
  $setsid_ nohup python3 "$HERE/server.py" >"$LOG" 2>&1 </dev/null &
  for _ in $(seq 50); do [[ -n $(ping_page) ]] && break; sleep .2; done
  [[ -n $(ping_page) ]] || { say "The control page did not start. The reason is in $LOG: $(tail -n 2 "$LOG")"; exit 1; }
fi
[[ ${1:-} == --quiet ]] && exit 0
for b in google-chrome chromium chromium-browser; do # a window of its own, without an address line
  command -v "$b" >/dev/null && { "$b" --app="$URL" --start-maximized >/dev/null 2>&1 & disown; exit 0; }
done
if command -v xdg-open >/dev/null; then xdg-open "$URL" >/dev/null 2>&1 & disown
elif command -v open >/dev/null; then open "$URL"; fi
exit 0
