#!/usr/bin/env bash
# The lab's Ubuntu laptop:   bash ~/Unitree/start.sh          opens the control page and puts its icon on the desktop
#                            bash ~/Unitree/start.sh --text   the same choices as a menu in the terminal
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AUTO=~/.config/autostart/g1-robot.desktop
STATE=~/.config/g1-menu; mkdir -p "$STATE"

login_on() { bash "$REPO/panel/icons.sh" login on; echo "Done: the control page opens by itself when you log in."; }
show() { if command -v xdg-open >/dev/null; then xdg-open "$1" >/dev/null 2>&1; elif command -v open >/dev/null; then open "$1"; else echo "$1"; fi; }
webcam() { # where is the webcam? Enter keeps the last answer. The program needs nothing else to be set
  local last a; last=$(cat "$STATE/webcam" 2>/dev/null); [[ $last == head ]] || last=chest
  read -r -p "Where is the webcam now? c = chest, h = head, Enter = $last, as last time: " a
  case $a in [cC]*) last=chest ;; [hH]*) last=head ;; esac
  echo "$last" >"$STATE/webcam"; PLACE=--$last
}
session() { webcam; bash "$REPO/scripts/robot-session.sh" "$@" "$PLACE"; }

# On a screen: the control page. It puts the icon "G1 robot" on the desktop, so this command is needed only once.
if [[ ${1:-} != --text && ( -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} || $(uname) == Darwin ) ]]; then
  if [[ ! -e $STATE/page ]]; then touch "$STATE/page"; bash "$REPO/panel/icons.sh" login on; fi # the page has a button to switch this off
  bash "$REPO/panel/icons.sh"
  bash "$REPO/panel/open.sh" && { echo "The control page is open in the browser. Next time: click the icon 'G1 robot' on the desktop."; exit 0; }
  echo "The page did not open. Here is the menu in the terminal instead."
fi

while true; do
  if ping -c 1 -W 1 192.168.123.164 >/dev/null 2>&1; then robot="connected"; else robot="not found yet (switch it on, plug in the cable, wait 2 minutes; if it does not come, choose 2)"; fi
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
    7) git -C "$REPO" pull --ff-only && exec bash "$REPO/start.sh" --text ;;
    8) if [[ -e $AUTO ]]; then rm -f "$AUTO"; echo "Off: the page no longer opens at login."; else login_on; fi ;;
    q|Q) exit 0 ;;
    *) echo "Please type a number from 1 to 8, or q." ;;
  esac
done
