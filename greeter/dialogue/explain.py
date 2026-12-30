"""Why the robot does what it does, in words and numbers: the mind page of the live view.

``explain`` only reads the state machine. Every line is a condition that ``machine.py`` (or, for the
first look at a passer-by, ``vision.Scene``) really tests, with the value it has now and the value it
needs, so the page shows the rules at work and not a story told afterwards.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from greeter.dialogue.machine import Dialogue, State

NOW: Dict[State, str] = {
    State.IDLE: "Watching",
    State.NOTICED: "Noticed somebody",
    State.BID: "Inviting",
    State.OPEN: "Waiting for an answer",
    State.CONVERSE: "In a conversation",
    State.CLOSE: "Saying goodbye",
    State.COOLDOWN: "Short pause",
}
# the reasons machine.py gives for its state changes
WHY: Dict[str, str] = {
    "start": "The program has just started",
    "ready": "The pause is over, ready for the next visitor",
    "in range and facing": "They are near enough and look at the robot",
    "walked straight up": "They came straight up to the robot",
    "invitation played": "The invitation has been said, now it listens",
    "stepped onto the spot": "They stepped onto the talk spot",
    "kept facing": "They kept looking at the robot",
    "they replied": "They answered the invitation",
    "talk-spot speech": "Somebody in front of it started to speak",
    "standing at the point": "Somebody stands in front of it and says nothing",
    "second try": "No answer, but they are still here: one more try",
    "goodbye": "The visitor said goodbye",
    "robot said goodbye": "The robot said goodbye",
    "nobody there": "Nobody is standing here any more",
    "long silence": "Nobody has said anything for a long time",
    "4 min cap": "The visit has reached its time limit",
    "someone is waiting": "Somebody else has been waiting",
    "robot walked on": "The robot was walked away",
    "robot walking": "The robot is being walked",
    "ended from the remote": "Ended with the remote control",
    "session error": "The connection to the language model failed",
    "target left": "They walked away",
    "never came closer": "They never came closer",
    "someone else is looking": "Another person is looking at the robot",
    "no response": "They did not answer: leave them alone",
    "no response (target lost)": "They did not answer and left",
}


def why(reason: str) -> str:
    if reason.startswith("noticed at"):
        return "Somebody came near (%s)" % reason[len("noticed at "):]
    return WHY.get(reason, reason)


def _check(text: str, ok: bool, value: str, need: str, part: Optional[float] = None) -> Dict[str, Any]:
    """One condition. ``part`` (0 to 1) fills a bar for things that build up over time."""
    return {"text": text, "ok": bool(ok), "value": value, "need": need,
            "part": None if part is None else round(max(0.0, min(1.0, part)), 2)}


def _yes(flag: Any) -> str:
    return "yes" if flag else "no"


def _timer(text: str, seconds: float, limit: float) -> Dict[str, Any]:
    seconds = max(0.0, seconds)
    return _check(text, seconds >= limit, "%.1f s" % seconds, "≥ %.1f s" % limit, seconds / limit if limit else 1.0)


def _distance(text: str, dist: Optional[float], most: float, least: float = 0.0) -> Dict[str, Any]:
    need = "%.1f-%.1f m" % (least, most) if least else "≤ %.1f m" % most
    return _check(text, dist is not None and least <= dist <= most, "?" if dist is None else "%.1f m" % dist, need)


def _step(then: str, checks: List[Dict[str, Any]], any_of: bool = False) -> Dict[str, Any]:
    return {"then": then, "any": any_of, "checks": checks}


def _idle(d: Dialogue, now: float, scene) -> List[Dict[str, Any]]:
    cfg, steps = d.cfg, []
    steps.append(_step("Start a chat", [
        _check("Somebody stands in front of it", d._someone_here(now), _yes(d._someone_here(now)), "yes"),
        _check("and starts to speak", False, "listening" if d.spot_listen else "mic off", "speech"),
    ]))
    people = sorted(d._people(), key=lambda p: p.get("distance") or 99)[:3]
    for p in people:
        name = "person #%s" % p.get("id")
        if d._point:
            said = now - d.invited.get(p.get("id"), -1e9) < cfg.invited_memory_s
            steps.append(_step("Say one short hello to " + name, [
                _distance("near", p.get("distance"), cfg.point_dist),
                _timer("has looked at the robot", p.get("facing_for") or 0.0, cfg.point_facing_s),
                _timer("has been in view", p.get("present_for") or 0.0, 1.0),
                _check("stands still", (p.get("speed") or 0.0) < 0.5, "%.1f m/s" % (p.get("speed") or 0.0), "< 0.5 m/s"),
                _check("not greeted yet", not said, _yes(not said), "yes"),
            ]))
        elif scene is not None:
            sc = scene.cfg
            seen = scene.was_noticed(p.get("id")) or now - d.invited.get(p.get("id"), -1e9) < cfg.invited_memory_s
            checks = [
                _distance("near", p.get("distance"), sc.notice_max_dist),
                _check("not just walking past", (p.get("speed") or 0.0) < sc.notice_max_speed,
                       "%.1f m/s" % (p.get("speed") or 0.0), "< %.1f m/s" % sc.notice_max_speed),
                _timer("has been in view", p.get("present_for") or 0.0, sc.notice_min_present_s),
                _check("not invited before", not seen, _yes(not seen), "yes"),
            ]
            if d.snapshot.get("crowd"):
                checks.append(_timer("looks at the robot (it is crowded)", p.get("facing_for") or 0.0, sc.crowd_facing_s))
            if sc.invite == "green":
                checks.append(_check("wears green", bool(p.get("green")), _yes(p.get("green")), "yes"))
            steps.append(_step("Prepare to invite " + name, checks))
    return steps


def _noticed(d: Dialogue, now: float) -> List[Dict[str, Any]]:
    cfg, t = d.cfg, d.target
    dist, facing = t.get("distance"), t.get("facing_for") or 0.0
    if d.manual:
        invite = [_distance("near enough (chosen with the remote)", dist, cfg.manual_max_dist),
                  _timer("since the last invitation", min(now - d.last_bid, 999.0), cfg.manual_cooldown_s)]
    else:
        invite = [_distance("at a good distance", dist, cfg.bid_max_dist, cfg.bid_min_dist),
                  _timer("looks at the robot", facing, cfg.bid_facing_s),
                  _timer("since the last invitation", min(now - d.last_bid, 999.0), cfg.global_cooldown_s)]
        if cfg.crowd_pauses:
            invite.append(_check("no crowd", not d.snapshot.get("crowd"), _yes(not d.snapshot.get("crowd")), "yes"))
    return [
        _step("Invite them", invite),
        _step("Let them go", [
            _timer("out of sight", now - d.target_seen, cfg.lost_s),
            _timer("never came closer", now - d.entered_at, cfg.notice_timeout_s)], any_of=True),
    ]


def _open(d: Dialogue, now: float) -> List[Dict[str, Any]]:
    cfg = d.cfg
    in_state, facing = now - d.entered_at, d.target.get("facing_for") or 0.0
    stepped = bool(d.target.get("at_spot")) or (d.spot_since is not None and d.spot_since >= d.last_bid - cfg.spot_accept_margin_s)
    return [
        _step("Start a chat", [
            _check("they answer", False, "listening", "speech"),
            _check("they step onto the talk spot", stepped, _yes(stepped), "yes"),
            _timer("they keep looking at the robot", min(in_state, facing), cfg.open_facing_s)], any_of=True),
        _step("One more try, or leave them alone", [
            _timer("no answer", now - max(d.entered_at, d.speech_until), cfg.open_timeout_s)]),
    ]


def _converse(d: Dialogue, now: float) -> List[Dict[str, Any]]:
    cfg, steps = d.cfg, []
    quiet = 0.0 if d.speaking(now) or d.thinking or d.talk_since is not None else now - max(d.last_user, d.speech_until, d.entered_at)
    if d.talk_since is not None:
        steps.append(_step("Answer them", [
            _check("they have finished speaking", False, "speaking %.1f s" % (now - d.talk_since), "a pause")]))
        if cfg.cut_in_s and not d.cut_in_done:
            steps.append(_step("Cut in politely", [_timer("they talk without a break", now - d.talk_since, cfg.cut_in_s)]))
    elif d.thinking:
        steps.append(_step("Speak", [
            _check("the language model has an answer", False, "waiting %.1f s" % (now - d.turn_ended_at), "an answer")]))
        if cfg.filler_after_s and not d.filler_done and not d.filler_last_turn:
            steps.append(_step("Say \"let me think\"", [_timer("the answer takes long", now - d.turn_ended_at, cfg.filler_after_s)]))
    elif not d.speaking(now):
        steps.append(_step("Answer them", [_check("they say something", False, "listening", "speech")]))
        if d.aside:
            steps.append(_step("Stay quiet", [_check("they are talking to each other", True, "yes", "yes")]))
            if d.cfg.join_every_s:
                steps.append(_step("Help once with something it overheard", [
                    _check("several people are here", d.others(now), _yes(d.others(now)), "yes"),
                    _check("has not helped this group yet", d.may_join(now), _yes(d.may_join(now)), "yes"),
                    _check("nobody answers, and it knows the answer", False, "the language model decides", "yes")]))
        elif cfg.nudge_after_s and not cfg.coin and not d.nudged and not d.wrap_sent:
            steps.append(_step("Say one relaxed remark", [
                _timer("nobody speaks", quiet, cfg.nudge_after_s),
                _check("they are still here", now - d.in_range_seen < 1.0, _yes(now - d.in_range_seen < 1.0), "yes")]))
        elif cfg.coin and not d.wrap_sent and d.spoke_up < cfg.coin_max_speak:
            steps.append(_step("Throw a coin: speak or wait", [
                _timer("nobody speaks", now - max(d.last_user, d.speech_until, d.entered_at, d.moment_at), cfg.coin_every_s)]))
    end = [_timer("nobody is standing here", now - d.in_range_seen, cfg.spot_empty_s)]
    if cfg.silence_s:
        end.append(_timer("long silence", quiet, cfg.silence_s))
    end.append(_timer("length of the visit", now - d.visit_started, cfg.max_visit_s))
    steps.append(_step("End the chat", end, any_of=True))
    return steps


def _doing(d: Dialogue, now: float) -> str:
    if d.speaking(now):
        return "speaking"
    if d.state is State.CONVERSE:
        if d.talk_since is not None:
            return "listening: they are speaking"
        if d.thinking:
            return "thinking about its answer"
        if d.aside:
            return "keeping quiet: they talk to each other"
        return "listening"
    return ""


def explain(d: Dialogue, now: float, scene=None) -> Dict[str, Any]:
    """What the robot is doing, why, and what would make it do something else. Read only."""
    state = d.state
    if state is State.IDLE:
        steps = _idle(d, now, scene)
    elif state is State.NOTICED:
        steps = _noticed(d, now)
    elif state is State.OPEN:
        steps = _open(d, now)
    elif state is State.CONVERSE:
        steps = _converse(d, now)
    elif state is State.BID:
        steps = [_step("Listen", [_check("the invitation has been said", False, "speaking" if d.speaking(now) else "getting ready", "finished")])]
    elif state is State.CLOSE:
        steps = [_step("Pause", [_check("the goodbye has been said", d.turn_done and not d.speaking(now), _yes(d.turn_done and not d.speaking(now)), "yes")])]
    else:
        pause = d.cfg.point_cooldown_s if d._point and not d.said_bye else d.cfg.cooldown_s
        steps = [_step("Watch again", [_timer("pause", now - d.entered_at, pause)])]
    reason = d.transitions[-1][2] if d.transitions else ""
    people = [{k: p.get(k) for k in ("id", "distance", "facing", "facing_for", "speed", "present_for", "at_spot", "group_size")}
              for p in sorted(d._people(), key=lambda p: p.get("distance") or 99)[:6]]
    return {
        "state": state.value, "now": NOW[state], "doing": _doing(d, now), "why": why(reason), "for_s": round(now - d.entered_at, 1),
        "steps": steps, "people": people, "target": d.target_id, "point": d._point, "walking": d.walking,
        "speaking": bool(d.speaking(now)), "visitor": bool(state is State.CONVERSE and d.talk_since is not None),
        "thinking": bool(state is State.CONVERSE and d.thinking), "aside": bool(d.aside), "scene": d.scene_now(),
    }
