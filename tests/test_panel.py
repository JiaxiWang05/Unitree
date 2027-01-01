"""The control page (panel/): the questions it recognises, and whole sessions by clicks, with a folder in place of the robot (as in test_session.py)."""

import http.client
import importlib.util
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_session import REPO, lab, other_port, program, settings  # noqa: F401  (lab is a fixture)

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the script is for the Ubuntu laptop")


@pytest.fixture(scope="module")
def panel_code():
    spec = importlib.util.spec_from_file_location("panel_server", str(REPO / "panel/server.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def free_port():
    """Not one that the system gives out: with many tests side by side another program could get it before the page has it."""
    for port in random.sample(range(20000, 32000), 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                pass


class Page:
    """What the browser does: reads the token from the page, follows the news, clicks."""

    def __init__(self, port):
        self.port, self.now, self.lines = port, {}, []
        self.token = self.get("/")[1].split('TOKEN="')[1].split('"')[0]
        threading.Thread(target=self.follow, daemon=True).start()

    def get(self, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path, headers=headers)
        r = c.getresponse()
        return r.status, r.read().decode()

    def size(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path)
        return len(c.getresponse().read())

    def do(self, _token=None, **d):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("POST", "/do", json.dumps(d), {"X-G1": _token or self.token})
        r = c.getresponse()
        return json.loads(r.read())["wrong"] if r.status == 200 else r.status

    def follow(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("GET", "/news?t=" + self.token)
        r = c.getresponse()
        while True:
            line = r.readline()
            if not line:
                return
            if line.startswith(b"data: "):
                self.now = json.loads(line[6:])
                self.lines += self.now.get("lines", [])

    def until(self, what, limit=120):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            v = self.now
            try:
                if v and what(v):
                    return v
            except TypeError:  # no program is running yet
                pass
            time.sleep(0.05)
        raise AssertionError("never happened. Now: %s\n%s" % (json.dumps(self.now)[:1500], "\n".join(self.lines[-40:])))

    def answer(self, words, option):
        q = self.until(lambda v: v["job"] and v["job"]["asked"] and words in v["job"]["asked"]["text"])["job"]["asked"]
        text = option if q["kind"] != "choice" else dict(map(tuple, q["options"]))[option]
        assert self.do(do="answer", id=q["id"], text=text) is None
        return q


@pytest.fixture
def page(lab, monkeypatch, request):
    """The control page of a laptop whose robot is a folder. The live page is a stand-in that answers while the greeter runs."""
    shutil.copytree(REPO / "panel", lab / "Unitree/panel", ignore=shutil.ignore_patterns("__pycache__"))
    program(lab / "bin/git", "#!/bin/bash\n[[ $* == *log* ]] && cat $LAB/version\n[[ $* == *rev-list* ]] && echo 0\n[[ $* == *pull* ]] && echo Already up to date.\nexit 0\n")
    (lab / "version").write_text("abc1234\n")

    class Live(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<body style='background:#234;color:#fff;font:40px sans-serif'>live page of the robot (stand-in)"
            if self.path == "/health":
                body = json.dumps(dict(state="idle", visits=1, failures=0, offline=False, again=False, battery=80, up_s=100, ages=dict(camera=0.1, mic=0.1))).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    live = HTTPServer(("127.0.0.1", 0), Live)
    threading.Thread(target=live.serve_forever, daemon=True).start()
    port = free_port()
    monkeypatch.setenv("G1_PANEL_PORT", str(port))
    monkeypatch.setenv("G1_ROBOT", "127.0.0.1")
    monkeypatch.setenv("G1_LIVE_PORT", str(live.server_port))
    # started as the icon does it: a program in the background of a script does not hear Ctrl-C, and what it starts must hear it all the same
    subprocess.run(["bash", str(lab / "Unitree/panel/open.sh"), "--quiet"], check=True, timeout=100, stdout=subprocess.DEVNULL)
    page = Page(port)
    yield page
    os.kill(json.loads(page.get("/ping")[1])["pid"], signal.SIGTERM)
    live.shutdown()


def test_questions_become_buttons(panel_code):
    q = lambda text, secret=False: panel_code.question(text, 2.0, secret)
    assert q("Did you hear it? [y/n] ") == dict(kind="choice", text="Did you hear it?", options=[["Yes", "y\n"], ["No", "n\n"]])
    assert q("unitree@192.168.123.164's password: ")["kind"] == "password" and "robot" in q("[sudo] password for unitree: ")["text"]
    assert "this laptop" in q("[sudo] password for lab: ")["text"] and q("anything", secret=True)["kind"] == "password"
    for other in ("Password for 'https://someone@github.com': ", "Enter passphrase for key '/home/lab/.ssh/id_ed25519': "):  # never ask for the robot's password here
        assert q(other, True)["kind"] == "password" and "robot" not in q(other, True)["text"] and q(other, True)["text"] in other
    assert q("Are you sure you want to continue connecting (yes/no/[fingerprint])? ")["options"][0] == ["Yes, connect", "yes\n"]
    assert q("Enter = start all the same, l = look again: ")["options"] == [["Start all the same", "\n"], ["Look again", "l\n"]]
    assert q("R01: all ready? Press Enter to record, q to stop. ") == dict(kind="choice", text="R01: all ready?", options=[["Record", "\n"]])
    assert q("R01: microphones on? Press Enter to start. q + Enter = cancel. (During the recording, the key q ends it.) ") == dict(kind="choice", text="R01: microphones on?", options=[["Start", "\n"], ["Cancel", "q\n"]])
    assert q("Delay test, 1 minute. Everybody quiet, please. Press Enter. ")["options"] == [["Continue", "\n"]]
    assert q("Enter = start anyway, l = look again, q = cancel: ")["options"] == [["Start anyway", "\n"], ["Look again", "l\n"], ["Cancel", "q\n"]]
    assert q("Press Enter, then stand 1.5 m away: ")["text"] == "Click Continue, then stand 1.5 m away"
    assert q("Press Enter when it is saved ") == dict(kind="choice", text="Ready?", options=[["It is saved", "\n"]])
    assert q("Trials per type (Enter = 5): ")["kind"] == "text"
    for text in ("GREETER_LIVE_VIEW=8080", "  5% [===>   ] eta 3s", "installing: numpy", "Waiting for the robot (up to 3 min)..."):
        assert q(text) is None, text


def test_only_this_page_may_click(page):
    assert page.do(_token="wrong", do="start", what="point") == 403
    assert page.get("/news?t=wrong")[0] == 403 and page.get("/", Host="evil.example")[0] == 403 and page.get("/text?name=../../etc/passwd", **{"X-G1": page.token})[0] == 404
    for name in ("icon.png", "archivo.woff2", "chest-full.webp", "chest-rim.webp", "head-full.webp", "head-rim.webp"):
        assert (REPO / "panel/art" / name).stat().st_size > 9000 and page.size("/" + name) == (REPO / "panel/art" / name).stat().st_size
    assert page.until(lambda v: v["robot"])["job"] is None
    assert page.do(do="start", what="rm") == "There is no such button."


@linux
def test_a_whole_day_by_clicks(lab, page):
    """Webcam on the head, start, three questions, talk, stop, results. The second start goes straight to talking."""
    (lab / "views.txt").write_text("tilt-up good")
    assert page.do(do="set", key="webcam", value="head") is None
    page.until(lambda v: v["settings"]["webcam"] == "head" and v["robot"] and v["first"])
    assert page.do(do="start", what="point") is None and "already" in page.do(do="start", what="cameras")
    page.answer("Did you hear", "Yes")
    page.answer("stand 1.5 m", "Continue")
    assert page.answer("Tilt the webcam", "Look again")["before"] == ["view from the head: it looks too low: tilt the webcam UP a little"]
    page.until(lambda v: v["job"]["steps"][-1] == "Open the information point" and v["live"])
    page.until(lambda v: v["job"] and "POINT IS OPEN" in page.lines)
    assert page.do(do="stop") is None
    v = page.until(lambda v: v["job"]["code"] is not None)
    assert v["job"]["code"] == 0 and v["days"] and "GREETER_MOUNT=head" in settings(lab) and "GREETER_OPENROUTER_TTS=hexgrad/kokoro-82m" in settings(lab)
    assert v["job"]["steps"][:9] == v["job"]["plan"] and len(v["job"]["plan"]) == 9  # the page shows "Step 3 of 9"
    assert any(n[0].startswith("view from the head: good") for n in v["job"]["notes"]) and "Install the newest program" in v["job"]["steps"]
    assert "How tall are you?" in page.get("/text?name=" + v["days"][0], **{"X-G1": page.token})[1]
    page.do(do="home")
    page.until(lambda v: v["job"] is None and not v["first"])
    page.do(do="set", key="visitors", value=True)
    page.until(lambda v: v["settings"]["visitors"])
    page.do(do="start", what="point")
    page.until(lambda v: v["job"] and page.lines.count("POINT IS OPEN") == 2)
    page.do(do="stop")
    v = page.until(lambda v: v["job"]["code"] is not None)
    assert "Install the newest program" not in v["job"]["steps"] and v["job"]["steps"][:3] == v["job"]["plan"] and "GREETER_OPENROUTER_TTS" not in settings(lab)
    page.do(do="start", what="point", full=True)  # set up again, stopped half way: the next start must not skip the rest
    page.until(lambda v: v["job"]["asked"] and "Did you hear" in v["job"]["asked"]["text"])
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None and v["first"], 15)


@linux
def test_the_password_is_never_shown_or_written(lab, page):
    home = lab / "laptop"
    (home / "tools/x").mkdir(parents=True)
    (home / "tools/g1-panel.json").write_text(json.dumps(dict(title="Other", items=[dict(title="Ask", run=["bash", "ask.sh"], dir="x", keys=[["n", "Next"]], stop="q")])))
    (home / "tools/x/ask.sh").write_text("stty -echo; printf \"unitree@robot's password: \"; read p; stty echo; echo; echo \"length ${#p}\"; read -rsn1 k; echo \"key $k\"; read -rsn1 k; echo \"key $k\"\n")
    v = page.until(lambda v: v["more"])
    assert page.do(do="start", what=v["more"][0]["items"][0]["id"]) is None
    q = page.answer("password of the robot", "TopSecret9\n")
    assert q["kind"] == "password"
    page.until(lambda v: "length 10" in page.lines)
    assert page.do(do="key", text="x") == "There is no such key." and page.do(do="key", text="n") is None
    page.until(lambda v: "key n" in page.lines)
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] == 0 and "key q" in page.lines)
    assert not any("TopSecret9" in line for line in page.lines) and "TopSecret9" not in json.dumps(page.now)
    assert not any(b"TopSecret9" in p.read_bytes() for p in lab.rglob("*") if p.is_file())


@linux
def test_a_small_program_shows_its_results_and_cancel_is_no_problem(lab, page):
    home = lab / "laptop/tools"
    home.mkdir(parents=True)
    (home / "g1-panel.json").write_text(json.dumps(dict(title="Tools", text="Small programs", items=[
        dict(title="Next", run=["bash", "a.sh"], keys=[["a", "Mark"]], stop="q", page="PAGE.md", page_title="Rounds so far"), dict(title="Check", run=["bash", "b.sh"])])))
    (home / "PAGE.md").write_text("# Rounds\n")
    (home / "a.sh").write_text("""echo "======== Round R01 ========"; echo "OK    sound"; echo "first round"
read -r -p "R01: ready? Press Enter to start. q + Enter = cancel. (The key q ends it.) " a; [[ $a == q ]] && { echo "Nothing was recorded."; exit 1; }
while true; do printf '\\r 1.0 min | P1 -40 dB '; read -rsn1 -t 1 k && [[ $k == q ]] && break; done; printf '\\n>>> scoring\\nCHECK: P3 is quiet\\n'
""")
    (home / "b.sh").write_text("echo 'OK    sound: 4 inputs'; echo 'MISSING camera: none'\n")
    v = page.until(lambda v: v["more"])["more"][0]
    assert v["text"] == "Small programs"
    first, second = (i["id"] for i in v["items"])
    page.do(do="start", what=first)
    assert page.answer("ready?", "Cancel")["before"] == ["first round"]
    j = page.until(lambda v: v["job"]["code"] is not None)["job"]
    assert j["code"] == 1 and j["stopping"] and j["reason"] == "Nothing was recorded."
    page.do(do="again")
    page.answer("ready?", "Start")
    page.until(lambda v: v["job"]["last"] == "1.0 min | P1 -40 dB" and v["job"]["steps"] == ["Round R01"])
    page.do(do="stop")
    j = page.until(lambda v: v["job"]["code"] == 0)["job"]
    assert j["said"][-1] == "CHECK: P3 is quiet" and j["page"] == [first, "Rounds so far"] and page.get("/text?name=" + first.replace("#", "%23"), **{"X-G1": page.token})[1] == "# Rounds\n"
    page.do(do="start", what=second)
    j = page.until(lambda v: v["job"]["code"] == 0 and v["job"]["title"] == "Check")["job"]
    assert j["said"] == ["OK    sound: 4 inputs", "MISSING camera: none"]


@linux
def test_a_program_with_steps_is_a_guide(lab, page):
    """Big words, a clock, the last page; only what belongs to this step is shown; Stop is Ctrl+C until the clock runs, then the program's own key."""
    home = lab / "laptop/tools"
    home.mkdir(parents=True)
    (home / "g1-panel.json").write_text(json.dumps(dict(title="Tools", items=[dict(title="Next", run=["bash", "a.sh"], keys=[["a", "Mark"]], stop="q", steps=["First", "The talk"])])))
    (home / "a.sh").write_text("""trap 'echo "Nothing was recorded."; exit 1' INT
echo "STATE   technical"; echo "==== First ===="; echo "Say hello"; read -r -p "Read it aloud. Press Enter when they have heard it. q + Enter = cancel. " a
echo ">>> now: Person 1, please | Microphone 1 is listening"; for i in $(seq 1 200); do [[ -e go ]] && break; sleep .1; done
echo "==== The talk ===="; while true; do printf '\\r0:01 | All is well'; read -rsn1 -t 1 k && [[ $k == q ]] && break; done; printf '\\nCHECK: P3 is quiet\\n>>> done: Saved | The next group can come\\n'
""")
    what = page.until(lambda v: v["more"])["more"][0]["items"][0]["id"]
    page.do(do="start", what=what)
    q = page.answer("Read it aloud", "They have heard it")
    assert q["before"] == ["Say hello"]
    j = page.until(lambda v: v["job"]["now"])["job"]
    assert j["now"] == ["Person 1, please", "Microphone 1 is listening"] and j["plan"] == ["First", "The talk"] and j["steps"] == ["First"] and not j["counted"]
    page.do(do="stop")
    j = page.until(lambda v: v["job"]["code"] is not None)["job"]
    assert j["stopping"] and not j["counted"] and not j["done"] and j["reason"] == "Nothing was recorded."
    (home / "go").touch()
    page.do(do="again")
    page.answer("Read it aloud", "They have heard it")
    assert page.until(lambda v: v["job"]["counted"])["job"]["last"] == "0:01 | All is well"
    page.do(do="stop")
    j = page.until(lambda v: v["job"]["code"] == 0)["job"]
    assert j["done"] == ["Saved", "The next group can come"] and "CHECK: P3 is quiet" in j["said"]


def test_what_goes_wrong_is_marked(panel_code):
    for line in ("check: FAIL  camera       no frame in 3 s", "check: FAIL mic cannot open BRIO", "live check: FAIL  api key      OPENROUTER_API_KEY not set", "calibration: FAILED",
                 "mic: NO BRIO listed", "distance: 1.5 m seen as nobody: not good", "cable: the robot's cable is not seen. Is the robot on, and the cable in at both ends?", "cable: setting up the port enp3s0 FAILED", "recordings: copy FAILED (they stay on the robot)",
                 "robot internet: NONE. It cannot talk without it", "check-sound: not heard (laptop)", "A2: NOT invited", "C1: invited (should not)", "A5: NO goodbye"):
        assert panel_code.BAD.search(line), line
    for line in ("check: PASS  camera       Brio: 640x480", "deploy: OK", "distance: 1.5 m seen as 1.5 m (good)", "webcam: on the head", "cable: this port is set up for the robot now (enp3s0)"):
        assert not panel_code.BAD.search(line), line


@linux
def test_stop_during_the_set_up_never_opens_the_point(lab, page):
    (lab / "slow").touch()
    page.until(lambda v: v["robot"])
    page.do(do="start", what="point")
    page.answer("Did you hear", "Yes")
    page.answer("stand 1.5 m", "Continue")
    assert page.until(lambda v: v["job"]["steps"][-1] == "Check the talk")["job"]["ends"]
    page.do(do="stop")
    j = page.until(lambda v: v["job"]["code"] is not None, 15)["job"]
    time.sleep(1)
    assert j["stopping"] and "Open the information point" not in j["steps"] and "POINT IS OPEN" not in page.lines and page.now["first"]


@linux
def test_a_wrong_password_is_named_and_asked_again(lab, page):
    (lab / "password").touch()
    page.until(lambda v: v["robot"])
    page.do(do="start", what="point")
    for word, before in (("wrong1", []), ("wrong2", ["That password was not right. Try again"]), ("right", ["That password was not right. Try again"])):
        q = page.until(lambda v: v["job"]["asked"] and v["job"]["asked"]["kind"] == "password" and v["job"]["asked"]["before"] == before, 30)["job"]["asked"]
        assert "the robot" in q["text"]
        page.do(do="answer", id=q["id"], text=word + "\n")
        page.until(lambda v: not v["job"]["asked"] or v["job"]["asked"]["id"] != q["id"], 10)
    page.until(lambda v: "Prepare the microphone" in v["job"]["steps"])
    assert not any("wrong1" in line or "right" == line for line in page.lines)
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None, 15)


@linux
def test_it_says_where_to_stand(lab, page):
    page.until(lambda v: v["robot"])
    page.do(do="start", what="point")
    page.answer("Did you hear", "Yes")
    page.answer("stand 1.5 m", "Continue")
    page.until(lambda v: v["job"]["now"] and v["job"]["now"][0].startswith("Stand 1.5 m (two big steps)"))
    page.until(lambda v: v["job"]["now"] and re.match("It is looking at you: [123] of 7", v["job"]["now"][1]))  # it counts while it looks, not afterwards
    page.until(lambda v: v["job"]["open"] and "POINT IS OPEN" in page.lines)
    assert page.now["job"]["now"] is None and not page.now["job"]["ends"]
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] == 0)
    page.do(do="start", what="copy")
    j = page.until(lambda v: v["job"]["kind"] == "copy" and v["job"]["code"] is not None)["job"]
    assert j["code"] == 0 and any(n[0].startswith("recordings: copied") for n in j["notes"])


