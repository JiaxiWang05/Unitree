#!/usr/bin/env bash
# One in-person robot session, run from the lab Ubuntu laptop (adaptive@...), not on the robot:
#
#   cd ~/Unitree && git pull && bash scripts/robot-session.sh [--point] [--again] [unitree@192.168.123.164]
#
# --point: the short way. Network, deploy, speaker, self-test, then the information point (step 13): you only talk to it, and
# recordings, checks and the day's page are collected here by themselves (docs/ROBOT-DAY.md).
# --again: later the same day, or after a stop: no install and no self-test, straight to the information point.
# --video: also save the webcam's video of every visit (faces: only with the lab's approval, and tell people).
# --best-voice: for visitors. Without it the cheap voice speaks (Kokoro, about a thirteenth of the price), which is enough for tests.
# --copy: only copy the recordings that are still on the robot.
# --cameras: only both cameras, live, in the browser. No talking, no AI, no key.
# --chest or --head: where the webcam is now. The robot remembers it; each place keeps its own distance calibration.
# Or choose from a menu: bash start.sh
#
# Setup: Brio on the chest bracket or on the head (camera and mic); the robot's voice through a USB
# speaker plugged into the robot, or else this laptop's speakers (the robot's own is faulty).
# In order: network, deploy, speaker, robot settings, self-test, view and distance of the webcam
# (calibration if it is wrong), then on request: remote buttons and walk detection (--roam, on the
# gantry), standing-visitor test, recorded detection trials for the paper (A1), a live AI chat if a
# key is stored, a demo video. It never moves the robot and never asks for an API key. It asks you
# (y/n) what you saw and heard.
# Everything is saved to ~/g1-session-logs/: send session-<time>.log (and trials-*.csv) to Claude.
#
# Before running: robot charged, on the gantry, remote in hand (damping: L2 + B), cable plugged in,
# USB speaker (if any) plugged into the robot, laptop next to the robot with its volume up.
set -uo pipefail

POINT=0; AGAIN=0; VIDEO=0; CAMERAS=0; COPY=0; BEST=0; PLACE=""; HOST=unitree@192.168.123.164
for a in "$@"; do
  case $a in
    --point) POINT=1 ;;
    --again) POINT=1; AGAIN=1 ;;
    --video) VIDEO=1 ;;
    --cameras) CAMERAS=1 ;;
    --copy) COPY=1 ;;
    --best-voice) BEST=1 ;;
    --chest|--head) PLACE=${a#--} ;;
    -*) echo "unknown option: $a (known: --point, --again, --video, --best-voice, --cameras, --copy, --chest, --head)"; exit 2 ;;
    *) HOST=$a ;;
  esac
done
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGDIR=~/g1-session-logs
mkdir -p "$LOGDIR"
LOG="$LOGDIR/session-$(date +%Y%m%d-%H%M).log"
exec > >(trap '' INT; exec tee -a "$LOG") 2>&1 # Ctrl-C must not end the log

# One SSH connection reused by every step, so the robot password is typed at most once.
SOCK="/tmp/g1-ssh-$$"
SSH=(ssh -o ControlMaster=auto -o ControlPath="$SOCK" -o ControlPersist=30m -o ConnectTimeout=8)
SPEAKER_PID=""; COLLECT_PID=""; AWAKE_PID=""; PAGE_PID=""
trap '[[ -n ${HAD:-} ]] && put_back; for p in $SPEAKER_PID $COLLECT_PID $AWAKE_PID $PAGE_PID; do kill "$p" 2>/dev/null; done; "${SSH[@]}" -O exit "$HOST" >/dev/null 2>&1' EXIT
# This laptop must not fall asleep: the connection, and maybe the voice, run through it.
if command -v gnome-session-inhibit >/dev/null; then # Ubuntu's desktop asks only its own list before it dims, locks and sleeps
  gnome-session-inhibit --inhibit idle:suspend --reason "robot connected" --inhibit-only </dev/null >/dev/null 2>&1 & AWAKE_PID=$!
fi
if command -v systemd-inhibit >/dev/null; then
  systemd-inhibit --what=idle:sleep --who="G1 session" --why="robot connected" sleep 12h >/dev/null 2>&1 & AWAKE_PID="$AWAKE_PID $!"
fi
RUN() { "${SSH[@]}" -t "$HOST" "cd ~/g1-greeter && $*"; }

live_page() { bash "$REPO/scripts/live-view.sh" "$HOST" & PAGE_PID=$!; } # opens in the browser as soon as the robot answers

declare -a SUMMARY
note() { SUMMARY+=("$1"); echo ">>> $1"; }
now() { echo ">>> now: $1"; } # what the person has to do at this moment: large on the control page (panel/)
step() { echo; echo "================ $* ================"; }
ask() { # ask "question" -> 0 for yes
  local a; read -r -p "$1 [y/n] " a </dev/tty; [[ $a == [yY]* ]]
}

echo "G1 robot session $(date)  laptop: $(whoami)@$(hostname)  robot: $HOST"
echo "Log: $LOG"
git -C "$REPO" config core.sshCommand >/dev/null || note "REMINDER, once: connect this laptop to GitHub: bash scripts/link-github.sh (docs/ROBOT-DAY.md, step 0), then tell Claude"

