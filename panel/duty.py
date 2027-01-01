"""The light for the person on duty at the Open Day: is everything working, and if not, what do I do?

``light`` turns what the laptop and the robot know into one colour and one sentence. ``Phone`` shows the same light on a phone in the
same Wi-Fi: only while somebody has switched it on, only with its code, only to look at. It never shows a picture or a word of a visitor."""
import hmac, json, secrets, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STILL, SILENT, STARTS, LOW, EMPTY = 10, 15, 45, 25, 10   # seconds without a picture or sound; without an answer of the program; for its start; battery in percent
ON_LAPTOP = "Go to the laptop: "


def light(robot, job, health, age, internet=True):
    """job: dict(code, open, stopping, asked, since) of the running program. health: what the robot says (greeter/robot/liveview.py), age: how old that is in seconds.
    -> dict(colour: green | amber | red | off, title, todo)"""
    say = lambda colour, title, todo="": dict(colour=colour, title=title, todo=todo)
    if job is None: return say("off", "Not started", ON_LAPTOP + "click Start")
    if job["code"] is not None:
        if job["stopping"]: return say("off", "Stopped", "Somebody has stopped it at the laptop")
        return say("red", "It has stopped by itself", ON_LAPTOP + "do what it says, then start it again")
    if job["stopping"]: return say("off", "It is stopping", "It saves the recordings first. Leave the robot on")
    if robot is False: return say("red", "The robot does not answer", "Is the robot on? Is its cable in, at the robot and at the laptop?")
    if job["asked"]: return say("amber", "It needs an answer", ON_LAPTOP + "it asks something")
    if not job["open"]: return say("amber", "It is getting ready", "This takes some minutes. The laptop says what to do")
    if health is None or age > SILENT:
        if job["since"] < STARTS: return say("amber", "It is starting", "One moment")
        return say("red", "The robot's program does not answer", ON_LAPTOP + "click Stop, wait until it has finished, then start it again")
    ages, battery = health.get("ages") or {}, health.get("battery")
    starting = (health.get("up_s") or 0) < STARTS
    for what, title, todo in (("camera", "It sees nothing", "Push in the cable of the webcam, behind the robot's neck. It comes back by itself. Still red after a minute: stop it at the laptop and start it again"),
                              ("mic", "It hears nothing", "Push in the cable of the webcam, behind the robot's neck: the microphone is in it. It comes back by itself. Still red after a minute: stop it at the laptop and start it again")):
        if ages.get(what, 0 if starting else STILL + 1) > STILL: return say("red", title, todo)
    if isinstance(battery, (int, float)) and 0 < battery <= EMPTY:
        return say("red", "Battery almost empty: %d%%" % battery, "Let the robot sit or hang on the gantry now. Stop it at the laptop, then change the battery")
    if health.get("offline") and not health.get("again"): return say("red", "It cannot really answer", "It only says ready-made sentences. Is the internet on at the laptop? If yes: stop it and start it again, and call the person who looks after the robot")
    if health.get("offline") or (health.get("failures") or 0) >= 1: return say("amber", "The last answer did not work", "Look whether the next visitor gets an answer" + ("" if internet is not False else ". The laptop has no internet: join the Wi-Fi"))
    if isinstance(battery, (int, float)) and 0 < battery <= LOW: return say("amber", "Battery low: %d%%" % battery, "Get the next battery or the charger ready")
    return say("green", "All is well", "Somebody is talking with it" if health.get("state") in ("open", "converse", "close") else "It is waiting for visitors")