def test_the_marks_on_the_floor_are_shown_large(panel_code):
    class Quiet:
        changed = reached = noted = staticmethod(lambda *a: None)
    job = panel_code.Job.__new__(panel_code.Job)
    job.panel, job.kind, job.lines, job.line, job.steps, job.notes, job.number, job.now, job.open = Quiet, "session", [], "", [], [], 0, None, False
    job.take("\r\n>>> stand on the 2.0 m mark, facing the robot\r\n")
    assert job.now == ["Stand on the 2 m mark, facing the robot", "Go there now"]
    job.take("    starting in 2\r\n")
    assert job.now[1] == "Starting in 2. Then stay there for 8 seconds"
    job.take(">>> now: Look at it\r\n  3.0 s  30 fps  2 people\r\n")
    assert job.now == ["Look at it", "It is looking at you: 3 of 7 seconds"]
    job.take(">>> distance: 1.5 m seen as 1.5 m (good)\r\n")
    assert job.now is None and job.notes == [["distance: 1.5 m seen as 1.5 m (good)", "ok"]]


def test_it_never_restarts_while_a_program_runs(panel_code, monkeypatch):
    """After an update the page starts itself again. A program started just before would be lost, and Stop with it."""
    gone, panel = [], panel_code.Panel.__new__(panel_code.Panel)
    monkeypatch.setattr(panel_code.os, "execv", lambda *a: gone.append(a))
    panel.lock, panel.leaving, panel.job = threading.RLock(), False, SimpleNamespace(code=None)
    panel.restart()
    assert not gone and not panel.leaving
    panel.job = None
    panel.restart()
    assert len(gone) == 1 and "starting again" in panel.start("point")


