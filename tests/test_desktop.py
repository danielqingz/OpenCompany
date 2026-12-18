import json
import os
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from opencompany.server import local_models, local_server


class DesktopTest(unittest.TestCase):
    @patch("opencompany.server.HTTPConnection")
    def test_local_discovery(self, http):
        conn = http.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"models": [
            {"name": name} for name in ["small:3b", "../ bad", "model:cloud", "test-cloud", "x/y"]
        ]}).encode()
        self.assertEqual(local_models(), ["small:3b", "x/y"])
        http.assert_called_once_with("127.0.0.1", 11434, timeout=0.7)
        conn.request.assert_called_once_with("GET", "/api/tags")
        response.status = 302
        self.assertEqual(local_models(), [])
        conn.request.side_effect = TimeoutError()
        self.assertEqual(local_models(), [])

    @unittest.skipIf(os.getenv("OPENCOMPANY_TEST_NO_LISTEN") == "1", "TCP disabled")
    def test_private_port(self):
        client = build_opener(ProxyHandler({}))
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "local.db"
            with local_server(db, port=0) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = "http://" + server.local_host
                    with client.open(url, timeout=3) as page:
                        self.assertIn(b'id="templates"', page.read())
                    with self.assertRaises(HTTPError) as err:
                        client.open(Request(url, headers={"Host": "example.org"}), timeout=3)
                    self.assertEqual(err.exception.code, 404)
                    for origin, status in [(url, 200), ("https://example.org", 403)]:
                        req = Request(url + "/api/rules", b'{"reset":["plan"]}',
                                      {"Content-Type": "application/json", "Origin": origin})
                        try:
                            with client.open(req, timeout=3) as res:
                                self.assertEqual(res.status, status)
                        except HTTPError as error:
                            self.assertEqual(error.code, status)
                    with self.assertRaises(SystemExit):
                        with local_server(db, port=0):
                            self.fail("second writer acquired the database")
                finally:
                    server.shutdown()
                    thread.join()
