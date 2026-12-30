"""Interaction ladder (design doc 3.2): IDLE -> NOTICED -> BID -> OPEN -> CONVERSE -> CLOSE -> COOLDOWN.

* IDLE      perception only, LED white breathing.
* NOTICED   someone worth inviting (anyone by default; only people in green with
            ``invite="green"``) within 5 m who isn't walking past: open a warm
            session and generate the opener in the background (LED blinks blue).
            Someone who walks straight up (nearer than 1.2 m, facing us) is greeted at
            once and goes to CONVERSE. If the target isn't looking and somebody else is, let go.
* BID       target at 1.2-2.2 m, facing us >= 0.8 s, 8 s since the last
            bid, not invited in the last 30 min: play the opener (<= 15 words,
            names something they wear, invites them over). Not ready within 1 s:
            play a canned clip ("Hey there!" or "Hey, you in the green!").
* OPEN      they reply, step onto the talk spot or keep facing 1.5 s: talk.
            Still standing near without answering: one second try with another line.
            Otherwise drop silently (they count as invited).
            Anyone speaking on the talk spot can also start a conversation.
* CONVERSE  until goodbye (theirs or the robot's), nobody in range for 4 s, someone
            queued 30 s after 2 min of chat, or the 4 min cap. Someone talking for
            20 s without a break gets a polite cut-in; at 90 s the model is told to
            start wrapping up. LED green: their turn, amber: thinking, blue: speaking.
* CLOSE     one-line takeaway (skipped if they left or the robot already said goodbye).
* COOLDOWN  close the session, then back to IDLE.

``invite="nobody"``: an information point. Nobody is called over: the first three steps are skipped. The light is
green while someone stands in front (within ``point_dist``, facing, or on the talk spot); whoever speaks is answered,
and someone who stands there facing the robot without a word gets one short hello. It closes without a goodbye
unless the visitor says one, and is ready for the next question at once.

Several people: the model may decide that they were talking to each other (``on_aside``). Then the robot says nothing,
does not fill the pause, does not cut in, and does not say goodbye into their conversation. Once per group it may help with
something it overheard (``may_join``, ``on_join``): when the one who was asked does not know, or nobody answers. Then it leaves
them alone again, unless they speak to it.

``roam``: a team member walks the robot with the Unitree remote. While the robot
side reports walking, nothing new starts and an invitation in progress is dropped;
walking on for 2 s during a chat closes it. The remote's buttons (``greeter.robot.motion``)
override that: "invite" starts an invitation to the person ahead even while walking, and
that visit is only ended by the visitor, the usual timers or the "end" button.

Pure logic with an explicit ``now``: every input returns a list of actions for
the runner (``greeter.dialogue.app``). This program never moves the robot.
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from greeter.dialogue import prompts
from greeter.dialogue.goodbye import is_goodbye
from greeter.vision import iou

log = logging.getLogger(__name__)


class State(str, Enum):
    IDLE = "idle"
    NOTICED = "noticed"
    BID = "bid"
    OPEN = "open"
    CONVERSE = "converse"
    CLOSE = "close"
    COOLDOWN = "cooldown"


SESSION_STATES = (State.NOTICED, State.BID, State.OPEN, State.CONVERSE, State.CLOSE)
# the visitor is heard only once invited (or once they started talking on the talk spot)
LISTENING_STATES = (State.OPEN, State.CONVERSE, State.CLOSE)


# --- actions -------------------------------------------------------------------
@dataclass(frozen=True)
class EnableTriggers:
    enabled: bool


@dataclass(frozen=True)
class Release:
    track_id: int


@dataclass(frozen=True)
class Stream:
    mic: bool
    video: bool


@dataclass(frozen=True)
class LedMode:
    mode: str  # idle | noticed | listening | thinking | speaking


@dataclass(frozen=True)
class OpenSession:
    jpeg: Optional[bytes]
    note: str
    replay: bool = True  # without a picture: they have just spoken, so the last 2 s of sound go to the model


@dataclass(frozen=True)
class PrepareOpener:
    jpeg: bytes
    instruction: str


@dataclass(frozen=True)
class PlayOpener:
    pass


@dataclass(frozen=True)
class PlayClip:
    name: str
    remember: bool = True  # tell the model it said this (not for "let me think" fillers)


@dataclass(frozen=True)
class Begin:
    instruction: Optional[str]  # None: wait for the visitor to speak


@dataclass(frozen=True)
class SendText:
    text: str


@dataclass(frozen=True)
class CutIn:
    instruction: str  # speak now, over a visitor who hasn't paused


@dataclass(frozen=True)
class AddNote:
    text: str  # silent context for the model's next reply


@dataclass(frozen=True)
class Moment:
    """A coin was flipped: written to the visit's log before anything is said."""
    data: Dict[str, Any]


@dataclass(frozen=True)
class StopAudio:
    pass


