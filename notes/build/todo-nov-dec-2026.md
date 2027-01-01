# Old to-do list, 11 November to 31 December 2026

**History only, not kept up to date.** What is open now: [`docs/TODO.md`](../../docs/TODO.md). An empty box here does not mean that something is open:
many were done in a later session or are no longer needed. It keeps the findings of the robot sessions.

**Dated plan to 5 December: [TEST-PLAN.md](../../docs/TEST-PLAN.md)** (Chinese): four robot sessions, each step with a pass mark.

**First thing at the next visit to the lab: `bash scripts/link-github.sh` on the Ubuntu laptop** ([ROBOT-DAY.md](../../docs/ROBOT-DAY.md), step 0), then tell Claude "好了".
- [ ] key on the laptop  - [ ] repository private  - [ ] `g1-ghost-greeting` moved in

**Next robot session: [ROBOT-DAY.md](../../docs/ROBOT-DAY.md)** (Chinese): half a day, information point and talking in a group. One command on
the lab laptop: `cd ~/Unitree && git fetch && git switch open-day-experience && git pull && bash scripts/robot-session.sh --point`.

What only the robot can show (nothing since 9 December has run on it):
- [ ] the first sound comes within about 2 s with the new voice; the ready sentences play at once
- [ ] the light turns green within 1.8 m, and the three colours are easy to tell apart (wake-up mode in the app)
- [ ] it stays quiet when two people talk to each other, and answers when they turn back to it
- [ ] one asks, the other says "no idea": it helps once, and it stays quiet when the other one answers
- [ ] it does not hear its own voice from the loudspeaker (`GREETER_ECHO_GUARD_S`)
- [ ] sharing the laptop's internet from the script, if the robot does not join the Wi-Fi itself

Status after the first robot session (11 November 2026). No OpenAI API key yet. The robot hung on the gantry the whole time and never moved.

## Done on 11 November

- Lab Ubuntu laptop on the robot by cable: manual address `192.168.123.99/24` (a NetworkManager connection named `g1`), SSH to `unitree@192.168.123.164` works.
- Backup of the robot computer copied to the laptop (`~/g1-backup`): `/etc`, the home folder (665 MB), the apt and pip package lists.
- USB webcam (Trust, AONI chip) through a USB-C hub on the neck panel: 640x480 frames. It points at the floor and needs tilting up.
- The webcam's built-in mic records clearly with `arecord` (ALSA card 0 on the robot).
- Unitree Explore app: voice assistant in wake-up mode. chat_go was switched back on for a test; switch it off again.

## Done on 18 November (session 2)

