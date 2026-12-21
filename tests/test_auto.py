import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.runtime import Company
from opencompany.workflow import short_copy
from test_runtime import TEST_KEY, GOAL, plan


class AutoTest(unittest.TestCase):
    goal = "把这句话翻译成英文：明天休息。"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.outputs = []
        self.calls = []
        self.reply = dict(writer="译者", checker="校对", instruction="忠实英文翻译")
        self.c = Company(Path(temp.name) / "test.db", lambda key, conn: self.call, background=False)

    def call(self, tier, prompt, raw):
        item = json.loads(raw)
        self.outputs.append(tier.output)
        self.calls.append((item, prompt))
        if item["task_id"] == "plan":
            if item["max_tasks"] == 2:
                return self.reply, 200, 50
            full = plan()
            full["agents"].pop()
            full["tasks"][-1]["agent"] = "pr"
            return full, 400, 200
        if item["review"]:
            return dict(artifact="核对日期", verdict="rework" if item["task_id"] == "check" and not item.get("previous_release") else "pass"), 200, 50
        return dict(artifact="See you Friday!" if item.get("accepted_text") else "Closed tomorrow.", action=dict(kind="hire")), 200, 50

    def decide(self, kind, comment=""):
        for _ in range(20):
            if not self.c.tick():
                break
        pending = [i for i in self.c.state["inbox"] if i["status"] == "pending"]
        self.assertEqual([i["kind"] for i in pending], [kind], self.c.state["events"][-2:])
        self.c.decide(pending[0]["id"], not comment, comment)

    def test_direct_then_full(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto", mission="经营一家咖啡馆")
        self.decide("team")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.c.state["agents"]), 4)
        self.decide("acceptance")
        self.assertEqual([d["task_id"] for d, _ in self.calls], ["plan", "deliver", "check"])
        self.assertEqual(self.outputs, [1024, 2048, 1024])
        self.assertTrue(self.c.find("check")["reserved"])
        self.assertIn("Closed tomorrow.", self.calls[-1][0]["dependencies"][0])
        self.assertEqual(self.c.state["run"]["held"], 0)
        self.c.advance(GOAL)
        self.assertEqual(self.c.state["run"]["team_size"], 6)
        self.decide("team")
        self.decide("acceptance")
        self.assertIn("法务", [d["role"] for d, _ in self.calls])

    def test_continue_short_copy_without_replanning(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto", mission="经营一家咖啡馆")
        self.decide("team")
        self.decide("acceptance")
        for kind in ("external_spend", "hire", "publish", "design"):
            self.c.state["inbox"].append(dict(kind=kind, status="approved", title=kind, instruction="用暖色"))
        self.c.advance("周五再见", based_on=self.c.state["run"]["id"])
        self.decide("team")
        self.assertEqual(len(self.calls), 3)
        self.decide("acceptance")
        self.assertEqual(self.outputs[3:], [2048, 1024])
        data = self.calls[3][0]
        self.assertEqual(data["accepted_text"], "Closed tomorrow.")
        self.assertEqual([d["title"] for d in data["previous_release"]["product_decisions"]], ["design"])
        self.assertEqual(self.c.artifact_for(self.c.find("deliver"))["version"], 2)

    def test_ceo_requests_revision(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto")
        self.decide("team")
        self.decide("acceptance", "语气轻松些")
        self.decide("acceptance")
        self.assertEqual(len(self.calls), 5)
        self.assertEqual(self.calls[-2][0]["feedback"], "语气轻松些")

    def test_coo_escalation(self):
        self.reply = {"needs_full_plan": True}
        self.c.start(self.goal, TEST_KEY, "5", effort="auto")
        self.decide("team")
        self.assertEqual([d["max_tasks"] for d, _ in self.calls], [2, 9])
        self.assertEqual(self.c.state["run"]["effort"], "medium")

    def test_ceo_escalation(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto")
        self.decide("team", "增加产品审核")
        self.decide("team")
        self.assertEqual(self.calls[-1][0]["feedback"], "增加产品审核")
        self.assertEqual(len(self.c.state["agents"]), 6)

    def test_scope(self):
        for goal in ["写一条咖啡店推文", "润色：明天见", "Draft a short email to Sam", self.goal]:
            self.assertTrue(short_copy(goal), goal)
        for goal in [GOAL, "开发手帐 app", "翻译合同", "分析竞品并写一条标语", "写三版标题",
                     "Write a tweet and a report", "Draft a legal email", "润色论文", "写一条推文并发布"]:
            self.assertFalse(short_copy(goal), goal)

    def test_short_copy_uses_scope_not_punctuation(self):
        url = "https://example.com/launch-2026"
        for goal in ("写一条 X 首发文案，并附上仓库链接：" + url + "，不对外发布。",
                     "写一条小红书文案，语气轻松、自然，面向开发者。",
                     "写一条 2026 年咖啡和甜品的推文。\n不超过 280 字符。",
                     "Write a warm and friendly post and include the exact URL " + url + ". Do not publish.",
                     "Draft a short email and do not send it."):
            self.assertTrue(short_copy(goal), goal)
        for goal in ("阅读 " + url + " 后写一条推文", "写一条推文，参考链接：" + url, "写一条推文，附上链接 " + url + " 并发送",
                     "写一条推文和一封邮件", "写一条推文\n再写一篇文章", "写一条 750 字的长帖",
                     "写一条推文，先研究对手", "写一条推文并投放", "写一条推文和海报",
                     "Write a tweet and create a logo", "Write a post of 1000 words"):
            self.assertFalse(short_copy(goal), goal)

    def test_recheck_scope_on_continuation(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto", mission="经营咖啡店")
        self.decide("team")
        self.decide("acceptance")
        self.c.advance("补上隐私条款和法律风险说明", based_on=self.c.state["run"]["id"])
        self.assertEqual(self.c.state["run"]["effort"], "medium")
        self.assertFalse(self.c.find("deliver").get("direct"))
        self.decide("team")
        self.decide("acceptance")
        self.assertEqual(self.calls[-1][0]["role"], "法务")

    def test_goal_change_before_confirmation(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto")
        self.assertTrue(self.c.tick())
        self.assertFalse(self.c.tick())
        self.c.goals(goal=GOAL)
        self.decide("team")
        self.assertEqual(self.calls[-1][0]["goal"], GOAL)
        self.assertEqual(self.calls[-1][0]["max_workers"], 4)
        self.assertNotIn("worker_count", self.calls[-1][0])
        self.decide("acceptance")

    def test_growth_limits(self):
        self.c.start(GOAL, TEST_KEY, "5", effort="auto")
        self.decide("team")
        for kind in ("task", "consult"):
            for n in range(3):
                self.c.action(self.c.find("brief"), dict(kind=kind, title="补充", detail="确认", agent="mk"))
        tasks = self.c.state["tasks"]
        self.assertEqual(sum(bool(t.get("followup")) for t in tasks), 1)
        self.assertEqual(sum(bool(t.get("consultation")) for t in tasks), 2)
        self.decide("acceptance")

    def test_materials(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto",
                     materials=[dict(name="notes.txt", text="明天休息")])
        self.assertEqual(self.c.state["run"]["effort"], "medium")
        self.assertEqual(self.c.state["inbox"][0]["kind"], "intake")

    def test_explicit_size(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto", team_size=7)
        self.assertEqual(self.c.state["run"]["team_size"], 7)
        self.assertEqual(self.c.state["run"]["effort"], "medium")

    def test_tools(self):
        self.c.start(self.goal, TEST_KEY, "5", effort="auto", tools=True)
        self.assertEqual(self.c.state["run"]["effort"], "medium")

    def test_privacy(self):
        self.c.start("润色邮件：请联系 joe@example.com", TEST_KEY, "5", effort="auto")
        self.assertFalse(self.c.tick())
        self.assertEqual(self.c.state["inbox"][0]["kind"], "legal")
        self.assertEqual(self.c.state["run"]["effort"], "medium")
