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
    (lab / "crash").write_text("camera lost")
    page.do(do="start", what="openday")
    page.until(lambda v: v["job"]["code"] is not None and v["duty"]["colour"] == "red")
