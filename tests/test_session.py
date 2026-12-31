"""The one command for the lab laptop (scripts/robot-session.sh --point) from start to end, with a folder in place of the robot.

It checks the script: the order of the steps, the settings it writes, the answers it needs, what is there at the end. It says
nothing about the robot itself. Linux only, like the laptop (GNU sed, /proc)."""

import os
import pty
import re
import select
import shutil
import stat
import sys
import tarfile
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the script is for the Ubuntu laptop")
REPO = Path(__file__).resolve().parent.parent

SSH = r"""#!/bin/bash
quiet=0
while [[ $1 == -* ]]; do case $1 in -o|-S) shift 2 ;; -O) exit 0 ;; -fN) quiet=1; shift ;; *) shift ;; esac; done
shift
if [[ $quiet == 1 && -e $LAB/password ]]; then  # asks on the terminal itself and complains on the other channel, as OpenSSH does
  for _ in 1 2 3; do
    stty -echo </dev/tty; printf "unitree@robot's password: " >/dev/tty; read -r p </dev/tty; stty echo </dev/tty; echo >/dev/tty
    [[ $p == right ]] && exit 0
    echo "Permission denied, please try again." >&2
  done
  exit 255
fi
[[ $quiet == 1 || $# == 0 ]] && exit 0
echo "$*" >>"$LAB/ssh.txt"
export HOME=$LAB/robot
case "$*" in
  *install.sh*) echo "still to do: nothing"; exit 4 ;;
  *"curl "*) [[ -e $LAB/offline ]] || echo "HTTP/2 200"; exit 0 ;;
esac
exec bash -c "$*"
"""

ROBOT_PYTHON = r"""#!%s
import os, pathlib, signal, sys, time
a = sys.argv[1:]
if a[:2] == ["-m", "sounddevice"]:
    print("  0 BRIO: USB Audio (hw:0,0), ALSA (2 in, 0 out)\n  1 spdif, ALSA (2 in, 0 out)\n* 2 default, ALSA (32 in, 32 out)")
elif a[1] == "greeter.robot.calibrate" and "--stand-at" not in a:
    seen = pathlib.Path(os.environ["LAB"]) / "views.txt"
    views = seen.read_text().split() if seen.exists() else ["good"]
    if len(views) > 1:
        seen.write_text(" ".join(views[1:]))
    for t in range(1, 7):
        print("  %%d.0 s  30 fps  2 people\n  track 1    green    0%%%% (no)  dist %%s m  facing yes  2.0s  speed 0.00 m/s  view %%-9s  " %% (t, os.environ["SEEN_AT"], views[0]))
        print("  track 2    green    0%%%% (no)  dist   ?    facing n/a  0.0s  speed 0.00 m/s  view no-face    ", flush=True)
        time.sleep(0.3)
elif a[1] == "greeter.robot.calibrate":
    for mark in (1, 2, 3):
        print("\n>>> stand on the %%.1f m mark, facing the robot\n    starting in 3" %% mark, flush=True)
        time.sleep(0.7)
        print("    shoulders 120 px at %%.1f m -> k = 350" %% mark, flush=True)
    print("ok", *a)
elif a[1] == "greeter" and "--check" in a:
    lab = pathlib.Path(os.environ["LAB"])
    print("PASS  camera       Brio: 640x480\nPASS  mic          ok\nPASS  api key      set", flush=True)
    if (lab / "blocked").exists():
        print("FAIL  speaker      laptop at 192.168.123.99:5600 not reachable")
    if (lab / "slow").exists() and "--scripted" not in a:
        time.sleep(4)
elif a[1] == "greeter" and "--point" in a:
    from datetime import datetime, timedelta
    sys.path.insert(0, os.getcwd())
    from greeter import clock
    day = pathlib.Path("recordings") / clock.uk_now().strftime("%%Y-%%m-%%d")
    visit = day / ("1015%%02d-track1" %% len(list(day.glob("*-track1"))))  # the second start of a day is another visit
    visit.mkdir(parents=True)
    (day / "trace.jsonl").write_text('{"kind": "state", "data": {"from": "idle", "to": "converse", "target": 1, "distance": 1.0}, "wall": 10.0}\n')
    (visit / "events.jsonl").write_text('{"kind": "visitor", "data": "How tall are you?", "wall": 11.0}\n{"kind": "robot", "data": "I am tall.", "wall": 12.0}\n')
    stop = []
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    if (pathlib.Path(os.environ["LAB"]) / "crash").exists():
        raise RuntimeError((pathlib.Path(os.environ["LAB"]) / "crash").read_text() or "camera lost")
    print("POINT IS OPEN", flush=True)
    while not stop:
        time.sleep(0.05)
    print("point closed")
else:
    print("ok", *a)
""" % sys.executable