@dataclass(frozen=True)
class CloseSession:
    pass


Action = Any


@dataclass
class DialogueConfig:
    notice_timeout_s: float = 20.0  # noticed but never came into bid range: let go
    lost_s: float = 3.0  # target unseen this long during NOTICED/BID/OPEN
    bid_min_dist: float = 1.2
    bid_max_dist: float = 2.2
    bid_facing_s: float = 0.8
    opener_wait_s: float = 1.0  # then the canned clip
    open_facing_s: float = 1.5
    open_timeout_s: float = 4.0
    walk_up: bool = True  # greet someone who comes straight to within bid_min_dist
    second_try: bool = True  # no answer but still standing near: one more line, once
    second_try_dist: float = 2.5
    second_try_speed: float = 0.6  # moving sideways faster than this: they are leaving
    switch_after_s: float = 2.0  # noticed someone who isn't looking while another person is: change over
    crowd_pauses: bool = False  # True: no invitations while there is a crowd
    filler_after_s: float = 3.0  # reply still not here this long after their turn: "let me think" (0 = off)
    nudge_after_s: float = 7.0  # they went quiet but are still here: one relaxed remark (0 = off)
    # Coin: at every quiet moment (they are here and silent) draw "speak" or "wait" at random and log it.
    # A visitor's turn is always answered; only the robot's own remarks are drawn.
    coin: bool = False
    coin_every_s: float = 3.0  # quiet this long: a moment; still quiet as long again: the next one
    coin_p: float = 0.5  # chance of "speak"
    coin_max_speak: int = 2  # remarks into one silence, then no more moments until they talk
    global_cooldown_s: float = 8.0  # between bids
    invited_memory_s: float = 1800.0  # same track not invited again within 30 min
    converse_range: float = 2.5  # "still here" during a conversation
    spot_empty_s: float = 4.0
    queue_s: float = 30.0
    queue_after_s: float = 120.0
    queue_range: float = 3.0
    max_visit_s: float = 240.0
    silence_s: float = 15.0  # safety net: nobody spoke and the robot was quiet (0 = off)
    close_timeout_s: float = 8.0
    cooldown_s: float = 2.0
    reacquire_iou: float = 0.3
    spot_accept_margin_s: float = 0.5  # spot filled from just before the invitation began = they accepted
    invite: str = "anyone"  # "anyone", "green" or "nobody" (greeter.dialogue.prompts)
    point_dist: float = 1.8  # information point: someone this near and facing is standing at it
    point_hold_s: float = 1.5  # they look at each other for a moment: still at the point
    point_facing_s: float = 2.5  # there this long without a word: one short hello
    point_cooldown_s: float = 0.3  # and ready for the next one
    deaf_after_bye_s: float = 4.0  # their "bye, thanks!" after the robot's goodbye does not start a new chat
    others_dist: float = 3.0  # someone else this near: they may be talking to each other
    others_memory_s: float = 5.0
    join_every_s: float = 120.0  # helped a group uninvited: not again this soon, unless everybody has left (0 = never join in)
    join_empty_s: float = 5.0  # nobody near for this long: the next people are a new group
    late_close_s: float = 15.0  # a time limit waits this long for a pause, or for the answer
    roam: bool = False  # a team member walks the robot around with the remote
    cut_in_s: float = 20.0  # visitor talking this long without a break: cut in politely (0 = off)
    wrap_after_s: float = 90.0  # tell the model to start wrapping up (0 = off)
    bye_min_visit_s: float = 15.0  # the robot's own goodbye ends the chat after this long
    walk_close_s: float = 2.0  # robot walked on this long during a chat: close it
    # The remote's "invite" button (--roam): the operator chose this person, so walking doesn't
    # drop the invitation or end the chat (the "end" button does), and facing isn't required.
    manual_max_dist: float = 4.0
    manual_cooldown_s: float = 2.0