step "1. Network"
# The robot is always 192.168.123.164. This laptop needs the address 192.168.123.99 on the network port where the robot's cable
# is; the connection "g1" of Ubuntu's NetworkManager keeps it. A cable in a port that is not known yet: one question, then it is set up.
PORTS=${G1_PORTS:-/sys/class/net}; ASKED=" "; HINT=""; HAD=""; OLD_IF=""; OLD_MAC=""
QUESTION="There is a cable in a network port that is new here. Does it go to the robot? Yes keeps this port for the robot."
cables() { # the network ports of this laptop with a cable in; no Wi-Fi, nothing that Docker made
  local p; for p in "$PORTS"/*; do [[ -e $p/device && ! -e $p/wireless && ! -e $p/phy80211 && $(cat "$p/carrier" 2>/dev/null) == 1 ]] && basename "$p"; done; true
}
robot_port() { # the port that is set up, only while a cable is in: an empty port can keep its address (Ubuntu 22.04)
  local p; for p in $(cables); do ip -4 -o addr show dev "$p" 2>/dev/null | grep -q 'inet 192\.168\.123\.' && { echo "$p"; return; }; done
}
other_cable() { # a cable that may be the robot's: its port is not set up, does not give this laptop its internet, and was not asked about yet
  local p; for p in $(cables); do
    [[ $ASKED == *" $p "* || $p == "$(robot_port)" ]] && continue
    ip route 2>/dev/null | grep -qE "^default .*dev $p( |$)" || { echo "$p"; return 0; }
  done; return 1
}
NM() { nmcli "$@" || { echo "Laptop password (sudo):"; sudo nmcli "$@"; }; } # at the desktop Ubuntu allows it without a password
set_up_port() { # there is only one "g1", bound to one port. HAD: was there a "g1" before? It is needed only until the robot has answered
  if nmcli con show g1 >/dev/null 2>&1; then
    [[ -n $HAD ]] || { OLD_IF=$(nmcli -g connection.interface-name con show g1); OLD_MAC=$(nmcli -e no -g 802-3-ethernet.mac-address con show g1); HAD=yes; }
    NM con mod g1 connection.interface-name "$1" 802-3-ethernet.mac-address "" connection.autoconnect yes
  else HAD=no; NM con add type ethernet con-name g1 ifname "$1" ipv4.method manual ipv4.addresses 192.168.123.99/24 ipv4.never-default yes ipv6.method link-local; fi && NM con up g1
}
put_back() { # no robot answered in the new port, or somebody clicked Stop: everything as it was. No question here: the window may be closed already
  local a; if [[ $HAD == yes ]]; then a=(con mod g1 connection.interface-name "$OLD_IF" 802-3-ethernet.mac-address "$OLD_MAC"); else a=(con delete g1); fi
  { nmcli "${a[@]}" || sudo -n nmcli "${a[@]}"; [[ $HAD == no ]] || nmcli -w 5 con up g1 || sudo -n nmcli -w 5 con up g1; } >/dev/null 2>&1; HAD=""
}
nmcli con up g1 >/dev/null 2>&1 && echo "nmcli: g1 up"
# The robot's computer takes 1-2 minutes to boot: keep trying for up to 3 minutes.
echo "Waiting for the robot at ${HOST#*@} (up to 3 min; it takes 1-2 min after switching on)..."
for ((i = 1; ; i++)); do
  ping -c 1 -W 2 "${HOST#*@}" >/dev/null 2>&1 && break
  [[ $i == 1 && -z $(robot_port) ]] && ! other_cable >/dev/null && note "cable: the robot's cable is not seen. Is the robot on, and the cable in at both ends?"
  # not in the first seconds: a cable that gives internet needs a moment until that shows. A port that is set up gets its 3 minutes first
  if ((i >= 60)) || { ((i > 3)) && [[ -z $(robot_port) ]]; } && PORT=$(other_cable); then
    WAS=$(robot_port)
    echo "Port $PORT. Yes gives it the fixed address 192.168.123.99 (connection g1). No changes nothing."
    ask "$QUESTION" && YES=1 || YES=0
    ping -c 1 -W 2 "${HOST#*@}" >/dev/null 2>&1 && break # the robot was found while the question was open
    [[ $YES == 1 && $(robot_port) != "$WAS" ]] && { i=0; continue; } # its own port has a cable now: the robot is starting
    ASKED+="$PORT "; QUESTION="There is another cable in this laptop. Does this one go to the robot? Yes keeps its port for the robot."
    [[ $YES == 1 ]] || { HINT=" If you said No to the cable of the robot, say Yes next time."; continue; }
    if ! set_up_port "$PORT"; then
      note "cable: setting up the port $PORT FAILED"
      echo "The network port could not be set up. If a password is asked for, it is that of an administrator of this laptop. By hand: Settings, Network, Wired, IPv4, Manual, address 192.168.123.99, netmask 255.255.255.0, no gateway."; exit 1
    fi
    note "cable: this port is set up for the robot now ($PORT)"; HINT=""; i=0; continue
  fi
  if ((i >= 60)); then echo "No answer from the robot. Check the robot is on and the cable is in at both ends.$HINT Then try again."; exit 1; fi
  sleep 1
done
DEV=$(robot_port); HAD=""
echo "robot answers ping"
echo "Log in to the robot (type its password if asked):"
"${SSH[@]}" -fN "$HOST" || { echo "No connection. The password was not right, or the robot is still starting: wait a minute, then try again."; exit 1; }
note "ssh: OK"
if [[ $COPY == 1 ]]; then
  step "Copy the recordings"
  python3 "$REPO/scripts/collect.py" --socket "$SOCK" --host "$HOST" && note "recordings: copied to $REPO/recordings" || { note "recordings: copy FAILED (they stay on the robot)"; exit 1; }
  exit 0
fi
# A greeter left running (closed terminal, or the service that starts at boot) holds the camera and the microphone.
"${SSH[@]}" "$HOST" 'systemctl --user stop g1-greeter 2>/dev/null; pkill -INT -f "[-]m greeter" && sleep 3; true'
setenv() { # setenv KEY VALUE: replace the line in the robot's settings file
  "${SSH[@]}" "$HOST" "f=~/.config/g1-greeter/greeter.env; mkdir -p ~/.config/g1-greeter; touch \$f; sed -i '/^$1=/d' \$f; echo '$1=$2' >> \$f"
}
# Where the webcam is: as told, else as the robot remembers it, else the chest.
WAS=$("${SSH[@]}" "$HOST" 'sed -n "s/^GREETER_MOUNT=//p" ~/.config/g1-greeter/greeter.env 2>/dev/null | tail -1' | tr -d '\r')
[[ $WAS == head ]] || WAS=chest
PLACE=${PLACE:-$WAS}; MOVED=0; [[ $PLACE != "$WAS" ]] && MOVED=1
[[ $MOVED == 1 ]] && setenv GREETER_VIEW_CHECKED 0 # the robot remembers the move until step 10 has looked, whatever is started first
setenv GREETER_MOUNT "$PLACE" && note "webcam: on the $PLACE$([[ $MOVED == 1 ]] && echo ", moved from the $WAS")"
"${SSH[@]}" "$HOST" 'grep -q "^GREETER_VIEW_CHECKED=0" ~/.config/g1-greeter/greeter.env' && MOVED=1
mkdir -p ~/.config/g1-menu && echo "$PLACE" >~/.config/g1-menu/webcam # the menu's "as last time", also after a start without the menu
if [[ $CAMERAS == 1 ]]; then
  if ! "${SSH[@]}" "$HOST" 'grep -q cameras-only ~/g1-greeter/greeter/cli.py 2>/dev/null'; then
    step "The robot has an older program: installing this one (the robot may need internet)"
    ssh() { command ssh -o ControlMaster=auto -o ControlPath="$SOCK" "$@"; }
    export -f ssh; export SOCK
    bash "$REPO/scripts/deploy.sh" "$HOST" --no-service || echo "The install left to-dos; trying the cameras anyway."
  fi
  step "Both cameras, live (Ctrl-C to stop)"
  echo "The page opens by itself in about 20 seconds: http://${HOST#*@}:8080"
  trap ':' INT
  live_page
  RUN '.venv/bin/python -m greeter --cameras-only --live-view 8080'; rc=$?
  [[ $rc == 0 || $rc == 130 || $rc == 255 ]] || note "cameras: FAILED, the program on the robot ended by itself (code $rc). Is the webcam plugged into the robot?"
  exit 0
fi
if [[ $BEST == 1 ]]; then # the lab pays for OpenRouter: tests use the cheap voice
  "${SSH[@]}" "$HOST" "sed -i -E '/^GREETER_OPENROUTER_(TTS|VOICE)=/d' ~/.config/g1-greeter/greeter.env" && note "voice: the best one, for visitors"
else
  setenv GREETER_OPENROUTER_TTS hexgrad/kokoro-82m; setenv GREETER_OPENROUTER_VOICE bf_emma && note "voice: the cheap one, for tests (--best-voice for visitors)"
fi
online() { "${SSH[@]}" "$HOST" 'curl -sI --max-time 8 https://openrouter.ai | head -1' | grep -q HTTP; }
share_internet() { # the commands page, step 7; it lasts until one of the two machines restarts
  local out; out=$(ip route | awk '/^default/ {print $5; exit}')
  [[ -n $out ]] || { echo "This laptop has no internet itself: join the Wi-Fi first."; return 1; }
  echo "Laptop password (sudo):"
  sudo sysctl -q -w net.ipv4.ip_forward=1 || return 1
  sudo iptables -t nat -C POSTROUTING -s "${HOST#*@}" -o "$out" -j MASQUERADE 2>/dev/null || sudo iptables -t nat -A POSTROUTING -s "${HOST#*@}" -o "$out" -j MASQUERADE
  sudo iptables -I FORWARD -s "${HOST#*@}" -j ACCEPT; sudo iptables -I FORWARD -d "${HOST#*@}" -j ACCEPT
  sudo iptables -I DOCKER-USER -j ACCEPT 2>/dev/null # Docker on this laptop blocks forwarding otherwise
  echo "Robot password (sudo):"
  "${SSH[@]}" -t "$HOST" 'sudo ip route replace default via 192.168.123.99 dev eth0 && sudo resolvectl dns eth0 192.168.50.1 1.1.1.1'
}
NET=OK; WHY="The robot has no internet and cannot talk without it."
until online; do
  ask "$WHY Share this laptop's internet over the cable?" || { NET="NONE. It cannot talk without it"; break; }
  share_internet && NET="OK, through this laptop (until one of the two restarts)"
  WHY="The robot still has no internet. Is this laptop in the Wi-Fi?"
done
note "robot internet: $NET"

if [[ $AGAIN == 0 ]]; then # ---- steps 2 and 3: only the first time in a day
step "2. libportaudio2 on the robot (for the Brio mic; type the robot's sudo password)"
if "${SSH[@]}" "$HOST" 'dpkg -s libportaudio2 >/dev/null 2>&1'; then
  note "libportaudio2: already installed"
elif "${SSH[@]}" -t "$HOST" 'sudo apt install -y libportaudio2'; then
  note "libportaudio2: installed"
else
  note "libportaudio2: INSTALL FAILED"
fi

step "3. Update the code and deploy (--no-service)"
git -C "$REPO" pull --ff-only || echo "git pull failed; deploying the copy you have"
echo "laptop code: $(git -C "$REPO" log --oneline -1)"
# deploy.sh calls plain `ssh`; this makes it reuse the open connection (no new password).
ssh() { command ssh -o ControlMaster=auto -o ControlPath="$SOCK" "$@"; }
export -f ssh; export SOCK
bash "$REPO/scripts/deploy.sh" "$HOST" --no-service; rc=$?
case $rc in
  0) note "deploy: OK" ;;
  4) note "deploy: OK, install left to-dos (normal without a key; see 'still to do' above)" ;;
  *) note "deploy: FAILED with code $rc (scroll up for the error)" ;;
esac
fi # ---- end of steps 2 and 3

LAPTOP_IP=$(ip -4 -o addr show dev "${DEV:-none}" 2>/dev/null | awk '$4 ~ /^192\.168\.123\./ {print $4}' | cut -d/ -f1 | head -1)
LAPTOP_IP=${LAPTOP_IP:-192.168.123.99}
start_laptop_speaker() {
  if ss -ltn 2>/dev/null | grep -q ':5600 '; then
    note "laptop speaker: already running on port 5600"
  else
    python3 "$REPO/scripts/laptop_speaker.py" --bind "$LAPTOP_IP" >>"$LOG" 2>&1 & # only for the robot, not for the Wi-Fi. Its messages must not land in the middle of a question
    SPEAKER_PID=$!
    sleep 1
    kill -0 "$SPEAKER_PID" 2>/dev/null && note "laptop speaker: started (stops when this script ends)" || note "laptop speaker: FAILED to start"
  fi
  setenv GREETER_SPEAKER_DEVICE "tcp:$LAPTOP_IP:5600" && note "speaker: this laptop (GREETER_SPEAKER_DEVICE=tcp:$LAPTOP_IP:5600)"
  echo "Turn this laptop's volume up and keep it next to the robot."
}

SPEAKER_KIND=laptop
if [[ $AGAIN == 1 ]]; then # ---- the settings of the first run stay; only this laptop's part is started again
  step "4. Speaker as before"
  if "${SSH[@]}" "$HOST" 'grep -q "^GREETER_SPEAKER_DEVICE=tcp:" ~/.config/g1-greeter/greeter.env 2>/dev/null'; then start_laptop_speaker; else SPEAKER_KIND=usb; fi
else
step "4. Speaker: USB speaker on the robot, or this laptop"
DEVICES=$(RUN '.venv/bin/python -m sounddevice' | tr -d '\r')
printf '%s\n' "$DEVICES"
# a real sound card (hw:N,M) with at least one output that is not the Brio or the Jetson's own
# audio (HDA/tegra/APE). ALSA plugins such as 'spdif (2 in, 0 out)' have no hw: and are skipped.
USB_OUT=$(printf '%s\n' "$DEVICES" | grep -E '\(hw:[0-9]+,[0-9]+\), ALSA \([0-9]+ in, [1-9][0-9]* out\)' \
  | grep -viE 'brio|tegra|hda|ape|hdmi' | head -1 | sed -E 's/^[ *>]*[0-9]+ //; s/, ALSA.*//; s/ \(hw:.*//; s/: -$//')
if [[ -n $USB_OUT ]] && ask "Found a USB speaker on the robot: '$USB_OUT'. Use it?"; then
  setenv GREETER_SPEAKER_DEVICE "$USB_OUT" && note "speaker: USB on the robot (GREETER_SPEAKER_DEVICE=$USB_OUT)"
  SPEAKER_KIND=usb
else
  [[ -z $USB_OUT ]] && echo "No USB speaker found on the robot (plugged in? it needs a USB audio interface, not Bluetooth)."
  start_laptop_speaker
fi

step "5. Robot settings (Brio mic, voice)"
if printf '%s\n' "$DEVICES" | grep -qi brio; then
  setenv GREETER_MIC_DEVICE BRIO && note "mic: Brio (GREETER_MIC_DEVICE=BRIO)"
else
  note "mic: NO BRIO listed (is the Brio plugged into the robot? is libportaudio2 installed?)"
fi
setenv GREETER_LIVE_VIEW 8080 && note "live view: open http://${HOST#*@}:8080 in Firefox while the greeter runs"
echo ">>> While any test below runs, watch what the robot sees and does: Firefox -> http://${HOST#*@}:8080"
show_settings() { "${SSH[@]}" "$HOST" 'echo "settings file now:"; grep -v -i "key" ~/.config/g1-greeter/greeter.env'; }
show_settings

step "6. Self-test (no key): --check --check-sound --scripted"
selftest() {
  CHECK=$(RUN '.venv/bin/python -m greeter --check --check-sound --scripted' | tee /dev/stderr)
  while read -r l; do note "check: $l"; done < <(printf '%s\n' "$CHECK" | tr -d '\r' | grep -E '^(PASS|FAIL|WARN|SKIP|INFO) ')
  if printf '%s' "$CHECK" | grep -q 'FAIL  speaker' && [[ $SPEAKER_KIND == laptop && ${FIREWALL:-} != opened ]]; then
    echo "The robot can't reach this laptop's speaker: sudo ufw allow from 192.168.123.0/24 to any port 5600"
    if command -v ufw >/dev/null && ask "The robot cannot reach the loudspeaker of this laptop, probably because of the firewall. Open it for the robot (password of this laptop) and test again?"; then
      FIREWALL=opened
      sudo ufw allow from 192.168.123.0/24 to any port 5600 && note "firewall: open for the robot's voice"
      selftest
    fi
  fi
}
selftest
if ask "Did you hear 'Hello! Lovely to meet you' from the $SPEAKER_KIND speaker?"; then
  note "check-sound: HEARD ($SPEAKER_KIND)"
elif [[ $SPEAKER_KIND == usb ]] && ask "Not heard on the USB speaker. Switch to this laptop's speakers and test again?"; then
  note "check-sound: USB speaker SILENT ($USB_OUT)"
  SPEAKER_KIND=laptop; start_laptop_speaker; selftest
  ask "Heard it from this laptop now?" && note "check-sound: HEARD (laptop)" || note "check-sound: not heard (laptop)"
elif [[ $SPEAKER_KIND == laptop ]] && ask "Not heard. Turn up the volume of this laptop. Test again?"; then
  selftest
  ask "Heard it now?" && note "check-sound: HEARD (laptop)" || note "check-sound: not heard (laptop)"
else
  note "check-sound: not heard ($SPEAKER_KIND)"
fi
if [[ $POINT == 0 ]]; then
  read -r -p "Loudness at 1 m in front of the robot, if you have a phone sound meter app (dB, Enter to skip): " DB </dev/tty
  [[ -n $DB ]] && note "speaker loudness at 1 m: $DB dB ($SPEAKER_KIND)"
fi
fi # ---- end of steps 4 to 6

grep_since() { # grep_since START_LINE PATTERN: matches in this session's log after a line number
  tail -n +"$1" "$LOG" | tr -d '\r' | grep -E "$2"
}

calibrate() { RUN '.venv/bin/python -m greeter.robot.calibrate --stand-at 1 2 3' && note "calibration: done" || note "calibration: FAILED"; }
look() { # AT = how far away it thinks the nearest person is, in metres (median of 6 s; empty: it sees nobody). VIEW = does the camera look at the right height
  now "Stand 1.5 m (two big steps) in front of the robot and look at it"
  sleep 4
  local near; near=$(RUN '.venv/bin/python -m greeter.robot.calibrate --seconds 7' | tee /dev/stderr | tr -d '\r' | awk '/ fps /{n=1; next} n && /dist/{n=0; print}')
  AT=$(awk '{for (i = 1; i < NF; i++) if ($i == "dist" && $(i+1) ~ /^[0-9.]+$/) print $(i+1)}' <<<"$near" | sort -n | awk '{a[NR] = $1} END {if (NR) print a[int((NR + 1) / 2)]}')
  VIEW=$(awk '{for (i = 1; i < NF; i++) if ($i == "view") print $(i+1)}' <<<"$near" | sort | uniq -c | sort -rn | awk 'NR == 1 {print $2}')
}
# Before the trials of the long session: they need the right distances.
if [[ $AGAIN == 0 || $MOVED == 1 ]]; then
  step "10. Does it judge distance correctly? (10 seconds)"
  echo "The light turns green only for somebody within 1.8 m, so a moved camera makes it miss people."
  read -r -p "Press Enter, then stand 1.5 m (two big steps) in front of the robot and look at it, nobody else in view, for about 20 seconds: " _ </dev/tty
  look
  while [[ $VIEW == tilt-* || $VIEW == no-face ]]; do
    case $VIEW in
      tilt-up) W="it looks too low: tilt the webcam UP a little" ;;
      tilt-down) W="it looks too high: tilt the webcam DOWN a little" ;;
      *) W="it cannot see your face: tilt the webcam until your face is in the picture, and look at it" ;;
    esac
    note "view from the $PLACE: $W"
    read -r -p "Tilt the webcam, then stand at 1.5 m again. Enter = look again, s = leave it like this: " a </dev/tty; [[ $a == [sSnN]* ]] && break
    look
  done
  [[ $VIEW == good ]] && note "view from the $PLACE: good"
  if [[ -n $AT ]] && awk -v d="$AT" 'BEGIN {exit !(d >= 1.2 && d <= 1.8)}'; then
    note "distance: 1.5 m seen as $AT m (good)"
  else
    note "distance: 1.5 m seen as ${AT:-nobody}${AT:+ m}: not good"
    ask "Measure it again now? One person stands on 1, 2 and 3 m in turn (1 minute)" && calibrate || note "calibration: skipped"
  fi
  [[ -n $VIEW ]] && setenv GREETER_VIEW_CHECKED 1 # nobody seen: it stays open
