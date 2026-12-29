"""The coin at every quiet moment, and the learned waiting time."""

import json
import math
import struct

import pytest

from greeter import coin
from greeter.dialogue.machine import Dialogue, DialogueConfig, Moment, SendText, State
from greeter.waiting import PauseEars, WaitModel


def person(facing_for=9.0):
    return {"id": 3, "bbox": [250, 100, 390, 400], "distance": 1.0, "facing": True, "facing_for": facing_for,
            "at_spot": True, "group": None, "present_for": 9.0, "green": True}


def chat(flips, **cfg):
    d = Dialogue(DialogueConfig(silence_s=0, **cfg))
    d.start(0.0)
    d.on_notice({"track_id": 3, "bbox": [250, 100, 390, 400], "distance": 1.0, "group_size": 1}, b"jpeg", 0.0)
    d.target_id, d.target_seen = 3, 0.0
    d._enter(State.CONVERSE, 0.0)
    flips = iter(flips)
    d.flip = lambda: next(flips)
    return d


def run(d, t0, t1):
    out, t = [], t0
    while t <= t1:
        d.on_tracks({"people": [person()], "crowd": False, "spot_occupied": True}, t)
        out += [(round(t, 1), a) for a in d.tick(t) if isinstance(a, (Moment, SendText))]
        t += 0.1
    return out


def test_no_coin_unless_asked():
    assert not any(isinstance(a, Moment) for _, a in run(chat([0.1] * 9), 0.0, 20.0))


def test_a_coin_every_three_quiet_seconds_and_the_log_comes_first():
    got = run(chat([0.9, 0.1, 0.9], coin=True), 0.0, 9.5)
    kinds = [type(a).__name__ for _, a in got]
    assert kinds == ["Moment", "Moment", "SendText", "Moment"]
    assert [a.data["arm"] for _, a in got if isinstance(a, Moment)] == ["wait", "speak", "wait"]
    first = got[0][1].data
    assert first["p_speak"] == 0.5 and first["n"] == 1 and first["quiet_s"] >= 3.0 and first["near"] == 1


def test_no_more_than_two_remarks_into_one_silence_until_they_talk():
    d = chat([0.1] * 20, coin=True)
    assert sum(isinstance(a, SendText) for _, a in run(d, 0.0, 20.0)) == 2
    d.on_user_activity(20.1)
    d.on_user_turn_end(21.0)
    d.on_turn_complete(21.1, "Nice.")
    d.thinking = False
    assert sum(isinstance(a, SendText) for _, a in run(d, 21.2, 40.0)) == 2


def test_no_coin_while_they_talk_or_the_robot_thinks_or_speaks():
    d = chat([0.1] * 9, coin=True)
    d.on_user_activity(0.5)
    assert run(d, 0.6, 8.0) == []
    d.on_user_turn_end(8.0)
    assert run(d, 8.1, 14.0) == []   # their turn is always answered, never drawn
    d.thinking, d.robot_playing = False, True
    assert run(d, 14.1, 20.0) == []


def test_about_half_are_speak():
    d = Dialogue(DialogueConfig(coin=True))
    arms = [d._coin(float(i))[0].data["arm"] for i in range(2000)]
    assert 0.45 < arms.count("speak") / 2000 < 0.55


# --- waiting time ---------------------------------------------------------------
def sound(seconds, amp=8000):
    n = int(seconds * 16000)
    return struct.pack("<%dh" % n, *(int(amp * math.sin(0.17 * i)) for i in range(n)))


LOUD, QUIET = sound(0.05), sound(0.05, 0)


def feed(ears, *spans):
    """Seconds of silence before each "end"."""
    ends, quiet = [], 0.0
    for loud, seconds in spans:
        for _ in range(int(round(seconds / 0.05))):
            quiet = 0.0 if loud else quiet + 0.05
            if ears.feed(LOUD if loud else QUIET) == "end":
                ends.append(round(quiet, 2))
    return ends


def test_the_small_model_gives_the_same_numbers_as_the_trained_one():
    m = WaitModel()
    assert len(m.examples) >= 5
    for row, seconds in m.examples:
        assert m.wait(row) == pytest.approx(seconds)
    assert 0.2 <= min(m.times) and m.longest <= 1.6
    long_turn = [2.0, 9.0, 3, 0.5, 0.6, 7.5]
    assert m.somebody_starts(long_turn, 0.2) > m.somebody_starts(long_turn, 1.6)   # the longer the silence, the freer the floor


def test_fixed_waits_as_before_and_only_logs():
    log = []
    ears = PauseEars(mode="fixed", tell=lambda k, d: log.append((k, d)))
    assert feed(ears, (1, 2.0), (0, 1.6)) == [0.8]
    assert log[0][0] == "waited" and log[0][1]["used_s"] == 0.8 and log[0][1]["learned_s"] in ears_waits()


def ears_waits():
    return [round(w, 2) for w in WaitModel().times]


def test_learned_uses_the_time_for_this_pause():
    ears = PauseEars(mode="learned")
    end = feed(ears, (1, 2.0), (0, 1.6))
    assert len(end) == 1 and end[0] == pytest.approx(ears.learned_s, abs=0.051)


def test_what_the_model_is_told_about_the_turn():
    ears, seen = PauseEars(mode="learned"), []
    ears._at_pause = lambda: seen.append((round(ears.burst_s, 2), round(ears.turn_s, 2), [round(x, 2) for x in ears.pauses]))
    feed(ears, (1, 1.0), (0, 0.3), (1, 0.5), (0, 0.1), (1, 0.4), (0, 0.25))
    assert seen == [(1.0, 1.0, []), (1.0, 2.3, [0.3])]   # a gap of 0.1 s is part of speaking


def test_coin_draws_once_per_turn_and_logs_it_at_the_pause():
    log, flips = [], iter([0.1, 0.9])
    ears = PauseEars(mode="coin", tell=lambda k, d: log.append((k, d["arm"])), flip=lambda: next(flips))
    feed(ears, (1, 1.0), (0, 0.3), (1, 1.0), (0, 1.7), (1, 1.0), (0, 1.7))
    assert log == [("moment", "learned"), ("waited", "learned"), ("moment", "fixed"), ("waited", "fixed")]


# --- the day's table --------------------------------------------------------------
def test_rows_say_what_followed(tmp_path):
    visit = tmp_path / "101500-track3"
    visit.mkdir()
    ev = [{"kind": "moment", "data": {"what": "quiet", "arm": "wait"}, "wall": 100.0}, {"kind": "visitor", "data": "hi", "wall": 104.0},
          {"kind": "moment", "data": {"what": "quiet", "arm": "speak"}, "wall": 120.0}]
    (visit / "events.jsonl").write_text("\n".join(map(json.dumps, ev)))
    (tmp_path / "trace.jsonl").write_text(json.dumps({"kind": "state", "data": {"from": "converse", "to": "close"}, "wall": 125.0}))
    a, b = coin.rows(tmp_path)
    assert (a["still_10s"], a["talked_10s"], b["still_10s"], b["talked_10s"]) == (1, 1, 0, 0)
    coin.main([str(tmp_path), "--csv", str(tmp_path / "m.csv")])
    assert (tmp_path / "m.csv").read_text().count("\n") == 3
