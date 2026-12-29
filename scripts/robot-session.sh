#!/usr/bin/env bash
# One in-person robot session, run from the lab Ubuntu laptop (adaptive@...), not on the robot:
#
#   cd ~/Unitree && git pull && bash scripts/robot-session.sh [unitree@192.168.123.164]
#
# Session 5 setup: Brio on the chest bracket (camera and mic); the robot's voice through a USB
# speaker plugged into the robot, or else this laptop's speakers (the robot's own is faulty).
# In order: network, deploy, speaker, robot settings, self-test, then on request: remote buttons
# and walk detection (--roam, on the gantry), standing-visitor test, recorded detection trials
# for the paper (A1), calibration, a live AI chat if a key is stored, a demo video. It never
# moves the robot and never asks for an API key. It asks you (y/n) what you saw and heard.
# Everything is saved to ~/g1-session-logs/: send session-<time>.log (and trials-*.csv) to Claude.
#
# Before running: robot charged, on the gantry, remote in hand (damping: L2 + B), cable plugged in,
# USB speaker (if any) plugged into the robot, laptop next to the robot with its volume up.
set -uo pipefail

HOST=${1:-unitree@192.168.123.164}
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGDIR=~/g1-session-logs
mkdir -p "$LOGDIR"
LOG="$LOGDIR/session-$(date +%Y%m%d-%H%M).log"
exec > >(tee -a "$LOG") 2>&1

# One SSH connection reused by every step, so the robot password is typed at most once.
SOCK="/tmp/g1-ssh-$$"
SSH=(ssh -o ControlMaster=auto -o ControlPath="$SOCK" -o ControlPersist=30m -o ConnectTimeout=8)
SPEAKER_PID=""
trap '[[ -n $SPEAKER_PID ]] && kill "$SPEAKER_PID" 2>/dev/null; "${SSH[@]}" -O exit "$HOST" >/dev/null 2>&1' EXIT
RUN() { "${SSH[@]}" -t "$HOST" "cd ~/g1-greeter && $*"; }

declare -a SUMMARY
note() { SUMMARY+=("$1"); echo ">>> $1"; }
step() { echo; echo "================ $* ================"; }
ask() { # ask "question" -> 0 for yes
  local a; read -r -p "$1 [y/n] " a </dev/tty; [[ $a == [yY]* ]]
}

echo "G1 robot session $(date)  laptop: $(whoami)@$(hostname)  robot: $HOST"
echo "Log: $LOG"

step "1. Network"
nmcli con up g1 >/dev/null 2>&1 && echo "nmcli: g1 up" || echo "nmcli: could not bring up 'g1' (fine if the cable link is already up)"
# 'g1 up' only means the laptop side is configured. Warn if its port has no cable while another does.
DEV=$(nmcli -g GENERAL.DEVICES con show g1 2>/dev/null | head -1)
if [[ -n $DEV && $(cat /sys/class/net/$DEV/carrier 2>/dev/null) != 1 ]]; then
  echo "WARNING: 'g1' is on $DEV, which has no cable. Ports with a cable:"
  for c in /sys/class/net/en*/carrier; do [[ $(cat "$c" 2>/dev/null) == 1 ]] && echo "  $(basename "$(dirname "$c")")"; done
  echo "  Move the cable, or: sudo nmcli con mod g1 connection.interface-name <port> && nmcli con up g1"
fi
# The robot's computer takes 1-2 minutes to boot: keep trying for up to 3 minutes.
echo "Waiting for the robot at ${HOST#*@} (up to 3 min; it takes 1-2 min after switching on)..."
for i in $(seq 1 60); do
  ping -c 1 -W 2 "${HOST#*@}" >/dev/null && break
  if [[ $i == 60 ]]; then
    echo "Robot not reachable on ${HOST#*@}. Check the robot is on, the cable at both ends, and the warning above; then run again."; exit 1
  fi
  sleep 1
done
echo "robot answers ping"
echo "Log in to the robot (type its password if asked):"
"${SSH[@]}" -fN "$HOST" || { echo "ssh failed"; exit 1; }
note "ssh: OK"
if "${SSH[@]}" "$HOST" 'curl -sI --max-time 8 https://google.com | head -1' | grep -q HTTP; then
  note "robot internet: OK"