fi

if [[ $POINT == 0 ]]; then # ---- steps 7 to 9: --point leaves them out
step "7. Walking version on the gantry: remote buttons and walk detection (--roam)"
echo "The robot must hang on the gantry. L2 + B on the remote at any time to damp it."
echo "When it runs: press SELECT + UP, SELECT + DOWN, SELECT + LEFT, SELECT + LEFT, a few seconds apart, and watch that the robot itself does nothing."
echo "Then push a stick briefly, or let it step in place, and stand still for 5 seconds. Then Ctrl-C (on the page: End this step)."
if ask "Is the robot on the gantry? Run the walking test now (about 3 minutes)?"; then
  now "SELECT + UP, DOWN, LEFT, LEFT. Then push a stick. Then 5 seconds still"
  START=$(wc -l <"$LOG")
  RUN '.venv/bin/python -m greeter --scripted --roam'
  for a in invite end pause; do
    grep_since "$START" "remote: .*$a" >/dev/null && note "remote $a: seen by the greeter" || note "remote $a: NOT seen (check GREETER_REMOTE_* chords)"
  done
  grep_since "$START" "robot is walking" >/dev/null && note "walk detection: walking seen" || note "walk detection: walking NOT seen"
  grep_since "$START" "standing again" >/dev/null && note "walk detection: standing again seen" || note "walk detection: standing again NOT seen"
  grep_since "$START" "walk detection off|remote buttons off" | while read -r l; do note "roam: $l"; done
  ask "Did any SELECT chord make the robot itself do anything (move, change mode, beep)?" \
    && note "SELECT chords: CONFLICT with the robot (tell Claude which one)" || note "SELECT chords: no effect on the robot (good)"