def address():
    """This laptop's address in the Wi-Fi, or None. Nothing is sent. Never the robot's cable."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try: s.connect(("1.1.1.1", 80)); a = s.getsockname()[0]
        except OSError: return None
    return None if a.startswith(("192.168.123.", "127.")) else a


class Phone:
    """A page of its own, apart from the control page: whoever reaches it can start, stop or change nothing."""

    def __init__(self, now, host, port=8791):
        self.now, self.host, self.tickets, self.wrong, self.lock = now, host, set(), 0, threading.Lock()
        self.new_code(); phone = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10

            def log_message(self, *a): pass

            def send(self, code, kind, body, *more):
                body = body.encode(); self.send_response(code)
                for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer")) + more: self.send_header(k, v)
                self.end_headers(); self.wfile.write(body)

            def known(self): return any(hmac.compare_digest(c.strip().encode(), ("g1=" + t).encode()) for c in (self.headers.get("Cookie") or "").split(";") for t in list(phone.tickets))

            def do_GET(self):
                if self.path == "/": return self.send(200, "text/html; charset=utf-8", PAGE)
                if self.path != "/light": return self.send(404, "text/plain", "no")
                if not self.known(): return self.send(403, "application/json", "{}")
                self.send(200, "application/json", json.dumps(phone.now()))

            def do_POST(self):
                try: size = int(self.headers.get("Content-Length") or 0)
                except ValueError: size = -1
                if self.path != "/code" or not 0 < size <= 40: return self.send(403, "application/json", "{}")
                ticket = phone.enter(self.rfile.read(size).decode("ascii", "replace").strip())
                if not ticket: return self.send(403, "application/json", "{}")
                self.send(200, "application/json", "{}", ("Set-Cookie", "g1=%s; HttpOnly; SameSite=Strict; Path=/" % ticket))

        self.server = ThreadingHTTPServer((host, port), Handler); self.server.daemon_threads = True
        self.url = "http://%s:%d" % (host, self.server.server_port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def new_code(self): self.code, self.wrong = "%06d" % secrets.randbelow(10 ** 6), 0

    def enter(self, code):
        with self.lock:
            if hmac.compare_digest(code.encode(), self.code.encode()):
                ticket = secrets.token_urlsafe(24); self.tickets.add(ticket); return ticket
            self.wrong += 1
            if self.wrong >= 10: self.new_code()   # nobody can try them all; the laptop shows the new one
            return None

    def close(self): self.server.shutdown(); self.server.server_close()


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>G1 robot</title><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="dark"><style>
*{box-sizing:border-box}html,body{height:100%}body{margin:0;background:#0b0c0e;color:#f3f2ee;font:400 20px/1.4 system-ui,sans-serif;display:grid;align-content:center;justify-items:center;text-align:center;padding:28px;gap:26px}[hidden]{display:none!important}
i{width:min(52vw,40vh);aspect-ratio:1;border-radius:50%;background:#3a3d42;transition:background .4s}i.green{background:#62d394}i.amber{background:#ffb547}i.red{background:#ff6f61;animation:b .8s infinite alternate}@keyframes b{to{opacity:.45}}
h1{font-size:34px;line-height:1.1;margin:0;font-weight:600}p{margin:0;color:#c6c8cc;max-width:24em}small{color:#8d9096;font-size:16px}input,button{font:inherit;height:60px;border-radius:99px;border:1px solid #ffffff5c;background:#15171a;color:inherit;text-align:center;width:240px;font-size:26px}button{background:#f3f2ee;color:#0b0c0e;font-weight:600;font-size:20px}form{display:grid;gap:16px;justify-items:center}
@media(prefers-reduced-motion:reduce){i.red{animation:none}}</style></head><body>
<form hidden><h1>G1 robot</h1><p id="ask">Type the code that the laptop shows</p><input inputmode="numeric" maxlength="6" autocomplete="off" aria-label="Code"><button>OK</button></form>
<main hidden style="display:grid;gap:26px;justify-items:center"><i></i><h1 id="t"></h1><p id="d"></p><small id="f"></small></main>
<script>
const $=s=>document.querySelector(s);let missed=0;
function show(l){$("main").hidden=false;$("form").hidden=true;$("i").className=l.colour;$("#t").textContent=l.title;$("#d").textContent=l.todo;$("#f").textContent=l.battery?"Battery "+Math.round(l.battery)+"%":""}
async function look(){const c=new AbortController(),t=setTimeout(()=>c.abort(),5000);try{const r=await fetch("/light",{signal:c.signal});missed=0;if(r.status==403){$("main").hidden=true;$("form").hidden=false;return}show(await r.json())}catch(e){if(++missed>1)show({colour:"amber",title:"This phone has lost the laptop",todo:"Is the phone in the same Wi-Fi? Is the laptop open? Go and look at the robot"})}finally{clearTimeout(t)}}
$("form").onsubmit=async e=>{e.preventDefault();try{const r=await fetch("/code",{method:"POST",body:$("input").value});$("input").value="";if(!r.ok)$("#ask").textContent="That was not the code. The laptop shows it";else look()}catch(e){$("#ask").textContent="The laptop does not answer"}};
look();setInterval(()=>{if($("form").hidden&&!document.hidden)look()},3000);document.onvisibilitychange=()=>{if(!document.hidden&&$("form").hidden)look()};
</script></body></html>"""
