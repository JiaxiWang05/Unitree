# Hand-over: where the G1 Open Day greeter stands (31 Dec 2026)

Read this first in a new chat. It says what exists, what has been checked, what is next and
which decisions are already made. Details live in `README.md`, the guides in `docs/` and the
notes in `notes/`. Live checklist: [`docs/TODO.md`](docs/TODO.md).

## Start here (new chat, after 9 Dec 2026)

- **31 Dec, branch `open-day-experience` on GitHub (`main` stays the version of 9 Dec). Next session, one command** on the lab
  Ubuntu laptop: `cd ~/Unitree && git fetch && git switch open-day-experience && git pull && bash scripts/robot-session.sh --point`;
  later the same day `bash scripts/robot-session.sh --again`. What to bring, say and expect: [`docs/ROBOT-DAY.md`](docs/ROBOT-DAY.md).
  Or by buttons: `bash start.sh` once, then the icon **G1 robot** (see "one icon" below). New: an information point that calls nobody over, quiet when visitors talk to each other, answers about getting in, the
  week and jobs, today's programme, recordings copied and checked by themselves. The script now also shares the laptop's internet if
  the robot has none, stops a greeter left running, takes out old voice settings (after asking), checks the distance in 10 seconds and
  packs one file for Claude. 369 tests on Python 3.10, 363 on Python 3.8 like the robot; the script was tried from start to end with a folder in place of
  the robot. **Never run on the robot or with the real model.**
- **31 Dec, later: it helps once with something it overheard** (one visitor asks, the other does not know or nobody answers):
  JOIN and WAIT in `greeter/backends/openrouter.py`, `may_join` in `greeter/dialogue/machine.py`, `tests/test_join.py`. Off with
  `GREETER_JOIN=0`. 387 tests on Python 3.10, 381 on 3.8. Never run on the robot or with the real model.
- **31 Dec, evening: tell it where the webcam is, chest or head.** `bash start.sh` asks before a start (`c`, `h`, Enter = as last time);
  `scripts/robot-session.sh --chest` / `--head` do the same. The lens is the same in both places, so the picture needs no setting; each
  place keeps its own distance number (`GREETER_DIST_K_CHEST`, `GREETER_DIST_K_HEAD`), measured once in step 10, which also says
  "tilt the webcam up" or "down" from the picture. After a move the robot keeps `GREETER_VIEW_CHECKED=0` until step 10 has seen somebody,
  whatever is started first. A place not measured yet uses the other place's number. 460 tests on Python 3.10, 456 on 3.8. Never run on the
  robot; the head arch is not printed yet.
