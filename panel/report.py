"""The button "Report a problem": one text file on the Desktop with all that is needed to find a fault, so that nobody has to describe it.

It holds the whole text of the program, also what was said, but no picture and no sound. Keys are masked. It is not sent anywhere."""
import json, os, platform, re, shutil, subprocess, tempfile, time
from pathlib import Path

KEY = re.compile(r"\b(sk-[\w-]{6})[\w-]{8,}|\b(AIza[\w-]{4})[\w-]{20,}|\b(gh[pousr]_\w{4})\w{20,}|\b(github_pat_\w{4})\w{20,}")
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
FIRST, LAST, FAULTS = 80, 1500, 120   # lines: how it was started, what happened before the click, and faults from the part between that is left out
FAULT = re.compile(r"unavailable|failed|error|traceback|exception|disconnect|refused|timed? ?out|no answer|switching to", re.I)
SAME = re.compile(r"\d+(\.\d+)?")   # a line that differs from the one before only in its numbers (time, battery) says the same


def mask(text): return KEY.sub(lambda m: next(g for g in m.groups() if g) + "...", text)


def run(*cmd):
    try: return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, universal_newlines=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError): return ""


def program(folder):
    """Which version, and is anything changed by hand?"""
    say = run("git", "-C", str(folder), "log", "-1", "--format=%h of %cd, %s", "--date=format:%d %b %Y %H:%M"); changed = run("git", "-C", str(folder), "status", "--short", "-uno")
    return (say or "not known") + (" | changed by hand: " + ", ".join(l.split()[-1] for l in changed.splitlines()[:12]) if changed else "")


def laptop():
    try: name = re.search(r'PRETTY_NAME="?([^"\n]+)', Path("/etc/os-release").read_text())[1]
    except (OSError, TypeError): name = platform.platform()
    try: free = "%.0f GB free" % (shutil.disk_usage(str(Path.home())).free / 1e9)
    except OSError: free = "disk not known"
    return "%s, Python %s, %s" % (name, platform.python_version(), free)


def cut(lines, last=LAST):
    """Lines that say the same, again and again = the first and the last of them; of a very long text the beginning, the faults and the end."""
    out = []   # [key, first, last, how many]
    for l in lines:
        l = ANSI.sub("", l.rstrip()); key = SAME.sub("#", l)
        if out and out[-1][0] == key: out[-1][2] = l; out[-1][3] += 1
        elif l: out.append([key, l, l, 1])
    flat = []
    for key, a, b, n in out:
        if n < 4 and a != b: flat += [a] + (["   (one more like this)"] if n == 3 else []) + [b]   # few: nothing is gained by leaving them out
        else: flat += [a + ("   (%d times)" % n if n > 1 and a == b else "")] + (["   ... %d more like this, the last one:" % (n - 2), b] if a != b else [])
    if len(flat) <= FIRST + last: return flat
    gone = flat[FIRST:-last]; faults = [l for l in gone if FAULT.search(l)]
    some = faults if len(faults) <= FAULTS else faults[:FAULTS // 2] + ["   ... %d more ..." % (len(faults) - FAULTS)] + faults[-FAULTS // 2:]
    return flat[:FIRST] + ["", "... %d lines left out%s ..." % (len(gone), "; the faults among them:" if some else ""), ""] + some + ([""] if some else []) + flat[-last:]


def newest_log(folder=None):
    """Nothing has run since this page was opened: the last session of the robot's script. -> (name and time, lines)"""
    logs = sorted((folder or Path.home() / "g1-session-logs").glob("session-*.log"), key=lambda p: p.stat().st_mtime)
    return ("%s, last written %s" % (logs[-1].name, moment(logs[-1].stat().st_mtime)), logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()) if logs else (None, [])


def moment(t): return time.strftime("%a %d %b %H:%M:%S", time.localtime(t))


def desktop():
    d = Path(run("xdg-user-dir", "DESKTOP") or Path.home() / "Desktop")
    return d if d.is_dir() else Path.home()


def write(words, facts, texts, where=None):
    """facts: [name, value] in the order in which they help. texts: [heading, lines]. -> the file. If the Desktop cannot be written: the home folder, then the one for temporary files."""
    now = time.localtime(); line = lambda k, v: "%-22s %s" % (k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
    text = ["G1 PROBLEM REPORT, %s" % time.strftime("%A %d %B %Y, %H:%M:%S", now), "", "What the person saw:   " + (" ".join(words.split())[:1000] or "(nothing written)"), ""]
    text += [line(k, v) for k, v in facts if v not in (None, "", [], {})]
    for heading, lines in texts: text += ["", "=" * 30 + " " + heading + " " + "=" * 30, ""] + (lines or ["(it has printed nothing)"])
    wrong = None
    for folder in [where] if where else [desktop(), Path.home(), Path(tempfile.gettempdir())]:
        to = folder / time.strftime("G1 problem %Y-%m-%d %H.%M.%S.txt", now); part = to.with_suffix(".part")
        try: part.write_text(mask("\n".join(text)) + "\n", encoding="utf-8"); os.replace(str(part), str(to)); return to
        except OSError as e:
            wrong = e
            try: part.unlink()
            except OSError: pass
    raise wrong
