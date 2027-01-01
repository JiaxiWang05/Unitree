# G1 greeter — hand-over (updated 2026-10-17, v0.3 "final spec, phase 1 / simplest route")

Final package: `g1-greeter.zip` in this session's scratch workspace
`/Users/jiaxi/Library/Application Support/Claude/scratch-workspaces/ac00c5ba-02d8-4256-b1a1-afa230578eb3/85d01ac3-73c1-4e22-96fe-89c6fc55b529/scratch-2026-10-16-69348e`
(also sent to the user). Not committed anywhere. README.md has "What the human does".

## Built (phase 1 default)
- One process on PC2 (`python -m greeter`), system Python 3.8 + NVIDIA CUDA torch wheel, TensorRT FP16 by default.
- No motion at all (AST test proves no arm/loco/ExecuteAction anywhere). LED: white breathing idle, light green
  noticed, green listening, amber thinking (LedControl >= 200 ms apart).
- Perception: YOLO26n-pose + BoT-SORT with ReID (shipped yaml, GMC off); CIELAB green h 110-170, C*>20, hi-vis
  rejected, >=25 % torso in 6/10 frames; WB/exposure locked; distance from shoulder width (calibrate --stand-at 1 2 3);
  facing (head yaw, shoulder line <= 30 deg); speed; groups (1.5 m, 0.4 m/s, 1 s); crowd (>8 people / 3 groups in
  2.5 m); talk spot.
- Ladder IDLE->NOTICED->BID->OPEN->CONVERSE->CLOSE->COOLDOWN with the spec's thresholds; out-of-band opener
  (conversation "none"), canned "Hey, you in the green!" after 1 s, drop silently, 30-min invited memory (per track),
  8 s global cooldown, talk-spot speech start, close on goodbye / 4 s empty / queue 30 s after 2 min / 4 min cap /
  15 s silence safety; takeaway line.
- OpenAI gpt-realtime-2.1 (raw websockets, reasoning minimal, semantic VAD create_response=false, frame at speech
  start + commit if changed, append-only, truncate on barge-in, reconnect+re-seed, spend meter, provider_down).
  Chain: 2.1 -> Gemini (if key, py3.10+, resumption on) -> 2.1-mini -> ~15 TTS clips.
- Recording for tuning (WAVs, frames, transcripts, 5 Hz trace, battery best-effort).
- Human steps: zip-tie webcam, API key ($100+, ideally $500 Grow), ssh-copy-id + one setup script (sudo, hotspot
  password, key hidden), Unitree voice assistant push-button mode, green test.

## Deliberate deviations (user said: least effort, working is good enough)
- Single process, no Docker perception, no Python 3.11 venv, no 3 services (explained in README "Design choices").
- Not built: AEC3, Smart Turn v3, duck-then-confirm, netwatch/dual uplink, Tailscale, ReID 30-min gallery /
  "welcome back", FSM read, latency fillers.

## Verified / not verified
104 tests pass (fresh unzip too); real YOLO+BoT-SORT ReID mock run walks the whole ladder on the clip; py3.8 OK;
websockets 13.1 OK. Not verified: anything on the real G1/Jetson (DDS, multicast, PlayStream, LedControl,
bmsstate topic, setup/install scripts), live OpenAI/Gemini/Ollama, TTS clip rendering.

## Update 2026-10-24: v0.4, head-D435i depth talk spot (no extra hardware)
- New: greeter/robot/depth_spot.py (deproject the built-in head D435i into the ground frame, floor-fit pose refinement,
  spot 0.6-1.4 m x +/-0.6 m, thigh-height points, blob centred, 1.5 s dwell, 0.3 m/s speed gate, 0.7 s release,
  still-object rule at 1.5 mm with re-check) and greeter/robot/depth_source.py (pyrealsense2 reader with USB-drop
  backoff/restart; synthetic D435i ray-caster + scenarios for --mock). Standalone next to the webcam, no association.
- Ladder: the spot filling from the start of the invitation = "stepped onto the spot"; depth-only talk-spot chats stay
  open; the same visitor can't restart right after a goodbye; source flips don't fake acceptance.
- Flags: --depth auto|realsense|synthetic|off (auto = robot with pyrealsense2; off in --mock), --depth-scenario.
  install.sh installs pyrealsense2==2.55.1.6486 on py3.8; setup-jetson.sh installs RealSense udev rules.
- A 10-agent review found 15 issues (7 verified, 8 lower); all fixed with regression tests. 139 tests pass; py3.8 OK.
- Network advice changed: no personal hotspot needed. Preferred: university IT device Wi-Fi, or a wired port + cheap
  travel router (GL.iNet Opal GL-SFT1200). Fallback: department-bought prepaid data SIM + 4G MiFi (TP-Link M7350).
  For lab testing a personal hotspot works immediately.
- Not verified on the robot: real D435i access (a Unitree service may hold it), real depth noise.

## Update 2026-10-27: v0.5 fix + technical Open Day deck
- Bug fixed (found by a deck fact-check): on a mid-chat session error the "brain_offline" apology was queued before
  COOLDOWN's StopAudio and cut off at once. Now machine.py queues PlayClip after StopAudio (before CloseSession),
  resets speech_until on COOLDOWN, and COOLDOWN waits for playback to finish (capped at close_timeout_s).
  4 regression tests (3 fail on the old code); 143 tests pass, also from a fresh unzip; g1-greeter.zip rebuilt.
