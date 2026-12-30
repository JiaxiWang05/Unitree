"""The live page: the reasons it shows are the state machine's own, and both cameras reach the browser."""
import json
import socket
import time
import urllib.request

import numpy as np
import pytest

from greeter.dialogue.explain import WHY, explain, why
from greeter.dialogue.machine import Dialogue, DialogueConfig, State
from tests.test_dialogue import NOTICE, p, snap


def _ready(step):
    test = any if step["any"] else all
    return test(c["ok"] for c in step["checks"])


def _step(d, now, name):
    return next((s for s in explain(d, now)["steps"] if s["then"].startswith(name)), None)


@pytest.mark.parametrize("person", [p(), p(distance=3.0), p(distance=0.8), p(facing_for=0.3), p(distance=2.2, facing_for=0.8)])
def test_the_invitation_shown_as_ready_is_the_one_that_happens(person):
    d = Dialogue(DialogueConfig(walk_up=False))
    d.start(0.0)
    d.on_notice(NOTICE, b"jpeg", 10.0)
    d.on_tracks(snap(person), 10.1)
    shown = _ready(_step(d, 10.1, "Invite"))
    d.tick(10.1)
    assert shown == (d.state is State.BID)


@pytest.mark.parametrize("person", [p(distance=1.0), p(distance=1.0, facing_for=1.0), p(distance=2.4), p(distance=1.0, present_for=0.5)])
def test_the_hello_at_the_point_matches(person):
    d = Dialogue(DialogueConfig(invite="nobody"))
    d.start(0.0)
    d.on_tracks(snap(person), 20.0)
    shown = _ready(_step(d, 20.0, "Say one short hello"))
    d.tick(20.0)
    assert shown == (d.state is State.CONVERSE)


def _chat():
    d = Dialogue(DialogueConfig())
    d.start(0.0)
    d.on_notice(NOTICE, b"jpeg", 1.0)
    d._enter(State.OPEN, 2.0, "invitation played")
    d.on_user_activity(3.0)
    assert d.state is State.CONVERSE
    return d


def test_a_chat_ends_exactly_when_the_page_says_so():
    d, now = _chat(), 3.0
    d.on_user_turn_end(3.5)
    d.on_turn_complete(3.6)
    while d.state is State.CONVERSE and now < 60:
        now += 0.1
        d.on_tracks(snap(), now)  # nobody in view any more
        shown = _ready(_step(d, now, "End the chat"))
        d.tick(now)
        assert shown == (d.state is not State.CONVERSE)
    assert d.state is not State.CONVERSE


def test_every_state_can_be_explained_and_sent():
    d = Dialogue(DialogueConfig())
    d.start(0.0)
    d.on_notice(NOTICE, b"jpeg", 10.0)
    seen = {d.state}
    assert explain(d, 10.0)["steps"]
    for i in range(1200):
        now = 10.0 + i * 0.1
        d.on_tracks(snap(p()) if i < 300 else snap(), now)
        d.tick(now)
        if d.state is State.BID and i % 20 == 0:
            d.on_bot_audio(0.1, now)
        data = explain(d, now)
        json.dumps(data)
        assert data["steps"] and data["now"]
        seen.add(d.state)
    assert {State.NOTICED, State.BID, State.CONVERSE, State.COOLDOWN, State.IDLE} <= seen


def test_every_reason_in_the_machine_has_words():
    import inspect
    import re

    from greeter.dialogue import machine

    text = inspect.getsource(machine)
    reasons = set(re.findall(r'_enter\(State\.\w+, now, "([^"%]+)"[,)]', text)) | set(re.findall(r'_drop\(now, "([^"]+)"', text))
    assert len(reasons) > 15 and not {r for r in reasons if r not in WHY}
    assert why("noticed at 2.4 m") == "Somebody came near (2.4 m)"
    assert why("something new") == "something new"


def test_explaining_changes_nothing():
    import copy

    d = _chat()
    d.on_tracks(snap(p(), p(tid=4)), 3.2)
    before = copy.deepcopy({k: v for k, v in vars(d).items() if k != "flip"})
    explain(d, 4.0)
    assert before == {k: v for k, v in vars(d).items() if k != "flip"}


def _live():
    from greeter.robot.liveview import LiveView

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return LiveView(port), "http://127.0.0.1:%d" % port


