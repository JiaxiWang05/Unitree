#!/usr/bin/env python3
"""The same recordings on the lab laptop and on the Mac, through the private GitHub repository.

    python3 scripts/logs.py push     lab laptop: robot-session.sh does it at the end of every session
    python3 scripts/logs.py pull     Mac: greeter.learn does it first

They are kept on a branch of their own ("logs"), apart from the program. Words, tables and session logs go first, then sound
(as FLAC, without loss) and pictures. Video stays on the laptop: too large. Nothing is sent unless GitHub says that the repository
is private. Without internet nothing is lost: the next push sends everything that is missing.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BRANCH = "logs"
TEXT = {".jsonl", ".csv", ".md", ".log", ".txt"}
MEDIA = {".wav", ".jpg"}
LIMIT = 95 * 1000 * 1000   # GitHub refuses files of 100 MB
WHO = ["-c", "user.name=Jiaxi Wang", "-c", "user.email=125281693+JiaxiWang05@users.noreply.github.com"]


class Problem(RuntimeError):
    pass


def git(*args: str, at: Path, fine: bool = False) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    key = subprocess.run(["git", "-C", str(REPO), "config", "core.sshCommand"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode().strip()
    if key:
        env["GIT_SSH_COMMAND"] = key
    r = subprocess.run(["git", "-C", str(at)] + WHO + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if r.returncode and not fine:
        raise Problem("git %s: %s" % (args[0], r.stderr.decode(errors="replace").strip()[-300:]))
    return r.stdout.decode(errors="replace").strip() if not r.returncode else ""


def must_be_private(url: str) -> None:
    """A stranger must not be able to see it. No clear answer counts as public."""
    m = re.search(r"github\.com(?::\d+)?[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    if not m:
        raise Problem("not a GitHub address: %s" % (url or "none"))
    try:
        urllib.request.urlopen(urllib.request.Request("https://api.github.com/repos/" + m.group(1), headers={"User-Agent": "logs"}), timeout=15).close()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return
        raise Problem("could not make sure that the repository is private (HTTP %d); nothing sent" % exc.code)
    except OSError as exc:
        raise Problem("no internet (%s)" % exc)
    raise Problem("the repository is PUBLIC: no voices are sent")


def ready(store: Path, url: str) -> None:
    """``store`` holds the newest state of the branch; made if there is none yet."""
    if not (store / ".git").is_dir():
        store.mkdir(parents=True, exist_ok=True)
        git("init", "-q", at=store)
        git("remote", "add", "origin", url, at=store)
        git("symbolic-ref", "HEAD", "refs/heads/" + BRANCH, at=store)
    git("remote", "set-url", "origin", url, at=store)
    if git("ls-remote", "--heads", "origin", BRANCH, at=store):
        git("fetch", "-q", "--depth", "1", "origin", BRANCH, at=store)
        git("reset", "-q", "--hard", "FETCH_HEAD", at=store)


def sizes(store: Path) -> dict:
    """sizes.json: how long each WAV was that is kept as FLAC. (Git does not keep the times of files, so they tell nothing.)"""
    try:
        return json.loads((store / "sizes.json").read_text())
    except (OSError, ValueError):
        return {}


def same(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and filecmp.cmp(str(a), str(b), shallow=False)


def put(src: Path, dest: Path) -> None:
    """A copy, or the same sound as FLAC or WAV. Never half a file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name("part-" + dest.name)
    if src.suffix == dest.suffix:
        shutil.copyfile(str(src), str(part))
    else:
        if shutil.which("ffmpeg"):
            command = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-bitexact", str(part)]
        else:
            command = ["flac", "-s", "-f"] + (["-d"] if src.suffix == ".flac" else []) + ["-o", str(part), str(src)]
        r = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if r.returncode:
            if part.exists():
                part.unlink()
            raise Problem("sound could not be changed: %s" % r.stderr.decode(errors="replace")[-200:])
    part.replace(dest)


def save(store: Path, what: str) -> bool:
    git("add", "-A", at=store)
    if not git("status", "--porcelain", at=store):
        return False
    git("commit", "-q", "-m", what, at=store)
    git("push", "-q", "origin", "HEAD:refs/heads/" + BRANCH, at=store)
    return True


def push(recordings: Path, sessions: Path, store: Path) -> str:
    files = [(f, Path("recordings") / f.relative_to(recordings)) for f in sorted(recordings.rglob("*")) if f.is_file()]
    files += [(f, Path("sessions") / f.name) for f in sorted(sessions.glob("*")) if f.is_file() and f.suffix in TEXT]
    known = sizes(store)
    flac, left, sent = bool(shutil.which("ffmpeg") or shutil.which("flac")), [], []
    for kinds, what in ((TEXT, "words"), (MEDIA, "sound and pictures")):
        for src, name in files:
            if src.suffix not in kinds:
                continue
            plain, packed, size = store / name, (store / name).with_suffix(".flac"), src.stat().st_size
            dest = packed if src.suffix == ".wav" and flac else plain
            if size == 0 or same(src, plain) or (src.suffix == ".wav" and packed.is_file() and known.get(str(name)) == size):
                continue
            try:
                put(src, dest)
            except Problem:   # a recording cut short: as it is
                dest = plain
                put(src, dest)
            if src.suffix == ".wav":   # one of the two, never both
                other = plain if dest == packed else packed
                if other.is_file():
                    other.unlink()
                known[str(name)] = size
            if dest.stat().st_size > LIMIT:
                dest.unlink()
                left.append(name.name)
        (store / "sizes.json").write_text(json.dumps(known, indent=0, sort_keys=True))
        if save(store, what):
            sent.append(what)
    return "%s%s" % ("sent: " + ", ".join(sent) if sent else "nothing new", "; too large, only here: " + ", ".join(left) if left else "")


def pull(recordings: Path, sessions: Path, store: Path) -> str:
    n, known = 0, sizes(store)
    for top, to in (("recordings", recordings), ("sessions", sessions)):
        for src in sorted((store / top).rglob("*")):
            if src.is_file():
                dest = to / src.relative_to(store / top)
                if src.suffix == ".flac":
                    dest = dest.with_suffix(".wav")
                    new = not dest.is_file() or dest.stat().st_size != known.get(str(Path(top) / dest.relative_to(to)))
                else:
                    new = not same(src, dest)
                if new:
                    put(src, dest)
                    n += 1
    return "%d files new" % n


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("way", choices=("push", "pull"))
    p.add_argument("--recordings", type=Path, default=REPO / "recordings")
    p.add_argument("--sessions", type=Path, default=Path.home() / "g1-session-logs")
    p.add_argument("--store", type=Path, default=Path.home() / ".g1-logs")
    args = p.parse_args(argv)
    try:
        url = git("remote", "get-url", "origin", at=REPO)
        must_be_private(url)
        ready(args.store, url)
        print("recordings: " + (push if args.way == "push" else pull)(args.recordings, args.sessions, args.store))
        return 0
    except (Problem, OSError) as exc:
        print("recordings not %s: %s" % ("sent" if args.way == "push" else "fetched", exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
