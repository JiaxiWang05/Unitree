#!/usr/bin/env bash
# The icon "G1 robot": on the desktop, in the list of programs and, if wanted, at login.
#   bash panel/icons.sh             put the icon on the desktop and into the list of programs
#   bash panel/icons.sh login on    also open the page by itself at every login (or: login off)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
entry() {
  mkdir -p "$(dirname "$1")"
  printf '[Desktop Entry]\nType=Application\nVersion=1.0\nName=G1 robot\nComment=Start the robot, see its cameras, open the results\nExec=bash "%s/open.sh"\nIcon=%s/art/icon.png\nTerminal=false\nCategories=Utility;\nStartupNotify=false\n' "$HERE" "$HERE" >"$1"
  chmod +x "$1"
}
if [[ ${1:-} == login ]]; then
  [[ ${2:-} == on ]] && entry ~/.config/autostart/g1-robot.desktop || rm -f ~/.config/autostart/g1-robot.desktop
  exit 0
fi
entry ~/.local/share/applications/g1-robot.desktop
DESK=$(xdg-user-dir DESKTOP 2>/dev/null); [[ -n $DESK && $DESK != "$HOME" && $DESK != "$HOME/" ]] || DESK=~/Desktop
if [[ -d $DESK ]]; then
  entry "$DESK/g1-robot.desktop"
  gio set "$DESK/g1-robot.desktop" metadata::trusted true 2>/dev/null # Ubuntu asks for "Allow Launching" otherwise
fi
[[ -e ~/.config/autostart/g1-robot.desktop ]] && entry ~/.config/autostart/g1-robot.desktop # the old one opened a terminal
exit 0
