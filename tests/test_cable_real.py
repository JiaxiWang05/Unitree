"""The robot's cable with the real NetworkManager of Ubuntu: made cables (veth) and a robot that only has an address. It changes the network
of the machine, so it runs only where G1_REAL_NETWORK is set: .github/workflows/ubuntu.yml. Without it, see "cable" in test_session.py."""

import importlib.util
import os
import shutil
import subprocess
import time

import pytest

from tests.test_session import CABLE, REPO, program, run

pytestmark = pytest.mark.skipif(not os.environ.get("G1_REAL_NETWORK"), reason="changes the network of this machine")


def sh(command, check=True):
    r = subprocess.run(["bash", "-c", command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
    assert not check or r.returncode == 0, "%s\n%s" % (command, r.stdout)
    return r.stdout.strip()


def g1_is_for():
    return sh("sudo nmcli -g connection.interface-name con show g1", check=False)


def answers(limit):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if subprocess.run(["ping", "-c", "1", "-W", "1", "192.168.123.164"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return True
        time.sleep(1)
    return False


def robot_at(port, other):
    """The robot's cable goes from one port of the laptop to another one."""
    sh("sudo ip -n robot addr flush dev end%s; sudo ip -n robot link set end%s down" % (other, other))
    sh("sudo ip -n robot addr add 192.168.123.164/24 dev end%s; sudo ip -n robot link set end%s up" % (port, port))


def at_the_desktop(laptop, monkeypatch):
    """There Ubuntu lets its administrator change the network without a password. This machine has no desktop, so sudo has to do it."""
    program(laptop / "bin/nmcli", "#!/bin/bash\nexec sudo /usr/bin/nmcli \"$@\"\n")
    monkeypatch.setenv("PATH", "%s:%s" % (laptop / "bin", os.environ["PATH"]))


@pytest.fixture
def laptop(tmp_path, monkeypatch):
    """Three network ports: A and B are free, C leads to the wall and gives internet."""
    sh("sudo ip netns add robot; sudo ip netns add wall")
    for port, place in (("A", "robot"), ("B", "robot"), ("C", "wall")):
        sh("sudo ip link add cable%s type veth peer name end%s && sudo ip link set end%s netns %s && sudo ip link set cable%s up && sudo nmcli dev set cable%s managed yes" % (port, port, port, place, port, port))
        folder = tmp_path / "ports" / ("cable" + port)
        folder.mkdir(parents=True)
        (folder / "device").mkdir()  # a made cable has none
        (folder / "carrier").symlink_to("/sys/class/net/cable%s/carrier" % port)
    sh("sudo ip -n wall addr add 10.9.9.1/24 dev endC; sudo ip -n wall link set endC up; sudo nmcli con add type ethernet con-name wall ifname cableC ipv4.method manual ipv4.addresses 10.9.9.2/24 ipv4.gateway 10.9.9.1 ipv4.route-metric 9000; sudo nmcli con up wall")
    for name in ("scripts", "docs"):
        shutil.copytree(REPO / name, tmp_path / "Unitree" / name, ignore=shutil.ignore_patterns("*.html", "*.stl", "img"))
    monkeypatch.setenv("G1_PORTS", str(tmp_path / "ports"))
    monkeypatch.setenv("HOME", str(tmp_path / "laptop"))
    (tmp_path / "laptop").mkdir()
    yield tmp_path
    print(sh("nmcli dev; nmcli -f NAME,DEVICE,STATE,AUTOCONNECT con; ip -4 -o addr; ip route; sudo journalctl -u NetworkManager --no-pager | tail -40", check=False))
    sh("sudo nmcli con delete g1; sudo nmcli con delete wall; for p in A B C; do sudo ip link del cable$p; done; sudo ip netns del robot; sudo ip netns del wall", check=False)


def test_the_cable_is_found_in_any_port(laptop, monkeypatch):
    spec = importlib.util.spec_from_file_location("panel_server", str(REPO / "panel/server.py"))
    page = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(page)
    assert not page.other_cable()  # only the cable with the internet

    robot_at("B", "A")  # a new laptop: nothing is set up
    time.sleep(2)
    assert page.other_cable() and not answers(2)
    screen, _ = run(laptop, ["--copy"], [(CABLE, "y")])
    assert "robot answers ping" in screen and screen.count(CABLE) == 1, screen
    assert g1_is_for() == "cableB" and not page.other_cable() and "192.168.123.99/24" in sh("ip -4 -o addr show dev cableB")
    assert "default" not in sh("ip route show dev cableB") and "default" in sh("ip route show dev cableC")  # the internet stays where it was
    screen, _ = run(laptop, ["--copy"], [])
    assert "robot answers ping" in screen and CABLE not in screen  # the next day

    sh("sudo ip -n robot link set endB down")  # the cable is pulled out and put in again, nobody clicks
    time.sleep(8)
    assert not answers(1)
    sh("sudo ip -n robot link set endB up")
    assert answers(40), "it does not come back by itself"
    sh("sudo systemctl stop NetworkManager; sudo rm -rf /run/NetworkManager/devices; sudo ip addr flush dev cableB")  # as after a restart of the laptop
    assert not answers(1)
    sh("sudo systemctl start NetworkManager; for p in A B C; do sudo nmcli dev set cable$p managed yes; done")  # Ubuntu leaves made cables alone, real ones not
    assert answers(40), "it does not come back after a restart"

    at_the_desktop(laptop, monkeypatch)
    robot_at("A", "B")  # another port of the same laptop, and back again
    time.sleep(8)
    assert page.other_cable()
    for port, other in (("A", "B"), ("B", "A")):
        robot_at(port, other)
        time.sleep(8)
        begin = time.monotonic()
        screen, _ = run(laptop, ["--copy"], [(CABLE, "y")])
        assert "robot answers ping" in screen and g1_is_for() == "cable" + port and time.monotonic() - begin < 60, screen
        assert sh("nmcli -t -f NAME con").split("\n").count("g1") == 1


def test_a_wrong_yes_is_put_back(laptop, monkeypatch):
    at_the_desktop(laptop, monkeypatch)
    robot_at("B", "A")
    screen, _ = run(laptop, ["--copy"], [(CABLE, "y")])
    assert "robot answers ping" in screen and g1_is_for() == "cableB"
    robot_at("A", "B")
    sh("sudo ip -n robot addr flush dev endA")  # the robot is off, and something else is in the other port
    time.sleep(8)
    screen, _ = run(laptop, ["--copy"], [(CABLE, "y")], limit=280)
    assert "cable: this port is set up for the robot now (cableA)" in screen and "No answer from the robot" in screen and g1_is_for() == "cableB", screen
    robot_at("B", "A")  # switched on: nobody clicks
    assert answers(40), "the usual port does not come back by itself"


def test_no_changes_nothing(laptop):
    robot_at("A", "B")
    time.sleep(2)
    before = sh("nmcli -t -f NAME,UUID con | sort")
    screen, _ = run(laptop, ["--copy"], [(CABLE, "n")], limit=280)
    assert "No answer from the robot" in screen and screen.count(CABLE) == 1, screen
    assert g1_is_for().endswith("no such connection profile.") and sh("nmcli -t -f NAME,UUID con | sort") == before
