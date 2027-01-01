#!/usr/bin/env python3
"""The control page for the lab's Ubuntu laptop. Click the icon "G1 robot"; this program answers on http://127.0.0.1:8790, only on this computer.

It starts the same scripts as before (scripts/robot-session.sh) in a terminal of its own that nobody sees, shows their steps, and turns their
questions into buttons. Passwords go straight to the program that asks; they are not kept, not shown and not written into any file.
Needs only the Python that comes with Ubuntu (3.8 or newer).

  python3 panel/server.py            start it (bash start.sh does this and opens the browser)

Other programs on this laptop can add their own buttons: a file g1-panel.json in a folder of the home folder, see more()."""
import codecs, fcntl, glob, hmac, json, os, pty, re, secrets, select, shutil, signal, socket, struct, subprocess, sys, termios, textwrap, threading, time
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import duty, trial
REPO = HERE.parent
PORT = int(os.environ.get("G1_PANEL_PORT", 8790))
ROBOT, LIVE_PORT = os.environ.get("G1_ROBOT", "192.168.123.164"), int(os.environ.get("G1_LIVE_PORT", 8080))
STATE = Path.home() / ".config/g1-menu"
SETTINGS = dict(webcam="chest", visitors=False, video=False, ready_day="", ready_with="", day="")
TOKEN = secrets.token_urlsafe(24)   # the page carries it; other web pages in the same browser do not know it
ANSI = re.compile(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|[()][A-Z0-9]|[=>])")
CLOCK = re.compile(r"\s*\d+:\d\d \| ")
BAD = re.compile(r"\bFAIL(ED)?\b|\bNONE\b|NO BRIO|\b(not|NOT) (heard|good|copied|seen|invited)\b|\(should not|NO goodbye|SILENT|has a problem|no OPENROUTER|CONFLICT|tilt the webcam|cannot see")
TITLES = [("1.", "Find the robot"), ("2.", "Prepare the microphone"), ("3.", "Install the newest program"), ("4.", "Connect the loudspeaker"), ("5.", "Write the settings"),
          ("6.", "Test the robot"), ("10.", "Check webcam and distance"), ("11.", "Check the talk"), ("13.", "Open the information point"), ("SUMMARY", "Finish")]
MORE = [("7.", "Test walking and the remote"), ("8.", "Test with standing visitors"), ("9.", "Trials for the paper"), ("12.", "Record a demo video"), ("Both cameras", "Open the cameras"), ("The robot has an older", "Install the newest program")]
ONLY_FIRST = ("2.", "3.", "5.", "6.", "10.", "11.")   # the later starts of a day leave these out
FILES = {"/icon.png": "image/png", "/archivo.woff2": "font/woff2", "/chest-full.webp": "image/webp", "/chest-rim.webp": "image/webp", "/head-full.webp": "image/webp", "/head-rim.webp": "image/webp"}
PATIENCE = 90   # seconds after Stop before the page offers to close the program by force: it copies the recordings first
# Questions with only one sensible answer after Start was pressed. Everything else is asked.
BY_ITSELF = [("Start the information point now?", "y")]


def run(*cmd, **kw):
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=kw.pop("timeout", 5), **kw).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def version():
    return run("git", "-C", str(REPO), "log", "-1", "--format=%h")