- Brio 4K arrived and plugged straight into a neck-panel USB-C port. The robot sees it: video `/dev/v4l/by-id/usb-046d_Logitech_BRIO_BC9F0E13-video-index0`, mic `card 0: BRIO` (ALSA). The head D435i shows up too.
- Robot internet through the laptop works, after three fixes: Docker on the laptop was blocking forwarding (`DOCKER-USER` accept, `FORWARD` policy accept); the robot's default route pointed at a missing 192.168.123.1 (now 192.168.123.99); the robot had no DNS (`resolvectl dns eth0 192.168.50.1 1.1.1.1`). The lab Wi-Fi blocks ping, so check with `curl`. Commands page step 7 updated.
- Why the ROS key: the robot has ROS 1 and ROS 2 apt sources (tuna mirror). apt checks every source's signature, and ROS's signing key (ID `F42ED6FBAB17C654`, fingerprint `C1CF 6E31 E6BA DE88 68B1 72B4 F42E D6FB AB17 C654`) expired on 1 June 2025; ROS republished it with a new expiry date. With the old copy, `apt update` failed and `setup-jetson.sh` could not install anything. Refreshing it installs or upgrades no software and does not touch the robot's ROS. Checked on the robot on 18 Nov: `/usr/share/keyrings/ros-archive-keyring.gpg` holds that key (Open Robotics, created 2019-05-30), now valid until **2030-06-01**; nothing is left in the old `apt-key` store. Check with `gpg --show-keys /usr/share/keyrings/ros-archive-keyring.gpg`.
- Robot apt repaired: refreshed the expired ROS repository key, and removed `systemd-timesyncd` (pulled in by a July 2024 upgrade, it conflicted with Unitree's `chrony`, so apt could install nothing). `chrony` still keeps time with the internal board (.161). Don't run `apt upgrade` or `apt autoremove` on the robot.
- `setup-jetson.sh` done (API key skipped).
- `deploy.sh --no-service` installed uv, the venv, CUDA torch 2.2.0 (GPU seen: Orin), CycloneDDS 0.10, `unitree_sdk2py`, OpenCV and the YOLO26n-pose weights, then **stopped at the TensorRT export**: Ultralytics tried to install onnx, onnxslim and onnxruntime-gpu in one go, onnxruntime-gpu has no aarch64 + Python 3.8 wheel, so onnx never got installed. Fixed in `install.sh` (installs onnx and onnxslim first; a failed export now falls back to the `.pt` model instead of stopping the install). Not yet re-run on the robot.
- The robot's clock is about 8 minutes behind the laptop (tar warnings during deploy). Harmless for now.
- By mistake: a copy of this repo was cloned on the robot (`/home/unitree/Unitree`); unused, can be deleted.

## Done on 18-19 November (session 2, continued)

- Re-ran `deploy.sh` with the fixed `install.sh`: **the TensorRT engine built** (`yolo26n-pose.engine`, 8.7 MB, 885 s on the Orin NX; FP16 warnings about subnormal weights are harmless). A copy is in `~/g1-backup/` on the lab laptop.
- The install then started the offline voice lines and was very slow: about 2.5 minutes per line, because the numpy resampler in `clips.to_clip` is slow on the Jetson. 11 of 16 lines were made when **the robot's battery ran out and it shut down** mid-install. The last clip on the robot may be cut short.
- All 16 lines were then made on the lab laptop in seconds (espeak-ng, resampled with `audioop`), in `~/Unitree/models/clips/` there. `clips.py` now uses `audioop` too, so the robot will also make them in seconds.
- Lab laptop, not the robot: an NVIDIA driver (570) module would not build for a new kernel (7.0.0-30), so four kernel packages are half-installed and every `apt install` retries the build. The laptop still runs its old kernel and works. Leave it to whoever looks after the laptop; don't reboot it into the new kernel.

## Done on 25 November (session 3)

- Laptop to robot by cable, SSH and the robot's internet work. Brio and the head D435i are detected; the runtime is `/home/unitree/g1-greeter` (its `.venv/bin/python`).
- Self-test: camera PASS, YOLO 21 ms/frame with TensorRT, **depth PASS** (floor fit 48.6 deg, height 1.31 m), robot SDK PASS (volume 100).
- `models/clips/recorded.wav` was 0 bytes (made when the battery died) and crashed the clip loader with `EOFError`; replaced by hand. `clips.load` now skips a broken clip instead of crashing.
- **Robot speaker: silent.** The self-test reaches `PlayStream` with no error, but nothing is heard. Next: `.venv/bin/python scripts/speaker_test.py` on the robot (LED, the robot's own TtsMaker voice, then our PlayStream, each with its return code) to tell a speaker/volume/voice-service problem from a problem in how we send audio.
- Built-in mic still all zeros (no packets or silent packets); wake-up mode with L1 + L2 not yet confirmed. The Brio mic (`card 0: BRIO`) works.
- The robot's copy of the code is 11 commits behind: run `deploy.sh` from the laptop to bring `~/g1-greeter` up to date.

## OpenRouter mode (added 20 November, reviewed 22 November)

`GREETER_BACKEND=openrouter` sits beside the OpenAI realtime mode. On 22 Nov it was checked against OpenRouter's live API and docs and against the app; 28 confirmed problems were fixed, among them: speech asked for `wav` (OpenRouter offers only `pcm`/`mp3`, so Kokoro was never used); the espeak fallback froze the app for minutes per sentence; a goodbye started a second reply on top of the first; the 20 s cut-in threw the visitor's speech away; a cough started a 30 s recording; replies could be spoken twice; Gemini's compulsory reasoning could use up the reply; notes went out as extra system messages, which some models refuse. 80 tests pass (fake OpenRouter). **Still not run with a real key.**

Things only a real key will show (check on the first turn):
- that `reasoning: {enabled: false}` really switches Qwen's reasoning off (the logged usage should show no reasoning tokens);
- that OpenRouter passes the WAV audio on to Alibaba correctly (the log's `visitor:` lines show what it heard);
- the speech sample rate (`--check` prints it).

**Data protection:** `qwen/qwen3.8-omni-flash` has one provider, Alibaba, with data centres in Singapore and China, and no zero-data-retention option. If the ethics or data-protection review requires zero data retention (an OpenRouter privacy setting), Qwen cannot be used; use Gemini 3.8 Flash (Google Vertex) instead: `GREETER_OPENROUTER_MODEL=google/gemini-3.8-flash`.

## Done on 2 December (session 4)

From the session transcript; the full `~/g1-session-logs/session-20261202-1610.log` is on the lab laptop.

- **Network:** `robot-session.sh` first stopped at "Robot not reachable". The cable and `g1` on `enp213s0` were right all along: the robot's computer was still booting and answered ping after about 30 s. (Moving `g1` to `enp130s0` on the way was a wrong guess and was undone.) The script now waits up to 3 minutes and warns if `g1`'s port has no cable.
- **Deploy:** the code is up to date and all 16 clips are present. The log said "deploy: FAILED" only because `install.sh` exits 4 when its self-test lists to-dos (no key, robot mic zeros); the script now reports that as OK with to-dos.
- **Speaker test:** every call returned 0 (`SetVolume(70)` moved the volume from 50 to 70; `LedControl` x4, `TtsMaker`, `PlayStream` [0,0,0,0,0]), but **nothing was heard: neither the robot's own TtsMaker voice nor our clip**. The head light change was **not seen** (asked to re-run; still no sound). So this is not our audio path: the robot's voice service accepts commands but neither speaks nor (apparently) lights up.
- **Brio mic works in the program:** `--check` shows `PASS mic ... from USB mic 'BRIO', level -43 dBFS`. The built-in mic still sends zeros; the self-test says to set the voice assistant to wake-up mode.
- **Calibration is wrong, redo it:** shoulder width 257 / 241 / 276 px at 1 / 2 / 3 m (it should roughly halve from 1 to 2 m), so the camera measured someone else, probably the person at the laptop. `GREETER_DIST_K=481` is not trustworthy. Redo with one person in view, after the Brio is in its final place.
- **Talk spot reported occupied with no person:** the depth camera sees something in front of the robot (gantry, box?). Clear it or check before a visit.
- Robot clock about 100 s behind the laptop (tar "in the future" warnings): harmless.

**Later the same day:** with wake-up mode confirmed in the app (Voice Volume 100%, Offline Voice Playback on) and every service Functional (`audio_player_service`, `vui_service 2.1.0.47`, `chat_go 1.9.4.75`), the speaker test was run twice more: **the head light now changes colour, but neither TtsMaker nor our clip makes any sound** (all codes 0). Saying the wake word got no reply either (but the built-in mic is dead, so that test can't separate mic from speaker). Verdict: the voice service works; **the robot's speaker output (speaker, amplifier or its cable) is faulty**. Report to the lab and Unitree support with the firmware version; plan on a USB speaker.

### Speaker: what to try next

1. Unitree app: voice assistant to **wake-up mode** (Device > Data > Audio > Voice assistant), and in Device > Service Status check that the voice/audio service is running (switching off chat_go is fine, but not the service that owns the speaker). Re-run `scripts/speaker_test.py`, watching the head light.
2. Firmware version in the app (About Robot); ask the lab whether the speaker ever worked, and Unitree support if not.
3. **Today, no new hardware: the laptop's speakers.** `python3 scripts/laptop_speaker.py` on the lab laptop, `GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600` on the robot: the robot streams its voice over the cable and the laptop plays it. Needs the cable (or the same network) and the laptop next to the robot.
4. **Plan for 5 Dec: a USB speaker** plugged into the neck panel. Any USB audio device works: a USB speaker, a USB speakerphone, or a USB-C-to-3.5 mm adapter with a powered speaker. Bluetooth does not. `python -m sounddevice` must list it, then `GREETER_SPEAKER_DEVICE=<part of its name>` in `greeter.env` and `--check --check-sound`. Devices that only take 44.1/48 kHz or stereo are converted automatically (since 2 Dec).

## Next session (session 5): one command

**9 Dec:** in the lab now. OpenRouter account and key ready; external speaker plugged into the robot. Before `robot-session.sh`: store the key (`bash scripts/set-api-key.sh unitree@192.168.123.164 OPENROUTER_API_KEY`, typed by the user) and set `GREETER_BACKEND=openrouter`; `--check --check-sound` should pass the key and model lines. Results to come.

`cd ~/Unitree && git pull && bash scripts/robot-session.sh` on the lab laptop. It asks y/n as it goes and saves `~/g1-session-logs/session-<time>.log` plus `trials-<time>.csv`; send both to Claude.

Bring: robot charged, remote, Brio on the chest bracket, **USB speaker** (it must show up as a USB sound card on the robot; Bluetooth won't), Ethernet cable, floor tape and tape measure (marks at 1, 2, 3 m), a second person for the trials, a phone sound-meter app.

What it covers, in order:
1. [ ] Network, deploy (as before).
2. [ ] **Speaker**: finds a USB speaker on the robot and asks to use it; if there is none, or it stays silent, switches to this laptop's speakers (`laptop_speaker.py`). Loudness at 1 m, if you have a meter app.
3. [ ] Self-test with sound.
4. [ ] **Walking version on the gantry** (`--roam`): SELECT+UP/DOWN/LEFT do nothing to the robot itself and the greeter logs them; walk detection sees stepping and standing again.
5. [ ] Standing visitors with the chest-camera facing rule (invite / walk past / walk away / no early reply).
6. [ ] **A1 detection trials for the paper**: 5 types (approach, pass, look, back, pair) x 5 trials, start/end times on the robot's clock, demo video and recordings copied back.
7. [ ] Calibration with one person in view.
8. [ ] Live AI chat if an OpenRouter key is stored (felt reply delay, fees question, clothing in the opener).
9. [ ] Demo video.

## Walking version (code done 6 Dec, not yet on the robot)

`--roam` now has remote buttons (SELECT + UP invite, + DOWN end, + LEFT pause), counts a pushed stick as walking, waits 1 s after stopping before noticing, and ignores the depth talk spot while walking. 220 tests pass (Hamilton). On the robot, robot on the gantry first:
- [ ] Each SELECT chord does nothing in the robot's own walking mode (watch the robot), and the log shows `remote: invite` / `end` / `pause`.
- [ ] Walk detection thresholds: standing, stepping in place, walking slowly; log `robot is walking` / `standing again` at the right moments.
- [ ] Off the gantry, a spotter beside it, remote ready (L2 + B): walk, stop near a team member, check the invitation after the 1 s settle; then SELECT + UP while walking slowly.
- [ ] Mic noise from the legs while walking (record one chat with `--demo-video`).
- [ ] Risk assessment updated before it walks among visitors.

## Next session (3 Dec rehearsal)

Full log of 2 Dec: [`notes/build/session-2026-12-02.md`](session-2026-12-02.md).
Camera decision: **detect with the chest-bracket Brio for now** (`GREETER_MOUNT=chest`, the default); head camera later.

Before the session:
- [ ] Charge the robot fully (43% on 2 Dec).
- [ ] Send the progress email to the supervisor and the repair report to Unitree / the dealer: draft in [`notes/build/speaker-fault-report.md`](speaker-fault-report.md) (add the About Robot screenshot with firmware and SN, and a video).
- [ ] Confirm the speaker purchase with the supervisor (Jabra Speak2 40 or Creative Pebble V3).
- [ ] Check the OpenRouter key and credit.

In the session, **one command does steps 1–7 and the demo** (asks y/n as it goes, starts the laptop speaker itself, copies the demo back and joins its sound):
`cd ~/Unitree && git pull && bash scripts/robot-session.sh`. The steps it follows:
1. [ ] Gantry, power on, cable; `ping 192.168.123.164` until it answers; `cd ~/Unitree && git pull && scripts/deploy.sh unitree@192.168.123.164 --no-service`.
2. [ ] Terminal 2: `python3 ~/Unitree/scripts/laptop_speaker.py`, laptop next to the robot, volume up.
3. [ ] Standing test with the chest Brio (chair moved away): walk up facing from 3 m; the log should show NOTICED then "in range and facing". If it still misses, tilt the Brio up a little and check a snapshot.
4. [ ] Recalibrate with one person in view: `calibrate --stand-at 1 2 3`.
5. [ ] Self-test: `--check --check-sound --scripted` (mic PASS, "Hello" from the laptop).
6. [ ] Visitor tests, standing: walk up facing (invite + reply); walk past side-on (no invite); walk away mid-chat (quick goodbye); stand at 2 m (distance near 2.0).
7. [ ] **Demo from the robot's point of view:** `.venv/bin/python -m greeter --scripted --demo-video ~/demo.mp4`, one or two visits, Ctrl-C. Copy `~/demo*.mp4` and `~/demo-*.wav` to the laptop (`scp`), and if `demo-final.mp4` is missing run the ffmpeg command from the log there.
8. [ ] Real dialogue if the key is ready.
9. [ ] Rehearsal as on the open day: robot position, laptop position, volume, visitors' direction.
10. [ ] Wrap up: results to Claude (TODO / HANDOVER), chat_go off, L2 + B, power off, charge.

Code done after the session (not yet on the robot; demo recording also run end to end on a laptop with the test clip): demo subtitles of what the robot says and the LED colour on screen; laptop-speaker timing includes the laptop's own buffer (so the mic gate covers the tail of each line); the self-test says whether the laptop speaker is connected and which camera mount is set; no replies before the invitation (mic off from NOTICED until the invitation; only OPEN/CONVERSE/CLOSE reach the model); PortAudio "Expression … failed" lines hidden. Still to do: head camera (later).

## Next on the robot (in person)

Bring: the lab Ubuntu laptop, Ethernet cable, robot remote (charged), Brio and its USB-C cable, Blu Tack and tape, floor tape and a tape measure, headphones. Done on 25 Nov and not repeated: TensorRT engine (loads fine), voice lines (valid).

**Shortcut (1 Dec):** steps 2-9 run in one go from the laptop: `cd ~/Unitree && git pull && bash scripts/robot-session.sh`. It asks y/n for what you see and hear and saves `~/g1-session-logs/session-<time>.log`; send that file to Claude.

1. [ ] Charge the robot; hang it on the gantry; remote in hand (damping: L2 + B).
2. [ ] Cable to the laptop, `nmcli con up g1`, `ssh unitree@192.168.123.164`. Internet: `curl -sI --max-time 8 https://google.com | head -1` on the robot (it now joins the lab Wi-Fi itself; if not, commands page step 7).
3. [ ] Robot: `sudo apt install -y libportaudio2` (for the Brio mic).
4. [ ] Laptop: `cd ~/Unitree && git pull && scripts/deploy.sh unitree@192.168.123.164 --no-service` (the robot's code is behind).
5. [ ] **Speaker:** robot: `cd ~/g1-greeter && .venv/bin/python scripts/speaker_test.py`. Note what you hear at each step (light, robot's own voice, our clip) and the return codes.
6. [ ] **Mic:** `.venv/bin/python -m sounddevice` lists a BRIO device; add `GREETER_MIC_DEVICE=BRIO` to `~/.config/g1-greeter/greeter.env`; `.venv/bin/python -m greeter --check --scripted` shows `mic PASS`.
7. [ ] Brio on the head top with Blu Tack, facing forward; test photo (commands page step 3).
8. [ ] Floor tape (talk spot 0.6-1.4 m, marks at 1, 2, 3 m); `.venv/bin/python -m greeter.robot.calibrate --stand-at 1 2 3`.
9. [ ] If the speaker works: a full visit with `.venv/bin/python -m greeter --scripted`.
10. [ ] If the OpenRouter credit has arrived: `scripts/set-api-key.sh unitree@192.168.123.164 OPENROUTER_API_KEY` (you type it), `GREETER_BACKEND=openrouter` in the settings file, `--check`, then talk to it.
11. [ ] Before leaving: L2 + B, switch off; send Claude the outputs of steps 5 and 6.

## Problems found

- [ ] **Built-in robot mic sends only zeros.** The multicast `239.168.123.161:5555` delivers 5 s of packets (163840 bytes), all silent, in wake-up mode with chat_go both on and off. Pressing L1 + L2 after setting the mode in the app toggles it off again. To try: speak the wake word first, keypad conversation mode, the firmware version in the app, [g1-audio-driver](https://github.com/experientialtech/g1-audio-driver).
- [x] **Use the webcam mic meanwhile** (code done 12 Nov). `install.sh` now installs `sounddevice` and `setup-jetson.sh` installs `libportaudio2`; `--check` tests the mic named in `GREETER_MIC_DEVICE` and warns when it clips. **Still to do on the robot:** list devices with `.venv/bin/python -m sounddevice`, put part of the webcam's name in `GREETER_MIC_DEVICE` in `greeter.env`, run `--check`. If PortAudio cannot open the webcam at 16 kHz, tell Claude the error.
- [x] **No key: the service crash-looped** (fixed 12 Nov). The program now checks for a backend before it opens the robot or the camera and exits with status 78; the service unit has `RestartPreventExitStatus=78`. `--no-service` is no longer needed for a deploy without a key, though it still works.
- [x] **Library path for manual runs** (fixed 12 Nov, untested on the robot). `python -m greeter` and `python -m greeter.robot.calibrate` restart themselves once with `~/cyclonedds/install/lib` (and cuSPARSELt) on `LD_LIBRARY_PATH` when those folders exist.
- [x] **`--scripted` only chimed** (fixed 12 Nov). Without a key `install.sh` renders the 16 lines with `espeak-ng` (`python -m greeter.clips --render-offline`; `say` on a Mac). The scripted backend and `--check-sound` speak them. A later install with a key replaces them with the OpenAI voice.

## Next session (no API key needed)

Commands: [`g1-lab-commands.html`](https://jiaxiwang05.github.io/Unitree/g1-lab-commands.html).

- [ ] Tilt the webcam up so a person 1.5–2 m away is in frame from head to waist.
- [ ] Passwordless SSH from the laptop (`ssh-copy-id`).
- [ ] Internet for the robot through the laptop (NAT on the **laptop**, default route on the robot). Check `date` on the robot.
- [ ] `setup-jetson.sh` (copy it over, run with `ssh -t`); press Enter at the API key prompt.
- [ ] `scripts/deploy.sh unitree@192.168.123.164 --no-service`.
- [ ] Robot speaker: `--check --check-sound --scripted`, listen for the beep.
- [ ] Live camera numbers on the 1, 2 and 3 m floor marks (`greeter.robot.calibrate`), then `--stand-at 1 2 3`.
- [ ] A full visit in `--scripted` mode: light changes, invitation, reply, close after 15 s of silence.

## After the API key

- [ ] Credit on platform.openai.com (at least $100 before the open day so it isn't rate-limited), create a key, store it with `scripts/set-api-key.sh` (the human types it).
- [ ] Re-run `deploy.sh` without `--no-service`: renders the voice clips and starts the service.
- [ ] Section 4 of the [session guide](https://jiaxiwang05.github.io/Unitree/g1-robot-session.html): a real visit, long talker, 90 s wrap-up, two people at once, Durham questions, `--roam`, the `--duplex` echo test.
- [ ] Section 5: compare the two cameras (`greeter.spot_compare`), save the day's log, tune the thresholds.

## Head bracket for the Brio (trial, version 2 of 12 November)

[`hardware/head_brio_mount`](../../hardware/head_brio_mount/README.md): Unitree's renewed-head stereo camera mount with the tray replaced by a crossbar under the brow, a plate up each side of the depth camera's window, and a level Brio seat above it. Backup to the head arch.

Version 1 was wrong: once Unitree's own mount could be placed in the public head model (it fits in one spot only), version 1's camera cut 11 mm into the forehead and blocked 41% of the depth camera's sight lines to the talk spot. Version 2 clears the head by 3.1 mm and blocks none, in the model. Unitree's own tray blocks all of them.

- [ ] Confirm the robot has the renewed head (88 mm) and find the two M4 threads Unitree's mount uses.
- [ ] Print `head_brio_mount_print.stl` in PLA and hold it in the head: arms out under the brow, crossbar just below it, plates either side of the face ring, nothing touching.
- [ ] Buy a right-angle USB-C adapter that stands at most 13 mm off the camera.
- [ ] With the Brio fitted, run `--check` and read the `depth` line: does the head D435i still see the floor? The model says yes; the public head may differ from the real one by a few millimetres.
- [x] Choice made on 12 November: **use the head arch** (`hardware/helmet_ring_mount`), because the Brio and the built-in depth camera can then both be used. This bracket stays as a backup.

## Camera on the head with Blu Tack (stop-gap, 12 November)

Until the arch is printed, the camera can sit on top of the head, held with Blu Tack. Both the camera and the built-in depth camera stay usable, and nothing has to be printed.

- [ ] Use it only while the robot stands still, sits or hangs. Blu Tack is not enough when the robot walks.
- [ ] Clean, dry head top; a walnut-sized lump pressed flat under the camera; lens level and pointing straight ahead.
- [ ] Tape the cable to the back of the head a few centimetres behind the camera, so the cable's weight doesn't pull the camera off.
- [ ] Keep the face opening clear (depth camera and lidar look out through it).
- [ ] Take a test photo (the camera test in the lab commands page), then `calibrate --stand-at 1 2 3` once the program is installed. Recalibrate whenever the camera is moved.

## Head arch for the Brio (chosen 12 November)

[`hardware/helmet_ring_mount`](../../hardware/helmet_ring_mount/README.md), [install animation](https://jiaxiwang05.github.io/Unitree/head-arch-install.html).

**Print version 3 only. Files from before 31 December 2026 do not fit:** their legs are 44 mm too short. The right trial plate is 35 × 92 mm in the slicer (old: 35 × 63 mm).

- [ ] Print `trial_feet_plate.stl` in PLA and fit the two feet on the shoulder rings. Are the rings fixed, or do they swivel or wobble?
- [ ] Measure from the top of a ring to the top of the head: 175 mm in Unitree's model. If it is more than 2 mm off, do not print the arch yet.
- [ ] If the feet fit: print `helmet_crown.stl`, `helmet_foot_left.stl` and `helmet_foot_right.stl` in PETG.
- [ ] Buy the screws, nuts and foam in the arch's parts list. The ring screws are two M5 × 20 socket cap screws (ISO 4762), not thumb screws. Non-Amazon suppliers: [procurement guide](https://jiaxiwang05.github.io/Unitree/mic-camera-guide.html#shops).
- [x] Thumb screw head, checked on 31 December: the real 20 × 11.5 mm head leaves less than 1 mm to the turning shoulder in the model. Version 3 uses flat socket cap screws instead (6.9 mm free).
- [ ] The arch sits on the rings the gantry hooks use: take it off before hanging the robot, or fit it only when the robot stands or sits.
- [ ] After fitting: `--check` (camera and depth lines), then `calibrate --stand-at 1 2 3`.
- [ ] Known cost: each leg shades about 10° of the head lidar to the left and right. Test before any use of the lidar for walking or mapping.

## Guide fixes still to make

- [ ] Add the no-API path and the "internet through the laptop" option to `g1-robot-session.html`.
- [ ] Say which commands run on the laptop and which on the robot more visibly; mixing them up cost time.

## Safety

- Damping on this remote is **L2 + B** (the chart printed on the remote). L1 + L2 toggles the voice mode and does not move the robot.
- Never put the robot's password or the API key in this repository.
