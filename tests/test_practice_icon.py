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
        code = subprocess.run(["bash", str(self.folder / "src/panel/practice/open.sh"), "--quiet"], env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90).returncode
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
    mac.until(second)


def test_without_internet_it_opens_what_it_has(mac):
    first = git(mac.hub, "log", "-1", "--format=%h", "--abbrev=7")
    mac.hub.rename(mac.hub.parent / "away")
    (mac.folder / "src/.git/index.lock").write_text("")  # and the last update was cut off
    code, took = mac.click()
    assert code == 0 and mac.version() == first and took < 30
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
