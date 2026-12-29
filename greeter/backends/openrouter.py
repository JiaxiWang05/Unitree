"""OpenRouter cascade: one omni model hears the visitor and sees the camera, then text to speech.

OpenRouter has no realtime voice connection, so each turn is a request:

    visitor stops talking (energy detector, as the canned backend)
    -> the visitor's audio + the latest camera frame go to an omni model (default Qwen3.8 Omni Flash),
       which streams back a text reply
    -> the first sentence goes to a text-to-speech model on OpenRouter at once (default Voxtral 3.1) and
       is played as its sound arrives; the rest of the reply follows in one piece, so its melody is not cut up

The omni model also writes how a sentence should sound, e.g. {curious}; ``greeter.voice`` turns that into
what the speech model understands. No new Python packages (urllib only), so it runs on the Jetson's
Python 3.8. If the speech model fails, Kokoro speaks, then the robot's own espeak-ng.

Half duplex: the visitor cannot interrupt a reply, and the backend ignores the microphone until
its own speech has played. Expect 1.5-3 s from the end of the visitor's turn to the robot's first
word; every turn's timings are logged.

    python -m greeter.backends.openrouter --wav question.wav [--jpeg view.jpg] [--out reply.wav]

runs one turn from a recording and prints the timings (needs OPENROUTER_API_KEY).
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import re
import socket
import subprocess
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import AsyncIterator, Dict, Iterator, List, Optional, Tuple

from greeter.audio import rms_dbfs
from greeter.backends.base import Backend
from greeter.backends.spend import METER, speech_cost
from greeter.dialogue.prompts import SYSTEM_PROMPT
from greeter.voice import CUE_RULES, PcmDecoder, direct, keep_cues, strip_cues
from greeter.waiting import PauseEars

log = logging.getLogger(__name__)

API = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "qwen/qwen3.8-omni-flash"
DEFAULT_TTS = "mistralai/voxtral-mini-tts-3-1"
DEFAULT_VOICE = "voice_590"   # Harriet, British; compare others with python -m greeter.voices
SPARE_TTS, SPARE_VOICE = "hexgrad/kokoro-82m", "bf_emma"   # if the chosen speech model fails
LEAD_S = 0.25    # sound collected before a sentence starts playing, so that a slow network does not make it stutter
PIECE_CHARS = 160   # after the first sentence, send this much text to the speech model at once
# These do not clear by trying again on the next visit: bad key, no credit, key limit, bad request
# (e.g. a mistyped model) or no provider left (e.g. a zero-data-retention setting). Use the next rung.
DOWN_STATUS = (400, 401, 402, 403, 404)
RETRY_STATUS = (408, 429, 500, 502, 503, 504)   # worth one more try, if nothing has been said yet
FAILS_BEFORE_DOWN = 3   # consecutive failed turns (any visit) before giving up on OpenRouter for the day
SENTENCE_END = re.compile(r"(?<=[.!?])(?<!\.\.\.)\s+")   # "Hmm... let me see" is one sentence
MAX_TURN_S = 30.0       # longest visitor turn sent (the dialogue cuts in long before)
PREROLL_CHUNKS = 10     # audio kept from just before speech was detected
# keep ignoring the mic this long after the robot's speech should have ended. 1.0 s, not 0.4: on 9 Dec
# the laptop speaker (tcp:) played later than estimated and the Brio heard the robot's own voice.
ECHO_GUARD_S = float(os.environ.get("GREETER_ECHO_GUARD_S", "1.0"))
HEARD_OPEN, HEARD_CLOSE = "«", "»"   # the model is asked to put what it heard in << >>
# Start asking the model after this much silence, before the turn is surely over (END_SILENCE in
# _EnergyEars, 0.8 s, or what greeter.waiting picks). If the visitor goes on, the early answer is thrown away. 0 = wait for the end.
EARLY_S = float(os.environ.get("GREETER_EARLY_S", "0.4"))
MAX_EARLY = 2   # early requests per visitor turn: each discarded one still costs a little
# If the visitor stopped in the middle of a sentence the model answers "..." and the robot keeps listening this
# much longer before it answers anyway. 0 = never wait.
HOLD_S = float(os.environ.get("GREETER_HOLD_S", "2.0"))
MAX_HOLDS = 2   # per visitor turn
FINISHED = "(They have stopped talking. Answer what they have said so far; do not wait.)"
REASK = "Sorry, it's a bit noisy in here. Could you say that again?"

TURN_RULES = (
    "You hear the visitor through the robot's microphone; their latest speech is attached as audio, "
    "with the robot's current camera view. Start every reply to their speech with what you heard, in "
    + HEARD_OPEN + "double angle quotes" + HEARD_CLOSE + ", then answer out loud in one or two short "
    "spoken sentences. Keep the first sentence to at most six words, and make it part of the answer, not a filler. If you could not make it out, put " + HEARD_OPEN + "?" + HEARD_CLOSE
    + " and ask them to say it again (only if someone clearly spoke). Lines starting 'Note for the robot:' are instructions, not the visitor. "
    "When a message has no audio (only an instruction for you), do not quote anything: just say your line. "
    "If their speech clearly breaks off in the middle of a sentence (\"I was wondering if\"), write only what you heard "
    "and then ... and nothing else: they are still thinking. Short answers and complete questions are not unfinished. "
    "After your spoken words you may add one private note in [square brackets], at most 15 words: what they care about "
    "and what you want to do next. Nobody hears it. Never write about their looks, age, gender, ethnicity or health "
    "in it, and never use square brackets for anything else. " + CUE_RULES
)

ACTIONS = r"(?:laugh|smile|wave|nod|pause|sigh|wink|giggle|chuckle|grin|shrug|beep|lean|tilt|gesture|point)(?:s|es|ing)?"
STAGE = re.compile(r"\*[^*]*\b%s\b[^*]*\*|\([^()]*\b%s\b[^()]*\)" % (ACTIONS, ACTIONS), re.I)


def spoken(text: str) -> str:
    """Only what a person would say aloud: no *waves*, no markdown, no emoji."""
    text = re.sub(r"[*_#`]+", "", STAGE.sub(" ", text))
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cf", "Mn") or c == "\u0301")
    return re.sub(r"\s+", " ", text).strip()


def split_note(body: str) -> Tuple[str, str]:
    """(what is said, private note). While a leading note is still open there is nothing to say yet."""
    note = ""
    lead = body.lstrip()
    if lead.startswith("["):
        end = lead.find("]")
        if end < 0:
            return "", lead[1:].strip()
        note, body = lead[1:end].strip(), lead[end + 1 :].lstrip()
    at = body.find("[")
    if at >= 0:
        note, body = body[at + 1 :].split("]")[0].strip(), body[:at]
    return body, note


def wav_bytes(pcm: bytes, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def read_wav(data: bytes) -> Tuple[bytes, int]:
    """(mono s16le, rate) from WAV bytes; ValueError if it is not 16-bit PCM WAV."""
    if data[:4] != b"RIFF":
        raise ValueError("not a WAV file")
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("not 16-bit PCM")
        rate, channels = w.getframerate(), w.getnchannels()
        frames = w.readframes(w.getnframes())
    if channels > 1:
        import numpy as np

        a = np.frombuffer(frames, dtype="<i2")
        frames = a[: len(a) // channels * channels].reshape(-1, channels).mean(axis=1).astype("<i2").tobytes()
    return frames, rate


def to_16k(pcm: bytes, rate: int) -> bytes:
    """Cheap resampling to 16 kHz: audioop where it exists (Python <= 3.12), else linear interpolation.
    (The app's long FIR filter takes minutes per sentence on the Jetson for awkward ratios like 22.05 kHz.)"""
    if rate == 16000 or not pcm:
        return pcm
    try:
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            import audioop
        return audioop.ratecv(pcm, 2, 1, rate, 16000, None)[0]
    except ImportError:
        import numpy as np

        a = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32)
        n = int(round(len(a) * 16000 / rate))
        return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype("<i2").tobytes()


