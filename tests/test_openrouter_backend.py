"""OpenRouter cascade with a fake client: no network."""

import asyncio
import math
import struct
import time

import pytest

from greeter import cli
from greeter.backends import openrouter as orb


def tone(seconds, amp=8000, rate=16000):
    n = int(seconds * rate)
    return struct.pack("<%dh" % n, *(int(amp * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n)))


SILENCE = b"\x00\x00" * 1600   # 0.1 s


class FakeClient:
    def __init__(self, pieces, fail=None, tts_fail=False, delay=0.0):
        self.pieces, self.fail, self.tts_fail, self.delay = pieces, fail, tts_fail, delay
        self.requests, self.spoken = [], []

    def stream_chat(self, model, messages):
        self.requests.append(messages)
        if self.fail:
            raise self.fail
        for i, p in enumerate(self.pieces):
            time.sleep(self.delay)
            yield p, ({"cost": 0.0012, "total_tokens": 900} if i == len(self.pieces) - 1 else None)

    def speech(self, model, text, voice):
        if self.tts_fail:
            raise RuntimeError("no speech")
        self.spoken.append(text)
        return b"\x01\x00" * 480, 24000


@pytest.fixture(autouse=True)
def reset_failures():
    orb.OpenRouterBackend.consecutive_failures = 0


async def collect(backend, until=("turn_complete", "error", "provider_down", "opener_ready")):
    out = []
    async for e in backend.events():
        out.append(e)
        if e.kind in until:
            return out


async def speak(b, seconds=0.6):
    for chunk in [tone(0.1)] * int(seconds * 10) + [SILENCE] * 12:
        await b.send_audio(chunk)


def test_turn_hears_answers_sentence_by_sentence():
    async def run():
        client = FakeClient(["«what do", " you do?» I greet", " visitors. Come and", " say hi!"])
        b = orb.OpenRouterBackend(client=client)
        await b.open(b"\xff\xd8jpeg", "")
        await speak(b)
        events = await collect(b)
        history = list(b.history)
        await b.close()
        return client, events, history

    client, events, history = asyncio.run(run())
    kinds = [e.kind for e in events]
    assert kinds[0] == "user_activity" and "user_turn_end" in kinds and kinds[-1] == "turn_complete"
    assert [e.data for e in events if e.kind == "user_text"] == ["what do you do?"]
    assert [e.data.strip() for e in events if e.kind == "bot_text"] == ["I greet visitors.", "Come and say hi!"]
    assert client.spoken == ["I greet visitors.", "Come and say hi!"]
    assert all(e.rate == 24000 for e in events if e.kind == "audio")
    assert [e.data["cost_usd"] for e in events if e.kind == "usage" and not e.data.get("estimated")] == [0.0012]
    assert [p["type"] for p in client.requests[0][-1]["content"]] == ["input_audio", "image_url", "text"]
    remembered = history[-2]["content"]   # its own transcript only: no image, no audio kept
    assert [p["type"] for p in remembered] == ["text"]
    assert remembered[-1]["text"] == "(The visitor said: what do you do?)"


def test_instruction_echoed_as_a_quote_is_not_the_visitor():
    # 9 Dec: the wrap-up instruction came back as «...» and was logged as "visitor: Wrap up now..."
    async def run():
        client = FakeClient(["«Wrap up now in one short line.» Lovely chatting,", " enjoy the open day!"])
        b = orb.OpenRouterBackend(client=client)
        await b.send_text("Wrap up now in one short line.")
        events = await collect(b)
        await b.close()
        return client, events

    client, events = asyncio.run(run())
    assert [e for e in events if e.kind == "user_text"] == []
    assert client.spoken == ["Lovely chatting, enjoy the open day!"]