- Deck (Slides artifact https://claude.ai/artifact/LECR4pNGaUQWSydYBFhJeH): 19 technical slides, Open Day framing,
  GitHub sources per slide + credits slide. Open Day findings worth knowing: webcam exposure/WB lock 2 s after start
  (restart the service after standing the robot up); use floor tape, not a raised rope, near the talk spot (depth
  blob); battery clip is not wired (no low-battery alert); spend only in events.jsonl / debug log; mini model unpriced;
  internet-down is not "provider refused" (invitations fail silently); TensorRT engine makes BoT-SORT ReID load a
  separate yolo26n-cls encoder (fps unmeasured); nothing times latency yet.

## Update 2026-10-30: mic/camera procurement + wake-up mode fix
- Procurement report (artifact https://claude.ai/artifact/J88uJ8WEhdBfYvRk3g8Rbh): camera Logitech Brio 4K (backup
  C930e); mic: test the built-in array first, else Seeed ReSpeaker USB Mic Array (XVF-3000, CPC SC19968). All 5 V
  USB-C; G1 panel = 3x USB-C 5V/1.5A + Alt-mode C (power undocumented) + XT30 58/24/12 V (never for USB devices).
  EDU+ = D435i cable external into a PC2 USB-C port (one port used).
- Built-in mic: 4-mic linear array at the front of the neck base, wired to PC1; real audio on
  239.168.123.161:5555 only in WAKE-UP mode (remote L1+L2, or app Device>Data>Audio>Voice assistant), not
  push-button. Switch off chat_go (app Device>Service Status) so Unitree's assistant doesn't answer.
- Code: g1_io MicWatch warns on missing or all-zero multicast with the wake-up hint; check.py fails on all
  zeros; camera.py sets 50 Hz + no exposure frame-rate drop before settling, then locks WB/exposure/focus.
  README and deck updated. 148 tests pass (also from a fresh unzip); zip rebuilt. Not run on the robot.

## Update 2026-10-31: Amazon links, built-in mic recorder, bracket findings
- Camera to buy: Amazon UK https://www.amazon.co.uk/dp/B0F1TYFRYT (Brio 4K for Business 960-001746, £69.99 deal, sold by
  Amazon; Logitech UK redirects 960-001106 to 960-001746) + a USB-C to C cable: 1 m for the chest mount (see below;
  the 0.3 m B0BPLRJVK3 first listed here is too short). Not the "New version" 960-001718 (unchecked). Mic: use built-in.
- scripts/record_mic.py: stdlib 5 s recorder for the built-in mic multicast (flags no audio / all zeros). Tested on a
  fake local multicast only; not in g1-greeter.zip.
- No public report of a Brio (or any Logitech webcam) on a G1. Jetson evidence only (Orin NX JP6, TX2 after fw 1.0.423,
  Nano). LeRobot mounted an Arducam board on a G1 head (HF dataset lerobot/unitree-g1-hardware-modifications).
- No ready-made Brio bracket. Unitree's head brackets (xr_teleoperate Device.md, STEP files in 4 zips) hold their
  60 mm-baseline stereo board inside the top of the face opening, 2x M4x16 into the head. Brio is 102 mm wide (too wide
  for the 88/98 mm heads). The Brio's 1/4" tripod thread is under the camera body, behind its detachable clip (the
  clip has no thread; Logitech Brio 4K setup guide/FAQ).
- Gap in the procurement report: Unitree's own head stereo camera (xr_teleoperate Device.md 5.2.1/5.2.2, 125 deg,
  60 mm baseline, Taobao links only) was never compared. teleimager default head config: v4l2, binocular, 1280x480
  @30 MJPG = two 640x480 halves. Pros: official bracket (STEP), used by Unitree on G1. Cons: no UK seller found,
  exposure/WB lock unknown, 125 deg distortion; our camera.py would need a left-half crop. Bracket STEP sizes
  (vertex bbox): mount 72-75 x 108 x 33-39 mm, covers 89-91 mm wide (board ~90 mm) vs Brio 102 x 27 x 26.5 mm.
- Unitree stereo cam: xr_teleoperate README runs teleimager on PC2 (192.168.123.164). Taobao items: 60 fps
  id 941079164958 (~CNY 651-666), 30 fps id 680371983853 (~CNY 209-256); pages need a Taobao login (not read).
  G1+ ships a built-in 60 mm / 125 deg (110 H x 80 V) stereo head camera. Advice given: buy Brio now and the 30 fps
  stereo cam in parallel; keep whichever locks colour and detects at range. Software would need a left-half crop.
- Official stereo bracket tilt (from STEP hole axes): M4 clearance holes (4.5 mm) are vertical; board M2 holes have
  axis (0.652, 0, 0.758) => camera pitched ~49 deg down (teleop view of hands). With 80 deg vertical FOV the top edge is
  ~9 deg below horizontal: only legs visible at 3-5 m. Unusable for the greeter as-is, so the stereo cam loses its
  main advantage; recommendation reverted to Brio only, with a custom chest bracket (see below and 1 Nov). "98/88 mm" head names =
  M4 hole spacing (y = +/-49 vs +/-44 mm).