def question(line, quiet, secret):
    """What does the program ask, and how can it be answered? line = the last line, not ended yet. -> dict or None."""
    text = line.strip()
    if secret or re.search(r"(password|passphrase)[^:]*:$", text, re.I):
        words = text.rstrip(": ") or "Password"   # say whose password it is only when that is sure: the robot's must not go to GitHub
        whose = "The password of the robot" if "unitree" in text or ROBOT in text else "The password of this laptop" if re.search(r"\[sudo\]|laptop", text) else words[0].upper() + words[1:]
        return dict(kind="password", text=whose, detail=text)
    if re.search(r"\(yes/no(/\[fingerprint\])?\)\?$", text):
        return dict(kind="choice", text="This laptop has not met this robot before. Connect?", detail=text, options=[["Yes, connect", "yes\n"], ["No", "no\n"]])
    if text.endswith("[y/n]") or text.endswith("[y/n]:"):
        words = re.sub(r"\s*\[y/n\]:?$", "", text)
        return dict(kind="choice", text=words, options=[["Yes", "y\n"], ["No", "n\n"]])
    pairs = re.findall(r"(\w+) = ([^=]+?)(?=, \w+ = |: ?$|$)", text)
    if pairs and quiet > .4 and re.search(r"(^|[.?:] ?)\w+ = ", text):
        words = text[:text.index(pairs[0][0] + " = ")].strip()
        return dict(kind="choice", text=words or "What next?", options=[[w.strip()[:1].upper() + w.strip()[1:], ("" if k == "Enter" else k) + "\n"] for k, w in pairs])
    m = re.search(r"Press Enter(?:, then | to ([\w ]+)| when ([\w ]+))?", text)
    if m and quiet > .3 and (text[-1] in ".:)" or m[2]):
        label = (m[1] or m[2] or "Continue").strip().capitalize()   # "Press Enter to record, q to stop." -> a button "Record"
        words = text[:m.start()].strip() if m[0] != "Press Enter, then " else "%s Click Continue, then %s" % (text[:m.start()].strip(), text[m.end():].rstrip(": "))
        other = re.search(r"\b(\w) \+ Enter = (\w+)", text)   # "... q + Enter = cancel." is a second button
        return dict(kind="choice", text=words.strip() or "Ready?", options=[[label, "\n"]] + ([[other[2].capitalize(), other[1] + "\n"]] if other else []))
    if quiet > 1.5 and text[-1:] in ":?" and len(text) > 5:
        return dict(kind="text", text=text.rstrip(":"))
    return None


