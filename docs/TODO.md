# To do

Only what is open now (1 January 2027). Findings of the sessions in November and December: [old list](../notes/build/todo-nov-dec-2026.md).
Nothing changed since 9 December has run on the robot yet.

## 1. Next visit to the lab, first thing (5 minutes, no robot)

- [ ] Connect the Ubuntu laptop to GitHub: [ROBOT-DAY.md](ROBOT-DAY.md), step 0. Then tell Claude "好了".
- [ ] Then Claude: pages for the website moved, this repository private, `g1-ghost-greeting` moved in (list in [HANDOVER.md](../HANDOVER.md)).

Do not restart that laptop into a new kernel: in November its graphics driver would not build for 7.0.0-30. Nobody has noted that it is repaired.

## 2. Next robot day: what only the robot can show

Guide: [ROBOT-DAY.md](ROBOT-DAY.md). Charge the robot first.

- [ ] The control page finds the robot, sets everything up and starts it.
- [ ] The tab **Open Day**, button **Try it the day before**: all seven tests ([OPEN-DAY.md](OPEN-DAY.md)). Tests 3 and 4 are new in the robot's program: the webcam's picture and sound must come back by themselves after the cable was out.
- [ ] While that cable is out: the head light is a weak white, not green. Too bright or too dark? It is `"paused"` in `greeter/dialogue/app.py`.
- [ ] Click **Report a problem** once while it talks: the robot goes on, and the file is on the Desktop. Give that file to Claude.
- [ ] The first sound comes within about 2 s with the new voice; the ready sentences play at once.
- [ ] The light turns green within 1.8 m, and the three colours are easy to tell apart.
- [ ] One person alone can chat with it.
- [ ] It stays quiet when two people talk to each other, and answers when they turn back to it.
- [ ] One asks, the other says "no idea": it helps once. It stays quiet when the other one answers.
- [ ] It does not hear its own voice from the loudspeaker.
- [ ] The distance is measured again (the number of 2 December was wrong).
- [ ] The laptop's internet is shared from the page, if the robot is not in the Wi-Fi by itself.

## 3. Head arch for the webcam

Files and parts list: [`hardware/helmet_ring_mount`](../hardware/helmet_ring_mount/README.md). **Version 3 only;** files from before 31 December 2026 are 44 mm too short.
The right trial plate is 35 × 92 mm in the slicer (old: 35 × 63 mm).

- [ ] Print `trial_feet_plate.stl` in PLA and try the two feet on the shoulder rings. Do the rings swivel or wobble?
- [ ] Measure from the top of a ring to the top of the head: 175 mm. More than 2 mm off: do not print the arch yet.
- [ ] If both fit: print `helmet_crown.stl`, `helmet_foot_left.stl` and `helmet_foot_right.stl` in PETG; buy the screws, nuts and foam of the parts list.
- [ ] After fitting, choose "head" on the control page and measure the distance. The arch sits on the rings of the gantry: take it off before hanging the robot.

## 4. Before the robot walks among visitors (`--roam`)

- [ ] On the gantry: SELECT + UP, DOWN and LEFT do nothing to the robot itself, and the log shows them.
- [ ] Walk detection: standing, stepping on the spot, walking slowly.
- [ ] On the floor with somebody beside it: walk, stop near a team member, see whether it invites them; listen to the noise of the legs in the recording.
- [ ] Update the risk assessment.

## 5. Not solved, or nobody has noted that it was done

- [ ] The robot's own loudspeaker is broken. Was the [repair report](../notes/build/speaker-fault-report.md) sent? Until then: USB speaker or the laptop.
- [ ] The robot's own microphone sends only silence. Until then: the Brio's.
- [ ] The ReSpeaker was not seen by any computer. Try it with a cable that carries data.

## Safety

- Emergency: **L2 + B**. The robot goes soft and falls: somebody holds it, or it hangs on the gantry. L1 + L2 only switches the voice mode.
- Never put the robot's password or an API key in this repository.
- Never run `apt upgrade` or `apt autoremove` on the robot.
