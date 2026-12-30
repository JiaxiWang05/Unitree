# Test plan: finish before 5 December

Written on 12 November 2026 (Thursday). The deadline, 5 December, is a Saturday, so the last robot session is on 3 December, with one day to spare.

There are four robot sessions of 1.5–2.5 hours each. Every step has a "pass if" column; tick the boxes when done. The commands are on the
[commands page](https://jiaxiwang05.github.io/Unitree/g1-lab-commands.html) and the
[robot session page](https://jiaxiwang05.github.io/Unitree/g1-robot-session.html), ready to copy.

Safety: whenever the robot is powered, somebody holds the remote. In an emergency press **L2 + B** (damping). In sessions 1 and 2 the robot hangs on the gantry the whole time and does not move.

## Start now (before 15 November)

These involve waiting. If they are late, they block the whole plan.

- [ ] **OpenAI API credit**: register at platform.openai.com, add credit and create a key. Needed for session 2. If the department is to pay, apply now.
- [ ] **Network for the open day**: the robot now goes online through the lab Ubuntu computer, which will not be there on the open day. Get a portable 4G/5G router with a data SIM, or confirm that a phone hotspot will do. It must be tested in session 3.
- [ ] **Print the trial feet of the head arch**: `hardware/helmet_ring_mount/trial_feet_plate.stl`, PLA.
- [ ] **Buy the head arch parts**: 2 M5×25 thumb screws, 2 M5 lock nuts, 4 M3×12 screws with nuts, 1 ¼"-20 × 5/8" screw, 1 M6 washer, 3 mm adhesive EVA foam, cable ties.
- [ ] **Check that the Brio and the 1 m USB-C cable have arrived**.
- [ ] **Risk assessment**: update it before the robot stands or walks among visitors. It must be approved before session 3.
- [ ] **Find people**: sessions 2, 3 and 4 each need 1–2 students to play visitors.

Code that Claude had to change before session 1 (finished on 12 November, 174 tests pass; none of it has run on the robot yet):

- [x] `install.sh` installs `sounddevice` and the setup script installs `libportaudio2`, which the webcam's microphone needs
- [x] Without an API key the program exits before it opens the camera, so the service no longer restarts again and again
- [x] `--scripted` mode and the speaker test speak with a voice made on the robot itself (espeak-ng, sounds rather mechanical) instead of beeps
- [x] The library path is set automatically when commands are run by hand

## Session 1: install the program, test the hardware (16–20 November, no API key needed)

The robot hangs on the gantry. The camera is stuck on top of the head with Blu Tack, and the cable is held with tape.

| # | Do | Pass if |
|---|---|---|
| 1.1 | Switch on; on Ubuntu run `ssh unitree@192.168.123.164` | You can log in |
| 1.2 | Login without a password (commands page, step 6) | `ssh ... hostname` no longer asks for a password |
| 1.3 | The robot goes online through Ubuntu (step 7; the first command runs on **Ubuntu**) | Both pings work; `date` shows the right time |
| 1.4 | Setup script (step 8); press Enter at the API key | It ends with `tell Claude: the robot is ready` |
| 1.5 | Install the program (step 9), `--no-service` | Only `OPENAI_API_KEY is empty` is left to do at the end |
| 1.6 | Self-test with speaker (step 10) | camera, yolo and robot sdk are PASS; **you hear the robot's speaker say "Hello! Lovely to meet you."** (mechanical voice) |
| 1.7 | Copy the exact text of the `depth` line | PASS is best; WARN is acceptable, but send the exact text to Claude |
| 1.8 | Record the built-in microphone again (`record_mic.py`) | Note the result. If it is still all 0, use the webcam microphone |
| 1.9 | List the devices with `.venv/bin/python -m sounddevice`; add the line `GREETER_MIC_DEVICE=webcam` to `~/.config/g1-greeter/greeter.env` (use part of the camera's name in the list); run the self-test again | `mic` is PASS. If it shows clipping, lower the recording volume |
| 1.10 | Take a test photo | It looks straight ahead, and a person at 1.5–2 m is in it from head to waist |
| 1.11 | Tape the floor: talk spot and marks at 1, 2 and 3 m | Measured from directly below the robot |
| 1.12 | `greeter.robot.calibrate`, standing at 1, 2 and 3 m in turn | The numbers follow; `spot occupied` appears when you step into the talk spot |
| 1.13 | `calibrate --stand-at 1 2 3` | The last line is `GREETER_DIST_K=… saved` |
| 1.14 | Go through a full visit with `--scripted` | The light changes, it says "Hey there! Come and say hi!", answers "Thank you!" after you speak, and says goodbye after 15 seconds of silence |

After session 1 we know whether the speaker works, whether the depth camera can be used, and which microphone to use. These three things decide what comes next.

## Session 2: real conversation (23–27 November, needs the API key and 1–2 students)

The robot still hangs or sits.

| # | Do | Pass if |
|---|---|---|
| 2.1 | Run `scripts/set-api-key.sh` on the Mac or Ubuntu and type the key yourself | It says the key is saved |
| 2.2 | Install the program again, this time without `--no-service` | The self-test is all PASS; the voice clips are made; the service is running |
| 2.3 | Normal visit: walk to 1.5–2 m and face it | It invites you by naming something you wear or carry, chats for a few rounds, and ends after you say bye |
| 2.4 | Listen to the voice | You can understand it from 1 m; it understands speech at normal volume |
| 2.5 | Talk for 25 seconds without stopping | It politely cuts in after about 20 seconds |
| 2.6 | Take turns for a full 90 seconds | It wraps up and says goodbye by itself, and says nothing more |
| 2.7 | Two people ask different questions at once | It answers the one it understood, then invites the other person to speak |
| 2.8 | Ask about fees and how much coursework counts | It gives no numbers and sends you to the staff at the stand |
| 2.9 | Echo test: `GREETER_DUPLEX=1`, everybody silent while it speaks | It can finish two sentences. If it stops itself halfway, set it back to 0 |
| 2.10 | Check the cost | Note what this test cost and estimate the cost of the open day |
| 2.11 | Save the log: `journalctl --user -u g1-greeter --since today > ~/g1-greeter/today.log` | The file is sent to Claude for tuning |

## Session 3: standing, venue network, head arch (30 November – 2 December)

Needs an approved risk assessment, two people (one only for the remote), and the router or hotspot for the venue.

| # | Do | Pass if |
|---|---|---|
| 3.1 | Connect the robot to the venue router or hotspot (run the setup script again) and **unplug the cable** | openai is PASS in the self-test |
| 3.2 | Switch off and on again, touch nothing | The service starts by itself and can greet within 2 minutes |
| 3.3 | Make it stand with the remote and calibrate the distance again | At standing height the distances match the marks |
| 3.4 | 3 normal visits while it stands | All 3 run to the end |
| 3.5 | Compare the two cameras: `greeter.spot_compare` | Note the percentage of agreement and send it to Claude |
| 3.6 | Trial-fit the feet of the head arch | Both feet hold on the lifting rings; note if the rings turn or wobble |
| 3.7 | If the head arch is ready: fit the Brio, run the self-test and distance calibration again | camera and depth are both PASS |
| 3.8 | Walking mode (`GREETER_ROAM=1`): one person walks it a few steps with the remote and stops | It invites nobody while walking, starts again after standing for 1.5 seconds, and says goodbye if walked away during a chat |
| 3.9 | Try the router in several places | You find a place with a stable signal |

If the head arch is not printed in time, skip 3.6 and 3.7 and put the camera on the chest bracket (already printed). Do not use Blu Tack for standing or walking.

## Session 4: rehearsal (3 December)

Go through everything once as on the open day.

| # | Do | Pass if |
|---|---|---|
| 4.1 | Start from switched off: switch on, stand up, join the venue network, without touching the computer | It starts waiting for visitors by itself |
| 4.2 | Run for 45 minutes without a break while students visit in turn, at least 15 visits | It never hangs and needs no restart; note the time of every failure |
| 4.3 | Change the battery once in the middle | It recovers by itself after switching on again |
| 4.4 | Cut the network for 1 minute in the middle, then restore it | It uses the backup lines while offline and is normal again afterwards |
| 4.5 | Note how long the battery lasts | You know how many batteries to bring on the open day |
| 4.6 | Save the log and recordings, and back up the robot again | The files are copied to a USB stick |

4 December is spare: fix the problems found in the rehearsal and test once more. **No code changes after 4 December.**

## If time runs short, drop things in this order

1. Head arch (use the chest bracket)
2. Walking mode (the robot only stands)
3. Echo test (keep the default: it does not listen while it speaks)
4. Comparing the two cameras

Do not drop: 1.6 speaker, 1.9 microphone, 2.3 normal visit, 2.8 fees question, 3.1 venue network, 3.2 start at boot, 4.2 long run.

## At the end of each session

- Tell Claude what passed, what did not, and roughly at what time
- Send the log file
- Switch off chat_go, L2 + B, switch off the battery, switch off the remote
