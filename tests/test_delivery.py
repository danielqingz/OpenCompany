"""Regression tests for decisions, versioned handoffs and final acceptance."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from opencompany.runtime import Company
from test_runtime import GOAL, TEST_KEY, plan
from opencompany.workflow import parse_plan


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "projects.db"
        self.calls = []

    def company(self, provide):
        def provider(tier, instructions, raw):
            data = json.loads(raw)
            self.calls.append(data)
            return provide(data), 20, 30
        return Company(self.db, lambda *_: provider, background=False)

    def drain(self, c):
        for _ in range(65):
            if not c.tick():
                return
        self.fail("Scheduler did not stop")

    def decide(self, c, yes, comment=""):
        pending = [i for i in c.snapshot()["inbox"] if i["status"] == "pending"]
        self.assertEqual(len(pending), 1)
        c.decide(pending[0]["id"], yes, comment)
        self.drain(c)

    def test_dynamic_and_static_jobs_receive_only_latest_reviewed_body(self):
        def provide(d):
            if d["task_id"] == "plan":
                p = plan()
                p["tasks"][2]["deps"] = ["copy"]
                return p
            if d["task_id"] == "copy":
                return dict(artifact="WRONG", action=dict(kind="task", title="汇总",
                            detail="添加简报", agent="op"))
            if d["task_id"] == "review":
                return dict(verdict="rework", artifact="重写")
            if d["review"]:
                return dict(verdict="pass", artifact="审核通过")
            if d["feedback"]:
                return dict(artifact="新版" + "长"*1700 + "CORRECT")
            return dict(artifact="内容")
        c = self.company(provide)
        c.start(GOAL, TEST_KEY, "1")
        self.drain(c)
        for title in ("汇总", "视觉版式", "全部资料"):
            data = next(x for x in self.calls if x["task"] == title)
            deps = str(data["dependencies"])
            self.assertIn("CORRECT", deps)
            self.assertNotIn("WRONG", deps)
            self.assertIn("审核通过", deps)
        docs = [x for x in c.state["artifacts"] if x["artifact_id"] == "copy"]
        self.assertEqual([a["version"] for a in docs], [1, 2])
        self.assertEqual(docs[1]["approved_by"], "qa")
        self.assertEqual(docs[0]["review_status"], "superseded")
        self.assertEqual(c.state["run"]["status"], "waiting")

    def test_decline_branch_and_return_final_for_revision(self):
        def provide(d):
            if d["task_id"] == "plan":
                return plan()
            if d["task_id"] == "brief":
                return dict(artifact="A", action=dict(kind="design", title="改成 B",
                            detail="蓝色", instruction="重做"))
            if d["review"]:
                return dict(artifact="通过", verdict="pass")
            return dict(artifact=d["feedback"] or "初稿")
        c = self.company(provide)
        c.start(GOAL, TEST_KEY, "1")
        self.drain(c)
        self.decide(c, False, "保留原方案")
        self.assertEqual(c.state["inbox"][-1]["kind"], "acceptance")
        self.assertIn("保留原方案", str(self.calls[-1]["prior_decisions"]))
        self.assertEqual(c.state["tasks"][6]["status"], "skipped")
        old = c.state["inbox"][-1]["id"]
        with self.assertRaises(ValueError):
            c.decide(old, False)
        with self.assertRaises(ValueError):
            c.decide(old, False, TEST_KEY)
        self.decide(c, False, "补充时间表")
        with self.assertRaises(ValueError):
            c.decide(old, True)
        updated = c.state["artifacts"][-2]
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["text"], "补充时间表")
        self.assertEqual(updated["approved_by"], "qa")
        self.assertEqual(c.state["run"]["status"], "waiting")
        self.decide(c, True)
        self.assertEqual(c.state["run"]["accepted"], updated["task"])
        self.assertEqual(c.state["run"]["status"], "completed")

    def test_endless_rework_reaches_the_ceo_instead_of_failing(self):
        def provide(d):
            if d["task_id"] == "plan":
                return plan()
            if d["review"]:
                return dict(artifact="未完成", verdict="rework" if d["task"]!="审核招募文字" else "pass")
            return dict(artifact="草稿")
        c = self.company(provide)
        c.start(GOAL, TEST_KEY, "1")
        self.drain(c)
        # Two rounds of rework, then the draft goes to the CEO with the reviewer's objections attached.
        self.assertEqual(c.state["run"]["status"], "waiting")
        item, = c.state["inbox"]
        self.assertEqual(item["kind"], "acceptance")
        self.assertIn("未完成", item["concerns"])
        self.assertIn("review_reserved", [e["kind"] for e in c.state["events"]])
        self.assertEqual(sum(d["final"] for d in self.calls), 3)

    def test_plan_requires_final_and_respects_resource_policy(self):
        p = plan()
        p["tasks"][-1]["id"] = "misc"
        with self.assertRaises(ValueError):
            parse_plan(p)
        p = plan()
        with self.assertRaises(ValueError):
            parse_plan(p, "lean")
        p["agents"] = [p["agents"][1], p["agents"][3]]
        p["tasks"] = [p["tasks"][1], *p["tasks"][3:]]
        p["tasks"][0]["deps"] = []
        p["tasks"][-1].update(agent="mk", deps=["review"])
        people, jobs = parse_plan(p, "lean")
        self.assertEqual(len(people), 2)
        self.assertIn("copy", jobs[-1]["deps"])
        p["agents"][0]["tier"] = "senior"
        with self.assertRaises(ValueError):
            parse_plan(p, "lean")

    def test_custom_decision_routes_the_next_assignment(self):
        def provide(d):
            if d["task_id"] == "plan":
                return plan()
            if d["task_id"] == "brief":
                return dict(artifact="原稿", action=dict(kind="direction", title="换方向",
                            detail="面向专家", instruction="改为面向专家的稿件"))
            return dict(artifact=d["instruction"], verdict="pass")
        c = self.company(provide)
        c.start(GOAL, TEST_KEY, "1")
        self.drain(c)
        item = c.state["inbox"][-1]
        c.decide(item["id"], True, "写给家长读", custom=True)
        self.drain(c)
        work = next(x for x in self.calls if x["task"] == "落实 CEO 方案")
        self.assertEqual(work["instruction"], "写给家长读")
        self.assertIn("写给家长读", str(next(x for x in self.calls if x["task_id"] == "copy")["dependencies"]))
        with self.assertRaises(ValueError):
            c.decide(c.state["inbox"][-1]["id"], True, "绕过验收", custom=True)

    def test_currency_units(self):
        c = self.company(None)
        c.start(GOAL, TEST_KEY, "1")
        for kind in ("budget", "external_spend"):
            proposal = dict(kind=kind, title="推广", detail="10 美元", currency="USD")
            for amount in [10, 1.2, "0", "1e1", "-1", "100.01"]:
                with self.assertRaises(ValueError):
                    c.action(c.find("plan"), dict(proposal, amount=amount))
            c.action(c.find("plan"), dict(proposal, amount="10.00"))
            item = c.state["inbox"][-1]
            self.assertEqual(item["amount"], 10_000_000)
            c.decide(item["id"], True)
            self.assertEqual(c.state["run"]["budget"], 11_000_000)

    def test_offline_sample_restart_and_readonly_history(self):
        fail = Mock(side_effect=AssertionError("paid provider invoked"))
        for accept in (True, False):
            c = Company(self.db, fail, background=False)
            c.sample()
            self.drain(c)
            self.decide(c, True)
            self.decide(c, accept)
            c = Company(self.db, fail, background=False)
            self.drain(c)
            for _ in range(3):
                self.decide(c, accept)
            self.decide(c, True)
            self.assertEqual(c.state["run"]["spent"], 0)
            self.assertEqual(c.state["run"]["status"], "completed")
            doc = c.artifact_for(c.find(c.state["run"]["accepted"]))["text"]
            self.assertEqual("iPad" in doc, accept)
            self.assertEqual("月历" in doc, accept)
        self.assertEqual(len(c.history()), 2)
        first = c.history(c.history()[1]["id"])
        self.assertNotEqual(first["run"]["id"], c.state["run"]["id"])
        fail.assert_not_called()

    def test_stop_during_generation_and_retry_uncertain(self):
        def provide(d):
            c.control("stop")
            return plan()
        c = self.company(provide)
        c.start(GOAL, TEST_KEY, "1")
        self.drain(c)
        self.assertEqual(c.state["run"]["status"], "stopped")
        self.assertEqual(c.state["run"]["held"], 0)
        self.assertEqual(len(self.calls), 1)
        c = self.company(Mock(side_effect=TimeoutError))
        c.NETWORK_RETRIES = 0  # This case is about what happens once automatic retries are used up.
        c.start(GOAL, TEST_KEY, "1")
        self.drain(c)
        held = c.state["run"]["held"]
        c = self.company(lambda d: plan())
        c.control("retry", TEST_KEY)
        c.tick()
        self.assertEqual(c.state["ledger"][0]["status"], "uncertain")
        self.assertGreater(held, 0)
        self.assertEqual(c.state["run"]["held"], held)
        self.assertEqual(len(c.state["agents"]), 6)