class Job:
    """One program in a terminal of its own."""

    def __init__(self, panel, title, cmd, cwd, answers=(), keys=(), stop="\x03", kind="session", plan=(), page=None, duty=False):
        self.panel, self.title, self.kind, self.keys, self.stop_key, self.answers, self.page = panel, title, kind, list(keys), stop, list(answers), page
        self.lines, self.line, self.steps, self.notes, self.asked, self.number, self.plan = [], "", [], [], None, 0, list(plan)
        self.trial = None   # the seven tests of the day before the Open Day
        self.done, self.counted = None, False   # done: what a small program says at its end, in big letters. counted: its clock has begun ("3:05 | All is well")
        self.duty, self.since = duty, None   # duty: Open Day, somebody looks after it who does not know it. since: when it began to talk
        self.open, self.now, self.killed = False, None, False   # open: it talks (or shows the cameras) now, so Stop lets it save first. now: what the person has to do at this moment, in big letters
        self.began, self.heard, self.code, self.stopping, self.answered, self.told = time.time(), time.monotonic(), None, None, -1, 0
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            for s in (signal.SIGINT, signal.SIGQUIT, signal.SIGHUP): signal.signal(s, signal.SIG_DFL)   # the icon starts this page with these switched off; then Stop would do nothing
            os.chdir(cwd)
            os.environ.update(G1_PANEL="1", TERM="dumb", GIT_TERMINAL_PROMPT="0")   # git says what is wrong and does not ask for a password of GitHub
            try:
                os.execvp(cmd[0], cmd)
            finally:
                os._exit(127)
        os.set_inheritable(self.fd, False)   # should this page ever restart meanwhile, the program is closed and not lost
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 160, 0, 0))
        threading.Thread(target=self.read, daemon=True).start()

    def secret(self):
        """Does the program read a password now? Then the terminal does not echo but still waits for whole lines."""
        try:
            flags = termios.tcgetattr(self.fd)[3]
        except (termios.error, OSError):
            return False
        return bool(flags & termios.ICANON) and not flags & termios.ECHO

    def read(self):
        decode = codecs.getincrementaldecoder("utf-8")("replace").decode
        while True:
            try:
                ready = select.select([self.fd], [], [], .15)[0]
                data = os.read(self.fd, 65536) if ready else None
            except OSError:   # Linux: the program has ended
                break
            if data == b"":
                break
            with self.panel.lock:
                if data:
                    self.heard = time.monotonic(); self.take(decode(data))
                self.look()
        code = os.waitpid(self.pid, 0)[1]
        with self.panel.lock:
            if self.line.strip(): self.end_line()
            self.code = os.WEXITSTATUS(code) if os.WIFEXITED(code) else -os.WTERMSIG(code)
            self.asked = None
            self.panel.ended(self)
            self.panel.changed()
        os.close(self.fd)

    def take(self, text):
        for part in re.split(r"(\r\n|\n|\r)", ANSI.sub("", text)):
            if part in ("\n", "\r\n"):
                self.end_line()
            elif part == "\r":
                self.fresh = True   # what comes now writes over this line
            elif part:
                if getattr(self, "fresh", False): self.line = ""
                self.fresh = False; self.line += part.replace("\x07", "")
                if CLOCK.match(self.line): self.counted = True
        self.panel.changed()

    def end_line(self):
        line, self.line, self.fresh = re.sub(r"^(\^C)+", "", self.line.rstrip()), "", False   # the terminal shows Stop as ^C
        self.lines.append(line); self.number += 1; del self.lines[:-3000]
        m = re.match(r"=+ (.+?) =+$", line)
        if m:
            name = next((t for k, t in TITLES + MORE if m[1].startswith(k) and self.kind != "more"), None) or textwrap.shorten(re.sub(r"^\d+\. ", "", m[1]), 60, placeholder=" ...")
            self.steps.append(name); self.now = None
            if self.kind == "tests": self.stopping = None   # only one step was stopped
            if any(m[1].startswith(k) for k, _ in MORE[:5]): self.open = True
            self.panel.reached(self, m[1])
        elif re.match(r"Port \S+\. Yes gives |robot answers ping$", line): self.notes = [n for n in self.notes if not n[0].startswith("cable: ")]   # "not seen" is over
        elif line.startswith(">>> done: "): self.done = (line[10:].split(" | ") + [""])[:2]
        elif self.kind == "more" and line.startswith(">>> now: "): self.now = (line[9:].split(" | ") + [""])[:2]
        elif line.startswith(">>> open: "): self.open, self.since = True, time.monotonic()
        elif re.match(r">>> (now: |stand on the )", line):   # the second one comes from greeter/robot/calibrate.py
            text = re.sub(r"\b(\d)\.0 m\b", r"\1 m", line[4:].replace("now: ", "", 1)); self.now = [text[0].upper() + text[1:], "Go there now" if text.lower().startswith("stand") else "Then click End this step"]
        elif self.now and re.match(r" +starting in \d$", line): self.now[1] = "%s. Then stay there for 8 seconds" % line.strip().capitalize()
        elif self.now and re.match(r" *[\d.]+ s +\d+ fps", line): self.now[1] = "It is looking at you: %.0f of 7 seconds" % float(line.split()[0])
        elif line.startswith(">>> "):
            self.now = None
            self.notes.append([line[4:300], "bad" if BAD.search(line) else "skip" if "skipped" in line else "ok"])
            self.panel.noted(self, line[4:])

    def look(self):
        """Is it waiting for an answer?"""
        if self.killed: return
        quiet, secret = time.monotonic() - self.heard, self.secret()
        text = self.line
        if secret and not text.strip() and quiet > .3:   # after a wrong password the message of ssh ends the line behind the question
            text = next((l for l in reversed(self.lines[-6:]) if re.search("password|passphrase", l, re.I)), "password:")
        q = question(text, quiet, secret) if text.strip() and quiet > .12 and self.answered != (self.number, len(self.line)) else None
        if q and not self.stopping:
            for words, answer in self.answers:
                if words in q["text"]:
                    self.lines.append("(answered by itself: %s)" % answer); self.number += 1
                    return self.answer(answer + "\n")
        if q:
            q = dict(q, id="%d-%d" % (self.number, len(self.line)), before=self.before(q["kind"]))
            if self.kind == "tests" and q["text"] == "What next?" and q["before"]: q["text"] = q["before"].pop()
        if q != self.asked:
            if q: self.stopping = None   # it goes on: the stop only ended one step
            self.asked = q; self.panel.changed()

    def before(self, kind):
        """The lines just before a question often say what to do. Of the robot's script only a note that something is wrong: the rest is too technical."""
        new = [l.strip() for l in self.lines[-min(self.number - self.told, 16):] if l.strip()] if self.number > self.told else []
        if kind == "password": return ["That password was not right. Try again"] if any(re.search("Permission denied|try again|incorrect", l) for l in new) else []
        if self.kind == "tests" and not (new and BAD.search(new[-1])): return [l for l in new[-6:] if re.match(r"[A-Z][a-z0-9]+[ ,]", l) and len(l) > 15 and "onnection to" not in l][-4:]
        if self.kind == "more" and self.plan:   # with steps: only what was said in this step; what came before is technical
            last = next((n for n, l in enumerate(reversed(new)) if l.startswith("===")), len(new)); new = new[len(new) - last:]
        if self.kind == "more": return [l for l in new[-6:] if not re.match(r"===|>>> |OK ", l)][-4:]
        return [l[4:] for l in new if l.startswith(">>> ") and [l[4:300], "bad"] in self.notes][-3:]

    def answer(self, text):
        self.answered, self.asked, self.told, self.now = (self.number, len(self.line)), None, self.number + 1, None
        os.write(self.fd, text.encode()); self.panel.changed()

    def ends_all(self):
        """Does Stop end the whole program now? Yes at a question and as long as it does not talk: there is nothing to save yet."""
        return bool(self.asked) or not self.open and self.kind != "more"

    def stop(self):
        first, self.stopping = not self.stopping, self.stopping or time.time()
        if self.ends_all() or time.time() - self.stopping > PATIENCE:
            self.asked, self.killed = None, True   # like closing the terminal window; the script then closes the connection
            try: os.killpg(self.pid, signal.SIGHUP)
            except ProcessLookupError: pass   # it has just ended
        else: self.answer(self.stop_key if first and (self.counted or not (self.plan and self.kind == "more")) else "\x03")   # a second Ctrl-C does no harm: the script does not let it end the copying
        self.panel.changed()

    def view(self):
        last = next((l.strip()[:300] for l in [self.line] + self.lines[:-51:-1] if l.strip()), "")   # also a line that is written again and again: time, loudness
        why = next((l for l in self.lines if re.match(r"(ssh|fatal|error): ", l)), last) if self.kind == "update" else last   # git says the reason first and general advice last
        said = [l.strip() for l in self.lines[-60:] if l.strip() and not l.startswith((">>> ", "==="))][-30:] if self.kind == "more" and self.code is not None else []   # of a small program the last lines are the result
        return dict(title=self.title, kind=self.kind, duty=self.duty, page=self.page, said=said, plan=self.plan, steps=self.steps, notes=self.notes[-40:], asked=self.asked, now=self.now, done=self.done, counted=self.counted, trial=self.trial.view() if self.trial else None, open=self.open, ends=self.ends_all(), keys=self.keys, began=self.began, code=self.code, last=last, reason=why if self.code else "",
                    patience=PATIENCE, stopping=self.stopping, number=self.number)


