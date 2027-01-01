"""The icon "G1 robot (practice)" on a Mac (panel/practice): it gets every new version by itself. A folder takes the place of GitHub. On a Mac only."""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

import pytest

from tests.test_panel import Page, free_port
from tests.test_session import REPO

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the icon is for a Mac")


def git(where, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where)] + list(a), check=True, stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()


class Mac:
    """A home folder with the icon in it, and the repository that it follows."""

    def __init__(self, tmp):
        self.home, self.hub, self.port = tmp / "home", tmp / "hub", free_port()
        self.folder = self.home / "Library/G1-robot-practice"
        (self.home / "Desktop").mkdir(parents=True)
        self.hub.mkdir()
        for name in ("panel", "greeter", "scripts", "tests"):
            shutil.copytree(str(REPO / name), str(self.hub / name), ignore=shutil.ignore_patterns("__pycache__"))
        (self.hub / "docs").mkdir()
        shutil.copy(str(REPO / "docs/ROBOT-DAY.md"), str(self.hub / "docs"))
        git(self.hub, "init", "-q", "-b", "open-day-experience")
        git(self.hub, "config", "uploadpack.allowFilter", "true")
        self.push("first")
        self.env = dict(os.environ, HOME=str(self.home), G1_PRACTICE_PORT=str(self.port), G1_PRACTICE_FROM="file://%s" % self.hub, G1_PRACTICE_EVERY="1")
        subprocess.run(["bash", str(self.hub / "panel/practice/install.sh")], env=self.env, check=True, stdout=subprocess.DEVNULL)

    def push(self, words):
        """A new version on "GitHub"."""
        time.sleep(1.1)  # two versions of one second have no order
        git(self.hub, "add", "-A")
        git(self.hub, "commit", "-q", "--allow-empty", "-m", words)
        return git(self.hub, "log", "-1", "--format=%h", "--abbrev=7")

    def click(self):
        began = time.monotonic()
        code = subprocess.run(["bash", str(self.folder / "open.sh"), "--quiet"], env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90).returncode
        return code, time.monotonic() - began

    def version(self):
        try:
            return json.loads(urllib.request.urlopen("http://127.0.0.1:%d/ping" % self.port, timeout=2).read())["version"]
        except OSError:
            return None

    def until(self, version, limit=40):
        end = time.monotonic() + limit
        while self.version() != version and time.monotonic() < end:
            time.sleep(0.2)
        assert self.version() == version, (self.folder / "start.log").read_text()


@pytest.fixture
def mac(tmp_path):
    m = Mac(tmp_path)
    yield m
    (m.folder / "watcher").write_text("nobody")
    subprocess.run(["pkill", "-f", str(m.folder)])


def test_every_click_brings_the_newest_version(mac):
    first = git(mac.hub, "log", "-1", "--format=%h", "--abbrev=7")
    assert (mac.home / "Desktop/G1 robot (practice).app/Contents/MacOS/practice").exists()
    assert mac.click()[0] == 0 and mac.version() == first
    text = Page(mac.port).get("/")[1]
    assert "Practice, version of " in text and "Robot connected" not in text
    page = mac.hub / "panel/page.html"
    page.write_text(page.read_text().replace("Report a problem</button>", "Report it now</button>"))
    second = mac.push("second")
    assert mac.click()[0] == 0 and mac.version() == second and "Report it now</button>" in Page(mac.port).get("/")[1]
    assert mac.click()[0] == 0 and mac.version() == second


def test_an_open_page_gets_it_by_itself_but_not_while_something_runs(mac):
    mac.click()
    first, page = mac.version(), Page(mac.port)
    page.until(lambda v: v["robot"])
    page.do(do="start", what="point")
    page.until(lambda v: v["job"]["asked"])
    second = mac.push("second")
    time.sleep(12)  # the watch looks every 5 s here
    assert mac.version() == first and mac.click()[0] == 0 and mac.version() == first
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None)
    time.sleep(12)
    assert mac.version() == first  # somebody reads the last page, or wants to report a problem
    page.do(do="writing", value=True)
    page.do(do="home")
    time.sleep(12)
    assert mac.version() == first  # and somebody writes a report
    page.do(do="writing", value=False)
    mac.until(second)


def test_without_internet_it_opens_what_it_has(mac):
    first = git(mac.hub, "log", "-1", "--format=%h", "--abbrev=7")
    mac.hub.rename(mac.hub.parent / "away")
    (mac.folder / "src/.git/index.lock").write_text("")  # and the last update was cut off
    code, took = mac.click()
    assert code == 0 and mac.version() == first and took < 30
    page = Page(mac.port)
    page.until(lambda v: v["robot"])
    page.do(do="start", what="update")
    job = page.until(lambda v: v["job"]["code"] is not None)["job"]
    assert job["code"] == 1 and "GitHub did not answer" in job["reason"]  # and it does not say "the newest program"
    page.do(do="home")
    (mac.hub.parent / "away").rename(mac.hub)
    second = mac.push("second")
    mac.until(second)


