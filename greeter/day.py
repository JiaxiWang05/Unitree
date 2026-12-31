"""One day on one page, made from the recordings alone: did the robot behave, what did people ask, what must a person look at.

    python -m greeter.day recordings/2027-01-11

Nobody has to write anything down at the robot. Every check reads what the greeter logged (trace.jsonl, events.jsonl) and says
PASS, LOOK (with the visits to look at) or "no data". It cannot tell whether an answer was right, only that a number the robot
said is not in the checked facts, the programme or the visitor's own words. ``scripts/collect.py`` brings the recordings to the
Mac and makes this page. It holds what visitors said: keep it off the public repository.
"""

from __future__ import annotations

import argparse
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set

from greeter.clips import LINES, READY
from greeter.dialogue.goodbye import is_goodbye
from greeter.dialogue.prompts import FACTS, load_facts
from greeter.report import _lines
from greeter.review import page, visits

POINT_M = 1.8      # as in the machine: this near and facing the robot is "at the point"
FAR_M = 2.2        # spoken to although farther away than this: a passer-by
REPLY_S, SLOW_S = 2.5, 5.0

WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                    "sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}

# What a visitor's sentence is about, first match wins. By keywords: the rest is listed for reading.
TOPICS = (
    ("getting in", r"\bgrades?\b|\ba[- ]?levels?\b|\boffers?\b|\bentry\b|requirement|\bget in(?:to)?\b|\bmaths?\b|\bcod(?:e|ed|ing)\b|programm(?:ing|ed)|admission|"
                   r"\bapply|\bapplication|personal statement|\binterview"),
    ("a normal week", r"\b(?:normal|typical) (?:week|day)\b|\blectures?\b|contact hours|hours (?:a|per) week|timetable|workload|\bexams?\b|coursework|\bmodules?\b"),
    ("jobs", r"\bjobs?\b|\bcareers?\b|placement|\bintern|graduat|\bsalary\b|after (?:the|your|my) (?:degree|course)"),
    ("today", r"\bwhere(?:'s| is| are)\b|\bwhat time\b|\bwhen(?:'s| is| does)\b|\bwhat's on\b|\bnext (?:talk|tour|session)\b|\btoilets?\b|\bcoffee\b|\btalks?\b|\btours?\b"),
    ("the robot", r"\b(?:you|your|yourself|robot)\b"),
)
OWN_LINES = set(LINES.values()) | set(READY.values())  # checked when they were written
SUM = re.compile(r"\bplus\b|\bminus\b|\btimes\b|\bdivided\b|\bmultipl|\badd\b|\bsum\b|[+*\u00d7\u00f7]", re.I)
PROMISE = re.compile(r"\byou(?:'ll| will)(?: \w+)? (?:get in|be accepted|get an offer)\b|\beasy to get in\b", re.I)


class Check(NamedTuple):
    what: str
    result: str
    detail: str


def numbers(text: str) -> Set[float]:
    """Every number in a sentence, in digits or in words ("thirty-five", "9,250", "11:40" as 11 and 40)."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    words = re.findall(r"[a-z]+", re.sub(r"\d+", " x ", text)) + [""]
    skip = False
    for w, after in zip(words, words[1:]):
        if skip:
            skip = False
        elif w in TENS:
            skip = 0 < WORDS.get(after, 0) < 10
            found.add(float(TENS[w] + (WORDS[after] if skip else 0)))
        elif w in WORDS:
            found.add(float(WORDS[w]))
    return found


def given(text: str) -> Set[float]:
    """The numbers in a visitor's words, and the results if they set a sum ("17 plus 5")."""
    own = numbers(text)
    if SUM.search(text):
        own |= {r for a in own for b in own for r in (a + b, a - b, a * b, a / b if b else a)}
    return own


def _not_ready_made(text: str) -> str:
    for line in OWN_LINES:
        text = text.replace(line, " ")
    return text


def topic(text: str) -> str:
    return next((name for name, words in TOPICS if re.search(words, text, re.I)), "something else")


def _row(what: str, bad: List[str], seen: int, good: str) -> Check:
    if not seen:
        return Check(what, "no data", "")
    return Check(what, "LOOK" if bad else "PASS", ("%d of %d: %s" % (len(bad), seen, ", ".join(bad[:8]))) if bad else good)


