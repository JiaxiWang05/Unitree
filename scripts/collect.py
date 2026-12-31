#!/usr/bin/env python3
"""Bring the robot's recordings to this computer while it runs, and make each day's page. It only reads from the robot.

Log in once yourself, in a terminal (the robot's password is typed there and nowhere else; the connection stays open 12 h):

    ssh -fNM -S ~/.ssh/cm-g1 -o ControlPersist=12h unitree@192.168.123.164

then, or let Claude do it:

    python3 scripts/collect.py              once: copy what is new, write recordings/<day>/DAY.md
    python3 scripts/collect.py --watch 60   again every 60 s, one line for every visit that has ended

It copies recordings/, and today.csv, facts.md and the settings the robot changed (learned.jsonl) from ~/.config/g1-greeter. At the end it writes
recordings/MISTAKES.md, the notebook of all days (greeter/mistakes.py). It never copies the settings file, which holds the key.
Files already here with the same size are skipped, so stopping and starting again costs nothing. recordings/ is ignored by git.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

LIST = "cd ~/g1-greeter/recordings 2>/dev/null || exit 0; find . -type f -printf '%s %P\\n'"
TAKE = "cd ~/g1-greeter/recordings && tar -cf - --null -T -"
KEPT = ("today.csv", "facts.md", "learned.jsonl")   # as named in EXTRA
UK = "TZ=GMT0BST,M3.5.0/1,M10.5.0"  # the robot is set to UTC+8; the recordings use the day in Durham (greeter/clock.py)
EXTRA = UK + " date +%F; cd ~/.config/g1-greeter 2>/dev/null && for f in today.csv facts.md learned.jsonl; do [ -f $f ] && echo \"== $f\" && cat $f && echo; done; true"


def shell(args) -> list:
    return ["ssh", "-S", os.path.expanduser(args.socket), "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", args.host]


def ask(args, command: str, data: bytes = b"") -> bytes:
    r = subprocess.run(shell(args) + [command], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        raise ConnectionError(r.stderr.decode(errors="replace").strip()[-300:] or "the robot said no (%d)" % r.returncode)
    return r.stdout


def new_files(listing: str, to: Path) -> list:
    """Paths (relative) that are not here yet or have grown. Nothing outside the folder is ever accepted."""
    out = []
    for line in listing.splitlines():
        size, _, name = line.partition(" ")
        path = PurePosixPath(name)
        if not size.isdigit() or not name or path.is_absolute() or ".." in path.parts:
            continue
        here = to / name
        if not here.is_file() or here.stat().st_size != int(size):
            out.append(name)
    return out


def fetch(args, to: Path) -> list:
    names = new_files(ask(args, LIST).decode("utf-8", "replace"), to)
    if names:
        to.mkdir(parents=True, exist_ok=True)
        p = subprocess.Popen(shell(args) + [TAKE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        threading.Thread(target=lambda: (p.stdin.write("\0".join(names).encode() + b"\0"), p.stdin.close()), daemon=True).start()
        wanted = set(names)
        with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
            for m in tar:
                name = str(PurePosixPath(m.name))
                if not m.isfile() or name not in wanted:
                    continue
                path = to / name
                path.parent.mkdir(parents=True, exist_ok=True)
                part = path.with_name(path.name + ".part")
                with open(part, "wb") as f:
                    src = tar.extractfile(m)
                    while True:
                        block = src.read(1 << 20)
                        if not block:
                            break
                        f.write(block)
                part.replace(path)
        p.wait()
    day, _, rest = ask(args, EXTRA).decode("utf-8", "replace").partition("\n")
    if (to / day).is_dir():  # what the robot was told that day belongs to its recordings
        for piece in rest.split("== ")[1:]:
            name, _, text = piece.partition("\n")
            if name in KEPT:
                (to / day / name).write_text(text)
    return names


def pages(names: list, to: Path) -> list:
    from greeter.day import report

    made = []
    for day in sorted({n.split("/")[0] for n in names}):
        if (to / day / "trace.jsonl").is_file():
            (to / day / "DAY.md").write_text(report(to / day))
            made.append(to / day / "DAY.md")
    return made


def ended(day: Path) -> dict:
    """Visits that are over: name -> one line."""
    from greeter.review import visits

    out = {}
    for v in visits(day):
        turns = sum(e["kind"] == "visitor" for e in v["events"])
        if v["end"]:
            out[v["name"]] = "%s: %d visitor turns, ended: %s. %s" % (v["name"], turns, v["end"], "; ".join(v["flags"]) or "no problems found")
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--host", default="unitree@192.168.123.164")
    p.add_argument("--socket", default="~/.ssh/cm-g1", help="the connection you opened")
    p.add_argument("--to", type=Path, default=REPO / "recordings")
    p.add_argument("--watch", type=float, default=0, metavar="S", help="look again every S seconds")
    args = p.parse_args(argv)
    told, down = set(), False
    while True:
        try:
            names = fetch(args, args.to)
            down = False
        except (ConnectionError, tarfile.TarError, OSError) as exc:
            if not args.watch:
                print("no connection to the robot: %s\nOpen it yourself first:\n  ssh -fNM -S %s -o ControlPersist=12h %s" % (exc, args.socket, args.host))
                return 1
            if not down:
                print("%s connection lost, trying again: %s" % (time.strftime("%H:%M:%S"), exc), flush=True)
            names, down = [], True
        for page in pages(names, args.to):
            if not args.watch:
                print("%d files copied, page: %s" % (len(names), page))
            for name, line in ended(page.parent).items():
                if args.watch and (page.parent, name) not in told:
                    print(line, flush=True)
                told.add((page.parent, name))
        if not args.watch:
            if not names:
                print("nothing new")
            if any(args.to.glob("*/trace.jsonl")):
                from greeter.mistakes import page as notebook

                (args.to / "MISTAKES.md").write_text(notebook(args.to), encoding="utf-8")
                print("notebook of mistakes: %s" % (args.to / "MISTAKES.md"))
            return 0
        time.sleep(args.watch)


if __name__ == "__main__":
    sys.exit(main())
