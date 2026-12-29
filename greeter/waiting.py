"""How long to wait in a visitor's pause before answering.

A fixed 0.8 s cuts in on people who are only thinking, and is slow when they have clearly finished. The learned rule
looks at the pause pattern of the turn so far (how long they have talked, earlier pauses) and picks 0.35 to 1.55 s.
``wait_model.json``: 40 small trees trained on the pauses of the ICSI Meeting Corpus (CC BY 4.0). No words are used.

``GREETER_WAIT``: ``fixed`` (default; the learned time is only logged), ``learned``, or ``coin`` (one of the two at
random for each turn, logged, to compare them on real visitors).
"""

from __future__ import annotations

import json
import math
import os
import random
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from greeter.backends.scripted import _EnergyEars

MODE = os.environ.get("GREETER_WAIT", "fixed")
PAUSE_S = 0.2   # shorter gaps are part of speaking


class WaitModel:
    def __init__(self, path: Path = Path(__file__).with_name("wait_model.json")) -> None:
        m = json.loads(path.read_text())
        self.base, self.trees, self.edges, self.waits = m["base"], m["trees"], m["edges"], m["waits"]
        self.examples = m["examples"]

    def finished(self, row: List[Optional[float]]) -> float:
        """Chance that the turn is over. row: burst, turn, pauses, mean pause, last pause, seconds of speech."""
        s = self.base
        for tree in self.trees:
            node = tree[0]
            while len(node) > 1:
                feature, limit, left, right, missing_left = node
                v = row[feature]
                node = tree[left if (missing_left if v is None else v <= limit) else right]
            s += node[0]
        return 1.0 / (1.0 + math.exp(-s))

    def wait(self, row: List[Optional[float]]) -> float:
        p = self.finished(row)
        return self.waits[sum(p >= e for e in self.edges)]


_model: Optional[WaitModel] = None


class PauseEars(_EnergyEars):
    """_EnergyEars that sets the end of a turn anew at each pause. ``tell(kind, data)`` receives the log."""

    def __init__(self, speech_dbfs: float = -38.0, mode: Optional[str] = None,
                 tell: Optional[Callable[[str, Dict[str, Any]], Any]] = None, flip: Callable[[], float] = random.SystemRandom().random) -> None:
        super().__init__(speech_dbfs=speech_dbfs)
        global _model
        _model = _model or WaitModel()
        self.mode, self.tell, self.flip = mode or MODE, tell or (lambda kind, data: None), flip
        self.fixed_s = self.end_silence_s
        self._new_turn()

    def _new_turn(self) -> None:
        self.turn_s = self.burst_s = self.quiet_s = 0.0
        self.pauses: List[float] = []
        self.arm = self.mode if self.mode != "coin" else ""
        self.learned_s = self.end_silence_s = self.fixed_s

    def _at_pause(self) -> None:
        n = len(self.pauses)
        mean = sum(self.pauses) / n if n else None
        self.learned_s = _model.wait([self.burst_s, self.turn_s, n, mean, self.pauses[-1] if n else None, self.turn_s - sum(self.pauses)])
        if not self.arm:   # one coin per turn, logged before it has any effect
            self.arm = "learned" if self.flip() < 0.5 else "fixed"
            self.tell("moment", {"what": "turn", "arm": self.arm, "p_learned": 0.5, "turn_s": round(self.turn_s, 2)})
        self.end_silence_s = self.learned_s if self.arm == "learned" else self.fixed_s

    def feed(self, pcm: bytes) -> Optional[str]:
        seconds, before = len(pcm) / 32000.0, self.silence_s
        spoke = self.speech_s
        heard = super().feed(pcm)
        if self.speech_s > spoke:                # sound
            if spoke == 0.0:
                self._new_turn()
            elif before >= PAUSE_S - 1e-6:
                self.pauses.append(before)
                self.turn_s += before
                self.burst_s = 0.0
            else:
                self.turn_s += before
                self.burst_s += before
            self.turn_s += seconds
            self.burst_s += seconds
        elif heard is None and self.speech_s > 0.0 and before < PAUSE_S - 1e-6 <= self.silence_s:
            self._at_pause()
        if heard == "end":
            self.tell("waited", {"arm": self.arm or self.mode, "used_s": round(self.end_silence_s, 2), "learned_s": round(self.learned_s, 2),
                                 "turn_s": round(self.turn_s, 2), "pauses": len(self.pauses)})
        return heard