def split_heard(text: str) -> Tuple[Optional[str], str, bool]:
    """(heard, reply, complete) from the start of a reply that may begin with <<heard>>.
    ``complete`` is False while the opening quote has come but the closing one hasn't."""
    stripped = text.lstrip()
    if not stripped.startswith(HEARD_OPEN):
        return None, stripped, True
    end = stripped.find(HEARD_CLOSE)
    if end < 0:
        return None, "", False
    return stripped[1:end].strip(), stripped[end + 1 :].lstrip(), True


def unclosed_heard(text: str) -> Tuple[Optional[str], str]:
    """The quote opened and never closed: try other closing marks, else nothing to say."""
    stripped = text.lstrip()[1:]
    for mark in (">>", "”", "\n"):
        end = stripped.find(mark)
        if end >= 0:
            return stripped[:end].strip(), stripped[end + len(mark):].strip()
    return None, ""


def reasoning_for(model: str) -> dict:
    """Reasoning slows the first word and is billed as output. Gemini models cannot switch it off,
    so keep it low; Qwen Omni and the others reason by default unless told not to."""
    if model.lstrip("~").startswith("google/gemini"):
        return {"effort": "low", "exclude": True}
    return {"enabled": False}


def pcm_rate(content_type: str, default: int = 24000) -> int:
    m = re.search(r"rate=(\d+)", content_type or "")
    return int(m.group(1)) if m else default


