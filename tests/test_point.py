"""Information point, asides, today's programme and UK time. Fake client, no network."""

import asyncio
import wave
from datetime import datetime

import pytest

from greeter import clips, clock, today
from greeter.backends import openrouter as orb
from greeter.dialogue import prompts
from greeter.dialogue.machine import (
    CloseSession, CutIn, Dialogue, DialogueConfig, LedMode, OpenSession, PlayClip, SendText, State, Stream, is_goodbye,
)
from tests.test_dialogue import p, snap, ticks
from tests.test_openrouter_backend import SILENCE, FakeClient, Replies, chunks, collect, seconds_of_audio, speak, tone

pytestmark = pytest.mark.usefixtures("fresh")


@pytest.fixture
def fresh(monkeypatch):
    orb.OpenRouterBackend.consecutive_failures = 0
    monkeypatch.setattr(clock, "offset_s", 0.0)
    monkeypatch.setattr(clock, "known", False)


def kinds(events):
    return [e.kind for e in events]


# --- they are talking to each other ---------------------------------------------------


@pytest.mark.parametrize("pieces", [["\u00abshall we go\u00bb PASS"], ["\u00abshall we go\u00bb P", "ASS."], ["\u00abshall we go\u00bb [PASS]"]])
def test_an_aside_is_not_answered(pieces):
    async def run():
        client = FakeClient(pieces)
        b = orb.OpenRouterBackend(client=client)
        b.set_others(True)
        await speak(b)
        events = await collect(b)
        history = list(b.history)
        await b.close()
        return client, events, history

    client, events, history = asyncio.run(run())
    assert orb.GROUP_NOTE in client.requests[0][-1]["content"][-1]["text"]
    assert client.spoken == [] and "audio" not in kinds(events) and "user_text" not in kinds(events)
    assert [e.data for e in events if e.kind == "aside"] == ["shall we go"]
    assert len(history) == 1   # it does not learn to be silent from its own silence


def test_the_next_answer_knows_what_they_said_to_each_other():
    async def run():
        client = Replies([])
        client.replies = [["\u00abshall we go to maths\u00bb PASS"], ["\u00abwhere is that\u00bb Room one."], ["\u00abthanks\u00bb Bye!"]]
        b = orb.OpenRouterBackend(client=client)
        b.set_others(True)
        for _ in range(3):
            await speak(b)
            await collect(b)
            await asyncio.sleep(0.01)
            b._speaking_until = 0.0
        await b.close()
        return client

    client = asyncio.run(run())
    second, third = (r[-1]["content"][-1]["text"] for r in client.requests[1:])
    assert "shall we go to maths" in second and "shall we go to maths" not in third
    assert "shall we go to maths" in str(client.requests[2][1]["content"]) and client.spoken == ["Room one.", "Bye!"]


def test_one_person_alone_is_always_answered():
    async def run():
        client = Replies([])
        client.replies = [["\u00abwhere is it\u00bb PASS"], ["\u00abwhere is it\u00bb Upstairs."]]
        b = orb.OpenRouterBackend(client=client)
        await speak(b)
        events = await collect(b)
        await b.close()
        return client, events

    client, events = asyncio.run(run())
    assert orb.GROUP_NOTE not in client.requests[0][-1]["content"][-1]["text"]
    assert orb.TO_YOU in client.requests[1][-1]["content"][-1]["text"]
    assert client.spoken == ["Upstairs."] and [e.data for e in events if e.kind == "user_text"] == ["where is it"]


def test_a_reply_that_starts_like_pass_is_spoken():
    async def run():
        client = FakeClient(["\u00abhow was it\u00bb P", "retty good. ", "Passable, even."])
        b = orb.OpenRouterBackend(client=client)
        b.set_others(True)
        await speak(b)
        events = await collect(b)
        await b.close()
        return client, events

    client, events = asyncio.run(run())
    assert client.spoken == ["Pretty good.", "Passable, even."] and "aside" not in kinds(events)


# --- listening while thinking ----------------------------------------------------------


class Thinking(Replies):
    """The first answer takes a while."""

    def stream_chat(self, model, messages):
        self.delay = 0.4 if not self.requests else 0.0
        return super().stream_chat(model, messages)


