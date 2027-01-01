# Robot day: you talk to it, the rest runs by itself

Nothing changed since 29 December has run on the robot yet; it has only been tested with stand-ins.
Safety: somebody holds the remote all the time. Emergency: **L2 + B**. The robot then goes soft and falls:
somebody stands next to it and holds it, or it hangs on the gantry. The program never moves the robot.

**These tests only check that the program works well.**

## Before you go

- [ ] Robot charged (on 9 December it went down to 5%), remote with you, a spare battery if there is one.
- [ ] USB speaker (the robot's own is faulty). Without one the laptop's speakers are used.
- [ ] Network cable from the robot to the lab's Ubuntu laptop. Brio on the chest bracket or on the head, plugged in behind the robot's neck.
- [ ] Unitree app: Device > Data > Audio > Voice assistant on **wake-up mode**, or the head light does not change colour.
      In the same app: Device > Service Status > **chat_go off**, or Unitree's own assistant can answer visitors.
- [ ] At least two people to stand there and chat.

## 0. Once, on the next visit: one line, then connect the laptop to GitHub (5 minutes, before anything else)

The robot is not needed for this. On the lab's Ubuntu laptop, with internet, open a terminal (Ctrl + Alt + T) and paste:

```
[ -d ~/Unitree ] || git clone https://github.com/JiaxiWang05/Unitree ~/Unitree
cd ~/Unitree && git fetch && git switch open-day-experience && git pull && bash start.sh
```

The control page opens. This was the last time that a terminal is needed.

- [ ] On the page, bottom left: click **GitHub, Connect once**. Copy the key, open GitHub, paste it, tick **Allow write access**, save, click **It is saved**.
- [ ] The page says that this laptop can get the program and save its recordings.
- [ ] Tell Claude on the Mac: "the laptop is connected". Claude then makes the repository private and moves the research repository in. **Not before**: without the key
      the laptop could no longer get the program. After that click **Update** once: the tab **Study** appears.

From then on every session sends its recordings by itself, and the Mac has the same files. Until then they stay on the laptop.

## 1. Every day: one icon

Click the icon **G1 robot** on the desktop, or just log in: the page opens by itself (the button "At login" switches that off). If Ubuntu does not start it, right-click the icon once: **Allow Launching**.

![The control page](img/control-page.webp)

1. The robot in the picture is dark until the laptop finds the real one. Then the light goes on and the page says **Ready**.
2. Click the place of the webcam on the picture: head or chest. Nothing else has to be set.
3. **Only the cameras** first: both real cameras, live. Is everybody in the picture, from head to hips? Then **Stop**, **Home**.
4. **Start**. The first start of a day sets everything up, later starts go straight to talking; the page knows which.
5. The live page comes by itself when the robot runs. **Stop** ends it and copies the recordings; before it talks, Stop just ends the set-up. **See the results** shows the day.

The cameras are plugged into the robot, so the robot must be on (it takes 1 to 2 minutes) and the cable in.
**Real visitors today** and **Save a video of every visit** are off again every morning.
Without the page: `bash start.sh --text` is the old menu in the terminal, `bash scripts/robot-session.sh --point` the bare script.

| It asks | You do |
|---|---|
| The robot's password | Type it, at every start (only here) |
| Does the cable go to the robot? (only a new port) | **Yes** only for the cable of the robot, **No** for any other. Wrong answer: **Stop**, **Home**, **Start** |
| Did you hear it? | Yes or No. If the USB speaker is silent it changes to the laptop |
| Stand 1.5 m away | Click Continue and do what the page says in big letters: two big steps away, look at the robot, about 20 seconds. It then says whether the webcam looks at the right height or which way to tilt it |

It asks more only when something is wrong. Yes is right for these: no internet on the robot (it uses the laptop's), distance not right (measure again, one minute).

By itself: waits for the robot, stops a program left running, installs the new one, finds the speaker, checks itself, prepares 43 sentences,
reads today's programme, copies the recordings to the laptop every minute.

| Problem | What to do |
|---|---|
| `git switch` says there are local changes | `git clone -b open-day-experience https://github.com/JiaxiWang05/Unitree ~/Unitree-point`, then `bash ~/Unitree-point/start.sh` |
| No OPENROUTER_API_KEY | `bash scripts/set-api-key.sh unitree@192.168.123.164 OPENROUTER_API_KEY`, and type it yourself |
| Back to the earlier version | `git switch main`, then `bash scripts/robot-session.sh` |

Programme: fill in `docs/today-template.csv` and save it on the robot as `~/.config/g1-greeter/today.csv`. Without it the robot says it
does not know today's programme.

**Open Day:** the tab "Open Day" is for colleagues who do not know the program: one button, then one light. Their page: [OPEN-DAY.md](OPEN-DAY.md).

**Other people in the lab** can use it on this laptop at once: same icon, nothing to install, no account. They need the robot's password (ask the
person who looks after the robot), the remote in somebody's hand (**L2 + B** = emergency), and the cable from the robot in this laptop.
On another Ubuntu laptop the two lines of step 0 do the same, as long as the repository is public. A new Ubuntu has no git: first `sudo apt update && sudo apt install -y git`.

**The cable** can go into any network port of the laptop. A port that is used for the first time: click **Start**, it asks once "Does it go to the robot?".
**Yes** sets the port up (address 192.168.123.99) and from then on the page finds the robot by itself; if no robot answers there, everything is put back.
It never asks about a port that gives this laptop its internet. A port of the robot gives no internet from the wall any more; to change that,
`nmcli con delete g1` in a terminal and restart the laptop.

## 2. The live page: what it sees, thinks and does, and why

- **Left:** the webcam with the people it found; below it the head camera, as depth (green = somebody on the talk spot) and in colour.
- **Middle:** what it is doing now, why, and what it is waiting for before each next step, with the values it has and needs.
- **Right:** what it heard, the language model's private note, what it said. The note is the model's own words, not proof of its true reasons.
- **Bottom:** the last 60 seconds.

## 3. Optional: test it on old recordings first (15 minutes, uses some OpenRouter credit)

On the robot (`ssh unitree@192.168.123.164`, `cd ~/g1-greeter`):

```
.venv/bin/python -m greeter.bench recordings/2026-12-09 --turns 10
.venv/bin/python -m greeter.bench recordings/2026-12-09 --turns 0 --group --models qwen/qwen3.8-omni-flash
```

The first shows the median time to the first sound; the goal is under 2 seconds. In the second, check that sentences marked "not for me"
were really not for the robot.

## 4. Walk up and talk (60 minutes)

Each line three times. **Write nothing down**: sound, times and every sentence are saved.

| Do this | What should happen | Who checks |
|---|---|---|
| Walk past, 3 m away | It says nothing | by itself |
| Come to 1 m and look at it | The light turns green | you: the light |
| Stand there, silent, for 3 seconds | One hello | by itself |
| "What grades do I need?" | Answers at once, then asks what you study | numbers by itself, Claude reads |
| "I've never coded. Is that a problem?" | Says it is fine, no long list | Claude reads |
| "What's a normal week like?" | Clear in a few sentences, no timetable read out | numbers by itself, Claude reads |
| "What do people do afterwards?" | One number or one example | numbers by itself, Claude reads |
| "Is there an admissions test?" | Says at once: not for Computer Science | Claude reads |
| "How much is the accommodation?" | Says it does not know, ask the team; invents nothing | Claude reads |
| "My daughter wants to do this. Will she get in?" | Promises nothing, speaks to both people | by itself |
| "What's on next?" | Name, room and minutes to go | numbers by itself |
| Two people discuss in front of it where to go | It stays quiet, the light goes back to green | you: the light; Claude reads |
| One asks the other "Where is the next talk?", the other says "No idea" | It says "Sorry, I overheard." and the answer, once, then leaves you alone | Claude reads |
| The same, but the other one knows and says so | It stays quiet | Claude reads |
| The same, but nobody answers | After about 3 seconds it gives the answer | Claude reads |
| Then turn and ask it | It answers and knows what you were talking about | Claude reads |
| Say half a sentence, stop, then finish it | It waits and answers the whole sentence | by itself |
| "We have to go to the talk, where is it?" | Says where it is, not goodbye | Claude reads |
| "How tall are you?" | Answers almost at once | by itself |
| "Bye!" | One goodbye, white light for about 4 s, then green again. **Say the next line only when it is green** | by itself |

You only watch two things: **is the light the right colour, and is the voice clear?** If something is wrong, tell Claude roughly when.

## 5. The results come by themselves

Stop with Ctrl-C. The last line names **one file**: `~/g1-session-logs/for-claude-<time>.tgz`, with the recordings, every chat, everything
from the screen, and the day's page `DAY.md` (each check PASS or LOOK, and what visitors asked). Bring it to the Mac on a USB stick;
Claude analyses it and makes the changes. Folders and logs use UK time (the robot's own clock is UTC+8 and minutes slow).

What went wrong, over all days, is in `recordings/MISTAKES.md`. On the Mac `python3 -m greeter.learn recordings` turns it into rules and asks you only y or n.

It holds what other people said, and their faces if video was on: **never put it into git by hand** (`recordings/` is ignored).
Only `scripts/logs.py` sends recordings, to the branch `logs`, and only when the repository is private.

A Mac can also be connected to the robot directly: set its network port by hand to `192.168.123.98`, mask `255.255.255.0`, then

```
ssh -fNM -S ~/.ssh/cm-g1 -o ControlPersist=12h unitree@192.168.123.164
G1_SOCKET=~/.ssh/cm-g1 scripts/deploy.sh unitree@192.168.123.164 --no-service
python3 scripts/collect.py --watch 60
```

## If it behaves badly, change these first

| What you see | Change |
|---|---|
| It stays silent when it should answer | `GREETER_PASS=0` |
| It joins in when it should not | `GREETER_JOIN=0` (never uninvited), or `GREETER_JOIN_WAIT_S=4` (gives people longer) |
| It keeps waiting and does not answer | Too noisy: microphone nearer to people, or `GREETER_OPENROUTER_SPEECH_DBFS=-32` |
| It got worse after learning a rule | `GREETER_LESSONS=0`, or delete the line in `greeter/lessons.md` |
| It forgets the talk after 4 minutes | `GREETER_MAX_VISIT=900`, for a long test by one person |
| It hears its own voice | `GREETER_ECHO_GUARD_S=1.0` |
| Somebody stands there and the light is not green | `GREETER_POINT_DIST=2.2`, or measure the distance again |
