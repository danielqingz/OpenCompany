"""Routing a status, showing a decision and annotating work must not call the model."""
import json
import tempfile
import unittest

from opencompany.runtime import Company
from test_runtime import GOAL, TEST_KEY, plan


class DecisionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.c = Company(folder.name + "/db", lambda *_: self.provider, background=False)
        self.c.start(GOAL, TEST_KEY, "5", team_size=7)
        self.c.tick()
        self.c.decide(self.c.state["inbox"][0]["id"], True)
        self.c.tick()  # The product brief has been delivered.
        self.source = self.c.find("brief")

    def provider(self, tier, prompt, raw):
        data = json.loads(raw)
        self.calls.append(data)
        if data["task_id"] == "plan":
            return plan(), 100, 60
        return dict(artifact="会议日程", verdict="pass"), 100, 40

    def test_separate_updates_and_skip_repeats_without_blocking_real_work(self):
        c = self.c
        count = len(c.state["tasks"])
        for kind, detail in [("update", "排版完毕"), ("consult", "收到！"), ("task", "THANKS."),
                             ("task", " 写招募稿。 ")]:
            c.propose(self.source, dict(kind=kind, title="交接", detail=detail, agent="mk"))
        self.assertEqual([e["kind"] for e in c.state["events"][-4:]],
                         ["progress", "progress", "progress", "duplicate_request"])
        self.assertEqual(len(c.state["tasks"]), count)
        self.assertEqual(len(c.state["ledger"]), 2)
        question = dict(kind="consult", title="日期", detail="周六还是周日？", agent="mk")
        c.propose(self.source, question)
        c.propose(self.source, question)
        self.assertEqual(len(c.state["tasks"]), count + 2)
        c.propose(self.source, dict(kind="task", title="备用海报", detail="收到", instruction="做海报", agent="de"))
        self.assertEqual(len(c.state["tasks"]), count + 3)
        for _ in range(30):
            if not c.tick():
                break
        self.assertEqual(c.state["inbox"][-1]["kind"], "acceptance")
        self.assertEqual(sum(d["instruction"] == "周六还是周日？" for d in self.calls), 1)

    def test_impact_matches_dependencies_and_reserve_is_not_a_charge(self):
        c = self.c
        c.propose(self.source, dict(kind="design", title="改变排版？", detail="分两栏"))
        view = c.snapshot()
        item = view["inbox"][-1]
        self.assertEqual(set(item["affected"]), {"mk", "de", "qa", "op"})
        self.assertGreater(item["reserve"], 0)
        self.assertEqual(view["run"]["held"], 0)
        self.assertNotIn("affected", c.state["inbox"][-1])
        self.assertFalse(c.tick())
        self.assertEqual(len(self.calls), 2)
        c.decide(item["id"], True)
        with self.assertRaises(ValueError):
            c.decide(item["id"], True)
        c.tick()
        self.assertEqual(c.state["ledger"][-1]["reservation"], item["reserve"])

    def test_stale_approval_and_duplicate_revision_are_rejected(self):
        c = self.c
        while c.tick():
            pass
        item = c.state["inbox"][-1]
        self.assertEqual(item["kind"], "acceptance")
        note = "〔v1 原文〕会议日程\n把下午的安排改到上午"
        item["superseded"] = True
        with self.assertRaises(ValueError):
            c.decide(item["id"], False, note)
        item.pop("superseded")
        c.decide(item["id"], False, note)
        with self.assertRaises(ValueError):
            c.decide(item["id"], False, note)
        c.tick()
        self.assertEqual(self.calls[-1]["feedback"], note)
        self.assertEqual(sum(d["feedback"] == note for d in self.calls), 1)
