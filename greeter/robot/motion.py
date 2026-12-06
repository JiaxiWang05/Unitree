"""Is the robot being walked? Read from its leg joint speeds; this module never commands motion.

With ``--roam`` a team member walks the G1 around with the Unitree remote (the robot's own
locomotion). The greeter only needs to know when that is happening, so it stops inviting
people while the robot moves and starts again once it stands still.

The G1 publishes ``rt/lowstate`` (``unitree_hg`` ``LowState_``) at about 500 Hz; the first
12 motors are the legs (hip pitch/roll/yaw, knee, ankle pitch/roll, left then right).
Standing in balance mode, the legs barely move (well under 0.2 rad/s RMS); walking swings
hips and knees at several rad/s. The thresholds below are guesses to check on the robot.
"""

from __future__ import annotations

import math
import os
import struct
from collections import deque
from typing import Deque, Dict, FrozenSet, List, Optional, Sequence, Tuple

LEG_MOTORS = 12


class WalkDetector:
    """Leg-speed RMS over a short window, with hysteresis: walking starts fast, stops slowly."""

    def __init__(self, window_s: float = 0.5, start_rms: float = 0.6, stop_rms: float = 0.25, stop_after_s: float = 1.5,
                 stick_on: float = 0.2) -> None:
        self.window_s, self.start_rms, self.stop_rms, self.stop_after_s = window_s, start_rms, stop_rms, stop_after_s
        self.stick_on = stick_on
        self._samples: Deque[Tuple[float, float]] = deque()  # (t, mean square leg speed)
        self._quiet_since: Optional[float] = None
        self.walking = False
        self.rms = 0.0

    def feed(self, leg_dq: Sequence[float], now: float, stick: float = 0.0) -> bool:
        """``stick``: how far the remote's sticks are pushed (0..1). Pushed past ``stick_on`` the
        operator is asking to walk, so walking starts before the legs speed up, and a pushed
        stick keeps it from ending."""
        speeds = [float(v) for v in leg_dq[:LEG_MOTORS]]
        if not speeds:
            return self.walking
        if stick > self.stick_on:
            self.walking, self._quiet_since = True, None
        self._samples.append((now, sum(v * v for v in speeds) / len(speeds)))
        while self._samples and now - self._samples[0][0] > self.window_s:
            self._samples.popleft()
        self.rms = math.sqrt(sum(ms for _, ms in self._samples) / len(self._samples))
        if stick > self.stick_on:
            return True
        if not self.walking:
            if self.rms > self.start_rms:
                self.walking, self._quiet_since = True, None
        elif self.rms < self.stop_rms:
            if self._quiet_since is None:
                self._quiet_since = now
            elif now - self._quiet_since >= self.stop_after_s:
                self.walking = False
        else:
            self._quiet_since = None
        return self.walking


# --- the Unitree remote, read from rt/lowstate (read only) ------------------------------
# LowState_.wireless_remote is 40 bytes: [2:4] a little-endian bit field of the keys, then the
# sticks as floats: lx [4:8], rx [8:12], ry [12:16], ly [20:24] (unitree_sdk2 remote layout).
KEY_BITS = ("r1", "l1", "start", "select", "r2", "l2", "f1", "f2",
            "a", "b", "x", "y", "up", "right", "down", "left")

# Greeter actions on button chords. SELECT is held with a second key so that no chord is one
# of Unitree's own (L2+B damping, L1+L2 voice wake-up, L2+R2, START...). Check on the robot that
# none of these does anything in the robot's own walking mode before relying on them.
DEFAULT_CHORDS = {
    "invite": "select+up",  # invite the nearest person ahead now, even while walking
    "end": "select+down",  # end the chat or cancel the invitation in progress
    "pause": "select+left",  # stop / restart inviting people by itself
}


def decode_remote(data: Sequence[int]) -> Tuple[FrozenSet[str], float]:
    """(keys held, how far the sticks are pushed 0..1) from the 40 wireless_remote bytes."""
    raw = bytes(int(b) & 0xFF for b in data)
    if len(raw) < 24:
        return frozenset(), 0.0
    bits = struct.unpack_from("<H", raw, 2)[0]
    keys = frozenset(name for i, name in enumerate(KEY_BITS) if bits >> i & 1)
    lx, rx, ry = struct.unpack_from("<3f", raw, 4)
    ly = struct.unpack_from("<f", raw, 20)[0]
    sticks = [v if math.isfinite(v) else 0.0 for v in (lx, ly, rx, ry)]
    return keys, min(1.0, max(abs(v) for v in sticks))


def parse_chord(text: str) -> FrozenSet[str]:
    keys = frozenset(k.strip().lower() for k in text.split("+") if k.strip())
    unknown = keys - set(KEY_BITS)
    if not keys or unknown:
        raise ValueError("bad remote chord %r (keys: %s)" % (text, ", ".join(KEY_BITS)))
    return keys


def chords_from_env(env: Optional[Dict[str, str]] = None) -> Dict[str, FrozenSet[str]]:
    """Chords from GREETER_REMOTE_INVITE / _END / _PAUSE, else the defaults."""
    env = os.environ if env is None else env
    return {action: parse_chord(env.get("GREETER_REMOTE_%s" % action.upper()) or default)
            for action, default in DEFAULT_CHORDS.items()}


class RemoteButtons:
    """Turns held keys into greeter actions: an action fires once when its whole chord goes down."""

    def __init__(self, chords: Optional[Dict[str, FrozenSet[str]]] = None, repeat_s: float = 0.5) -> None:
        self.chords = chords if chords is not None else chords_from_env()
        self.repeat_s = repeat_s
        self._held: FrozenSet[str] = frozenset()
        self._last: Dict[str, float] = {}

    def feed(self, keys: FrozenSet[str], now: float) -> List[str]:
        fired = []
        for action, chord in self.chords.items():
            if chord <= keys and not chord <= self._held and now - self._last.get(action, -1e9) >= self.repeat_s:
                self._last[action] = now
                fired.append(action)
        self._held = keys
        return fired
