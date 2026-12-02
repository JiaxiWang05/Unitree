"""Hardware interface behind the robot core, shared by the real G1 and the laptop mock.

The greeter never moves the robot: there is no arm, waist or locomotion
interface here at all. Only audio and the LED strip.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional, Tuple

from greeter.protocol import AUDIO_RATE, SAMPLE_WIDTH

log = logging.getLogger(__name__)

RGB = Tuple[int, int, int]
MicCallback = Callable[[bytes], None]
BYTES_PER_S = AUDIO_RATE * SAMPLE_WIDTH


class LatestValueThrottle:
    """Calls ``fn(value)`` at most once per ``min_interval`` s, always with the newest value.

    Used for the G1 LED, which must not be updated more often than every 200 ms.
    Intermediate values are dropped; the last one submitted is always applied.
    """

    def __init__(self, fn: Callable[[RGB], None], min_interval: float, clock: Callable[[], float] = time.monotonic):
        self._fn, self._min, self._clock = fn, min_interval, clock
        self._cond = threading.Condition()
        self._pending: Optional[RGB] = None
        self._last_call = -1e9
        self._closed = False
        self._thread = threading.Thread(target=self._run, name="throttle", daemon=True)
        self._thread.start()

    def submit(self, value: RGB) -> None:
        with self._cond:
            self._pending = value
            self._cond.notify()

    def _run(self) -> None:
        while True:
            with self._cond:
                while self._pending is None and not self._closed:
                    self._cond.wait()
                if self._closed:
                    return
                wait = self._last_call + self._min - self._clock()
                if wait > 0:
                    self._cond.wait(wait)
                    continue  # re-check: a newer value may have arrived
                value, self._pending = self._pending, None
                self._last_call = self._clock()
            try:
                self._fn(value)
            except Exception:
                log.exception("throttled call failed")

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify()
        self._thread.join(timeout=1.0)


class SoundDeviceAudio:
    """Mic and/or speaker through PortAudio (laptop audio, or a USB mic/DAC on the Jetson).

    16 kHz mono s16le in and out, like the G1's own audio path. A speaker that only takes
    44.1/48 kHz or stereo (most USB DACs and USB-C headphone adapters) gets converted audio.
    """

    def __init__(self, input_device=None, output_device=None, use_input: bool = True, use_output: bool = True) -> None:
        self.input_device, self.output_device = input_device, output_device
        self.use_input, self.use_output = use_input, use_output
        self._lock = threading.Lock()
        self._buf = bytearray()
        self._out = self._in = None
        self._latency = 0.0
        self._out_rate, self._out_channels = AUDIO_RATE, 1
        self._rate_state = None  # audioop.ratecv state when the speaker can't do 16 kHz

    def _open_output(self, sd):
        """16 kHz mono if the device takes it; else its own rate (many USB DACs: 44.1/48 kHz only), mono or stereo."""
        try:
            native = int(sd.query_devices(self.output_device, "output")["default_samplerate"])
        except Exception:
            native = 48000
        last = None
        for rate, ch in ((AUDIO_RATE, 1), (native, 1), (native, 2), (48000, 2), (44100, 2)):
            try:
                out = sd.RawOutputStream(
                    samplerate=rate, channels=ch, dtype="int16", blocksize=max(320, rate // 50), latency="low",
                    device=self.output_device, callback=self._fill,
                )
            except Exception as exc:
                last = exc
                continue
            if (rate, ch) != (AUDIO_RATE, 1):
                log.info("speaker %r: playing at %d Hz, %d channel(s) (16 kHz mono not supported)", self.output_device, rate, ch)
            self._out_rate, self._out_channels = rate, ch
            return out
        raise last if last is not None else RuntimeError("cannot open speaker %r" % (self.output_device,))

    def _convert(self, pcm: bytes) -> bytes:
        """16 kHz mono s16le -> the speaker's rate and channels."""
        if (self._out_rate, self._out_channels) == (AUDIO_RATE, 1) or not pcm:
            return pcm
        try:
            import audioop  # stdlib to Python 3.12; fast on the Jetson

            if self._out_rate != AUDIO_RATE:
                pcm, self._rate_state = audioop.ratecv(pcm, 2, 1, AUDIO_RATE, self._out_rate, self._rate_state)
            if self._out_channels == 2:
                pcm = audioop.tostereo(pcm, 2, 1, 1)
            return pcm
        except ImportError:
            import numpy as np
            from greeter.audio import StreamResampler

            if self._out_rate != AUDIO_RATE:
                if self._rate_state is None:
                    self._rate_state = StreamResampler(AUDIO_RATE, self._out_rate)
                pcm = self._rate_state.process(pcm)
            if self._out_channels == 2:
                pcm = np.repeat(np.frombuffer(pcm, dtype="<i2"), 2).astype("<i2").tobytes()
            return pcm

    def start(self, on_mic: Optional[MicCallback]) -> None:
        import sounddevice as sd

        if self.use_output:
            self._out = self._open_output(sd)
            self._out.start()
            self._latency = float(self._out.latency)
        if self.use_input and on_mic is not None:
            self._in = sd.RawInputStream(
                samplerate=AUDIO_RATE, channels=1, dtype="int16", blocksize=800, device=self.input_device,
                callback=lambda indata, frames, t, status: on_mic(bytes(indata)),
            )
            self._in.start()

    def _fill(self, outdata, frames, time_info, status) -> None:
        n = len(outdata)
        with self._lock:
            chunk = bytes(self._buf[:n])
            del self._buf[:n]
        outdata[: len(chunk)] = chunk
        if len(chunk) < n:
            outdata[len(chunk) :] = b"\x00" * (n - len(chunk))

    def play(self, pcm: bytes) -> None:
        with self._lock:
            self._buf.extend(self._convert(pcm))

    def stop(self) -> None:
        with self._lock:
            self._buf.clear()
            self._rate_state = None

    def playing_until(self) -> float:
        with self._lock:
            if not self._buf:
                return 0.0
            out_bytes_per_s = self._out_rate * SAMPLE_WIDTH * self._out_channels
            return time.monotonic() + len(self._buf) / float(out_bytes_per_s) + self._latency

    def close(self) -> None:
        for stream in (self._in, self._out):
            if stream is not None:
                stream.stop()
                stream.close()