class OpenRouterError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__("OpenRouter HTTP %d: %s" % (status, message))
        self.status = status


class OpenRouterClient:
    """The HTTP calls, synchronous (run them in an executor)."""

    def __init__(self, key: str, timeout: float = 30.0) -> None:
        self.key, self.timeout = key, timeout

    def _request(self, path: str, body: dict):
        req = urllib.request.Request(
            API + path,
            data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json",
                     "X-Title": "G1 open day greeter"},
        )
        try:
            return urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode("utf-8", "replace")
            raise OpenRouterError(exc.code, detail) from None

    def stream_chat(self, model: str, messages: List[dict]) -> Iterator[Tuple[str, Optional[dict]]]:
        """Yields (text piece, usage or None) as the reply streams in."""
        reasoning = reasoning_for(model)
        # max_tokens covers reasoning too: a reasoning model needs room or the reply comes back empty
        body = {"model": model, "messages": messages, "stream": True, "temperature": 0.7,
                "max_tokens": 220 if reasoning == {"enabled": False} else 1024, "reasoning": reasoning}
        with self._request("/chat/completions", body) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    return
                try:
                    chunk = json.loads(payload)
                except ValueError:
                    continue
                if "error" in chunk:
                    err = chunk["error"]
                    raise OpenRouterError(int(err.get("code") or 500), str(err.get("message", err)))
                piece = ""
                for choice in chunk.get("choices") or []:
                    piece += (choice.get("delta") or {}).get("content") or ""
                yield piece, chunk.get("usage")

    def speech_stream(self, model: str, text: str, voice: str) -> Iterator[Tuple[bytes, int]]:
        """(16-bit mono PCM, rate) pieces as they arrive. ``text`` may hold {cues}."""
        words, instructions = direct(model, text)
        body = {"model": model, "input": words, "voice": voice, "response_format": "pcm"}
        if instructions:
            body["instructions"] = instructions
        with self._request("/audio/speech", body) as resp:
            ctype = resp.headers.get("Content-Type", "")
            read = getattr(resp, "read1", resp.read)
            first = read(4096)
            if first[:4] == b"RIFF":
                yield read_wav(first + resp.read())
                return
            if "mpeg" in ctype or "json" in ctype or not first:
                raise ValueError("no PCM audio in the reply (%s, %d bytes)" % (ctype or "no type", len(first)))
            rate, decoder, piece = pcm_rate(ctype), PcmDecoder(), first
            while piece:
                pcm = decoder.feed(piece)
                if pcm:
                    yield pcm, rate
                piece = read(4096)
            pcm = decoder.finish()
            if pcm:
                yield pcm, rate

    def speech(self, model: str, text: str, voice: str) -> Tuple[bytes, int]:
        """(16-bit mono PCM, rate) of the whole text."""
        pcm, rate = b"", 24000
        for piece, rate in self.speech_stream(model, text, voice):
            pcm += piece
        if not pcm:
            raise ValueError("no PCM audio in the reply")
        return pcm, rate


def espeak(text: str) -> Tuple[bytes, int]:
    """Fallback speech on the robot itself (espeak-ng, or say on a Mac), at 16 kHz."""
    from greeter.clips import offline_command

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "line.wav"
        cmd = offline_command(text, out)
        if cmd is None:
            raise RuntimeError("no offline speech program (espeak-ng)")
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pcm, rate = read_wav(out.read_bytes())
    return to_16k(pcm, rate), 16000