def checks(day: Path, facts: Optional[str] = None) -> List[Check]:
    day = Path(day)
    if facts is None:
        facts = load_facts((FACTS, day / "facts.md"))
    table = day / "today.csv"
    known = numbers(facts + " " + (table.read_text(encoding="utf-8", errors="replace") if table.is_file() else ""))
    near_since: Dict[int, float] = {}
    greened, far, starts = [], [], 0
    for rec in _lines(day / "trace.jsonl"):
        data, wall = rec.get("data") or {}, rec.get("wall") or 0.0
        if rec.get("kind") == "tracks":
            now = {p["id"] for p in data.get("people") or [] if p.get("facing") and (p.get("distance") or 99) <= POINT_M}
            near_since = {i: near_since.get(i, wall) for i in now}
        elif rec.get("kind") == "state" and data.get("to") in ("bid", "converse") and data.get("from") in ("idle", "noticed"):
            starts += 1
            if (data.get("distance") or 0) > FAR_M:
                far.append("%.1f m" % data["distance"])
            if data["to"] == "converse" and data.get("target") in near_since:
                greened.append(wall - near_since[data["target"]])
    rows = [_row("Left passers-by alone", far, starts, "%d starts, all within %.1f m" % (starts, FAR_M))]
    rows.append(Check("Noticed people who stood in front of it", "no data", "") if not greened else
                Check("Noticed people who stood in front of it", "PASS" if statistics.median(greened) <= 4 else "LOOK",
                      "median %.1f s, longest %.1f s, %d times" % (statistics.median(greened), max(greened), len(greened))))

    delays, slow, pushy, after_bye, odd, promised, asides, dropped, silent, talked = [], [], [], [], [], [], [], 0, 0, 0
    joined, broke, offers = [], [], 0
    for v in visits(day):
        ev, name = v["events"], v["name"]
        said = [e["data"] or "" for e in ev if e["kind"] in ("robot", "robot_clip")]
        heard = [e["data"] or "" for e in ev if e["kind"] == "visitor"]
        broke += ["%s: %s" % (name, e["data"]) for e in ev if e["kind"] == "failed"]
        d = [e["data"] for e in ev if e["kind"] == "reply_delay_s"]
        delays += d
        if any(x > SLOW_S for x in d):
            slow.append(name)
        if heard:
            talked += 1
        else:
            silent += 1
            if len(said) > 2:  # a hello and one remark
                pushy.append("%s (%d lines)" % (name, len(said)))
        bye = next((i for i, e in enumerate(ev) if e["kind"] == "visitor" and is_goodbye(e["data"] or "")), None)
        if bye is not None and sum(e["kind"] in ("robot", "robot_clip") for e in ev[bye:]) > 1 and not any(e["kind"] == "visitor" for e in ev[bye + 1:]):
            after_bye.append(name)
        own = known.union(*map(given, heard))
        odd += ["%s: \"%s\"" % (name, t) for t in said if any(n > 3 and n not in own for n in numbers(_not_ready_made(t)))]
        promised += ["%s: \"%s\"" % (name, t) for t in said if PROMISE.search(t)]
        asides += ["%s: \"%s\"" % (name, e["data"]) for e in ev if e["kind"] == "aside"]
        for i, e in enumerate(ev):
            if e["kind"] == "join":
                line = next((x["data"] for x in ev[i + 1:] if x["kind"] == "robot"), "")
                joined.append("%s: \"%s\" -> \"%s\"" % (name, e["data"], line))
        offers += sum(e["kind"] == "offer" for e in ev)
        dropped += sum(e["kind"] == "went_on" for e in ev)
    m = statistics.median(delays) if delays else 0
    rows += [
        Check("Answered quickly", "no data", "") if not delays else
        Check("Answered quickly", "PASS" if m <= REPLY_S and not slow else "LOOK", "median %.1f s, %d replies, over %.0f s in: %s" % (m, len(delays), SLOW_S, ", ".join(slow[:8]) or "none")),
        _row("Nothing broke", broke, silent + talked, "no failure in the logs"),
        _row("Did not push people who stayed silent", pushy, silent, "%d silent visits" % silent),
        _row("Stopped after goodbye", after_bye, talked, "no extra lines"),
        _row("Said only numbers it has been given", odd, talked, "all numbers are in the facts, the programme or the visitor's words"),
        _row("Promised nobody a place", promised, talked, "nothing found"),
        Check("Stayed out of talk between visitors", "READ" if asides else "no data", "%d times: were these really not for the robot?" % len(asides) if asides else ""),
        Check("Helped with something it overheard", "READ" if joined else "no data",
              "%d times: was it right and welcome? %s. Left %d questions to the others first" % (len(joined), "; ".join(joined[:4]), offers) if joined else
              "never; left %d questions to the others" % offers if offers else ""),
        Check("Waited when somebody went on speaking", "PASS" if dropped else "no data", "%d answers dropped" % dropped if dropped else ""),
    ]
    return rows


def asked(day: Path) -> List[tuple]:
    """(topic, number of visits in which it came up, the sentences)."""
    per: Dict[str, List[str]] = {}
    count: Counter = Counter()
    for v in visits(Path(day)):
        turns = [e["data"] for e in v["events"] if e["kind"] == "visitor" and e["data"]]
        for t in turns:
            per.setdefault(topic(t), []).append(t)
        count.update({topic(t) for t in turns})
    return [(name, n, per[name]) for name, n in count.most_common()]


def report(day: Path) -> str:
    day = Path(day)
    vs = visits(day)
    talked = sum(any(e["kind"] == "visitor" for e in v["events"]) for v in vs)
    paid = [r["data"].get("cost_usd") or 0.0 for f in day.glob("*/events.jsonl") for r in _lines(f) if r.get("kind") == "usage" and isinstance(r.get("data"), dict)]
    lines = ["# %s: checks from the recordings" % day.name, "", "%d visits, %d with somebody speaking.%s" % (len(vs), talked, " OpenRouter: $%.2f." % sum(paid) if paid else ""), "",
             "| Check | Result | Detail |", "|---|---|---|"]
    lines += ["| %s | %s | %s |" % tuple(str(x).replace("|", "/").replace("\n", " ") for x in c) for c in checks(day)]
    lines += ["", "## What people asked about", "", "By keywords, one visit can count for several topics. Real visitors only if today was open to them.", "",
              "| Topic | Visits | Examples |", "|---|---|---|"]
    lines += ["| %s | %d | %s |" % (name, n, " / ".join(t.replace("|", "/").replace("\n", " ")[:90] for t in turns[:3])) for name, n, turns in asked(day)]
    return "\n".join(lines) + "\n\n" + page(day) + "\n"


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m greeter.day", description="one day's checks, questions and chats on one page")
    p.add_argument("day", type=Path, help="a day folder, e.g. recordings/2027-01-11")
    args = p.parse_args(argv)
    if not (args.day / "trace.jsonl").is_file():
        raise SystemExit("no trace.jsonl in %s" % args.day)
    print(report(args.day))


if __name__ == "__main__":
    main()
