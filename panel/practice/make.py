"""The control page on a Mac, with a folder in place of the robot (the same one as in tests/test_session.py): make.py FOLDER PANEL_PORT LIVE_PORT VERSION DATE"""
import json
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
folder, port, live, version, date = sys.argv[1:]
lab, home = Path(folder), Path.home()
assert not lab.exists(), lab
fake = types.ModuleType("pytest")  # the stand-ins are those of the tests; pytest itself is not needed
fake.fixture = lambda f=None, **k: f if f else (lambda g: g)
fake.mark = type("Mark", (), {"__getattr__": lambda self, name: lambda *a, **k: lambda f: f})()
sys.modules["pytest"] = fake
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO))
import tests.test_session as t  # noqa: E402


class Env:
    setenv = staticmethod(os.environ.__setitem__)


lab.mkdir()
t.lab(lab, Env)
shutil.copytree(str(REPO / "panel"), str(lab / "Unitree/panel"), ignore=shutil.ignore_patterns("__pycache__"))
page = lab / "Unitree/panel/page.html"
text = page.read_text(encoding="utf-8")
assert text.count("Robot connected") == 1
page.write_text(text.replace("Robot connected", "Practice, version of " + date), encoding="utf-8")  # nobody should take it for the real one
(lab / "version").write_text(version + "\n")
t.program(lab / "bin/git", "#!/bin/bash\n[[ $* == *fetch* || $* == *pull* ]] && [[ -s $LAB/../wrong ]] && { cat $LAB/../wrong; exit 1; }\n[[ $* == *log* ]] && cat $LAB/version\n[[ $* == *rev-list* ]] && echo 0\n[[ $* == *pull* ]] && echo Already up to date.\nexit 0\n")
# three programs of the Mac that want other words than those of Ubuntu
t.program(lab / "bin/sed", "#!/bin/bash\nif [[ $1 == -i ]]; then shift; exec /usr/bin/sed -i '' \"$@\"; fi\nexec /usr/bin/sed \"$@\"\n")
t.program(lab / "bin/tar", "#!/bin/bash\na=()\nfor x; do [[ $x == --warning=* ]] || a+=(\"$x\"); done\nexec /usr/bin/tar \"${a[@]}\"\n")
t.program(lab / "bin/find", (HERE / "find.sh").read_text())
(lab / "views.txt").write_text("tilt-up good")
if (home / "Desktop").is_dir():
    (lab / "laptop/Desktop").symlink_to(home / "Desktop")  # "Report a problem" puts its file where the person looks
study = next((p for p in home.glob("Desktop/*/*/practise.command")), None) or next((p for p in home.glob("*/practise.command")), None)
if study:  # the practice of the study: in Terminal, because that may use the microphone. env -i: a Terminal that starts now would keep the ports and folders of this practice
    (lab / "laptop/study").mkdir()
    say = "echo '>>> done: The practice opens in a new page | Terminal opens too: leave it open until you have finished'"
    (lab / "laptop/study/g1-panel.json").write_text(json.dumps(dict(title="Study", text="Practise one group with this Mac's own microphone", items=[
        dict(title="Practise", text="A whole group without robot, equipment or people. Records nothing", run=["/usr/bin/env", "-i", "HOME=%s" % home, "PATH=/usr/bin:/bin:/usr/sbin:/sbin", "bash", "-c", '/usr/bin/open "$0" && ' + say, str(study)])])))
os.environ.update(G1_PANEL_PORT=port, G1_ROBOT="127.0.0.1", G1_LIVE_PORT=live, G1_PRACTICE_VERSION="on a Mac. Robot, battery and camera are stand-ins. Version %s of %s" % (version, date))
subprocess.Popen([sys.executable, str(HERE / "live.py"), live], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
subprocess.run(["bash", str(lab / "Unitree/panel/open.sh"), "--quiet"], check=True, timeout=30)
print("ready", port, version)
