"""The webcam's own pictures during a visit, for looking at later (``--record-video`` or ``GREETER_RECORD_VIDEO=1``; off by default).

Pieces of a minute go to ``<record dir>/<day>/video/HHMMSS.avi`` (Motion JPEG, nothing drawn on them) with a ``HHMMSS.jsonl``
beside each: for every picture its time on the same clock as the sound and the events, and the people with their body points.
A piece appears there only when it is complete. Faces are recognisable: only with the lab's approval and with people told.
"""

from __future__ import annotations

import json
import logging
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import cv2
import numpy as np

from greeter import clock

log = logging.getLogger(__name__)
PIECE_S = 60.0


def people(detections: Sequence) -> List[Dict[str, Any]]:
    out = []
    for d in detections:
        one: Dict[str, Any] = {"id": d.track_id, "box": [round(float(v), 1) for v in d.bbox]}
        if d.keypoints is not None:
            one["xy"] = np.round(np.asarray(d.keypoints, dtype=float), 1).tolist()
        if d.keypoint_conf is not None:
            one["conf"] = np.round(np.asarray(d.keypoint_conf, dtype=float), 2).tolist()
        out.append(one)
    return out


class VisitVideo:
    """Writes in its own thread; when the disk or the processor is too slow, pictures are left out, never waited for."""

    def __init__(self, base: Path, fps: float = 10.0, min_free_gb: float = 5.0) -> None:
        self.base, self.fps, self.min_free_gb = Path(base).expanduser(), fps, min_free_gb
        self.part = self.base.parent / ".video-part"  # outside the recordings: half a file is never copied away
        self.dropped = 0
        self._q: "queue.Queue" = queue.Queue(maxsize=20)
        self._next = 0.0
        self._writer: Optional[cv2.VideoWriter] = None
        self._lines = None
        self._name, self._since, self._size = "", 0.0, None
        self._thread = threading.Thread(target=self._run, name="visit-video", daemon=True)
        self._thread.start()

    def frame(self, frame: np.ndarray, detections: Sequence, visit: bool, now: float) -> None:
        """Called for every picture; ``visit``: somebody is being talked to."""
        if not visit:
            if self._writer is not None:
                self._put(None)
            return
        if now < self._next:
            return
        self._next = max(self._next + 1.0 / self.fps, now)
        self._put((frame, people(detections), time.time()))

    def _put(self, item) -> None:
        try:
            self._q.put_nowait(item)
        except queue.Full:
            self.dropped += 1

    def _run(self) -> None:
        while True:
            item = self._q.get()
            if item == "stop":
                return self._finish()
            try:
                if item is None:
                    self._finish()
                else:
                    self._write(*item)
            except Exception:
                log.exception("visit video failed; it goes on without")
                self._writer = None

    def _write(self, frame: np.ndarray, who: list, wall: float) -> None:
        size = (frame.shape[1], frame.shape[0])
        if self._writer is not None and (wall - self._since >= PIECE_S or size != self._size):
            self._finish()
        if self._writer is None:
            self.part.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(str(self.part)).free / 1e9 < self.min_free_gb:
                return
            at = clock.uk_now()
            self._day, self._name, self._since, self._size = at.strftime("%Y-%m-%d"), at.strftime("%H%M%S"), wall, size
            writer = cv2.VideoWriter(str(self.part / (self._name + ".avi")), cv2.VideoWriter_fourcc(*"MJPG"), self.fps, size)
            if not writer.isOpened():
                raise OSError("cannot write video here")
            self._lines, self._writer = open(str(self.part / (self._name + ".jsonl")), "w"), writer
        self._writer.write(frame)
        self._lines.write(json.dumps({"wall": round(wall, 3), "people": who}) + "\n")

    def _finish(self) -> None:
        if self._writer is None:
            return
        self._writer.release()
        self._lines.close()
        self._writer = None
        to = self.base / self._day / "video"
        to.mkdir(parents=True, exist_ok=True)
        for end in (".jsonl", ".avi"):
            shutil.move(str(self.part / (self._name + end)), str(to / (self._name + end)))
        log.info("visit video: %s", to / (self._name + ".avi"))

    def close(self) -> None:
        if self._thread.is_alive():
            self._q.put("stop")
            self._thread.join(timeout=5.0)
        if self.dropped:
            log.warning("visit video: %d pictures left out (too slow)", self.dropped)
