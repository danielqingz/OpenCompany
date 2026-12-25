"""Local, single-operator HTTP server. Run: python3 -m opencompany"""
import argparse
import errno
import hashlib
import json
import re
from contextlib import contextmanager, closing
from http.client import HTTPConnection, HTTPException
import os
import sys
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .delivery import project_zip
from .provider import catalog
from .runtime import Company
from urllib.parse import parse_qs, urlsplit
from . import __version__, templates


if os.name == "nt":
    import msvcrt # Supports Win
else:
    import fcntl

HOST = "127.0.0.1:8741"
ROOT = Path(__file__).parent
FILES = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
         "/theme.css": ("theme.css", "text/css"),
         "/i18n.js": ("i18n.js", "application/javascript"),
         "/app.js": ("app.js", "application/javascript"),
         "/templates.js": ("templates.js", "application/javascript"),
         "/office.js": ("office.js", "application/javascript"),
         "/flow.js": ("flow.js", "application/javascript")}


def local_models():
    """Probe only the local Ollama listener. Never forward credentials or follow redirects."""
    try:
        with closing(HTTPConnection("127.0.0.1", 11434, timeout=0.7)) as conn:
            conn.request("GET", "/api/tags")
            response = conn.getresponse()
            if response.status != 200:
                return []
            models = json.loads(response.read(262144))["models"]
            return [m["name"] for m in models[:64] if isinstance(m, dict)
                    and isinstance(m.get("name"), str)
                    and re.fullmatch(r"[A-Za-z0-9._:/@-]{1,120}", m["name"])
                    and not m["name"].endswith("-cloud") and ":cloud" not in m["name"]]
    except (OSError, HTTPException, ValueError, TypeError, KeyError):
        return []


