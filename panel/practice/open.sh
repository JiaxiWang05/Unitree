#!/bin/bash
# The icon "G1 robot (practice)" on a Mac: the control page with a folder in place of the robot. It gets the newest version from GitHub by itself:
#   at every click, before it opens; while it is open, every 10 minutes, if nothing runs. Without internet: the version of last time.
# A new version that does not start is left out: the last good one opens. Everything stops by itself 10 minutes after the page is closed.
#   open.sh [--quiet] [--updated]   (no browser; it has just looked for a new version)          The first time on a Mac: install.sh beside this file
main() {
P=${G1_PRACTICE:-$HOME/Library/G1-robot-practice}; SRC=$P/src; PORT=${G1_PRACTICE_PORT:-8873}; LIVE=$((PORT + 1)); URL=http://127.0.0.1:$PORT; LOG=$P/start.log
PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH   # an icon does not know the folders that a terminal knows
export GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=6"
QUIET=; UPDATED=; for a; do case $a in --quiet) QUIET=1 ;; --updated) UPDATED=1 ;; esac; done
cd "$P" || exit 1

# only one start at a time: a second click waits for the first
if ! mkdir "$P/starting" 2>/dev/null; then
  if [[ -n $(find "$P/starting" -maxdepth 0 -mmin +3) ]]; then :; else for _ in $(seq 120); do [[ -d $P/starting ]] || break; sleep .5; done; show; exit 0; fi
fi
trap 'rmdir "$P/starting" 2>/dev/null' EXIT
was=$(running)
[[ -n $UPDATED ]] || { get_newest && again; }
if [[ -n $was && ( $was == "$(have)" || $(busy) != 0 ) ]]; then show; exit 0; fi   # the newest is open already, or something runs: then the loop below changes it later
start_it || { back_to_good && again; rm -f "$P/bad"; [[ -n $QUIET ]] || osascript -e 'display alert "The practice page did not start" message "Send Claude the file ~/Library/G1-robot-practice/start.log"'; exit 1; }
rmdir "$P/starting"; echo "$$-$RANDOM" >"$P/watcher"; (watch "$(cat "$P/watcher")") </dev/null >/dev/null 2>&1 &
show
}

ask() { curl -s -m 2 "$URL/ping" | sed -n "s/.*\"$1\": \"*\([a-z0-9]*\).*/\1/p"; }
running() { ask version; }
busy() { [[ $(ask busy) == true ]] && echo 1 || echo 0; }
have() { git -C "$SRC" log -1 --format=%h --abbrev=7; }
show() { [[ -n $QUIET ]] && return; if [[ -d "/Applications/Google Chrome.app" ]]; then open -na "Google Chrome" --args --app="$URL" --start-maximized; else open "$URL"; fi; }

limit() {   # limit SECONDS COMMAND...: the Mac has no "timeout"
  local s=$1 p; shift; "$@" & p=$!
  while ((s-- > 0)); do for _ in 1 2 3 4 5; do kill -0 $p 2>/dev/null || { wait $p; return; }; sleep .2; done; done
  kill $p 2>/dev/null; wait $p 2>/dev/null; return 1
}

again() { rmdir "$P/starting" 2>/dev/null; exec /bin/bash "$SRC/panel/practice/open.sh" --updated ${QUIET:+--quiet}; }   # every version starts itself with its own files

get_newest() {   # the newer one of the two branches that are in use. 0 = there is a new one now. Nothing is changed if anything goes wrong
  local new; rm -f "$SRC/.git/"*.lock   # of an update that was cut off; only one runs at a time
  limit 12 git -C "$SRC" fetch -q --depth 1 --prune origin '+refs/heads/main*:refs/remotes/origin/main*' '+refs/heads/open-day-experience*:refs/remotes/origin/open-day-experience*' 2>>"$LOG" || return 1
  for new in $(git -C "$SRC" for-each-ref --sort=-committerdate --format='%(objectname)' refs/remotes/origin/main refs/remotes/origin/open-day-experience); do
    [[ $new == "$(cat "$P/bad" 2>/dev/null)" ]] && return 1   # it did not start last time
    git -C "$SRC" ls-tree "$new" panel/practice/open.sh | grep -q . || continue   # a branch without this icon
    [[ $new != "$(git -C "$SRC" rev-parse HEAD)" ]] && limit 60 git -C "$SRC" checkout -q --force --detach "$new" 2>>"$LOG"; return
  done
  return 1
}

stop_it() { pkill -f "$P/src/panel/practice/live.py $LIVE"; pkill -f "$P/run/"; for _ in 1 2 3 4 5 6 7 8 9 10; do [[ -z $(running) ]] && break; sleep .2; done; rm -rf "$P/run"; }

start_it() {
  local python
  for python in ~/miniforge3/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do "$python" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null && break; done
  stop_it; "$python" "$SRC/panel/practice/make.py" "$P/run" $PORT $LIVE "$(have)" "$(git -C "$SRC" log -1 --format=%cd --date=format:'%-d %b, %H:%M')" >"$LOG" 2>&1
  if [[ $(running) == "$(have)" ]]; then git -C "$SRC" rev-parse HEAD >"$P/good"; return 0; fi
  return 1
}

back_to_good() {   # the version before, if this one does not start
  local now; now=$(git -C "$SRC" rev-parse HEAD); [[ -s $P/good && $(cat "$P/good") != "$now" ]] || return 1
  cp "$LOG" "$P/bad.log"; echo "$now" >"$P/bad"; git -C "$SRC" checkout -q --force --detach "$(cat "$P/good")"
}

watch() {   # until nobody looks any more, or a newer start has its own watch
  local idle=0 n=0
  while ((idle < 120)); do
    sleep 5; [[ $(cat "$P/watcher") == "$1" ]] || return
    if lsof -nP -a -iTCP:"$PORT" -sTCP:ESTABLISHED >/dev/null 2>&1; then idle=0; else idle=$((idle + 1)); fi
    if ((++n % ${G1_PRACTICE_EVERY:-120} == 0)) && mkdir "$P/starting" 2>/dev/null; then
      if [[ $(busy) == 0 ]]; then
        get_newest; if [[ $(running) != "$(have)" ]]; then QUIET=1; again; fi   # the page loads itself again, and the new one watches
      fi
      rmdir "$P/starting"
    fi
  done
  stop_it
}
main "$@"; exit   # read as a whole before it runs: an update may replace this file meanwhile