else
  note "walking version: skipped"
fi

step "8. Standing visitors (chair moved away, Ctrl-C when done)"
if ask "Run the live test now? Walk up from 3 m standing and facing; then walk past side-on; then start a chat and walk away"; then
  now "Walk up from 3 m and face it. Then walk past it. Then chat and walk away"
  RUN '.venv/bin/python -m greeter --scripted'
  ask "Standing and facing at about 1.5-2 m: did it invite you?" && note "standing visitor: INVITED" || note "standing visitor: NOT invited (tilt the Brio up a little, check a snapshot, run again)"
  ask "Walking past side-on: did it leave you alone?" && note "walk past: no invitation (good)" || note "walk past: INVITED (should not)"
  ask "Walking away mid-chat: did it say goodbye soon?" && note "walk away: goodbye" || note "walk away: NO goodbye"
  ask "Did it ever answer someone before inviting anyone?" && note "early reply: YES (should not happen since 2 Dec fix)" || note "early reply: none (good)"
else
  note "standing test: skipped"
fi

step "9. Detection trials for the paper (A1): about 15 minutes, 2 people"
echo "One person walks, one runs this laptop. Floor tape: marks at 1, 2, 3 m in front of the robot."
echo "For each trial: click when the walker starts and when it is over, then say whether it invited the walker."
echo "(It also records a demo video. Results: ~/g1-session-logs/trials-*.csv)"
if ask "Run the trials now?"; then
  read -r -p "Trials per type (Enter = 5): " N </dev/tty; N=${N:-5}
  T=$(date +%Y%m%d-%H%M)
  CSV="$LOGDIR/trials-$T.csv"
  echo "trial,type,walker,robot_start,robot_end,invited,note" >"$CSV"
  read -r -p "Walker's initials (for the CSV only): " WHO </dev/tty
  rnow() { "${SSH[@]}" "$HOST" 'date +%s.%N'; }
  "${SSH[@]}" "$HOST" "mkdir -p ~/demos; cd ~/g1-greeter && nohup .venv/bin/python -m greeter --scripted --demo-video ~/demos/a1-$T.mp4 >~/demos/a1-$T.log 2>&1 &"
  sleep 8
  TYPES=("approach: from 3 m walk straight to the 1.5 m mark facing the robot, stop" \
         "pass: walk across side-on at 2 m without looking" \
         "look: stop at the 3 m mark, face the robot 5 s, then leave" \
         "back: stand at 1.5 m with your back to the robot for 5 s" \
         "pair: two people walk up together to 1.5 m facing")
  k=0
  for type in "${TYPES[@]}"; do
    short=${type%%:*}
    if [[ $short == pair ]] && ! ask "Do the 'pair' trials (needs a second walker)?"; then continue; fi
    for i in $(seq 1 "$N"); do
      k=$((k + 1))
      echo; echo "Trial $k ($short $i/$N): ${type#*: }"
      echo "Wait until the robot's light is white (idle), walker out of view."
      read -r -p "Enter = walker STARTS " _ </dev/tty; t0=$(rnow)
      read -r -p "Enter = trial OVER " _ </dev/tty; t1=$(rnow)
      read -r -p "Did it invite you? [y/n] " ans rest </dev/tty
      inv=0; [[ $ans == [yY]* ]] && inv=1
      echo "$k,$short,$WHO,$t0,$t1,$inv,\"${rest//\"/}\"" >>"$CSV"
      echo "Leave its view and wait about 10 s (cooldown) before the next trial."
    done
  done
  "${SSH[@]}" "$HOST" "pkill -INT -f 'greeter --scripted --demo-video' ; sleep 4"
  scp -q -o ControlPath="$SOCK" "$HOST:demos/a1-$T*" "$LOGDIR/" && note "A1: video and log copied to $LOGDIR/a1-$T*" || note "A1: copy FAILED (files stay on the robot in ~/demos)"
  "${SSH[@]}" "$HOST" "cd ~/g1-greeter && ls -t recordings | head -1" | tr -d '\r' | while read -r d; do
    [[ -n $d ]] && scp -q -r -o ControlPath="$SOCK" "$HOST:g1-greeter/recordings/$d" "$LOGDIR/a1-$T-recordings" && note "A1: recordings copied ($d)"
  done
  for short in approach pass look back pair; do
    awk -F, -v t="$short" 'NR>1 && $2==t {n++; s+=$6} END {if (n) printf "A1 %s: invited %d of %d\n", t, s, n}' "$CSV" | while read -r l; do note "$l"; done
  done
  note "A1: trials in $CSV"