class Handler(BaseHTTPRequestHandler):
    @property
    def host(self):
        return getattr(self.server, "local_host", HOST)

    def log_request(self, code="-", size="-"):
        # The page polls every couple of seconds. Print only actions and failures.
        if self.command != "GET" or str(code) >= "400":
            super().log_request(code, size)

    def reply(self, code, data, mime="application/json", etag=None):
        self.send_response(code)
        if etag:
            self.send_header("ETag", etag)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy", "frame-src 'self'; object-src 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.end_headers()
        self.wfile.write(data.encode())

    def do_GET(self):
        name = self.path.split("?", 1)[0]
        lang = "en" if parse_qs(urlsplit(self.path).query).get("lang") == ["en"] else "zh"
        if self.headers.get("Host") != self.host:
            # People type localhost. Send the page itself to the one address the API accepts.
            if name == "/" and self.headers.get("Host") == "localhost:" + self.host.split(":")[1]:
                self.send_response(302)
                self.send_header("Location", "http://" + self.host + "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            return self.reply(404, "{}")
        if name == "/api/company":
            # The page polls this. When nothing changed, say so instead of sending every draft again.
            body = json.dumps(self.server.company.snapshot())
            tag = '"' + hashlib.sha256(body.encode()).hexdigest()[:32] + '"'
            if self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                self.send_header("ETag", tag)
                self.end_headers()
                return None
            return self.reply(200, body, etag=tag)
        if name == "/api/company/templates":
            return self.reply(200, json.dumps(templates.gallery(lang)))
        share = re.fullmatch(r"/api/company/templates/([0-9a-f]{32})", name)
        if share:
            state = self.server.company.history(share[1])
            if not state:
                return self.reply(404, '{"error":"未找到这家公司"}')
            try:
                return self.reply(200, json.dumps(templates.share_draft(state)))
            except ValueError as exc:
                return self.reply(409, json.dumps({"error": str(exc)}))
        if name == "/api/rules":
            return self.reply(200, json.dumps(self.server.company.rules_view(lang)))
        if name == "/api/company/local-models":
            return self.reply(200, json.dumps(local_models()))
        if name == "/api/platforms":
            return self.reply(200, json.dumps(catalog()))
        bundle = re.fullmatch(r"/api/project/([0-9a-f]{32})/([A-Za-z0-9_-]+)\.zip", name)
        if bundle:
            state = self.server.company.history(bundle[1])
            doc = next((d for d in (state or {}).get("artifacts", []) if d["task"] == bundle[2]), None)
            if not doc or not doc.get("files"):
                return self.reply(404, "{}")
            body = project_zip(doc["files"])
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="OpenCompany-v{doc["version"]}.zip"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)
        if name == "/api/history":
            return self.reply(200, json.dumps(self.server.company.history()))
        if name.startswith("/api/history/") and name.split("/")[-1]:
            result = self.server.company.history(name.split("/")[-1])
            return self.reply(200 if result else 404, json.dumps(result or {}))
        if name not in FILES:
            return self.reply(404, "{}")
        filename, mime = FILES[name]
        text = (ROOT / "web" / filename).read_text(encoding="utf8")
        chosen = self.server.company.language() if name == "/" else None
        if chosen:
            text = text.replace("<html ", f'<html data-lang="{chosen}" ', 1)
        self.reply(200, text, mime)

    def do_POST(self):
        if (self.headers.get("Host") != self.host or self.headers.get("Origin") != "http://"+self.host
                or self.headers.get("Content-Type") != "application/json"):
            return self.reply(403,'{"error":"只接受本机同源请求"}')
        custom = {"base_url", "model", "input_price", "output_price"}
        routes = {"/api/company/start": ("start", {"budget"}, {"goal", "mission", "delivery", "materials", "tools", "effort", "template", "lang", "key", "staffing", "platform", "office", "connections", "team_size", "confirm_team", "company_name"} | custom),
                  "/api/company/templates/validate": ("validate_template", {"template"}, set()),
                  "/api/company/materials": ("materials", {"uploads"}, set()),
                  "/api/company/goals": ("goals", set(), {"mission", "goal", "backlog"}),
                  "/api/company/next": ("advance", set(), {"goal", "budget", "delivery", "based_on"}),
                  "/api/company/assign": ("assign", {"id_", "member", "provider"}, set()),
                  "/api/settings": ("settings", {"lang"}, set()),
                  "/api/rules": ("rules", set(), {"rules", "reset", "token_limits"}),
                  "/api/company/rename": ("rename", {"run_id", "company_name"}, set()),
                  "/api/company/release": ("release", {"run_id", "attempt_id"}, set()),
                  "/api/company/delete": ("delete", {"run_id"}, set()),
                  "/api/company/connect": ("connect", {"platform"}, {"key"} | custom),
                  "/api/company/staff": ("staff", {"action"}, {"id_", "name", "department", "tier",
                                                               "provider", "instruction"}),
                  "/api/company/control": ("control", {"action"}, {"key", "keys", "run_id", "task_id", "attempt_id"}),
                  "/api/company/decision": ("decide", {"id_", "approve"}, {"comment", "custom", "preview"})}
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
        except (ValueError, UnicodeError, RecursionError):
            return self.reply(400, '{"error":"请求格式无效"}')
        try:
            if method == "validate_template":
                company = self.server.company
                with company.cv:
                    clean = templates.validate(data["template"], company.keys.values())
                return self.reply(200, json.dumps(clean))
            getattr(self.server.company, method)(**data)
        except ValueError as exc:
            return self.reply(409, json.dumps({"error": str(exc)}))
        except TypeError:
            return self.reply(400, '{"error":"请求格式无效"}')
        return self.reply(200, '{"ok":true}')


@contextmanager
def local_server(db, port=8741):
    # Keep the lock until the owning window or CLI exits.
    db = str(db)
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
        with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
            server.local_host = "127.0.0.1:" + str(server.server_port)
            server.company = Company(db)
            yield server


def data_dir():
    """Where an installed copy keeps its projects. The desktop app uses the same folder."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ["LOCALAPPDATA"])
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    root = base / "OpenCompany"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


def database():
    """COMPANY_DB wins. A source checkout keeps its database beside the code, as it always has."""
    if os.environ.get("COMPANY_DB"):
        return Path(os.environ["COMPANY_DB"])
    checkout = (ROOT.parent / "pyproject.toml").is_file()
    return (ROOT.parent if checkout else data_dir()) / "company.sqlite3"


def main():
    options = argparse.ArgumentParser(prog="opencompany", description="Your own AI company, on your own computer.")
    options.add_argument("--open", action="store_true", help="open the page in the default browser")
    options.add_argument("--port", type=int, default=8741, help="local port (default: %(default)s)")
    options.add_argument("--version", action="version", version="OpenCompany " + __version__)
    args = options.parse_args()
    try:
        serve(args)
    except OSError as error:
        if error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) not in (10013, 10048):
            raise
        raise SystemExit(f"Port {args.port} is in use. Try: opencompany --port {args.port + 1}") from None


def serve(args):
    with local_server(database(), args.port) as server:
        print("OpenCompany  http://" + server.local_host, flush=True)
        if args.open:
            webbrowser.open("http://" + server.local_host + "/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("OpenCompany 已停止。")
