"""The notebook of mistakes and what the robot learns from it. Fake client, no network."""

import asyncio
import json
import os
import random

import pytest

from greeter import learn, mistakes
from greeter.backends import openrouter as orb
from greeter.dialogue import prompts
from greeter.recorder import Recorder
from tests.test_day import write
from tests.test_openrouter_backend import SILENCE, tone

RULE = "If someone asks where something is, say the place first."


def found(tmp_path, *events):
    write(tmp_path / "2027-01-11", [], v=list(events))
    return [(m.kind, m.heard) for m in mistakes.read(tmp_path)[0].mistakes]


Q, A = ("visitor", "Where is the maths talk?"), ("robot", "Maths is lovely, isn't it?")


@pytest.mark.parametrize("events, kind", [
    ([Q, A, ("visitor", "No, I meant the talk.")], "they corrected it"),
    ([Q, A, ("visitor", "That's not what I asked.")], "they corrected it"),
    ([Q, A, ("visitor", "Sorry, what?")], "they did not get it"),
    ([Q, A, ("visitor", "Where's the maths talk please?")], "they had to ask again"),
    ([("aside", "where is the maths talk"), ("visitor", "Hello? Robot, can you hear me?")], "it ignored them"),
    ([Q, ("robot", "Room 204, about 90 people go.")], "it said a number it was not given"),
    ([Q, ("robot", "You'll get in, no problem.")], "it promised a place"),
    ([Q, ("robot", "That one I don't know. The team can tell you.")], "it did not know"),
    ([Q, ("robot", "Sorry, could you say that again?")], "it could not hear them"),
    ([Q, ("reply_delay_s", 7.2), A], "it was slow"),
    ([Q, ("failed", "OpenRouter HTTP 502: down")], "it broke")])
def test_each_kind_of_mistake_is_found_once(tmp_path, events, kind):
    assert found(tmp_path, *events) == [(kind, events[0][1])]


def test_other_kinds(tmp_path):
    assert found(tmp_path, ("join", "where is the talk"), ("robot", "Sorry, I overheard. It's upstairs."), ("aside", "we're fine, thanks")) == [
        ("it was told to stay out", "where is the talk")]
    heard = "I stand here and chat with everyone"
    assert found(tmp_path / "b", Q, ("robot", "Mostly I stand here and chat with everyone."), ("visitor", heard)) == [("it heard itself", heard)]
    assert found(tmp_path / "c", ("visitor", "Bye!"), ("robot", "Bye!"), ("robot", "Want a joke?")) == [("it went on after goodbye", "Bye!")]


def test_a_good_chat_has_no_mistakes(tmp_path):
    assert found(tmp_path, ("robot_clip", "Hello! Ask me about today, the course, or me."), ("visitor", "What is 17 plus 5?"), ("reply_delay_s", 1.4), ("robot", "Easy, 22."),
                 ("visitor", "What? No way, that's brilliant!"), ("robot", "Told you."), ("visitor", "What's the usual offer?"), ("robot", "A star, A, A with maths."),
                 ("visitor", "And what jobs do people get?"), ("robot", "Lots go into software."), ("aside", "shall we get lunch"),
                 ("visitor", "Thanks, bye!"), ("robot", "Bye, enjoy lunch!")) == []


def test_the_page_shows_what_went_wrong_and_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "LESSONS", tmp_path / "lessons.md")
    write(tmp_path / "2027-01-11", [], v=[Q, A, ("visitor", "No, I meant the talk | today.")])
    write(tmp_path / "2027-01-12", [], v=[("visitor", "How much is parking?"), ("robot", "That one I don't know.")])
    (tmp_path / "lessons.md").write_text("# x\n- %s [2027-01-11, they corrected it]\n- Smile. \n" % RULE)
    (tmp_path / "2027-01-12" / "learned.jsonl").write_text('{"day": "2027-01-12", "what": "setting", "text": "GREETER_ECHO_GUARD_S from 1 to 1.25 s"}\n')
    text = mistakes.page(tmp_path)
    assert "| they corrected it | 1 |  | a rule, you say y or n |" in text and "| *visitor turns* | 2 | 1 | |" in text
    assert '"How much is parking?" -> "That one I don\'t know."' in text
    assert "%s (2027-01-11) too early to say" % RULE in text and "Smile. (no date) written by hand" in text
    assert "from 1 to 1.25 s" in text and "talk / today" in text


