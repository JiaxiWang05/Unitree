"""The robot's notebook of mistakes, from all days, made from the recordings alone.

    python -m greeter.mistakes recordings > recordings/MISTAKES.md

A person shows that something went wrong without being asked: they say "no, I meant...", "what?", or ask the same thing again.
This page collects these moments, what the robot got wrong by its own rules, and what broke. ``greeter.learn`` turns them into
changes. A wrong answer that nobody objected to is not found. It holds what visitors said: keep it off the public repository.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

from greeter.day import PROMISE, SLOW_S, _not_ready_made, given, numbers
from greeter.dialogue import prompts
from greeter.dialogue.goodbye import is_goodbye
from greeter.dialogue.prompts import FACTS, LESSON, load_facts
from greeter.report import _lines
from greeter.review import REPEAT, visits

# What went wrong -> who can put it right. RULE: a sentence in the robot's instructions (greeter.learn proposes it, a person says
# yes or no). SETTING: a number, changed by itself within limits. FACT: somebody must look up the truth. PROGRAM: the code.
RULE, SETTING, FACT, PROGRAM = "a rule, you say y or n", "by itself", "a checked fact", "the program"
KINDS: Dict[str, str] = {
    "they corrected it": RULE,
    "they did not get it": RULE,
    "they had to ask again": RULE,
    "it ignored them": RULE,
    "it said a number it was not given": RULE,
    "it promised a place": RULE,
    "it was told to stay out": SETTING,
    "it heard itself": SETTING,
    "it did not know": FACT,
    "it could not hear them": PROGRAM,
    "it was slow": PROGRAM,
    "it went on after goodbye": PROGRAM,
    "it broke": PROGRAM,
}

CORRECTS = re.compile(r"(?:^|[.!?,]\s*)(?:no\W+)?(?:but )?i (?:said|meant|asked)\b|\bi didn['\u2019]?t (?:say|ask|mean)\b|\bnot what i\b|"
                      r"\bthat(?:['\u2019]s| is) (?:not (?:right|true|what)|wrong)\b|\byou(?:['\u2019]re| are) wrong\b|\bwrong answer\b|\byou misheard\b|"
                      r"\byou didn['\u2019]?t (?:answer|listen|understand)\b", re.I)
WHAT = re.compile(r"^\W*(?:(?:sorry|pardon|what|huh|eh)\b\W*)+$|\bsay (?:that|it) again\b|\bwhat did you (?:just )?say\b|\bwhat was that\b|"
                  r"\bdidn['\u2019]?t (?:catch|hear|get) (?:that|you|it)\b|\b(?:can|could) you repeat\b", re.I)
STAY_OUT = re.compile(r"\bnot (?:talking|speaking) to you\b|\bwasn['\u2019]?t (?:talking|speaking|asking) (?:to )?you\b|\bno(?:body| ?one) asked\b|"
                      r"\bshut up\b|\bbe quiet\b|\bgo away\b|\bwe(?:['\u2019]re| are) (?:fine|ok|okay|alright|good)\b", re.I)
CALLS = re.compile(r"\b(?:hello|hey|robot|g1|excuse me|can you hear|are you listening|i['\u2019]?m (?:talking|speaking|asking) (?:to )?you)\b", re.I)
UNKNOWN = re.compile(r"\bi (?:really |actually )?(?:don['\u2019]?t|do not) know\b|\bi['\u2019]?m not sure\b|\bno idea\b|\bask (?:the team|one of the|a (?:team|member|current))|"
                     r"\bthe team\b[^.!?]{0,30}\b(?:can|will|could|would)\b", re.I)
SMALL = set("a an the is are was were do does did i you he she it we they me my your our to of in on at for and or but so with that this there "
            "what whats what's where when how who can could would will be been have has had im i'm its it's just please about".split())
SOON_S = 15.0   # somebody the robot ignored tries again within this time
FEW = 30        # visitor turns: below this a rate says little


class Mistake(NamedTuple):
    id: str          # day/visit#number of the event: the same on every computer
    kind: str
    heard: str       # what the visitor said (as the robot heard it)
    said: str        # what the robot said to it
    then: str        # what showed that it was wrong
    turn: int        # number of the visitor's turn in the visit's events, -1 if there is none


def words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("\u2019", "'"))


def same_question(a: str, b: str) -> bool:
    x, y = set(words(a)) - SMALL, set(words(b)) - SMALL
    return min(len(x), len(y)) >= 2 and len(x & y) / len(x | y) >= 0.6


def echo(heard: str, said: str) -> bool:
    """At least five of the robot's own words in a row, and hardly anything else."""
    h, s = words(heard), words(said)
    run = SequenceMatcher(None, h, s, autojunk=False).find_longest_match(0, len(h), 0, len(s)).size
    return run >= 5 and run >= 0.8 * len(h)