- **31 Dec: it keeps a notebook of mistakes and learns from it.** After a session two waiting times are adjusted by themselves; on the Mac
  `python3 -m greeter.learn recordings` lets Claude (the user's login, not OpenRouter) propose rules, tries them on the recorded turns and asks y or n.
  Rules: `greeter/lessons.md`. Off with `GREETER_LESSONS=0`. **OpenRouter is paid by the lab: spend as little as possible.** Tests use the cheap voice;
  `--best-voice` for visitors. 449 tests on Python 3.10, 443 on 3.8. Never run on the robot or with real recordings.
- **31 Dec: one icon on the lab laptop, everything by buttons.** `panel/server.py` (stdlib Python, only on 127.0.0.1:8790) runs `scripts/robot-session.sh`
  unchanged in a hidden terminal, shows its steps and turns its questions into buttons; `panel/page.html` is the page (dark studio, the robot lights up when it is
  found, colour only for states); `panel/icons.sh` makes the icon; the live page has the same look. New questions in the script must keep the form `... [y/n] `,
  `Press Enter ...` or `x = this, y = that: `, and headings the form `step "N. ..."` (names in `TITLES`). Tests: `tests/test_panel.py`, real Chrome in
  `tests/browser/`, and `.github/workflows/ubuntu.yml` clicks the icon on real Ubuntu 22.04 and 24.04, in Chrome and Firefox. `>>> now: ...` in the script is shown very large (what the
  person must do), `>>> open: ...` means that it talks now: before it, Stop ends everything at once, after it Stop saves and copies first. `robot-session.sh --copy` only
  copies the recordings. In browser tests click with the real mouse (`click()` in `panel.mjs`), never `element.click()`: it hid a dead Start button. Cable tests with the real NetworkManager: `tests/test_cable_real.py`, job `cable`.
  The job `first-day` there runs the lines of ROBOT-DAY step 0 word for word on clean
  machines. The tab of another program also appears when its folder lies inside this repository (`~/Unitree/<folder>/g1-panel.json`). **Never used on the lab laptop or with the robot.**
- **1 Jan 2027: Open Day for colleagues** (asked for by the user, who need not be there). Tab "Open Day" on the control page: best voice, never a video, then one light with one sentence (`panel/duty.py`, rules in
  `light()`), also on a phone (own read-only page on port 8791 of the Wi-Fi address, off until switched on, 6-digit code, no picture, no words). The signals come from `/health` of the live page (`greeter/robot/liveview.py`): last
  camera picture, last microphone sound, battery, failed answers. Stop needs two clicks. "Try it the day before" = seven guided tests (`panel/trial.py`). Camera and USB microphone open themselves again after a loose cable
  (before, they stayed dead). Head light: weak steady white in place of green while blind, deaf or offline (`_paused()` in `greeter/dialogue/app.py`); on purpose not the same as the light for the staff. Tests: `tests/test_duty.py`. Never run on the robot.
- **1 Jan 2027: "Report a problem"** (button at the top of every page; `panel/report.py`, `Panel.report`). One text file on the Desktop: what the person saw, the program and **the one before it** (after "Try again" the fault is there), the light, what the robot
  says about itself, what changed when, versions, and the program's text, also what visitors said (a decision of the user); only keys are masked. **When the user gives you such a file, read it first.** Long runs: first 80 lines, faults from the middle, last 1500; lines that differ only in
  numbers are joined. `G1_PANEL_ONLY=<folder>` makes a page that shows only buttons with `"practice": true` and refuses all others: the practice of the study on a Mac (`practise.command` there). Tests: `tests/test_problem_report.py`. Not used on the lab laptop yet.
- **1 Jan 2027: the icon "G1 robot (practice)" on the user's Mac updates itself** (asked for by the user). `panel/practice/`: at every click it takes the newest commit of `open-day-experience` or `main` from GitHub (own small copy in
  `~/Library/G1-robot-practice/src`, never a folder somebody works in), while it is open every 10 minutes if nothing runs; without internet the last version; a version that does not start is left out and the last good one opens. The page names the date of its version. **So: what is pushed is on the
  user's Mac at the next click.** Another Mac: `bash panel/practice/install.sh` once. Tests (on a Mac only): `tests/test_practice_icon.py`. A change of the stand-ins in `tests/test_session.py` can break it: run these tests too.