class NetSpeaker:
    """Speaker on another computer: streams 16 kHz mono s16le over TCP in real time.

    For a robot whose own speaker is silent: ``GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600``
    and ``python3 scripts/laptop_speaker.py`` on the laptop, which plays it through the laptop's
    speakers. Sends 20 ms blocks at the audio rate, silence when there is nothing to say, so
    the laptop's player never runs dry; reconnects every 2 s if the laptop isn't listening
    (audio is dropped meanwhile).
    """

    use_input, use_output = False, True
    BLOCK = BYTES_PER_S // 50  # 20 ms
    LATENCY = 0.25  # the laptop player's buffer, roughly

    def __init__(self, address: str) -> None:
        host, _, port = address.rpartition(":")
        self.host, self.port = host or "192.168.123.99", int(port)
        self._lock = threading.Lock()
        self._buf = bytearray()
        self._closed = False
        self._thread: Optional[threading.Thread] = None

    def start(self, on_mic: Optional[MicCallback] = None) -> None:
        self._thread = threading.Thread(target=self._run, name="net-speaker", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        import socket

        warned = False
        while not self._closed:
            try:
                sock = socket.create_connection((self.host, self.port), timeout=2.0)
            except OSError as exc:
                if not warned:
                    log.warning("speaker %s:%d not reachable (%s); is scripts/laptop_speaker.py running?", self.host, self.port, exc)
                    warned = True
                with self._lock:
                    self._buf.clear()
                time.sleep(2.0)
                continue
            log.info("speaker: streaming to %s:%d", self.host, self.port)
            warned = False
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            next_t = time.monotonic()
            try:
                while not self._closed:
                    with self._lock:
                        block = bytes(self._buf[: self.BLOCK])
                        del self._buf[: self.BLOCK]
                    sock.sendall(block + b"\x00" * (self.BLOCK - len(block)))
                    next_t += 0.02
                    delay = next_t - time.monotonic()
                    if delay > 0:
                        time.sleep(delay)
                    elif delay < -0.5:
                        next_t = time.monotonic()  # fell behind (laptop slow to read): resync
            except OSError as exc:
                log.warning("speaker %s:%d disconnected (%s); retrying", self.host, self.port, exc)
            finally:
                sock.close()

    def play(self, pcm: bytes) -> None:
        with self._lock:
            self._buf.extend(pcm)

    def stop(self) -> None:
        with self._lock:
            self._buf.clear()

    def playing_until(self) -> float:
        with self._lock:
            if not self._buf:
                return 0.0
            return time.monotonic() + len(self._buf) / float(BYTES_PER_S) + self.LATENCY

    def close(self) -> None:
        self._closed = True
        if self._thread is not None:
            self._thread.join(timeout=1.0)


class SplitAudio:
    """A USB mic (or none) plus a separate output, with SoundDeviceAudio's interface."""

    use_output = True

    def __init__(self, mic: Optional[SoundDeviceAudio], out) -> None:
        self.mic, self.out = mic, out
        self.use_input = mic is not None

    def start(self, on_mic: Optional[MicCallback]) -> None:
        if self.mic is not None and on_mic is not None:
            self.mic.start(on_mic)
        self.out.start(None)

    def play(self, pcm: bytes) -> None:
        self.out.play(pcm)

    def stop(self) -> None:
        self.out.stop()

    def playing_until(self) -> float:
        return self.out.playing_until()

    def close(self) -> None:
        if self.mic is not None:
            self.mic.close()
        self.out.close()


class RobotIO:
    """Speaker, mic and LED. Subclasses implement the ``_``-prefixed hooks.

    All public methods are thread-safe and non-blocking.
    """

    led_min_interval = 0.2  # G1 LedControl must be >= 200 ms apart

    def __init__(self) -> None:
        self._led = LatestValueThrottle(self._set_led, self.led_min_interval)

    def start(self, on_mic: MicCallback) -> None:
        """Begin delivering 16 kHz mono s16le mic audio to ``on_mic`` (any thread)."""
        raise NotImplementedError

    def close(self) -> None:
        self._led.close()

    def play(self, pcm: bytes) -> None:
        """Queue 16 kHz mono s16le speech."""
        raise NotImplementedError

    def stop_playback(self) -> None:
        raise NotImplementedError

    def playing_until(self) -> float:
        """``time.monotonic()`` at which queued speech is expected to finish."""
        raise NotImplementedError

    def led(self, rgb: RGB) -> None:
        r, g, b = (max(0, min(255, int(v))) for v in rgb)
        self._led.submit((r, g, b))

    def _set_led(self, rgb: RGB) -> None:
        raise NotImplementedError

    def status(self) -> dict:
        """Robot health for the logs (battery etc.); empty when unknown."""
        return {}

    def walking(self) -> Optional[bool]:
        """Whether the robot is being walked right now; None when not measured."""
        return None