else
  note "A1 trials: skipped"
fi
fi # ---- end of steps 7 to 9

if [[ $AGAIN == 0 ]]; then
step "11. Live AI chat (only if an OpenRouter key is stored on the robot)"
if "${SSH[@]}" "$HOST" 'grep -q "^OPENROUTER_API_KEY=." ~/.config/g1-greeter/greeter.env 2>/dev/null'; then
  setenv GREETER_BACKEND openrouter && note "backend: openrouter"
  CHECK=$(RUN '.venv/bin/python -m greeter --check' | tee /dev/stderr)
  printf '%s\n' "$CHECK" | tr -d '\r' | grep -E '^(PASS|FAIL) +(backend|internet|keys?)' | while read -r l; do note "live check: $l"; done
  if [[ $POINT == 1 ]]; then : # step 13 does this
  elif ask "Talk to it now (walk up, chat, ask a fees question, say goodbye; Ctrl-C when done)?"; then
    RUN '.venv/bin/python -m greeter'
    read -r -p "Roughly how many seconds from the end of your sentence to its reply? " LAT </dev/tty
    [[ -n $LAT ]] && note "live reply delay (felt): ${LAT}s"
    ask "Did it pass the fees question to the team instead of guessing?" && note "fees question: handed over (good)" || note "fees question: GUESSED (fix the prompt)"
    ask "Did the opener mention something you were wearing?" && note "opener: named clothing" || note "opener: generic or none"
  else
    note "live chat: skipped"
  fi