def test_a_version_that_does_not_start_is_left_out(mac):
    mac.click()
    first, server = mac.version(), mac.hub / "panel/server.py"
    good = server.read_text()
    server.write_text("this is no program\n")
    mac.push("broken")
    assert mac.click()[0] == 0 and mac.version() == first
    assert mac.click()[0] == 0 and mac.version() == first
    server.write_text(good)
    third = mac.push("repaired")
    assert mac.click()[0] == 0 and mac.version() == third


def test_it_follows_main_when_the_branch_is_gone(mac):
    mac.click()
    git(mac.hub, "checkout", "-q", "-b", "main")
    git(mac.hub, "branch", "-D", "open-day-experience")
    second = mac.push("merged")
    assert mac.click()[0] == 0 and mac.version() == second


@pytest.mark.parametrize("fault", ["if then fi (\n", "exit 1\n"])
def test_a_mistake_in_the_starter_itself_does_not_lock_the_icon(mac, fault):
    mac.click()
    first, starter = mac.version(), mac.hub / "panel/practice/open.sh"
    good = starter.read_text()
    starter.write_text("#!/bin/bash\n" + fault + good)
    mac.push("broken")
    mac.click()
    assert mac.version() == first
    starter.write_text(good)
    third = mac.push("repaired")
    mac.click()
    mac.until(third)


def network(mac, script):
    """Every connection to "GitHub" runs this first."""
    way = mac.home / "way.sh"
    way.write_text("#!/bin/bash\n" + script + '\nexec git-upload-pack "$@"\n')
    way.chmod(0o755)
    git(mac.folder / "src", "config", "remote.origin.uploadpack", str(way))


def test_a_click_on_start_while_it_fetches_leaves_somebody_to_watch(mac):
    mac.click()
    first, page = mac.version(), Page(mac.port)
    page.until(lambda v: v["robot"])
    network(mac, "touch %s; sleep 3" % (mac.home / "fetching"))
    second = mac.push("second")
    (mac.home / "fetching").unlink() if (mac.home / "fetching").exists() else None
    end = time.monotonic() + 20
    while not (mac.home / "fetching").exists() and time.monotonic() < end:
        time.sleep(0.05)
    page.do(do="start", what="point")
    page.until(lambda v: v["job"]["asked"])
    time.sleep(6)
    assert mac.version() == first
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None)
    page.do(do="home")
    mac.until(second)


def test_the_internet_goes_away_between_the_two_halves_of_an_update(mac):
    """Git deletes files before it has the new ones: then the version that worked would be broken."""
    first = git(mac.hub, "log", "-1", "--format=%h", "--abbrev=7")
    (mac.hub / "panel/duty.py").rename(mac.hub / "panel/duty2.py")
    for name in ("server.py", "trial.py"):
        f = mac.hub / "panel" / name
        f.write_text(f.read_text().replace("import duty", "import duty2 as duty") + "\n")
    second = mac.push("second")
    network(mac, "[[ -e %s ]] && exit 1; touch %s" % ((mac.home / "once",) * 2))
    assert mac.click()[0] == 0 and mac.version() == first
    network(mac, "")
    assert mac.click()[0] == 0 and mac.version() == second


def test_nobody_takes_the_practice_for_the_robot(mac):
    study = mac.home / "Desktop/Work/study"
    study.mkdir(parents=True)
    (study / "practise.command").write_text("")
    mac.click()
    page = Page(mac.port)
    v = page.until(lambda v: v["robot"])
    assert v["login"] is None  # the button "At login" is for Ubuntu
    page.do(do="report", text="strange")
    page.until(lambda v: v["saved"])
    text = next((mac.home / "Desktop").glob("G1 problem*.txt")).read_text()
    assert "PRACTICE, NO ROBOT     on a Mac." in text
    run = json.loads((mac.folder / "run/laptop/study/g1-panel.json").read_text())["items"][0]["run"]
    run[run.index("-c") + 1] = "env"  # what a Terminal that starts now would get
    got = subprocess.run(run, env=dict(os.environ, G1_PANEL_PORT="1", LAB="x"), stdout=subprocess.PIPE, universal_newlines=True).stdout
    assert "G1_" not in got and "LAB=" not in got and "HOME=%s\n" % mac.home in got
