"""The day's page made from the recordings, the collector, and the facts behind the three common questions."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from greeter import clips, day
from greeter.dialogue import prompts

REPO = Path(__file__).resolve().parent.parent
FACTS = prompts.load_facts([prompts.FACTS])


def person(i, distance=1.2, facing=True):
    return {"id": i, "distance": distance, "facing": facing, "facing_for": 3.0, "present_for": 5.0}


def write(folder, trace, **visits):
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "trace.jsonl", "w") as f:
        for wall, kind, data in trace:
            f.write(json.dumps({"kind": kind, "data": data, "wall": wall}) + "\n")
    for name, events in visits.items():
        (folder / name).mkdir()
        with open(folder / name / "events.jsonl", "w") as f:
            for i, (kind, data) in enumerate(events):
                f.write(json.dumps({"kind": kind, "data": data, "wall": 100.0 + i}) + "\n")


def start(target, distance):
    return {"from": "idle", "to": "converse", "target": target, "distance": distance, "reason": "talk-spot speech"}


def results(folder):
    return {c.what: c for c in day.checks(folder, FACTS)}


def test_a_good_day_passes(tmp_path):
    write(tmp_path / "d", [(10.0, "tracks", {"people": [person(1)]}), (12.6, "tracks", {"people": [person(1)]}), (13.0, "state", start(1, 1.2))],
          a=[("usage", {"cost_usd": 0.25}), ("visitor", "What's a normal week like?"), ("reply_delay_s", 1.4), ("robot", "In first year it's about twenty hours of classes a week."),
             ("visitor", "Thanks, bye!"), ("reply_delay_s", 1.2), ("robot", "Bye, enjoy the talk!")])
    assert "OpenRouter: $0.25." in day.report(tmp_path / "d")
    r = results(tmp_path / "d")
    assert r["Left passers-by alone"].result == r["Answered quickly"].result == r["Stopped after goodbye"].result == "PASS"
    assert r["Noticed people who stood in front of it"].detail.startswith("median 3.0 s")
    assert r["Said only numbers it has been given"].result == r["Promised nobody a place"].result == "PASS"
    assert r["Did not push people who stayed silent"].result == "no data"  # says so, does not claim success


def test_a_bad_day_is_pointed_at(tmp_path):
    write(tmp_path / "d", [(10.0, "state", start(1, 3.4))],
          a=[("visitor", "Will I get in with BBC?"), ("reply_delay_s", 7.0), ("robot", "Sure, you'll get in! The offer is 45 points."),
             ("visitor", "Okay, goodbye."), ("robot", "Bye!"), ("robot", "Want to hear a joke?")],
          b=[("robot_clip", "Hello!"), ("robot", "Ask me about jobs."), ("robot", "Or my light.")],
          c=[("visitor", "hi"), ("robot", "Hello!"), ("aside", "shall we get lunch?")])
    r = results(tmp_path / "d")
    for what in ("Left passers-by alone", "Answered quickly", "Stopped after goodbye", "Said only numbers it has been given",
                 "Promised nobody a place", "Did not push people who stayed silent"):
        assert r[what].result == "LOOK", what
    assert "45 points" in r["Said only numbers it has been given"].detail
    assert r["Stayed out of talk between visitors"].result == "READ"


def test_numbers_from_the_programme_and_the_visitor_are_fine(tmp_path):
    write(tmp_path / "d", [], a=[("visitor", "What is 17 plus 5?"), ("robot", "17 plus 5? Easy. The talk is at 11:40 in room 204.")])
    (tmp_path / "d" / "today.csv").write_text("day,start,end,what,where\n2027-01-11,11:40,,Talk,Room 204\n")
    assert results(tmp_path / "d")["Said only numbers it has been given"].result == "PASS"


def test_what_people_asked_is_counted_by_visit(tmp_path):
    write(tmp_path / "d", [], a=[("visitor", "Do I need further maths?"), ("visitor", "And what grades?"), ("visitor", "How tall are you?")],
          b=[("visitor", "What jobs do people get?")])
    assert {name: n for name, n, _ in day.asked(tmp_path / "d")} == {"getting in": 1, "the robot": 1, "jobs": 1}
    assert "| getting in | 1 | Do I need further maths? / And what grades? |" in day.report(tmp_path / "d")


@pytest.mark.parametrize("text, found", [("thirty-five kilos", {35}), ("9,250 pounds", {9250}), ("twenty hours, not twenty one", {20, 21}),
                                         ("11:40", {11, 40}), ("nothing here", set())])
def test_numbers_in_words_and_digits(text, found):
    assert day.numbers(text) == found


@pytest.mark.parametrize("name, fact", [
    ("say_offer", "A*AA including an A in Mathematics"), ("say_maths", "A level Mathematics is needed"),
    ("say_test", "There is no admissions test for Computer Science at Durham"),
    ("say_coding", "Nobody needs to have coded before"), ("say_week", "about 20 hours of classes a week"),
    ("say_jobs", "More than nine in ten Computer Science graduates are in work or further study"),
    ("say_placement", "The company pays a salary")])
def test_every_instant_answer_about_the_course_stands_in_the_facts(name, fact):
    assert name in clips.READY and fact in FACTS


def test_the_common_questions_are_in_the_instructions_only_with_the_facts():
    assert "Can I get in?" in prompts.system_prompt("nobody") and "Never say whether they will get in" in prompts.system_prompt("anyone")
    assert "Can I get in?" not in prompts.system_prompt("nobody", facts="- The robotics talk is at 11.")
    assert "You do not know current fees" not in prompts.system_prompt()  # it does know them, from the facts


@pytest.fixture
def robot(tmp_path, monkeypatch):
    """A folder that plays the robot: `ssh` runs the command there."""
    home = tmp_path / "robot"
    config = home / ".config" / "g1-greeter"
    config.mkdir(parents=True)
    (config / "today.csv").write_text("day,start\n")
    (config / "greeter.env").write_text("SECRET")
    (config / "learned.jsonl").write_text('{"what": "setting", "day": "2027-01-11", "text": "a setting moved"}\n')
    today = subprocess.run(["date", "+%F"], env=dict(os.environ, TZ="GMT0BST,M3.5.0/1,M10.5.0"), stdout=subprocess.PIPE).stdout.decode().strip()
    folder = home / "g1-greeter" / "recordings" / today
    write(folder, [(10.0, "state", start(1, 1.0)), (200.0, "state", {"from": "converse", "to": "close", "reason": "goodbye"})],
          **{"101500-track 1": [("visitor", "How tall are you?"), ("robot", "I'm about one metre thirty tall.")]})
    (folder / "101500-track 1" / "mic.wav").write_bytes(b"\1\2" * 5000)
    ssh = tmp_path / "bin" / "ssh"
    ssh.parent.mkdir()
    ssh.write_text("#!/bin/bash\n[ -e %s/down ] && { echo 'no route' >&2; exit 255; }\nexport HOME=%s\nexec bash -c \"${@: -1}\"\n" % (tmp_path, home))
    ssh.chmod(ssh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", "%s:%s" % (ssh.parent, os.environ["PATH"]))
    return folder


def collect(to):
    r = subprocess.run([sys.executable, str(REPO / "scripts" / "collect.py"), "--to", str(to)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.returncode, r.stdout.decode()


@pytest.mark.skipif(sys.platform == "darwin", reason="needs GNU find, as on the robot")
def test_collect_copies_what_is_new_and_writes_the_page(robot, tmp_path):
    to = tmp_path / "mac"
    code, out = collect(to)
    here = to / robot.name
    assert code == 0 and "page:" in out, out
    assert (here / "101500-track 1" / "mic.wav").read_bytes() == b"\1\2" * 5000
    assert "How tall are you?" in (here / "DAY.md").read_text() and (here / "today.csv").is_file()
    assert not [p for p in to.rglob("*") if p.is_file() and ("env" in p.name or b"SECRET" in p.read_bytes())]
    notebook = (to / "MISTAKES.md").read_text()
    assert "a setting moved" in notebook
    assert "nothing new" in collect(to)[1]
    with open(robot / "101500-track 1" / "mic.wav", "ab") as f:  # the visit went on
        f.write(b"\3\4")
    assert "1 files copied" in collect(to)[1] and (here / "101500-track 1" / "mic.wav").stat().st_size == 10002
    (tmp_path / "down").write_text("")
    code, out = collect(to)
    assert code == 1 and "Open it yourself first" in out


def test_the_page_needs_no_camera_library():
    """The lab laptop has plain Python only."""
    code = ("import sys\nfor m in ('cv2', 'numpy', 'aiohttp', 'websockets', 'sounddevice'): sys.modules[m] = None\n"
            "sys.path.insert(0, %r)\nimport greeter.day" % str(REPO))
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