else
  note "robot internet: NONE (see commands page step 7); apt install will fail"
fi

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

LAPTOP_IP=$(ip -4 -o addr show dev "${DEV:-none}" 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)
LAPTOP_IP=${LAPTOP_IP:-192.168.123.99}
setenv() { # setenv KEY VALUE: replace the line in the robot's settings file
  "${SSH[@]}" "$HOST" "f=~/.config/g1-greeter/greeter.env; mkdir -p ~/.config/g1-greeter; touch \$f; sed -i '/^$1=/d' \$f; echo '$1=$2' >> \$f"
}
start_laptop_speaker() {
  if ss -ltn 2>/dev/null | grep -q ':5600 '; then
    note "laptop speaker: already running on port 5600"
  else
    python3 "$REPO/scripts/laptop_speaker.py" &
    SPEAKER_PID=$!
    sleep 1
    kill -0 "$SPEAKER_PID" 2>/dev/null && note "laptop speaker: started (stops when this script ends)" || note "laptop speaker: FAILED to start"
  fi
  setenv GREETER_SPEAKER_DEVICE "tcp:$LAPTOP_IP:5600" && note "speaker: this laptop (GREETER_SPEAKER_DEVICE=tcp:$LAPTOP_IP:5600)"
  echo "Turn this laptop's volume up and keep it next to the robot."
}

step "4. Speaker: USB speaker on the robot, or this laptop"
DEVICES=$(RUN '.venv/bin/python -m sounddevice' | tr -d '\r')
printf '%s\n' "$DEVICES"
# a real sound card (hw:N,M) with at least one output that is not the Brio or the Jetson's own
# audio (HDA/tegra/APE). ALSA plugins such as 'spdif (2 in, 0 out)' have no hw: and are skipped.
USB_OUT=$(printf '%s\n' "$DEVICES" | grep -E '\(hw:[0-9]+,[0-9]+\), ALSA \([0-9]+ in, [1-9][0-9]* out\)' \
  | grep -viE 'brio|tegra|hda|ape|hdmi' | head -1 | sed -E 's/^[ *>]*[0-9]+ //; s/, ALSA.*//; s/ \(hw:.*//; s/: -$//')
SPEAKER_KIND=laptop
if [[ -n $USB_OUT ]] && ask "Found a USB speaker on the robot: '$USB_OUT'. Use it?"; then
  setenv GREETER_SPEAKER_DEVICE "$USB_OUT" && note "speaker: USB on the robot (GREETER_SPEAKER_DEVICE=$USB_OUT)"
  SPEAKER_KIND=usb
else
  [[ -z $USB_OUT ]] && echo "No USB speaker found on the robot (plugged in? it needs a USB audio interface, not Bluetooth)."
  start_laptop_speaker
fi

step "5. Robot settings (Brio mic, chest camera)"
if printf '%s\n' "$DEVICES" | grep -qi brio; then
  setenv GREETER_MIC_DEVICE BRIO && note "mic: Brio (GREETER_MIC_DEVICE=BRIO)"
else
  note "mic: NO BRIO listed (is the Brio plugged into the robot? is libportaudio2 installed?)"
fi
setenv GREETER_MOUNT chest && note "camera: chest bracket (GREETER_MOUNT=chest)"
setenv GREETER_LIVE_VIEW 8080 && note "live view: open http://${HOST#*@}:8080 in Firefox while the greeter runs"
echo ">>> While any test below runs, watch what the robot sees and does: Firefox -> http://${HOST#*@}:8080"
show_settings() { "${SSH[@]}" "$HOST" 'echo "settings file now:"; grep -v -i "key" ~/.config/g1-greeter/greeter.env'; }
show_settings

step "6. Self-test (no key): --check --check-sound --scripted"
selftest() {
  CHECK=$(RUN '.venv/bin/python -m greeter --check --check-sound --scripted' | tee /dev/stderr)
  while read -r l; do note "check: $l"; done < <(printf '%s\n' "$CHECK" | tr -d '\r' | grep -E '^(PASS|FAIL|WARN|SKIP|INFO) ')
  if printf '%s' "$CHECK" | grep -q 'FAIL  speaker' && [[ $SPEAKER_KIND == laptop ]]; then
    echo "The robot can't reach this laptop's speaker. Open the firewall: sudo ufw allow from 192.168.123.0/24 to any port 5600"
  fi
}
selftest
if ask "Did you hear 'Hello! Lovely to meet you' from the $SPEAKER_KIND speaker?"; then
  note "check-sound: HEARD ($SPEAKER_KIND)"
