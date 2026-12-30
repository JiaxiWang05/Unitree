"""Today's programme: what the robot may say about times, rooms and the way there.

The team fills in one table, ``~/.config/g1-greeter/today.csv`` on the robot (start from ``docs/today-template.csv``):

    day,start,end,what,where,way,note

``day`` (2027-01-11) and ``start``, ``what``, ``where`` are needed; the rest may be empty. Lines starting with # are
skipped, and rows for other days are ignored, so an old table can never be read out by mistake. The file is read again
for every visitor: a room change needs no restart.

    python -m greeter.today              what the robot knows today, and what is wrong with the table
    python -m greeter.today --at 11:40   what it would be told at 11:40

"On now" and "next, in 12 minutes" are worked out here, not by the AI model, which is bad at clocks.
"""

from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Tuple

from greeter import clock

TABLE = Path.home() / ".config" / "g1-greeter" / "today.csv"
COLUMNS = ("day", "start", "end", "what", "where", "way", "note")
NEEDED = ("day", "start", "what", "where")
NEXT_WITHIN_MIN = 120   # later things are in the full list only
NEXT_MAX = 3


@dataclass(frozen=True)
class Item:
    start: datetime
    end: Optional[datetime]
    what: str
    where: str
    way: str = ""
    note: str = ""

    def line(self) -> str:
        when = self.start.strftime("%H:%M") + (" to " + self.end.strftime("%H:%M") if self.end else "")
        extra = (" How to get there: %s." % self.way.rstrip(".") if self.way else "") + (" (%s)" % self.note if self.note else "")
        return "- %s: %s. Where: %s.%s" % (when, self.what.rstrip("."), self.where.rstrip("."), extra)


def _time(day: datetime, text: str) -> datetime:
    m = re.match(r"^(\d{1,2})[:.](\d{2})$", text.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("'%s' is not a time such as 09:30" % text)
    return day.replace(hour=int(m.group(1)), minute=int(m.group(2)))


def read(path: Path = TABLE, now: Optional[datetime] = None) -> Tuple[List[Item], List[str]]:
    """(today's items in order of time, problems a person should fix). No file: nothing, no problem."""
    now = now or clock.uk_now()
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return [], []
    except (OSError, UnicodeDecodeError) as exc:
        return [], ["cannot read %s: %s" % (path, exc)]
    lines = [(n, row) for n, row in enumerate(text.splitlines(), 1) if row.strip(" ,;\t") and not row.lstrip().startswith("#")]
    if not lines:
        return [], ["%s is empty" % path]
    header = [c.strip().lower() for c in next(csv.reader([lines[0][1]]))]
    missing = [c for c in NEEDED if c not in header]
    if missing:
        return [], ["the first line must name the columns; missing: %s" % ", ".join(missing)]
    items, problems, other_days = [], [], 0
    for n, row in lines[1:]:
        cells = {k: " ".join(v.split()) for k, v in zip(header, next(csv.reader([row])))}
        empty = [c for c in NEEDED if not cells.get(c)]
        if empty:
            problems.append("line %d left out: no %s" % (n, ", ".join(empty)))
            continue
        try:
            day = datetime.strptime(cells["day"], "%Y-%m-%d")
        except ValueError:
            problems.append("line %d left out: write the day as 2027-01-11, not '%s'" % (n, cells["day"]))
            continue
        if day.date() != now.date():
            other_days += 1
            continue
        try:
            start, end = _time(day, cells["start"]), _time(day, cells["end"]) if cells.get("end") else None
            if end is not None and end <= start:
                raise ValueError("it ends before it starts")
        except ValueError as exc:
            problems.append("line %d left out: %s" % (n, exc))
            continue
        items.append(Item(start, end, cells["what"], cells["where"], cells.get("way", ""), cells.get("note", "")))
    if other_days and not items:
        problems.append("no rows for today (%s); %d rows for other days" % (now.strftime("%Y-%m-%d"), other_days))
    return sorted(items, key=lambda i: (i.start, i.what)), problems


def programme(path: Path = TABLE, now: Optional[datetime] = None) -> str:
    """The whole day, for the model's instructions; "" when there is no table for today."""
    return "\n".join(item.line() for item in read(path, now)[0])


def _minutes(delta: timedelta) -> str:
    m = max(0, int(delta.total_seconds() // 60))
    return "%d minute%s" % (m, "" if m == 1 else "s")


def right_now(items: List[Item], now: datetime) -> str:
    """One line that goes with every turn: the time, what is on, what comes next."""
    text = "It is %s." % now.strftime("%H:%M")
    on = [i for i in items if i.end is not None and i.start <= now < i.end]
    if on:
        text += " On now: " + "; ".join("%s at %s, for another %s" % (i.what, i.where, _minutes(i.end - now)) for i in on) + "."
    coming = [i for i in items if i.start > now][:NEXT_MAX]
    soon = [i for i in coming if i.start - now <= timedelta(minutes=NEXT_WITHIN_MIN)] or coming[:1]
    if soon:
        text += " Next: " + "; ".join("%s at %s, starts at %s, in %s" % (i.what, i.where, i.start.strftime("%H:%M"), _minutes(i.start - now))
                                     for i in soon) + "."
    elif items:
        text += " Nothing else starts today."
    return text


class Today:
    """Keeps the table in memory and reads it again when the file or the day changes."""

    def __init__(self, path: Path = TABLE) -> None:
        self.path, self._stamp, self._items = Path(path), None, []

    def right_now(self) -> str:
        now = clock.uk_now()
        try:
            stamp = (self.path.stat().st_mtime, now.date())
        except OSError:
            stamp = (None, now.date())
        if stamp != self._stamp:
            self._stamp, (self._items, _) = stamp, read(self.path, now)
        return right_now(self._items, now) if self._items else ""


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m greeter.today", description="check today's programme")
    p.add_argument("--file", type=Path, default=TABLE)
    p.add_argument("--day", help="pretend it is this day (2027-01-11)")
    p.add_argument("--at", help="pretend it is this time (11:40)")
    args = p.parse_args(argv)
    if not (args.day and args.at):
        clock.sync()
    now = clock.uk_now()
    if args.day:
        now = datetime.strptime(args.day, "%Y-%m-%d").replace(hour=now.hour, minute=now.minute)
    if args.at:
        now = _time(now.replace(second=0, microsecond=0), args.at)
    items, problems = read(args.file, now)
    print("%s, %s: %d things today" % (args.file, now.strftime("%A %d %B %Y, %H:%M"), len(items)))
    for item in items:
        print("  " + item.line())
    if items:
        print("\nTold with every turn now:\n  " + right_now(items, now))
    elif not args.file.exists():
        print("  no table: the robot sends people to the team for times and rooms")
    for problem in problems:
        print("PROBLEM: " + problem)
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