@linux
def test_stop_at_a_question_ends_the_program(lab, page):
    page.until(lambda v: v["robot"] and v["newer"] == 0)
    page.do(do="start", what="point")
    page.until(lambda v: v["job"]["asked"] and "Did you hear" in v["job"]["asked"]["text"])
    pid = subprocess.run(["pgrep", "-f", str(lab / "Unitree/scripts/robot-session.sh")], stdout=subprocess.PIPE, universal_newlines=True).stdout.split()
    page.do(do="stop")
    j = page.until(lambda v: v["job"]["code"] is not None, 15)["job"]
    assert pid and j["stopping"] and not any(os.path.exists("/proc/" + p) for p in pid)
    assert page.do(do="again") is None
    page.until(lambda v: v["job"]["asked"], 60)
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None, 15)


@linux
def test_a_robot_that_is_off_is_explained(lab, page):
    program(lab / "bin/ping", "#!/bin/bash\nexit 1\n")
    program(lab / "bin/sleep", "#!/bin/bash\nexit 0\n")
    page.until(lambda v: v["robot"] is False)
    page.do(do="start", what="point")
    v = page.until(lambda v: v["job"]["code"] is not None)
    assert v["job"]["code"] == 1 and "Check the robot is on" in v["job"]["reason"]


def test_one_lost_answer_is_not_a_pulled_cable(lab, page):
    program(lab / "bin/ping", "#!/bin/bash\n[[ -e $LAB/odd ]] && rm $LAB/odd && exit 0\ntouch $LAB/odd\nexit 1\n")  # every second one is lost
    time.sleep(4)
    page.until(lambda v: v["robot"])
    end = time.monotonic() + 8
    while time.monotonic() < end:
        assert page.now["robot"]
        time.sleep(0.05)