def program(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB", str(tmp_path))
    monkeypatch.setenv("SEEN_AT", "1.5")
    monkeypatch.setenv("G1_PORTS", str(tmp_path / "ports"))  # the network ports of this machine are not those of the laptop
    (tmp_path / "ports").mkdir()
    for name in ("greeter", "scripts", "docs"):
        shutil.copytree(REPO / name, tmp_path / "Unitree" / name, ignore=shutil.ignore_patterns("__pycache__", "*.html", "*.stl"))
    program(tmp_path / "robot/g1-greeter/.venv/bin/python", ROBOT_PYTHON)
    config = tmp_path / "robot/.config/g1-greeter"
    config.mkdir(parents=True)
    (config / "greeter.env").write_text("OPENROUTER_API_KEY=not-a-key\nGREETER_OPENROUTER_VOICE=bf_emma\nGREETER_DIST_K=350\n")
    stubs = tmp_path / "bin"
    program(stubs / "ssh", SSH)
    program(stubs / "python3", "#!/bin/bash\nexec %s \"$@\"\n" % sys.executable)
    program(stubs / "ping", "#!/bin/bash\nexit 0\n")
    program(stubs / "nmcli", "#!/bin/bash\n[[ $1 == -g ]] && echo lo\nexit 0\n")
    program(stubs / "ip", "#!/bin/bash\n[[ $1 == route ]] && echo 'default via 10.0.0.1 dev wlan0' || echo '2: lo inet 192.168.123.99/24 brd'\n")
    program(stubs / "ss", "#!/bin/bash\necho 'LISTEN 0 1 0.0.0.0:5600 '\n")  # the laptop speaker is already on
    program(stubs / "sudo", "#!/bin/bash\necho \"$*\" >>$LAB/sudo.txt\n[[ $1 == resolvectl ]] && rm -f $LAB/offline\n[[ $1 == ufw ]] && rm -f $LAB/blocked\nexit 0\n")
    for name in ("systemctl", "pkill", "systemd-inhibit", "gnome-session-inhibit", "ufw", "git"):
        program(stubs / name, "#!/bin/bash\necho \"%s $*\" >>$LAB/other.txt\nexit 0\n" % name)
    monkeypatch.setenv("PATH", "%s:%s" % (stubs, os.environ["PATH"]))
    monkeypatch.setenv("HOME", str(tmp_path / "laptop"))
    (tmp_path / "laptop").mkdir()
    return tmp_path


def run(lab, options, answers, limit=150.0, script="scripts/robot-session.sh"):
    """Types an answer whenever the script asks; Ctrl-C twice when the point is open. Returns (screen, exit code)."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp("bash", ["bash", str(lab / "Unitree" / script)] + options)
    screen, seen, left, end = "", 0, list(answers), time.monotonic() + limit
    while time.monotonic() < end:
        if select.select([fd], [], [], 0.2)[0]:
            try:
                screen += os.read(fd, 65536).decode("utf-8", "replace")
            except OSError:
                break
        new = screen[seen:]
        if "POINT IS OPEN" in new and "press" not in new:
            time.sleep(0.3)
            os.write(fd, b"\x03")
            time.sleep(0.2)
            os.write(fd, b"\x03")
            seen = len(screen)
        for i, (question, answer) in enumerate(left):
            if question in new:
                os.write(fd, answer.encode() + b"\n")
                seen = len(screen)
                del left[i]
                break
    else:
        os.kill(pid, 9)
        raise AssertionError("still running after %.0f s:\n%s" % (limit, screen[-3000:]))
    assert not left, "never asked: %s\n%s" % (left, screen[-3000:])
    return screen, os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) if hasattr(os, "waitstatus_to_exitcode") else os.waitpid(pid, 0)[1]


def settings(lab):
    return (lab / "robot/.config/g1-greeter/greeter.env").read_text()


def test_one_command_from_the_cable_to_the_page_of_the_day(lab):
    (lab / "offline").touch()
    other = lab / "Unitree/another-program/data"  # it has its own buttons on the page: what it recorded is not for the robot
    other.mkdir(parents=True)
    (other / "voices.wav").touch()
    (other.parent / "g1-panel.json").write_text("{}")
    screen, code = run(lab, ["--point"], [
        ("no internet", "y"), ("Did you hear", "y"), ("Press Enter, then stand", ""), ("Start the information point now", "y")])
    assert code == 0, screen[-3000:]
    assert "robot internet: OK, through this laptop" in screen and "ip route replace default" in (lab / "sudo.txt").read_text()
    text = settings(lab)
    for line in ("GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600", "GREETER_MIC_DEVICE=BRIO", "GREETER_MOUNT=chest", "GREETER_BACKEND=openrouter",
                 "GREETER_DIST_K=350", "OPENROUTER_API_KEY=not-a-key"):
        assert line in text
    assert "GREETER_OPENROUTER_TTS=hexgrad/kokoro-82m" in text and "not-a-key" not in screen
    assert "1.5 m seen as 1.5 m (good)" in screen
    assert "What grades do I need?" in screen  # the list of things to say
    assert "connection lost" not in screen  # no recordings on the robot yet is not an error
    assert "7. Walking version" not in screen and "A1" not in screen
    assert (lab / "robot/g1-greeter/greeter").is_dir() and not (lab / "robot/g1-greeter/another-program").exists()
    pages = list((lab / "Unitree/recordings").glob("*/DAY.md"))
    assert len(pages) == 1 and "How tall are you?" in pages[0].read_text()
    pack = list((lab / "laptop/g1-session-logs").glob("for-claude-*.tgz"))
    assert len(pack) == 1
    with tarfile.open(pack[0]) as tar:
        names = tar.getnames()
    assert any(n.endswith("events.jsonl") for n in names) and any(re.match(r"session-.*\.log$", n) for n in names)
    assert "MISTAKES.md" in names and "settings looked at: OK" in screen
    assert screen.index("point closed") < screen.index("ok -m greeter.learn --offline") < screen.index("notebook of mistakes:")
    assert "pkill -INT -f [-]m greeter" in (lab / "other.txt").read_text()


def test_a_firewall_that_blocks_the_loudspeaker_is_opened_once(lab):
    (lab / "blocked").touch()
    screen, code = run(lab, ["--point"], [
        ("cannot reach the loudspeaker", "y"), ("Did you hear", "y"), ("Press Enter, then stand", ""), ("Start the information point now", "n")])
    assert code == 0 and "ufw allow from 192.168.123.0/24 to any port 5600" in (lab / "sudo.txt").read_text() and "firewall: open" in screen, screen[-3000:]


def other_port(lab, known, robot="side", more=()):
    """The robot is behind the port `robot`. "wall" gives the laptop its internet, nothing is plugged into "usual", "wlan0" is the Wi-Fi."""
    for name, carrier in (("side", "1"), ("wall", "1"), ("usual", "0"), ("wlan0", "1"), ("docker0", "1")) + tuple((name, "1") for name in more):
        (lab / "ports" / name).mkdir()
        (lab / "ports" / name / "carrier").write_text(carrier + "\n")
        if name != "docker0":
            (lab / "ports" / name / "device").mkdir()
    (lab / "ports/wlan0/wireless").mkdir()
    (lab / "at").write_text(robot)
    if known:
        (lab / "g1").write_text("usual")
    program(lab / "bin/nmcli", """#!/bin/bash
echo "nmcli $*" >>$LAB/nmcli.txt
case "$*" in
  "con show g1"|*"con up g1") [[ -e $LAB/g1 ]]; exit ;;
  "-g connection.interface-name con show g1") cat $LAB/g1; exit ;;
  "-e no -g 802-3-ethernet.mac-address con show g1") echo AA:BB:CC:DD:EE:FF; exit ;;
