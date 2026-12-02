#!/usr/bin/env bash
# One in-person robot session, run from the lab Ubuntu laptop (adaptive@...), not on the robot:
#
#   cd ~/Unitree && git pull && bash scripts/robot-session.sh [unitree@192.168.123.164]
#
# Follows docs/TODO.md "Next on the robot": network, libportaudio2, deploy, speaker test, Brio mic,
# self-test, then (if you say yes) calibration and a --scripted visit. It never moves the robot
# and never asks for an API key. It stops to ask you (y/n) what you heard. Everything is saved to
# ~/g1-session-logs/session-<time>.log: send that file to Claude afterwards.
#
# Before running: robot charged, on the gantry, remote in hand (damping: L2 + B), cable plugged in.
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
trap '"${SSH[@]}" -O exit "$HOST" >/dev/null 2>&1' EXIT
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

step "4. Speaker test: watch the head light and LISTEN"
RUN '.venv/bin/python scripts/speaker_test.py'
ask "Did the head LED change colour (red, green, blue, white)?" && note "speaker test 1 LED: SEEN" || note "speaker test 1 LED: not seen"
ask "Did you hear the robot's own voice say 'Hello, this is the speaker test'?" && note "speaker test 2 TtsMaker: HEARD" || note "speaker test 2 TtsMaker: not heard"
if ask "Did you hear our clip ('hello' line) after that?"; then note "speaker test 3 PlayStream: HEARD"; SPEAKER=1; else note "speaker test 3 PlayStream: not heard"; SPEAKER=0; fi

step "5. Brio mic"
if RUN '.venv/bin/python -m sounddevice' | tee /dev/stderr | grep -qi brio; then
  note "sounddevice: BRIO listed"
  "${SSH[@]}" "$HOST" 'f=~/.config/g1-greeter/greeter.env; mkdir -p ~/.config/g1-greeter; touch $f;
    grep -q "^GREETER_MIC_DEVICE=" $f && sed -i "s/^GREETER_MIC_DEVICE=.*/GREETER_MIC_DEVICE=BRIO/" $f || echo GREETER_MIC_DEVICE=BRIO >> $f;
    echo "settings file now:"; grep -v -i "key" $f'
  note "GREETER_MIC_DEVICE=BRIO set"
else
  note "sounddevice: NO BRIO (is the Brio plugged into the robot? is libportaudio2 installed?)"
fi

step "6. Self-test (no key): --check --check-sound --scripted"
CHECK=$(RUN '.venv/bin/python -m greeter --check --check-sound --scripted' | tee /dev/stderr)
while read -r l; do note "check: $l"; done < <(printf '%s\n' "$CHECK" | tr -d '\r' | grep -E '^(PASS|FAIL|WARN|SKIP|INFO) ')
ask "Did you hear the line played by --check-sound?" && note "check-sound: HEARD" || note "check-sound: not heard"

step "7. Brio on the head (optional now)"
if ask "Have you stuck the Brio on top of the head with Blu Tack, facing forward, and want to calibrate distance (people stand on the 1, 2, 3 m floor marks)?"; then
  RUN '.venv/bin/python -m greeter.robot.calibrate --stand-at 1 2 3' && note "calibration: done" || note "calibration: FAILED"
else
  note "calibration: skipped"
fi

step "8. Full visit with --scripted (Ctrl-C to stop)"
if [[ ${SPEAKER:-0} == 1 ]] && ask "Speaker works. Run a full --scripted visit now (someone walks up and talks)?"; then
  RUN '.venv/bin/python -m greeter --scripted' ; note "scripted visit: run (see log above)"
else
  note "scripted visit: skipped"
fi

step "SUMMARY"
printf '%s\n' "${SUMMARY[@]}"
echo
echo "Done. Before leaving: L2 + B on the remote, then switch the robot off."
echo "Send Claude this file: $LOG"