def test_a_cable_in_an_unknown_port_is_seen(lab, page):
    page.until(lambda v: v["robot"] and not v["cable"])
    other_port(lab, True)
    assert page.until(lambda v: v["robot"] is False and v["cable"])
    (lab / "ports/side/carrier").write_text("0\n")  # only the one with the internet is left
    page.until(lambda v: not v["cable"])
    (lab / "ports/side/carrier").write_text("1\n")
    page.until(lambda v: v["cable"])
    (lab / "g1").write_text("side")
    page.until(lambda v: v["robot"] and not v["cable"])


@linux
def test_stop_after_a_wrong_yes_puts_the_port_back(lab, page):
    other_port(lab, True, robot="usual")
    program(lab / "bin/sleep", "#!/bin/bash\nexec /bin/sleep 0.3\n")
    page.until(lambda v: v["cable"])
    page.do(do="start", what="point")
    page.answer("Does it go to the robot", "Yes")
    page.until(lambda v: any(n[0].startswith("cable: this port is set up") for n in v["job"]["notes"]) and (lab / "g1").read_text() == "side")
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None, 15)
    end = time.monotonic() + 5
    while (lab / "g1").read_text() != "usual" and time.monotonic() < end:
        time.sleep(0.1)
    assert (lab / "g1").read_text() == "usual"