def in_visit(day: str, visit: dict, known: Set[float]) -> List[Mistake]:
    ev, name = visit["events"], visit["name"]
    out: List[Mistake] = []
    asked: Optional[int] = None          # the last thing the visitor said
    earlier: List[int] = []              # what they said before
    lines: List[str] = []                # what the robot has said since then
    before = ""                          # and before that
    joined: Optional[int] = None
    aside: Optional[int] = None
    bye: Optional[int] = None
    may_say = set(known)

    def add(i: int, kind: str, turn: Optional[int], said: str, then: str) -> None:
        heard = (ev[turn]["data"] or "") if turn is not None else ""
        out.append(Mistake("%s/%s#%d" % (day, name, i), kind, heard, said, then, -1 if turn is None else turn))

    for i, e in enumerate(ev):
        kind, data = e["kind"], e["data"]
        if kind in ("visitor", "aside"):
            text, said = data or "", " ".join(lines)
            may_say |= given(text)
            if joined is not None and STAY_OUT.search(text):
                add(i, "it was told to stay out", joined, said, text)
            joined = None if kind == "visitor" else joined
        if kind == "visitor":
            if echo(text, said or before):
                add(i, "it heard itself", i, said or before, text)
                continue   # nobody spoke
            if asked is not None and said and CORRECTS.search(text):
                add(i, "they corrected it", asked, said, text)
            elif asked is not None and said and WHAT.search(text):
                add(i, "they did not get it", asked, said, text)
            else:
                again = next((j for j in reversed(earlier[-3:]) if same_question(ev[j]["data"] or "", text)), None)
                if again is not None:
                    answer = " ".join(x["data"] or "" for x in ev[again + 1:i] if x["kind"] == "robot")
                    add(i, "they had to ask again", again, answer, text)
            if aside is not None and (e.get("wall") or 0) - (ev[aside].get("wall") or 0) <= SOON_S and (
                    CALLS.search(text) or same_question(ev[aside]["data"] or "", text)):
                add(i, "it ignored them", aside, "", text)
            asked, aside, before, lines = i, None, said or before, []
            earlier.append(i)
            bye = i if is_goodbye(text) else None
        elif kind == "aside":
            aside = i
        elif kind == "join":
            joined, lines = i, []
        elif kind in ("robot", "robot_clip"):
            text = data or ""
            if bye is not None and lines:
                add(i, "it went on after goodbye", bye, text, "")
                bye = None
            lines.append(text)
            if any(n > 3 and n not in may_say for n in numbers(_not_ready_made(text))):
                add(i, "it said a number it was not given", asked, text, "")
            if PROMISE.search(text):
                add(i, "it promised a place", asked, text, "")
            if kind == "robot" and REPEAT.search(text):
                add(i, "it could not hear them", asked, text, "")
            elif kind == "robot" and asked is not None and UNKNOWN.search(text):
                add(i, "it did not know", asked, text, "")
        elif kind == "reply_delay_s" and data > SLOW_S:
            add(i, "it was slow", asked, "", "%.1f s" % data)
        elif kind == "failed":
            add(i, "it broke", asked, "", str(data))
    return out


class Day(NamedTuple):
    name: str
    turns: int
    mistakes: List[Mistake]


def read(recordings: Path) -> List[Day]:
    """Every day in the folder, oldest first."""
    out = []
    for folder in sorted(p.parent for p in Path(recordings).glob("*/trace.jsonl")):
        table = folder / "today.csv"
        known = numbers(load_facts((FACTS, folder / "facts.md")) + " " + (table.read_text(encoding="utf-8", errors="replace") if table.is_file() else ""))
        vs = visits(folder)
        out.append(Day(folder.name, sum(e["kind"] == "visitor" for v in vs for e in v["events"]), [m for v in vs for m in in_visit(folder.name, v, known)]))
    return out


