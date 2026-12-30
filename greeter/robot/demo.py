"""Demo recording from the robot's point of view: annotated video plus what was said.

``python -m greeter --demo-video ~/demo.mp4`` writes, until Ctrl-C:

* ``demo.mp4``        the chest webcam at 10 fps, with each person's box and skeleton, distance,
                      whether they face the robot, the target, the robot's state and LED colour,
                      and subtitles of what the robot said and (with a real backend) what it heard
* ``demo-robot.wav``  the robot's voice (what it played), 16 kHz mono, on the same clock
* ``demo-mic.wav``    what the mic heard (the visitor), 16 kHz mono, on the same clock
* ``demo-final.mp4``  video and both voices together, if ffmpeg is available (else the command
                      to run on the laptop is logged)
"""

from __future__ import annotations

import atexit
import logging
import queue
import shlex
import shutil
import subprocess
import threading
import time
import wave
from collections import deque
from pathlib import Path
from typing import Any, Deque, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from greeter.protocol import AUDIO_RATE

log = logging.getLogger(__name__)

# COCO-17 skeleton (Ultralytics pose keypoint order)
SKELETON = (
    (5, 7), (7, 9), (6, 8), (8, 10), (5, 6), (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16), (0, 1), (0, 2), (1, 3), (2, 4),
)
GREEN, AMBER, GREY, WHITE, BLACK = (60, 200, 60), (0, 170, 255), (170, 170, 170), (255, 255, 255), (0, 0, 0)
CAPTION_S = 6.0  # how long a subtitle stays up


class _AlignedWav:
    """A 16 kHz mono WAV whose sample n is at t0 + n / 16000: gaps are filled with silence.

    ``add`` only queues (it is called from the mic callback and the event loop); a thread writes.
    """

    def __init__(self, path: Path, t0: float) -> None:
        self.path, self.t0 = path, t0
        self._w = wave.open(str(path), "wb")
        self._w.setnchannels(1)
        self._w.setsampwidth(2)
        self._w.setframerate(AUDIO_RATE)
        self._n = 0  # samples written
        self._q: "queue.Queue[Optional[Tuple[float, bytes]]]" = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="demo-wav", daemon=True)
        self._thread.start()
        self._closed = False

    def add(self, pcm: bytes, now: Optional[float] = None) -> None:
        if not self._closed:
            self._q.put((time.monotonic() if now is None else now, pcm))

    def _write(self, now: float, pcm: bytes) -> None:
        at = int(round((now - self.t0) * AUDIO_RATE))
        if at > self._n:  # silence up to now; audio that arrives early just follows on
            self._w.writeframes(b"\x00\x00" * (at - self._n))
            self._n = at
        pcm = pcm[: len(pcm) & ~1]
        if pcm:
            self._w.writeframes(pcm)
            self._n += len(pcm) // 2

    def _run(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                return
            try:
                self._write(*item)
            except Exception:
                log.exception("demo: writing %s failed", self.path.name)

    def close(self, now: Optional[float] = None) -> None:
        if self._closed:
            return
        self._closed = True
        self._q.put((time.monotonic() if now is None else now, b""))  # pad to the end of the video
        self._q.put(None)
        self._thread.join(timeout=10.0)
        self._w.close()


class DemoRecorder:
    def __init__(self, path: str, fps: float = 10.0) -> None:
        p = Path(path).expanduser()
        if p.suffix.lower() != ".mp4":
            p = p.with_suffix(".mp4")
        p.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.fps = p, fps
        self.t0 = time.monotonic()
        self.robot = _AlignedWav(p.with_name(p.stem + "-robot.wav"), self.t0)
        self.mic = _AlignedWav(p.with_name(p.stem + "-mic.wav"), self.t0)
        self._writer: Optional[cv2.VideoWriter] = None
        self._written = 0
        self._last: Optional[np.ndarray] = None
        self._closed = False
        self._lock = threading.Lock()
        self._captions: Deque[Tuple[float, str, str]] = deque(maxlen=6)
        atexit.register(self.close)
        log.info("demo: recording to %s (Ctrl-C to stop)", p)

    # --- audio and subtitles -------------------------------------------------
    def robot_audio(self, pcm: bytes) -> None:
        self.robot.add(pcm)

    def mic_audio(self, pcm: bytes) -> None:
        self.mic.add(pcm)

    def caption(self, who: str, text: str) -> None:
        text = " ".join(str(text or "").split())
        if text:
            with self._lock:
                self._captions.append((time.monotonic(), who, text))

    def _current_captions(self, now: float) -> List[Tuple[str, str]]:
        with self._lock:
            return [(who, text) for t, who, text in self._captions if now - t <= CAPTION_S][-2:]

    # --- video ---------------------------------------------------------------
    def _open(self, w: int, h: int) -> None:
        self._writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"mp4v"), self.fps, (w, h))
        if not self._writer.isOpened():
            self.path = self.path.with_suffix(".avi")
            self._writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"MJPG"), self.fps, (w, h))
            log.warning("demo: mp4 not available here, writing %s", self.path)

    def frame(self, frame: np.ndarray, detections: Sequence, snap, status: str, now: float,
              led: Optional[Tuple[int, int, int]] = None) -> None:
        img = annotate(frame, detections, snap, status, now - self.t0, led=led, captions=self._current_captions(now))
        with self._lock:
            if self._closed:
                return
            if self._writer is None:
                self._open(img.shape[1], img.shape[0])
            due = int((now - self.t0) * self.fps) + 1
            for _ in range(min(due - self._written, int(3 * self.fps))):  # keep the video on the wall clock
                self._writer.write(img)
            self._written = max(self._written, due)
            self._last = img

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            now = time.monotonic()
            if self._writer is not None and self._last is not None:
                for _ in range(max(0, min(int((now - self.t0) * self.fps) + 1 - self._written, int(3 * self.fps)))):
                    self._writer.write(self._last)
                self._writer.release()
        self.robot.close(now)
        self.mic.close(now)
        self._mux()

    def _mux(self) -> None:
        final = self.path.with_name(self.path.stem + "-final.mp4")
        exe = ffmpeg_exe()
        cmd = mux_command(self.path, self.robot.path, self.mic.path, final, exe or "ffmpeg")
        if exe is None:
            log.info("demo: saved %s, %s, %s. To join them (on the laptop, with ffmpeg):\n  %s",
                     self.path, self.robot.path.name, self.mic.path.name, shlex.join(cmd))
            return
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
            log.info("demo: video with sound saved to %s", final)
        except Exception as exc:
            log.warning("demo: ffmpeg failed (%s); run it by hand:\n  %s", exc, shlex.join(cmd))