@linux
def test_a_robot_that_comes_while_the_question_is_open_keeps_its_port(lab, page):
    other_port(lab, True, robot="usual")
    (lab / "ports/side/carrier").write_text("0\n")
    program(lab / "bin/sleep", "#!/bin/bash\nexec /bin/sleep 0.3\n")
    page.until(lambda v: v["robot"] is False)
    page.do(do="start", what="point")
    page.until(lambda v: v["job"]["notes"] and v["job"]["notes"][-1][0].startswith("cable: the robot's cable is not seen"))
    (lab / "ports/side/carrier").write_text("1\n")
    q = page.until(lambda v: v["job"]["asked"], 30)["job"]
    assert q["asked"]["before"] == [] and not any(n[0].startswith("cable:") for n in q["notes"])  # "not seen" is over
    (lab / "ports/usual/carrier").write_text("1\n")  # switched on
    page.do(do="answer", id=q["asked"]["id"], text="y\n")
    page.until(lambda v: "ssh: OK" in [n[0] for n in v["job"]["notes"]], 30)
    assert (lab / "g1").read_text() == "usual"
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None, 15)


def test_a_failed_update_says_the_reason(lab, page):
    program(lab / "bin/git", "#!/bin/bash\n[[ $* == *pull* ]] && { echo 'fatal: could not read from remote repository.'; echo; echo 'and the repository exists.'; exit 1; }\nexit 0\n")
    page.do(do="start", what="update")
    j = page.until(lambda v: v["job"] and v["job"]["code"] is not None)["job"]
    assert j["code"] and j["reason"] == "fatal: could not read from remote repository."


