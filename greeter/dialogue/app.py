"""Runner: connects the robot (via a link), the interaction ladder and a backend."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import Counter, deque
from typing import Callable, Deque, Dict, List, Optional, Sequence, Tuple

from greeter import clips as clip_lines
from greeter import protocol
from greeter.audio import StreamResampler, pcm_duration, rms_dbfs
from greeter.backends.base import Backend, ProviderDown
from greeter.backends.spend import METER
from greeter.dialogue import prompts
from greeter.dialogue.links import RobotLink
from greeter.dialogue.machine import (
    LISTENING_STATES,
    SESSION_STATES,
    AddNote,
    Begin,
    CloseSession,
    CutIn,
    Dialogue,
    DialogueConfig,
    EnableTriggers,
    LedMode,
    Moment,
    OpenSession,
    PlayClip,
    PlayOpener,
    PrepareOpener,
    Release,
    SendText,
    State,
    StopAudio,
    Stream,
)
from greeter.dialogue.explain import explain
from greeter.recorder import NullRecorder, Recorder
from greeter.robot.core import RobotEvent

log = logging.getLogger(__name__)

Provider = Tuple[str, Callable[[], Backend]]

LED_COLOURS = {
    "listening": (0, 255, 0),  # green
    "paused": (20, 20, 20),  # very dim white, steady: do not talk to me now. To be looked at on the robot
    "thinking": (255, 140, 0),  # amber
    "speaking": (0, 60, 255),  # steady blue: green must only ever mean "your turn"
}


NOTICED_BLUE, NOTICED_DIM = (0, 90, 255), (0, 15, 45)


def led_colour(mode: str, t: float) -> Tuple[int, int, int]:
    if mode == "noticed":  # seen someone, opener on its way: blue, blinking once a second
        return NOTICED_BLUE if t % 1.0 < 0.5 else NOTICED_DIM
    if mode in LED_COLOURS:
        return LED_COLOURS[mode]
    level = 0.15 + 0.85 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 4.0))  # idle: white breathing, 4 s
    v = int(255 * level)
    return (v, v, v)


class SpotEars:
    """Talk-spot voice trigger: loudness above an adaptive noise floor for >= 0.3 s.

    The floor starts from the first 0.5 s, then follows quieter sound quickly and
    louder sound slowly (~5 s), so steady hall noise is learned but speech is not.
    """

    def __init__(self, margin_db: float = 12.0, min_dbfs: float = -50.0, min_speech_s: float = 0.3) -> None:
        self.margin_db, self.min_dbfs, self.min_speech_s = margin_db, min_dbfs, min_speech_s
        self.floor = -60.0
        self.speech_s = 0.0
        self._warm: List[float] = []
        self._warm_s = 0.0

    @property
    def settled(self) -> bool:
        """The noise of the hall has been heard for long enough to be a measure."""
        return self._warm_s >= 0.5

    def feed(self, pcm: bytes) -> bool:
        level = rms_dbfs(pcm)
        seconds = pcm_duration(pcm, protocol.AUDIO_RATE)
        if self._warm_s < 0.5:
            self._warm.append(level)
            self._warm_s += seconds
            self.floor = sum(self._warm) / len(self._warm)
            return False
        if level > max(self.floor + self.margin_db, self.min_dbfs):
            self.speech_s += seconds
        else:
            self.speech_s = max(0.0, self.speech_s - seconds)
        rate = min(1.0, (0.2 if level < self.floor else 0.01) * seconds / 0.05)
        self.floor += rate * (level - self.floor)
        if self.speech_s >= self.min_speech_s:
            self.speech_s = 0.0
            return True
        return False


class GreeterApp:
    def __init__(
        self,
        link: RobotLink,
        providers: Sequence[Provider],
        dialogue_cfg: Optional[DialogueConfig] = None,
        transcripts: bool = True,
        recorder: Optional[Recorder] = None,
        clips: Optional[Dict[str, bytes]] = None,
        clock: Callable[[], float] = time.monotonic,
        today=None,
        live=None,
    ) -> None:
        if callable(providers):  # a bare factory
            providers = [("backend", providers)]
        self.link = link
        self.providers: List[Provider] = list(providers)
        self.provider_index = 0
        self._back: Optional[Tuple[int, float]] = None  # a provider that only lost the network, and when to try it again
        self.dialogue = Dialogue(dialogue_cfg)
        self.transcripts = transcripts
        self.recorder = recorder or NullRecorder()
        self.clips = clips or {}
        self.clock = clock
        self.today = today  # greeter.today.Today: the time and what is on, for every turn
        self.live = live  # greeter.robot.liveview.LiveView: shows why it does what it does
        self.backend: Optional[Backend] = None
        self.backend_ready = False
        self._jobs: Optional[asyncio.Queue] = None
        self._worker: Optional[asyncio.Task] = None
        self._pump_task: Optional[asyncio.Task] = None
        self._opener: Optional[dict] = None
        self._resamplers: Dict[int, StreamResampler] = {}
        self._ring: Deque[Tuple[float, bytes]] = deque()  # recent mic audio, replayed into a new session
        self._ears = SpotEars()
        self._led_mode = "idle"
        self._last_frame_saved = 0.0
        self._openers: Deque[str] = deque(maxlen=4)  # invitations already used today
        self._said: List[str] = []
        self._heard: List[str] = []
        self._stopping = False
        self._states_logged = 0
        self._turn_ended: Optional[float] = None  # waiting for the reply to this visitor turn
        self.stats: Counter = Counter()
        self._last_reply: Optional[float] = None
        if live is not None:
            live.facts = self.facts

    def facts(self) -> dict:
        """For the person on duty (live view, ``/health``): does it really answer? No words of visitors. Called from another thread, only reads."""
        now, back = self.clock(), self._back
        offline = self.provider_index > 0 and self.providers[self.provider_index][0] == "clips"
        name, failures = self.providers[0][0], 0
        if name.startswith("openrouter"):
            from greeter.backends.openrouter import OpenRouterBackend

            failures = OpenRouterBackend.consecutive_failures
        return {"state": self.dialogue.state.value, "visits": self.stats["visits"], "failures": failures, "offline": offline,
                "again": bool(offline and back is not None and now >= back[1]),  # the next visitor is answered by the model again, if it can be reached
                "reply_ago": None if self._last_reply is None else round(now - self._last_reply, 1)}

    # --- link lifecycle ------------------------------------------------------
    async def run(self) -> None:
        backoff = 1.0
        led = asyncio.ensure_future(self._led_loop())
        try:
            while not self._stopping:
                try:
                    await self.link.open()
                except Exception as exc:  # OSError, handshake and timeout errors
                    if self._stopping:
                        break
                    log.warning("robot link (%s) unavailable: %s; retrying in %.0f s", self.link.name, exc, backoff)
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2.0, 10.0)
                    continue
                backoff = 1.0
                try:
                    await self._serve()
                finally:
                    await self.link.close()
                if not self._stopping:
                    log.warning("robot link lost; reconnecting")
                    await asyncio.sleep(1.0)
        finally:
            led.cancel()

    async def stop(self) -> None:
        self._stopping = True
        await self._close_backend()
        self.recorder.end_visit()
        await self.link.close()

    async def _serve(self) -> None:
        await self._apply(self.dialogue.start(self.clock()))
        ticker = asyncio.ensure_future(self._ticker())
        try:
            async for event in self.link.events():
                try:
                    await self._on_robot(event)
                except (ValueError, KeyError, TypeError) as exc:
                    log.warning("bad event from robot: %s", exc)
        finally:
            ticker.cancel()
            await self._close_backend()

    async def _ticker(self) -> None:
        while True:
            await asyncio.sleep(0.1)
            now = self.clock()
            await self._apply(self.dialogue.tick(now))
            self._show_mind(now)

    def _show_mind(self, now: float) -> None:
        if self.live is None or not self.live.mind_wanted(now):
            return
        try:
            data = explain(self.dialogue, now, self.live.scene)
            data.update(provider=self.providers[self.provider_index][0], usd=round(METER.total_usd, 3),
                        light=self._shown_mode(), programme=self.today.right_now() if self.today is not None else "")
            self.live.mind(data, now)
        except Exception:  # a page to look at must never stop the robot
            log.exception("live view: could not explain")

    async def _led_loop(self) -> None:
        last = None
        while True:
            colour = led_colour(self._shown_mode(), time.monotonic())
            if colour != last:
                last = colour
                await self.link.led(colour)
            await asyncio.sleep(0.25)  # LedControl must stay >= 200 ms apart

    def _shown_mode(self) -> str:
        """Green only once the microphone really counts: after speaking, the backend ignores it for a moment."""
        if self._led_mode == "listening" and self.backend is not None and not self.backend.ears_open():
            return "speaking"
        if self._led_mode in ("listening", "idle") and self._paused():
            return "paused"
        return self._led_mode

    def _paused(self) -> bool:
        """It cannot serve anybody now: blind, deaf, or without its model. Then no green, which means "just ask". Visitors see no alarm;
        the person on duty has a light of their own (panel/duty.py)."""
        if self.live is not None and self.live.still():
            return True
        facts = self.facts()
        return facts["offline"] and not facts["again"]

    # --- robot -> dialogue ---------------------------------------------------
    async def _on_robot(self, event: RobotEvent) -> None:
        now = self.clock()
        kind, data = event.kind, event.data
        if kind == "mic":
            self.recorder.mic(data)
            if self.backend_ready and self.backend is not None and self.dialogue.state in LISTENING_STATES:
                self.stats["mic_bytes"] += len(data)
                await self.backend.send_audio(data)
                return
            self._ring.append((now, data))
            while self._ring and now - self._ring[0][0] > 2.0:
                self._ring.popleft()
            if self.dialogue.state is State.IDLE and self._ears.feed(data):
                await self._apply(self.dialogue.on_spot_speech(now))
        elif kind == "video":
            if self.backend_ready and self.backend is not None:
                self.stats["frames"] += 1
                await self.backend.send_frame(data)
            if self.recorder.visit is not None and now - self._last_frame_saved >= 2.0:
                self._last_frame_saved = now
                self.recorder.frame(data, "turn")
        elif kind == "notice":
            self.stats["notices"] += 1
            await self._apply(self.dialogue.on_notice(data, data["jpeg"], now))
        elif kind == "tracks":
            self.recorder.trace("tracks", data)
            await self._apply(self.dialogue.on_tracks(data, now))
            if self.backend is not None:
                self._tell_scene(self.backend, now)
        elif kind == "playback":
            await self._apply(self.dialogue.on_playback(str(data), now))
        elif kind == "status":
            self.recorder.trace("status", data)
        elif kind == "hello":
            log.info("robot ready (mock=%s, via %s link)", (data or {}).get("mock"), self.link.name)

    def _tell_scene(self, backend: Backend, now: float) -> None:
        times = self.today.right_now() if self.today is not None else ""
        backend.set_scene(" ".join(s for s in (self.dialogue.scene_now(), times) if s))
        backend.set_others(self.dialogue.others(now))
        backend.set_join(self.dialogue.may_join(now))

    # --- actions -------------------------------------------------------------
    def _job(self, fn) -> None:
        """Run ``fn(backend)`` in order, once the session is open."""
        if self._jobs is not None:
            self._jobs.put_nowait(fn)

    def _log_states(self) -> None:
        """Every state change of the day goes into trace.jsonl, with the person it was about."""
        d = self.dialogue
        for old, new, reason in d.transitions[self._states_logged:]:
            self.recorder.trace("state", {"from": old, "to": new, "reason": reason, "target": d.target_id,
                                          "distance": d.target.get("distance"), "crowd": bool(d.snapshot.get("crowd"))})
        self._states_logged = len(d.transitions)

    async def _apply(self, actions) -> None:
        self._log_states()
        link = self.link
        for action in actions:
            if isinstance(action, EnableTriggers):
                await link.set_triggers(action.enabled)
            elif isinstance(action, Release):
                await link.release(action.track_id)
            elif isinstance(action, Stream):
                await link.set_stream(action.mic, action.video)
            elif isinstance(action, LedMode):
                self._led_mode = action.mode
            elif isinstance(action, StopAudio):
                self._resamplers.clear()
                await link.stop_audio()
            elif isinstance(action, OpenSession):
                await self._open_session(action)
            elif isinstance(action, PrepareOpener):
                self._job(lambda b, a=action: self._prepare(b, a))
            elif isinstance(action, PlayOpener):
                await self._play_opener()
            elif isinstance(action, PlayClip):
                await self._play_clip(action.name, action.remember)
            elif isinstance(action, Begin):
                self._job(lambda b, i=action.instruction: b.begin(i))
            elif isinstance(action, SendText):
                self._job(lambda b, t=action.text: b.send_text(t))
            elif isinstance(action, CutIn):
                self._job(lambda b, t=action.instruction: b.cut_in(t))
            elif isinstance(action, AddNote):
                self._job(lambda b, t=action.text: b.add_note(t))
            elif isinstance(action, Moment):
                self.recorder.event("moment", action.data)
            elif isinstance(action, CloseSession):
                self._flush_transcript()
                self.recorder.end_visit()
                await self._close_backend()

    async def _play(self, pcm16: bytes, filler: bool = False, recorded: bool = False) -> None:
        if not pcm16:
            return
        if recorded and self.backend is not None:  # the backend does not know about this sound: it must not hear it
            self.backend.mute_for(pcm_duration(pcm16, protocol.AUDIO_RATE))
        self.stats["speech_bytes"] += len(pcm16)
        self.recorder.robot(pcm16)
        await self.link.play(pcm16)
        await self._apply(self.dialogue.on_bot_audio(pcm_duration(pcm16, protocol.AUDIO_RATE), self.clock(), filler))

    def _to16k(self, pcm: bytes, rate: int) -> bytes:
        if not rate or rate == protocol.AUDIO_RATE:
            return pcm
        if rate not in self._resamplers:
            self._resamplers[rate] = StreamResampler(rate, protocol.AUDIO_RATE)
        return self._resamplers[rate].process(pcm)

    async def _prepare(self, backend: Backend, action: PrepareOpener) -> None:
        instruction = action.instruction
        if self._openers:  # people waiting nearby hear every invitation
            instruction += " Word it differently from these, said earlier: %s" % " / ".join(self._openers)
        await backend.prepare_opener(action.jpeg, instruction)
        if not backend.supports_opener:  # it will speak live: nothing to wait for
            await self._apply(self.dialogue.on_opener_ready(self.clock()))

    async def _play_opener(self) -> None:
        backend, opener = self.backend, self._opener
        if backend is not None and backend.supports_opener and opener and opener.get("pcm"):
            self._opener = None
            log.info("invitation: %s", opener.get("text"))
            self.recorder.event("robot", opener.get("text"))
            self._openers.append(opener.get("text") or "")
            await self._play(StreamResampler(opener["rate"], protocol.AUDIO_RATE).process(opener["pcm"]), recorded=True)
            self._job(lambda b, t=opener.get("text") or "": b.commit_opener(t))
        else:
            self._job(lambda b: b.speak_opener())

    async def _play_clip(self, name: str, remember: bool = True) -> None:
        pcm = self.clips.get(name)
        text = clip_lines.LINES.get(name, name)
        if pcm:
            log.info("clip %s: %s", name, text)
            self.recorder.event("robot_clip", text)
            await self._play(pcm, filler=not remember, recorded=True)
            if remember:
                self._job(lambda b, t=text: b.commit_opener(t))
        elif name == "ask_me":
            self._job(lambda b: b.send_text(prompts.POINT_HELLO))
        elif name == "just_talk":
            self._job(lambda b: b.send_text(prompts.SECOND_TRY_INSTRUCTION))
        elif name in ("hey_green", "hey_there"):
            self._job(lambda b: b.speak_opener())  # no clip rendered: say the invitation live

    # --- backend -------------------------------------------------------------
    def _make_backend(self) -> Backend:
        name, factory = self.providers[self.provider_index]
        backend = factory()
        backend.provider_name = name
        return backend

    def _provider_down(self, why) -> None:
        """``why`` is a message (down for good) or {"why", "retry_s"} (the network: a later visit tries again)."""
        retry_s = None
        if isinstance(why, dict):
            why, retry_s = why.get("why"), why.get("retry_s")
        if self.provider_index + 1 < len(self.providers):
            old = self.providers[self.provider_index][0]
            if retry_s is not None:
                self._back = (min(self.provider_index, self._back[0]) if self._back else self.provider_index, self.clock() + retry_s)
            self.provider_index += 1
            log.error("provider %s unavailable (%s): switching to %s", old, why, self.providers[self.provider_index][0])
        else:
            log.error("provider unavailable (%s) and no fallback left", why)

    def _try_back(self) -> None:
        if self._back is not None and self.clock() >= self._back[1]:
            self.provider_index, self._back = self._back[0], None
            log.info("trying provider %s again", self.providers[self.provider_index][0])

    async def _open_session(self, action: OpenSession) -> None:
        await self._close_backend()
        self._try_back()
        self.stats["visits"] += 1
        label = "track%s" % self.dialogue.target_id if self.dialogue.target_id is not None else "spot"
        self.recorder.start_visit(label)
        if action.jpeg:
            self.recorder.frame(action.jpeg, "notice")
        backend = self._make_backend()
        self._tell_scene(backend, self.clock())
        if self._ears.settled:
            backend.set_noise(self._ears.floor)
        self.backend, self.backend_ready, self._opener = backend, False, None
        self._turn_ended = None
        self._resamplers.clear()
        self._jobs = asyncio.Queue()
        self._worker = asyncio.ensure_future(self._session_worker(backend, action, self._jobs))

    async def _session_worker(self, backend: Backend, action: OpenSession, jobs: asyncio.Queue) -> None:
        t0 = self.clock()
        try:
            await backend.open(action.jpeg, action.note)
        except Exception as exc:
            if isinstance(exc, ProviderDown):
                self._provider_down(str(exc))
            log.error("could not start %s session: %s", backend.name, exc)
            if self.backend is backend:
                self.recorder.event("failed", "no session with %s: %s" % (backend.name, exc))
            await backend.close()
            if self.backend is backend:
                await self._apply(self.dialogue.on_session_error(self.clock()))
            return
        if self.backend is not backend:
            await backend.close()
            return
        self.backend_ready = True
        log.info("%s session ready in %.1f s", backend.name, self.clock() - t0)
        self._pump_task = asyncio.ensure_future(self._pump(backend))
        now = self.clock()
        if action.jpeg is None and action.replay:  # started by talk-spot speech: replay what they just said
            for t, pcm in list(self._ring):
                if now - t <= 2.0:
                    await backend.send_audio(pcm)
        self._ring.clear()
        while True:
            job = await jobs.get()
            try:
                await job(backend)
            except Exception as exc:
                log.warning("%s: %s", backend.name, exc)

    async def _pump(self, backend: Backend) -> None:
        async for ev in backend.events():
            if self.backend is not backend:
                break
            now = self.clock()
            kind = ev.kind
            if kind == "audio":
                self._last_reply = now
                if self._turn_ended is not None:
                    self.recorder.event("reply_delay_s", round(now - self._turn_ended, 2))
                    self._turn_ended = None
                await self._play(self._to16k(ev.data, ev.rate))
            elif kind == "opener_ready":
                self._opener = ev.data
                await self._apply(self.dialogue.on_opener_ready(now))
            elif kind == "bot_text":
                self._said.append(ev.data)
            elif kind == "user_text":
                self._heard.append(ev.data)
                self.recorder.event("visitor", ev.data)
                await self._apply(self.dialogue.on_user_text(ev.data, now))
            elif kind in ("thought", "unfinished", "moment", "waited", "went_on", "offer", "offer_dropped"):
                self.recorder.event(kind, ev.data)
            elif kind == "aside":
                self.recorder.event(kind, ev.data)
                if self.transcripts:
                    print("  (to each other: %s)" % ev.data, flush=True)
                await self._apply(self.dialogue.on_aside(now))
            elif kind == "join":
                self.recorder.event(kind, ev.data)
                if self.transcripts:
                    print("  (to each other: %s) and it helps:" % ev.data, flush=True)
                await self._apply(self.dialogue.on_join(now))
            elif kind == "user_activity":
                await self._apply(self.dialogue.on_user_activity(now))
            elif kind == "user_turn_end":
                self._turn_ended = now
                await self._apply(self.dialogue.on_user_turn_end(now))
            elif kind == "turn_complete":
                self._turn_ended = None
                said = "".join(self._said)
                self._flush_transcript()
                await self._apply(self.dialogue.on_turn_complete(now, said))
            elif kind == "interrupted":
                self._flush_transcript()
                await self._apply(self.dialogue.on_interrupted(now))
            elif kind == "usage":
                self.recorder.event("usage", ev.data)
                log.debug("spend: $%.3f total, $%.2f in the last hour", METER.total_usd, METER.last_hour_usd())
            elif kind == "provider_down":
                self.recorder.event("failed", ev.data.get("why") if isinstance(ev.data, dict) else ev.data)
                self._provider_down(ev.data)
                await self._apply(self.dialogue.on_session_error(now))
            elif kind == "error":
                self.recorder.event("failed", ev.data)
                await self._apply(self.dialogue.on_session_error(now))

    def _flush_transcript(self) -> None:
        heard = " ".join(s.strip() for s in self._heard if s and s.strip())
        said = "".join(self._said).strip()
        if said:
            self.recorder.event("robot", said)
        if self.transcripts:
            if heard:
                print("  visitor: %s" % heard, flush=True)
            if said:
                print("  robot:   %s" % said, flush=True)
        self._heard.clear()
        self._said.clear()

    async def _close_backend(self) -> None:
        backend, self.backend, self.backend_ready = self.backend, None, False
        current = asyncio.current_task()
        for task in (self._worker, self._pump_task):
            if task is not None and not task.done() and task is not current:
                task.cancel()
        self._worker = self._pump_task = None
        self._jobs = None
        self._opener = None
        if backend is not None:
            await backend.close()
