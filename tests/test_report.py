"""The day report, and the lines rendered in the chat voice."""

import json

from greeter import clips
from greeter.report import summarise


def person(i, facing_for=2.0, distance=2.0):
    return {"id": i, "distance": distance, "facing": facing_for > 0, "facing_for": facing_for, "present_for": 5.0}


def test_report_counts_missed_people(tmp_path):
    rows = [
        ("tracks", {"people": [person(1), person(4, facing_for=0.0), person(5, distance=4.0)], "crowd": False}),
        ("state", {"from": "noticed", "to": "bid", "target": 1, "reason": ""}),
        ("state", {"from": "bid", "to": "open", "target": 1, "reason": ""}),
        ("state", {"from": "open", "to": "converse", "target": 1, "reason": "they replied"}),
        ("tracks", {"people": [person(1), person(2)], "crowd": False}),
        ("state", {"from": "cooldown", "to": "idle", "target": None, "reason": "ready"}),
        ("tracks", {"people": [person(3)], "crowd": True}),
    ]
    with open(tmp_path / "trace.jsonl", "w") as f:
        for kind, data in rows:
            f.write(json.dumps({"kind": kind, "data": data}) + "\n")
        f.write('{"kind": "tra')  # the power went
    (tmp_path / "v0").mkdir()
    (tmp_path / "v0" / "events.jsonl").write_text('{"kind": "robot", "data": "Hey!"}\n')
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1" / "events.jsonl").write_text("".join('{"kind": "reply_delay_s", "data": %s}\n' % d for d in (2.0, 3.0, 6.5)))
    s = summarise(tmp_path)
    assert (s["interested"], s["greeted"], s["talked"], s["missed"]) == (3, 1, 1, 2)
    assert s["missed_while_busy"] == 1 and s["missed_in_crowd"] == 1
    assert s["reply_median_s"] == 3.0 and s["reply_over_5s"] == 1
    assert (s["chats"], s["turns_median"], s["chats_1_or_2_turns"]) == (1, 3, 0)  # v0 never got an answer


class FakeSpeech:
    def __init__(self, fail_after=99):
        self.calls, self.fail_after = 0, fail_after

    def speech(self, model, text, voice):
        self.calls += 1
        if self.calls > self.fail_after:
            raise OSError("no network")
        return b"\x01\x00" * 2400, 24000


def test_clips_in_the_chat_voice(tmp_path):
    fake = FakeSpeech()
    assert clips.render_openrouter(tmp_path, "", "bf_emma", "tts", client=fake) == len(clips.LINES) + len(clips.READY)
    assert set(clips.load(tmp_path)) == set(clips.LINES)
    assert clips.render_openrouter(tmp_path, "", "bf_emma", "tts", client=fake) == 0
    assert clips.render_openrouter(tmp_path, "", "other", "tts", client=fake) == len(clips.LINES) + len(clips.READY)


def test_a_failed_render_is_made_again_next_time(tmp_path):
    try:
        clips.render_openrouter(tmp_path, "", "bf_emma", "tts", client=FakeSpeech(fail_after=2))
    except OSError:
        pass
    assert not (tmp_path / clips.VOICE_MARK).exists()
    assert clips.render_openrouter(tmp_path, "", "bf_emma", "tts", client=FakeSpeech()) == len(clips.LINES) + len(clips.READY)


def test_review_shows_the_chat_and_marks_problems(tmp_path):
    from greeter.review import page, visits

    def write(path, rows):
        path.parent.mkdir(exist_ok=True)
        path.write_text("".join(json.dumps({"kind": k, "data": d, "wall": w}) + "\n" for k, d, w in rows))

    write(tmp_path / "trace.jsonl", [
        ("state", {"from": "converse", "to": "cooldown", "reason": "nobody there"}, 14.0),
        ("state", {"from": "open", "to": "idle", "reason": "no response"}, 30.0)])
    write(tmp_path / "a" / "events.jsonl", [
        ("robot", "Hey, love the scarf!", 1.0), ("visitor", "what are you", 5.0), ("reply_delay_s", 6.2, 11.0),
        ("robot", "Great question! A robot.", 12.0), ("thought", "curious; show the camera trick", 12.1)])
    write(tmp_path / "b" / "events.jsonl", [("robot", "Hey, love the scarf!", 25.0)])
    a, b = visits(tmp_path)
    assert a["end"] == "nobody there" and b["end"] == "no response"
    assert a["flags"] == ["only 1 visitor turn", "slow replies: 6.2 s", "walked away during the chat", "stock phrase",
                          "a line used more than once today"]
    assert b["flags"] == ["never answered", "a line used more than once today"]
    text = page(tmp_path)
    assert "thinking: curious; show the camera trick" in text and "- never answered: 1" in text
