"""Live view: what the robot sees, hears, thinks and does, and why, in any browser on its network.

``python -m greeter --live-view 8080`` (or ``GREETER_LIVE_VIEW=8080``), then open
``http://192.168.123.164:8080`` on the laptop (``scripts/live-view.sh`` does it). The page shows

* the chest webcam with boxes, skeletons, distance and facing (``/stream``),
* the head D435i: depth with the talk spot (``/depth``) and its colour picture (``/color``),
* the rules of the state machine with their present values (``greeter.dialogue.explain``), what was
  heard, the model's private note, what was said, and the last minute as a timeline (``/mind``),
* ``/health``: is everything working? Numbers only, no picture and no words: the control page makes its
  light for the person on duty from it (``panel/duty.py``).

Pictures are only drawn, and the mind only explained, while someone is watching. Standard library HTTP
server; the page (``live.html``) loads nothing from the internet.

There is no password, so it listens only on the robot's cable address (``--local-ip``), not on the
Wi-Fi the robot also joins: visitors are on camera.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from greeter.robot.demo import CAPTION_S, annotate

log = logging.getLogger(__name__)

PAGE = Path(__file__).with_name("live.html")
BOUNDARY = b"greeterframe"


MIND_S = 0.2  # the mind is explained this often


class Channel:
    """The newest JPEG of one picture, and who is watching it."""

    def __init__(self, fps: float) -> None:
        self.period = 1.0 / fps
        self._jpeg: Optional[bytes] = None
        self._seq = 0
        self._cond = threading.Condition()
        self._clients = 0
        self._last = 0.0

    def _join(self, n: int) -> None:
        with self._cond:
            self._clients += n

    def wanted(self, now: float) -> bool:
        """Draw a frame now? Only while someone is watching, at most ``fps`` a second."""
        return (self._clients > 0 or self._jpeg is None) and now - self._last >= self.period

    def wait_frame(self, after_seq: int, timeout: float) -> Tuple[int, Optional[bytes]]:
        with self._cond:
            if self._seq == after_seq or self._jpeg is None:
                self._cond.wait(timeout)
            return self._seq, self._jpeg

    def show(self, img: np.ndarray, now: float) -> None:
        self._last = now
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        if not ok:
            return
        with self._cond:
            self._jpeg, self._seq = buf.tobytes(), self._seq + 1
            self._cond.notify_all()


class LiveView(Channel):
    """The webcam picture is this channel itself; ``depth`` and ``color`` are the head D435i's."""

    def __init__(self, port: int, fps: float = 10.0, host: str = "127.0.0.1") -> None:
        super().__init__(fps)
        self.port = port
        self.depth, self.color = Channel(8.0), Channel(8.0)
        self.t0 = time.monotonic()
        self.scene = None  # vision.Scene: the rules for noticing somebody
        self.facts = None  # GreeterApp.facts: visits, failed answers
        self._beats: Dict[str, float] = {}  # when the camera and the microphone last gave something
        self._status: Dict[str, Any] = {}
        self._captions: Deque[Tuple[float, str, str]] = deque(maxlen=6)
        self._closed = False
        self._led: Optional[Tuple[int, int, int]] = None
        self._mind: Dict[str, Any] = {}
        self._mind_at = 0.0
        self._minds = 0  # pages open
        self._log: Deque[Dict[str, Any]] = deque(maxlen=60)
        self._log_n = 0
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the greeter log clean
                pass

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
                elif self.path == "/live.woff2":
                    self._send(200, "font/woff2", PAGE.with_name("live.woff2").read_bytes())
                elif self.path.startswith("/snapshot"):
                    view._join(+1)  # ask for a fresh frame: none are drawn while nobody watches
                    try:
                        jpeg = view.wait_frame(view._seq, 3.0)[1]
                    finally:
                        view._join(-1)
                    self._send(200, "image/jpeg", jpeg) if jpeg else self._send(503, "text/plain", b"no frame yet")
                elif self.path.startswith("/stream"):
                    self._stream(view)
                elif self.path.startswith("/depth"):
                    self._stream(view.depth)
                elif self.path.startswith("/color"):
                    self._stream(view.color)
                elif self.path == "/health":
                    self._send(200, "application/json", json.dumps(view.health(), default=str).encode())
                elif self.path.startswith("/mind"):
                    self._mind()
                else:
                    self._send(404, "text/plain", b"not found")

            def _send(self, code, ctype, body):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _stream(self, channel):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=" + BOUNDARY.decode())
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                channel._join(+1)
                seq = -1
                try:
                    while not view._closed:
                        new, jpeg = channel.wait_frame(seq, 2.0)
                        if jpeg is None or new == seq:
                            continue
                        seq = new
                        self.wfile.write(b"--" + BOUNDARY + b"\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                except OSError:  # the browser went away
                    pass
                finally:
                    channel._join(-1)

            def _mind(self):
                """Server-sent events: the explanation five times a second, and each new log line once."""
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                view._watch(+1)
                seen = 0
                try:
                    while not view._closed:
                        seen, data = view._mind_message(seen)
                        self.wfile.write(b"data: " + json.dumps(data, default=str).encode() + b"\n\n")
                        self.wfile.flush()
                        time.sleep(MIND_S)
                except OSError:
                    pass
                finally:
                    view._watch(-1)

        self._server = ThreadingHTTPServer((host, port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, name="live-view", daemon=True)
        self._thread.start()
        log.info("live view: open http://%s:%d in a browser", host, port)

    # --- is everything working? ----------------------------------------------------
    def beat(self, what: str) -> None:
        """``what`` (camera, mic) gave something new just now."""
        self._beats[what] = time.monotonic()

    def still(self, limit: float = 10.0) -> List[str]:
        """Which of camera and mic have stopped: they gave something before, and now nothing for ``limit`` seconds."""
        now = time.monotonic()
        return [k for k, t in list(self._beats.items()) if now - t > limit]

    def status(self, data: Dict[str, Any]) -> None:
        self._status = dict(data)

    def health(self) -> Dict[str, Any]:
        now = time.monotonic()
        try:
            facts = dict(self.facts()) if self.facts is not None else {}
        except Exception:  # a page to look at must never stop the robot
            log.exception("live view: no facts")
            facts = {}
        return dict(facts, up_s=round(now - self.t0, 1), battery=self._status.get("battery_soc"),
                    ages={k: round(now - t, 1) for k, t in list(self._beats.items())})

    # --- the mind ----------------------------------------------------------------
    def _watch(self, n: int) -> None:
        with self._cond:
            self._minds += n
        log.info("live view: %d page(s) open", self._minds)

    def mind_wanted(self, now: float) -> bool:
        return self._minds > 0 and now - self._mind_at >= MIND_S

    def mind(self, data: Dict[str, Any], now: float) -> None:
        self._mind, self._mind_at = data, now

    def log(self, kind: str, data: Any = None) -> None:
        """Something happened: heard, thought, said, decided."""
        with self._cond:
            self._log_n += 1
            self._log.append({"n": self._log_n, "t": round(time.monotonic() - self.t0, 2), "kind": kind, "data": data})

    def _mind_message(self, seen: int) -> Tuple[int, Dict[str, Any]]:
        now = time.monotonic()
        with self._cond:
            new = [e for e in self._log if e["n"] > seen]
            seen = self._log_n
        # a picture that stopped is shown as stopped, not as the present
        ages = {name: None if c._jpeg is None else round(now - c._last, 1)
                for name, c in (("stream", self), ("depth", self.depth), ("color", self.color))}
        return seen, {"t": round(now - self.t0, 2), "mind": self._mind, "mind_age": round(now - self._mind_at, 1),
                      "led": self._led, "log": new, "ages": ages}

    # --- subtitles and the webcam picture ------------------------------------------
    def caption(self, who: str, text: str) -> None:
        text = " ".join(str(text or "").split())
        if text:
            with self._cond:
                self._captions.append((time.monotonic(), who, text))

    def _current_captions(self, now: float) -> List[Tuple[str, str]]:
        with self._cond:
            return [(who, text) for t, who, text in self._captions if now - t <= CAPTION_S][-2:]

    def frame(self, frame: np.ndarray, detections: Sequence, snap, status: str, now: float,
              led: Optional[Tuple[int, int, int]] = None) -> None:
        self._led = led
        self.show(annotate(frame, detections, snap, status, now - self.t0, led=led, captions=self._current_captions(now)), now)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for channel in (self, self.depth, self.color):
            with channel._cond:
                channel._cond.notify_all()
        self._server.shutdown()
        self._server.server_close()