elif [[ $SPEAKER_KIND == usb ]] && ask "Not heard on the USB speaker. Switch to this laptop's speakers and test again?"; then
  note "check-sound: USB speaker SILENT ($USB_OUT)"
  SPEAKER_KIND=laptop; start_laptop_speaker; selftest
  ask "Heard it from this laptop now?" && note "check-sound: HEARD (laptop)" || note "check-sound: not heard (laptop)"
else
  note "check-sound: not heard ($SPEAKER_KIND)"
fi
read -r -p "Loudness at 1 m in front of the robot, if you have a phone sound meter app (dB, Enter to skip): " DB </dev/tty
[[ -n $DB ]] && note "speaker loudness at 1 m: $DB dB ($SPEAKER_KIND)"

grep_since() { # grep_since START_LINE PATTERN: matches in this session's log after a line number
  tail -n +"$1" "$LOG" | tr -d '\r' | grep -E "$2"
}

step "7. Walking version on the gantry: remote buttons and walk detection (--roam)"
echo "Robot ON THE GANTRY. This checks that the SELECT chords do nothing to the robot itself and"
echo "that the greeter sees them, then that stepping is detected. L2 + B at any time to damp."
if ask "Run it now (about 3 minutes)?"; then
  echo "When it is running: 1) press SELECT+UP, SELECT+DOWN, SELECT+LEFT, SELECT+LEFT, a few seconds apart,"
  echo "watching the robot; 2) push a stick briefly (in standing mode, or let it step in place on the"
  echo "gantry if that is how you normally test walking); 3) stand still 5 s. Then Ctrl-C."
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
echo "The greeter runs in the background and records a demo video; for each trial you press Enter"
echo "at the start and at the end and say whether it invited. Results: ~/g1-session-logs/trials-*.csv"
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
      read -r -p "Did it invite (y/n)? Optional note after a space: " ans rest </dev/tty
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

step "10. Distance calibration (Brio in its final place, ONE person in view)"
if ask "Calibrate now (one person stands on the 1, 2, 3 m floor marks in turn)?"; then
  RUN '.venv/bin/python -m greeter.robot.calibrate --stand-at 1 2 3' && note "calibration: done" || note "calibration: FAILED"
else
  note "calibration: skipped"
fi

step "11. Live AI chat (only if an OpenRouter key is stored on the robot)"
if "${SSH[@]}" "$HOST" 'grep -q "^OPENROUTER_API_KEY=." ~/.config/g1-greeter/greeter.env 2>/dev/null'; then
  setenv GREETER_BACKEND openrouter && note "backend: openrouter"
  CHECK=$(RUN '.venv/bin/python -m greeter --check' | tee /dev/stderr)
  printf '%s\n' "$CHECK" | tr -d '\r' | grep -E '^(PASS|FAIL) +(backend|internet|keys?)' | while read -r l; do note "live check: $l"; done
  if ask "Talk to it now (walk up, chat, ask a fees question, say goodbye; Ctrl-C when done)?"; then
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

step "12. Demo video from the robot's point of view (Ctrl-C to stop)"
if ask "Record a demo now (one or two visits, then Ctrl-C)?"; then
  NAME="demo-$(date +%Y%m%d-%H%M)"
  MODE="--scripted"
  if "${SSH[@]}" "$HOST" 'grep -q "^OPENROUTER_API_KEY=." ~/.config/g1-greeter/greeter.env 2>/dev/null' \
     && ask "Use the real AI for the demo (OpenRouter, cheapest models: Qwen3.8 Omni Flash + Kokoro)?"; then
    MODE="--backend openrouter --openrouter-model qwen/qwen3.8-omni-flash --openrouter-tts hexgrad/kokoro-82m"
    note "demo: live AI (cheapest models)"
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

step "SUMMARY"
show_settings
printf '%s\n' "${SUMMARY[@]}"
echo
echo "Done. Before leaving: chat_go off in the app, L2 + B on the remote, switch the robot off and charge it."
echo "Send Claude: $LOG and any $LOGDIR/trials-*.csv"