def test_going_on_while_it_thinks_is_heard_out(monkeypatch):
    monkeypatch.setattr(orb, "EARLY_S", 0.0)

    async def run():
        client = Thinking([])
        client.replies = [["\u00abwhere is\u00bb Where is what?"], ["\u00abwhere is the maths talk\u00bb Room one."]]
        b = orb.OpenRouterBackend(client=client)
        await b.add_note("be brief")
        await chunks(b, (tone(0.1), 0.6), (SILENCE, 0.9))
        await asyncio.sleep(0.05)
        thinking = b._busy
        await chunks(b, (tone(0.1), 0.7), (SILENCE, 0.9))
        events = await collect(b)
        await asyncio.sleep(0.5)   # the dropped answer would have come by now
        left = [b._events.get_nowait().kind for _ in range(b._events.qsize())]
        await b.close()
        return client, thinking, events, left

    client, thinking, events, left = asyncio.run(run())
    assert thinking and "went_on" in kinds(events) and client.spoken == ["Room one."]
    assert seconds_of_audio(client.requests[1][-1]) > 1.8 * seconds_of_audio(client.requests[0][-1])   # both halves
    assert "be brief" in client.requests[1][-1]["content"][-1]["text"] and "audio" not in left


def test_a_short_or_quiet_sound_does_not_stop_the_answer(monkeypatch):
    monkeypatch.setattr(orb, "EARLY_S", 0.0)

    async def run(sound):
        client = Thinking([])
        client.replies = [["\u00abwhere is it\u00bb Room one."]]
        b = orb.OpenRouterBackend(client=client)
        await chunks(b, (tone(0.1), 0.6), (SILENCE, 0.9))
        await asyncio.sleep(0.05)
        await chunks(b, *sound)
        events = await collect(b)
        await b.close()
        return client, events

    for sound in ([(tone(0.1), 0.3), (SILENCE, 0.3)], [(tone(0.1, amp=1200), 1.0)]):   # a cough; the hall
        client, events = asyncio.run(run(sound))
        assert client.spoken == ["Room one."] and "went_on" not in kinds(events)


def test_a_question_asked_during_an_aside_is_not_lost(monkeypatch):
    monkeypatch.setattr(orb, "EARLY_S", 0.0)
    monkeypatch.setattr(orb, "GO_ON_S", 9.0)   # only the catching up is tested here

    async def run():
        client = Thinking([])
        client.replies = [["\u00abask it\u00bb PASS"], ["\u00abrobot, where is it\u00bb Room one."]]
        b = orb.OpenRouterBackend(client=client)
        b.set_others(True)
        await chunks(b, (tone(0.1), 0.6), (SILENCE, 0.9))
        await asyncio.sleep(0.05)
        await chunks(b, (tone(0.1), 0.7))   # said while the model still decides about "ask it"
        await collect(b)
        await asyncio.sleep(0.05)
        await chunks(b, (SILENCE, 0.9))
        await collect(b)
        await b.close()
        return client

    client = asyncio.run(run())
    assert client.spoken == ["Room one."] and seconds_of_audio(client.requests[1][-1]) >= 1.5


def test_a_remark_gives_way_to_a_visitor_who_starts_speaking():
    async def run():
        client = Thinking([])
        client.replies = [["Fancy a joke?"], ["\u00abwhere is it\u00bb Room one."]]
        b = orb.OpenRouterBackend(client=client)
        await b.send_text("say something")
        await asyncio.sleep(0.05)
        await chunks(b, (tone(0.1), 0.7), (SILENCE, 0.9))
        await collect(b)
        await b.close()
        return client

    assert asyncio.run(run()).spoken == ["Room one."]


def test_a_recorded_line_is_not_heard_as_a_visitor():
    async def run():
        b = orb.OpenRouterBackend(client=FakeClient([]))
        b.mute_for(1.0)
        open_ = b.ears_open()
        await speak(b)
        await b.close()
        return open_, b.client.requests

    assert asyncio.run(run()) == (False, [])


def test_a_loud_hall_raises_the_threshold():
    async def run():  # inside a loop, as in the program: Python 3.8 (the robot) needs one to make a queue
        b = orb.OpenRouterBackend(client=FakeClient([]), speech_dbfs=-38.0)
        b.set_noise(-60.0)
        assert b.speech_dbfs == b._ears.speech_dbfs == -38.0
        b.set_noise(-35.0)
        assert b.speech_dbfs == b._ears.speech_dbfs == -25.0
        b.set_noise(-5.0)
        assert b.speech_dbfs == -20.0

    asyncio.run(run())


