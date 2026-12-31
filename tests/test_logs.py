"""Recordings from one computer to the other through a repository (here: a folder). No network."""

import importlib.util
import io
import os
import shutil
import subprocess
import urllib.error
import wave
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("logs", str(Path(__file__).resolve().parent.parent / "scripts" / "logs.py"))
logs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(logs)
pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="needs git")


def sound(path, seconds=1):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(bytes(range(256)) * (125 * seconds))
    with wave.open(str(path)) as w:
        return w.readframes(w.getnframes())


@pytest.fixture
def ends(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "hub")], check=True)
    monkeypatch.setattr(logs, "must_be_private", lambda url: None)

    def run(way, who):
        store = tmp_path / who / "store"
        logs.ready(store, str(tmp_path / "hub"))
        return getattr(logs, way)(tmp_path / who / "recordings", tmp_path / who / "sessions", store)

    return tmp_path, run


def test_both_ends_have_the_same(ends):
    tmp, run = ends
    visit = tmp / "lab/recordings/2027-01-11/101500-track 1"
    pcm = sound(visit / "mic.wav")
    (visit / "events.jsonl").write_text("one\n")
    (visit / "frame-000-turn.jpg").write_bytes(b"\xff\xd8x")
    (visit / "video.mp4").write_bytes(b"large")
    (visit / "robot.wav").write_bytes(b"")
    (tmp / "lab/sessions").mkdir()
    (tmp / "lab/sessions/session-1.log").write_text("log")
    assert run("push", "lab") == "sent: words, sound and pictures" and run("push", "lab") == "nothing new"
    assert run("pull", "mac").startswith("4 files") and run("pull", "mac").startswith("0 files")
    there = tmp / "mac/recordings/2027-01-11/101500-track 1"
    with wave.open(str(there / "mic.wav")) as w:
        assert w.readframes(w.getnframes()) == pcm and w.getframerate() == 16000
    assert sorted(p.name for p in there.iterdir()) == ["events.jsonl", "frame-000-turn.jpg", "mic.wav"]
    assert (tmp / "mac/sessions/session-1.log").read_text() == "log"
    (visit / "events.jsonl").write_text("one\ntwo\n")
    os.utime(str(visit / "events.jsonl"), (1e9, 1e9))   # times mean nothing
    shutil.rmtree(str(tmp / "lab/store"))   # a new laptop, or somebody tidied up
    assert "words" in run("push", "lab") and run("pull", "mac").startswith("1 files")
    assert (there / "events.jsonl").read_text() == "one\ntwo\n"
    longer = sound(visit / "mic.wav", 2)   # the visit went on
    assert run("push", "lab") == "sent: sound and pictures" and run("pull", "mac").startswith("1 files") and run("pull", "mac").startswith("0 files")
    with wave.open(str(there / "mic.wav")) as w:
        assert w.readframes(w.getnframes()) == longer


def test_a_file_too_large_for_github_is_named_and_the_rest_goes(ends, monkeypatch):
    tmp, run = ends
    monkeypatch.setattr(logs, "LIMIT", 10)
    (tmp / "lab/recordings/d").mkdir(parents=True)
    (tmp / "lab/recordings/d/trace.jsonl").write_text("x" * 50)
    (tmp / "lab/recordings/d/DAY.md").write_text("short")
    assert run("push", "lab") == "sent: words; too large, only here: trace.jsonl"


@pytest.mark.parametrize("answer, fine", [(404, True), (200, False), (403, False), (None, False)])
def test_voices_never_go_to_a_public_repository(monkeypatch, answer, fine):
    asked = []

    def urlopen(request, timeout):
        asked.append(request.full_url)
        if answer is None:
            raise urllib.error.URLError("no network")
        if answer != 200:
            raise urllib.error.HTTPError(request.full_url, answer, "", {}, None)
        return io.BytesIO(b"{}")

    monkeypatch.setattr(logs.urllib.request, "urlopen", urlopen)
    for url in ("git@github.com:A/b.git", "ssh://git@ssh.github.com:443/A/b.git", "https://github.com/A/b"):
        if fine:
            logs.must_be_private(url)
        else:
            with pytest.raises(logs.Problem):
                logs.must_be_private(url)
    assert set(asked) == {"https://api.github.com/repos/A/b"}
    with pytest.raises(logs.Problem):
        logs.must_be_private("")
