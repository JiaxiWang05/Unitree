"""Walk detection from leg joint speeds (read only, for --roam)."""

import math

import struct

import pytest

from greeter.robot.motion import KEY_BITS, RemoteButtons, WalkDetector, chords_from_env, decode_remote, parse_chord


def run(det, t0, t1, speed, dt=0.02):
    t, states = t0, []
    while t <= t1 + 1e-9:
        wobble = speed * math.sin(2 * math.pi * 1.8 * t)  # gait at ~1.8 Hz
        states.append(det.feed([wobble] * 12, t))
        t += dt
    return states


def test_standing_balance_is_not_walking():
    det = WalkDetector()
    assert not any(run(det, 0.0, 5.0, 0.15))


def test_walking_starts_quickly_and_stops_after_a_quiet_pause():
    det = WalkDetector()
    states = run(det, 0.0, 2.0, 3.0)
    assert states[-1] and states.index(True) < 30  # within 0.6 s
    assert run(det, 2.02, 3.0, 0.05)[-1]  # still "walking" during a short stop
    assert not run(det, 3.02, 5.0, 0.05)[-1]  # quiet for 1.5 s: standing


def test_a_brief_sway_does_not_stop_walking_early():
    det = WalkDetector()
    run(det, 0.0, 2.0, 3.0)
    run(det, 2.02, 3.0, 0.05)
    assert run(det, 3.02, 3.4, 3.0)[-1]  # moving again before 1.5 s of quiet
    assert run(det, 3.42, 4.6, 0.05)[-1]


def test_a_pushed_stick_counts_as_walking_at_once_and_holds_it():
    det = WalkDetector()
    assert det.feed([0.0] * 12, 0.0, stick=0.6)
    for i in range(1, 150):  # legs still for 3 s while the stick stays pushed
        assert det.feed([0.0] * 12, i * 0.02, stick=0.6)
    assert not run(det, 3.0, 5.0, 0.05)[-1]  # stick released, legs quiet: stops after the usual pause


def remote_bytes(keys=(), lx=0.0, ly=0.0, rx=0.0, ry=0.0):
    data = bytearray(40)
    bits = sum(1 << KEY_BITS.index(k) for k in keys)
    struct.pack_into("<H", data, 2, bits)
    struct.pack_into("<3f", data, 4, lx, rx, ry)
    struct.pack_into("<f", data, 20, ly)
    return list(data)


def test_decode_remote_keys_and_sticks():
    keys, stick = decode_remote(remote_bytes(("select", "up"), ly=-0.7, rx=0.2))
    assert keys == {"select", "up"} and abs(stick - 0.7) < 1e-6
    assert decode_remote([]) == (frozenset(), 0.0)
    assert decode_remote(remote_bytes()) == (frozenset(), 0.0)


def test_buttons_fire_once_per_press_of_the_whole_chord():
    b = RemoteButtons(chords_from_env({}))
    assert b.feed(frozenset({"up"}), 0.0) == []  # UP alone is not a greeter chord
    assert b.feed(frozenset({"up", "select"}), 0.1) == ["invite"]
    assert b.feed(frozenset({"up", "select"}), 0.2) == []  # held: no repeat
    assert b.feed(frozenset(), 0.3) == []
    assert b.feed(frozenset({"up", "select"}), 0.4) == []  # bounce within 0.5 s
    b.feed(frozenset(), 0.5)
    assert b.feed(frozenset({"select", "down"}), 1.0) == ["end"]
    b.feed(frozenset(), 1.1)
    assert b.feed(frozenset({"select", "left"}), 1.2) == ["pause"]


def test_unitree_chords_are_not_greeter_actions():
    b = RemoteButtons(chords_from_env({}))
    for chord in ({"l2", "b"}, {"l1", "l2"}, {"l2", "r2"}, {"start"}, {"l1", "a"}):
        assert b.feed(frozenset(chord), 0.0) == []
        b.feed(frozenset(), 0.1)


def test_chords_can_be_changed_and_bad_ones_are_refused():
    chords = chords_from_env({"GREETER_REMOTE_INVITE": "R1+X"})
    assert chords["invite"] == {"r1", "x"} and chords["end"] == {"select", "down"}
    with pytest.raises(ValueError):
        parse_chord("select+jump")
