"""Attempt ownership, partial recovery and delivery accounting in isolated databases."""
import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from opencompany.provider import NoGeneration
from opencompany.runtime import Company
from opencompany.templates import DIRECTORY
from test_runtime import GOAL, TEST_KEY, plan


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "company.db"
        self.calls = []
        self.faults = set()
        self.template = json.loads((DIRECTORY / "launch.json").read_text())
        self.c = self.open()

    def open(self):
        return Company(self.db, lambda *_: self.provide, background=False)

    def provide(self, tier, prompt, raw):
        data = json.loads(raw)
        self.calls.append(data)
        if data["task_id"] in self.faults:
            raise NoGeneration("test rejected")
        if data["task_id"] == "plan":
            return plan(), 100, 30
        return dict(artifact="Our first post.", verdict="pass"), 122, 44

    def drain(self):
        for _ in range(40):
            if not self.c.tick():
                return [i for i in self.c.state["inbox"] if i["status"] == "pending"]
        self.fail("Did not reach a stable state")

    def begin(self):
        self.c.start("Write a post", TEST_KEY, "2", template=self.template, effort="auto")
        team, = self.drain()
        self.c.decide(team["id"], True)

    def request(self, task):
        return dict(action="retry", key=TEST_KEY, run_id=self.c.state["run"]["id"],
                    task_id=task, attempt_id=self.c.find(task)["attempt_id"])

    def test_recover_only_review_across_restart_and_reject_stale_retry(self):
        self.begin()
        self.faults.add("check")
        self.assertEqual(self.drain(), [])
        before = self.request("check")
        initial = self.c.artifact_for(self.c.find("deliver")).copy()
        self.c = self.open()
        self.c.control(**before)
        with self.assertRaises(ValueError):
            self.c.control(**before)
        self.drain()
        with self.assertRaises(ValueError):
            self.c.control(**before)  # even after the newer attempt has failed
        current = self.request("check")
        self.assertNotEqual(before["attempt_id"], current["attempt_id"])
        with self.assertRaises(ValueError):
            self.c.control(**dict(current, run_id="other"))
        self.faults.clear()
        self.c.control(**current)
        item, = self.drain()
        self.assertEqual(item["source"], "deliver")
        self.assertEqual(self.c.artifact_for(self.c.find("deliver"))["text"], initial["text"])
        self.assertEqual(sum(c["final"] for c in self.calls), 1)
        self.assertEqual(sum(c["role"] == "法务" for c in self.calls), 1)
        self.assertEqual(sum(c["task_id"] == "check" for c in self.calls), 3)
        self.assertEqual(self.c.state["run"]["held"], 0)

    def test_recover_one_failed_branch_does_not_replay_its_sibling(self):
        self.c.start(GOAL, TEST_KEY, "2")
        self.faults.update(["copy", "visual"])
        self.drain()
        self.faults.clear()
        self.c.control(**self.request("copy"))
        self.drain()
        self.assertEqual(self.c.find("visual")["status"], "failed")
        self.assertEqual(self.c.find("review")["status"], "done")
        self.c.control(**self.request("visual"))
        item, = self.drain()
        self.assertEqual(item["kind"], "acceptance")
        self.assertEqual([d["task_id"] for d in self.calls].count("copy"), 2)
        self.assertEqual([d["task_id"] for d in self.calls].count("review"), 1)

    def test_timeout_switch_run_and_late_settlement(self):
        self.c.start(GOAL, TEST_KEY, "2")
        work = self.c.prepare()
        sent, release = threading.Event(), threading.Event()

        def slow(*args):
            sent.set()
            release.wait(15)
            return plan(), 400, 150, 7

        worker = threading.Thread(target=self.c.execute, args=((*work[:-1], slow),))
        worker.start()
        self.addCleanup(release.set)
        self.assertTrue(sent.wait(5))
        self.assertFalse(self.c.execute(work))
        self.assertEqual(self.calls, [])
        with self.c.cv:
            self.c.watch(work[3]["started"] + self.c.STUCK + 1)
        self.drain()
        previous = self.c.state["run"]["id"]
        self.c.start("New team", TEST_KEY, "1")
        live = self.c.snapshot()
        release.set()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(live, self.c.snapshot())
        old = self.c.history(previous)
        self.assertEqual(old["run"]["held"], 0)
        self.assertGreater(old["run"]["spent"], 0)
        self.assertEqual(old["ledger"][0]["tools"], 7)
        self.assertEqual(old["artifacts"], [])
        self.c.late(work[0], work[2], work[3], 400, 150, 7, False)
        self.assertEqual(old, self.c.history(previous))
        self.assertEqual(live, self.c.snapshot())

    def test_template_checks_and_revision_totals(self):
        self.template["criteria"] = "附上链接 https://example.org/work，最多 10 字符，保留原文「Welcome」"
        self.begin()
        item, = self.drain()
        self.assertEqual(self.c.find("check")["verdict"], "needs_ceo")
        checks = self.calls[-2]["constraint_checks"]
        self.assertEqual({c["kind"] for c in checks if not c["ok"]}, {"url", "literal", "length"})
        for check in checks:
            self.assertIn(check["detail"], item["detail"])
        self.c.decide(item["id"], False, "请修订")
        updated, = self.drain()
        self.c.decide(updated["id"], True)
        snapshot = self.c.snapshot()
        run = snapshot["run"]
        for s in (snapshot, self.c.history(run["id"])):
            first, second = [a["costs"] for a in s["artifacts"] if a.get("final")]
            self.assertEqual((first["calls"], second["calls"]), (4, 3))
            self.assertGreater(first["preparation"], 0)
            self.assertEqual(second["preparation"], 0)
            self.assertEqual(first["settled"] + second["settled"], run["spent"])
            for bill in (first, second):
                self.assertEqual(bill["settled"], sum(bill[k] for k in ("preparation", "writing", "review", "legal")))
                self.assertEqual(bill["uncertain"], 0)
        self.assertEqual(len(self.calls), 7)
        self.assertNotIn("costs", self.c.artifact_for(self.c.find("deliver")))

    def test_uncertain_review_not_double_charged(self):
        self.begin()
        self.c.tick()
        self.c.tick()
        work = self.c.prepare()
        self.assertEqual(work[0]["id"], "check")
        def timeout(*_):
            raise TimeoutError
        self.c.execute((*work[:-1], timeout))
        self.drain()
        self.assertFalse(self.c.execute(work))
        self.c.control(**self.request("check"))
        self.drain()
        s = self.c.snapshot()
        bill, = [a["costs"] for a in s["artifacts"] if a.get("final")]
        self.assertGreater(bill["uncertain"], 0)
        self.assertEqual(bill["uncertain"], s["run"]["held"])
        self.assertEqual(bill["settled"], s["run"]["spent"])
        self.assertEqual(bill["calls"], 5)

    def test_partial_review_failure_rolls_back_before_recovery(self):
        self.begin()
        self.c.tick()
        self.c.tick()
        # A failure between recording the review and scheduling legal must not
        # leave a second, orphaned review or cause the author to write again.
        with patch.object(self.c, "legal_review", side_effect=ValueError("interrupted")):
            self.c.tick()
        self.assertFalse(any(d["task"] == "check" for d in self.c.state["artifacts"]))
        self.assertNotIn("verdict", self.c.find("check"))
        item, = self.drain()
        self.assertEqual(item["kind"], "acceptance")
        self.assertEqual(sum(d["task"] == "check" for d in self.c.state["artifacts"]), 1)
        self.assertEqual(sum(d["final"] for d in self.calls), 1)
        self.assertEqual(len(self.c.state["ledger"]), 5)

    def test_interrupted_review_can_resume_without_restarting_the_writer(self):
        self.begin()
        self.c.tick()
        self.c.tick()
        with self.c.cv:
            work = self.c.prepare()
        self.assertEqual(work[0]["id"], "check")
        self.c = self.open()
        self.assertEqual(self.c.state["run"]["status"], "failed")
        self.assertFalse(self.c.execute(work))
        self.c.control(**self.request("check"))
        item, = self.drain()
        self.assertEqual(item["kind"], "acceptance")
        self.assertEqual(sum(d["final"] for d in self.calls), 1)
        self.assertEqual(self.c.state["run"]["held"], work[3]["reservation"])