def test_answered_turns_keep_no_audio_in_the_history():
    # older clips in the history made the model re-hear and answer an earlier turn twice
    async def run():
        client = FakeClient(["«hello» Hi there!"])
        b = orb.OpenRouterBackend(client=client)
        await speak(b)
        await collect(b)
        b._speaking_until = 0.0   # the fake reply "played" instantly: the mic is open again
        await speak(b)
        await collect(b)
        requests = client.requests
        await b.close()
        return requests

    requests = asyncio.run(run())
    second = requests[1]
    audio_messages = [m for m in second if m["role"] == "user" and isinstance(m["content"], list)
                      and any(p.get("type") == "input_audio" for p in m["content"])]
    assert len(audio_messages) == 1 and audio_messages[0] is second[-1]


def test_noise_heard_as_question_mark_is_not_answered():
    async def run():
        client = FakeClient(["«?» Sorry, I couldn't", " quite catch that."])
        b = orb.OpenRouterBackend(client=client)
        await speak(b)
        events = await collect(b)
        history = list(b.history)
        await b.close()
        return client, events, history

    client, events, history = asyncio.run(run())
    assert client.spoken == [] and events[-1].kind == "turn_complete"
    assert [e for e in events if e.kind == "user_text"] == [] and len(history) == 1


def test_no_quote_and_leading_whitespace_is_spoken_once():
    async def run():
        client = FakeClient(["\n Hello there. ", "How are you?"])
        b = orb.OpenRouterBackend(client=client)
        await b.send_text("greet them")
        events = await collect(b)
        await b.close()
        return client

    assert asyncio.run(run()).spoken == ["Hello there.", "How are you?"]


def test_unclosed_quote_asks_again():
    async def run():
        client = FakeClient(["«what is this robot for"])
        b = orb.OpenRouterBackend(client=client)
        await speak(b)
        events = await collect(b)
        await b.close()
        return client, events

    client, events = asyncio.run(run())
    assert client.spoken == [orb.REASK] and events[-1].kind == "turn_complete"


def test_new_reply_stops_the_one_being_spoken():
    async def run():
        client = FakeClient(["One. ", "Two. ", "Three. ", "Four."], delay=0.05)
        b = orb.OpenRouterBackend(client=client)
        await b.send_text("first")
        await asyncio.sleep(0.02)
        await b.send_text("goodbye")
        events = await collect(b, until=("turn_complete",))
        await b.close()
        return events

    events = asyncio.run(run())
    assert "interrupted" in [e.kind for e in events]
    assert [e.kind for e in events].count("turn_complete") == 1


def test_cut_in_answers_with_the_speech_so_far():
    async def run():
        client = FakeClient(["«so much» Sorry to jump in!"])
        b = orb.OpenRouterBackend(client=client)
        for _ in range(8):
            await b.send_audio(tone(0.1))
        await b.cut_in("Cut in politely.")
        events = await collect(b)
        await b.close()
        return client, events

    client, events = asyncio.run(run())
    assert [p["type"] for p in client.requests[0][-1]["content"]][0] == "input_audio"
    assert "user_turn_end" in [e.kind for e in events]


def test_a_cough_is_not_a_turn():
    async def run():
        client = FakeClient(["Hi."])
        b = orb.OpenRouterBackend(client=client)
        await b.send_audio(tone(0.1))
        for _ in range(15):
            await b.send_audio(SILENCE)
        collecting = b._collecting
        await b.close()
        return client, collecting

    client, collecting = asyncio.run(run())
    assert not collecting and client.requests == []


def test_out_of_credit_switches_provider():
    async def run():
        b = orb.OpenRouterBackend(client=FakeClient([], fail=orb.OpenRouterError(402, "insufficient credits")))
        await b.send_text("hello")
        events = await collect(b)
        await b.close()
        return events

    assert asyncio.run(run())[-1].kind == "provider_down"


