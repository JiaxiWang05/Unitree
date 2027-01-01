"""The button "Report a problem": one file with everything that helps, and no key in it. Runs with the stand-in laptop of test_panel.py."""

import importlib.util
import json
import os
import subprocess
import sys
import time

import pytest

from tests.test_panel import Page, free_port, lab, linux, page  # noqa: F401  (fixtures)
from tests.test_session import REPO


@pytest.fixture(scope="module")
def report():
    spec = importlib.util.spec_from_file_location("problem_report", str(REPO / "panel/report.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_file_holds_what_helps(report, tmp_path):
    lines = ["Did you hear it? [y/n] y", "\x1b[31m12:00:01 greeter: state idle -> bid\x1b[0m"] + ["camera read failed; retrying"] * 7 + ["", "  visitor: where is the toilet", "OPENROUTER_API_KEY=sk-or-v1-0123456789abcdef0123456789abcdef", "token github_pat_0123456789abcdef0123456789"]
    to = report.write("It  does not\nanswer", [["The light", dict(colour="red", title="It sees nothing")], ["Empty", None], ["Key", "sk-or-v1-0123456789abcdef"]], [["its text", report.cut(lines)]], tmp_path)
    t = to.read_text(encoding="utf-8")
    assert to.parent == tmp_path and to.name.startswith("G1 problem 20") and to.suffix == ".txt" and not list(tmp_path.glob("*.part"))
    assert "It does not answer" in t and "It sees nothing" in t and "Empty" not in t
    assert "camera read failed; retrying   (7 times)" in t and "\x1b" not in t and "visitor: where is the toilet" in t
    assert "0123456789abcdef" not in t and t.count("sk-or-v1-...") == 2


def test_a_long_text_keeps_its_beginning_and_its_end(report):
    word = lambda i: "line " + "".join(chr(97 + int(d)) for d in str(i))  # not only another number: those are joined
    got = report.cut([word(i) for i in range(2000)] + ["12:00 it failed"] + [word(i) for i in range(2000, 5000)])
    assert got[0] == word(0) and got[-1] == word(4999) and "12:00 it failed" in got and len(got) == report.FIRST + report.LAST + 5 and any("3421 lines left out" in l for l in got)
    assert report.cut(["12:00:%02d battery %d%%" % (i, 90 - i) for i in range(50)]) == ["12:00:00 battery 90%", "   ... 48 more like this, the last one:", "12:00:49 battery 41%"]


def test_without_a_program_it_takes_the_newest_session(report, tmp_path):
    assert report.newest_log(tmp_path) == (None, [])
    for n, name in enumerate(("session-20270114-0900.log", "session-20270113-0900.log")):
        (tmp_path / name).write_text("text of %s\n" % name)
        os.utime(str(tmp_path / name), (1e9 - n, 1e9 - n))
    name, lines = report.newest_log(tmp_path)
    assert name.startswith("session-20270114-0900.log, last written ") and lines == ["text of session-20270114-0900.log"]


@linux
def test_a_click_while_it_talks_and_one_afterwards(lab, page):  # noqa: F811
    desk = lab / "laptop/Desktop"
    desk.mkdir(exist_ok=True)
    page.until(lambda v: v["robot"])
    page.do(do="start", what="openday")
    page.answer("Did you hear", "Yes")
    page.answer("stand 1.5 m", "Continue")
    page.until(lambda v: "POINT IS OPEN" in page.lines and v["duty"]["colour"] == "green")
    assert page.do(do="report", text="It says something strange") is None
    v = page.until(lambda v: v["saved"])
    assert v["job"]["code"] is None  # the robot goes on
    t = (desk / v["saved"]["name"]).read_text(encoding="utf-8")
    assert v["saved"]["folder"] == "Desktop"
    for words in ("It says something strange", "Open Day, started", "still running", "POINT IS OPEN", '"colour": "green"', "Robot connected        yes", "the big light: green", "Python"):
        assert words in t, words + "\n" + t
    page.do(do="stop")
    page.until(lambda v: v["job"]["code"] is not None)
    page.do(do="home")
    page.until(lambda v: v["job"] is None)
    time.sleep(1.1)  # the name of the file holds the second
    assert page.do(do="report") is None
    w = page.until(lambda w: w["saved"]["name"] != v["saved"]["name"])
    t = (desk / w["saved"]["name"]).read_text(encoding="utf-8")
    assert "(nothing written)" in t and "with code 0 after Stop" in t and "POINT IS OPEN" in t
    assert len(list(desk.glob("G1 problem*.txt"))) == 2 and json.dumps(w)


@pytest.fixture
def small(tmp_path):
    """The page with only the buttons of one folder, as practise.command of the study opens it: also on a Mac. small(buttons) -> page"""
    for name in ("study", "home/Desktop"):
        (tmp_path / name).mkdir(parents=True)
    running = []

    def start(items):
        (tmp_path / "study/g1-panel.json").write_text(json.dumps(dict(title="Study", items=items)))
        port = free_port()
        env = dict(os.environ, HOME=str(tmp_path / "home"), G1_PANEL_ONLY=str(tmp_path / "study"), G1_PANEL_PORT=str(port))
        running.append(subprocess.Popen([sys.executable, str(REPO / "panel/server.py")], env=env, stdout=subprocess.DEVNULL))
        for _ in range(200):
            try:
                page = Page(port)
                break
            except OSError:
                time.sleep(0.1)
        page.until(lambda v: v["more"])
        page.desk = tmp_path / "home/Desktop"
        return page

    yield start
    for p in running:
        p.terminate()
        p.wait(10)


def finish(page, title):
    """Click a button and wait until its program has ended."""
    item = next(i for g in page.now["more"] for i in g["items"] if i["title"] == title)
    before = page.now["job"]
    assert page.do(do="start", what=item["id"]) is None
    return page.until(lambda v: v["job"]["code"] is not None and (not before or v["job"]["began"] != before["began"]))["job"]


def saved(page, words=""):
    """Click "Save the report" -> its text."""
    time.sleep(1.1)  # the name of the file holds the second
    before = (page.now["saved"] or {}).get("at")
    assert page.do(do="report", text=words) is None
    return (page.desk / page.until(lambda v: v["saved"] and v["saved"]["at"] != before)["saved"]["name"]).read_text(encoding="utf-8")


def button(title, script):
    return dict(title=title, practice=True, run=["bash", "-c", script])


def test_a_page_only_for_practice(small, tmp_path):
    """The page shows the practice and nothing else can be started, robot or not."""
    page = small([dict(title="Next group", run=["touch", str(tmp_path / "recorded")]), button("Practise", "echo '>>> done: That was a whole group | Fine'")])
    v = page.now
    assert v["only"] and [[i["title"] for i in g["items"]] for g in v["more"]] == [["Practise"]] and not v["robot"]
    for what in ("point", "openday", "cameras", "tests", "update", "github", "study#0"):
        assert page.do(do="start", what=what) == "This page is only for practice."
    job = finish(page, "Practise")
    assert job["code"] == 0 and job["practice"] and job["done"] == ["That was a whole group", "Fine"] and not (tmp_path / "recorded").exists()


def test_the_report_keeps_the_run_that_failed(small):
    """After a fault people click "Try again" or look at something else first. The fault must be in the file all the same."""
    page = small([button("Crash", "echo 'THE CAUSE: no memory'; exit 3"), button("Healthy", "echo all is well"), button("Silent", "true")])
    t = saved(page)
    assert "nothing has run since this page was opened" in t and "no program has run on this laptop yet" in t
    assert finish(page, "Crash")["code"] == 3 and finish(page, "Healthy")["code"] == 0
    t = saved(page, "my key is sk-or-v1-0123456789abcdef0123")
    day = time.strftime("%d %b ")
    assert "THE CAUSE: no memory" in t and "with code 3" in t and "the program before it: Crash" in t and "the program's text: Healthy" in t
    assert day in t.split("Program before it")[1].splitlines()[0] and "started: Crash" in t and "ended with code 3: Crash" in t
    assert "0123456789abcdef" not in t and "my key is sk-or-v1-..." in t
    finish(page, "Silent")
    assert "(it has printed nothing)" in saved(page)


def test_a_long_run_keeps_its_start_and_its_faults(small):
    """Most lines of a day are the same but for the time and the battery. What went wrong at noon must be there in the evening."""
    day = ("import sys; w = lambda i: ''.join(chr(97 + int(d)) for d in str(i)); print('Log: session-1.log'); [print('talk', w(i)) for i in range(%d)]; print('12:00:01 provider openrouter unavailable (402)'); "
           "[print('12:00:%%02d robot status: battery %%d' %% (i %% 60, i)) for i in range(900)]; [print('chat', w(i)) for i in range(1600)]; print('THE END')")
    page = small([dict(title=name, practice=True, run=[sys.executable, "-c", day % n]) for name, n in (("Day", 3000), ("Weeks", 21000))])
    finish(page, "Day")
    t = saved(page)
    assert "Log: session-1.log" in t and "talk b\n" in t and "provider openrouter unavailable (402)" in t and "the faults among them" in t and "THE END" in t
    assert t.count("robot status") <= 2 and "are not kept" not in t
    finish(page, "Weeks")
    t = saved(page).split("the program before it")[0]
    assert "Log: session-1.log" in t and "talk b\n" in t and "3423 lines are not kept" in t and "provider openrouter unavailable (402)" in t and "THE END" in t


def test_a_microphone_that_is_good_now_is_no_problem_any_more(small):
    page = small([button("Mics", "echo '>>> microphone 1: good'; echo '>>> microphone 2: has a problem'; echo '>>> microphone 2: good'; echo '>>> microphone 3: has a problem'")])
    assert [n[0] for n in finish(page, "Mics")["notes"]] == ["microphone 1: good", "microphone 2: good", "microphone 3: has a problem"]


def test_where_the_desktop_cannot_be_written(report, tmp_path, monkeypatch):
    desk, home = tmp_path / "gone/Desktop", tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(report, "desktop", lambda: desk)
    assert report.write("", [], []).parent == home and not list(tmp_path.glob("**/*.part"))
    with pytest.raises(OSError):
        report.write("", [], [], desk)
