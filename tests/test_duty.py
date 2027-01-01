"""The Open Day: one light for a person who does not know the program, here and on a phone; and the signals of the robot behind it."""

import asyncio
import http.client
import importlib.util
import json
import sys
import time
import urllib.request

import pytest

from tests.test_panel import lab, linux, page  # noqa: F401  (fixtures)
from tests.test_session import REPO, settings


@pytest.fixture(scope="module")
def duty():
    spec = importlib.util.spec_from_file_location("duty_light", str(REPO / "panel/duty.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


JOB = dict(code=None, open=True, stopping=None, asked=None, since=600)
WELL = dict(state="idle", visits=3, failures=0, offline=False, again=False, battery=80, up_s=600, ages=dict(camera=0.1, mic=0.1))


def test_the_light_says_what_is_wrong_and_what_to_do(duty):
    def l(robot=True, age=1, job=None, internet=True, **health):
        return duty.light(robot, dict(JOB, **(job or {})), dict(WELL, **health), age, internet)

    assert l()["colour"] == "green" and "waiting" in l()["todo"] and "talking" in l(state="converse")["todo"]
    for colour, words, got in (
        ("red", "does not answer", l(robot=False)),
        ("red", "program does not answer", l(age=20)),
        ("amber", "starting", l(age=20, job=dict(since=5))),
        ("red", "sees nothing", l(ages=dict(camera=11, mic=0))),
        ("red", "hears nothing", l(ages=dict(camera=0, mic=11))),
        ("red", "sees nothing", l(ages=dict(mic=0))),  # never gave a picture
        ("green", "well", l(ages={}, up_s=5)),  # has only just started
        ("red", "almost empty: 9%", l(battery=9)),
        ("amber", "low: 20%", l(battery=20)),
        ("green", "well", l(battery=None)),  # not known is not empty
        ("green", "well", l(battery=0)),
        ("amber", "last answer", l(failures=1)),
        ("red", "cannot really answer", l(offline=True, failures=3)),
        ("amber", "last answer", l(offline=True, again=True)),
        ("amber", "needs an answer", l(job=dict(asked=dict(id="1")))),
        ("amber", "getting ready", l(job=dict(open=False))),
        ("red", "stopped by itself", l(job=dict(code=3))),
        ("off", "Stopped", l(job=dict(code=0, stopping=1))),
        ("off", "stopping", l(job=dict(stopping=1))),
    ):
        assert got["colour"] == colour and words in got["title"], got
        assert got["todo"] or colour == "green"
    assert "no internet" in l(failures=1, internet=False)["todo"]
    assert duty.light(True, None, None, 0)["colour"] == "off"


def test_the_phone_needs_the_code_and_can_only_look(duty):
    phone = duty.Phone(lambda: dict(colour="green", title="All is well", todo=""), "127.0.0.1", 0)
    try:
        def ask(method, path, body=None, **headers):
            c = http.client.HTTPConnection("127.0.0.1", phone.server.server_port, timeout=5)
            c.request(method, path, body, headers)
            r = c.getresponse()
            return r.status, r.read().decode(), r.getheader("Set-Cookie")

        assert ask("GET", "/")[0] == 200 and phone.code not in ask("GET", "/")[1]
        assert ask("GET", "/light")[0] == 403 and ask("GET", "/light", Cookie="g1=x")[0] == 403
        wrong = "%06d" % ((int(phone.code) + 1) % 10 ** 6)
        assert ask("POST", "/code", wrong)[0] == 403
        status, _, cookie = ask("POST", "/code", phone.code)
        assert status == 200 and "HttpOnly" in cookie
        cookie = cookie.split(";")[0]
        assert json.loads(ask("GET", "/light", Cookie=cookie)[1])["colour"] == "green"
        for path in ("/do", "/news", "/text?name=mistakes", "/light"):  # nothing of the control page is here
            assert ask("POST", path, '{"do":"stop"}', Cookie=cookie)[0] == 403
            assert path == "/light" or ask("GET", path, Cookie=cookie)[0] == 404
        assert ask("POST", "/code", "1" * 500)[0] == 403
        old = phone.code
        for _ in range(10):
            phone.enter("no")
        assert phone.code != old and ask("GET", "/light", Cookie=cookie)[0] == 200  # a phone that is in stays in
    finally:
        phone.close()


def test_the_robot_says_how_it_is():
    from greeter.backends.openrouter import OpenRouterBackend
    from greeter.dialogue.app import GreeterApp
    from tests.test_live_view import _live

    live, url = _live()
    try:
        ask = lambda: json.loads(urllib.request.urlopen(url + "/health", timeout=5).read())
        assert ask()["ages"] == {} and ask()["battery"] is None
        now = [100.0]
        app = GreeterApp(None, [("openrouter:x", None), ("clips", None)], clock=lambda: now[0], live=live)
        live.beat("camera")
        live.status({"battery_soc": 64})
        OpenRouterBackend.consecutive_failures = 0
        h = ask()
        assert h["battery"] == 64 and h["ages"]["camera"] < 2 and "mic" not in h["ages"]
        assert h["state"] == "idle" and h["visits"] == 0 and h["failures"] == 0 and h["offline"] is False and h["reply_ago"] is None
        live.status({"battery": "stale"})
        app._provider_down({"why": "no network", "retry_s": 30.0})
        assert ask()["offline"] is True and ask()["again"] is False and ask()["battery"] is None
        now[0] += 31
        assert ask()["again"] is True
        live.facts = lambda: 1 / 0
        assert "ages" in ask()  # a fault in the page never stops the robot
    finally:
        live.close()


def test_camera_and_microphone_of_a_running_robot_beat():
    from greeter.robot.core import RobotCore
    from greeter.robot.mock_io import MockRobotIO
    from tests.test_e2e import FakeCamera, FakeDetector, green_scene
    from tests.test_live_view import _live

    live, _ = _live()
    core = RobotCore(MockRobotIO(mic=False, speaker=False), FakeCamera(green_scene()), FakeDetector(), mock=True, live=live)

    async def main():
        task = asyncio.ensure_future(core.run())
        await asyncio.sleep(0.7)
        core._on_mic_threadsafe(b"\0" * 640)  # also while nobody listens to it
        ages = live.health()["ages"]
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return ages

    ages = asyncio.run(main())
    assert ages["camera"] < 0.6 and ages["mic"] < 0.6


@linux
def test_an_open_day_by_clicks(lab, page):  # noqa: F811
    """One button: the best voice and no video, whatever the switches say. Then a light, then a crash."""
    page.do(do="set", key="video", value=True)
    page.until(lambda v: v["robot"] and v["settings"]["video"])
    assert page.do(do="start", what="openday") is None
    page.until(lambda v: v["duty"]["colour"] == "amber")
    page.answer("Did you hear", "Yes")
    page.answer("stand 1.5 m", "Continue")
    page.until(lambda v: "POINT IS OPEN" in page.lines and v["duty"]["colour"] == "green")
    assert "GREETER_OPENROUTER_TTS" not in settings(lab) and "GREETER_RECORD_VIDEO=0" in settings(lab)
    page.do(do="stop")
    v = page.until(lambda v: v["job"]["code"] is not None)
    assert v["job"]["code"] == 0 and v["duty"]["title"] == "Stopped" and any(n[0].startswith("recordings: copied") for n in v["job"]["notes"])
    page.do(do="home")
    page.until(lambda v: v["job"] is None and v["duty"] is None and not v["first"])
    page.do(do="start", what="openday", trial=True)
    page.until(lambda v: v["job"]["trial"]["n"] == 2)  # the green light ticks itself
    assert page.do(do="trial", value="skip") == "This test has no such button." and page.do(do="trial", value="no") is None
    page.do(do="stop")
    v = page.until(lambda v: v["job"]["code"] is not None and v["tried"])
    assert [r[1] for r in v["tried"]["rows"]] == ["ok", "no", "open", "open", "open", "open", "open"] and not v["tried"]["ready"]
    page.do(do="home")
    (lab / "crash").write_text("camera lost")
    page.do(do="start", what="openday")
    page.until(lambda v: v["job"]["code"] is not None and v["duty"]["colour"] == "red")


def test_a_camera_whose_cable_was_out_comes_back(monkeypatch):
    from greeter.robot import camera

    plugged, opened = [True], []

    class Cap:
        def __init__(self):
            self.alive = True
            opened.append(self)

        def read(self):
            time.sleep(0.005)
            self.alive = self.alive and plugged[0]  # once out, this handle never gives a picture again
            return self.alive, "picture" if self.alive else None

        def release(self):
            self.alive = False

    def open_(self):
        if not plugged[0]:
            raise RuntimeError("cannot open camera")
        return Cap()

    monkeypatch.setattr(camera.Camera, "_open", open_)
    monkeypatch.setattr(camera, "REOPEN_S", 0.1)
    monkeypatch.setattr(camera.log, "info", lambda *a: None)
    cam = camera.Camera("/dev/v4l/by-id/usb-046d_Brio-video-index0")
    cam._cap = open_(cam)
    cam._thread = camera.threading.Thread(target=cam._run, daemon=True)
    cam._thread.start()

    def moves():
        a = cam.latest()[0]
        time.sleep(0.6)
        return cam.latest()[0] > a

    try:
        assert moves()
        plugged[0] = False
        time.sleep(0.5)
        assert not moves() and len(opened) == 1
        plugged[0] = True
        time.sleep(0.5)
        assert moves() and len(opened) == 2
    finally:
        cam.stop()


def test_a_microphone_whose_cable_was_out_comes_back(monkeypatch):
    import types

    from greeter.robot import io_base

    plugged, streams, listed = [True], [], []

    class Stream:
        latency = 0

        def __init__(self, callback=None, **k):
            if not plugged[0]:
                raise OSError("no such device")
            self.callback, self.closed = callback, False
            streams.append(self)

        def start(self):
            pass

        stop = start

        def close(self):
            self.closed = True

    sd = types.SimpleNamespace(RawInputStream=Stream, query_devices=lambda *a: dict(default_samplerate=16000), _terminate=lambda: None, _initialize=lambda: listed.append(1))
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(io_base, "MIC_DEAD_S", 0.5)
    got = []
    mic = io_base.SoundDeviceAudio("BRIO", None, use_input=True, use_output=False)
    mic.start(got.append)
    try:
        streams[0].callback(b"\0" * 320, 160, None, None)
        assert len(got) == 1
        plugged[0] = False
        time.sleep(2.5)
        assert streams[0].closed and len(streams) == 1 and listed
        plugged[0] = True
        end = time.monotonic() + 5
        while len(streams) < 2 and time.monotonic() < end:
            time.sleep(0.05)
        streams[1].callback(b"\0" * 320, 160, None, None)
        assert len(got) == 2
    finally:
        mic.close()


def test_no_green_head_light_while_it_cannot_serve():
    from greeter.dialogue.app import LED_COLOURS, GreeterApp
    from tests.test_live_view import _live

    live, _ = _live()
    try:
        now = [100.0]
        app = GreeterApp(None, [("openrouter:x", None), ("clips", None)], clock=lambda: now[0], live=live)
        app._led_mode = "listening"
        assert app._shown_mode() == "listening"  # nothing has been heard of camera and mic yet: no reason to doubt
        for what in ("camera", "mic"):
            live.beat(what)
            assert app._shown_mode() == "listening"
            live._beats[what] -= 11
            assert app._shown_mode() == "paused"
            app._led_mode = "speaking"
            assert app._shown_mode() == "speaking"  # what it is saying it may finish
            app._led_mode = "listening"
            live.beat(what)
        app._provider_down({"why": "no network", "retry_s": 30.0})
        assert app._shown_mode() == "paused"
        now[0] += 31
        assert app._shown_mode() == "listening"  # the next visitor is a new try
        assert max(LED_COLOURS["paused"]) < 38 and len(set(LED_COLOURS["paused"])) == 1  # dimmer than the breathing white ever gets
    finally:
        live.close()


def test_the_trial_ticks_what_it_sees(tmp_path):
    spec = importlib.util.spec_from_file_location("trial_steps", str(REPO / "panel/trial.py"))
    trial = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trial)
    green, red, amber = (dict(colour=c, title=t) for c, t in (("green", "All is well"), ("red", "It sees nothing"), ("amber", "Battery low: 20%")))
    t = trial.Trial()
    look = lambda light, phone=False, later=4: (setattr(t, "since", t.since - later), t.look(light, phone))[1]
    assert not look(green, later=0) and not look(amber) and look(green)
    assert not look(green) and t.answer("skip") and t.answer("ok") is None  # only a person knows whether it answered
    assert not look(green) and not look(dict(colour="red", title="Battery almost empty: 9%")) and look(red)
    assert not look(red) and look(green)
    assert not look(green) and look(green, phone=True)
    assert t.answer("no") is None and t.view()["n"] == 7 and t.answer("ok") and not look(green)
    t.end(True)
    s = t.summary()
    assert t.test() is None and not s["ready"] and [r[1] for r in s["rows"]] == ["ok", "ok", "ok", "ok", "ok", "no", "ok"] and s["rows"][5][2]
    (tmp_path / "a").write_text(json.dumps(s))
    assert trial.load(tmp_path / "a") == s and trial.load(tmp_path / "b") is None
    u = trial.Trial()
    u.put("ok")
    u.end(False)  # it broke down in the second test
    assert [r[1] for r in u.summary()["rows"]] == ["ok", "no"] + ["open"] * 5
    assert set(trial.HELP) == {x["name"] for x in trial.TESTS}
