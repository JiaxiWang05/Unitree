"""One day's chats as a page to learn from: what was said, what the robot was thinking, and where it went wrong.

    python -m greeter.review recordings/2026-12-09 > review.md

Give the page to Claude and ask for changes to the prompt, facts or timings. Test a changed prompt on the same recorded
turns before using it: ``python -m greeter.bench recordings/2026-12-09 --prompt new.txt``. A person decides what is kept.
The page holds what visitors said: keep it off the public repository.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path
from typing import List

from greeter.report import _lines, summarise

SLOW_S = 5.0
REPEAT = re.compile(r"say (?:that|it) again|didn't catch|couldn't catch", re.I)
STOCK = re.compile(r"great question|how can i help|as an ai|anything else", re.I)


def visits(day: Path) -> List[dict]:
    ends = [r for r in _lines(day / "trace.jsonl") if r.get("kind") == "state"
            and (r["data"].get("from") == "converse" or r["data"].get("to") == "idle")]
    out = []
    for f in sorted(day.glob("*/events.jsonl")):
        events = [r for r in _lines(f) if r.get("kind") in ("robot", "robot_clip", "visitor", "thought", "unfinished", "aside", "join", "offer", "offer_dropped",
                                                          "went_on", "failed", "reply_delay_s")]
        if not events:
            continue
        last = events[-1].get("wall") or 0.0
        end = next((r for r in ends if (r.get("wall") or 0.0) >= last - 0.5), None)
        out.append({"name": f.parent.name, "events": events, "end": end["data"].get("reason") if end else None})
    said = Counter(e["data"] for v in out for e in v["events"] if e["kind"] == "robot" and e["data"])
    for v in out:
        robot = [e["data"] or "" for e in v["events"] if e["kind"] == "robot"]
        turns = sum(e["kind"] == "visitor" for e in v["events"])
        slow = [e["data"] for e in v["events"] if e["kind"] == "reply_delay_s" and e["data"] > SLOW_S]
        asked_again = sum(bool(REPEAT.search(t)) for t in robot)
        flags = []
        if not turns:
            flags.append("never answered")
        elif turns <= 2:
            flags.append("only %d visitor turn%s" % (turns, "" if turns == 1 else "s"))
        if slow:
            flags.append("slow replies: %s s" % ", ".join("%.1f" % d for d in slow))
        if asked_again:
            flags.append("asked to repeat %d times" % asked_again if asked_again > 1 else "asked to repeat once")
        if turns and v["end"] == "nobody there":
            flags.append("walked away during the chat")
        ev = [e["kind"] for e in v["events"]]
        left_alone = sum(a["kind"] == "aside" and "?" in (a["data"] or "") and ev[i + 1:i + 2] != ["offer"] for i, a in enumerate(v["events"]))
        if "join" in ev:
            flags.append("helped uninvited, check it was right and welcome (%d)" % ev.count("join"))
        if left_alone:
            flags.append("left a question unanswered, check it was not for the robot (%d)" % left_alone)
        if "failed" in ev:
            flags.append("it broke (%d)" % ev.count("failed"))
        if any(STOCK.search(t) for t in robot):
            flags.append("stock phrase")
        if any(said[t] > 1 for t in robot):
            flags.append("a line used more than once today")
        v["flags"] = flags
    return out


def page(day: Path) -> str:
    s, vs = summarise(day), visits(day)
    count = Counter("only 1 or 2 visitor turns" if f.startswith("only ") else "asked to repeat" if f.startswith("asked ")
                    else f.split(":")[0].split(",")[0] for v in vs for f in v["flags"])
    lines = ["# %s" % day.name, "", "%d looked interested, %d greeted, %d talked. Median reply %s s." % (
        s["interested"], s["greeted"], s["talked"], s["reply_median_s"] if s["replies"] else "-"), ""]
    lines += ["- %s: %d" % (k, n) for k, n in count.most_common()]
    names = {"robot": "Robot", "robot_clip": "Robot (recorded)", "visitor": "Visitor", "thought": "  thinking", "unfinished": "  waited after",
             "aside": "  (to each other)", "join": "  (to each other, and it helps)", "offer": "  (knows the answer, leaves it to them first)",
             "offer_dropped": "  (somebody spoke first, it keeps quiet)", "went_on": "  (they went on, answer dropped)", "failed": "  (IT BROKE)"}
    for v in vs:
        lines += ["", "## %s" % v["name"], "Ended: %s. %s" % (v["end"] or "unknown", "; ".join(v["flags"]) or "no problems found"), ""]
        for e in v["events"]:
            lines.append("(%.1f s)" % e["data"] if e["kind"] == "reply_delay_s" else "%s: %s" % (
                names[e["kind"]], e["data"].get("line", "") if isinstance(e["data"], dict) else e["data"] or ""))
    return "\n".join(lines)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m greeter.review", description="one day's chats, with the problems marked")
    p.add_argument("day", type=Path, help="a day folder, e.g. recordings/2026-12-09")
    args = p.parse_args(argv)
    if not (args.day / "trace.jsonl").is_file():
        raise SystemExit("no trace.jsonl in %s" % args.day)
    print(page(args.day))


if __name__ == "__main__":
    main()