class Panel:
    def __init__(self):
        self.lock, self.news = threading.RLock(), threading.Condition()
        self.turn, self.job, self.robot, self.live, self.internet, self.newer, self.ready = 0, None, None, False, None, None, False   # newer: how many versions, None = not known
        self.version = self.now = version(); self.settings = dict(SETTINGS); self.before, self.linked, self.leaving, self.cable = None, linked(), False, False
        self.tried = trial.load(STATE / "open-day-trial.json")   # the last trial of the Open Day
        self.health, self.phone = None, None   # health: (what the robot says about itself, when)
        STATE.mkdir(parents=True, exist_ok=True)
        try: self.settings.update({k: v for k, v in json.loads((STATE / "panel.json").read_text()).items() if k in SETTINGS})
        except (OSError, ValueError, AttributeError): pass
        try: self.settings["webcam"] = "head" if (STATE / "webcam").read_text().strip() == "head" else "chest"   # the menu in the terminal keeps it here
        except OSError: pass
        self.new_day()
        for f in (self.watch_robot, self.watch_updates, self.watch_health): threading.Thread(target=f, daemon=True).start()

    # ---------- what the page shows
    def changed(self):
        with self.news: self.turn += 1; self.news.notify_all()

    def view(self):
        with self.lock:
            return dict(version=self.version, robot=self.robot, address="%s:%d" % (ROBOT, LIVE_PORT), live=self.live, internet=self.internet, newer=self.newer, settings=self.settings, login=(Path.home() / ".config/autostart/g1-robot.desktop").exists(),
                        first=not self.set_up_today(), job=self.job.view() if self.job else None, more=self.more(), busy=self.busy(), days=days(), linked=self.linked, cable=self.cable, duty=self.light() if self.job and self.job.duty else None, tried=self.tried,
                        phone=dict(url=self.phone.url, code=self.phone.code) if self.phone else None)

    def light(self):
        """What the person on duty sees, here and on the phone."""
        with self.lock:
            j, (health, at) = self.job if self.job and self.job.duty else None, self.health or (None, 0)
            job = j and dict(code=j.code, open=j.open, stopping=j.stopping, asked=j.asked, since=time.monotonic() - (j.since or time.monotonic()))
            new = health if j and j.since and at > j.since else None   # not what the program before has said
            return dict(duty.light(self.robot, job, new, time.monotonic() - at, self.internet), battery=(new or {}).get("battery"), visits=(new or {}).get("visits"))

    def new_day(self):
        """The best voice costs money and video needs a word to the people: both are chosen again every day."""
        if self.settings["day"] != time.strftime("%Y-%m-%d"): self.settings.update(day=time.strftime("%Y-%m-%d"), visitors=False, video=False); self.save()

    def busy(self): return self.job is not None and self.job.code is None

    def save(self):
        part = STATE / "panel.json.part"; part.write_text(json.dumps(self.settings, indent=1)); part.replace(STATE / "panel.json")
        (STATE / "webcam").write_text(self.settings["webcam"] + "\n"); self.changed()

    # ---------- watching
    def watch_robot(self):
        flag, turn = "-W" if sys.platform.startswith("linux") else "-t", 0
        while True:
            robot = ping(flag) or bool(self.robot) and ping(flag)   # one lost answer is not yet a pulled cable
            live = robot and reach(ROBOT, LIVE_PORT)
            net = reach("github.com", 443, 3) if turn % 8 == 0 or not self.internet else True
            cable = not robot and other_cable()
            if (robot, live, net, cable) != (self.robot, self.live, self.internet, self.cable):
                self.robot, self.live, self.internet, self.cable = robot, live, net, cable; self.changed()
            if not self.busy():
                with self.lock: self.new_day()
            turn += 1; time.sleep(2 if self.busy() else 4)

    def watch_health(self):
        """Only while it talks on an Open Day: asks the robot every 3 seconds how it is."""
        ask, shown = build_opener(ProxyHandler({})), None
        while True:
            j = self.job
            if j and j.duty and j.open and j.code is None:
                try:
                    got = json.loads(ask.open("http://%s:%d/health" % (ROBOT, LIVE_PORT), timeout=3).read(20000))
                    if isinstance(got, dict): self.health = (got, time.monotonic())
                except (OSError, ValueError): pass
            now = self.light() if j and j.duty else None
            if j and j.trial and j.open and not j.asked and j.code is None:
                with self.lock:
                    if j.trial.look(now, bool(self.phone and self.phone.tickets)): self.changed()
            if now != shown: shown = now; self.changed()
            time.sleep(3)

    def watch_updates(self):
        wait = 30
        while True:
            if not self.busy():
                env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
                if not linked(): env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"   # it would win over the laptop's own key
                try: got = subprocess.run(["git", "-C", str(REPO), "fetch", "-q"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, env=env).returncode == 0
                except (OSError, subprocess.SubprocessError): got = False
                n = run("git", "-C", str(REPO), "rev-list", "--count", "HEAD..@{u}") if got else ""; n = int(n) if n.isdigit() else None
                if n != self.newer: self.newer = n; self.changed()
                wait = 1800 if n is not None else min(wait * 2, 1800)   # at login the Wi-Fi is often not there yet
            time.sleep(wait)

    # ---------- doing
    def set_up_today(self): return self.settings["ready_day"] == time.strftime("%Y-%m-%d") and self.settings["ready_with"] == self.now

    def start(self, what, **more):
        with self.lock:
            if self.leaving: return "One moment, the page is starting again"
            if self.busy(): return "Something is running already. Stop it first."
            self.before = (what, more)
            s, script = self.settings, str(REPO / "scripts/robot-session.sh"); place = "--" + s["webcam"]
            if what in ("point", "openday"):
                day = what == "openday"   # visitors: always the best voice, never a video
                again = self.set_up_today() and not more.get("full")
                if not again: self.settings["ready_day"] = ""; self.save()   # stopped half way, it is not set up
                cmd = ["bash", script, "--again" if again else "--point", place] + ["--best-voice"] * bool(day or s["visitors"]) + ["--video"] * bool(s["video"] and not day)
                self.job = Job(self, "Open Day" if day else "Information point", cmd, str(REPO), BY_ITSELF, plan=[t for k, t in TITLES[:-1] if not (again and k in ONLY_FIRST)], duty=day)
                if day and more.get("trial"): self.job.trial, self.job.title = trial.Trial(), "Try the Open Day"
            elif what == "cameras": self.job = Job(self, "Cameras only", ["bash", script, "--cameras", place], str(REPO), kind="cameras")
            elif what == "copy": self.job = Job(self, "Copy the recordings", ["bash", script, "--copy"], str(REPO), kind="copy")
            elif what == "tests": self.job = Job(self, "All tests", ["bash", script, place], str(REPO), kind="tests")
            elif what == "github": self.job = Job(self, "Connect to GitHub", ["bash", str(REPO / "scripts/link-github.sh")], str(REPO), kind="more")
            elif what == "update": self.job = Job(self, "Update", ["git", "pull", "--ff-only"], str(REPO), kind="update")
            else:
                item = next((i for g in self.more() for i in g["items"] if i["id"] == what), None)
                if not item: return "There is no such button."
                self.job = Job(self, item["title"], item["run"], item["dir"], keys=item.get("keys", ()), stop=item.get("stop", "\x03"), kind="more", plan=[str(s) for s in item.get("steps", ())], page=[item["id"], item.get("page_title", "Results")] if item["page"] else None)
            self.changed()

    def reached(self, job, title):
        if title.startswith("13.") and job.kind == "session" and self.ready: self.settings.update(ready_day=time.strftime("%Y-%m-%d"), ready_with=version()); self.now = version(); self.save()

    def phone_off(self):
        if self.phone: threading.Thread(target=self.phone.close, daemon=True).start(); self.phone = None; self.changed()

    def noted(self, job, note):
        if note.startswith("deploy: "): self.ready = "OK" in note

    def ended(self, job):
        self.now, self.linked = version(), linked()
        if job.trial and job.trial.results:
            job.trial.end(job.code == 0 and bool(job.stopping)); self.tried = job.trial.summary()
            try: (STATE / "open-day-trial.json").write_text(json.dumps(self.tried, indent=1))
            except OSError: pass
        if job.kind == "update" and job.code == 0 and self.now != self.version: threading.Timer(1.5, self.restart).start()   # the page comes back by itself

    def restart(self):
        """The newer program of this page. Not while something runs: Stop would no longer reach it. The next Home tries again."""
        with self.lock:
            if self.busy() or self.leaving: return
            self.leaving = True
        os.execv(sys.executable, [sys.executable, str(HERE / "server.py")])

    def more(self):
        """Buttons of other programs on this laptop: ~/<folder>/g1-panel.json =
        {"title": "...", "items": [{"title": "...", "text": "...", "run": ["bash", "x.sh"], "dir": "a/b", "keys": [["a", "what it means"]], "stop": "q", "page": "x.md", "steps": ["First", "Second"]}]}
        With "steps" the page shows how far it is, and the keys (a third word = only while that word is shown) only while the program writes a clock again and again: "3:05 | All is well"."""
        out = []
        for path in sorted(glob.glob(str(Path.home() / "*/g1-panel.json")) + glob.glob(str(REPO / "*/g1-panel.json"))):   # beside this repository, or a folder in it
            try:
                g = json.loads(Path(path).read_text()); home = Path(path).parent
                items = [dict(i, id="%s#%d" % (home.name if home.parent == Path.home() else home.relative_to(REPO.parent), n), dir=str(home / i.get("dir", ".")), page=str(home / i["page"]) if i.get("page") else None) for n, i in enumerate(g["items"])]
                out.append(dict(title=str(g["title"]), text=str(g.get("text", "")), items=[i for i in items if isinstance(i.get("run"), list) and os.path.isdir(i["dir"])]))
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass   # a broken file only loses its own buttons
        return out

    def do(self, d):
        """One click. -> None or what went wrong, as a sentence."""
        what, job = d.get("do"), self.job
        if what == "start": return self.start(d.get("what"), full=bool(d.get("full")), trial=bool(d.get("trial")))
        if what == "again": return self.start(self.before[0], **self.before[1]) if self.before else "There is nothing to try again."
        if what == "set":
            with self.lock:
                k, v = d.get("key"), d.get("value")
                if k == "webcam" and v in ("chest", "head") or k in ("visitors", "video") and isinstance(v, bool): self.settings[k] = v; self.save(); return None
            return "This cannot be set."
        if what in ("answer", "stop", "key"):
            with self.lock:
                if not self.busy(): return "Nothing is running."
                if what == "stop": return job.stop()
                if what == "key": return job.answer(d["text"]) if any(d["text"] == k[0] for k in job.keys) else "There is no such key."
                if not job.asked or job.asked["id"] != d.get("id"): return "This question is over."
                chosen = next((label for label, text in job.asked.get("options", []) if text == d["text"]), "")
                job.answer(str(d["text"]))
                if chosen == "Cancel": job.stopping = time.time()   # it ends because the user wants it: not a problem
                return None
        if what == "trial":
            with self.lock:
                if not (self.busy() and job.trial and job.open): return "No trial is running."
                wrong = job.trial.answer(d.get("value")); self.changed(); return wrong
        if what == "phone":
            with self.lock:
                if not d.get("value"): self.phone_off(); return None
                if self.phone: return None
                where = duty.address()
                if not where: return "This laptop is in no Wi-Fi. Join one first."
                try: self.phone = duty.Phone(self.light, where, int(os.environ.get("G1_PHONE_PORT", 8791)))
                except OSError: return "The page for the phone could not be opened."
                self.changed(); return None
        if what == "home":
            with self.lock:
                if not self.busy(): self.job = None; self.phone_off(); self.changed()
                if not self.busy() and self.now != self.version: threading.Timer(.5, self.restart).start()   # a session fetched a newer program
            return None
        if what == "folder":
            (REPO / "recordings").mkdir(exist_ok=True); show(str(REPO / "recordings")); return None
        if what == "login": run("bash", str(HERE / "icons.sh"), "login", "on" if d.get("value") else "off"); self.changed(); return None
        return "Unknown button."


def linked():
    """Has this laptop its own key to the repository (scripts/link-github.sh)? None = not needed here."""
    return "g1-github" in run("git", "-C", str(REPO), "config", "core.sshCommand") if sys.platform.startswith("linux") else None


def other_cable():
    """Is a cable in a network port that is not set up for the robot and gives no internet? Then Start asks whether it goes to the robot (robot-session.sh, step 1)."""
    def there(p, name):
        try: return (p / name).read_text().strip()
        except OSError: return ""
    ports = [p.name for p in Path(os.environ.get("G1_PORTS", "/sys/class/net")).glob("*") if (p / "device").exists() and not (p / "wireless").exists() and not (p / "phy80211").exists() and there(p, "carrier") == "1"]
    addresses, ways = (run("ip", "-4", "-o", "addr"), run("ip", "route")) if ports else ("", "")
    if any(re.search(r"^\d+: %s +inet 192\.168\.123\." % re.escape(p), addresses, re.M) for p in ports): return False   # this one is set up
    return any(not re.search(r"^default .*dev %s( |$)" % re.escape(p), ways, re.M) for p in ports)


def ping(flag):
    try: return subprocess.run(["ping", "-c", "1", flag, "1", ROBOT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6).returncode == 0
    except (OSError, subprocess.SubprocessError): return False


def reach(host, port, limit=1.5):
    try: socket.create_connection((host, port), limit).close(); return True
    except OSError: return False


def show(path):
    tool = shutil.which("xdg-open") or shutil.which("open")
    if tool: subprocess.Popen([tool, path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def days():
    return sorted((p.parent.name for p in REPO.glob("recordings/*/DAY.md")), reverse=True)[:30]


def say():
    """The things to say from docs/ROBOT-DAY.md: [what you do, what should happen]."""
    try: rows = re.search(r"\| Do this.*\n\|[-| ]+\n((?:\|.*\n)+)", (REPO / "docs/ROBOT-DAY.md").read_text(encoding="utf-8"))
    except OSError: return []
    return [[c.strip() for c in r.split("|")[1:3]] for r in rows[1].splitlines()] if rows else []


def page_text(name, panel):
    """A page of results. Only known files, never a path from outside."""
    if name in days(): return (REPO / "recordings" / name / "DAY.md").read_text(encoding="utf-8", errors="replace")
    if name == "mistakes": path = str(REPO / "recordings/MISTAKES.md")
    else: path = next((i["page"] for g in panel.more() for i in g["items"] if i["id"] == name and i["page"]), None)
    return Path(path).read_text(encoding="utf-8", errors="replace") if path and os.path.exists(path) else None


def handler(panel):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a): pass

        def ours(self):   # only this computer, by its own name (another site cannot borrow the address)
            return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

        def send(self, code, kind, body):
            body = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer")): self.send_header(k, v)
            self.end_headers(); self.wfile.write(body)

        def allowed(self):
            given = self.headers.get("X-G1") or parse_qs(urlsplit(self.path).query).get("t", [""])[0]
            return self.ours() and hmac.compare_digest(given.encode(), TOKEN.encode())

        def do_GET(self):
            path = urlsplit(self.path).path
            if not self.ours(): return self.send(403, "text/plain", "no")
            if path == "/": return self.send(200, "text/html; charset=utf-8", (HERE / "page.html").read_text(encoding="utf-8").replace("@TOKEN@", TOKEN).replace("@SAY@", json.dumps(say()).replace("<", "\\u003c")))
            if path in FILES: return self.send(200, FILES[path], (HERE / "art" / path[1:]).read_bytes())
            if path == "/ping": return self.send(200, "application/json", json.dumps(dict(g1="panel", version=panel.version, busy=panel.busy(), pid=os.getpid())))
            if not self.allowed(): return self.send(403, "text/plain", "no")
            if path == "/news": return self.follow()
            if path == "/text":
                text = page_text(parse_qs(urlsplit(self.path).query).get("name", [""])[0], panel)
                return self.send(200, "text/plain; charset=utf-8", text) if text is not None else self.send(404, "text/plain", "nothing yet")
            self.send(404, "text/plain", "no")

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(min(size, 10000))
            if not self.allowed() or size > 10000: return self.send(403, "text/plain", "no")
            try: wrong = panel.do(json.loads(body))
            except (ValueError, KeyError, TypeError, OSError) as e: wrong = "That did not work: %s" % type(e).__name__
            self.send(200, "application/json", json.dumps(dict(wrong=wrong)))

        def follow(self):
            """Server-sent events: the whole state whenever something changes, and the new lines of the program."""
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store"); self.send_header("Connection", "close"); self.end_headers()
            turn, job, sent = -1, None, 0
            try:
                while True:
                    with panel.news:
                        if panel.turn == turn: panel.news.wait(10)
                        turn = panel.turn
                    with panel.lock:
                        v = panel.view()
                        if panel.job is not job: job, sent = panel.job, 0; v["fresh"] = True
                        if job: v["lines"] = job.lines[-min(job.number - sent, len(job.lines)):] if job.number > sent else []; sent = job.number
                    self.wfile.write(b"data: " + json.dumps(v).encode() + b"\n\n"); self.wfile.flush()
                    time.sleep(.1)
            except OSError: pass
            self.close_connection = True
    return Handler


def main():
    panel = Panel()
    try: server = ThreadingHTTPServer(("127.0.0.1", PORT), handler(panel))
    except OSError: raise SystemExit("port %d is in use: the control page is probably open already" % PORT)
    server.daemon_threads = True
    signal.signal(signal.SIGTERM, lambda *_: (panel.busy() and os.killpg(panel.job.pid, signal.SIGHUP), os._exit(0)))
    print("control page: http://127.0.0.1:%d" % PORT, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