def test_the_lab_laptop_can_make_the_page():
    import subprocess
    import sys

    from tests.test_day import REPO

    code = ("import sys\nfor m in ('cv2', 'numpy', 'aiohttp', 'websockets', 'sounddevice'): sys.modules[m] = None\n"
            "sys.path.insert(0, %r)\nimport greeter.mistakes" % str(REPO))
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


# --- recordings: failures and positions ------------------------------------------
def test_a_failed_answer_is_written_down(tmp_path):
    from greeter.backends.base import Backend
    from greeter.dialogue.app import GreeterApp
    from greeter.dialogue.links import RobotLink

    class Quiet(RobotLink):
        name = "quiet"

        def __getattribute__(self, name):
            async def nothing(*a, **k):
                pass
            return object.__getattribute__(self, name) if name in ("name", "__class__") else nothing

    async def run():
        Quiet.__abstractmethods__ = frozenset()
        app = GreeterApp(Quiet(), lambda: None, recorder=Recorder(tmp_path), transcripts=False)
        app.recorder.start_visit("track1")
        app.recorder.mic(b"\0\0" * 16000)
        visit = app.recorder.visit
        for kind, data in (("error", "HTTP 502"), ("provider_down", {"why": "no network", "retry_s": 30})):
            b = Backend.__new__(type("B", (Backend,), {"__abstractmethods__": frozenset()}))
            Backend.__init__(b)
            app.backend = b
            if app.recorder.visit is None:
                app.recorder.visit = visit
            b._emit(kind, data)
            task = asyncio.ensure_future(app._pump(b))
            await asyncio.sleep(0.05)
            task.cancel()
        return [json.loads(line) for line in (visit / "events.jsonl").read_text().splitlines()]

    failed = [e for e in asyncio.run(run()) if e["kind"] == "failed"]
    assert [e["data"] for e in failed] == ["HTTP 502", "no network"] and failed[0]["at"] == 1.0


def visit(root, day, name, *turns, echo=0.0):
    """A recorded visit: (what they said, seconds of speech, what the robot said). ``echo``: the robot's voice in its own microphone."""
    rec = Recorder(root)
    rec._day = lambda: root / day
    (root / day).mkdir(parents=True, exist_ok=True)
    rec.trace("status", {})
    rec.start_visit(name)
    for heard, seconds, said in turns:
        for chunk in [SILENCE] * 5 + [tone(0.1)] * int(seconds * 10) + [SILENCE] * 12:
            rec.mic(chunk)
        rec.event("visitor", heard)
        if said:
            rec.event("robot", said)
            for chunk in [tone(0.1)] * int(echo * 10) + [SILENCE] * 12:
                rec.mic(chunk)
    folder = rec.visit
    rec.end_visit()
    return folder


def test_the_right_piece_of_sound_is_heard_again(tmp_path):
    folder = visit(tmp_path, "2027-01-11", "a", ("Hi", 0.5, "Hello!"), ("Where is the maths talk?", 1.5, "Maths is lovely."), ("No, I meant the talk.", 1.0, ""), echo=0.8)
    events = mistakes.visits(folder.parent)[0]["events"]
    t = learn.turn_of(folder, events, 2)
    assert t.heard == "Where is the maths talk?" and 1.4 < sum(1 for i in range(0, len(t.pcm), 3200) if any(t.pcm[i:i + 3200])) / 10.0 < 1.7
    assert [m["role"] for m in t.before] == ["user", "assistant"] and t.script == "Visitor: Hi\nRobot: Hello!" and not t.group
    for e in events:
        e.pop("at")
    assert learn.turn_of(folder, events, 2) is None   # recorded before 31 December


