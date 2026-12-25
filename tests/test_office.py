import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.office import personal
from opencompany.runtime import Company
from test_runtime import GOAL, TEST_KEY, plan


class OfficeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.calls = []
        self.hire = None       # tier a worker asks to hire at
        self.publish = False
        self.senior = False    # plan one senior worker
        self.legal = ["pass"]  # verdicts legal gives, in order; the last one repeats

    def company(self):
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                self.calls.append((item["role"], item["task"], tier.model))
                if item["task_id"] == "plan":
                    p = plan()
                    p["agents"][0]["tier"] = "senior" if self.senior else "standard"
                    return p, 400, 100
                data = dict(artifact=item["task"] + "产物")
                if self.publish and item["final"]:
                    data["action"] = dict(kind="publish", title="批准发布？", detail="仅记录")
                if item["review"]:
                    data["verdict"] = "pass"
                    if item["role"] == "法务":
                        data["verdict"] = self.legal.pop(0) if len(self.legal) > 1 else self.legal[0]
                if item["task"] == "视觉版式" and self.hire:
                    data["action"] = dict(kind="hire", title="申请数据岗", detail="需要评估指标", name="指标负责人",
                                          department="data", tier=self.hire, instruction="准备复盘指标")
                return data, 200, 100
            return call
        return Company(self.db, factory, background=False)

    def run_until_waiting(self, c):
        for _ in range(60):
            if not c.tick():
                return [i for i in c.state["inbox"] if i["status"] == "pending"]
        self.fail("Unbounded run")

    def test_routine_hire_and_legal_review_reach_the_ceo_only_for_sign_off(self):
        self.hire = "standard"
        c = self.company()
        c.start(GOAL, TEST_KEY, "1", office=True)
        pending = self.run_until_waiting(c)
        self.assertEqual([i["kind"] for i in pending], ["acceptance"])
        self.assertEqual(pending[0]["legal"], "法务审核产物")
        hired, = (i for i in c.state["inbox"] if i.get("by") == "hr")
        self.assertEqual(hired["status"], "approved")
        self.assertIn(("指标负责人", "新员工的首项工作", "gpt-5.4-mini"), self.calls)
        self.assertEqual(self.calls[-1][:2], ("法务", "法务审核"))
        # A revision request goes back through the reviewer and then legal again.
        c.decide(pending[0]["id"], False, "标题再短一些")
        before = len(self.calls)
        pending = self.run_until_waiting(c)
        self.assertEqual([role for role, *_ in self.calls[before:]], ["ops", "qa", "法务"])
        self.assertEqual(pending[0]["kind"], "acceptance")
        final = c.find(pending[0]["source"])
        self.assertTrue(final["supersedes"])
        c.decide(pending[0]["id"], True)
        self.assertEqual(c.state["run"]["status"], "completed")

    def test_unusual_hires_go_to_the_ceo_with_the_reason(self):
        self.hire = "senior"
        c = self.company()
        c.start(GOAL, TEST_KEY, "1", office=True)
        pending = self.run_until_waiting(c)
        self.assertEqual(pending[0]["kind"], "hire")
        self.assertIn("申请资深模型", pending[0]["detail"])
        self.assertFalse(any(i.get("by") == "hr" for i in c.state["inbox"]))

    def test_finance_flags_a_plan_over_budget_and_can_economize(self):
        self.senior = True
        c = self.company()
        c.start(GOAL, TEST_KEY, "0.08", office=True)
        pending = self.run_until_waiting(c)
        self.assertEqual((pending[0]["kind"], pending[0]["title"]), ("budget", "计划超出薪资预算"))
        self.assertIn("资深岗位改用常规模型", pending[0]["detail"])
        c.decide(pending[0]["id"], False)
        self.assertEqual({a["tier"] for a in c.state["agents"]}, {"standard"})
        self.assertEqual(c.state["inbox"][-1]["by"], "finance")
        self.assertEqual(c.state["run"]["budget"], 80_000)
        c.tick()
        self.assertEqual(self.calls[-1], ("product", "活动定位", "gpt-5.4-mini"))

    def test_finance_moves_unplaced_members_to_the_cheaper_platform(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "1", office=True)
        c.tick()
        c.staff("update", "mk", tier="standard")  # The CEO placed this member.
        c.connect("anthropic", "second-test-key")
        models = {a["id"]: a["model"] for a in c.state["agents"]}
        self.assertEqual(models["mk"], "gpt-5.4-mini")
        self.assertEqual({m for k, m in models.items() if k != "mk"}, {"claude-haiku-5-5"})
        self.assertEqual(c.state["inbox"][-1]["title"], "按价格分配模型")
        self.assertNotIn("second-test-key", json.dumps(c.snapshot()))

    def test_legal_screens_personal_data_before_anything_is_sent(self):
        self.assertEqual(personal("联系 a@b.com 或 13800138000，证件 11010519491231002X"),
                         ["邮箱 1 处", "身份证号 1 处", "手机号 1 处"])
        self.assertEqual(personal(GOAL + " 预算 2026 年 12 月 60 分钟"), [])
        c = self.company()
        c.start("给 lee@example.com 写一封活动邀请", TEST_KEY, "1", office=True)
        pending = self.run_until_waiting(c)
        self.assertEqual((pending[0]["kind"], self.calls), ("legal", []))
        c.decide(pending[0]["id"], False)
        self.assertEqual(c.state["run"]["status"], "stopped")
        c.start("给 lee@example.com 写一封活动邀请", TEST_KEY, "1", office=True)
        c.decide(self.run_until_waiting(c)[0]["id"], True)
        c.tick()
        self.assertEqual(len(self.calls), 1)

    def test_legal_can_return_work_or_ask_the_ceo_to_accept_a_risk(self):
        self.legal = ["rework", "escalate", "pass"]
        c = self.company()
        c.start(GOAL, TEST_KEY, "1", office=True)
        pending = self.run_until_waiting(c)
        self.assertEqual((pending[0]["kind"], pending[0]["title"]), ("legal", "法务提请 CEO 决定"))
        self.assertEqual([role for role, *_ in self.calls[-4:]], ["法务", "ops", "qa", "法务"])
        c.decide(pending[0]["id"], True)
        pending = self.run_until_waiting(c)
        self.assertEqual(pending[0]["kind"], "acceptance")
        self.assertTrue(c.find(pending[0]["source"])["supersedes"])
        self.assertNotIn(TEST_KEY, json.dumps(c.snapshot()))

    def test_one_publish_decision_only_after_legal(self):
        self.publish = True
        self.legal = ["escalate", "pass"]
        c = self.company()
        c.start(GOAL, TEST_KEY, "1", office=True)
        risk, = self.run_until_waiting(c)
        self.assertEqual(risk["kind"], "legal")
        c.decide(risk["id"], True)
        publish, = self.run_until_waiting(c)
        self.assertEqual(publish["kind"], "publish")
        c.decide(publish["id"], False)
        accept, = self.run_until_waiting(c)
        c.decide(accept["id"], False, "标题写短一点")
        publish, = self.run_until_waiting(c)
        self.assertEqual(publish["kind"], "publish")
        self.assertEqual([role for role, *_ in self.calls[-3:]], ["ops", "qa", "法务"])

    def test_lean_manual_changes_respect_standard_only(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "1", staffing="lean", office=True)
        with self.assertRaisesRegex(ValueError, "常规"):
            c.staff("update", "coo", tier="senior")
        with self.assertRaisesRegex(ValueError, "常规"):
            c.staff("add", name="编辑", department="marketing", tier="senior", instruction="编写")
        self.assertEqual(len(c.state["agents"]), 2)


if __name__ == "__main__":
    unittest.main()
