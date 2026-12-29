"""What happened on a day: who looked interested, who was greeted, who was missed and why, how fast replies were.

    python -m greeter.report recordings/2026-12-09

Reads trace.jsonl (positions and states, no pictures) and the visits' events.jsonl. "Looked interested" is a rule:
within 3 m, facing the robot for 0.8 s and in view for 2 s. A person who leaves the picture and comes back can count
twice, because the tracker gives them a new number.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Dict, Iterator

NEAR_M, FACING_S, SEEN_S = 3.0, 0.8, 2.0


def _lines(path: Path) -> Iterator[dict]:
    with open(path) as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                continue  # cut short when the power went


def summarise(day: Path) -> dict:
    people: Dict[int, dict] = {}
    greeted, talked, why = set(), set(), Counter()
    state, has_states = "idle", False
    for rec in _lines(day / "trace.jsonl"):
        data = rec.get("data") or {}
        if rec.get("kind") == "state":
            has_states = True
            state, target = data.get("to"), data.get("target")
            if state == "bid" or (state == "converse" and data.get("from") in ("idle", "noticed")):
                greeted.add(target)
            if state == "converse":
                talked.add(target)
            if data.get("from") == "open" and state == "idle":
                why[data.get("reason")] += 1
        elif rec.get("kind") == "tracks":
            for p in data.get("people") or []:
                if (p.get("distance") or 99) > NEAR_M:
                    continue
                if p.get("facing") and (p.get("facing_for") or 0) >= FACING_S and (p.get("present_for") or 0) >= SEEN_S:
                    q = people.setdefault(p["id"], {"states": Counter(), "crowd": False})
                    q["states"][state] += 1
                    q["crowd"] = q["crowd"] or bool(data.get("crowd"))
    missed = [i for i in people if i not in greeted and i not in talked]
    busy = [i for i in missed if not set(people[i]["states"]) & {"idle", "noticed"}]
    per_visit = [[r["data"] for r in _lines(f) if r.get("kind") == "reply_delay_s"] for f in sorted(day.glob("*/events.jsonl"))]
    delays = [d for visit in per_visit for d in visit]
    turns = [len(visit) for visit in per_visit if visit]
    return {
        "has_states": has_states,
        "interested": len(people),
        "greeted": sum(i in greeted for i in people),
        "talked": sum(i in talked for i in people),
        "missed": len(missed),
        "missed_while_busy": len(busy),
        "missed_in_crowd": sum(people[i]["crowd"] for i in missed),
        "no_answer": dict(why),
        "replies": len(delays),
        "reply_median_s": round(statistics.median(delays), 2) if delays else None,
        "reply_over_5s": sum(d > 5 for d in delays),
        "chats": len(turns),
        "turns_median": statistics.median(turns) if turns else None,
        "chats_1_or_2_turns": sum(n <= 2 for n in turns),
    }


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m greeter.report", description="one day's visitors, missed people and reply times")
    p.add_argument("day", type=Path, help="a day folder, e.g. recordings/2026-12-09")
    args = p.parse_args(argv)
    if not (args.day / "trace.jsonl").is_file():
        raise SystemExit("no trace.jsonl in %s" % args.day)
    s = summarise(args.day)
    print("Looked interested: %(interested)d" % s)
    if s["has_states"]:
        print("  greeted: %(greeted)d, talked: %(talked)d, missed: %(missed)d (robot busy with someone else: "
              "%(missed_while_busy)d; in a crowd: %(missed_in_crowd)d)" % s)
        for reason, n in s["no_answer"].items():
            print("  invitation given up, %s: %d" % (reason, n))
    else:
        print("  recorded before states were logged: greeted and missed are unknown")
    if s["replies"]:
        print("Replies: %(replies)d, median delay %(reply_median_s).1f s, over 5 s: %(reply_over_5s)d" % s)
        print("Chats: %(chats)d, median %(turns_median)g answered visitor turns, only 1 or 2 turns: %(chats_1_or_2_turns)d" % s)


if __name__ == "__main__":
    main()
