"""Live view: what the robot sees and what it is doing, in any browser on the robot's network.

``python -m greeter --live-view 8080`` (or ``GREETER_LIVE_VIEW=8080``), then open
``http://192.168.123.164:8080`` on the laptop. Same picture as the demo video: boxes, skeletons,
distance, facing, the robot's state and LED colour, and subtitles of what is said. Frames are only
drawn and encoded while someone is watching. Standard library HTTP server, MJPEG stream.

There is no password, so it listens only on the robot's cable address (``--local-ip``), not on the
Wi-Fi the robot also joins: visitors are on camera.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Deque, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from greeter.robot.demo import CAPTION_S, annotate

log = logging.getLogger(__name__)

PAGE = b"""<!doctype html><html><head><meta charset="utf-8"><title>G1 greeter live view</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{margin:0;background:#111;color:#ddd;font:14px sans-serif;text-align:center}
img{max-width:100%;height:auto;margin-top:8px;image-rendering:auto}p{margin:6px}</style></head>
<body><p>G1 greeter: what the robot sees and is doing (refresh if it stops)</p>
<img src="/stream" alt="live view"></body></html>"""
BOUNDARY = b"greeterframe"


class LiveView:
    def __init__(self, port: int, fps: float = 10.0, host: str = "127.0.0.1") -> None:
        self.port, self.period = port, 1.0 / fps
        self.t0 = time.monotonic()
        self._jpeg: Optional[bytes] = None
        self._seq = 0
        self._cond = threading.Condition()
        self._clients = 0
        self._last = 0.0
        self._captions: Deque[Tuple[float, str, str]] = deque(maxlen=6)
        self._closed = False
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the greeter log clean
                pass

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    self._send(200, "text/html; charset=utf-8", PAGE)
                elif self.path.startswith("/snapshot"):
                    view._join(+1)  # ask for a fresh frame: none are drawn while nobody watches
                    try:
                        jpeg = view.wait_frame(view._seq, 3.0)[1]
                    finally:
                        view._join(-1)
                    self._send(200, "image/jpeg", jpeg) if jpeg else self._send(503, "text/plain", b"no frame yet")
                elif self.path.startswith("/stream"):
                    self._stream()
                else:
                    self._send(404, "text/plain", b"not found")

            def _send(self, code, ctype, body):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _stream(self):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=" + BOUNDARY.decode())
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                view._join(+1)
                seq = -1
                try:
                    while not view._closed:
                        seq, jpeg = view.wait_frame(seq, 2.0)
                        if jpeg is None:
                            continue
                        self.wfile.write(b"--" + BOUNDARY + b"\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    view._join(-1)

        self._server = ThreadingHTTPServer((host, port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, name="live-view", daemon=True)
        self._thread.start()
        log.info("live view: open http://%s:%d in a browser", host, port)

    # --- clients and frames ------------------------------------------------------
    def _join(self, n: int) -> None:
        with self._cond:
            self._clients += n
        log.info("live view: %d watching", self._clients)

    def wanted(self, now: float) -> bool:
        """Draw a frame now? Only while someone is watching, at most ``fps`` a second."""
        return (self._clients > 0 or self._jpeg is None) and now - self._last >= self.period

    def wait_frame(self, after_seq: int, timeout: float) -> Tuple[int, Optional[bytes]]:
        with self._cond:
            if self._seq == after_seq or self._jpeg is None:
                self._cond.wait(timeout)
            return self._seq, self._jpeg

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
        self._last = now
        img = annotate(frame, detections, snap, status, now - self.t0, led=led, captions=self._current_captions(now))
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        if not ok:
            return
        with self._cond:
            self._jpeg, self._seq = buf.tobytes(), self._seq + 1
            self._cond.notify_all()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with self._cond:
            self._cond.notify_all()
        self._server.shutdown()
        self._server.server_close()
