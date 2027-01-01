"""In place of the robot's live page, for the practice on a Mac: a sentence, and the answers of a robot that is well."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = "<meta charset=utf-8><body style='background:#234;color:#fff;font:32px sans-serif;padding:3em'>Practice on the Mac: no robot is connected.<br><br>With the real G1, its cameras appear here."
WELL = json.dumps(dict(state="idle", visits=0, failures=0, offline=False, again=False, battery=80, up_s=100, ages=dict(camera=0.1, mic=0.1)))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        well = self.path == "/health"
        body = (WELL if well else PAGE).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if well else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