def test_a_broken_file_of_another_program_only_loses_its_own_buttons(lab, page):
    good = dict(title="Tools", items=[dict(title="Look", run=["true"])])
    for name, text in (("a", "[1]"), ("b", "{"), ("c", '{"title": "x", "items": ["y"]}'), ("d", json.dumps(good)), ("e", json.dumps(good))):
        (lab / "laptop" / name).mkdir()
        (lab / "laptop" / name / "g1-panel.json").write_text(text)
    assert [g["items"][0]["id"] for g in page.until(lambda v: len(v["more"]) > 1)["more"]] == ["d#0", "e#0"]


@linux
def test_a_crash_on_the_robot_is_not_a_normal_end(lab, page):
    (lab / "crash").touch()
    page.until(lambda v: v["robot"])
    page.do(do="start", what="point")
    page.answer("Did you hear", "Yes")
    page.answer("stand 1.5 m", "Continue")
    v = page.until(lambda v: v["job"]["code"] is not None)
    assert [n[1] for n in v["job"]["notes"] if n[0].startswith("information point: FAILED")] == ["bad"]


@linux
def test_the_icon(lab, page):
    """One command puts the icon on the desktop; the icon opens the page that runs already."""
    (lab / "laptop/Desktop").mkdir()
    shutil.copy(str(REPO / "start.sh"), str(lab / "Unitree/start.sh"))
    program(lab / "bin/xdg-open", "#!/bin/bash\necho $1 >>$LAB/opened.txt\n")
    program(lab / "bin/xdg-user-dir", "#!/bin/bash\necho $HOME/Desktop\n")
    for name in ("google-chrome", "chromium", "chromium-browser"):
        program(lab / "bin" / name, "#!/bin/bash\necho ${1#--app=} >>$LAB/opened.txt\n")
    r = subprocess.run(["bash", str(lab / "Unitree/start.sh")], env=dict(os.environ, DISPLAY=":0"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, universal_newlines=True, timeout=30)
    assert r.returncode == 0 and "click the icon" in r.stdout, r.stdout
    icon = lab / "laptop/Desktop/g1-robot.desktop"
    assert os.access(str(icon), os.X_OK) and (lab / "laptop/.config/autostart/g1-robot.desktop").exists() and (lab / "laptop/.local/share/applications/g1-robot.desktop").exists()
    line = next(x for x in icon.read_text().splitlines() if x.startswith("Exec="))[5:]
    subprocess.run(["bash", "-c", line], check=True, timeout=30)
    time.sleep(0.5)
    assert (lab / "opened.txt").read_text().split() == ["http://127.0.0.1:%d" % page.port] * 2
    if shutil.which("desktop-file-validate"):
        assert subprocess.run(["desktop-file-validate", str(icon)], stdout=subprocess.PIPE).stdout == b""
    assert page.do(do="login", value=False) is None and not (lab / "laptop/.config/autostart/g1-robot.desktop").exists()


@linux
@pytest.mark.parametrize("browser", ["chrome", "firefox"])
def test_in_a_real_browser(lab, page, tmp_path, browser):
    names = dict(chrome=("google-chrome", "chromium"), firefox=("geckodriver",))[browser]
    program_, node = next(filter(None, map(shutil.which, names)), None), shutil.which("node")
    if not program_ or not node or int(subprocess.run([node, "-p", "process.versions.node.split('.')[0]"], stdout=subprocess.PIPE).stdout) < 22:
        pytest.skip("needs %s and node 22" % names[0])
    (lab / "views.txt").write_text("tilt-up good")
    tools = lab / "laptop/tools"
    tools.mkdir(parents=True)
    (tools / "g1-panel.json").write_text(json.dumps(dict(title="Tools", items=[dict(title="Small check", run=["bash", "a.sh"])])))
    (lab / "laptop/tools2").mkdir()  # a second folder with the same title: another tab
    (lab / "laptop/tools2/g1-panel.json").write_text(json.dumps(dict(title="Tools", items=[dict(title="Other check", run=["true"])])))
    (tools / "a.sh").write_text('for q in First Second; do read -r -p "$q one? [y/n] " a; done\n[[ -e again ]] && { echo "It works now"; exit 0; }\ntouch again; echo "It is broken"; exit 1\n')
    out = Path(os.environ.get("PANEL_SHOTS", str(tmp_path / "shots"))) / browser
    out.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([node, str(REPO / "tests/browser/panel.mjs"), "http://127.0.0.1:%d/" % page.port, program_, str(out)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=150)
    print(r.stdout)
    assert r.returncode == 0, r.stdout[-3000:]