- **Waiting for the user's next visit to the lab: the laptop needs its GitHub key** (ROBOT-DAY step 0: one line in the terminal, then the button "GitHub"). **Remind the user.** When they
  say that the laptop is connected ("好了"): (1) copy the pages in `docs/` that the personal website uses into the website's own repository under `Unitree/` (same addresses; from a fresh
  clone, never from the local folder), (2) make this repository private, (3) bring in `g1-ghost-greeting` with its history and archive the old one (if the laptop already has it in its home folder: move its
  `data/live` into the new folder's `data/` and rename the old folder to a name that starts with a dot, or groups are counted from 1 again and its tab appears twice); ask first
  about the two paper repositories (Overleaf). Recordings then go by themselves to the branch `logs` (`scripts/logs.py`). Never make it public again.
- **The robot's clock is set to UTC+8** and minutes slow: recordings and logs now use the time in Durham. Folders made before 31 Dec
  use the robot's date, so an afternoon can lie in "tomorrow".

- **29 Dec, branch `open-day-experience` (never run on the robot, 277 tests with a fake AI):** busy-day greeting,
  second try, faster replies, checked facts, clear light colours (green = your turn), stand sign, and a more human way of
  thinking, listening and talking, and a new voice with melody (Voxtral 3.1; choose by ear with `python -m greeter.voices`). Details: last entries of `notes/build/build-log.md`. First on the robot: render the clips
  again, then `python -m greeter.bench` on the 9 Dec recordings to see that the model follows the new rules.

- **9 Dec (session 5) results: the live AI ran on the robot for the first time.** OpenRouter
  (`qwen/qwen3.8-omni-flash` + Kokoro `bf_emma`) held natural chats: the opener named the visitor's
  top ("nice maroon top", "red Wisconsin t-shirt"), fees and department questions went to the
  team, replies started 2-5 s after the visitor stopped (some 6-7 s). A ~4 min demo with sound is on
  the lab laptop: `~/g1-session-logs/demo-today-final.mp4` (not in the repo: it shows the user).
  Sound came from the **laptop** (`GREETER_SPEAKER_DEVICE=tcp:…`): the ReSpeaker was not seen by
  the robot or the laptop (`lsusb` had no 2886/Seeed device; probably a charge-only cable or I2S
  firmware). Battery ran down to 5% mid-session; the user swapped it.
- **Fixed after the session (pushed, tested on Hamilton, not yet on the robot):** speaker detection
  picked the ALSA plugin `spdif (2 in, 0 out)` and broke the mic check; an AI invitation still
  playing at 6 s went to OPEN, and OPEN dropped at once when the chest camera lost the visitor
  walking up ("no response" in the same second); the wrap-up instruction was logged as
  "visitor: Wrap up now…"; older audio clips in the history made the model answer an earlier
  sentence twice; prompt: no comments on phones or what people do, one name per clothing item,
  no specific claims about Durham; the demo's ffmpeg hint is now quoted; the camera-busy error
  names the usual cause on the robot (a greeter left running after a closed terminal).
  Head light blinks blue while a visitor is noticed (235bc3e; also untested on the robot).
- **Live view (code finished 29 Dec, tested on Hamilton, never run on the robot):** watch the robot's
  annotated camera picture, state and subtitles in Firefox on the lab laptop at
  `http://192.168.123.164:8080` while the greeter runs. `robot-session.sh` turns it on
  (`GREETER_LIVE_VIEW=8080`; by hand: `--live-view 8080`). It has no password, so it listens on the
  cable address only, not the lab Wi-Fi. Code: `greeter/robot/liveview.py`.
  Since 31 Dec the page (English) shows both cameras (webcam; head D435i depth with the talk spot, and
  its colour), the state and why, the conditions for each next action with their present values
  (`greeter/dialogue/explain.py`, read from the state machine), what was heard, the model's private
  note, what was said, and the last 60 s. `bash scripts/live-view.sh` on the laptop opens it. The
  head camera's colour stream is new load on its USB: if it fails, the greeter falls back to depth only.
- **Still open from 9 Dec:** a visitor's name was misheard; noise heard as "?" gets
  "couldn't catch that"; the robot may hear its own voice from the laptop speaker (keep it away
  from the Brio); 6-7 s replies; a visitor who walks straight to 1 m without pausing at 1.2-2.2 m
  is never invited (by design of the bid rule; change only if the user wants); the boot service
  `g1-greeter` now starts for real because `GREETER_BACKEND=openrouter` is set, so a deploy
  without `--no-service` makes the robot greet (and spend) on its own.

- **9 Dec, user in the lab for session 5:** the user now has an **OpenRouter account and API key**
  and has plugged an **external speaker** into the robot. No results from today are in the repo yet:
  ask for `~/g1-session-logs/session-*.log` and `trials-*.csv`, and how the 3 Dec rehearsal and
  5 Dec open day went (no record of either here).
- **Setup order given today** (lab laptop `adaptive@adaptive-Recoil-18`): `ping` until the robot
  answers → `bash scripts/deploy.sh unitree@192.168.123.164 --no-service` → (optional)
  `.venv/bin/python -m sounddevice` on the robot to see the USB speaker → the user types the key with
  `bash scripts/set-api-key.sh unitree@192.168.123.164 OPENROUTER_API_KEY` → set
  `GREETER_BACKEND=openrouter` (create `~/.config/g1-greeter/greeter.env` first if missing) →
  `--check --check-sound` must show `PASS api key` and `PASS openrouter … listed` →
  `bash scripts/robot-session.sh`. Never handle or ask for the key itself.
- **First real-key run of `greeter/backends/openrouter.py`:** expect teething errors; fix from the
  user's pasted output (the key is masked there).

## Earlier state (6 Dec 2026)

- **Where it stands:** on 2 Dec (session 4) a full scripted visit ran end to end on the robot:
  Brio camera and mic, robot's voice through the laptop. The robot's own speaker is a
  **hardware fault**; its built-in mic sends zeros (the Brio mic replaces it). **Live AI dialogue
  has never run on the robot** (no OpenRouter key yet). No session results after 2 Dec are in the
  repo; if a 3 Dec rehearsal or the 5 Dec open day happened, ask the user how it went.
- **Next thing to do: session 5, one command** on the lab laptop:
  `cd ~/Unitree && git pull && bash scripts/robot-session.sh`. It deploys, picks the speaker (a USB
  speaker plugged into the robot, else the laptop's speakers), self-tests, checks the walking
  version on the gantry, runs the standing-visitor test, records **A1 detection trials** for the
  paper (`~/g1-session-logs/trials-*.csv`), calibrates, runs a live AI chat if a key is stored,
  and records a demo video. Checklist: `notes/build/todo-nov-dec-2026.md`, "Next session (session 5)".
- **When the user comes back from the robot** they send `session-<time>.log` and `trials-<time>.csv`.
  Summarise them (A1: invited n of N per trial type), update `docs/TODO.md`, this file and the
  paper's TODO marks, then push.
- **New since 2 Dec (code, tested on Hamilton, 220 tests pass; not yet on the robot):**
  - Walking version for later (`--roam`): a team member walks the robot with the Unitree remote;
    the program still sends no motion commands. Remote chords read from `rt/lowstate`:
    **SELECT+UP** invite the person ahead now (even while walking), **SELECT+DOWN** end the chat,
    **SELECT+LEFT** pause/resume inviting. A pushed stick counts as walking; noticing waits 1 s
    after the robot stops; the depth talk spot is ignored while walking. Chords changeable with
    `GREETER_REMOTE_INVITE/_END/_PAUSE`. **Check on the gantry first that no chord clashes with
    Unitree's own controls**, and update the risk assessment before it walks among visitors.
  - Session script: USB speaker detection with laptop fallback, roam checks, A1 trials.
- **Paper:** an HRI 2027 late-breaking report draft exists **outside this repo** (anonymous
  review, this repo is public): `~/Desktop/PhD/papers/g1-greeter-lbr/` on the user's Mac
  (`main.tex`, `refs.bib`, `experiment-plan.tex`, Overleaf zip, its own `HANDOVER.md`).
  Due **8 Dec 2026 23:59 AoE** on PCS. Never copy it into this repo.
- **AI backend:** OpenRouter (`GREETER_BACKEND=openrouter`, `greeter/backends/openrouter.py`),
  unit-tested with a fake client, never run with a real key. School budget £200
  ([`docs/openrouter-budget.xlsx`](docs/openrouter-budget.xlsx)). Default model Qwen 3.8 Omni Flash
  (data processed in Singapore/China, no zero-data retention; a Gemini model if that matters).
- **Speaker for the open day:** buy one (Jabra Speak2 40 or Creative Pebble V3 suggested; confirm
  with the supervisor). Repair report draft for the robot's speaker: `notes/build/speaker-fault-report.md`.
- **How the user likes to work:** replies in Chinese, short, step by step, commands ready to copy;
  say which machine each command runs on (laptop `adaptive@...`, robot `unitree@ubuntu`). Keep token
  use low; don't widen scope or redesign without asking. Push to GitHub and log progress in
  `docs/TODO.md`. Prefer scripts the user can just run.
- **Machines:** the user's Mac has the clone `~/Documents/GitHub/Unitree`; the lab Ubuntu laptop has
  `~/Unitree` (deploys from there). Robot Jetson: `unitree@192.168.123.164` by cable (laptop
  `192.168.123.99`); the robot also joins the lab Wi-Fi itself (wlan0). **Tests run on Hamilton**
  (the Mac's `.venv` has no OpenCV): the user logs in with
  `ssh -M -S ~/.ssh/cm-hamilton -o ControlPersist=12h tggq61@hamilton8.dur.ac.uk` (they type the
  password), then copy to `/nobackup/tggq61/Unitree` and `sbatch run_tests.sbatch` there (it loads
  `module python/3.10.8`, uses `/nobackup/tggq61/envs/g1-greeter-test`, and puts pytest's temp dir on
  /nobackup because the nodes' local disk is nearly full).
- **Personal website:** `~/Documents/GitHub/JiaxiWang05.github.io` (`research.html#open-day` links the
  camera mounts page and 3D viewer). Its folder also holds an old copy of this project
  (`greeter/`, `scripts/`, `phd/`...): never commit, publish or deploy those.

## The project in one paragraph

A Unitree G1 EDU (23 DoF) stands at a Durham University Open Day stand, notices visitors
(anyone by default, or only people in green with `--invite green`), invites them over by
naming something they wear, and chats by voice through a cloud AI model (OpenRouter now; OpenAI Realtime and Gemini also supported). A Logitech
Brio webcam finds people; the G1's head D435i depth camera checks the talk spot on the floor.
Everything runs in one Python process on the robot's Jetson. **The code never moves the
robot.** No face recognition.

## Where things are

| What | Where |
|---|---|
| Code and tests | `greeter/`, `tests/` (`pytest`), `scripts/` (setup, deploy, API key, `speaker_test.py`) |
| OpenRouter budget for the school | `docs/openrouter-budget.xlsx` (+ `.md`): £200, four model options with hours per £ |
| How to run it | `README.md`; first robot session step by step: [g1-robot-session.html](https://jiaxiwang05.github.io/Unitree/g1-robot-session.html); lab commands: [g1-lab-commands.html](https://jiaxiwang05.github.io/Unitree/g1-lab-commands.html) |
| **Test plan to 5 Dec 2026** | [`docs/TEST-PLAN.md`](docs/TEST-PLAN.md) (Chinese): four robot sessions with pass marks; the last is a dress rehearsal on 3 Dec |
| **Live to-do list** | [`docs/TODO.md`](docs/TODO.md): only what is open now, by who can do it. Keep it short; findings go to `notes/build/`. Old list: [`notes/build/todo-nov-dec-2026.md`](notes/build/todo-nov-dec-2026.md) |
| Pages (GitHub Pages from `docs/`) | [Open Day scene](https://jiaxiwang05.github.io/Unitree/g1-open-day-scene.html), [animation only](https://jiaxiwang05.github.io/Unitree/g1-open-day-animation.html), [lab day guide (Chinese)](https://jiaxiwang05.github.io/Unitree/g1-lab-day.html), [mic and camera guide](https://jiaxiwang05.github.io/Unitree/mic-camera-guide.html), [head arch install animation (Chinese)](https://jiaxiwang05.github.io/Unitree/head-arch-install.html). Sources and rebuild: `docs/src/` |
| The three camera mounts compared, with 3D viewers | [camera-mounts.html](https://jiaxiwang05.github.io/Unitree/camera-mounts.html) (`docs/camera-mounts.html`, simplified models in `docs/stl/`) |
| Chest bracket for the Brio | `hardware/brio_chest_mount/` (test print done in PLA) |
| Head arch for the Brio (v3, 31 Dec) | `hardware/helmet_ring_mount/`: **files from before 31 Dec 2026 do not fit (legs 44 mm too short)**. Trial feet `trial_feet_plate.stl` (PLA, fit check), then `helmet_crown.stl` + `helmet_foot_left.stl` + `helmet_foot_right.stl` (PETG). Ring screws are M5 × 20 socket cap, no thumb screws. Parts and assembly in its README |
| Brio bracket inside the head (trial, v2 of 12 Nov) | `hardware/head_brio_mount/`: Unitree's renewed-head (88 mm) stereo mount with its tray swapped for a crossbar, two side plates and a level Brio seat above the depth camera's window. Placed in the public head model (position worked out by fitting Unitree's own mount, about 1 mm) it clears the head and blocks none of the depth camera's talk-spot sight lines; Unitree's own tray blocks all of them. Not printed or fitted. Backup to the arch |
| One-download bundle | [Release v0.8](https://github.com/JiaxiWang05/Unitree/releases/tag/v0.8), `g1-greeter.zip` (1 January 2027, head arch v3). The zips of v0.6 and v0.7 were removed: their arch does not fit. On the lab laptop use `git`, so that Update works |
| History and research notes | `notes/` (build log, head-mount notes, paper plan files) |

## Status

**Software (laptop):** the test suite passes with the robot, camera and AI replaced by stand-ins.
Features: invite anyone or green; groups and two people talking at once; Durham fees and
assessment questions handed to staff; polite cut-in after 20 s of non-stop talk; wrap-up at
90 s; the robot's own goodbye ends a chat; `--duplex` barge-in (off by default); both
talk-spot answers logged (`python -m greeter.spot_compare`); `--roam` pauses inviting while
a person walks the robot with the remote (read-only leg-speed and stick detection) and gives the
operator remote buttons (invite ahead / end / pause); facing rule judged from the picture itself, for chest and head;
`--demo-video` (robot's view with skeletons, state, LED and subtitles, plus both voices); laptop
speaker over TCP (`scripts/laptop_speaker.py`); USB speakers and mics at any rate or channel count.
220 tests (6 Dec, Hamilton).

**First robot session (11 Nov 2026), from the session's notes:**
- Lab setup: robot `G1_06864`; lab Ubuntu laptop `adaptive@adaptive-Recoil-18`, wired port `enp213s0` (NetworkManager connection `g1`, manual `192.168.123.99/24`, no gateway; `robot-session.sh` step 1 moves `g1` to another port, or makes it on a new laptop, after one question), Wi-Fi `wlp131s0f0`. Passwords are not kept in this repo.
- The robot was reached by cable from the lab Ubuntu laptop: laptop `192.168.123.99`, Jetson
  `192.168.123.164`, login `unitree`. A backup of the robot was made to `~/g1-backup` on the
  Ubuntu laptop.
- A lab USB webcam (Trust, AONI chip, through a USB-C hub on the neck panel) works at
  640 × 480 but points at the floor; its microphone records clearly.
- **The robot's built-in mic multicast sent only zeros**, even in wake-up mode. Unsolved:
  use a USB mic (`--mic-device`) if it stays that way. The robot's speaker is untested.
- Nothing is installed on the Jetson yet. No OpenAI API credit yet.
- Fixes pushed afterwards: run `setup-jetson.sh` by copying it over and running it with
  `ssh -t ... sudo bash` (piping it into `ssh` breaks sudo); damping on the G1 remote is
  **L2 + B**.

**Second robot session (18 Nov 2026):** Brio arrived and is detected by the robot (video and
mic). Robot internet through the laptop and the robot's apt are fixed (details in
[the old list](notes/build/todo-nov-dec-2026.md)). `setup-jetson.sh` is done; `deploy.sh` installed everything up to the
TensorRT export, which failed for want of `onnx` on aarch64 + Python 3.8. With `install.sh` fixed,
the re-run built the TensorRT engine (885 s), then the robot's battery ran out while the slow
offline voice lines were being made (now fixed in `clips.py`; all 16 were made on the laptop).
Next: finish `deploy.sh`, then the self-test, speaker and mic.

**Third robot session (25 Nov 2026):** the self-test now passes for the camera (Brio), YOLO
(21 ms/frame with TensorRT), the head depth camera (floor fit 48.6 deg, 1.31 m) and the robot SDK
(volume 100). Still failing: **the robot's speaker is silent** although `PlayStream` returns no
error, and **the built-in mic sends only zeros**. The robot also joined the lab Wi-Fi itself
(wlan0), so it has internet without the laptop. Its copy of the code is behind: run `deploy.sh`.

**Fourth robot session (2 Dec 2026):** deploy done (code current, 16 clips). **Brio mic PASS in
the program** (`GREETER_MIC_DEVICE=BRIO`, -43 dBFS). **Speaker test: every SDK call returns 0
but nothing is heard, neither TtsMaker nor our clip, and the head light change was not seen**,
so the problem is not our audio path. After wake-up mode was confirmed in the app, the head light
changed colour but TtsMaker and our clip stayed silent (twice), with every service Functional:
**the robot's speaker output is faulty** (report to the lab and Unitree). **Use a USB speaker**
(`GREETER_SPEAKER_DEVICE`; 44.1/48 kHz and stereo devices are converted automatically).
The distance calibration that day is wrong (someone else in view): redo it. Details in
[the old list](notes/build/todo-nov-dec-2026.md), "Done on 2 December".

**Hardware:** the Logitech Brio 4K for Business (960-001746) has arrived and works on the robot
(`/dev/v4l/by-id/usb-046d_Logitech_BRIO_BC9F0E13-video-index0`). The head arch v3 is ready to print (trial feet first) but not printed
or fitted.

## Problems met on the robot, and what fixed them

| Problem | Cause | Fix |
|---|---|---|
| The robot had no internet through the laptop | Docker on the laptop blocks forwarding; the robot's default route pointed at a missing 192.168.123.1; no DNS | Laptop: NAT plus `DOCKER-USER` accept and `FORWARD` accept. Robot: `ip route replace default via 192.168.123.99`, `resolvectl dns eth0 192.168.50.1 1.1.1.1` (commands page step 7). Resets on every restart |
| "No internet" although it worked | The lab Wi-Fi blocks ping | Test with `curl -sI https://google.com` instead |
| `apt` on the robot installed nothing | Expired ROS repository key; `systemd-timesyncd` (from a 2024 upgrade) conflicted with Unitree's `chrony` | Refreshed the ROS key (now valid to 2030-06-01); removed `systemd-timesyncd`. Never run `apt upgrade` or `apt autoremove` on the robot |
| `setup-jetson.sh` could not ask for the sudo password | Piping the script into `ssh -t` leaves sudo without a terminal | Copy it over, then `ssh -t ... 'sudo bash ~/setup-jetson.sh'` |
| The install stopped at the TensorRT export | Ultralytics installs onnx together with onnxruntime-gpu, which has no aarch64 + Python 3.8 wheel | `install.sh` installs onnx and onnxslim first, and falls back to the `.pt` model if the export fails. The engine then built in 885 s |
| Making the offline voice lines took about 2.5 min each | The numpy resampler is slow on the Jetson | `clips.py` resamples with `audioop`: seconds for all 16 |
| The robot switched off mid-install | Battery ran out | Charge first. All 16 voice lines were made on the laptop instead |
| The self-test crashed with `EOFError` | `recorded.wav` was 0 bytes (made when the battery died) | Replaced by hand; `clips.load` now skips a broken clip |
| Commands typed in the wrong place | Laptop and robot terminals look alike | Check the prompt: `adaptive@...` is the laptop, `unitree@ubuntu` the robot |
| **Speaker silent (open)** | Robot speaker output faulty: on 2 Dec the LED follows commands and all services are Functional, but the robot's own TtsMaker and our PlayStream (codes 0) are both silent, also after a power cycle | USB speaker on the robot (`GREETER_SPEAKER_DEVICE`, any rate/channels) or the laptop's speakers (`scripts/laptop_speaker.py`, `GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600`). Repair report: `notes/build/speaker-fault-report.md` |
| **Built-in mic sends zeros (open)** | Wake-up mode (remote L1 + L2) not confirmed; L1 + L2 toggles, so pressing it again turns it off | Use the Brio's mic instead: `GREETER_MIC_DEVICE=BRIO`, **working since 2 Dec** (see below) |
| `FAIL mic cannot open BRIO: Device unavailable` (2 Dec, after a reboot) | The Brio's ALSA hw device records stereo only (`arecord -c 1`: "Channels count non available"); the mic was opened mono | `SoundDeviceAudio` now falls back to stereo and/or the mic's own rate and mixes to 16 kHz mono |
| "Robot not reachable" at the start of a session | The robot's computer takes 1-2 min to boot after switching on | `robot-session.sh` now waits up to 3 min. In November the cable was in `enp213s0`; for a cable in another port the script asks once and moves `g1` there (`nmcli -g connection.interface-name con show g1` shows the port). Do not move it by hand |
| "deploy: FAILED" although the code was installed | `install.sh` exits 4 when its self-test lists to-dos (no key, robot mic) | `robot-session.sh` now reports exit 4 as "OK, install left to-dos" |

**Using the Brio's microphone instead of the robot's (working since 2 Dec).** `GREETER_MIC_DEVICE=BRIO`
in `~/.config/g1-greeter/greeter.env` records from the Brio through PortAudio (`libportaudio2` on the
robot); the Brio is stereo-only, so the program opens it in stereo and mixes to 16 kHz mono (-42 dBFS
speech on 2 Dec). `robot-session.sh` sets it automatically when `python -m sounddevice` lists a BRIO.
The Brio has no speaker.

## Next steps, in order

1. **Session 5** with `scripts/robot-session.sh` (see "Start here"). Brio stays on the chest bracket.
2. **OpenRouter key**: when the credit arrives, the user stores it with
   `scripts/set-api-key.sh unitree@192.168.123.164 OPENROUTER_API_KEY` (typed by the user, never
   pasted into a chat); the session script then runs a live chat. Measure reply delay.
3. **Speaker**: buy and test a USB speaker (`GREETER_SPEAKER_DEVICE`); send the repair report.
4. **Paper evidence (Tier A, lab, no ethics needed)**: A1 detection trials (in the script), A2 distance
   error, A3 depth talk spot, A4 reply latency (needs timestamps in the event log, not written yet),
   A5 2 h soak with faults. Plan: `experiment-plan.tex` in the paper folder.
5. **Ethics application now** (department portal) if the field study (personal vs generic opener at
   the spring post-offer days and June open days) is to happen; covers 16-17-year-olds and cloud
   processing. Code to change first: no frame to the cloud before the visitor accepts, study mode
   without stored frames, prompt not assuming "adult students", opener randomisation
   (`notes/research/opener-randomisation.patch`).
6. **Walking version** on the robot: gantry checks (in the script), then off the gantry with a spotter,
   then the risk assessment before walking among visitors.
7. Head camera later: print the trial feet (PLA, version 3 files only), fit them on the shoulder rings, then the arch (PETG);
   recalibrate after any camera move (`python -m greeter.robot.calibrate --stand-at 1 2 3`).
8. Before `--duplex`: echo test. Also still to test on the robot: 20 s talker, two people at once,
   fees question, 90 s chat.

## Decisions already made (don't reopen without a reason)

- Invite anyone by default; `--invite green` keeps the original study rule.
- **Detection stays on the chest-bracket Brio for now** (decided 2 Dec); the head arch comes later.
- The walking version keeps the no-motion rule: the operator walks the robot with the remote and
  presses SELECT chords; the program never turns or walks the robot towards anyone.
- The program sends no motion commands; walking is only ever a person with the remote.
- Half duplex by default (mic muted while the robot speaks) until the echo test.
- Brio on the head arch hung from the two shoulder lifting rings (confirmed again on 12 Nov after a trial bracket inside the head was drawn: the arch keeps both the Brio and the built-in depth camera usable; its legs shade about 10° of the lidar on each side). Until the arch is printed, the camera is stuck on top of the head with Blu Tack for standing tests only (docs/TODO.md). Unitree's own head camera
  mount sits inside the head and points 49° down where the depth camera looks, so it can't
  carry the Brio. The chest bracket remains the fallback.
- Buy the Brio 4K for Business 960-001746, not the "New version" 960-001718 (the brackets
  weren't checked against it).

## Open questions

- Are the shoulder rings fixed, or do they swivel or wobble?
- Why does the built-in mic send zeros? (Workaround: the Brio mic.)
- Did the robot's speaker ever work? (Ask the dealer / Unitree with the repair report.)
- Do any of the SELECT chords do something in the G1's own walking mode? (Session 5 checks.)
- Did the 3 Dec rehearsal / 5 Dec open day happen, and how did it go? (Not recorded in the repo.)
- Is the purple test print of the chest bracket PLA? (The final one should be PETG.)

## Rules for any AI session working on this repo

- Commit as `Jiaxi Wang <125281693+JiaxiWang05@users.noreply.github.com>`; never use a personal
  email. Never delete or recreate the repo; old emails in history are accepted.
- Deploy from the Mac clone `~/Documents/GitHub/Unitree` (or a fresh clone), never from the
  old copy in `~/Documents/GitHub/JiaxiWang05.github.io`.
- Never ask for, paste or commit passwords or API keys; the user types them into prompts.
- Don't add motion commands; `tests/test_setup.py` fails if any arm, waist or walking client
  is used.
- Never copy the anonymous paper draft (`~/Desktop/PhD/papers/`) into this public repo.

## Private links (open only for the user)

- Paper plan: https://claude.ai/artifact/YVEeY4ABvZDPSY1kt561YR
- Technical deck: https://claude.ai/artifact/LECR4pNGaUQWSydYBFhJeH
- Literature review: https://claude.ai/artifact/UbzZRLt5f9v3JJNA9iPT6v
- Procurement report: https://claude.ai/artifact/J88uJ8WEhdBfYvRk3g8Rbh
- Robot session commands page: https://claude.ai/artifact/5zXA52qHNspHFsWhxVc5ey