def test_repeated_failures_switch_provider():
    async def turn():
        b = orb.OpenRouterBackend(client=FakeClient([], fail=orb.OpenRouterError(502, "model is down")))
        await b.send_text("hello")
        events = await collect(b)
        await b.close()
        return events[-1]

    events = [asyncio.run(turn()) for _ in range(orb.FAILS_BEFORE_DOWN)]
    kinds = [e.kind for e in events]
    assert kinds[:-1] == ["error"] * (orb.FAILS_BEFORE_DOWN - 1) and kinds[-1] == "provider_down"
    assert events[-1].data["retry_s"] == orb.BACK_AFTER_S and "model is down" in events[-1].data["why"]   # not for the whole day


def test_speech_falls_back_to_espeak(monkeypatch):
    monkeypatch.setattr(orb, "espeak", lambda text: (b"\x02\x00" * 160, 16000))

    async def run():
        b = orb.OpenRouterBackend(client=FakeClient(["Hello there."], tts_fail=True))
        await b.send_text("greet")
        events = await collect(b)
        await b.close()
        return events

    audio = [e for e in asyncio.run(run()) if e.kind == "audio"]
    assert audio and audio[0].rate == 16000


def test_notes_ride_in_the_user_message():
    async def run():
        client = FakeClient(["Hello."])
        b = orb.OpenRouterBackend(client=client)
        await b.open(None, "A group of three is here.")
        await b.send_text("greet them")
        await collect(b)
        await b.close()
        return client

    sent = asyncio.run(run()).requests[0]
    assert [m["role"] for m in sent] == ["system", "user"]
    assert sent[-1]["content"][-1]["text"].startswith("Note for the robot: A group of three is here.")


def test_helpers():
    assert orb.split_heard("«hi» Hello.") == ("hi", "Hello.", True)
    assert orb.split_heard("  «half") == (None, "", False)
    assert orb.split_heard("Hello.") == (None, "Hello.", True)
    assert orb.unclosed_heard("«hi>> Hello.") == ("hi", "Hello.")
    assert orb.pcm_rate("audio/pcm;rate=22050") == 22050 and orb.pcm_rate("audio/pcm") == 24000
    assert orb.reasoning_for("qwen/qwen3.8-omni-flash") == {"enabled": False}
    assert orb.reasoning_for("~google/gemini-flash-latest")["effort"] == "low"
    assert len(orb.to_16k(b"\x01\x00" * 22050, 22050)) // 2 in range(15990, 16010)


def test_cli_openrouter_needs_its_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(SystemExit) as exc:
        cli.providers(cli.parse_args(["--backend", "openrouter", "--env-file", "/nonexistent"]))
    assert "OPENROUTER_API_KEY" in str(exc.value)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    names = [n for n, _ in cli.providers(cli.parse_args(["--backend", "openrouter"]))]
    assert names[0] == "openrouter:qwen/qwen3.8-omni-flash"


# --- faster replies: asking early, speech made in parallel --------------------------


async def chunks(b, *parts):
    for pcm, seconds in parts:
        for _ in range(int(round(seconds * 10))):
            await b.send_audio(pcm)
            await asyncio.sleep(0)


def test_the_model_is_asked_before_the_turn_is_over_but_nothing_is_said():
    async def run():
        client = FakeClient(["«hi» Hello there."])
        b = orb.OpenRouterBackend(client=client)
        await chunks(b, (tone(0.1), 0.6), (SILENCE, 0.5))
        await asyncio.sleep(0.1)
        asked_early, said_early = len(client.requests), list(client.spoken)
        await chunks(b, (SILENCE, 0.4))
        events = await collect(b)
        await b.close()
        return client, asked_early, said_early, events

    client, asked_early, said_early, events = asyncio.run(run())
    assert asked_early == 1 and said_early == []
    assert len(client.requests) == 1 and client.spoken == ["Hello there."]
    assert [e.kind for e in events][-1] == "turn_complete"