else
  note "live AI: no OPENROUTER_API_KEY on the robot (store it with: scripts/set-api-key.sh $HOST OPENROUTER_API_KEY)"
fi
fi

if [[ $POINT == 0 ]]; then
step "12. Demo video from the robot's point of view (Ctrl-C to stop)"
if ask "Record a demo now (one or two visits, then Ctrl-C)?"; then
  NAME="demo-$(date +%Y%m%d-%H%M)"
  MODE="--scripted"
  if "${SSH[@]}" "$HOST" 'grep -q "^OPENROUTER_API_KEY=." ~/.config/g1-greeter/greeter.env 2>/dev/null' \
     && ask "Use the real AI for the demo (OpenRouter, Qwen3.8 Omni Flash + the chosen voice)?"; then
    MODE="--backend openrouter --openrouter-model qwen/qwen3.8-omni-flash"
    note "demo: live AI"
  fi
  RUN "mkdir -p ~/demos && .venv/bin/python -m greeter $MODE --demo-video ~/demos/$NAME.mp4"
  if scp -q -o ControlPath="$SOCK" "$HOST:demos/$NAME*" "$LOGDIR/"; then
    note "demo: copied to $LOGDIR/$NAME*"
    V=$(ls "$LOGDIR/$NAME".mp4 "$LOGDIR/$NAME".avi 2>/dev/null | head -1)
    if [[ -f $LOGDIR/$NAME-final.mp4 ]]; then
      note "demo: $LOGDIR/$NAME-final.mp4 (video with sound, made on the robot)"
    elif [[ -n $V ]] && command -v ffmpeg >/dev/null; then
      ffmpeg -v error -y -i "$V" -i "$LOGDIR/$NAME-robot.wav" -i "$LOGDIR/$NAME-mic.wav" \
        -filter_complex "[2:a]volume=0.7[m];[1:a][m]amix=inputs=2:duration=longest,volume=2[a]" \
        -map 0:v -map "[a]" -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest "$LOGDIR/$NAME-final.mp4" \
        && note "demo: $LOGDIR/$NAME-final.mp4 (video with sound)" || note "demo: ffmpeg FAILED; the parts are in $LOGDIR"
    else
      note "demo: no ffmpeg on this laptop. Run 'sudo apt install -y ffmpeg', then ask Claude for the join command"
    fi
  else
    note "demo: copy FAILED (the files stay on the robot in ~/demos)"
  fi
