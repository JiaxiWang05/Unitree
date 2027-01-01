"""The day before the Open Day: seven small tests, one at a time, beside the light. What the laptop can see for itself it ticks by itself.
Each test: title, what to do, `seen` (does the laptop see that it worked?), and the words on the buttons (None = no button)."""
import json, time

RED = ("It sees nothing", "It hears nothing")
TESTS = [
    dict(name="The light is green", title="Wait for the green light", todo="It goes on by itself", seen=lambda l, phone: l["colour"] == "green", yes=None, no="It stays amber or red"),
    dict(name="It answers", title="Ask the robot something", todo="Stand 1 m in front of it and look at it. When its head light is green, say: \"Where is the toilet?\"", seen=None, yes="It answered", no="It did not"),
    dict(name="A loose cable is noticed", title="Pull out the webcam's cable", todo="One person holds the remote. Another pulls the plug behind the robot's neck. The light here must turn red in about 15 seconds", seen=lambda l, phone: l["title"] in RED, yes=None, no="It does not turn red"),
    dict(name="It works again afterwards", title="Push the cable in again", todo="The light must turn green again. Give it one minute", seen=lambda l, phone: l["colour"] == "green", yes=None, no="It stays red"),
    dict(name="The light on a phone", title="Open the light on a phone", todo="The laptop shows an address and a code. Use the Wi-Fi of the Open Day", seen=lambda l, phone: phone, yes=None, no="It does not open", skip="We need no phone"),
    dict(name="The person on duty knows what to do", title="Show the person on duty", todo="L2 + B on the remote: it goes soft and falls, so hold it first. How to change the battery. The robot's password. Whom to call", seen=None, yes="They know it all", no="Not yet"),
    dict(name="It stops and saves", title="Click Stop, twice", todo="Top right. Then wait until it has saved everything", seen=None, yes=None, no=None),
]
HELP = {   # what to do about a test that did not work
    "The light is green": "Do what the light says, then try again", "It answers": "Is the internet on? Was its head light green when you spoke? Try again",
    "A loose cable is noticed": "The light cannot be trusted. Tell the person who looks after the program", "It works again afterwards": "Stop, start again. If a cable comes loose on the day, do the same",
    "The light on a phone": "This Wi-Fi or the laptop's firewall blocks it. Look at the laptop instead", "The person on duty knows what to do": "Show them before the doors open", "It stops and saves": "Start once more and click Stop twice"}


class Trial:
    def __init__(self): self.results, self.since = [], time.time()   # results: [name, "ok" | "no" | "skip"]

    def test(self): return TESTS[len(self.results)] if len(self.results) < len(TESTS) else None

    def put(self, what): self.results.append([self.test()["name"], what]); self.since = time.time()

    def look(self, light, phone):
        """-> True when a test has just been ticked. Never two at once: each can be read."""
        t = self.test()
        if t and t["seen"] and time.time() - self.since > 3 and t["seen"](light, phone): self.put("ok"); return True
        return False

    def answer(self, what):
        t = self.test()
        if not t or not t.get({"ok": "yes"}.get(what, what)): return "This test has no such button."
        self.put(what)

    def end(self, good):
        """The program has ended. good: stopped by a click, with everything saved. Tests that nobody came to stay open."""
        t = self.test()
        if t and t is TESTS[-1]: self.put("ok" if good else "no")
        elif t and not good: self.put("no")   # it broke down in this test

    def view(self):
        t = self.test()
        return dict(n=len(self.results) + 1, of=len(TESTS), test=t and {k: t.get(k) for k in ("title", "todo", "yes", "no", "skip")}, results=self.results)

    def summary(self):
        done = dict(self.results); rows = [[t["name"], done.get(t["name"], "open"), HELP[t["name"]] if done.get(t["name"]) == "no" else ""] for t in TESTS]
        return dict(day=time.strftime("%Y-%m-%d"), ready=all(r[1] in ("ok", "skip") for r in rows), rows=rows)


def load(path):
    try:
        d = json.loads(path.read_text()); return d if isinstance(d["rows"], list) and isinstance(d["day"], str) else None
    except (OSError, ValueError, KeyError, TypeError): return None
