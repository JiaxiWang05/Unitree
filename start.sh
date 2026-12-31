#!/usr/bin/env bash
# The menu for the lab's Ubuntu laptop:   bash ~/Unitree/start.sh
# It asks what you want to do and does it. The first time it offers to open by itself whenever you log in.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AUTO=~/.config/autostart/g1-robot.desktop
ICON=~/.local/share/applications/g1-robot.desktop
STATE=~/.config/g1-menu; mkdir -p "$STATE"

entry() { # the same small file starts the menu at login and from the list of programs
  local run="bash \"$REPO/start.sh\"" term=true
  command -v gnome-terminal >/dev/null && { run="gnome-terminal --maximize -- bash \"$REPO/start.sh\""; term=false; }
  mkdir -p "$(dirname "$1")"
  printf '[Desktop Entry]\nType=Application\nName=G1 robot\nComment=Start the robot, see its cameras, open the recordings\nExec=%s\nIcon=camera-web\nTerminal=%s\n' "$run" "$term" >"$1"
}
login_on() { entry "$AUTO"; entry "$ICON"; echo "Done: the menu opens when you log in, and 'G1 robot' is in the list of programs."; }
show() { if command -v xdg-open >/dev/null; then xdg-open "$1" >/dev/null 2>&1; elif command -v open >/dev/null; then open "$1"; else echo "$1"; fi; }
webcam() { # where is the webcam? Enter keeps the last answer. The program needs nothing else to be set
  local last a; last=$(cat "$STATE/webcam" 2>/dev/null); [[ $last == head ]] || last=chest
  read -r -p "Where is the webcam now? c = chest, h = head, Enter = $last, as last time: " a
  case $a in [cC]*) last=chest ;; [hH]*) last=head ;; esac
  echo "$last" >"$STATE/webcam"; PLACE=--$last
}
session() { webcam; bash "$REPO/scripts/robot-session.sh" "$@" "$PLACE"; }

if [[ ! -e $STATE/asked ]]; then
  touch "$STATE/asked"
  read -r -p "Open this menu by itself every time you log in to this computer? [y/n] " a || a=n
  [[ $a == [yY]* ]] && login_on
fi

while true; do
  if ping -c 1 -W 1 192.168.123.164 >/dev/null 2>&1; then robot="connected"; else robot="not found yet (switch it on, plug in the cable, wait 2 minutes)"; fi
  cat <<X

  ================  G1 ROBOT  ================
  Robot: $robot

  1  See the cameras          both cameras, live, in the browser. It does not talk
  2  Start the robot          first time today: set up, check, talk. The live page opens by itself
  3  Start again              later the same day, no set-up
  4  Open the live page       when the robot is already running
  5  Recordings               open the folder and the newest page of results
  6  All tests                the long session, step by step
  7  Update                   get the newest program from GitHub
  8  Open at login            on or off
  q  Quit

X
  read -r -p "  Your choice: " c || exit 0
  case $c in
    1) session --cameras ;;
    2|3)
      [[ $c == 2 ]] && how=--point || how=--again
      read -r -p "Also save the camera's video of every visit? Only with the lab's approval, and tell people. [y/n] " v
      read -r -p "Real visitors today? y = the best voice, n = the cheap voice for tests: [y/n] " b
      extra=(); [[ $v == [yY]* ]] && extra+=(--video); [[ $b == [yY]* ]] && extra+=(--best-voice)
      session "$how" "${extra[@]}" ;;
    4) bash "$REPO/scripts/live-view.sh" ;;
    5)
      mkdir -p "$REPO/recordings"
      day=$(ls -t "$REPO"/recordings/*/DAY.md 2>/dev/null | head -1)
      show "$REPO/recordings"; if [[ -n $day ]]; then show "$day"; else echo "No results yet."; fi ;;
    6) session ;;
    7) git -C "$REPO" pull --ff-only && exec bash "$REPO/start.sh" ;;
    8) if [[ -e $AUTO ]]; then rm -f "$AUTO"; echo "Off: the menu no longer opens at login."; else login_on; fi ;;
    q|Q) exit 0 ;;
    *) echo "Please type a number from 1 to 8, or q." ;;
  esac
done
