"""The webcam was moved (chest or head): the laptop's script looks through it once, whatever is started first. Linux only, see test_session.py."""

import shutil

from tests.test_session import REPO, lab, pytestmark, run, settings  # noqa: F401  (lab is a fixture)

STAND = ("Press Enter, then stand", "")


def installed(lab):  # noqa: F811
    with open(lab / "robot/.config/g1-greeter/greeter.env", "a") as f:
        f.write("GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600\n")
    shutil.copytree(REPO / "greeter", lab / "robot/g1-greeter/greeter", ignore=shutil.ignore_patterns("__pycache__"))


def test_a_move_is_not_forgotten_when_the_cameras_are_opened_first(lab):  # noqa: F811
    installed(lab)
    screen, code = run(lab, ["--cameras", "--head"], [])
    assert code == 0 and "webcam: on the head, moved from the chest" in screen and "GREETER_VIEW_CHECKED=0" in settings(lab)
    assert (lab / "laptop/.config/g1-menu/webcam").read_text() == "head\n"  # the menu offers it as "last time"
    screen, code = run(lab, ["--again", "--head"], [STAND, ("Start the information point now", "n")])
    assert code == 0 and "view from the head: good" in screen and "GREETER_VIEW_CHECKED=1" in settings(lab)
    screen, code = run(lab, ["--again", "--head"], [("Start the information point now", "n")])
    assert code == 0 and "Press Enter, then stand" not in screen


def test_nobody_in_front_of_it_leaves_the_look_open(lab):  # noqa: F811
    installed(lab)
    program = lab / "robot/g1-greeter/.venv/bin/python"
    program.write_text(program.read_text().replace('print("  %d.0 s  30 fps  2 people', 'continue; print("  %d.0 s  30 fps  2 people'))
    screen, code = run(lab, ["--again", "--head"], [STAND, ("Measure it again now", "n"), ("Start the information point now", "n")])
    assert code == 0 and "1.5 m seen as nobody: not good" in screen and "GREETER_VIEW_CHECKED=0" in settings(lab)


def test_the_long_session_looks_through_a_moved_webcam_before_the_trials(lab):  # noqa: F811
    installed(lab)
    (lab / "views.txt").write_text("tilt-up good")
    screen, code = run(lab, ["--head"], [
        ("Did you hear", "y"), ("Loudness at 1 m", ""), STAND, ("tilt the webcam UP", "y"), ("Run it now (about 3 minutes)", "n"), ("Run the live test now", "n"),
        ("Run the trials now", "n"), ("Talk to it now", "n"), ("Record a demo now", "n"),
        ("Start the information point now", "n")])
    assert code == 0, screen[-3000:]
    assert screen.index("view from the head: good") < screen.index("7. Walking version") < screen.index("9. Detection trials")
    assert "n = leave it as it is and go on" in screen and "GREETER_VIEW_CHECKED=1" in settings(lab)