def test_page_mind_and_head_camera_reach_the_browser():
    from greeter.robot.depth_source import SyntheticDepth
    from greeter.robot.depth_spot import DepthSpotDetector
    from greeter.robot.depthview import draw_depth, project

    live, url = _live()
    try:
        page = urllib.request.urlopen(url + "/", timeout=5).read().decode()
        assert "/mind" in page and "/depth" in page and "/color" in page
        assert page.isascii() or not any("\u3000" <= c <= "\uffef" for c in page)  # English only
        assert "http://" not in page and "https://" not in page  # nothing from the internet
        assert not live.mind_wanted(time.monotonic())  # nobody watches: nothing is explained
        live.log("visitor", "Hello <b>there</b>")
        mind = urllib.request.urlopen(url + "/mind", timeout=5)
        first = json.loads(mind.readline()[len(b"data: "):])
        assert first["log"][0]["data"] == "Hello <b>there</b>" and first["ages"]["depth"] is None
        assert live.mind_wanted(time.monotonic())
        live.mind({"state": "idle"}, time.monotonic())
        messages = [json.loads(line[6:]) for line in (mind.readline() for _ in range(6)) if line.startswith(b"data")]
        assert messages[-1]["mind"] == {"state": "idle"} and not messages[-1]["log"]  # each line once
        mind.close()

        cam = SyntheticDepth(noise=False)
        det = DepthSpotDetector(cam.intrinsics)
        depth = cam.render(10.0)  # somebody stands on the spot
        det.update(depth, 0.0)
        img = draw_depth(depth, det)
        assert img.shape == (240, 424, 3)
        green = (img == (80, 255, 80)).all(axis=2)
        assert green.sum() > 500
        assert not (draw_depth(cam.render(23.0), det) == (80, 255, 80)).all(axis=2).any()  # empty spot
        u, v = project(det, 1.0, 0.0)
        assert 0 < u < 424 and 0 < v < 240
        live.depth.show(img, time.monotonic())
        stream = urllib.request.urlopen(url + "/depth", timeout=5)
        assert b"image/jpeg" in stream.read(120)
        stream.close()
    finally:
        live.close()


def test_state_changes_reach_the_page_and_the_recorder():
    from greeter.robot.demo import CaptionTee

    class Inner:
        got = []

        def trace(self, kind, data):
            self.got.append(kind)

        def event(self, kind, data=None):
            self.got.append(kind)

    live, _ = _live()
    try:
        tee = CaptionTee(Inner(), live)
        tee.trace("tracks", {})
        tee.trace("state", {"from": "bid", "to": "open", "reason": "invitation played"})
        tee.event("thought", "they want fees")
        assert Inner.got == ["tracks", "state", "thought"]
        assert [e["kind"] for e in live._log] == ["state", "thought"]
        assert live._log[0]["data"]["why"].startswith("The invitation")
    finally:
        live.close()


def test_colour_is_dropped_when_the_head_camera_cannot_give_both():
    from greeter.robot.depth_source import RealSenseDepth
    from tests.test_depth_spot import _FakeRS

    class RS(_FakeRS):
        class stream:  # noqa: N801
            depth, color = "depth", "color"

        class format:  # noqa: N801
            z16, bgr8 = "z16", "bgr8"

        def config(self):
            class Cfg:
                streams = []

                def enable_stream(self, *a):
                    self.streams = self.streams + [a[0]]

            return Cfg()

        def pipeline(self):
            pipe = super().pipeline()
            start = pipe.start

            def refuse_colour(cfg):
                if "color" in cfg.streams:
                    raise RuntimeError("Couldn't resolve requests")
                return start(cfg)

            pipe.start = refuse_colour
            return pipe

    reader = RealSenseDepth(rs_module=RS(), color=True)
    reader.start()
    try:
        time.sleep(0.2)
        assert reader.latest()[0] > 0 and reader.intrinsics.width == 848
    finally:
        reader.stop()


def test_cameras_only_shows_pictures_and_never_talks(monkeypatch):
    import asyncio

    from greeter import cli
    from tests.test_e2e import FakeCamera, FakeDetector, green_scene
    from greeter.robot.core import RobotCore

    live, url = _live()
    used = []

    def build(args, io):
        used.append(io)
        core = RobotCore(io, FakeCamera(green_scene()), FakeDetector(), mock=True, live=live)
        return core

    monkeypatch.setattr(cli, "build_core", build)

    async def main():
        task = asyncio.ensure_future(cli.run_cameras(cli.parse_args(["--cameras-only"])))
        loop = asyncio.get_running_loop()
        jpeg = await loop.run_in_executor(None, lambda: urllib.request.urlopen(url + "/snapshot.jpg", timeout=5).read())
        await asyncio.sleep(0.5)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return jpeg

    assert asyncio.run(main())[:2] == b"\xff\xd8"
    assert live._mind["now"] == "Cameras only" and live._mind["people"][0]["distance"]
    assert used[0].playing_until() <= time.monotonic()


def test_visit_video_keeps_the_untouched_picture_only_during_visits(tmp_path):
    import cv2

    from greeter.robot.rawvideo import VisitVideo
    from tests.test_e2e import FakeDetector, green_scene

    video = VisitVideo(tmp_path / "recordings", min_free_gb=0.0)
    frame, who = green_scene(), FakeDetector().detect(None)
    video.frame(frame, who, False, 0.0)  # nobody is being talked to: nothing is saved
    for i in range(12):
        video.frame(frame, who, True, 1.0 + i * 0.1)
        time.sleep(0.02)
    assert not list((tmp_path / "recordings").glob("**/*.avi"))  # not before the piece is complete
    video.frame(frame, who, False, 3.0)
    time.sleep(0.3)
    video.close()
    files = list((tmp_path / "recordings").glob("*/video/*.avi"))
    assert len(files) == 1 and video.dropped == 0
    rows = [json.loads(line) for line in files[0].with_suffix(".jsonl").read_text().splitlines()]
    cap, n = cv2.VideoCapture(str(files[0])), 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        n += 1
        assert abs(img.astype(int) - frame.astype(int)).mean() < 3.0  # no boxes, no text
    assert n == len(rows) >= 11 and len(rows[0]["people"][0]["xy"]) == 17
    assert abs(rows[0]["wall"] - time.time()) < 30