# --- sentences made beforehand -----------------------------------------------------------


def test_a_ready_sentence_plays_without_the_speech_model():
    async def run():
        client = FakeClient(["\u00abhow tall are you\u00bb {proud} I'm about one metre thirty tall! ", "Small but keen."])
        b = orb.OpenRouterBackend(client=client, ready={"say_height": ("I'm about one metre thirty tall.", b"\x07\x00" * 800)})
        await speak(b)
        events = await collect(b)
        rules = b.history[0]["content"]
        await b.close()
        return client, events, rules

    client, events, rules = asyncio.run(run())
    sound = [e for e in events if e.kind == "audio"]
    assert sound[0].data == b"\x07\x00" * 800 and sound[0].rate == 16000 and client.spoken == ["Small but keen."]
    assert "I'm about one metre thirty tall." in rules


def test_ready_sentences_only_in_the_voice_of_the_chat(tmp_path):
    client = FakeClient([])
    clips.render_openrouter(tmp_path, "k", "voice_a", "model/x", client=client)
    assert set(clips.load_ready("voice_a", "model/x", tmp_path)) == set(clips.READY)
    assert clips.load_ready("voice_b", "model/x", tmp_path) == {} and clips.load_ready("voice_a", "model/x", tmp_path / "none") == {}
    assert set(clips.load(tmp_path)) == set(clips.LINES)
    with wave.open(str(tmp_path / "say_g1.wav")) as w:
        assert w.getframerate() == 16000


# --- the state machine: asides -------------------------------------------------------------

TWO = snap(p(), p(tid=4, distance=1.6))


def chat(cfg=None, scene=TWO):
    d = Dialogue(cfg or DialogueConfig())
    d.start(0.0)
    d.on_tracks(dict(scene, spot_occupied=True), 0.5)
    d.on_spot_speech(1.0)
    assert d.state is State.CONVERSE
    return d


def test_nothing_is_said_into_their_conversation():
    d = chat()
    assert d.others(1.0)
    d.on_user_activity(1.5)
    assert LedMode("thinking") in d.on_user_turn_end(2.0)
    d.on_aside(3.0)
    assert LedMode("listening") in d.on_turn_complete(3.0)
    a = ticks(d, 3.1, 17.0, TWO)
    d.on_user_turn_end(17.0)   # they talk on: slow this time, and still no "let me think"
    a += ticks(d, 17.1, 22.0, TWO)
    d.on_aside(22.0)
    d.on_turn_complete(22.0)
    a += ticks(d, 22.1, 45.0, TWO)
    assert not [x for x in a if isinstance(x, (SendText, PlayClip))]
    assert ("converse", "close", "long silence") in d.transitions and CloseSession() in a


def test_a_group_that_talks_on_is_not_interrupted_with_an_apology():
    d = chat()
    a = []
    for t in range(2, 24):   # speech goes on and on
        a += d.on_user_activity(t) + ticks(d, t, t + 0.9, TWO)
    assert [x for x in a if isinstance(x, CutIn)] == [CutIn(prompts.GROUP_CUT_IN)]


def test_the_light_goes_green_again_when_they_go_on():
    d = chat()
    d.on_user_activity(1.5)
    d.on_user_turn_end(2.0)
    assert LedMode("listening") in d.on_user_activity(2.5) and not d.thinking


def test_the_time_limit_waits_for_a_pause():
    d = chat(DialogueConfig(max_visit_s=10.0, cut_in_s=0, silence_s=0))
    d.on_user_activity(9.0)
    ticks(d, 9.0, 14.0, TWO)
    assert d.state is State.CONVERSE
    d.on_user_turn_end(14.0)
    ticks(d, 14.1, 16.0, TWO)
    assert d.state is State.CONVERSE   # their question is still answered
    d.on_bot_audio(3.0, 16.0)
    ticks(d, 16.1, 18.9, TWO)
    assert d.state is State.CONVERSE   # and the answer is not cut off
    ticks(d, 19.0, 20.0, TWO)
    assert d.state is State.CLOSE


