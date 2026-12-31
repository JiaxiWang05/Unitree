"""The webcam on the chest or on the head, and the robot's-eye demo recording."""
import math
import time
import wave

import numpy as np
import pytest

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
    assert is_facing(kp, kc, SceneConfig()) is True


def test_chest_mount_back_view_is_not_facing():
    kp, kc = _torso(front=False)
    assert is_facing(kp, kc, SceneConfig()) is False


def test_chest_mount_no_face_and_no_shoulders_is_not_facing():
    """Nothing to judge by: not facing (an unknown would still count towards facing time)."""
    kp, kc = _torso(shoulders=False)
    assert is_facing(kp, kc, SceneConfig()) is False


def test_distance_from_hips_when_shoulders_are_cut_off():
    kp, kc = _torso(shoulders=False)  # hips 120 px apart
    det = Detection(track_id=1, bbox=(200, 0, 440, 470), keypoints=kp, keypoint_conf=kc)
    cfg = SceneConfig(dist_k=350.0)
    assert abs(estimate_distance(det, 480, cfg) - 350.0 * 0.70 / 120.0) < 1e-6


def test_distance_from_the_eyes_when_only_the_face_is_in_view():
    """A child or somebody seated, close to a webcam on the head: the shoulders are below the picture."""
    from greeter.vision import LEFT_EYE, RIGHT_EYE

    kp, kc = np.zeros((17, 2)), np.zeros(17)
    kp[LEFT_EYE], kp[RIGHT_EYE] = (350, 400), (316, 400)  # 34 px = 0.17 of shoulders 200 px wide
    kc[[LEFT_EYE, RIGHT_EYE]] = 0.9
    cfg = SceneConfig(dist_k=200.0)
    assert estimate_distance(Detection(1, (230, 300, 430, 479.5), keypoints=kp, keypoint_conf=kc), 480, cfg) == pytest.approx(1.0)
    assert estimate_distance(Detection(1, (230, 0, 430, 470), keypoints=kp, keypoint_conf=kc), 480, cfg) is None  # not cut off below
    kc[LEFT_EYE] = 0.1
    assert estimate_distance(Detection(1, (230, 300, 430, 479.5), keypoints=kp, keypoint_conf=kc), 480, cfg) is None


def test_chest_mount_head_in_view_but_no_face_is_not_facing():
    kp, kc = _torso(front=True)
    kp[:, 1] += 200  # shoulders well below the top: the head would be visible, so no face = turned away
    assert is_facing(kp, kc, SceneConfig()) is False


def test_each_place_of_the_webcam_keeps_its_own_distance(monkeypatch, tmp_path):
    """Told "chest" or "head" at the start, the program needs nothing else."""
    from greeter import cli
    from greeter.envfile import load_env_file

    for name in ("GREETER_MOUNT", "GREETER_DIST_K", "GREETER_DIST_K_CHEST", "GREETER_DIST_K_HEAD"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    k = lambda *a: cli.scene_config(cli.parse_args(list(a))).dist_k  # noqa: E731
    assert k() == k("--mount", "head") == 160.0
    monkeypatch.setenv("GREETER_DIST_K", "200")  # measured before there were two places: the same lens, so good for both
    assert k() == k("--mount", "head") == 200.0
    env = tmp_path / "greeter.env"
    env.write_text("GREETER_MOUNT=head\nGREETER_DIST_K_HEAD=210\n")
    env.chmod(0o600)
    load_env_file(env)
    assert k() == 210.0 and k("--mount", "chest") == 210.0  # the other place's newer number, not the old general one
    assert k("--dist-k", "190") == 190.0


def test_calibration_is_saved_for_the_place_the_webcam_is_in(monkeypatch):
    from greeter.robot import calibrate

    saved = {}
    monkeypatch.setattr(calibrate, "load_env_file", lambda: [])
    monkeypatch.setattr(calibrate, "PersonDetector", lambda *a, **k: None)
    monkeypatch.setattr(calibrate, "measure_marks", lambda *a: 205.0)
    monkeypatch.setattr(calibrate, "set_value", lambda name, value: saved.update({name: value}))

    class Cam:
        def __init__(self, *a, **k):
            pass

        def start(self):
            return self

        def stop(self):
            pass

    monkeypatch.setattr(calibrate, "Camera", Cam)
    calibrate.main(["--camera", "0", "--mount", "head", "--stand-at", "1", "2", "3"])
    calibrate.main(["--camera", "0", "--mount", "chest", "--stand-at", "1", "2", "3"])
    assert saved == {"GREETER_DIST_K_HEAD": "205", "GREETER_DIST_K_CHEST": "205"}


@pytest.mark.parametrize("lens_m, tilt_deg, eyes_m, advice", [
    (0.98, 20, 1.50, "good"), (0.98, 20, 1.75, "good"),  # the chest bracket as printed
    (1.37, 10, 1.40, "good"), (1.37, 10, 1.50, "good"), (1.37, 10, 1.75, "good"),  # the head arch as drawn
    (1.37, 0, 1.60, "good"),  # stuck level on top of the head
    (0.98, 0, 1.60, "tilt-up"), (1.37, -15, 1.60, "tilt-up"), (1.37, 35, 1.60, "tilt-down"), (0.98, 45, 1.60, "tilt-down")])
def test_view_advice_for_both_places(lens_m, tilt_deg, eyes_m, advice):
    """Somebody at 1.5 m, projected through the Brio's 52 degrees of height."""
    from greeter.vision import LEFT_EYE, RIGHT_EYE, view_advice

    up = math.degrees(math.atan2(eyes_m - lens_m, 1.5)) - tilt_deg
    y = 240.0 * (1.0 - math.tan(math.radians(up)) / math.tan(math.radians(26.1)))
    kp, kc = np.zeros((17, 2)), np.zeros(17)
    kp[LEFT_EYE], kp[RIGHT_EYE] = (330, y), (310, y)
    assert view_advice(kp, kc, 480) == "no-face"
    kc[[LEFT_EYE, RIGHT_EYE]] = 0.9
    assert view_advice(kp, kc, 480) == advice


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