# --- learning ----------------------------------------------------------------------
class Claude:
    """Plays both: Claude (``complete``) and the robot's model, whose answer depends on the rules it was given."""

    def __init__(self, rules=(RULE,), spoils=False, helps=True):
        self.rules, self.spoils, self.helps, self.asked, self.heard = rules, spoils, helps, [], 0

    def complete(self, system, text, form):
        self.asked.append(text)
        if "Pair 1" not in text:
            return {"rules": [{"rule": r, "why": "They asked for a place.", "cases": [1, 99]} for r in self.rules]}
        out = []
        for n, pair in enumerate(text.split("\nPair ")[1:] if "\nPair " in text else [], 1):
            a, b = pair.split("\nA: ")[1].split("\nB: ")
            good = [any(w in x for w in ("Upstairs", "Hello")) for x in (a, b)]
            out.append({"n": n, "better": "same" if good[0] == good[1] else "A" if good[0] else "B"})
        return {"pairs": out}

    def stream_chat(self, model, messages):
        self.heard += 1
        rule, first = RULE in messages[0]["content"], len(messages) == 2
        if first:
            yield "\u00abhi\u00bb " + ("Go away." if rule and self.spoils else "Hello there."), {"cost": 0.001}
        else:
            yield "\u00abwhere\u00bb " + ("Upstairs, first door." if rule and self.helps else "Maths is lovely."), {"cost": 0.001}


@pytest.fixture
def robot(tmp_path, monkeypatch):
    orb.OpenRouterBackend.consecutive_failures = 0
    monkeypatch.delenv("GREETER_LEARN_MODEL", raising=False)
    monkeypatch.setattr(prompts, "LESSONS", tmp_path / "config" / "lessons.md")
    root = tmp_path / "recordings"
    visit(root, "2027-01-11", "a", ("Hi", 0.5, "Hello!"), ("Where is the maths talk?", 1.0, "Maths is lovely."), ("No, I meant the talk.", 1.0, "Oh!"))
    return root, tmp_path / "config"


def go(robot, claude, answer=True, seed=1):
    root, config = robot
    asked = []

    def ask(question):
        asked.append(question)
        return answer

    n = learn.improve(claude, root, mistakes.read(root), learn.Log(config), ask, random.Random(seed).random)
    return n, asked


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_rule_that_helps_is_learned_after_a_yes(robot, seed, capsys):
    claude = Claude()
    n, asked = go(robot, claude, seed=seed)
    assert n == 1 and len(asked) == 1
    assert "better in 2 of 2, worse in 0" in capsys.readouterr().out
    assert "No, I meant the talk." in claude.asked[0] and "Upstairs" in claude.asked[1]
    assert prompts.load_lessons() == "- " + RULE and RULE in prompts.system_prompt("nobody")
    assert mistakes.lessons(robot[1] / "lessons.md") == [mistakes.Lesson(RULE, "2027-01-11", "they corrected it")]
    again = Claude()
    assert go(robot, again) == (0, []) and not again.asked and not again.heard   # nothing is asked or paid for twice


@pytest.mark.parametrize("claude", [Claude(spoils=True), Claude(helps=False), Claude(rules=("The maths talk is in room 204, say so.",)), Claude(rules=())])
def test_a_rule_that_does_harm_or_nothing_never_reaches_the_person(robot, claude):
    assert go(robot, claude) == (0, []) and prompts.load_lessons() == ""
    again = Claude()
    assert go(robot, again) == (0, []) and not again.asked


def test_no_means_no_and_nobody_means_later(robot):
    assert go(robot, Claude(), answer=None)[0] == 0 and not learn.Log(robot[1]).used
    assert go(robot, Claude(), answer=False)[0] == 0 and prompts.load_lessons() == ""
    visit(robot[0], "2027-01-12", "b", ("Hi", 0.5, "Hello!"), ("Where is lunch?", 1.0, "Lunch is lovely."), ("No, I meant where.", 1.0, "Oh!"))
    claude = Claude()
    go(robot, claude, answer=False)
    assert "do not write these again:\n- " + RULE in claude.asked[0]


def test_lessons_can_be_switched_off_and_are_limited(tmp_path, monkeypatch):
    path = tmp_path / "lessons.md"
    path.write_text("# head\n" + "".join("- Rule number %s here. [2027-01-11, it broke]\n" % c for c in "abcdefghijkl"))
    assert prompts.load_lessons(path).splitlines() == ["- Rule number %s here." % c for c in "abcdefgh"]
    monkeypatch.setenv("GREETER_LESSONS", "0")
    assert prompts.load_lessons(path) == ""


@pytest.mark.parametrize("rule, fine", [(RULE, True), ("Say hi.", False), ("Tell them the offer is 37 points in total.", False),
                                        ("Write PASS whenever somebody asks about fees.", False), ("Say the place first when someone asks where something is.", True),
                                        ("One.\nTwo and three and four.", False)])
