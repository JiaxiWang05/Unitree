"""How a line should sound, and the sound format the speech models send back.

The chat model may start a sentence with one cue in {curly braces}, e.g. ``{curious} What do you study?``.
Each speech model takes such directions in its own way: ``direct`` translates them. A model that takes
none simply gets the words.
"""

from __future__ import annotations

import math
import re
import struct
from typing import Tuple

# cue -> ElevenLabs tag, or None if the same word works. Voxtral documents the first eleven as emotions.
CUES = {
    "happy": None, "excited": None, "curious": None, "playful": None, "amused": None, "calm": None,
    "surprised": None, "proud": None, "apologetic": None, "reflective": "thoughtful", "confident": None,
    "laugh": "laughs", "chuckle": "chuckles",
}
SOUNDS = ("laugh", "chuckle")   # heard as a sound, not as a mood
ANY_CUE = re.compile(r"\{([^{}]*)(?:\}|$)")
LONG_SENTENCE = 110   # Voxtral can stop at a comma when a cue stands before a long sentence (its docs)
PERSONA = "A warm, lively, friendly British voice talking to one visitor at a busy open day, natural and unhurried."

CUE_RULES = (
    "Your words are read aloud by an expressive voice, so write for the ear: contractions, uneven sentence lengths, a comma "
    "where a person would breathe, now and then an \"oh\" or \"hmm\". You may begin a sentence with one cue in {curly "
    "braces} for how it should sound, only from: " + ", ".join(CUES) + ". Choose it from what they just said, "
    "change it as the mood changes, and leave most plain sentences without one. Use {laugh} or {chuckle} only when "
    "something is funny. Example: {amused} Oh, that's a cruel first question. {curious} Are you testing me?"
)


def strip_cues(text: str) -> str:
    return re.sub(r"\s+", " ", ANY_CUE.sub(" ", text)).strip()


def keep_cues(text: str) -> str:
    """Known cues only, tidied; anything else in braces is dropped (it must never be read aloud)."""
    def tidy(m) -> str:
        word = m.group(1).strip().lower()
        return " {%s} " % word if word in CUES else " "
    return re.sub(r"\s+", " ", ANY_CUE.sub(tidy, text)).strip()


def direct(model: str, text: str) -> Tuple[str, str]:
    """(input, instructions) for this speech model."""
    text = keep_cues(text)
    if model.startswith("mistralai/voxtral-mini-tts-3"):
        parts = re.split(r"(\{\w+\})", text)
        out = ""
        for i, part in enumerate(parts):
            if part[:1] != "{":
                out += part
                continue
            cue = part[1:-1]
            said = parts[i + 1] if i + 1 < len(parts) else ""
            longest = max((len(x) for x in re.split(r"(?<=[.!?])\s+", said.strip())), default=0)
            if cue in SOUNDS:
                out += "[%s]" % cue
            elif longest <= LONG_SENTENCE:
                out += "[emotion=%s]" % cue
        return re.sub(r"\s+", " ", out).replace("] ", "]").strip(), ""
    if re.match(r"elevenlabs/eleven-v[34]", model):
        return re.sub(r"\{(\w+)\}", lambda m: "[%s]" % (CUES[m.group(1)] or m.group(1)), text), ""
    if model.startswith(("google/gemini", "inworld/inworld-tts-2", "fish-audio/s")) and not model.endswith("-flash"):
        moods = [c for c in re.findall(r"\{(\w+)\}", text) if c not in SOUNDS]
        return strip_cues(text), PERSONA + (" Here: %s." % ", then ".join(moods) if moods else "")
    return strip_cues(text), ""


class PcmDecoder:
    """Raw samples in whatever chunks they arrive -> 16-bit PCM.

    Raw PCM does not say whether its samples are 16-bit integers or 32-bit floats, and playing one as the other
    is loud noise. Speech read the wrong way cannot pass for floats: it gives not-a-numbers or absurd sizes.
    """

    LOOK = 2048   # bytes with sound in them needed for a decision

    def __init__(self) -> None:
        self._kind = ""      # "" until known, then "int16" or "float32"
        self._buf = b""

    @staticmethod
    def kind_of(data: bytes) -> str:
        n = len(data) // 4
        values = struct.unpack("<%df" % n, data[: n * 4])
        if any(math.isnan(v) or math.isinf(v) or abs(v) > 4.0 for v in values):
            return "int16"
        loud = [v for v in values if v]
        # float speech lies between about 1e-6 and 1; small 16-bit numbers read as floats are far smaller
        return "float32" if loud and sorted(map(abs, loud))[len(loud) // 2] > 1e-7 else "int16"

    def feed(self, data: bytes) -> bytes:
        self._buf += data
        if not self._kind:
            start = len(self._buf) - len(self._buf.lstrip(b"\x00"))   # digital silence looks the same in both
            if len(self._buf) - start < self.LOOK:
                return b""
            self._kind = self.kind_of(self._buf[start // 4 * 4:])
        return self._take()

    def finish(self) -> bytes:
        if not self._kind:
            start = len(self._buf) - len(self._buf.lstrip(b"\x00"))
            self._kind = self.kind_of(self._buf[start // 4 * 4:])
        return self._take()

    def _take(self) -> bytes:
        size = 4 if self._kind == "float32" else 2
        n = len(self._buf) // size
        data, self._buf = self._buf[: n * size], self._buf[n * size:]
        if self._kind == "int16" or not n:
            return data
        import numpy as np

        return (np.clip(np.frombuffer(data, dtype="<f4"), -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
