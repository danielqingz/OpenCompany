"""Native window with a private, per-launch loopback port."""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import webbrowser
from urllib.request import ProxyHandler, build_opener

import certifi
import webview

from opencompany.server import local_server


def data_dir():
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ["LOCALAPPDATA"])
    root = base / "OpenCompany"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


def launch(root, smoke=False, ui_test=False, browser=False):
    with local_server(root / "company.sqlite3", port=0) as server:
        url = "http://" + server.local_host + "/"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            if smoke:
                client = build_opener(ProxyHandler({}))
                for path, expected in [("", b'OpenCompany'), ("app.js", b'function render'),
                                       ("api/company", b'"run"'), ("api/platforms", b'openai')]:
                    with client.open(url + path, timeout=5) as res:
                        if expected not in res.read():
                            raise RuntimeError(path)
                return
            if browser:
                print(f"OpenCompany  {url}   Ctrl+C 退出", flush=True)
                webbrowser.open(url)
                try:
                    thread.join()
                except KeyboardInterrupt:
                    return
            webview.settings["ALLOW_DOWNLOADS"] = True
            win = webview.create_window("OpenCompany", url, width=1160, height=820,
                                        min_size=(760, 560), background_color="#101114")

            closing = threading.Event()

            def finish():
                win.set_title("OpenCompany  正在等待模型返回，结算后自动退出")
                with server.company.cv:
                    server.company.cv.wait_for(lambda: not any(
                        t["status"] == "running" for t in server.company.state["tasks"]))
                win.destroy()

            def on_close():
                # Do not silently abandon a paid request. Pause dispatch and let it settle.
                company = server.company
                with company.cv:
                    if any(t["status"] == "running" for t in company.state["tasks"]):
                        if company.state["run"]["status"] == "running":
                            company.control("pause")
                        if not closing.is_set():
                            closing.set()
                            threading.Thread(target=finish, daemon=True).start()
                        return False
                return True

            win.events.closing += on_close
            passed = threading.Event()

            def verify():
                try:
                    for _ in range(60):
                        if win.evaluate_js("!!document.querySelector('#api select option') && !document.getElementById('launch').hidden"):
                            passed.set()
                            break
                        time.sleep(.2)
                finally:
                    win.destroy()

            webview.start(verify if ui_test else None, private_mode=True)
            if ui_test and not passed.is_set():
                raise RuntimeError("Desktop UI failed to load")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    if "--smoke" in sys.argv or "--ui-test" in sys.argv:
        with tempfile.TemporaryDirectory() as directory:
            launch(Path(directory), "--smoke" in sys.argv, "--ui-test" in sys.argv)
    else:
        try:
            launch(data_dir(), browser="--browser" in sys.argv)
        except SystemExit as error:
            if "Another OpenCompany" not in str(error):
                raise
            if "--browser" in sys.argv:
                raise SystemExit("OpenCompany 已打开，请先关闭原窗口。")
            webview.create_window("OpenCompany", html='<body style="background:#191b20;color:white;padding:32px">OpenCompany 已打开，请切换到原窗口。</body>',
                                  width=400, height=180)
            webview.start()