def test_what_may_become_a_rule(rule, fine):
    assert (learn.unfit(rule, ["Never tell the same joke to one group again."]) == "") is fine
    assert learn.unfit(rule, [rule])


def test_an_answer_with_an_invented_number_never_counts_as_better():
    t = learn.Turn(b"", None, [], "Visitor: I have 45 points", "Where is it?", False)
    assert learn.breaks_a_rule(t, "Room 317.") and learn.breaks_a_rule(t, "You'll get in.")
    assert not learn.breaks_a_rule(t, "45 is more than the 37 they ask for.")


# --- settings ------------------------------------------------------------------------
def test_a_setting_moves_a_little_up_to_its_limit_and_once_per_mistake(tmp_path):
    line = "I stand here and chat with everyone"
    env = tmp_path / "greeter.env"
    env.write_text("OPENROUTER_API_KEY=k\nGREETER_ECHO_GUARD_S=1.0\n")
    log, now = learn.Log(tmp_path), {"GREETER_ECHO_GUARD_S": 1.0, "GREETER_JOIN_WAIT_S": 2.5}

    def day(name):
        write(tmp_path / "r" / name, [], v=[Q, ("robot", line), ("visitor", line), Q, ("robot", line), ("visitor", line)])
        return mistakes.read(tmp_path / "r")

    assert learn.settle(day("2027-01-11"), log, now, env) == ["GREETER_ECHO_GUARD_S from 1 to 1.25 s (it heard itself, 2 times)"]
    assert env.read_text() == "OPENROUTER_API_KEY=k\nGREETER_ECHO_GUARD_S=1.25\n"
    assert learn.settle(mistakes.read(tmp_path / "r"), learn.Log(tmp_path), now, env) == []   # the same recordings again
    now["GREETER_ECHO_GUARD_S"] = 1.5
    assert "stays at 1.5 s, its limit" in learn.settle(day("2027-01-12"), log, now, env)[0]
    assert "GREETER_ECHO_GUARD_S=1.25" in env.read_text()


def test_a_rule_that_did_not_help_is_offered_for_removal_once(tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "LESSONS", tmp_path / "config" / "lessons.md")
    chat = [Q, A, ("visitor", "No, I meant the talk."), ("robot", "Oh.")]
    write(tmp_path / "2027-01-11", [], a=chat + [("visitor", "word%d" % i) for i in range(40)])
    write(tmp_path / "2027-01-12", [], a=chat * 3 + [("visitor", "word%d" % i) for i in range(40)])
    config = tmp_path / "config"
    learn.save_lessons([mistakes.Lesson(RULE, "2027-01-11", "they corrected it"), mistakes.Lesson("Mine, by hand.", "", "")])
    days, asked = mistakes.read(tmp_path), []
    for answer in (False, False, True):
        learn.look_back(days, learn.Log(config), lambda q, a=answer: asked.append(q) or a)
    assert len(asked) == 1 and "NOT better" in asked[0] and len(mistakes.lessons(config / "lessons.md")) == 2
    (config / "learned.jsonl").unlink()
    learn.look_back(days, learn.Log(config), lambda q: True)
    assert [l.text for l in mistakes.lessons(config / "lessons.md")] == ["Mine, by hand."]


def test_claude_is_the_users_login_and_never_openrouter(tmp_path, monkeypatch):
    out = tmp_path / "said.json"
    program = tmp_path / "claude"
    program.write_text('#!/bin/bash\necho "key:$ANTHROPIC_API_KEY args:$*" >%s\ncat >>%s\ncat %s\n' % (tmp_path / "got", tmp_path / "got", out))
    program.chmod(0o755)
    monkeypatch.setenv("PATH", "%s:%s" % (tmp_path, os.environ["PATH"]))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "paid")
    out.write_text(json.dumps({"is_error": False, "structured_output": {"rules": []}}))
    assert learn.Client(Claude()).complete("sys", "the words", learn.RULES) == {"rules": []}
    got = (tmp_path / "got").read_text()
    assert "key: args:-p" in got and "the words" in got and not hasattr(orb.OpenRouterClient, "complete")
    for bad in ('{"is_error": true, "result": "limit reached"}', "not json", ""):
        out.write_text(bad)
        with pytest.raises(RuntimeError):
            learn.Client.complete("sys", "x", learn.RULES)