- Brio bracket designed for the CHEST, not the head: the face-opening "eyes" spot is the D435i's window (talk spot
  needs it). hardware/brio_chest_mount/ (CadQuery .py, .step, .stl, previews, README). Bolts to the two lower front
  M6 holes (64.5 mm apart, ~110 mm above torso origin per Unitree's about_G1 drawing). CAD checks vs unitree_ros
  torso_link_23dof_rev_1_0.STL: pads flush, >=3.3 mm clearance elsewhere, 0/3234 D435i talk-spot sight lines
  blocked. SUPERSEDED 1 Nov: that first version screwed into the clip and pointed level (see the 1 Nov update for the
  redesign). Cable for chest mount: 1 m
  CableCreation USB 3.2 Gen 2 C-to-C https://www.amazon.co.uk/dp/B0BFGSX9JR (0.3 m is too short).

## Update 2026-11-01: bracket redesign, docs, zip, Node for the anatomy skill
- Review found the 31 Oct bracket screwed into the Brio's CLIP, but the 1/4"-20 thread is under the camera body
  (Logitech Brio 4K setup guide/FAQ: remove the clip to expose it). Redesigned hardware/brio_chest_mount/: same
  riser/pads/ribs on the lower M6 pair; the shelf now carries a wedge seat tilted TILT_DEG = 20 deg up for the BARE
  camera (clip off), front/back lips 27.5 mm apart, 1/4" slot square to the seat (+/-2.5 mm play), 11 mm plastic to a
  16 mm spot face underneath. Screws: 1/4"-20 x 5/8" (sticks up 4.9 mm; washers if the camera thread is shallower);
  M6 length = 11.6 + measured depth - 1 (probably M6x18/20; M6x16 gave only 4.4 mm). 58.7 cm3, one watertight solid.
- CAD checks (scratchpad cad/check_fit2.py): pads +/-0.01 mm, >=3.33 mm clearance, lens 1.008 m up / 133 mm ahead of
  the torso origin, 0/3969 Brio view rays blocked (bracket, torso, head), 0/3234 D435i talk-spot lines blocked
  (closest 28 mm). Faces in view from 0.70 m (1.6 m high) / 0.85 m (1.75 m); bottom of view 0.70 m above floor at 3 m.
  Assumes the 640x480 mode keeps full sensor height (unverified). Not verified: Brio underside shape/thread position,
  USB-C plug space (~3 cm, socket is on the back), real holes. The independent CAD reviewer of the redesign hit a usage
  limit and did not run; a documents reviewer did.
- Code/docs: README step 1 = chest bracket + 1 m cable (no zip-tie); "head webcam" -> "chest webcam" in README,
  install.sh, cli.py, depth_spot.py, botsort_reid.yaml and the realtime SYSTEM_PROMPT ("A camera on your chest");
  deploy.sh excludes ./hardware; record_mic.py reports "Audio stopped after X s" instead of exiting when audio stops
  partway (tested on a fake loopback multicast). 148 tests pass, also from a fresh unzip. g1-greeter.zip rebuilt
  (65 files, includes scripts/record_mic.py and hardware/).
- Published: procurement report v3 (https://claude.ai/artifact/J88uJ8WEhdBfYvRk3g8Rbh: Amazon links, 1 m cable, chest
  mount section, Unitree stereo-camera row, C930e needs a new mount) and deck v28 (architecture/deploy/next/testing).
- Node for the anatomy skill: Homebrew has no bottles for macOS 14 (Tier 3); it compiled llvm/rust/node for ~8.5 h,
  then the node build left nothing (logs wiped by its cleanup). Installed nodejs 26.12.1 from conda-forge in conda env
  "node" (~/miniforge3/envs/node), symlinked node/npm/npx into ~/.local/bin. Anatomy skill smoke test passed
  (dial-indicator build + capture.mjs headless Chrome, console clean). Homebrew cleanup: llvm, rust, cmake, openssl@4,
  icu4c@79 etc. were already installed (only upgraded) or are now needed by them, so kept; the 18 formulae the node
  build newly added (python@3.15, sphinx-doc, simdjson, ...) + autoremoved libffi were uninstalled (~0.36 GB);
  brew missing is clean. /opt/homebrew/bin/python3 (3.15 since 31 Oct) is gone; shells use miniforge's python3.

## Update 2026-11-02: final Brio chest bracket (user bought the Brio 4K for Business + CableCreation CC1213 1 m C-C)
- The app restart wiped the session scratchpad (CAD venv, G1 meshes, check scripts, report/deck sources). Rebuilt:
  venv (pip cadquery trimesh scipy manifold3d matplotlib), meshes re-downloaded from unitree_ros, chest map and check
  scripts recreated. Copies of the check scripts + last output are now in this notes folder: cad_checks/.
  Run: python check_fit3.py <bracket dir> <dir with chest_map.npy + view_step.py> <stl> <torso.STL> <head.STL> <png prefix>.
- Research (3 angles + cross-check, sources: Logitech docs, Kurokesu teardown, LanOC photos, Printables 1091243 /
  745064 / 1655660 / 359083 measured): bare body 102 x 27 stadium (R13.5 ends), 26.5 deep (the "27" in the 2024
  guide is a conversion slip), underside flat across the middle ~75 mm, 65 g. 1/4" thread 12.0 mm behind the front /
  14.5 mm in front of the back face, centred L-R (+/-1); it is a thin steel plate held by tape, depth unpublished
  (~4-5 mm) -> screw only 4 mm in. USB-C centred on the back face, centre ~7 mm above the underside; the port has no
  mechanical support. Stock straight cable sticks out 50-75 mm behind. CC1213 plug size unpublished (~12.5x6.5x30-35).
  640x480 is most likely a 4:3 side crop (52 deg tall); worst case 66 deg tall. FOV control: UVC XU, cameractrls
  logitech_brio_fov (whether the Brio 4K stores it in flash is unverified; the OpenLogi report was a Brio 500).
- Changes (hardware/brio_chest_mount): slot centred THREAD_FROM_BACK=14.5 from the back stops (camera slides back
  on the slope), +/-3 mm play, 7 mm wide; GRIP = 5/8" - one 1.6 mm M6 washer - 4.0 mm = 10.28 mm; back lip split
  with a 20 mm gap for the plug; 24 mm channel through the shelf behind the seat; shelf moved forward and down
  (SHELF_D 66.7 -> 96.7, SHELF_Z 150 -> 120) so a 35 mm straight plug + ~24 mm cable bend fit while the D435i
  talk-spot lines still clear by 15 mm (sweep: forward 30 mm at z=150 left only 0.4 mm).
- Checks (check_fit3): one watertight solid 46.5 cm3, 108 x 85 x 40 mm; pads +/-0.01 mm, >=3.33 mm off the chest;
  camera block no overlap; plug 3.5 mm clear; 0 view rays blocked (52 and 66 deg tall); 0/3234 D435i lines blocked,
  closest 15 mm; lens 0.978 m up, 160 mm ahead of the torso origin; faces 1.6 m from 0.76 m, 1.75 m from 0.90 m;
  30 N bump ~2 MPa in the shelf, <1 MPa across layers. README rewritten (three-turns screw check, velcro strain
  relief through the channel, washers). Report v4 published (J88uJ8WEhdBfYvRk3g8Rbh). Deck unchanged (no numbers).

## 2026-12-29 22:00 +08: greeting on a busy open day (branch open-day-experience)
- Goal: the robot should start more conversations; fix the rules that kept it quiet.
- Done: in a crowd it still invites people who are facing it (`--crowd-pauses` = old behaviour); someone looking goes
  before someone nearer; walking straight up to it gets "Hello!" at once; one second try when there is no answer but
  the person is still near (`--no-second-try`); "Hmm, let me think" when a reply takes over 3 s (`--filler-after`);
  the pre-recorded lines can be made in the chat voice (`python -m greeter.clips --render-openrouter`, install.sh does it
  when only the OpenRouter key is set); every state change is in trace.jsonl, reply delays in events.jsonl;
  `python -m greeter.report recordings/<day>` lists missed people and reply times.
- Files: greeter/{vision,cli,clips,report}.py, greeter/dialogue/{machine,app,prompts}.py, scripts/install.sh, README.md, tests.
- Tests: first run 1 failure (an old test expected giving up after one try; updated). Second run on Hamilton: 242 passed.
- Not tried on the robot. The OpenRouter clip rendering has only run with a fake client.
- Next: robot session to check crowd, walk-up, second try and filler; then compare reports before and after.

## 2026-12-29 22:06 +08: faster and better-informed replies (branch open-day-experience)
- Goal: replies took 2-5 s, sometimes 6-7 s, and the robot knew little.
- Done: the OpenRouter backend asks the model 0.4 s into a pause and drops the answer if the visitor goes on
  (`GREETER_EARLY_S`); later sentences are made while the first plays; the first sentence is asked to be short;
  checked facts in `greeter/facts.md` + `~/.config/g1-greeter/facts.md`; prompt lines on answering first and
  remembering the chat; `python -m greeter.bench recordings/<day>` compares models on recorded turns.
- Files: greeter/backends/openrouter.py, greeter/{bench.py,facts.md}, greeter/dialogue/prompts.py, README.md, tests.
- Tests: one failure first (a limit in a new test was too tight), then 248 passed on Hamilton. All with a fake client.
- Not tried on the robot or with a real key: the real gain in reply time is not measured.
- Next: run the bench on the 9 Dec recordings, choose the model, then a robot session.

## 2026-12-29 22:12: department and course facts for the robot

- Added Computer Science building, courses, 2027-entry offers, fees and modules to `greeter/facts.md`, read from durham.ac.uk (sources in the file).
- 2027 open day and visit day dates, times and rooms are not published yet. The 2026 ones were left out so the robot does not give old times.
- Not tried on the robot.

## 2026-12-29 22:38: what other open-day robots do that this one did not

- Read: Pepper at the UTS open day (85 visitors, 179 questions: 8% about the university, most about the robot itself, 69% of
  visitors asked only 1 or 2) and two lobby robots at UW-Madison (1,021 sessions; not knowing when to speak was the
  commonest trouble).
- Fault found: the head light was green both while speaking and while listening, and turned green about 1 s before the
  microphone counted. Now blue = speaking, amber = thinking, green = your turn, only once the microphone counts.
- Added: facts about the robot itself (name, height, age, battery, language), a way to start and to keep going for quiet
  visitors (a sum, a joke), a second-try line that explains the light, `docs/stand-sign.html` (A4), and chats and visitor
  turns per chat in `greeter.report`.
- Tests: 249 on Hamilton, no failures, with a fake client. Not tried on the robot.
- Next on the robot: render the clips again (one line changed), check that the three colours are easy to tell apart.

## 2026-12-29 22:45: think, act and talk more like a person

- Ideas taken from: Social Harness (nightly review, replay before accepting a change, no narrated movements), Smart Turn and
  LiveKit (is the sentence finished?), the Furhat multi-party system (tell the model who is present).
- Done: private note after each reply, waiting for unfinished sentences, who is near and who joined with every turn, one
  remark after 7 s of quiet, rewritten "how you talk / think" in the prompt, only speakable words are spoken, invitations
  asked to differ from the last four, `greeter.review`, `greeter.bench --prompt`.
- Tests: two failures first (a label, and the held half-sentence saved too late), then 257 on Hamilton, no failures, fake client.
- Not known: whether Qwen follows the "..." and [note] rules. Check with the bench on the 9 Dec recordings before visitors.

## 2026-12-29 23:13: a voice with melody

- Goal: the voice sounded flat. Kokoro is 76th in the Artificial Analysis blind listening arena (Elo 1062); Voxtral 3.1 is 2nd (1348).
- Done: default voice is now Voxtral 3.1 `voice_590` (British); the chat model writes a cue such as {curious} before a sentence and
  `greeter/voice.py` translates it for each speech model; the first sentence plays as its sound arrives, the rest is made in one
  piece so that the melody is not cut; Kokoro takes over if the voice fails, then espeak-ng; speech is counted in the spend.
- Not chosen: ElevenLabs v4 Turbo (4th). Its docs say the default voices expire on 31 December 2026.
- Raw sound may be 16-bit or 32-bit float and the docs do not say: the format is recognised from the data (wrong = loud noise).
- `python -m greeter.voices` makes a page with the same lines in eight voices, names hidden, to choose by ear.
- Tests: two failures first (a test that did not expect the speech cost, a wrong import), then 277 on Hamilton, no failures, fake client.
- Not heard yet: needs the real key. On the robot: greeter.voices, then `python -m greeter.clips --render-openrouter`.

## 2026-12-29 23:55: waiting time per pause, and a coin for quiet moments

- `greeter/waiting.py`: `GREETER_WAIT=learned` sets how long to wait in each pause (0.35 to 1.55 s) from the pause pattern of the
  turn, no words needed. 40 small trees trained on the ICSI Meeting Corpus, 19 KB, plain Python. Default stays the fixed 0.8 s;
  the learned time is then only logged (`waited`), so a normal session already shows what it would have done.
- `--coin`: at each quiet moment draws "speak" or "wait" (50/50), logged before acting; at most two remarks into one silence.
  Visitors' questions are always answered. `GREETER_WAIT=coin` draws fixed or learned for each turn. `greeter.coin` makes the table.
- Both are off by default. No new robot motion.
- Tests: one failure first (hidden macOS files in the copy on Hamilton, not the code), then 288, no failures, fake client.
- Not tried on the robot. Next: one session with the default, read `waited` in events.jsonl, then try `learned`.

## 2026-12-30 00:12: the waiting rule now asks "will anybody speak?"

- Why: a rule that only asks "has this person finished?" starts just before a friend speaks. In a group most turns pass to another
  person. `GREETER_WAIT=learned` now asks at every 0.1 s of a pause whether *anybody* will start within a second.
- Waits 0.2 to 1.6 s, 60 small trees, 27 KB, about 0.3 ms, still no words. It waits longer after long turns, so a clear
  question can get a slower answer than today: compare with `GREETER_WAIT=coin` before making it the default.
- Default unchanged (fixed 0.8 s, learned time only logged). Tests: 288, no failures, fake client. Not tried on the robot.

## 2026-12-31 00:32: quiet when visitors talk to each other, and an information point

- Goal: the robot answered everything it heard and called people over; at an information point both look silly.
- Asides: with several people near, the model may answer PASS. Then no answer, no "let me think", no remark, no goodbye. What they
  said goes into the next answer. One person alone is always answered. `GREETER_PASS=0` switches it off.
- `--point`: calls nobody over, green light for whoever stands in front, one hello after 2.5 s of silence, ready again 0.3 s after a chat.
  `greeter/today.py` reads the day's programme; "on now" and "in 12 minutes" are worked out in code. `greeter/clock.py`: UK time
  from the internet (the robot's clock was 8 minutes slow in November).
- Listens while it thinks: before, whatever a visitor said while the model was working was lost.
- Also fixed: "we have to go to the talk, where is it?" was taken as a goodbye; in a loud hall a turn never ended (the threshold now
  follows the noise); time limits cut into somebody's sentence; the robot could hear its own recorded lines.
- 16 first sentences of common answers are recorded beforehand (`READY` in `greeter/clips.py`).
- Tests: first run 7 failures. Five were a real fault (the word PASS would have been spoken), two were old counts of recorded lines.
  Then two new tests that fed no sound or picture for seconds; corrected. Now 325, no failures, fake client.
- **Not tried on the robot or with the real model.** Whether the model judges "not for me" well is unknown: `greeter.bench --group`
  on the 9 December recordings first. Steps for the half day: `docs/ROBOT-DAY.md`.

## 2026-12-31 01:08: the three common questions, and a day that analyses itself

- Goal: answer what visitors ask most (can I get in, a normal week, jobs) like a person, and let the team only record.
- `greeter/facts.md`: week, coding, exams and placement from Durham's teaching handbook 2026/27 (read page by page). Taken out because
  sources differ: in which year data science and graphics are taught. Admissions test: none for
  Computer Science (UAT-UK Course List 2027 Entry; Durham Admissions Policy 2026/27). First I had not found this and the robot said it
  did not know; corrected the same night.
- `prompts.py`: how to answer the three (one fitting part, never "you will get in", ask back once, talk to parent and child). Before, one
  line told the model it does not know the offers although the facts give them; corrected. When people go quiet it may offer one of the three.
- `clips.py`: seven more first answers recorded beforehand (42 sentences in all; render them again on the robot).
- `greeter/day.py` and `scripts/collect.py`: copy, check and one page per day, without notes by hand. The settings file with the key is never copied.
- Tests: 342 in all. First run: 341 passed, one failed because the test itself read a folder as a file; corrected and run again.
- **Not tried on the robot or with the real model.**

## 2026-12-31 01:40: one command at the robot

- Goal: usable the moment the cable is in. Read the whole set-up again (session notes, scripts, guides) and looked for what would stop us.
- Found and fixed: recordings used the robot's own date (UTC+8), so everything after 16:00 in Durham landed in "tomorrow" and the
  day's page would have been cut in two; tests had only ever run on Python 3.10 while the robot has 3.8 (the program is fine there, four
  tests were not); an old Kokoro voice in the settings file would have kept the flat voice; a greeter left running holds the camera;
  Ctrl-C twice would have ended the script before the recordings were copied.
- `robot-session.sh --point`: shares the laptop's internet if the robot has none, 10-second distance check, list of things to say on the
  screen, laptop kept awake, one file for Claude at the end. `--again`: straight to the information point.
- `tests/test_session.py` runs the script from start to end on Linux with a folder in place of the robot.
- Tests: first run of the new tests 3 failures (a missing unit, an old python3 on Hamilton, a wrong "connection lost"); now 349 on Python 3.10
  and 343 on 3.8 (Gemini and the offline models are not made for 3.8), no failures, fake client.
- **Not tried on the robot or with the real model.**

## 2026-12-31 02:10: helping once with something it overheard

- Why (user's idea): one visitor asks another where a talk is, the other says "no idea", and the robot stands there, knows it and stays
  silent. A person would help. People do this in three cases only: the one who was asked says nothing, does not know, or struggles; not
  straight after the question, and then with the answer and little else (Stivers and Robinson 2006, *Language in Society* 35, read in full).
- The model has two new words besides PASS. JOIN: the other does not know, say "Sorry, I overheard." and the fact now. WAIT: they have only just been
  asked, or are still trying; the sentence is made ready and said after about 3 s of silence, dropped as soon as somebody speaks or they leave.
- Limits in code: only when several people are near, once per group (again after 2 minutes, or when everybody has left), then no remark and
  no goodbye. Limits only in the prompt: checked facts and today's programme only, nothing private. `GREETER_JOIN=0` switches it off.
- Also changed: before, the robot was told to answer "a question nobody else there would know". That cut in before the friend could.
- Tests found two faults: JOIN was never recognised (the check for a half-written word held it back for ever), and the day's page left the new events
  out. Both corrected. One old test failed once on Python 3.8 (no file for Claude at the end) and passed 8 of 8 when repeated; likely cause: a second Ctrl-C
  during the packing. The script now ignores Ctrl-C from there on.
- 387 tests on Python 3.10, 381 on 3.8, fake client. **Not tried on the robot or with the real model:** whether the model picks JOIN and WAIT
  well is unknown. Try `python -m greeter.bench ... --group` first; three lines for it are in `docs/ROBOT-DAY.md`.

## 2026-12-31 02:25: a fresh review before the first robot day

A second reader went through everything since 9 December, without knowing what we expected. Eight faults, all checked in the code and corrected:

1. "I can see you" and "you'll have to go up the stairs" counted as a goodbye and ended the chat.
2. After a goodbye the light was green for 6 s while the robot did not listen. Now white, and for 4 s only.
3. The 4-minute limit could cut the robot off or drop a question just asked. It now waits up to 15 s for the answer.
4. "Let me think" could be said into two visitors' own conversation. Not said any more when several people are near, also not when they did ask the robot
   (the amber light still shows that it is thinking).
5. A friend's short answer, given while the model was still thinking, did not stop the robot from "helping". The wait now starts again.
6. Three failed turns (a short Wi-Fi drop) switched the model off until a restart. After 30 s the next visit tries again. A dead key or no credit is still for good.
7. A cough of exactly 0.25 s counted as a visitor who never stops talking.
8. Live page: each tab holds 4 connections and a browser allows about 6. In Chrome the old page showed no head-camera pictures in the second tab and did not open
   a third. Now the newest tab is live, the older ones say so, and a click there takes it back.

- Tests: 401 on Python 3.10, 395 on 3.8, fake client; the tabs in real Chrome with a stand-in server. **Still not on the robot or with the real model.**

## 2026-12-31 10:34: a notebook of mistakes, and learning from it at little cost

- Goal (user): when it fails, collect the mistakes, analyse them and improve, with as little human work as possible; spend as little of the lab's OpenRouter credit as possible.
- `greeter/mistakes.py`: finds mistakes from what visitors do ("no, I meant", "what?", the same question again), broken rules and failures. `collect.py` writes `recordings/MISTAKES.md`.
  A wrong answer nobody objected to is not found.
- `greeter/learn.py --offline`, on the robot after every session: two waiting times, small steps, fixed limits, no model.
- `greeter/learn.py`, on the Mac: Claude (the user's own login, `claude -p`) writes at most 3 rules; the robot's own model hears the recorded turns again with and without each;
  only rules that help and spoil nothing are shown, y or n. Approved rules go to `greeter/lessons.md` and reach the robot with the program.
- First version called Claude through OpenRouter; taken out the same day, because the lab pays for that.
- Failed answers are now written into the visit's log (before, they were lost), and every event has its place in `mic.wav`. The day's page shows the OpenRouter cost.
- `robot-session.sh`: the cheap voice (Kokoro) is now the default for tests; `--best-voice` (Voxtral) for visitors.
- Files: the above, `prompts.py`, `bench.py`, `day.py`, `review.py`, `recorder.py`, `app.py`, `openrouter.py`, `start.sh`, tests.
- Tests: 449 on Python 3.10, 443 on 3.8, no failures, fake client. One real call to Claude through the login worked. **Not tried on the robot, nor with real recordings.**
- Next: a way to bring recordings from the lab laptop to the Mac by itself (user decides where they are kept).

## 2026-12-31 10:43: the same recordings on the lab laptop and on the Mac

- `scripts/logs.py`: after each session the laptop pushes words, sound (FLAC) and pictures to the branch `logs`; `greeter.learn` on the Mac fetches them first. Video stays on the laptop.
  It sends nothing while a stranger can see the repository. Tried here: with the repository public, it refused.
- `scripts/link-github.sh`: once on the laptop, a key for this one repository.
- Fault found by a test: file times were used to see what is new, but git does not keep them. Contents are compared now.
- Tests: whole suite run, then the last fix and the one failure (a folder missing in the test copy) run again: no failures on 3.10 and 3.8. **Not tried on the lab laptop.**
- Next: key on the laptop, then the repository becomes private, then the research repositories move in.

## 2026-12-31 10:49: reminder to connect the lab laptop

- The user is at home without the laptop. The key is now step 0 of `docs/ROBOT-DAY.md`, on top of `docs/TODO.md`, in `HANDOVER.md`, and `robot-session.sh` shows a reminder until it is done.

## 2026-12-31 11:02: faults found by a review of "chest or head"

- A move was forgotten if the cameras (menu 1) were opened first, or in the long session. Now the robot remembers it until step 10 has looked; step 10 comes before the trials.
- A place not measured yet used the old `GREETER_DIST_K`, not the other place's newer number.
- With the webcam on the head, children and seated people lost their distance close up (shoulders below the picture) and got no hello. Now the eyes give the distance (geometry only, no real pictures).
- It said "the camera on my chest" also with the webcam on the head. The tilt advice no longer calls a short tester's view wrong, and says what "n" means.
- A second Ctrl-C at the end no longer stops the look at the settings (`greeter.learn --offline`).
- Files: `robot-session.sh`, `cli.py`, `vision.py`, `clips.py`, `facts.md`, `tests/test_session_mount.py`, `tests/test_chest_demo.py`. Tests: 460 on Python 3.10, 456 on 3.8, no failures. **Not tried on the robot.**

## 2026-12-31 13:20: one icon and a control page for the lab laptop

- Asked for by the user: click an icon, everything by buttons, beautiful, on Ubuntu at once. `bash start.sh` puts the icon "G1 robot" on the desktop; `panel/server.py` (only the Python of Ubuntu,
  only 127.0.0.1) runs the same `robot-session.sh` in a hidden terminal and turns its questions into buttons. The robot's password goes straight to `ssh`; it is not kept, shown or logged (tested).
- The picture is a render of Unitree's own model (BSD-3): dark = not found, lit = connected. The live page has the same look. Font Archivo (OFL), served locally.
- A crash of the greeter now has a line in the summary and its own screen; before, the session ended as if all was well.
- Other programs add a tab with `~/<folder>/g1-panel.json`.
- Files: `panel/`, `start.sh`, `scripts/robot-session.sh`, `scripts/live-view.sh`, `greeter/robot/live.html`, `liveview.py`, `cli.py` (cameras only: Ctrl-C is a normal end), `tests/test_panel.py`, `tests/browser/`, `.github/workflows/ubuntu.yml`.
- **Not tried on the lab laptop, with the robot, or with real cameras.**

## 2026-12-31 13:35: the control page after a fresh review

- Three fresh readers (looks, first day of a new person, real Ubuntu) found faults that the tests had missed. The important ones, all fixed:
  - **Stop did nothing when the page was opened with the icon**: `nohup ... &` hands on ignored signals. The child now resets them, and the tests open the page the way the icon does.
  - **Stop during the set-up let the robot open by itself**: the questions were answered with their defaults. Before the robot talks, Stop now ends everything (hang-up); once it talks, Stop is Ctrl-C, the session is saved and copied. A second click repeats it; after 90 s everything is ended.
  - A wrong robot password left the page waiting. It is now said and asked again.
  - What the person must do ("Stand on the 2 m mark, facing the robot") is shown so large that it can be read from there.
  - `FAIL` lines of the self-test were hidden. They are shown.
  - After a failed copy the page said that everything was saved. It now says that the recordings are still on the robot and offers "Copy them now" (`robot-session.sh --copy`).
  - A firewall on the laptop can keep the robot's voice from the laptop's loudspeaker; one question opens it, for the robot's network only.
- A fourth reader (code) used a real mouse and found six more, all fixed:
  - **Most of the Start button took no clicks**: the soft light behind the robot lay on top of it. The browser tests had not noticed, because they clicked with `element.click()`. They now use a real mouse and check at three window sizes that nothing lies on a button.
  - A double click on an answer also answered the next question. For 0.6 s after the page has changed, clicks do nothing; the top line with Stop always works.
  - The page after a program could be that of the program before, when both had written the same number of lines.
  - After a stop during the copying it said "Everything is saved". It says that only when the script has noted the copy.
  - The page restarts itself after an update; a program started in that second was lost for Stop. It no longer restarts while something runs.
  - Git or an SSH key asking for a password was shown as "The password of the robot". Git does not ask any more, and only the robot's own question carries the robot's name.
- Two more readers tried every finding again on the new version and found three small rests, also fixed (Details over a question, the instructions of the walking test, the seconds while it looks at you).
- New script lines that the page reads: `>>> now: ...` (what the person must do), `>>> open: ...` (it talks now).
- Tests also run in Firefox (`tests/browser/firefox.mjs`), the browser of the lab laptop, on real Ubuntu 22.04 and 24.04.
- **Not tried on the lab laptop, with the robot, or with real cameras.**
- The first day is now one line in the terminal (`docs/ROBOT-DAY.md`, step 0); everything after it is a button, also the GitHub key. On real Ubuntu that line runs word for word on a clean
  machine and on one with an old copy (job `first-day`).
- Three readers (a newcomer, the study, the code) and two checkers went through it once more: 27 points, all real. The important ones: the page and the guide now say that after L2 + B the robot goes soft and falls, so
  it sits or hangs on the gantry and somebody holds it first; a laptop that is new here is told its fixed address (192.168.123.99); a pulled cable says "The robot does not answer" in place of an empty page; a silent
  laptop and a robot without internet get a second try; a set-up that was stopped half way is not taken for finished; the laptop's loudspeaker program listens only on the robot's cable; recordings of another program
  in this folder are never copied to the robot.
- The robot's cable may now go into any network port, also on a new laptop: `robot-session.sh` step 1 sees a cable in a port that is not set up, asks once "Does it go to the robot?" and then moves the connection `g1`
  there or makes it. Never asked about: Wi-Fi, a port that gives the internet, an empty port. A wrong Yes is put back when no robot answers there, also after Stop. Tested with the real NetworkManager on Ubuntu 22.04 and 24.04 (`tests/test_cable_real.py`, job `cable`): new laptop, other port
  and back, cable out and in, restart, "No". 22.04 showed a fault that stand-ins had not: an empty port can keep the robot's address.

## 2027-01-01: guide and to-do list
- `docs/g1-robot-session.html`: every command carries a coloured label LAPTOP, ROBOT or MAC, with a table that shows how to tell them apart; new step for a robot without a router (internet over the cable, the same commands as `share_internet` in `robot-session.sh`); new box "Without an API key". Read in Chrome, commands not run on the robot again. The public website shows it only after the merge into `main`.
- `docs/TODO.md` holds only what is open now; the old list is `notes/build/todo-nov-dec-2026.md`.
- Release v0.8 with head arch v3; the zips of v0.6 and v0.7, whose arch is 44 mm too short, are removed.
- Open Day for colleagues: one button, one light, also on a phone; `/health` on the robot; `docs/OPEN-DAY.md`. Clicked through in Chrome with stand-ins; not on the robot.
- Control page: a program of `g1-panel.json` can be a guide (`steps`, big words, a clock, a last page that says what to do); its Stop needs two clicks while the clock runs.
- Found while writing the Open Day trial: after a loose cable the webcam and its microphone never came back. Both now open themselves again. Head light weak white while it cannot serve; seven guided tests for the day before. Stand-ins only, not on the robot.
- "Report a problem": one file with all that helps to find a fault. Four readers and four checkers went through it and through the practice of the study: 31 points, 30 real, all repaired. The important ones: while somebody typed in the report, a question of the program that came meanwhile got
  the letters (a space pressed "Yes"); after "Try again" the report no longer held the run that had failed; a fault at noon was cut away by the evening; "Its program answers: yes" for a program that hangs; on a 1366 px screen "Really stop? Click again" was cut off; my new tests had overwritten `tests/test_report.py` (restored before any commit).
- The practice icon on the user's Mac had shown a copy of 31 December for two days. It now gets every pushed version by itself (`panel/practice/`), and the page says which version it is. Clicked through in Chrome: Open Day, report, Stop, study tab.
- Two readers and two checkers on the self-updating icon: nine faults, all repaired, each with a test. A mistake in the starter itself would have locked the icon for ever (it now starts a copy that has already worked); "Practise" opened the wrong page when Terminal was not running yet; an update took away a report that somebody was writing; a run ended when its window was hidden for 10 minutes; without GitHub the page still said "Newest program"; a report from the practice did not say that there was no robot.
