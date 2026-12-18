"""Local, single-operator HTTP server. Run: python3 -m opencompany"""
import json
import os
import sys
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .provider import catalog
from .runtime import Company

#############
if os.name == "nt":
    import msvcrt # Supports Win
else:
    import fcntl

HOST = "127.0.0.1:8741"
ROOT = Path(__file__).parent
FILES = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
         "/theme.css": ("theme.css", "text/css"),
         "/app.js": ("app.js", "application/javascript"),
         "/office.js": ("office.js", "application/javascript"),
         "/flow.js": ("flow.js", "application/javascript")}


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # The page polls every couple of seconds. Print only actions and failures.
        if self.command != "GET" or str(code) >= "400":
            super().log_request(code, size)

    def reply(self, code, data, mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        self.wfile.write(data.encode())

    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.reply(404, "{}")
        name = self.path.split("?", 1)[0]
        if name == "/api/company":
            return self.reply(200, json.dumps(self.server.company.snapshot()))
        if name == "/api/rules":
            return self.reply(200, json.dumps(self.server.company.rules_view()))
        if name == "/api/platforms":
            return self.reply(200, json.dumps(catalog()))
        if name == "/api/history":
            return self.reply(200, json.dumps(self.server.company.history()))
        if name.startswith("/api/history/") and name.split("/")[-1]:
            result = self.server.company.history(name.split("/")[-1])
            return self.reply(200 if result else 404, json.dumps(result or {}))
        if name not in FILES:
            return self.reply(404, "{}")
        filename, mime = FILES[name]
        self.reply(200, (ROOT / "web" / filename).read_text(encoding="utf8"), mime)

    def do_POST(self):
        if (self.headers.get("Host") != HOST or self.headers.get("Origin") != "http://"+HOST
                or self.headers.get("Content-Type") != "application/json"):
            return self.reply(403,'{"error":"只接受本机同源请求"}')
        custom = {"base_url", "model", "input_price", "output_price"}
        routes = {"/api/company/start": ("start", {"budget"}, {"goal", "mission", "materials", "tools", "effort", "key", "staffing", "platform", "office", "connections", "team_size", "confirm_team", "company_name"} | custom),
                  "/api/company/materials": ("materials", {"uploads"}, set()),
                  "/api/company/goals": ("goals", set(), {"mission", "goal", "backlog"}),
                  "/api/company/next": ("advance", set(), {"goal", "budget"}),
                  "/api/rules": ("rules", set(), {"rules", "reset"}),
                  "/api/company/rename": ("rename", {"run_id", "company_name"}, set()),
                  "/api/company/connect": ("connect", {"platform"}, {"key"} | custom),
                  "/api/company/staff": ("staff", {"action"}, {"id_", "name", "department", "tier",
                                                               "provider", "instruction"}),
                  "/api/company/control": ("control", {"action"}, {"key", "keys"}),
                  "/api/company/decision": ("decide", {"id_", "approve"}, {"comment", "custom"})}
        if self.path not in routes:
            return self.reply(404, "{}")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            # Material arrives base64-encoded with a new company or on its own. Everything else is small.
            limit = 12_000_000 if self.path in ("/api/company/start", "/api/company/materials") else 30000
            if not 0 < size <= limit or self.headers.get("Transfer-Encoding"):
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
            method, required, optional = routes[self.path]
            if "id" in data and "id_" not in data:
                data["id_"] = data.pop("id")
            if not required <= data.keys() <= required | optional:
                raise ValueError
        except (ValueError, UnicodeError):
            return self.reply(400, '{"error":"请求格式无效"}')
        try:
            getattr(self.server.company, method)(**data)
        except ValueError as exc:
            return self.reply(409, json.dumps({"error": str(exc)}))
        except TypeError:
            return self.reply(400, '{"error":"请求格式无效"}')
        return self.reply(200, '{"ok":true}')


def main():
    # Prevent two schedulers writing the same database.
    db = os.environ.get("COMPANY_DB", str(ROOT.parent / "company.sqlite3"))
    with os.fdopen(os.open(db+".lock", os.O_CREAT | os.O_RDWR, 0o600), "a") as lock:
        try:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        except BlockingIOError:
            raise SystemExit("Another OpenCompany server is using this database")

        except OSError as exc:
            if os.name == "nt" and exc.errno == errno.EACCES:
                raise SystemExit("Another OpenCompany server is using this database")
            raise
        with ThreadingHTTPServer(("127.0.0.1", 8741), Handler) as server:
            server.company = Company(db)
            print("OpenCompany • http://"+HOST, flush=True)
            if "--open" in sys.argv:
                webbrowser.open("http://" + HOST + "/")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("OpenCompany 已停止。")