esac
[[ -n ${SUDO:-} ]] || { echo "Error: insufficient privileges" >&2; exit 4; }
case "$*" in
  "con mod g1 connection.interface-name "*" 802-3-ethernet.mac-address "*) echo -n $5 >$LAB/g1 ;;
  "con add type ethernet con-name g1 ifname "*"192.168.123.99/24"*) echo -n $8 >$LAB/g1 ;;
  "con delete g1") rm $LAB/g1 ;;
  *) exit 2 ;;
esac
""")
    program(lab / "bin/sudo", "#!/bin/bash\necho \"$*\" >>$LAB/sudo.txt\n[[ $1 == -n ]] && shift\nSUDO=1 exec \"$@\"\n")
    program(lab / "bin/ping", "#!/bin/bash\n[[ -e $LAB/g1 && $(cat $LAB/g1) == $(cat $LAB/at) && $(cat $LAB/ports/$(cat $LAB/at)/carrier) == 1 ]]\n")
    program(lab / "bin/sleep", "#!/bin/bash\nexec /bin/sleep ${NAP:-0}\n")
    program(lab / "bin/ip", """#!/bin/bash
if [[ $1 == route ]]; then echo 'default via 10.0.0.1 dev wall proto dhcp metric 100'; echo 'default via 10.1.0.1 dev wlan0 proto dhcp metric 600'
else  # a port without a cable keeps its address too
  { echo '1: lo    inet 127.0.0.1/8 scope host lo'; echo '2: wall    inet 10.0.0.7/24 brd 10.0.0.255 scope global wall'
    [[ -e $LAB/g1 ]] && echo "3: $(cat $LAB/g1)    inet 192.168.123.99/24 brd 192.168.123.255 scope global x"; } | grep -E "^[0-9]+: ${6:-.*} "; fi