def test_the_time_limit_does_not_wait_for_ever():
    d = chat(DialogueConfig(max_visit_s=10.0, cut_in_s=0, silence_s=0))
    d.on_user_turn_end(10.0)   # an answer that never comes
    ticks(d, 10.1, 27.0, TWO)
    assert d.state is not State.CONVERSE


def test_no_let_me_think_into_the_first_thing_a_group_says():
    d = chat()
    d.on_user_activity(1.5)
    d.on_user_turn_end(2.0)   # nobody knows yet that they talk to each other
    assert not [x for x in ticks(d, 2.1, 8.0, TWO) if isinstance(x, PlayClip)]


@pytest.mark.parametrize("text, bye", [
    ("Okay, bye!", True), ("we've got to go", True), ("I have to go now", True), ("gotta go", True), ("See you later", True),
    ("Great, see you!", True), ("I'll see you there.", True), ("Thanks, we've got to go. Bye", True),
    ("Yes, I can see you, nice red scarf", False), ("I can see you have a camera", False), ("Nice to see you!", False), ("I see you.", False),
    ("You'll have to go up the stairs", False), ("I can't see you there", False),
    ("We have to go to the maths talk, where is it?", False), ("we have to go to the library", False), ("Is it bye or by?", False),
])
def test_what_counts_as_a_goodbye(text, bye):
    assert is_goodbye(text) is bye


# --- the state machine: information point -----------------------------------------------------

POINT = DialogueConfig(invite="nobody")


def at_point(tid=3, facing_for=0.5, distance=1.5, **kw):
    return p(tid=tid, distance=distance, facing_for=facing_for, **kw)


def point():
    d = Dialogue(POINT)
    d.start(0.0)
    return d


def test_the_point_calls_nobody_over():
    d = point()
    assert d.on_notice({"track_id": 3, "bbox": [0, 0, 1, 1], "distance": 2.0}, b"j", 1.0) == []
    assert ticks(d, 1.0, 10.0, snap(p(distance=2.0, facing_for=9.0))) == [] and d.state is State.IDLE


def test_green_light_and_ears_for_someone_at_the_point():
    d = point()
    a = d.on_tracks(snap(at_point()), 1.0)
    assert Stream(mic=True, video=False) in a and LedMode("listening") in a
    assert d.on_tracks(snap(dict(at_point(), facing=False)), 1.4) == []   # a glance at a friend changes nothing
    a = d.on_tracks(snap(), 4.0)
    assert Stream(mic=False, video=False) in a and LedMode("idle") in a


def test_a_question_at_the_point_is_answered_without_a_hello():
    d = point()
    d.on_tracks(snap(at_point()), 1.0)
    a = d.on_spot_speech(1.5)
    assert OpenSession(None, prompts.SPOT_NOTE) in a and d.state is State.CONVERSE and d.target_id == 3
    assert not [x for x in a if isinstance(x, (PlayClip, SendText))]


def test_someone_who_stands_there_silently_gets_one_hello():
    d = point()
    a = ticks(d, 1.0, 1.2, snap(at_point(facing_for=2.6)))
    assert OpenSession(None, prompts.POINT_NOTE, replay=False) in a and PlayClip("ask_me") in a and d.state is State.CONVERSE
    a = ticks(d, 1.3, 40.0, snap(at_point(facing_for=20.0)))
    assert d.state is State.IDLE and not [x for x in a if isinstance(x, PlayClip)]   # it went quiet, and says hello only once


def test_the_same_person_can_ask_again_at_once():
    d = point()
    here = snap(at_point())
    d.on_tracks(here, 1.0)
    d.on_spot_speech(1.5)
    d.on_user_turn_end(2.0)
    d.on_bot_audio(1.0, 3.0)
    d.on_turn_complete(3.0, "Room one.")
    a = ticks(d, 3.1, 30.0, here)   # they stand there and say nothing more
    assert d.state is State.IDLE and d._led == "listening"
    assert [x for x in a if isinstance(x, SendText)] == [SendText(prompts.POINT_NUDGE)]   # one remark, no goodbye
    assert OpenSession(None, prompts.SPOT_NOTE) in d.on_spot_speech(30.1)


