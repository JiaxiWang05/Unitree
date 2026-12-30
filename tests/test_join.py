"""Helping once with something overheard: one visitor asks another, who does not know or does not answer. Fake client, no network."""

import asyncio

import pytest

from greeter import day
from greeter.backends import openrouter as orb
from greeter.dialogue.explain import explain
from greeter.dialogue.machine import DialogueConfig, SendText, PlayClip, State
from tests.test_day import results, start, write
from tests.test_dialogue import p, snap, ticks
from tests.test_openrouter_backend import SILENCE, FakeClient, Replies, chunks, collect, speak, tone
from tests.test_point import TWO, chat, kinds

ASKED = "\u00abwhere is the maths talk\u00bb WAIT Sorry, I overheard. It's in room one."


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    orb.OpenRouterBackend.consecutive_failures = 0
    monkeypatch.setattr(orb, "ECHO_GUARD_S", 0.0)
    monkeypatch.setattr(orb, "EARLY_S", 0.0)
    monkeypatch.setattr(orb, "JOIN_WAIT_S", 0.3)


def backend(*replies, others=True, join=True):
    client = Replies([])
    client.replies = [list(r) if isinstance(r, tuple) else [r] for r in replies]
    b = orb.OpenRouterBackend(client=client)
    b.set_others(others)
    b.set_join(join)
    return client, b


def go(coro):
    """Never hangs: a test that waits for something that does not come fails."""
    async def limited():
        return await asyncio.wait_for(coro, 8)

    return asyncio.run(limited())


async def rest(b, seconds):
    """Everything that happens in the next ``seconds``."""
    await asyncio.sleep(seconds)
    return [b._events.get_nowait() for _ in range(b._events.qsize())]


@pytest.mark.parametrize("reply", [("\u00abno idea\u00bb JOIN Sorry, I overheard. It's in room one.",),
                                   ("\u00abno idea\u00bb J", "OIN", ": Sorry, I over", "heard. It's in room one."),
                                   ("\u00abno idea\u00bb [JOIN] {apologetic} Sorry, I overheard. It's in room one.",)])
def test_it_helps_when_the_other_does_not_know(reply):
    async def run():
        client, b = backend("\u00abwhere is the maths talk\u00bb PASS", reply)
        await speak(b)
        await collect(b)
        await asyncio.sleep(0.02)
        await speak(b)
        events = await collect(b)
        history, may = list(b.history), b.may_join
        await b.close()
        return client, events, history, may

    client, events, history, may = go(run())
    assert [s.split("} ")[-1] for s in client.spoken] == ["Sorry, I overheard.", "It's in room one."]
    assert [e.data for e in events if e.kind == "join"] == ["no idea"] and "user_text" not in kinds(events)
    assert kinds(events).index("join") < kinds(events).index("audio") and not may
    assert "where is the maths talk / no idea" in history[-2]["content"][0]["text"] and "joined in" in history[-2]["content"][0]["text"]
    assert "JOIN" not in history[-1]["content"]


def test_it_leaves_the_question_to_them_and_helps_if_nobody_answers():
    async def run():
        client, b = backend(ASKED)
        await speak(b)
        first = await collect(b)
        at_once = len([e for e in await rest(b, 0.05) if e.kind == "audio"])
        later = await rest(b, 0.6)
        history = list(b.history)
        await b.close()
        return client, first, at_once, later, history

    client, first, at_once, later, history = go(run())
    assert "aside" in kinds(first) and "audio" not in kinds(first) and at_once == 0
    assert kinds(later)[0] == "join" and kinds(later)[-1] == "turn_complete" and "audio" in kinds(later)
    assert "".join(e.data for e in later if e.kind == "bot_text").strip() == "Sorry, I overheard. It's in room one."
    assert history[-1]["content"] == "Sorry, I overheard. It's in room one." and len(client.requests) == 1


def test_it_keeps_quiet_when_somebody_answers():
    async def run():
        client, b = backend(ASKED, "\u00abroom one I think\u00bb PASS")
        await speak(b)
        events = await collect(b)
        await chunks(b, (SILENCE, 0.1), (tone(0.1), 0.6))   # the friend begins before the time is up
        await asyncio.sleep(0.5)
        await chunks(b, (SILENCE, 0.9))
        events += await collect(b) + await rest(b, 0.6)
        await b.close()
        return events

    events = go(run())
    assert "offer" in kinds(events) and "offer_dropped" in kinds(events)
    assert "join" not in kinds(events) and "audio" not in kinds(events)


def test_a_short_answer_while_it_was_thinking_starts_the_wait_again():
    async def run():
        client, b = backend(ASKED)
        lines = [orb._Line(b, "Room one.")]
        b._offer, b._missed = lines, [tone(0.1)]   # "Room one", said before the model had answered
        task = asyncio.ensure_future(b._offer_later(lines, "where", "Room one.", orb.time.monotonic() - 1.0))
        await asyncio.sleep(0.1)
        waiting = b._offer is lines
        b._drop_offer()
        await task
        await b.close()
        return waiting

    assert go(run())