""")


CABLE = "There is a cable in a network port that is new here. Does it go to the robot? Yes keeps this port for the robot."


@pytest.mark.parametrize("known", [True, False])
def test_a_cable_in_another_port_or_a_new_laptop_is_set_up_after_one_question(lab, known):
    other_port(lab, known)
    screen, code = run(lab, ["--copy"], [(CABLE, "y")])
    assert "cable: this port is set up for the robot now (side)" in screen and "ssh: OK" in screen, screen[-3000:]
    assert (lab / "g1").read_text() == "side" and screen.count(CABLE) == 1 and "nmcli con " in (lab / "sudo.txt").read_text()
    assert ("con add" in (lab / "nmcli.txt").read_text()) != known
    screen, code = run(lab, ["--copy"], [])  # known from now on
    assert CABLE not in screen and "ssh: OK" in screen


def test_a_cable_that_is_not_the_robots_is_left_alone(lab):
    other_port(lab, True)
    screen, code = run(lab, ["--copy"], [(CABLE, "n")])
    assert screen.count("Does it go to the robot") == 1 and "Does this one go" not in screen  # nor is it asked about the port with the internet
    assert "No answer from the robot. Check the robot is on" in screen and "If you said No to the cable of the robot, say Yes next time" in screen
    assert (lab / "g1").read_text() == "usual" and not (lab / "sudo.txt").exists()


@pytest.mark.parametrize("known", [True, False])
def test_a_wrong_yes_is_put_back(lab, known):
    other_port(lab, known, robot="usual")
    screen, code = run(lab, ["--copy"], [(CABLE, "y")])
    assert "No answer from the robot" in screen and "say Yes next time" not in screen
    assert (lab / "g1").read_text() == "usual" if known else not (lab / "g1").exists()
    assert not known or "con mod g1 connection.interface-name usual 802-3-ethernet.mac-address AA:BB:CC:DD:EE:FF" in (lab / "nmcli.txt").read_text()


def test_two_new_cables_are_two_different_questions(lab):
    other_port(lab, False, robot="side", more=["first"])
    screen, code = run(lab, ["--copy"], [(CABLE, "n"), ("There is another cable in this laptop. Does this one go to the robot?", "y")])
    assert "ssh: OK" in screen and (lab / "g1").read_text() == "side"


def test_a_port_that_cannot_be_set_up_ends_at_once(lab):
    other_port(lab, True)
    program(lab / "bin/sudo", "#!/bin/bash\nexit 1\n")
    screen, code = run(lab, ["--copy"], [(CABLE, "y")])
    assert "setting up the port side FAILED" in screen and "address 192.168.123.99, netmask 255.255.255.0" in screen and "No answer from the robot" not in screen
    assert (lab / "g1").read_text() == "usual"


def test_a_silent_laptop_and_a_robot_without_internet_get_a_second_try(lab):
    (lab / "offline").touch()
    program(lab / "bin/sudo", "#!/bin/bash\n[[ $1 == resolvectl ]] && { [[ -e $LAB/tried ]] && rm -f $LAB/offline; touch $LAB/tried; }\nexit 0\n")
    program(lab / "bin/ss", "#!/bin/bash\nexit 0\n")  # the laptop speaker is not on yet
    program(lab / "bin/python3", "#!/bin/bash\n[[ $* == *laptop_speaker* ]] && { echo \"$*\" >>$LAB/other.txt; echo robot connected; exec sleep 60; }\nexec %s \"$@\"\n" % sys.executable)
    screen, code = run(lab, ["--point"], [
        ("has no internet and cannot talk", "y"), ("still has no internet. Is this laptop in the Wi-Fi?", "y"), ("Did you hear", "n"), ("Turn up the volume of this laptop", "y"),
        ("Heard it now", "y"), ("Press Enter, then stand", ""), ("Start the information point now", "n")])
    assert code == 0 and "robot internet: OK, through this laptop" in screen and "check-sound: HEARD (laptop)" in screen, screen[-3000:]
    assert "laptop_speaker.py --bind 192.168.123.99" in (lab / "other.txt").read_text()  # not for everybody in the Wi-Fi
    assert "robot connected" not in screen  # it could come in the middle of a question


def test_a_moved_camera_is_noticed(lab, monkeypatch):
    monkeypatch.setenv("SEEN_AT", "3.4")
    screen, code = run(lab, ["--point"], [
        ("Did you hear", "y"), ("Press Enter, then stand", ""), ("Measure it again now", "y"), ("Start the information point now", "n")])
    assert code == 0 and "1.5 m seen as 3.4 m: not good" in screen and "calibration: done" in screen


def test_the_second_run_goes_straight_to_the_point(lab):
    with open(lab / "robot/.config/g1-greeter/greeter.env", "a") as f:
        f.write("GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600\n")
    shutil.copytree(REPO / "greeter", lab / "robot/g1-greeter/greeter", ignore=shutil.ignore_patterns("__pycache__"))
    screen, code = run(lab, ["--again"], [("Start the information point now", "y")])
    assert code == 0, screen[-3000:]
    assert "install.sh" not in (lab / "ssh.txt").read_text() and "6. Self-test" not in screen
    assert "speaker: this laptop" in screen and list((lab / "Unitree/recordings").glob("*/DAY.md"))


def test_video_is_saved_only_when_asked_for_this_time(lab):
    shutil.copytree(REPO / "greeter", lab / "robot/g1-greeter/greeter", ignore=shutil.ignore_patterns("__pycache__"))
    run(lab, ["--again", "--video", "--best-voice"], [("Start the information point now", "y")])
    assert "GREETER_RECORD_VIDEO=1" in settings(lab) and "GREETER_OPENROUTER_" not in settings(lab)  # the best voice is the default
    shutil.rmtree(lab / "robot/g1-greeter/recordings")
    run(lab, ["--again"], [("Start the information point now", "y")])
    assert "GREETER_RECORD_VIDEO=0" in settings(lab) and "GREETER_RECORD_VIDEO=1" not in settings(lab)


def test_the_menu_opens_the_cameras_and_offers_to_start_at_login(lab):
    shutil.copy(REPO / "start.sh", lab / "Unitree/start.sh")
    shutil.copytree(REPO / "panel", lab / "Unitree/panel")
    shutil.copytree(REPO / "greeter", lab / "robot/g1-greeter/greeter", ignore=shutil.ignore_patterns("__pycache__"))
    screen, code = run(lab, ["--text"], [("Your choice", "8"), ("Your choice", "1"), ("Where is the webcam now", "h"), ("Your choice", "9"),
                                 ("Your choice", "1"), ("Enter = head, as last time", ""), ("Your choice", "q")], script="start.sh")
    assert code == 0, screen[-3000:]
    assert "ok -m greeter --cameras-only --live-view 8080" in screen and "install.sh" not in (lab / "ssh.txt").read_text()
    assert "Robot: connected" in screen and "from 1 to 8" in screen
    assert screen.count("webcam: on the head, moved from the chest") == 1 and settings(lab).count("GREETER_MOUNT=head") == 1
    login = (lab / "laptop/.config/autostart/g1-robot.desktop").read_text()
    assert "Unitree/panel/open.sh" in login and login.startswith("[Desktop Entry]") and "Terminal=false" in login


def test_a_webcam_that_moved_to_the_head_is_looked_through_once(lab):
    """Later the same day: only where the webcam is has to be said; the view and the distance are looked at, nothing is installed."""
    with open(lab / "robot/.config/g1-greeter/greeter.env", "a") as f:
        f.write("GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600\n")
    shutil.copytree(REPO / "greeter", lab / "robot/g1-greeter/greeter", ignore=shutil.ignore_patterns("__pycache__"))
    (lab / "views.txt").write_text("no-face tilt-up good")
    screen, code = run(lab, ["--again", "--head"], [
        ("Press Enter, then stand", ""), ("until your face is in the picture", "y"), ("tilt the webcam UP", "y"), ("Start the information point now", "n")])
    assert code == 0, screen[-3000:]
    assert "view from the head: good" in screen and "1.5 m seen as 1.5 m (good)" in screen and "3. Update the code" not in screen
    assert "GREETER_MOUNT=head" in settings(lab)
    screen, code = run(lab, ["--again"], [("Start the information point now", "n")])  # not moved since: not asked again
    assert code == 0 and "webcam: on the head" in screen and "GREETER_MOUNT=head" in settings(lab)


def test_a_greeter_that_ends_by_itself_is_named(lab):
    """A crash must not look like a normal end."""
    (lab / "crash").touch()
    shutil.copytree(REPO / "greeter", lab / "robot/g1-greeter/greeter", ignore=shutil.ignore_patterns("__pycache__"))
    screen, _ = run(lab, ["--again"], [("Start the information point now", "y")])
    assert "camera lost" in screen and "information point: FAILED, the program on the robot ended by itself (code 1)" in screen


def test_a_webcam_without_a_cable_is_named(lab):
    (lab / "crash").write_text("no USB camera found")
    shutil.copytree(REPO / "greeter", lab / "robot/g1-greeter/greeter", ignore=shutil.ignore_patterns("__pycache__"))
    screen, _ = run(lab, ["--again"], [("Start the information point now", "y")])
    assert "information point: FAILED, the robot cannot use the webcam. Check its cable" in screen


def test_an_unknown_option_is_named(lab):
    screen, _ = run(lab, ["--pont"], [])
    assert "unknown option: --pont" in screen
