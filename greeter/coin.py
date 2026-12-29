"""The coins of a day, each with what happened next.

    python -m greeter.coin recordings/2026-12-09 --csv moments.csv

One row per random moment (``--coin`` or GREETER_WAIT=coin): what the robot knew, the arm drawn, its chance, and
``still_10s`` (is the chat still going 10 s later) and ``talked_10s`` (did the visitor say something by then).
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import List

from greeter.report import _lines

WINDOW_S = 10.0


def rows(day: Path) -> List[dict]:
    ends = sorted(r["wall"] for r in _lines(day / "trace.jsonl") if r.get("kind") == "state"
                  and (r.get("data") or {}).get("from") == "converse") if (day / "trace.jsonl").is_file() else []
    out = []
    for f in sorted(day.glob("*/events.jsonl")):
        events = list(_lines(f))
        talked = [e["wall"] for e in events if e.get("kind") == "visitor"]
        for e in events:
            if e.get("kind") != "moment":
                continue
            t = e["wall"]
            out.append(dict(e["data"], visit=f.parent.name, wall=t,
                            still_10s=int(not any(t < x <= t + WINDOW_S for x in ends)),
                            talked_10s=int(any(t < x <= t + WINDOW_S for x in talked))))
    return out


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="python -m greeter.coin", description="random moments of a day and what followed")
    p.add_argument("day", type=Path)
    p.add_argument("--csv", type=Path)
    args = p.parse_args(argv)
    found = rows(args.day)
    if not found:
        raise SystemExit("no random moments in %s (start the greeter with --coin)" % args.day)
    for what, arm in sorted({(r["what"], r["arm"]) for r in found}):
        g = [r for r in found if (r["what"], r["arm"]) == (what, arm)]
        print("%-6s %-8s %4d moments, %3d visits: still here %3.0f%%, talked %3.0f%%" % (
            what, arm, len(g), len({r["visit"] for r in g}), 100 * sum(r["still_10s"] for r in g) / len(g),
            100 * sum(r["talked_10s"] for r in g) / len(g)))
    if args.csv:
        names = sorted({k for r in found for k in r})
        with open(args.csv, "w", newline="") as f:
            w = csv.DictWriter(f, names)
            w.writeheader()
            w.writerows(found)


if __name__ == "__main__":
    main()