class _Line:
    """One piece of speech on its way: sound is taken from ``pieces()`` while more is still being made."""

    def __init__(self, backend: "OpenRouterBackend", text: str) -> None:
        self.text = text
        self.words = strip_cues(text)
        self._queue: "asyncio.Queue[tuple]" = asyncio.Queue()
        self._stop = False
        self._task = backend._spawn(self._run(backend))

    async def _run(self, backend: "OpenRouterBackend") -> None:
        loop = asyncio.get_running_loop()

        def work(model: str, voice: str) -> int:
            """Runs in a thread. Returns how many bytes of sound were passed on."""
            stream = getattr(backend.client, "speech_stream", None)
            source = stream(model, self.text, voice) if stream else [backend.client.speech(model, self.text, voice)]
            lead, sent = b"", 0
            try:
                for pcm, rate in source:
                    if self._stop:
                        return sent
                    lead += pcm
                    if sent or len(lead) >= LEAD_S * 2 * rate:
                        loop.call_soon_threadsafe(self._queue.put_nowait, (lead, rate))
                        sent, lead = sent + len(lead), b""
            except Exception as exc:
                if not sent:
                    raise
                log.warning("speech broke off (%s)", exc)   # half a sentence was heard: do not say it twice
            if lead:
                loop.call_soon_threadsafe(self._queue.put_nowait, (lead, rate))
                sent += len(lead)
            return sent

        while backend._voices:
            model, voice = voice_used = backend._voices[0]
            try:
                if not await loop.run_in_executor(None, work, model, voice):
                    raise ValueError("no sound")
                backend._emit_speech_cost(model, self.text)
                break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("speech from %s failed (%s): using the next voice for this visit", model, exc)
                if backend._voices and backend._voices[0] == voice_used:
                    backend._voices.pop(0)
        else:
            try:
                self._queue.put_nowait(await loop.run_in_executor(None, espeak, self.words))
            except Exception as exc:
                self._queue.put_nowait((exc, 0))
                return
        self._queue.put_nowait((None, 0))

    async def pieces(self) -> AsyncIterator[Tuple[bytes, int]]:
        while True:
            pcm, rate = await self._queue.get()
            if pcm is None:
                return
            if isinstance(pcm, Exception):
                raise pcm
            yield pcm, rate

    def cancel(self) -> None:
        self._stop = True
        self._task.cancel()


class _Early:
    """A request sent while the visitor may still go on. Nothing is said until the turn is over."""

    def __init__(self, backend: "OpenRouterBackend", message: dict) -> None:
        self.message, self.notes = message, list(backend.notes)
        self._queue: "asyncio.Queue[tuple]" = asyncio.Queue()
        self._task = backend._spawn(self._run(backend._stream(backend._request_messages(message))))

    async def _run(self, stream) -> None:
        try:
            async for piece, usage in stream:
                self._queue.put_nowait(("piece", piece, usage))
            self._queue.put_nowait(("end", None, None))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # raised again in pieces()
            self._queue.put_nowait(("error", exc, None))

    async def pieces(self) -> AsyncIterator[Tuple[str, Optional[dict]]]:
        while True:
            kind, a, b = await self._queue.get()
            if kind == "end":
                return
            if kind == "error":
                raise a
            yield a, b

    def cancel(self) -> None:
        self._task.cancel()