def test_it_does_not_speak_after_they_have_left():
    async def run():
        client, b = backend(ASKED)
        await speak(b)
        await collect(b)
        b.set_others(False)
        events = await rest(b, 0.6)
        await b.close()
        return events

    assert set(kinds(go(run()))) == {"offer", "offer_dropped"}


@pytest.mark.parametrize("word", ["JOIN", "WAIT"])
def test_only_once_whatever_the_model_says(word):
    async def run():
        client, b = backend("\u00abno idea\u00bb %s Sorry, I overheard. Room one." % word, join=False)
        await speak(b)
        events = await collect(b) + await rest(b, 0.5)
        text = client.requests[0][-1]["content"][-1]["text"]
        await b.close()
        return client, events, text

    client, events, text = go(run())
    assert orb.JOIN_NOTE not in text and orb.GROUP_NOTE in text
    assert "aside" in kinds(events) and "audio" not in kinds(events) and "offer" not in kinds(events)


@pytest.mark.parametrize("word", ["JOIN", "WAIT"])
def test_one_person_alone_just_gets_the_answer(word):
    async def run():
        client, b = backend("\u00abwhere is it\u00bb %s It's upstairs." % word, others=False)
        await speak(b)
        events = await collect(b)
        await b.close()
        return client, events

    client, events = go(run())
    assert client.spoken == ["It's upstairs."] and [e.data for e in events if e.kind == "user_text"] == ["where is it"]


def test_an_empty_offer_of_help_is_silence():
    async def run():
        client, b = backend("\u00abno idea\u00bb JOIN")
        await speak(b)
        events = await collect(b)
        await b.close()
        return events

    events = go(run())
    assert "audio" not in kinds(events) and "error" not in kinds(events)


def test_a_normal_answer_that_starts_like_the_words_is_spoken():
    async def run():
        client, b = backend(("\u00abcan we\u00bb Jo", "in us, do. ", "Wait here."))
        await speak(b)
        await collect(b)
        await b.close()
        return client

    assert go(run()).spoken == ["Join us, do.", "Wait here."]


# --- the state machine -----------------------------------------------------------------------


def turn(d, t):
    d.on_user_activity(t)
    d.on_user_turn_end(t + 0.5)


def test_after_helping_it_leaves_them_alone():
    d = chat()
    assert d.may_join(1.0)
    turn(d, 1.5)
    d.on_join(3.0)
    d.on_bot_audio(2.0, 3.1)
    d.on_turn_complete(3.2, "Sorry, I overheard. It's in room one.")
    a = ticks(d, 3.3, 40.0, TWO)
    assert not d.may_join(5.0) and not [x for x in a if isinstance(x, (SendText, PlayClip))]   # no remark, no goodbye
    assert ("converse", "close", "long silence") in d.transitions


def test_if_they_turn_to_it_the_chat_is_normal_again():
    d = chat()
    turn(d, 1.5)
    d.on_join(3.0)
    d.on_bot_audio(1.0, 3.1)
    assert d.aside
    d.on_turn_complete(3.2, "Room one.")
    turn(d, 6.0)
    d.on_bot_audio(1.0, 7.0)
    assert not d.aside and not d.may_join(8.0)


def test_a_new_group_may_be_helped_again():
    d = chat()
    d.on_join(2.0)
    ticks(d, 2.1, 60.0, TWO)
    d.on_tracks(TWO, 60.0)
    d.state = State.CONVERSE
    assert not d.may_join(60.0)
    d.on_tracks(TWO, 125.0)
    assert d.may_join(125.0)   # the same people: after two minutes
    d.on_join(125.0)
    ticks(d, 125.1, 135.0, snap())   # everybody leaves
    d.on_tracks(TWO, 136.0)
    d.state = State.CONVERSE
    assert d.may_join(136.0)


def test_one_person_alone_or_switched_off_never():
    alone = chat(scene=snap(p()))
    assert not alone.may_join(1.0)
    assert not chat(DialogueConfig(join_every_s=0)).may_join(1.0)


def test_the_page_explains_it():
    d = chat()
    turn(d, 1.5)
    d.on_aside(3.0)
    d.on_turn_complete(3.0)
    assert "Help once with something it overheard" in [s["then"] for s in explain(d, 3.5)["steps"]]


def test_the_day_page_lists_what_it_said_uninvited(tmp_path):
    write(tmp_path / "d", [(13.0, "state", start(1, 1.2))],
          a=[("aside", "where is the maths talk"), ("offer", {"heard": "x", "line": "y"}), ("offer_dropped", None),
             ("join", "no idea"), ("robot", "Sorry, I overheard. It's upstairs.")])
    r = results(tmp_path / "d")["Helped with something it overheard"]
    text = day.report(tmp_path / "d")
    assert "(to each other, and it helps): no idea" in text
    assert "leaves it to them first): y" in text and "helped uninvited" in text
    assert r.result == "READ" and "no idea" in r.detail and "upstairs" in r.detail and "Left 1 questions" in r.detail
