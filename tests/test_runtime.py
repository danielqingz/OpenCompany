import os
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from opencompany import server
from opencompany.provider import OpenAI, NoGeneration, TIERS, cost
from opencompany.runtime import Company
from opencompany.workflow import money, parse_plan


TEST_KEY = "not-a-real-test-key"
GOAL = "为社区读书会准备招募资料、主持流程与活动评估"


def plan():
    specs = [("pr", "product"), ("mk", "marketing"), ("de", "design"),
             ("qa", "qa"), ("op", "ops")]
    return {"agents": [dict(id=k, name=d, department=d, tier="standard") for k, d in specs],
            "tasks": [dict(id="brief", agent="pr", title="活动定位", instruction="定义目标", deps=[]),
                      dict(id="copy", agent="mk", title="招募文字", instruction="写招募稿", deps=["brief"]),
                      dict(id="visual", agent="de", title="视觉版式", instruction="构思版式", deps=["brief"]),
                      dict(id="review", agent="qa", title="审核招募文字", instruction="核对文字", deps=["copy"], review=True),
                      dict(id="deliver", agent="op", title="全部资料", instruction="整理交付", deps=["review", "visual"])]}


class RunTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "test.sqlite3"
        self.calls = []
        self.reviewed = 0

    def mock(self, tier, instruction, context):
        item = json.loads(context)
        title = item["task"]
        self.calls.append(title)
        self.assertEqual(item["goal"], GOAL)
        self.assertNotIn(TEST_KEY, context)
        if title == "组建公司并制定计划":
            return plan(), 420, 160
        data = dict(artifact=title + "产物", memory="这是一次真实目标的离线测试")
        if title == "活动定位":
            data["action"] = dict(kind="direction", title="主要面向新人", detail="聚焦新用户",
                                  instruction="补充新手报名标准")
        if title == "视觉版式":
            data["action"] = dict(kind="hire", title="申请数据岗", detail="需要评估指标", name="指标负责人",
                                  department="data", tier="standard", instruction="准备活动复盘指标")
        if item["review"]:
            self.reviewed += 1
            data["verdict"] = "rework" if self.reviewed == 1 else "pass"
        if title == "全部资料":
            self.assertTrue(any("复审" in x for x in item["dependencies"]))
            self.assertTrue(any("返工：招募文字产物" in x for x in item["dependencies"]))
            self.assertTrue(any("新员工的首项工作产物" in x for x in item["dependencies"]))
            data["action"] = dict(kind="external_spend", title="小额活动推广", detail="预算提案",
                                  amount="1.50", currency="USD")
        if title == "新员工的首项工作":
            data["action"] = dict(kind="task", title="请运营核对指标", detail="交接复盘指标", agent="op")
        return data, 180, 100

    def company(self, mock=None):
        return Company(self.db, lambda *_: mock or self.mock, background=False)

    def finish_available(self, c):
        for _ in range(65):
            if not c.tick():
                return
        self.fail("Unbounded test runtime")

    def test_e2e_organization_gate_review_hire_handoff_restart_and_ledger(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "1.00")
        self.finish_available(c)
        s = c.snapshot()
        self.assertEqual(s["run"]["status"], "waiting")
        self.assertEqual(len(s["agents"]), 6)
        self.assertEqual(self.calls, ["组建公司并制定计划", "活动定位"])
        i = s["inbox"][0]
        c = self.company()
        self.assertEqual(c.snapshot()["run"]["status"], "needs_key")
        self.assertEqual(c.snapshot()["inbox"][0]["id"], i["id"])
        with self.assertRaises(ValueError):
            c.control("resume")
        c.decide(i["id"], True)
        c.control("resume", TEST_KEY)
        c.control("pause")
        self.assertFalse(c.tick())
        c.control("resume")
        self.finish_available(c)
        self.assertEqual(self.calls.count("活动定位"), 1)
        self.assertLess(self.calls.index("落实：主要面向新人"), self.calls.index("招募文字"))
        s = c.snapshot()
        self.assertIn("handoff", [e["kind"] for e in s["events"]])
        self.assertEqual(self.reviewed, 2)
        self.assertIn("rework", [e["kind"] for e in s["events"]])
        inbox = {i["kind"]: i for i in s["inbox"]}
        before = s["run"]["budget"]
        self.assertNotIn("全部资料", self.calls)
        c.decide(inbox["hire"]["id"], True)
        self.finish_available(c)
        spend = c.snapshot()["inbox"][-1]
        self.assertEqual(spend["kind"], "external_spend")
        self.assertEqual(spend["amount"], 1_500_000)
        c.decide(spend["id"], True)
        self.finish_available(c)
        acceptance = c.snapshot()["inbox"][-1]
        self.assertEqual(acceptance["kind"], "acceptance")
        c.decide(acceptance["id"], True)
        self.finish_available(c)
        s = c.snapshot()
        self.assertEqual(s["run"]["status"], "completed")
        self.assertEqual(s["run"]["budget"], before)
        self.assertEqual(s["run"]["held"], 0)
        self.assertEqual(s["run"]["spent"], sum(l["cost"] for l in s["ledger"]))
        self.assertEqual(len(s["agents"]), 7)
        self.assertEqual(self.calls[-4:], ["新员工的首项工作", "请运营核对指标", "全部资料", "核对最终稿"])
        self.assertGreater(len(s["memory"]), 2)
        self.assertNotIn(TEST_KEY.encode(), self.db.read_bytes())

    def test_budget_rejection_and_no_retry_on_unknown_cost(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "0.000001")
        self.finish_available(c)
        self.assertEqual(self.calls, [])
        item = c.snapshot()["inbox"][0]
        self.assertEqual(item["amount"], cost(TIERS["standard"], TIERS["standard"].salary - TIERS["standard"].output, 8000)-1)
        c.decide(item["id"], False)
        self.finish_available(c)
        self.assertEqual(c.snapshot()["run"]["status"], "failed")
        def network(*_):
            raise TimeoutError
        c = self.company(network)
        c.NETWORK_RETRIES = 0  # Automatic retries are covered in test_guard and test_stress.
        c.start(GOAL, TEST_KEY, "0.25")
        self.finish_available(c)
        s = c.snapshot()
        self.assertEqual(s["ledger"][-1]["status"], "uncertain")
        self.assertGreater(s["run"]["held"], 0)
        self.assertEqual(s["run"]["spent"], 0)
        self.assertEqual(s["run"]["status"], "failed")

    def test_budget_approval_and_usage_violation_stop(self):
        c = self.company(lambda *_: (plan(), TIERS["standard"].salary, 100))
        c.start(GOAL, TEST_KEY, "0.000001")
        self.finish_available(c)
        item = c.snapshot()["inbox"][0]
        c.decide(item["id"], True)
        with self.assertRaises(ValueError):
            c.decide(item["id"], True)
        self.finish_available(c)
        s = c.snapshot()
        self.assertTrue(s["run"]["halted"])
        self.assertEqual(s["run"]["status"], "failed")
        self.assertEqual(len(s["ledger"]), 1)

    def test_restart_after_reserved_generation(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "0.25")
        with c.cv:
            self.assertIsNotNone(c.prepare())  # persisted just before provider dispatch
        c = self.company()
        s = c.snapshot()
        self.assertEqual(s["run"]["status"], "needs_key")
        self.assertEqual(s["ledger"][0]["status"], "uncertain")
        self.assertEqual(s["tasks"][0]["status"], "failed")
        c.control("resume", TEST_KEY)
        self.finish_available(c)
        self.assertEqual(self.calls, [])

    def test_invalid_plan_cycle_and_invalid_budget(self):
        p = plan()
        p["tasks"][0]["deps"] = ["deliver"]
        with self.assertRaises(ValueError):
            parse_plan(p)
        for v in ["NaN", "1e2", "0", "100.000001", True]:
            with self.assertRaises(ValueError):
                money(v)

    @unittest.skipIf(os.getenv("OPENCOMPANY_TEST_NO_LISTEN") == "1", "TCP disabled by --no-listen")
    def test_http_entry_point_with_fake_provider(self):
        c = Company(self.db, lambda *_: self.mock)
        with ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as http:
            http.company = c
            host = "127.0.0.1:" + str(http.server_port)
            url = "http://" + host
            with patch.object(server, "HOST", host):
                t = threading.Thread(target=http.serve_forever, daemon=True)
                t.start()
                try:
                    def post(path, data, origin=url):
                        req = Request(url + "/api/company/" + path, json.dumps(data).encode(),
                                      {"Origin": origin, "Content-Type": "application/json"})
                        with urlopen(req, timeout=5) as r:
                            return json.load(r)
                    data = dict(goal=GOAL, budget="0.25", key=TEST_KEY)
                    with self.assertRaises(HTTPError) as e:
                        post("start", data, "https://untrusted.example")
                    self.assertEqual(e.exception.code, 403)
                    with urlopen(url, timeout=5) as r:
                        self.assertIn(b"/app.js", r.read())
                    self.assertTrue(post("start", data)["ok"])
                    with c.cv:
                        self.assertTrue(c.cv.wait_for(lambda: c.state["run"]["status"] == "waiting", 5))
                    with urlopen(url + "/api/company", timeout=5) as r:
                        s = json.load(r)
                    self.assertNotIn(TEST_KEY, json.dumps(s))
                    self.assertTrue(post("decision", dict(id=s["inbox"][0]["id"], approve=False))["ok"])
                    with c.cv:
                        self.assertTrue(c.cv.wait_for(lambda: c.state["run"]["status"] == "waiting", 5))
                    self.assertNotIn("全部资料", self.calls)
                    self.assertEqual(c.snapshot()["inbox"][-1]["kind"], "hire")
                    self.assertNotIn("落实：主要面向新人", self.calls)
                finally:
                    http.shutdown()
                    t.join()


class AdapterTest(unittest.TestCase):
    def test_count_and_generation(self):
        class Adapter(OpenAI):
            def post(self, route, body):
                if route == "/input_tokens":
                    return {"input_tokens": 22}
                self.calls += 1
                assert body["store"] is False and "tools" not in body and body["service_tier"] == "default"
                assert body["max_output_tokens"] == TIERS["standard"].output
                return dict(status="completed", usage=dict(input_tokens=22, output_tokens=5),
                            output=[dict(type="message", content=[dict(type="output_text", text='{"x":1}')])])
        a = Adapter(TEST_KEY)
        a.calls = 0
        self.assertEqual(a(TIERS["standard"], "Return JSON", "test"), ({"x": 1}, 22, 5, 0))
        self.assertEqual(a.calls, 1)
        with patch.object(a, "post", return_value={"input_tokens": TIERS["standard"].salary - TIERS["standard"].output + 1}) as mock:
            with self.assertRaises(NoGeneration):
                a(TIERS["standard"], "Return JSON", "test")
            self.assertEqual(mock.call_count, 1)