# --- what it has learned -------------------------------------------------------
class Lesson(NamedTuple):
    text: str
    day: str     # approved on
    kind: str


def lessons(path: Path) -> List[Lesson]:
    """Lines "- Rule. [2027-01-11, they had to ask again]"."""
    out = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return out
    for line in lines:
        m = LESSON.match(line.strip())
        if m:
            out.append(Lesson(m.group(1), m.group(2) or "", m.group(3) or ""))
    return out


def effect(lesson: Lesson, days: Iterable[Day]) -> Tuple[int, int, int, int]:
    """(mistakes of its kind, visitor turns) up to the day it was approved, and the same since."""
    old, new = [0, 0], [0, 0]
    for d in days:
        side = old if d.name <= lesson.day else new
        side[0] += sum(m.kind == lesson.kind for m in d.mistakes)
        side[1] += d.turns
    return old[0], old[1], new[0], new[1]


def got_worse(lesson: Lesson, days: Iterable[Day]) -> bool:
    a, n, b, m = effect(lesson, days)
    return n >= FEW and m >= FEW and b / m > a / n


def verdict(lesson: Lesson, days: Iterable[Day]) -> str:
    a, n, b, m = effect(lesson, days)
    if not lesson.kind:
        return "written by hand"
    if min(n, m) < FEW:
        return "too early to say (%d of %d turns before, %d of %d since)" % (a, n, b, m)
    return "%s: %d of %d turns before, %d of %d since" % ("fewer mistakes" if b / m < a / n else "NOT better", a, n, b, m)


def page(recordings: Path) -> str:
    recordings = Path(recordings)
    days = read(recordings)
    copies = sorted(recordings.glob("*/learned.jsonl"))   # the robot's own list, copied with each day
    cell = lambda t: t.replace("|", "/").replace("\n", " ")
    shown = [d for d in days if d.turns or d.mistakes][-5:]
    out = ["# Notebook of mistakes", "", "Made from the recordings. It finds what visitors objected to, broken rules and failures. "
           "A wrong answer that nobody objected to is not here.", ""]
    if not shown:
        return "\n".join(out + ["Nobody has talked to it yet.", ""])
    out += ["| What went wrong | %s | Put right by |" % " | ".join(d.name for d in shown), "|---|%s---|" % ("---|" * len(shown)),
            "| *visitor turns* | %s | |" % " | ".join(str(d.turns) for d in shown)]
    count = [Counter(m.kind for m in d.mistakes) for d in shown]
    for kind, by in KINDS.items():
        if any(c[kind] for c in count):
            out.append("| %s | %s | %s |" % (kind, " | ".join(str(c[kind] or "") for c in count), by))
    have = lessons(prompts.LESSONS)
    if have:
        out += ["", "## Rules it has learned", ""] + ["- %s (%s) %s" % (l.text, l.day or "no date", verdict(l, days)) for l in have]
    changed = [r for r in _lines(copies[-1]) if r.get("what") == "setting"] if copies else []
    if changed:
        out += ["", "## Settings it changed by itself", ""] + ["- %s: %s" % (r.get("day"), r.get("text")) for r in changed]
    unknown = [(d.name, m) for d in reversed(shown) for m in d.mistakes if m.kind == "it did not know"]
    if unknown:
        out += ["", "## Questions it could not answer", "", "Look the answer up, then add it to `facts.md`. Never let the robot guess it.", ""]
        out += ["- %s: \"%s\" -> \"%s\"" % (day, cell(m.heard), cell(m.said)) for day, m in unknown[:40]]
    for d in reversed(shown):
        rest = [m for m in d.mistakes if m.kind != "it did not know"]
        if rest:
            out += ["", "## %s" % d.name, "", "| What went wrong | They said | It said | Then | Where |", "|---|---|---|---|---|"]
            out += ["| %s |" % " | ".join(map(cell, (m.kind, m.heard, m.said, m.then, m.id.split("/", 1)[1]))) for m in rest[:60]]
    return "\n".join(out) + "\n"


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m greeter.mistakes", description="what went wrong, over all recorded days")
    p.add_argument("recordings", type=Path, nargs="?", default=Path("recordings"))
    args = p.parse_args(argv)
    print(page(args.recordings))


if __name__ == "__main__":
    main()