class OpenRouterBackend(Backend):
    name = "openrouter"
    supports_opener = True
    consecutive_failures = 0   # class level: the app makes a new backend for every visit

    def __init__(self, key: Optional[str] = None, model: str = DEFAULT_MODEL, tts_model: str = DEFAULT_TTS,
                 voice: str = DEFAULT_VOICE, system_prompt: str = SYSTEM_PROMPT, client=None,
                 speech_dbfs: Optional[float] = None) -> None:
        super().__init__()
        self.model, self.tts_model, self.voice = model, tts_model, voice
        self.client = client or OpenRouterClient(key or os.environ.get("OPENROUTER_API_KEY", ""))
        self.history: List[dict] = [{"role": "system", "content": system_prompt + "\n\n" + TURN_RULES}]
        self.notes: List[str] = []
        self.latest_jpeg: Optional[bytes] = None
        if speech_dbfs is None:
            speech_dbfs = float(os.environ.get("GREETER_OPENROUTER_SPEECH_DBFS", "-38"))
        self.speech_dbfs = speech_dbfs
        self._ears = PauseEars(speech_dbfs=speech_dbfs, tell=self._emit)
        self._utterance: List[bytes] = []
        self._preroll: List[bytes] = []
        self._collecting = False
        self._reply: Optional["asyncio.Future"] = None
        self._speaking_until = 0.0
        self._voices = [(tts_model, voice)]
        if tts_model != SPARE_TTS:
            self._voices.append((SPARE_TTS, SPARE_VOICE))
        self._turn_end_at = 0.0
        self._early: Optional[_Early] = None
        self._early_count = 0
        self._held = b""   # speech that broke off mid-sentence: the rest is added to it
        self._holds = 0
        self.scene = ""
        self._tasks = set()

    # --- plumbing ------------------------------------------------------------
    @property
    def _busy(self) -> bool:
        return self._reply is not None and not self._reply.done()

    def _spawn(self, coro):
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _drop_early(self) -> None:
        """The visitor went on (or something else is to be said): forget the early answer."""
        early, self._early = self._early, None
        if early is not None:
            early.cancel()
            self.notes = early.notes + self.notes   # it took the notes with it: the real request needs them

    def _start_reply(self, message: dict, early: Optional[_Early] = None) -> None:
        """One reply at a time: a new one (e.g. the goodbye) stops the one still being spoken."""
        self._drop_early()
        self._held = b""   # whoever starts a reply has already used it
        if self._busy:
            self._reply.cancel()
            self._emit("interrupted")
        self._reply = self._spawn(self._respond(message, early))

    def _reset_ears(self) -> None:
        self._drop_early()
        self._ears = PauseEars(speech_dbfs=self.speech_dbfs, tell=self._emit)
        self._collecting, self._utterance, self._preroll = False, [], []

    async def _stream(self, messages: List[dict]) -> AsyncIterator[Tuple[str, Optional[dict]]]:
        loop = asyncio.get_running_loop()
        queue: "asyncio.Queue[tuple]" = asyncio.Queue()

        def work() -> None:
            try:
                for piece, usage in self.client.stream_chat(self.model, messages):
                    loop.call_soon_threadsafe(queue.put_nowait, ("piece", piece, usage))
                loop.call_soon_threadsafe(queue.put_nowait, ("end", None, None))
            except Exception as exc:  # handed to the event loop below
                loop.call_soon_threadsafe(queue.put_nowait, ("error", exc, None))

        loop.run_in_executor(None, work)
        while True:
            kind, a, b = await queue.get()
            if kind == "end":
                return
            if kind == "error":
                raise a
            yield a, b

    async def _synth(self, text: str) -> Tuple[bytes, int]:
        """The whole sound at once (for the invitation, which is made before it is needed)."""
        line, pcm, rate = _Line(self, text), b"", 16000
        async for piece, rate in line.pieces():
            pcm += piece
        return pcm, rate

    def _emit_speech_cost(self, model: str, text: str) -> None:
        cost = speech_cost(model, len(text))
        if cost:
            METER.add(cost)
            self._emit("usage", {"model": "openrouter:" + model, "cost_usd": cost, "tokens": 0, "estimated": True})

    @staticmethod
    def _retryable(exc: Exception) -> bool:
        if isinstance(exc, OpenRouterError):
            return exc.status in RETRY_STATUS
        return isinstance(exc, (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError))

    def _failed(self, exc: Exception) -> None:
        down = isinstance(exc, OpenRouterError) and exc.status in DOWN_STATUS
        OpenRouterBackend.consecutive_failures += 1
        if down or OpenRouterBackend.consecutive_failures >= FAILS_BEFORE_DOWN:
            self._emit("provider_down", str(exc))
        else:
            self._emit("error", str(exc))

    def _message(self, text: Optional[str], audio: Optional[bytes], jpeg: Optional[bytes]) -> dict:
        content: List[dict] = []
        if audio:
            content.append({"type": "input_audio", "input_audio": {"data": base64.b64encode(wav_bytes(audio)).decode(), "format": "wav"}})
        if jpeg:
            content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}})
        text = text or "(The visitor spoke: audio attached, with the camera view.)"
        if audio and self.scene:
            text += " (%s)" % self.scene
        content.append({"type": "text", "text": text})
        return {"role": "user", "content": content}

    def _request_messages(self, message: dict) -> List[dict]:
        """Notes ride in the user message: some chat templates refuse a system message after the first."""
        if self.notes:
            note = " ".join("Note for the robot: %s" % n for n in self.notes)
            self.notes = []
            parts = [dict(p) for p in message["content"]]
            parts[-1]["text"] = note + "\n" + parts[-1]["text"]
            message = {"role": "user", "content": parts}
        return self.history + [message]

    def _remember(self, message: dict, reply: str, heard: Optional[str]) -> None:
        """Images and audio never stay in the history: an answered audio turn keeps only its own
        transcript. (With earlier clips still attached, the model sometimes transcribed and answered
        an old clip again instead of the newest one: seen on the robot on 9 Dec.)"""
        parts = [p for p in message["content"] if p.get("type") not in ("image_url", "input_audio")]
        if any(p.get("type") == "input_audio" for p in message["content"]):
            parts = [{"type": "text", "text": "(The visitor said: %s)" % (heard or "something")} if p.get("type") == "text" else p
                     for p in parts]
        self.history += [{"role": "user", "content": parts}, {"role": "assistant", "content": reply}]

    # --- the conversation ----------------------------------------------------
    async def open(self, jpeg: Optional[bytes], note: str) -> None:
        self.latest_jpeg = jpeg
        if note:
            self.notes.append(note)

    async def prepare_opener(self, jpeg: bytes, instruction: str) -> None:
        self._opener_request = (jpeg, instruction)
        self._spawn(self._make_opener(jpeg, instruction))

    async def _make_opener(self, jpeg: Optional[bytes], instruction: str) -> None:
        text = ""
        try:
            async for piece, usage in self._stream(self._request_messages(self._message(instruction, None, jpeg))):
                text += piece
                if usage:
                    self._emit_usage(usage)
            _, text, _ = split_heard(text)
            text = keep_cues(spoken(split_note(text)[0]))
            pcm, rate = await self._synth(text) if text else (b"", 16000)
            text = strip_cues(text)
            self._emit("opener_ready", {"pcm": pcm, "rate": rate, "text": text})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # a canned invitation covers a slow or failed opener; only a dead key or credit matters here
            log.warning("opener failed: %s", exc)
            if isinstance(exc, OpenRouterError) and exc.status in DOWN_STATUS:
                self._emit("provider_down", str(exc))

    async def commit_opener(self, text: str) -> None:
        if text:
            self.history.append({"role": "assistant", "content": text})

    async def begin(self, instruction: Optional[str]) -> None:
        if instruction:
            self._start_reply(self._message(instruction, None, self.latest_jpeg))

    async def send_text(self, text: str) -> None:
        self._start_reply(self._message(text, None, self.latest_jpeg))

    async def cut_in(self, instruction: str) -> None:
        """The visitor has talked for a long time: answer what they have said so far."""
        if self._busy:
            return
        audio = self._turn_audio() if self._collecting else None
        self._reset_ears()
        if audio:
            self._turn_end_at = time.monotonic()
            self._emit("user_turn_end")
        self._start_reply(self._message(instruction, audio, self.latest_jpeg))

    async def add_note(self, text: str) -> None:
        self.notes.append(text)

    async def send_frame(self, jpeg: bytes) -> None:
        self.latest_jpeg = jpeg

    def set_scene(self, text: str) -> None:
        self.scene = text

    def _turn_audio(self) -> bytes:
        return (self._held + b"".join(self._utterance))[-int(MAX_TURN_S * 32000):]

    async def _hold(self, audio: bytes) -> None:
        """They broke off mid-sentence: listen on, and answer anyway if nothing more comes."""
        quiet_since = time.monotonic()
        while self._held is audio:
            await asyncio.sleep(0.05)
            if self._collecting or self._busy:
                quiet_since = time.monotonic()
            elif self._held is audio and time.monotonic() - quiet_since >= HOLD_S:
                self._holds = MAX_HOLDS   # no more waiting in this turn
                self._turn_end_at = time.monotonic()
                self._emit("user_turn_end")
                self._start_reply(self._message(FINISHED, audio, self.latest_jpeg))

    def ears_open(self) -> bool:
        return not self._busy and time.monotonic() >= self._speaking_until + ECHO_GUARD_S

    async def send_audio(self, pcm: bytes) -> None:
        if not self.ears_open():
            if self._collecting or self._ears.speech_s or self._preroll:
                self._reset_ears()   # half duplex, and never hear our own voice (even with --duplex)
            return
        loud = rms_dbfs(pcm) > self._ears.speech_dbfs
        if not self._collecting:
            self._preroll = (self._preroll + [pcm])[-PREROLL_CHUNKS:]
            if loud:
                self._collecting, self._utterance, self._early_count = True, list(self._preroll), 0
        else:
            self._utterance.append(pcm)
        if loud:
            self._drop_early()   # they had only paused
        heard = self._ears.feed(pcm)
        if heard == "speaking":
            self._emit("user_activity")
        elif heard == "end" and self._collecting:
            audio = self._turn_audio()
            self._collecting, self._utterance, self._preroll = False, [], []
            self._turn_end_at = time.monotonic()
            self._emit("user_turn_end")
            early, self._early = self._early, None
            if early is not None:
                self._start_reply(early.message, early)
            else:
                self._start_reply(self._message(None, audio, self.latest_jpeg))
        elif self._collecting and heard is None and self._ears.speech_s == 0.0:
            self._collecting, self._utterance = False, []   # a cough or a clap, not a turn
        elif (EARLY_S > 0 and self._collecting and self._early is None and self._early_count < MAX_EARLY
              and self._ears.speech_s >= 0.3 and self._ears.silence_s >= EARLY_S - 1e-6):
            self._early_count += 1
            audio = self._turn_audio()
            self._early = _Early(self, self._message(None, audio, self.latest_jpeg))

    async def _speaker(self, lines: "asyncio.Queue", start: float) -> Optional[float]:
        """Plays the lines in order, each as its sound arrives; the next one is already being made."""
        first_audio = None
        while True:
            item = await lines.get()
            if item is None:
                return first_audio
            told = False
            async for pcm, rate in item.pieces():
                if not told:
                    self._emit("bot_text", item.words + " ")
                    told = True
                self._emit("audio", pcm, rate)
                now = time.monotonic()
                self._speaking_until = max(now, self._speaking_until) + len(pcm) / (2.0 * rate)
                if first_audio is None:
                    first_audio = now - start

    async def _respond(self, message: dict, early: Optional[_Early] = None) -> None:
        start = self._turn_end_at if self._turn_end_at else time.monotonic()
        self._turn_end_at = 0.0
        text, heard, pos, first_word = "", None, 0, None
        lines: "asyncio.Queue" = asyncio.Queue()
        speaker = self._spawn(self._speaker(lines, start))
        making: List[_Line] = []

        def say(sentence: str) -> None:
            sentence = keep_cues(spoken(sentence))
            if re.search(r"\w", strip_cues(sentence)):
                making.append(_Line(self, sentence))
                lines.put_nowait(making[-1])

        no_words = False
        has_audio = any(p.get("type") == "input_audio" for p in message["content"])
        try:
            for attempt in (1, 2):
                try:
                    if early is not None and attempt == 1:
                        source = early.pieces()
                    else:
                        if early is not None:
                            self.notes = early.notes + self.notes
                        source = self._stream(self._request_messages(message))
                    async for piece, usage in source:
                        if usage:
                            self._emit_usage(usage)
                        if piece and first_word is None:
                            first_word = time.monotonic() - start
                        text += piece
                        h, body, complete = split_heard(text)
                        if not complete:
                            continue
                        if h is not None and heard is None:
                            heard = h
                            if has_audio and not re.search(r"\w", h):
                                no_words = True   # «?»: noise, not speech (9 Dec): say nothing
                                break
                            if has_audio:   # with no audio the quote is our own instruction echoed back
                                self._emit("user_text", h)
                        body, _ = split_note(body)
                        while True:   # the first sentence at once, then larger pieces: one melody, no seams
                            m = SENTENCE_END.search(body, pos + PIECE_CHARS if making else pos)
                            if not m:
                                break
                            say(body[pos:m.start()])
                            pos = m.end()
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if attempt == 1 and not text and self._retryable(exc):
                        log.info("OpenRouter: %s; trying once more", exc)
                        continue
                    raise
            if no_words:
                log.info("openrouter turn: no words heard (noise); not answering")
                self._emit("turn_complete")
                return
            h, body, complete = split_heard(text)
            if not complete:
                h, body = unclosed_heard(text)
                log.warning("reply's << >> quote never closed")
                if h and heard is None:
                    heard = h
                    if has_audio:
                        self._emit("user_text", h)
                pos = 0
            body, note = split_note(body)
            audio = next((p for p in message["content"] if p.get("type") == "input_audio"), None)
            if (audio and heard and body.strip() in ("...", "\u2026") and HOLD_S > 0 and self._holds < MAX_HOLDS):
                self._holds += 1
                log.info("openrouter turn: they stopped mid-sentence (%s); listening on", heard)
                self._held, _ = read_wav(base64.b64decode(audio["input_audio"]["data"]))
                self._emit("unfinished", heard)
                self._emit("turn_complete")
                self._spawn(self._hold(self._held))
                return
            rest = body[pos:].strip()
            if rest:
                say(rest)
            reply = keep_cues(spoken(body))   # with its cues: the model goes on using them if it sees its own
            if not re.search(r"\w", strip_cues(reply)):
                if not has_audio:
                    raise RuntimeError("empty reply")
                reply = REASK   # a reasoning model used up its budget, or the quote never closed
                say(reply)
            lines.put_nowait(None)
            first_audio = await speaker
            self._remember(message, reply + (" [%s]" % note if note else ""), heard)
            self._holds = 0
            if note:
                self._emit("thought", note)
            OpenRouterBackend.consecutive_failures = 0
            log.info("openrouter turn: first words after %.2f s, first audio after %.2f s",
                     first_word or -1, first_audio or -1)
            self._emit("turn_complete")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("openrouter turn failed: %s", exc)
            self._failed(exc)
        finally:
            for task in [speaker] + making:
                task.cancel()   # no effect on finished ones; stops the rest when the reply is cut off
            if early is not None:
                early.cancel()

    def _emit_usage(self, usage: Dict) -> None:
        cost = float(usage.get("cost") or 0.0)
        METER.add(cost)   # speech is added in _emit_speech_cost, from the list price
        self._emit("usage", {"model": "openrouter:" + self.model, "cost_usd": cost,
                             "tokens": int(usage.get("total_tokens") or 0)})

    async def close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        self.history, self.latest_jpeg, self._utterance = [], None, []
        await super().close()


