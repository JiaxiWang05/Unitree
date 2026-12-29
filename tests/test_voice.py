"""Directions for the voice, and the raw sound that comes back."""

import asyncio
import math
import struct
import time

import pytest

from greeter import voices
from greeter.backends import openrouter as orb
from greeter.backends.spend import speech_cost
from greeter.voice import CUES, PcmDecoder, direct, keep_cues, strip_cues

VOXTRAL = "mistralai/voxtral-mini-tts-3-1"


def ints(n=4000, amp=9000):
    return struct.pack("<%dh" % n, *(int(amp * math.sin(i / 7.0)) for i in range(n)))


def floats(n=4000, amp=0.3):
    return struct.pack("<%df" % n, *(amp * math.sin(i / 7.0) for i in range(n)))


def decode(data, step=333):
    d = PcmDecoder()
    return b"".join(d.feed(data[i: i + step]) for i in range(0, len(data), step)) + d.finish()


def test_cues_are_translated_for_each_model_and_never_read_aloud():
    line = "{amused} Cruel first question. {CURIOUS} Are you testing me? {grins} {laugh} Ha!"
    assert strip_cues(line) == "Cruel first question. Are you testing me? Ha!"
    assert keep_cues(line) == "{amused} Cruel first question. {curious} Are you testing me? {laugh} Ha!"
    assert direct(VOXTRAL, line) == ("[emotion=amused]Cruel first question. [emotion=curious]Are you testing me? [laugh]Ha!", "")
    assert direct("elevenlabs/eleven-v4-turbo", line)[0].startswith("[amused] Cruel") and "[laughs] Ha!" in direct("elevenlabs/eleven-v4-turbo", line)[0]
    words, how = direct("google/gemini-3.8-flash-tts", line)
    assert words == strip_cues(line) and "amused, then curious" in how
    assert direct("hexgrad/kokoro-82m", line) == (strip_cues(line), "")
    assert strip_cues("Fine. {cur") == "Fine."


def test_no_cue_before_a_long_sentence_for_voxtral():
    long = "This one goes on, " * 8 + "and stops."
    assert direct(VOXTRAL, "{happy} " + long)[0] == long


def test_every_cue_reaches_voxtral_in_a_form_it_documents():
    known = set("amused angry anxious apologetic assertive bored calm confident confused curious determined disappointed disgusted "
                "excited frustrated happy playful proud reflective resigned sad sarcastic skeptical somber surprised tense tired "
                "urgent wistful".split())
    for cue in CUES:
        out = direct(VOXTRAL, "{%s} Hello." % cue)[0]
        assert out in ("[laugh]Hello.", "[chuckle]Hello.") or out[9:-7] in known


@pytest.mark.parametrize("lead", [0, 2, 4000, 4002])
def test_whole_numbers_stay_as_they_are(lead):
    data = b"\x00" * lead + ints()
    assert decode(data) == data


@pytest.mark.parametrize("amp", [6, 200, 30000])
def test_quiet_and_loud_whole_numbers_are_not_taken_for_floats(amp):
    assert PcmDecoder.kind_of(ints(amp=amp)) == "int16"


@pytest.mark.parametrize("lead", [0, 4000])
def test_floats_become_whole_numbers(lead):
    out = decode(b"\x00" * lead + floats())
    got = struct.unpack("<%dh" % (len(out) // 2), out)
    assert len(got) == 4000 + lead // 4 and 9000 < max(got) < 10000 and -10000 < min(got) < -9000


def test_a_very_short_or_silent_sound_is_kept():
    assert decode(ints(100)) == ints(100)
    assert decode(b"\x00" * 100) == b"\x00" * 100


class Streaming:
    """Sound in pieces, as from the real service; ``broken`` = models that fail."""

    def __init__(self, pieces, broken=(), cut=None, gap=0.05):
        self.pieces = pieces
        self.broken, self.cut, self.gap, self.used = broken, cut, gap, []

    def stream_chat(self, model, messages):
        for p in self.pieces:
            yield p, None

    def speech_stream(self, model, text, voice):
        self.used.append((model, text))
        if model in self.broken:
            raise RuntimeError("no such voice")
        for i in range(8):
            if self.cut == i:
                raise OSError("connection lost")
            yield b"\x01\x00" * 4800, 24000   # 0.2 s each
            time.sleep(self.gap)


def turn(client, text="hello"):
    async def run():
        b = orb.OpenRouterBackend(client=client)
        t0 = time.monotonic()
        await b.send_text(text)
        first, events = None, []
        async for e in b.events():
            if e.kind == "audio" and first is None:
                first = time.monotonic() - t0
            events.append(e)
            if e.kind in ("turn_complete", "error"):
                break
        took, history = time.monotonic() - t0, list(b.history)
        await b.close()
        return events, first, took, history

    return asyncio.run(run())


def test_a_sentence_starts_playing_before_all_of_it_is_made():
    events, first, took, _ = turn(Streaming(["Hello there."], gap=0.1))
    assert first < took / 2
    assert sum(len(e.data) for e in events if e.kind == "audio") == 8 * 9600
    assert [e.data for e in events if e.kind == "bot_text"] == ["Hello there. "]


def test_cues_reach_the_voice_and_the_history_but_not_the_transcript():
    client = Streaming(["{amused} Oh, cruel. {curious} Are you", " testing me? {happy} Go on."])
    events, _, _, history = turn(client)
    assert [t for _, t in client.used] == ["{amused} Oh, cruel.", "{curious} Are you testing me? {happy} Go on."]
    assert "".join(e.data for e in events if e.kind == "bot_text") == "Oh, cruel. Are you testing me? Go on. "
    assert history[-1]["content"].startswith("{amused} Oh, cruel.")


def test_another_human_voice_before_the_robot_one():
    client = Streaming(["Hello there. How are you?"], broken=(orb.DEFAULT_TTS,))
    events, _, _, _ = turn(client)
    assert events[-1].kind == "turn_complete" and {m for m, _ in client.used} == {orb.DEFAULT_TTS, orb.SPARE_TTS}
    assert sum(len(e.data) for e in events if e.kind == "audio") == 2 * 8 * 9600


def test_a_line_that_breaks_off_is_not_said_twice():
    client = Streaming(["Hello there."], cut=4)
    events, _, _, _ = turn(client)
    assert len(client.used) == 1 and events[-1].kind == "turn_complete"
    assert sum(len(e.data) for e in events if e.kind == "audio") == 4 * 9600


def test_speech_is_counted_in_the_spend():
    events, _, _, _ = turn(Streaming(["Hello there."]))
    cost = [e.data for e in events if e.kind == "usage" and e.data.get("estimated")]
    assert len(cost) == 1 and cost[0]["cost_usd"] == speech_cost(orb.DEFAULT_TTS, len("Hello there.")) > 0


def test_a_pause_in_dots_does_not_cut_the_sentence():
    assert [len(orb.SENTENCE_END.findall(t)) for t in ("Hmm... let me see.", "Oh nice. Really?")] == [0, 1]


def test_the_voice_page_hides_names_and_survives_a_bad_voice(tmp_path):
    good = voices.make(Streaming([], gap=0), "m/one", "anna", tmp_path, "A")
    bad = voices.make(Streaming([], broken=("m/two",)), "m/two", "ben", tmp_path, "B")
    text = voices.page([good, bad])
    assert text.count("<audio") == len(voices.LINES) and "no such voice" in text
    assert "<small hidden>m/one" in text and "{" not in text.split("<tbody>")[1]