def ffmpeg_exe() -> Optional[str]:
    """The system ffmpeg, else the one bundled with the imageio-ffmpeg package if installed."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def mux_command(video: Path, robot_wav: Path, mic_wav: Path, out: Path, exe: str = "ffmpeg") -> list:
    """ffmpeg: H.264 video + the robot's voice and the mic mixed (mic a little quieter).

    amix halves each input in older ffmpeg (4.2 on Ubuntu 20.04), so the mix is doubled again.
    """
    return [
        exe, "-y", "-i", str(video), "-i", str(robot_wav), "-i", str(mic_wav),
        "-filter_complex", "[2:a]volume=0.7[m];[1:a][m]amix=inputs=2:duration=longest,volume=2[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out),
    ]


def _ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")  # cv2 fonts draw ASCII only


def _wrap(text: str, width: int) -> List[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = word if not line else line + " " + word
    if line:
        lines.append(line)
    return lines


def annotate(frame: np.ndarray, detections: Sequence, snap, status: str, t: float,
             led: Optional[Tuple[int, int, int]] = None, captions: Sequence[Tuple[str, str]] = ()) -> np.ndarray:
    """The frame with skeletons, per-person labels, a status bar, the LED colour and subtitles."""
    img = frame.copy()
    h, w = img.shape[:2]
    people = {p.track_id: p for p in (snap.people if snap is not None else [])}
    target = None
    if "(target #" in status:
        try:
            target = int(status.rsplit("#", 1)[1].rstrip(")"))
        except ValueError:
            target = None
    for det in detections:
        kp, kc = getattr(det, "keypoints", None), getattr(det, "keypoint_conf", None)
        p = people.get(int(det.track_id)) if det.track_id is not None else None
        colour = GREEN if (p is not None and p.facing) else GREY
        if p is not None and p.track_id == target:
            colour = AMBER
        x1, y1, x2, y2 = (int(v) for v in det.bbox)
        cv2.rectangle(img, (x1, y1), (x2, y2), colour, 3 if colour is AMBER else 2)
        if kp is not None and kc is not None:
            for a, b in SKELETON:
                if kc[a] >= 0.5 and kc[b] >= 0.5:
                    cv2.line(img, (int(kp[a][0]), int(kp[a][1])), (int(kp[b][0]), int(kp[b][1])), colour, 2)
            for i in range(len(kp)):
                if kc[i] >= 0.5:
                    cv2.circle(img, (int(kp[i][0]), int(kp[i][1])), 3, WHITE, -1)
        if p is not None:
            parts = ["#%d" % p.track_id]
            if p.distance is not None:
                parts.append("%.1f m" % p.distance)
            parts.append("facing %.1fs" % p.facing_for if p.facing else "not facing")
            if p.at_spot:
                parts.append("on spot")
            _label(img, "  ".join(parts), (x1 + 2, max(50, y1 + 18)), colour)
    # status bar: state, LED colour, clock
    cv2.rectangle(img, (0, 0), (w, 30), BLACK, -1)
    cv2.putText(img, _ascii(status), (8, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.6, WHITE, 1, cv2.LINE_AA)
    if led is not None:
        r, g, b = (int(v) for v in led)
        cv2.circle(img, (w - 95, 15), 9, (b, g, r), -1)
        cv2.circle(img, (w - 95, 15), 9, WHITE, 1)
        cv2.putText(img, "LED", (w - 130, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.45, WHITE, 1, cv2.LINE_AA)
    clock = "%d:%02d" % (int(t) // 60, int(t) % 60)
    cv2.putText(img, clock, (w - 60, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.6, WHITE, 1, cv2.LINE_AA)
    # subtitles above the talk-spot line
    lines: List[Tuple[str, Any]] = []
    for who, text in captions:
        colour = AMBER if who == "Robot" else WHITE
        for i, line in enumerate(_wrap(_ascii(text), max(20, w // 11))[-3:]):
            lines.append((("%s: " % who if i == 0 else "   ") + line, colour))
    y = h - 34 - 22 * len(lines)
    for text, colour in lines:
        _label(img, text, (8, y + 22), colour)
        y += 22
    spot = "talk spot: occupied" if (snap is not None and snap.spot_occupied) else "talk spot: empty"
    _label(img, spot, (8, h - 10), GREEN if (snap is not None and snap.spot_occupied) else GREY)
    return img


def _label(img: np.ndarray, text: str, org, colour) -> None:
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    x, y = org
    cv2.rectangle(img, (x - 2, y - th - 6), (x + tw + 4, y + 4), BLACK, -1)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 1, cv2.LINE_AA)


class CaptionTee:
    """Wraps the app's recorder so robot lines and visitor transcripts also become demo subtitles."""

    def __init__(self, inner, *sinks) -> None:
        self._inner, self._sinks = inner, sinks  # DemoRecorder and/or LiveView: anything with caption()

    def event(self, kind: str, data: Any = None) -> None:
        who = "Robot" if kind in ("robot", "robot_clip") else "Visitor" if kind == "visitor" else None
        if who and data:
            text = data.get("text", data) if isinstance(data, dict) else data
            for sink in self._sinks:
                sink.caption(who, str(text))
        self._log(kind, data)
        return self._inner.event(kind, data)

    def trace(self, kind: str, data: Any = None) -> None:
        if kind == "state":  # what the robot decided, and why
            from greeter.dialogue.explain import why

            self._log(kind, dict(data, why=why(data.get("reason") or "")))
        return self._inner.trace(kind, data)

    def _log(self, kind: str, data: Any) -> None:
        for sink in self._sinks:
            if hasattr(sink, "log"):
                sink.log(kind, data)

    def __getattr__(self, name: str):
        return getattr(self._inner, name)
