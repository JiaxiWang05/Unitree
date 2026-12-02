#!/usr/bin/env bash
# One in-person robot session, run from the lab Ubuntu laptop (adaptive@...), not on the robot:
#
#   cd ~/Unitree && git pull && bash scripts/robot-session.sh [unitree@192.168.123.164]
#
# The rehearsal setup since 2 Dec: Brio on the chest bracket (camera and mic), the robot's voice
# through this laptop's speakers (the robot's own speaker is faulty). In order: network, deploy,
# laptop speaker (started here, no second terminal), robot settings, self-test, then on request a
# standing-visitor test, calibration, a demo video from the robot's point of view (copied back
# here and joined with its sound) and a re-test of the robot's own speaker. It never moves the
# robot and never asks for an API key. It asks you (y/n) what you saw and heard. Everything is
# saved to ~/g1-session-logs/session-<time>.log: send that file to Claude afterwards.
#
# Before running: robot charged, on the gantry, remote in hand (damping: L2 + B), cable plugged in,
# laptop next to the robot with its volume up.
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

step "4. Laptop speaker (the robot's own speaker is faulty)"
LAPTOP_IP=$(ip -4 -o addr show dev "${DEV:-none}" 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)
LAPTOP_IP=${LAPTOP_IP:-192.168.123.99}
if ss -ltn 2>/dev/null | grep -q ':5600 '; then
  note "laptop speaker: already running on port 5600"
else
  python3 "$REPO/scripts/laptop_speaker.py" &
  SPEAKER_PID=$!
  sleep 1
  kill -0 "$SPEAKER_PID" 2>/dev/null && note "laptop speaker: started (stops when this script ends)" || note "laptop speaker: FAILED to start"
fi
echo "Turn this laptop's volume up and keep it next to the robot."

step "5. Robot settings (Brio mic, laptop speaker, chest camera)"
setenv() { # setenv KEY VALUE: replace the line in the robot's settings file
  "${SSH[@]}" "$HOST" "f=~/.config/g1-greeter/greeter.env; mkdir -p ~/.config/g1-greeter; touch \$f; sed -i '/^$1=/d' \$f; echo '$1=$2' >> \$f"
}
if RUN '.venv/bin/python -m sounddevice' | tee /dev/stderr | grep -qi brio; then
  setenv GREETER_MIC_DEVICE BRIO && note "mic: Brio (GREETER_MIC_DEVICE=BRIO)"
else
  note "mic: NO BRIO listed (is the Brio plugged into the robot? is libportaudio2 installed?)"
fi
setenv GREETER_SPEAKER_DEVICE "tcp:$LAPTOP_IP:5600" && note "speaker: this laptop (GREETER_SPEAKER_DEVICE=tcp:$LAPTOP_IP:5600)"
setenv GREETER_MOUNT chest && note "camera: chest bracket (GREETER_MOUNT=chest)"
"${SSH[@]}" "$HOST" 'echo "settings file now:"; grep -v -i "key" ~/.config/g1-greeter/greeter.env'

step "6. Self-test (no key): --check --check-sound --scripted"
CHECK=$(RUN '.venv/bin/python -m greeter --check --check-sound --scripted' | tee /dev/stderr)
while read -r l; do note "check: $l"; done < <(printf '%s\n' "$CHECK" | tr -d '\r' | grep -E '^(PASS|FAIL|WARN|SKIP|INFO) ')
if printf '%s' "$CHECK" | grep -q 'FAIL  speaker'; then
  echo "The robot can't reach this laptop's speaker. If laptop_speaker.py is running, open the firewall:"
  echo "  sudo ufw allow from 192.168.123.0/24 to any port 5600"
fi
ask "Did you hear 'Hello! Lovely to meet you' from this laptop?" && note "check-sound: HEARD" || note "check-sound: not heard"

step "7. Standing visitors (the main test: chair moved away, Ctrl-C when done)"
if ask "Run the live test now? Walk up from 3 m standing and facing; then walk past side-on; then start a chat and walk away"; then
  RUN '.venv/bin/python -m greeter --scripted'
  ask "Standing and facing at about 1.5-2 m: did it invite you?" && note "standing visitor: INVITED" || note "standing visitor: NOT invited (tilt the Brio up a little, check a snapshot, run again)"
  ask "Walking past side-on: did it leave you alone?" && note "walk past: no invitation (good)" || note "walk past: INVITED (should not)"
  ask "Walking away mid-chat: did it say goodbye soon?" && note "walk away: goodbye" || note "walk away: NO goodbye"
  ask "Did it ever answer someone before inviting anyone?" && note "early reply: YES (should not happen since 2 Dec fix)" || note "early reply: none (good)"
else
  note "standing test: skipped"
fi

step "8. Distance calibration (Brio in its final place, ONE person in view)"
if ask "Calibrate now (one person stands on the 1, 2, 3 m floor marks in turn)?"; then
  RUN '.venv/bin/python -m greeter.robot.calibrate --stand-at 1 2 3' && note "calibration: done" || note "calibration: FAILED"
else
  note "calibration: skipped"
fi

step "9. Demo video from the robot's point of view (Ctrl-C to stop)"
if ask "Record a demo now (one or two visits, then Ctrl-C)?"; then
  NAME="demo-$(date +%Y%m%d-%H%M)"
  RUN ".venv/bin/python -m greeter --scripted --demo-video ~/demos/$NAME.mp4"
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

step "10. The robot's own speaker (optional; silent on 2 Dec)"
if ask "Re-test the robot's own speaker (watch the head light, ear close to the speaker)?"; then
  RUN '.venv/bin/python scripts/speaker_test.py'
  ask "Did the head LED change colour?" && note "robot speaker test LED: SEEN" || note "robot speaker test LED: not seen"
  ask "Did you hear anything at all, even a hiss, from the robot itself?" && note "robot speaker: SOME SOUND" || note "robot speaker: silent (hardware fault)"
else
  note "robot speaker re-test: skipped"
fi

step "SUMMARY"
printf '%s\n' "${SUMMARY[@]}"
echo
echo "Done. Before leaving: chat_go off in the app, L2 + B on the remote, switch the robot off and charge it."
echo "Send Claude this file: $LOG"
