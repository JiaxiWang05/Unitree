"""Chest bracket (face above the picture) and the robot's-eye demo recording."""
import time
import wave

import numpy as np

from greeter.vision import (
    LEFT_HIP, LEFT_SHOULDER, RIGHT_HIP, RIGHT_SHOULDER, Detection, Person, SceneConfig, Snapshot,
    estimate_distance, is_facing,
)


def _torso(front=True, hips=True, shoulders=True):
    kp = np.zeros((17, 2))
    kc = np.zeros(17)
    lx, rx = (400.0, 240.0) if front else (240.0, 400.0)  # their left shoulder on the image right = front
    if shoulders:
        kp[LEFT_SHOULDER], kp[RIGHT_SHOULDER] = (lx, 40), (rx, 40)
        kc[[LEFT_SHOULDER, RIGHT_SHOULDER]] = 0.9
    if hips:
        kp[LEFT_HIP], kp[RIGHT_HIP] = (lx - 20, 230), (rx + 20, 230)
        kc[[LEFT_HIP, RIGHT_HIP]] = 0.9
    return kp, kc


def test_chest_mount_faces_from_torso_when_face_is_out_of_view():
    kp, kc = _torso(front=True)
    assert is_facing(kp, kc, SceneConfig(mount="chest")) is True
    assert is_facing(kp, kc, SceneConfig(mount="head")) is False  # head mount still needs the face


def test_chest_mount_back_view_is_not_facing():
    kp, kc = _torso(front=False)
    assert is_facing(kp, kc, SceneConfig(mount="chest")) is False


def test_chest_mount_no_face_and_no_shoulders_is_not_facing():
    """Nothing to judge by: not facing (an unknown would still count towards facing time)."""
    kp, kc = _torso(shoulders=False)
    assert is_facing(kp, kc, SceneConfig(mount="chest")) is False


def test_distance_from_hips_when_shoulders_are_cut_off():
    kp, kc = _torso(shoulders=False)  # hips 120 px apart
    det = Detection(track_id=1, bbox=(200, 0, 440, 470), keypoints=kp, keypoint_conf=kc)
    cfg = SceneConfig(dist_k=350.0)
    assert abs(estimate_distance(det, 480, cfg) - 350.0 * 0.70 / 120.0) < 1e-6


def test_chest_mount_head_in_view_but_no_face_is_not_facing():
    kp, kc = _torso(front=True)
    kp[:, 1] += 200  # shoulders well below the top: the head would be visible, so no face = turned away
    assert is_facing(kp, kc, SceneConfig(mount="chest")) is False


def test_demo_records_video_and_aligned_audio(tmp_path, monkeypatch):
    import greeter.robot.demo as demo_mod

    monkeypatch.setattr(demo_mod.shutil, "which", lambda name: None)  # no ffmpeg: only print the command
    rec = demo_mod.DemoRecorder(str(tmp_path / "demo.mp4"), fps=10.0)
    kp, kc = _torso(front=True)
    kc[:] = np.maximum(kc, 0.0)
    det = Detection(track_id=3, bbox=(200, 0, 440, 470), keypoints=kp, keypoint_conf=kc)
    person = Person(track_id=3, bbox=det.bbox, green_ratio=0.0, green=False, distance=1.6, x=0.0, speed=0.0,
                    velocity=(0.0, 0.0), facing=True, facing_for=1.2, present_for=2.0)
    snap = Snapshot(t=0.0, people=[person])
    frame = np.full((480, 640, 3), 90, np.uint8)
    t0 = rec.t0
    for i in range(5):
        rec.frame(frame, [det], snap, "INVITING  (target #3)", t0 + 0.1 * i)
    rec.robot_audio(b"\x10\x00" * 1600)  # 0.1 s
    rec.mic.add(b"\x20\x00" * 1600, now=t0 + 0.2)
    rec.caption("Robot", "Hello! Lovely to meet you.")
    assert rec._current_captions(time.monotonic()) == [("Robot", "Hello! Lovely to meet you.")]
    rec.close()
    assert (tmp_path / "demo.mp4").stat().st_size > 1000 or (tmp_path / "demo.avi").exists()
    with wave.open(str(tmp_path / "demo-mic.wav")) as w:
        assert w.getframerate() == 16000
        data = w.readframes(w.getnframes())
    assert data[: 2 * 3200] == b"\x00\x00" * 3200  # 0.2 s of silence before the visitor spoke
    assert data[2 * 3200: 2 * 3200 + 4] == b"\x20\x00\x20\x00"
    cmd = demo_mod.mux_command(tmp_path / "demo.mp4", tmp_path / "r.wav", tmp_path / "m.wav", tmp_path / "f.mp4")
    assert cmd[0] == "ffmpeg" and "amix=inputs=2" in " ".join(cmd)


def test_annotate_draws_status_bar():
    from greeter.robot.demo import annotate

    frame = np.zeros((480, 640, 3), np.uint8)
    img = annotate(frame, [], Snapshot(t=0.0, people=[]), "LOOKING", 3.0)
    assert img.shape == frame.shape and img[:30].any() and not frame.any()


def test_caption_tee_forwards_lines_and_keeps_recording():
    from greeter.robot.demo import CaptionTee

    class Inner:
        visit = "v"

        def __init__(self):
            self.events = []

        def event(self, kind, data=None):
            self.events.append((kind, data))

    class Demo:
        def __init__(self):
            self.lines = []

        def caption(self, who, text):
            self.lines.append((who, text))

    inner, demo = Inner(), Demo()
    tee = CaptionTee(inner, demo)
    tee.event("robot_clip", "Hey there!")
    tee.event("visitor", "hello robot")
    tee.event("usage", {"usd": 0.01})
    assert demo.lines == [("Robot", "Hey there!"), ("Visitor", "hello robot")]
    assert len(inner.events) == 3 and tee.visit == "v"


def test_annotate_shows_led_and_subtitles():
    from greeter.robot.demo import annotate

    frame = np.zeros((480, 640, 3), np.uint8)
    img = annotate(frame, [], Snapshot(t=0.0, people=[]), "SPEAKING", 1.0, led=(0, 255, 0),
                   captions=[("Robot", "Hello! Lovely to meet you, welcome to the open day at Durham.")])
    assert img[15, 640 - 95].tolist() == [0, 255, 0]  # LED dot, BGR
    assert img[380:450].any()  # subtitle band above the talk-spot line


def test_live_view_serves_page_and_stream():
    import socket
    import urllib.request

    from greeter.robot.liveview import LiveView

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    live = LiveView(port, host="127.0.0.1")
    try:
        assert live.wanted(time.monotonic())  # first frame even before anyone watches
        live.caption("Robot", "Hello! Lovely to meet you.")
        live.frame(np.zeros((480, 640, 3), np.uint8), [], Snapshot(t=0.0, people=[]), "LOOKING", time.monotonic())
        page = urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=5).read()
        assert b'src="/stream"' in page
        jpeg = urllib.request.urlopen("http://127.0.0.1:%d/snapshot.jpg" % port, timeout=5).read()
        assert jpeg[:2] == b"\xff\xd8"
        stream = urllib.request.urlopen("http://127.0.0.1:%d/stream" % port, timeout=5)
        assert b"--greeterframe" in stream.read(200)
        stream.close()
        t = time.monotonic()
        live._join(+1)
        live._last = t
        assert not live.wanted(t + 0.01) and live.wanted(t + 1.0)  # rate limited while someone watches
        live._join(-1)
    finally:
        live.close()