else
  note "demo: skipped"
fi
fi

step "13. Information point: you only talk to it (Ctrl-C when done)"
if ! "${SSH[@]}" "$HOST" 'grep -q "^OPENROUTER_API_KEY=." ~/.config/g1-greeter/greeter.env 2>/dev/null'; then
  note "information point: no OPENROUTER_API_KEY on the robot (store it with: scripts/set-api-key.sh $HOST OPENROUTER_API_KEY)"
elif ask "Start the information point now?"; then
  echo "Things to say (docs/ROBOT-DAY.md); nothing to write down:"
  sed -n '/^| Do this/,/^$/p' "$REPO/docs/ROBOT-DAY.md" | awk -F'|' 'NR > 2 && NF > 3 {print "  " $2 " ->" $3}'
  echo "Light: green = your turn, amber = thinking, blue = speaking. If it never changes colour: Unitree app > Device > Data > Audio >"
  echo "Voice assistant > wake-up mode. Emergency: L2 + B. Stop: Ctrl-C here, once."
  RUN '.venv/bin/python -m greeter.clips --render-openrouter' && note "ready-made sentences: OK" || note "ready-made sentences: FAILED (it still talks, a little slower)"
  RUN '.venv/bin/python -m greeter.today' && note "today's programme: read" || note "today's programme: has a problem, see above"
  trap ':' INT # a second Ctrl-C must not stop the copying at the end
  python3 "$REPO/scripts/collect.py" --socket "$SOCK" --host "$HOST" --watch 60 & COLLECT_PID=$!
  setenv GREETER_LIVE_VIEW 8080
  setenv GREETER_RECORD_VIDEO "$VIDEO"; [[ $VIDEO == 1 ]] && note "video of every visit: ON (people must know)"
  live_page
  echo ">>> open: it talks now"
  RUN '.venv/bin/python -m greeter --backend openrouter --point'; rc=$?
  if [[ $rc != 0 && $rc != 130 ]]; then
    sleep 1; WHY="the program on the robot ended by itself (code $rc). Start it again" # the log is written by another program
    tail -n 30 "$LOG" | grep -qE 'Error: (no USB camera|cannot open camera|camera .* no frame)' && WHY="the robot cannot use the webcam. Check its cable behind the neck of the robot, then try again"
    note "information point: FAILED, $WHY"
  fi
  trap '' INT # a second Ctrl-C ends nothing of what follows: settings, copying, the page, the one file for Claude (no RUN: its terminal would pass Ctrl-C on)
  "${SSH[@]}" "$HOST" 'cd ~/g1-greeter && .venv/bin/python -m greeter.learn --offline' && note "settings looked at: OK" || note "settings looked at: FAILED (nothing changed)"
  kill "$COLLECT_PID" 2>/dev/null; wait "$COLLECT_PID" 2>/dev/null; COLLECT_PID=""
  (trap '' INT; exec python3 "$REPO/scripts/collect.py" --socket "$SOCK" --host "$HOST") && note "recordings: copied to $REPO/recordings" || note "recordings: copy FAILED (they stay on the robot)"
  PAGE=$(ls -t "$REPO"/recordings/*/DAY.md 2>/dev/null | head -1)
  [[ -n $PAGE ]] && { sed -n '1,30p' "$PAGE"; note "the day's page: $PAGE (voices and words of visitors: never into git)"; }
else
  note "information point: skipped"
fi

step "SUMMARY"
"${SSH[@]}" "$HOST" 'echo "settings file now:"; grep -v -i "key" ~/.config/g1-greeter/greeter.env'
printf '%s\n' "${SUMMARY[@]}"
echo
echo "Done. Before you leave: chat_go off in the Unitree app (Device > Service Status). Let the robot sit or hang on the gantry, and hold it. Then L2 + B on the remote: it goes soft and can fall. Switch it off and charge it."
if [[ -n ${PAGE:-} ]]; then # one file to carry to the computer where Claude runs
  PACK="$LOGDIR/for-claude-$(date +%Y%m%d-%H%M).tgz"; sleep 1
  tar -czf "$PACK" -C "$(dirname "$LOG")" "$(basename "$LOG")" -C "$REPO/recordings" "$(basename "$(dirname "$PAGE")")" MISTAKES.md 2>/dev/null
  python3 "$REPO/scripts/logs.py" push || echo "They stay on this laptop and go with the next session; meanwhile use the file below."
  [[ -s $PACK ]] && echo "For Claude, one file: $PACK ($(du -h "$PACK" | cut -f1)). It holds voices: USB stick or scp, never GitHub."
else
  echo "Send Claude: $LOG and any $LOGDIR/trials-*.csv"
fi
