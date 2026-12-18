import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.runtime import Company
from test_runtime import GOAL, TEST_KEY, plan


class EffortTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_company(self, effort, extra_tasks=0):
        calls = []
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                calls.append(item)
                if item["task_id"] == "plan":
                    p = plan()
                    for n in range(extra_tasks):
                        p["tasks"].insert(-1, dict(id=f"extra{n}", agent="pr", title=f"补充 {n}", instruction="补充", deps=["brief"]))
                    return p, 400, 100
                data = dict(artifact=item["task"], verdict="rework" if item["review"] and item["role"] != "法务" else "pass")
                if item["task"] == "活动定位":
                    data["action"] = dict(kind="task", title="请运营再核对", detail="多做一步", agent="op")
                return data, 100, 50
            return call
        c = Company(self.root / f"{effort}{extra_tasks}.db", factory, background=False)
        c.start(GOAL, TEST_KEY, "5", office=True, effort=effort)
        for _ in range(80):
            if not c.tick():
                break
        return c, calls

    def test_each_level_sets_how_much_process_surrounds_the_work(self):
        seen = {}
        for effort, cap, reworks, legal, delegated in (("instant", 5, 0, False, False), ("medium", 9, 1, True, True),
                                                       ("high", 14, 2, True, True)):
            c, calls = self.run_company(effort)
            self.assertEqual(calls[0]["max_tasks"], cap)
            item = c.state["inbox"][-1]
            self.assertEqual((effort, item["kind"]), (effort, "acceptance"))  # Every level still ends at the CEO.
            titles = [x["task"] for x in calls]
            self.assertEqual(sum(t.startswith("返工：") and t.endswith("招募文字") for t in titles), reworks, effort)
            self.assertEqual("法务审核" in titles, legal, effort)
            self.assertEqual("请运营再核对" in titles, delegated, effort)
            self.assertIn("concerns", item)  # The reviewer never passed. Its objections reach the CEO.
            seen[effort] = len(calls)
        self.assertLess(seen["instant"], seen["medium"])
        self.assertLess(seen["medium"], seen["high"])

    def test_the_plan_is_held_to_the_task_cap_and_the_level_carries_over(self):
        c, calls = self.run_company("instant", extra_tasks=1)  # Six tasks against a cap of five.
        self.assertEqual(c.find("plan")["status"], "failed")
        c, calls = self.run_company("medium", extra_tasks=1)
        c.decide(c.state["inbox"][-1]["id"], True)
        c.advance("下一个里程碑")
        self.assertEqual(c.state["run"]["effort"], "medium")
        with self.assertRaises(ValueError):
            Company(self.root / "bad.db", background=False).start(GOAL, TEST_KEY, "1", effort="max")


if __name__ == "__main__":
    unittest.main()