async def _one_turn(args) -> None:
    pcm, rate = read_wav(Path(args.wav).read_bytes())
    pcm = to_16k(pcm, rate)
    jpeg = Path(args.jpeg).read_bytes() if args.jpeg else None
    backend = OpenRouterBackend(model=args.model, tts_model=args.tts, voice=args.voice)
    out = bytearray()
    await backend.open(jpeg, "")
    backend._turn_end_at = time.monotonic()
    t0 = backend._turn_end_at
    backend._start_reply(backend._message(None, pcm, jpeg))
    async for event in backend.events():
        if event.kind == "user_text":
            print("heard:   %s" % event.data)
        elif event.kind == "bot_text":
            print("reply:   %s   (%.2f s)" % (event.data.strip(), time.monotonic() - t0))
        elif event.kind == "audio":
            out += to_16k(event.data, event.rate)
        elif event.kind == "usage":
            print("cost:    $%.5f, %d tokens" % (event.data["cost_usd"], event.data["tokens"]))
        elif event.kind in ("turn_complete", "error", "provider_down"):
            if event.kind != "turn_complete":
                print("%s: %s" % (event.kind, event.data))
            break
    print("total:   %.2f s" % (time.monotonic() - t0))
    if args.out and out:
        Path(args.out).write_bytes(wav_bytes(bytes(out), 16000))
        print("saved the spoken reply to %s" % args.out)
    await backend.close()


def main(argv=None) -> None:
    import argparse

    from greeter.envfile import load_env_file

    load_env_file()
    p = argparse.ArgumentParser(prog="python -m greeter.backends.openrouter", description="one OpenRouter turn from a recording, with timings")
    p.add_argument("--wav", required=True, help="the visitor's speech (16-bit WAV)")
    p.add_argument("--jpeg", help="a camera frame to send with it")
    p.add_argument("--out", help="save the robot's spoken reply here")
    p.add_argument("--model", default=os.environ.get("GREETER_OPENROUTER_MODEL", DEFAULT_MODEL))
    p.add_argument("--tts", default=os.environ.get("GREETER_OPENROUTER_TTS", DEFAULT_TTS))
    p.add_argument("--voice", default=os.environ.get("GREETER_OPENROUTER_VOICE", DEFAULT_VOICE))
    args = p.parse_args(argv)
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("OPENROUTER_API_KEY is not set (scripts/set-api-key.sh unitree@<robot> OPENROUTER_API_KEY)")
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    asyncio.run(_one_turn(args))


if __name__ == "__main__":
    main()
