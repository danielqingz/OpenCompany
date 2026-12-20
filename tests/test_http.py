"""Exercise the actual HTTP handler in memory, including hosts with no TCP listener."""
import json
import unittest
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from opencompany.runtime import Company
from opencompany.server import HOST, Handler


class RouteTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.provider = Mock(side_effect=AssertionError("Unexpected provider"))
        self.company = Company(Path(directory.name) / "test.db", self.provider, background=False)
        self.addCleanup(self.provider.assert_not_called)

    def request(self, path, data=None, origin="http://" + HOST, expected=200):
        payload = b"" if data is None else json.dumps(data).encode()
        method = "GET" if data is None else "POST"
        headers = (f"{method} {path} HTTP/1.1\r\nHost: {HOST}\r\nOrigin: {origin}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n\r\n")
        sent = BytesIO()
        wire = SimpleNamespace(makefile=lambda *_: BytesIO(headers.encode()+payload), sendall=sent.write)
        with patch.object(Handler, "log_message"):
            Handler(wire, ("127.0.0.1", 1234), SimpleNamespace(company=self.company))
        response = HTTPResponse(SimpleNamespace(makefile=lambda *_: BytesIO(sent.getvalue())))
        response.begin()
        self.assertEqual(response.status, expected)
        body = response.read()
        return json.loads(body) if path.startswith("/api/") else body

    def test_template_gallery_preview_and_export(self):
        self.assertIn(b"/templates.js", self.request("/"))
        self.assertIn(b"import-team", self.request("/templates.js"))
        path = "/api/company/templates"
        t = self.request(path)[0]
        self.assertEqual(self.request(path+"/validate", dict(template=t)), t)
        self.request(path+"/validate", dict(template=dict(t, connections=[])), expected=409)
        self.request(path+"/validate", dict(template=t), origin="https://untrusted.example", expected=403)
        self.request(path+"/"+"0"*32, expected=404)
        self.request("/api/company/start", dict(template=t, goal="Private goal", budget="1", key="dummy-test-key"))
        self.company.tick()
        run = self.company.state["run"]
        self.assertEqual(self.request(path+"/"+run["id"]), t)
        self.assertEqual(run["spent"], 0)

    def test_legacy_sample_history_without_new_launch(self):
        self.assertIn(b"/app.js", self.request("/"))
        self.assertIn(b"/theme.css", self.request("/"))
        self.assertIn(b"--teal", self.request("/theme.css"))
        self.assertIn(b"/office.js", self.request("/"))
        self.assertIn(b"PixelOffice", self.request("/office.js"))
        self.request("/demo", expected=404)
        self.request("/api/company/sample", {}, origin="https://untrusted.example", expected=403)
        self.request("/api/company/sample", {}, expected=404)
        self.assertNotIn(b'id="sample"', self.request("/"))
        self.company.sample()  # Compatibility for projects already on disk.
        for kind, approve in (("team", True), ("direction", False), ("design", True),
                              ("hire", True), ("external_spend", False), ("acceptance", True)):
            while self.company.tick():
                pass
            state = self.request("/api/company")
            self.assertEqual(state["run"]["status"], "waiting")
            item = state["inbox"][-1]
            self.assertEqual(item["kind"], kind)
            decision = {"id": item["id"], "approve": approve, "comment": "OK"}
            self.request("/api/company/decision", decision)
            self.request("/api/company/decision", decision, expected=409)
        record, = self.request("/api/history")
        self.assertEqual(record["status"], "completed")
        archive = self.request("/api/history/" + record["id"])
        self.assertEqual(archive["run"]["spent"], 0)
        result, = (a for a in archive["artifacts"] if a["task"] == archive["run"]["accepted"])
        self.assertIn("只写今天", result["text"])
        self.assertIn("iPad", result["text"])
        self.request("/api/history/missing", expected=404)

    def test_multiple_connections_at_launch(self):
        choices = [dict(platform="openai", model="gpt-5.4", key="mock-first-key"),
                   dict(platform="ollama", model="local-model")]
        start = dict(goal="策划手帐", team_size=6, budget="1", connections=choices)
        self.request("/api/company/start", dict(start, connections=[]), expected=409)
        self.request("/api/company/start", start)
        state = self.request("/api/company")
        self.assertNotIn("mock-first-key", json.dumps(state))
        self.assertTrue(state["run"]["confirm_team"])
        self.assertEqual([c["ready"] for c in state["run"]["connections"]], [True, True])

    def test_company_name_is_local_and_separate_from_goal(self):
        args = dict(goal="准备首发文案", budget="1", key="mock-first-key")
        for name in ("过长"*25, "mock-first-key", 77, None):
            self.request("/api/company/start", dict(args, company_name=name), expected=409)
        self.request("/api/company/start", dict(args, company_name="  银湾设计  "))
        run = self.request("/api/company")["run"]
        self.assertEqual(run["company_name"], "银湾设计")
        self.assertEqual(run["goal"], args["goal"])
        self.request("/api/company/rename", dict(run_id="stale", company_name="失败"), expected=409)
        self.request("/api/company/rename", dict(run_id=run["id"], company_name=args["key"]), expected=409)
        self.request("/api/company/rename", dict(run_id=run["id"], company_name="星屿"), expected=200)
        archived = self.request("/api/history/" + run["id"])["run"]
        self.assertEqual(archived["company_name"], "星屿")
        self.assertEqual(archived["goal"], args["goal"])
        self.assertEqual(self.request("/api/history")[0]["company_name"], "星屿")
        self.assertNotIn("星屿", self.company.context(self.company.find("plan"), self.company.state["agents"][0]))
        self.request("/api/company/control", {"action":"stop"})
        self.request("/api/company/start", args)
        self.assertEqual(self.request("/api/company")["run"]["company_name"], "OpenCompany")