class Dialogue:
    def __init__(self, cfg: Optional[DialogueConfig] = None) -> None:
        self.cfg = cfg or DialogueConfig()
        self.state = State.IDLE
        self.entered_at = 0.0
        self.transitions: List[Tuple[str, str, str]] = []  # (from, to, reason)
        self.target_id: Optional[int] = None
        self.target_box: Optional[Tuple[float, float, float, float]] = None
        self.target: Dict[str, Any] = {}  # latest Person dict of the target
        self.target_seen = 0.0
        self.group_size = 1
        self.snapshot: Dict[str, Any] = {"people": [], "crowd": False, "spot_occupied": False}
        self.invited: Dict[int, float] = {}
        self.last_bid = -1e9
        self.opener_ready = False
        self.bid_played = False
        self.bid_audio_seen = False
        self.visit_started = 0.0
        self.last_user = 0.0
        self.speech_until = 0.0
        self.robot_playing = False
        self.thinking = False
        self.turn_done = False
        self.in_range_seen = 0.0
        self.spot_listen = False
        self.spot_since: Optional[float] = None  # when the talk spot last became occupied
        self.talk_since: Optional[float] = None  # start of the visitor's current unbroken turn
        self.cut_in_done = False
        self.wrap_sent = False
        self.bot_goodbye = False
        self.walking = False
        self.walking_since = 0.0
        self.manual = False  # this visit started from the remote's invite button
        self.tried_twice = False
        self.bid_dist: Optional[float] = None
        self.turn_ended_at = 0.0
        self.filler_done = False  # for this turn
        self.filler_last_turn = False  # never on two turns running
        self.nudged = False  # since they last spoke
        self.flip = random.SystemRandom().random
        self.moment_at = 0.0  # the last coin
        self.moments = self.turns = 0  # this visit
        self.spoke_up = 0  # remarks into the current silence
        self.near_before: Optional[int] = None  # people near at the end of their last turn
        self.aside = False  # the last thing heard was not for the robot
        self.others_seen = float("-inf")
        self.joined_at = float("-inf")  # it last helped with something it overheard
        self.joined = False  # it is saying it, or has just said it, and they have not spoken since
        self.near_seen = float("-inf")  # anybody near at all
        self.here_seen = float("-inf")  # somebody at the information point
        self.said_bye = False  # the last visit ended with a goodbye
        self._spot_source = "webcam"
        self.session_ended_at = float("-inf")
        self.end_reason = ""
        self._led = ""

    # --- helpers -------------------------------------------------------------
    def speaking(self, now: float) -> bool:
        return self.robot_playing or self.speech_until > now

    def _people(self) -> List[Dict[str, Any]]:
        return list(self.snapshot.get("people", []))

    def _near(self) -> List[Dict[str, Any]]:
        """People within talking distance who have been in view for a second (not a passing flicker)."""
        return [p for p in self._people()
                if (p.get("distance") or 99) <= self.cfg.converse_range and (p.get("present_for") or 0.0) >= 1.0]

    def scene_now(self) -> str:
        """One line for the model: who is here as it answers, and what changed since the last turn."""
        near = self._near()
        if not near:
            return ""
        facing = sum(1 for p in near if p.get("facing"))
        text = "Around you now: %d %s near, %d facing you." % (len(near), "person" if len(near) == 1 else "people", facing)
        if self.near_before is not None and len(near) > self.near_before:
            text += " Someone has joined since the last turn."
        elif self.near_before is not None and len(near) < self.near_before:
            text += " Someone has left since the last turn."
        return text

    def _see_others(self, now: float) -> None:
        people = [p for p in self._people() if (p.get("distance") or 99) <= self.cfg.others_dist and (p.get("present_for") or 0.0) >= 0.5]
        if len(people) >= 2:
            self.others_seen = now
        if people or self.snapshot.get("spot_occupied"):
            self.near_seen = now
        elif now - self.near_seen >= self.cfg.join_empty_s:
            self.joined_at = float("-inf")

    def others(self, now: float) -> bool:
        """More than one person is (or was, a moment ago) near enough to talk to each other here."""
        return now - self.others_seen <= self.cfg.others_memory_s

    def may_join(self, now: float) -> bool:
        """Several people talk to each other, and it has not helped this group uninvited yet."""
        return (self.cfg.join_every_s > 0 and self.state is State.CONVERSE and self.others(now) and not self.wrap_sent
                and not self.walking and now - self.joined_at >= self.cfg.join_every_s)

    @property
    def _point(self) -> bool:
        return self.cfg.invite == "nobody"

    def _at_point(self) -> List[Dict[str, Any]]:
        """Information point: people standing in front of the robot and facing it, nearest first."""
        if not self._point:
            return []
        there = [p for p in self._people() if (p.get("distance") or 99) <= self.cfg.point_dist and p.get("facing")
                 and (p.get("present_for") or 0.0) >= 1.0 and (p.get("speed") or 0.0) < 0.5]
        return sorted(there, key=lambda p: p.get("distance") or 99)

    def _someone_here(self, now: float) -> bool:
        if self.snapshot.get("spot_occupied"):
            return not self.walking
        return self._point and not self.walking and now - self.here_seen <= self.cfg.point_hold_s

    def _coin_due(self, now: float) -> bool:
        cfg = self.cfg
        if (self.wrap_sent or self.thinking or self.talk_since is not None or self.speaking(now) or self.bot_goodbye
                or now - self.in_range_seen >= 1.0 or self.spoke_up >= cfg.coin_max_speak):
            return False
        return now - max(self.last_user, self.speech_until, self.entered_at, self.moment_at) >= cfg.coin_every_s

    def _coin(self, now: float) -> List[Action]:
        """Speak or wait, by chance; the log holds what was known and the chance, before acting."""
        speak = self.flip() < self.cfg.coin_p
        self.moment_at, self.moments = now, self.moments + 1
        near = self._near()
        data = {"what": "quiet", "n": self.moments, "arm": "speak" if speak else "wait", "p_speak": self.cfg.coin_p,
                "quiet_s": round(now - max(self.last_user, self.speech_until, self.entered_at), 2),
                "visit_s": round(now - self.visit_started, 1), "turns": self.turns, "spoke_up": self.spoke_up,
                "near": len(near), "facing": sum(1 for p in near if p.get("facing")),
                "target_facing": bool(self.target.get("facing")), "distance": self.target.get("distance")}
        if not speak:
            return [Moment(data)]
        self.spoke_up += 1
        return [Moment(data), SendText(prompts.nudge_instruction(self.cfg.invite))]

    def _led_mode(self, mode: str) -> List[Action]:
        if mode == self._led:
            return []
        self._led = mode
        return [LedMode(mode)]

    def _enter(self, state: State, now: float, reason: str = "", **kw) -> List[Action]:
        log.info("state %s -> %s%s", self.state.value, state.value, " (%s)" % reason if reason else "")
        self.transitions.append((self.state.value, state.value, reason))
        self.state, self.entered_at = state, now
        a: List[Action] = []
        if state is State.IDLE:
            self.target_id, self.target, self.thinking, self.manual = None, {}, False, False
            self.spot_listen = self._someone_here(now) if self._point else bool(self.snapshot.get("spot_occupied"))
            a += [Stream(mic=self.spot_listen, video=False), EnableTriggers(True)] + self._led_mode(self._idle_light(now))
        elif state is State.NOTICED:
            self.opener_ready = self.bid_played = self.tried_twice = False
            self.speech_until, self.turn_done, self.thinking = 0.0, False, False
            cfg = self.cfg
            note = prompts.scene_note(kw.get("distance"), self.group_size, cfg.invite)
            # mic off until the invitation is out: IDLE may have it on for the talk spot, and the
            # warm session would otherwise answer whatever bystanders say (2 Dec: "Thank you!" at 3.1 m)
            if self.spot_listen:
                self.spot_listen = False
                a.append(Stream(mic=False, video=False))
            a += [EnableTriggers(False)] + self._led_mode("noticed")
            a += [OpenSession(kw["jpeg"], note), PrepareOpener(kw["jpeg"], prompts.opener_instruction(self.group_size, cfg.invite, cfg.roam))]
        elif state is State.BID:
            self.last_bid = now
            self.bid_audio_seen = False
            if self.target_id is not None:
                self.invited[self.target_id] = now
            a += self._led_mode("speaking")
            if kw.get("again"):
                self.tried_twice = self.bid_played = True
                self.speech_until = now
                a += [Stream(mic=False, video=False), PlayClip("just_talk")]  # mic off: it would hear itself
                return a
            self.bid_dist = self.target.get("distance")
            if self.opener_ready:
                self.bid_played = True
                a.append(PlayOpener())
        elif state is State.OPEN:
            a += [Stream(mic=True, video=True)] + self._led_mode("listening")
        elif state is State.CONVERSE:
            self.visit_started = self.last_user = self.in_range_seen = now
            self.moment_at, self.moments, self.turns, self.spoke_up = 0.0, 0, 0, 0
            self.talk_since, self.cut_in_done, self.wrap_sent, self.bot_goodbye = None, False, False, False
            self.filler_done = self.filler_last_turn = self.nudged = False
            self.near_before, self.aside, self.joined = None, False, False
            a += [EnableTriggers(False), Stream(mic=True, video=True)] + self._led_mode("listening")
            if kw.get("clip"):
                a.append(PlayClip(kw["clip"]))
            if "begin" in kw:
                a.append(Begin(kw["begin"]))
        elif state is State.CLOSE:
            self.end_reason = reason
            self.said_bye = kw.get("spoken", True) or self.bot_goodbye
            if not kw.get("spoken", True):
                return a + self._enter(State.COOLDOWN, now, reason)
            self.turn_done = False
            a += [Stream(mic=False, video=False), SendText(prompts.close_instruction(self.cfg.invite))] + self._led_mode("speaking")
        elif state is State.COOLDOWN:
            self.session_ended_at = now
            if self._point:  # they know it by now: no hello again
                self.invited.update({p["id"]: now for p in self._at_point() + self._near() if p.get("id") is not None})
            self.speech_until = now  # StopAudio cuts whatever was still playing
            a += [Stream(mic=False, video=False), StopAudio()]
            if kw.get("clip"):
                a.append(PlayClip(kw["clip"]))  # after StopAudio, or it would be cut off at once
            a += [CloseSession()] + self._led_mode("idle")
        return a

    def _deaf(self, now: float) -> bool:
        """Just after a goodbye at the information point: their "bye, thanks!" is not a new question."""
        return self.said_bye and now - self.session_ended_at < self.cfg.deaf_after_bye_s

    def _idle_light(self, now: float) -> str:
        """At an information point green says "just ask", before anybody has said a word. Never green while deaf."""
        return "listening" if self._point and self.spot_listen and not self._deaf(now) else "idle"

    def _time_is_up(self, now: float, limit: float) -> bool:
        """Past the limit, and not in the middle of a question or its answer (unless that goes on and on)."""
        visit = now - self.visit_started
        busy = self.talk_since is not None or self.thinking or self.speaking(now)
        return visit >= limit and (not busy or visit >= limit + self.cfg.late_close_s)

    def _drop(self, now: float, reason: str, release: bool) -> List[Action]:
        """Leave the ladder before a conversation started."""
        a: List[Action] = []
        if release and self.target_id is not None:
            a.append(Release(self.target_id))
        a += [StopAudio(), CloseSession()]
        return a + self._enter(State.IDLE, now, reason)

    def _bid_ready(self, now: float) -> bool:
        cfg, t = self.cfg, self.target
        dist = t.get("distance")
        if self.manual:  # the operator picked them: no facing, crowd or range rule beyond "near enough"
            return dist is not None and dist <= cfg.manual_max_dist and now - self.last_bid >= cfg.manual_cooldown_s
        return (
            dist is not None
            and cfg.bid_min_dist <= dist <= cfg.bid_max_dist
            and (t.get("facing_for") or 0.0) >= cfg.bid_facing_s
            and not (cfg.crowd_pauses and self.snapshot.get("crowd"))
            and now - self.last_bid >= cfg.global_cooldown_s
        )

    def _walked_up(self) -> bool:
        """The noticed person came straight to the robot without stopping in the invitation range."""
        cfg, t = self.cfg, self.target
        dist = t.get("distance")
        if not cfg.walk_up or self.manual or dist is None or dist >= cfg.bid_min_dist:
            return False
        if self.spot_since is not None and self.spot_since <= self.session_ended_at:
            return False  # the visitor we just said goodbye to, perhaps under a new track id
        return (t.get("facing_for") or 0.0) >= cfg.bid_facing_s

    def _someone_else_ready(self, now: float) -> bool:
        """The target isn't looking at the robot, but an uninvited person in range is."""
        cfg = self.cfg
        if self.manual or (self.target.get("facing_for") or 0.0) >= cfg.bid_facing_s:
            return False
        mine = self.target.get("group")
        for p in self._people():
            if p.get("id") == self.target_id or (mine is not None and p.get("group") == mine):
                continue
            if now - self.invited.get(p.get("id"), -1e9) < cfg.invited_memory_s:
                continue
            if cfg.invite == "green" and not p.get("green"):
                continue
            if (p.get("distance") or 99) <= cfg.bid_max_dist and (p.get("facing_for") or 0.0) >= cfg.bid_facing_s:
                return True
        return False

    def _try_again(self, now: float) -> bool:
        """No answer, but they are still standing near: worth one more line."""
        cfg, t = self.cfg, self.target
        dist = t.get("distance")
        if not cfg.second_try or self.tried_twice or self.manual or dist is None:
            return False
        leaving = (t.get("speed") or 0.0) >= cfg.second_try_speed or (self.bid_dist is not None and dist > self.bid_dist + 0.5)
        return now - self.target_seen <= 1.0 and dist <= cfg.second_try_dist and not leaving

    def _queued(self, now: float) -> bool:
        cfg = self.cfg
        mine = {self.target_id, self.target.get("group")}
        for p in self._people():
            if p.get("id") in mine or (p.get("group") is not None and p.get("group") in mine):
                continue
            if (p.get("distance") or 99) <= cfg.queue_range and (p.get("present_for") or 0) >= cfg.queue_s:
                return True
        return False

    def _visitor_in_range(self, match: Optional[Dict[str, Any]]) -> bool:
        """The visitor (or their group, or anyone on the talk spot) is still there."""
        if self.snapshot.get("spot_occupied"):
            return True
        group = self.target.get("group")
        for p in self._people():
            mine = p is match or (group is not None and p.get("group") == group)
            if mine and (p.get("distance") or 99) <= self.cfg.converse_range:
                return True
        return False

    # --- inputs --------------------------------------------------------------
    def start(self, now: float) -> List[Action]:
        """(Re)connected to the robot: always restart from idle."""
        a: List[Action] = []
        if self.state in SESSION_STATES:
            a += [StopAudio(), CloseSession()]
        self._led = ""
        return a + self._enter(State.IDLE, now, "start")

    def on_notice(self, event: Dict[str, Any], jpeg: bytes, now: float) -> List[Action]:
        tid = int(event["track_id"])
        manual = bool(event.get("manual"))
        if self.state is not State.IDLE or (self.walking and not manual):
            return [Release(tid)]  # busy: let the robot notice them again later
        if self._point and not manual:
            return []
        if not manual and now - self.invited.get(tid, -1e9) < self.cfg.invited_memory_s:
            return []
        self.manual = manual
        self.target_id, self.target_box, self.target_seen = tid, tuple(event.get("bbox") or (0, 0, 0, 0)), now
        self.group_size = int(event.get("group_size") or 1)
        self.target = {"id": tid, "distance": event.get("distance"), "facing_for": 0.0}
        return self._enter(State.NOTICED, now, "noticed at %.1f m" % (event.get("distance") or 0), jpeg=jpeg, distance=event.get("distance"))

    def on_tracks(self, snapshot: Dict[str, Any], now: float) -> List[Action]:
        if snapshot.get("walking") and snapshot.get("spot_occupied"):
            snapshot = dict(snapshot, spot_occupied=False)  # the floor moves under the camera while walking
        occupied_now = bool(snapshot.get("spot_occupied"))
        spot = snapshot.get("spot") or {}
        source = "depth" if spot.get("source") == "depth" and not spot.get("stale") else "webcam"
        if not occupied_now:
            self.spot_since = None
        elif source != self._spot_source and self.spot_since is None:
            self.spot_since = -1e9  # a source switch is not someone stepping on: treat as long occupied
        elif not self.snapshot.get("spot_occupied") or self.spot_since is None:
            self.spot_since = now
        self._spot_source = source
        self.snapshot = snapshot
        walking = bool(snapshot.get("walking"))
        if walking and not self.walking:
            self.walking_since = now
            log.info("robot is walking: no new invitations")
        elif self.walking and not walking:
            log.info("robot is standing again")
        self.walking = walking
        self._see_others(now)
        if self._at_point():
            self.here_seen = now
        a: List[Action] = []
        if "end" in (snapshot.get("remote") or ()):
            if self.state in (State.NOTICED, State.BID, State.OPEN):
                return self._drop(now, "ended from the remote", release=False)
            if self.state is State.CONVERSE:
                return self._enter(State.CLOSE, now, "ended from the remote")
        if walking and not self.manual and self.state in (State.NOTICED, State.BID, State.OPEN):
            return self._drop(now, "robot walking", release=self.state is State.NOTICED)
        if self.state is State.IDLE:
            occupied = self._someone_here(now)
            if occupied != self.spot_listen:  # listen for talk-spot speech only when someone is there
                self.spot_listen = occupied
                a.append(Stream(mic=occupied, video=False))
            return a + (self._led_mode(self._idle_light(now)) if self._point else [])
        if self.target_id is None:
            if self._visitor_in_range(None):  # a talk-spot chat nobody on the webcam is matched to
                self.in_range_seen = now
            return a
        people = self._people()
        match = next((p for p in people if p.get("id") == self.target_id), None)
        if match is None and self.target_box is not None:
            best = max(people, key=lambda p: iou(tuple(p["bbox"]), self.target_box), default=None)
            if best is not None and iou(tuple(best["bbox"]), self.target_box) >= self.cfg.reacquire_iou:
                log.info("target track %d is now %d", self.target_id, best["id"])
                self.target_id, match = int(best["id"]), best
        if match is not None:
            self.target, self.target_box, self.target_seen = match, tuple(match["bbox"]), now
            if match.get("group_size"):
                self.group_size = max(self.group_size, int(match["group_size"]))
        if self._visitor_in_range(match):
            self.in_range_seen = now
        return a

    def on_spot_speech(self, now: float) -> List[Action]:
        """Someone on the talk spot started speaking (any clothing)."""
        if self.state is not State.IDLE or not self._someone_here(now):
            return []
        if self._point:  # the same person may well have another question
            if self._deaf(now):
                return []
        elif self.spot_since is not None and self.spot_since <= self.session_ended_at:
            return []  # the visitor we just said goodbye to is still standing there
        spot = [p for p in self._people() if p.get("at_spot")] or self._at_point()
        if not spot:  # depth sees someone the webcam's estimate doesn't put on the spot
            spot = [p for p in self._people() if (p.get("distance") or 99) <= self.cfg.converse_range]
        target = min(spot, key=lambda p: p.get("distance") or 99, default=None)
        if target is not None:
            self.target_id, self.target_box, self.target = int(target["id"]), tuple(target["bbox"]), target
        self.target_seen = now
        note = prompts.SPOT_NOTE_GROUP if self.others(now) else prompts.SPOT_NOTE
        return [OpenSession(None, note)] + self._enter(State.CONVERSE, now, "talk-spot speech")

    def _hello(self, now: float) -> List[Action]:
        """Information point: someone stands there facing the robot and has not said a word."""
        for p in self._at_point():
            if (p.get("facing_for") or 0.0) < self.cfg.point_facing_s or now - self.invited.get(p.get("id"), -1e9) < self.cfg.invited_memory_s:
                continue
            if self.spot_since is not None and self.spot_since <= self.session_ended_at:
                continue  # the visitor from just now, perhaps under a new track id
            self.target_id, self.target_box, self.target, self.target_seen = int(p["id"]), tuple(p["bbox"]), p, now
            self.invited.update({q["id"]: now for q in self._at_point()})
            return [OpenSession(None, prompts.POINT_NOTE, replay=False)] + self._enter(State.CONVERSE, now, "standing at the point", clip="ask_me")
        return []

    def on_opener_ready(self, now: float) -> List[Action]:
        self.opener_ready = True
        if self.state is State.BID and not self.bid_played:
            self.bid_played = True
            return [PlayOpener()]
        return []

    def on_bot_audio(self, seconds: float, now: float, filler: bool = False) -> List[Action]:
        self.speech_until = max(self.speech_until, now) + seconds
        if not filler and not self.joined:
            self.aside = False
        if self.state is State.BID:
            self.bid_audio_seen = True
        if self.thinking and not filler:  # after a filler the real reply is still on its way
            self.thinking = False
            return self._led_mode("speaking")
        return []

    def on_user_activity(self, now: float) -> List[Action]:
        """The visitor is speaking (speech start/stop, and every second while a turn stays open)."""
        if self.state is State.CONVERSE and self.talk_since is None:
            self.talk_since = now
        a = self._heard(now)
        if self.state is State.CONVERSE and self.thinking:  # they went on while the robot was thinking
            self.thinking = False
            a += self._led_mode("listening")
        return a

    def on_aside(self, now: float) -> List[Action]:
        """They were talking to each other: say nothing, and leave their pause alone."""
        self.last_user = now
        self.aside = self.nudged = True
        return []

    def on_join(self, now: float) -> List[Action]:
        """It helps with something it overheard: one line, and then it is their conversation again."""
        self.last_user = self.joined_at = now
        self.joined = self.aside = self.nudged = True
        return []

    def _heard(self, now: float) -> List[Action]:
        self.last_user = now
        if self.state is State.OPEN:
            return self._enter(State.CONVERSE, now, "they replied")
        return []

    def on_user_text(self, text: str, now: float) -> List[Action]:
        a = self._heard(now)  # a transcript arrives after the turn: not new speech
        if self.state is State.CONVERSE and is_goodbye(text or ""):
            a += self._enter(State.CLOSE, now, "goodbye")
        return a

    def on_user_turn_end(self, now: float) -> List[Action]:
        self.last_user = now
        self.talk_since, self.cut_in_done = None, False
        if self.state is State.CONVERSE:
            self.turn_ended_at, self.joined = now, False
            self.nudged, self.near_before = False, len(self._near())
            self.spoke_up, self.turns = 0, self.turns + 1
            self.filler_last_turn, self.filler_done = self.filler_done, False
            self.thinking = True
            return self._led_mode("thinking")
        return []

    def on_turn_complete(self, now: float, said: str = "") -> List[Action]:
        """The model finished its turn; ``said`` is what the robot said in it."""
        self.turn_done = True
        if self.thinking and not said:  # nothing said (noise ignored): back to listening
            self.thinking = False
            return self._led_mode("listening") if self.state is State.CONVERSE else []
        if (
            self.state is State.CONVERSE
            and now - self.visit_started >= self.cfg.bye_min_visit_s
            and is_goodbye((said or "")[-80:])
        ):
            self.bot_goodbye = True  # closes once it has finished speaking
        return []

    def on_interrupted(self, now: float) -> List[Action]:
        self.speech_until = now
        return [StopAudio()]

    def on_playback(self, state: str, now: float) -> List[Action]:
        playing = state == "playing"
        if self.robot_playing and not playing:
            self.speech_until = max(self.speech_until, now)
        self.robot_playing = playing
        if not playing and self.state is State.CONVERSE and not self.thinking:
            return self._led_mode("listening")
        return []

    def on_session_error(self, now: float) -> List[Action]:
        if self.state in (State.NOTICED, State.BID, State.OPEN):
            return self._drop(now, "session error", release=self.state is State.NOTICED)
        if self.state in (State.CONVERSE, State.CLOSE):
            return self._enter(State.COOLDOWN, now, "session error", clip="brain_offline")
        return []

    def tick(self, now: float) -> List[Action]:
        cfg, state = self.cfg, self.state
        if state is State.IDLE:
            return self._hello(now) if self._point and not self.walking else []
        in_state = now - self.entered_at
        lost = now - self.target_seen >= cfg.lost_s
        if state is State.NOTICED:
            if lost:
                return self._drop(now, "target left", release=True)
            if self._bid_ready(now):
                return self._enter(State.BID, now, "in range and facing")
            if self._walked_up():
                if self.target_id is not None:
                    self.invited[self.target_id] = now
                return self._enter(State.CONVERSE, now, "walked straight up", clip="hello", begin=prompts.WALKED_UP_INSTRUCTION)
            if in_state >= cfg.switch_after_s and self._someone_else_ready(now):
                return self._drop(now, "someone else is looking", release=True)
            if in_state >= cfg.notice_timeout_s:
                return self._drop(now, "never came closer", release=True)
        elif state is State.BID:
            if not self.bid_played and in_state >= cfg.opener_wait_s:
                self.bid_played = True
                return [PlayClip("hey_green" if cfg.invite == "green" else "hey_there")]
            # a live (non pre-generated) invitation takes a moment to start: wait for its audio
            done = self.bid_audio_seen and in_state > 0.3 and not self.speaking(now)
            never_started = not self.bid_audio_seen and in_state >= 6.0
            if self.bid_played and (done or never_started or in_state >= 15.0):
                return self._enter(State.OPEN, now, "invitation played")
        elif state is State.OPEN:
            # the spot filling up around the invitation is the visitor accepting it (the head
            # D435i can't tell who it is; the webcam's own at_spot estimate can)
            stepped_on = self.spot_since is not None and self.spot_since >= self.last_bid - cfg.spot_accept_margin_s
            if self.target.get("at_spot") or stepped_on:
                return self._enter(State.CONVERSE, now, "stepped onto the spot", begin=prompts.BEGIN_INSTRUCTION)
            facing_for = self.target.get("facing_for") or 0.0
            if not lost and in_state >= cfg.open_facing_s and facing_for >= in_state:
                return self._enter(State.CONVERSE, now, "kept facing", begin=prompts.BEGIN_INSTRUCTION)
            if now - max(self.entered_at, self.speech_until) >= cfg.open_timeout_s:
                if self._try_again(now):
                    return self._enter(State.BID, now, "second try", again=True)
                return self._drop(now, "no response (target lost)" if lost else "no response", release=False)
        elif state is State.CONVERSE:
            visit = now - self.visit_started
            aloud = not self.aside and not self._point  # no goodbye into their own conversation
            if now - self.in_range_seen >= cfg.spot_empty_s:
                return self._enter(State.CLOSE, now, "nobody there", spoken=False)
            if self.bot_goodbye and not self.speaking(now):
                return self._enter(State.CLOSE, now, "robot said goodbye", spoken=False)
            if self.walking and not self.manual and now - self.walking_since >= cfg.walk_close_s:
                return self._enter(State.CLOSE, now, "robot walked on", spoken=aloud)
            if self._time_is_up(now, cfg.max_visit_s):
                return self._enter(State.CLOSE, now, "4 min cap", spoken=aloud)
            if not self._point and self._time_is_up(now, cfg.queue_after_s) and self._queued(now):
                return self._enter(State.CLOSE, now, "someone is waiting", spoken=aloud)
            if (cfg.filler_after_s and self.thinking and not self.filler_done and not self.filler_last_turn
                    and not self.others(now)  # it may turn out that they were talking to each other
                    and not self.speaking(now) and now - self.turn_ended_at >= cfg.filler_after_s):
                self.filler_done = True
                return [PlayClip("thinking", remember=False)]
            if cfg.coin and self._coin_due(now):
                return self._coin(now)
            if (cfg.nudge_after_s and not cfg.coin and not self.nudged and not self.wrap_sent and not self.thinking and self.talk_since is None
                    and not self.speaking(now) and now - self.in_range_seen < 1.0
                    and now - max(self.last_user, self.speech_until, self.entered_at) >= cfg.nudge_after_s):
                self.nudged = True
                return [SendText(prompts.nudge_instruction(cfg.invite))]
            if cfg.silence_s and not self.speaking(now) and not self.thinking:
                if now - max(self.last_user, self.speech_until, self.entered_at) >= cfg.silence_s:
                    return self._enter(State.CLOSE, now, "long silence", spoken=aloud)
            if (cfg.cut_in_s and self.talk_since is not None and not self.cut_in_done
                    and now - self.talk_since >= cfg.cut_in_s and not self.speaking(now)):
                self.cut_in_done = True
                log.info("visitor has talked for %.0f s without a break: cutting in", now - self.talk_since)
                return [CutIn(prompts.GROUP_CUT_IN if self.others(now) else prompts.CUT_IN_INSTRUCTION)]
            if cfg.wrap_after_s and not self.wrap_sent and visit >= cfg.wrap_after_s:
                self.wrap_sent = True
                return [AddNote(prompts.WRAP_UP_NOTE)]
        elif state is State.CLOSE:
            if (self.turn_done and not self.speaking(now) and in_state > 0.5) or in_state >= cfg.close_timeout_s:
                return self._enter(State.COOLDOWN, now, self.end_reason)
        elif state is State.COOLDOWN:
            # let an apology clip finish before the next visitor can be invited
            pause = cfg.point_cooldown_s if self._point and not self.said_bye else cfg.cooldown_s
            if in_state >= pause and (not self.speaking(now) or in_state >= cfg.close_timeout_s):
                return self._enter(State.IDLE, now, "ready")
        return []