def test_a_thank_you_after_the_goodbye_does_not_start_again():
    d = point()
    here = snap(at_point())
    d.on_tracks(here, 1.0)
    d.on_spot_speech(1.5)
    a = d.on_user_text("Great, bye!", 5.0)
    assert SendText(prompts.close_instruction("nobody")) in a
    d.on_turn_complete(5.5, "Enjoy!")
    ticks(d, 5.6, 9.0, here)
    assert d.state is State.IDLE and d.on_spot_speech(9.0) == []
    assert LedMode("listening") not in d.on_tracks(here, 9.0) and d._led == "idle"   # never green while it does not listen
    assert LedMode("listening") in d.on_tracks(here, 10.5) and d.on_spot_speech(10.5) != []
    d = point()   # and the same person much later
    d.on_tracks(here, 1.0)
    d.on_tracks(here, 20.0)
    assert d.on_spot_speech(20.0) != []


def test_the_point_in_the_instructions():
    text = prompts.system_prompt("nobody", facts="", programme="- 11:00: Talk. Where: Room 1.")
    assert "You are the information point today" in text and "Today's programme" in text and "Room 1" in text
    assert "information point" not in prompts.system_prompt("anyone", facts="", programme="")


# --- today's programme and the clock -------------------------------------------------------------

NOW = datetime(2027, 1, 11, 11, 40)
TABLE = """# comment
Day,Start,End,What,Where,Way,Note
2027-01-11,12:00,12:45,Talk B,Room 2,"up the stairs, left",
2027-01-11,11:30,12:15,Talk A,Room 1,,places left
2027-01-11,9.30,10:00,Talk Z,Room 9,,
2027-01-10,11:30,,Yesterday,Room 3,,
2027-01-11,25:00,,Bad time,Room 4,,
2027-01-11,13:00,12:00,Backwards,Room 5,,
11/01/2027,13:00,,Bad day,Room 6,,
2027-01-11,16:00,,,Room 7,,
"""


def test_the_table_is_read_and_its_mistakes_are_named(tmp_path):
    f = tmp_path / "today.csv"
    f.write_text(TABLE)
    items, problems = today.read(f, NOW)
    assert [i.what for i in items] == ["Talk Z", "Talk A", "Talk B"] and len(problems) == 4
    assert [int(q.split()[1]) for q in problems] == [7, 8, 9, 10]
    assert "- 12:00 to 12:45: Talk B. Where: Room 2. How to get there: up the stairs, left." in today.programme(f, NOW)
    assert today.right_now(items, NOW) == ("It is 11:40. On now: Talk A at Room 1, for another 35 minutes. "
                                           "Next: Talk B at Room 2, starts at 12:00, in 20 minutes.")
    assert today.right_now(items, NOW.replace(hour=17)).endswith("Nothing else starts today.")
    assert today.read(f, NOW.replace(day=12))[0] == [] and today.read(tmp_path / "none.csv", NOW) == ([], [])


def test_the_template_is_valid_and_empty():
    from pathlib import Path

    assert today.read(Path(__file__).parent.parent / "docs" / "today-template.csv", NOW) == ([], [])


def test_a_changed_table_counts_at_once(tmp_path, monkeypatch):
    import os

    monkeypatch.setattr(clock, "uk_now", lambda: NOW)
    f = tmp_path / "today.csv"
    t = today.Today(f)
    assert t.right_now() == ""
    f.write_text(TABLE)
    assert "Room 1" in t.right_now()
    f.write_text(TABLE.replace("Room 1", "Room 8"))
    os.utime(f, (1, 1))
    assert "Room 8" in t.right_now()


def test_uk_time(monkeypatch):
    assert clock.uk(datetime(2027, 1, 11, 9)).hour == 9 and clock.uk(datetime(2027, 6, 26, 9)).hour == 10
    assert clock.uk(datetime(2027, 3, 28, 0, 59)).hour == 0 and clock.uk(datetime(2027, 3, 28, 1)).hour == 2
    assert clock.uk(datetime(2027, 10, 31, 0, 59)).hour == 1 and clock.uk(datetime(2027, 10, 31, 1)).hour == 1
    monkeypatch.setattr(clock.time, "time", lambda: 1_000_000_000.0)   # 9 Sep 2001, 01:46:40 UTC
    clock.learn("Sun, 09 Sep 2001 01:54:40 GMT")   # this computer is 8 minutes slow
    assert clock.known and 479 < clock.offset_s < 482 and clock.uk_now().strftime("%H:%M") == "02:54"
    clock.learn("nonsense")
    clock.learn(None)
    assert 479 < clock.offset_s < 482