def test_going_on_after_a_pause_discards_the_early_answer():
    async def run():
        client = FakeClient(["«all of it» Got it."])
        b = orb.OpenRouterBackend(client=client)
        await b.add_note("be brief")
        await chunks(b, (tone(0.1), 0.6), (SILENCE, 0.5), (tone(0.1), 0.6), (SILENCE, 0.9))
        events = await collect(b)
        await b.close()
        return client, events

    client, events = asyncio.run(run())
    assert len(client.requests) == 2 and client.spoken == ["Got it."]
    first, last = (r[-1]["content"] for r in client.requests)
    assert len(last[0]["input_audio"]["data"]) > len(first[0]["input_audio"]["data"])  # the whole turn, not half
    assert "be brief" in last[-1]["text"]  # the note was not lost with the discarded request
    assert sum(e.kind == "user_turn_end" for e in events) == 1


def test_an_early_request_that_fails_is_tried_again():
    class Flaky(FakeClient):
        def stream_chat(self, model, messages):
            if not self.requests:
                self.requests.append(messages)
                raise orb.OpenRouterError(503, "busy")
            for x in super().stream_chat(model, messages):
                yield x

    async def run():
        client = Flaky(["«hi» Hello."])
        b = orb.OpenRouterBackend(client=client)
        await b.add_note("be brief")
        await speak(b)
        events = await collect(b)
        await b.close()
        return client, events

    client, events = asyncio.run(run())
    assert events[-1].kind == "turn_complete" and client.spoken == ["Hello."]
    assert "be brief" in client.requests[-1][-1]["content"][-1]["text"]


def test_sentences_are_made_in_parallel_and_played_in_order():
    class Slow(FakeClient):
        def speech(self, model, text, voice):
            time.sleep(0.4 if text.startswith("One") else 0.1)
            return super().speech(model, text, voice)

    async def run():
        b = orb.OpenRouterBackend(client=Slow(["One. ", "Two. ", "Three."]))
        t0 = time.monotonic()
        await b.send_text("count")
        events = await collect(b)
        took = time.monotonic() - t0
        await b.close()
        return events, took

    events, took = asyncio.run(run())
    assert [e.data.strip() for e in events if e.kind == "bot_text"] == ["One.", "Two. Three."]
    assert took < 0.48  # one after another would take at least 0.5 s


def test_bench_cuts_turns_and_times_them(tmp_path):
    from greeter import bench

    visit = tmp_path / "101500-track1"
    visit.mkdir()
    pcm = SILENCE * 10 + tone(0.8) + SILENCE * 12 + tone(0.5) + SILENCE * 12
    (visit / "mic.wav").write_bytes(orb.wav_bytes(pcm))
    turns = bench.collect(tmp_path, 5, -38.0)
    assert len(turns) == 2 and all(0.9 < len(t[1]) / 32000.0 < 2.5 for t in turns)
    r = asyncio.run(bench.run(["m"], turns, client=FakeClient(["«hi» Hello."])))["m"]
    assert len(r) == 2 and all(x["first"] is not None and x["heard"] == "hi" and x["error"] is None for x in r)


def test_facts_file_reaches_the_instructions(tmp_path):
    from greeter.dialogue import prompts

    f = tmp_path / "facts.md"
    f.write_text("# a comment\n- The robotics talk is at 11.\nnot a fact\n")
    facts = prompts.load_facts([f, tmp_path / "missing.md"])
    assert facts == "- The robotics talk is at 11."
    assert facts in prompts.system_prompt(facts=facts) and "Checked facts" not in prompts.system_prompt(facts="")
    assert "Unitree G1" in prompts.load_facts([prompts.FACTS])


def test_only_words_are_spoken_and_the_note_stays_private():
    assert orb.spoken("*waves* Hello (laughs) \U0001F600 that's **really** good, \u00a39,250") == "Hello that's really good, \u00a39,250"
    assert orb.spoken("The course (BSc) is fun") == "The course (BSc) is fun"
    assert orb.split_note("Hi! [likes games]") == ("Hi! ", "likes games") and orb.split_note("[likes ga") == ("", "likes ga")

    async def run():
        client = FakeClient(["\u00abI like games\u00bb Oh nice, a gamer. Me", " too! [likes ga", "mes; ask which one]"])
        b = orb.OpenRouterBackend(client=client)
        await speak(b)
        events = await collect(b)
        history = list(b.history)
        await b.close()
        return client, events, history

    client, events, history = asyncio.run(run())
    assert client.spoken == ["Oh nice, a gamer.", "Me too!"]
    assert [e.data for e in events if e.kind == "thought"] == ["likes games; ask which one"]
    assert history[-1]["content"].endswith("[likes games; ask which one]")   # it can use it next turn


class Replies(FakeClient):
    """A different reply for every request."""

    def stream_chat(self, model, messages):
        self.pieces = self.replies.pop(0)
        return super().stream_chat(model, messages)


def seconds_of_audio(message):
    data = next(p for p in message["content"] if p["type"] == "input_audio")["input_audio"]["data"]
    return len(orb.read_wav(orb.base64.b64decode(data))[0]) / 32000.0


def test_an_unfinished_sentence_is_waited_for(monkeypatch):
    monkeypatch.setattr(orb, "EARLY_S", 0.0)

    async def run():
        client = Replies([])
        client.replies = [["\u00abI was wondering if\u00bb ..."], ["\u00abI was wondering if you dance\u00bb Not today!"]]
        b = orb.OpenRouterBackend(client=client)
        await speak(b)
        first = await collect(b)
        await asyncio.sleep(0.05)   # the request winds up
        ears = b.ears_open()
        await speak(b)
        second = await collect(b)
        await b.close()
        return client, first, second, ears

    client, first, second, ears = asyncio.run(run())
    assert ears and [e.data for e in first if e.kind == "unfinished"] == ["I was wondering if"]
    assert not [e for e in first if e.kind in ("audio", "bot_text")]
    assert client.spoken == ["Not today!"]
    assert seconds_of_audio(client.requests[1][-1]) > 1.8 * seconds_of_audio(client.requests[0][-1])  # both halves


def test_an_unfinished_sentence_is_answered_if_nothing_more_comes(monkeypatch):
    monkeypatch.setattr(orb, "EARLY_S", 0.0)
    monkeypatch.setattr(orb, "HOLD_S", 0.2)

    async def run():
        client = Replies([])
        client.replies = [["\u00abI was wondering if\u00bb \u2026"], ["\u00abI was wondering if\u00bb Go on, ask me!"]]
        b = orb.OpenRouterBackend(client=client)
        await speak(b)
        await collect(b)
        second = await asyncio.wait_for(collect(b), 5)
        await b.close()
        return client, second

    client, second = asyncio.run(run())
    assert client.spoken == ["Go on, ask me!"] and [e.kind for e in second][0] == "user_turn_end"
    assert orb.FINISHED in client.requests[1][-1]["content"][-1]["text"]


def test_the_scene_goes_with_the_turn_but_not_into_the_history():
    async def run():
        client = FakeClient(["\u00abhello\u00bb Hi both!"])
        b = orb.OpenRouterBackend(client=client)
        b.set_scene("Around you now: 2 people near, 2 facing you.")
        await speak(b)
        await collect(b)
        history = str(b.history[1:])
        await b.close()
        return client, history

    client, history = asyncio.run(run())
    assert "2 people near" in client.requests[0][-1]["content"][-1]["text"] and "2 people near" not in history


def test_bench_compares_a_changed_prompt():
    from greeter import bench

    client = FakeClient(["\u00abhello\u00bb Hi!"])
    r = asyncio.run(bench.run(["m"], [("t", tone(0.5), None)], client, prompt="NEW PROMPT"))
    assert sorted(r) == ["m", "m (new prompt)"] and all(len(v) == 1 for v in r.values())
    assert [q[0]["content"].startswith("NEW PROMPT") for q in client.requests] == [False, True]
