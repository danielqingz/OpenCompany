"""A member must never be left "working" with no explanation."""
import contextlib
import io
import json
import unittest
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from opencompany.provider import NoGeneration, Passing
from opencompany.runtime import Company
from test_runtime import GOAL, TEST_KEY, plan


class GuardTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.reject = False

    def company(self):
        def factory(key, conn):
            def call(tier, instructions, raw):
                if self.reject:
                    raise NoGeneration("平台拒绝了请求（401）：Incorrect API key")
                item = json.loads(raw)
                if item["task_id"] == "plan":
                    return plan(), 400, 100
                return dict(artifact=item["task"], verdict="pass"), 100, 50
            return call
        c = Company(self.db, factory, background=False)
        c.start(GOAL, TEST_KEY, "1")
        return c

    def retry(self, c):
        while c.tick():  # Let everything that can still run finish. Then the project asks for a retry.
            pass
        self.assertEqual(c.state["run"]["status"], "failed")
        c.control("retry", TEST_KEY)

    def assert_released(self, c, task_id):
        self.assertEqual(c.find(task_id)["status"], "failed")
        self.assertTrue(c.find(task_id)["retryable"])
        self.assertFalse(any(a["status"] == "working" for a in c.state["agents"]))
        self.assertFalse(any(e["status"] == "reserved" for e in c.state["ledger"]))

    def test_a_rejected_request_frees_the_member_and_says_why(self):
        self.reject = True
        c = self.company()
        c.tick()
        self.assert_released(c, "plan")
        self.assertEqual((c.state["run"]["spent"], c.state["run"]["held"]), (0, 0))
        self.assertIn("401", c.state["events"][-1]["detail"])

    def test_a_bug_while_settling_frees_the_member(self):
        c = self.company()
        c.tick()
        with patch.object(c, "accept", side_effect=RuntimeError("boom")), contextlib.redirect_stderr(io.StringIO()):
            c.tick()
        self.assert_released(c, "brief")
        self.assertIn("内部错误（RuntimeError: boom）", c.state["events"][-1]["detail"])
        self.retry(c)
        c.tick()
        self.assertEqual(c.find("brief")["status"], "done")
        # The same holds for the dispatcher itself: the company pauses instead of going silent.
        with contextlib.redirect_stderr(io.StringIO()):
            c.crashed(KeyError("x"))
        self.assertEqual(c.state["run"]["status"], "paused")
        self.assertIn("项目已暂停", c.state["events"][-1]["detail"])

    def test_an_unusable_reply_says_what_was_wrong(self):
        for n, (reply, wrong) in enumerate((({"verdict": "pass"}, "缺少 'artifact'"), ({"artifact": ""}, "无效文本"))):
            seen = []
            def call(tier, instructions, raw, reply=reply):
                seen.append(json.loads(raw).get("format_error"))
                return (plan(), 400, 100) if len(seen) == 1 else (reply, 100, 50)
            c = Company(Path(self.db).with_name(f"{n}.db"), lambda *_: call, background=False)
            c.start(GOAL, TEST_KEY, "1")
            c.tick(); c.tick()
            # The first bad reply is retried once, and the member is told what was wrong with it.
            self.assertEqual((c.find("brief")["status"], c.state["events"][-1]["kind"]), ("queued", "retrying"))
            c.tick()
            self.assertEqual(seen, [None, None, wrong])
            self.assertEqual(c.find("brief")["status"], "failed")
            self.assertIn("模型返回的内容不符合要求：" + wrong, c.state["events"][-1]["detail"])

    def test_long_handovers_are_shortened_and_follow_ups_do_not_chain(self):
        seen = {}
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                seen[item["task"]] = item
                if item["task_id"] == "plan":
                    return plan(), 400, 100
                data = dict(artifact="开头。" + "很长的方案正文。" * 2000 + "结尾。", verdict="pass")
                if not item["review"] and not item["final"]:  # Everyone tries to hand off one more task.
                    data["action"] = dict(kind="task", title="再拆一层：" + item["task"][:20], detail="继续细化", agent="op")
                return data, 100, 50
            return call
        c = Company(self.db, factory, background=False)
        c.rules(token_limits={"total": 26000, "output": 8000})
        c.start(GOAL, TEST_KEY, "5")
        for _ in range(60):
            if not c.tick():
                break
        self.assertEqual(c.state["inbox"][-1]["kind"], "acceptance")  # 16,000-character drafts did not sink it.
        handed = seen["审核招募文字"]["dependencies"][0]
        original = "招募文字 v1: 开头。" + "很长的方案正文。" * 2000 + "结尾。"
        self.assertLess(len(handed), len(original))
        self.assertTrue("开头。" in handed and handed.endswith("结尾。") and "中间略去" in handed)
        self.assertIn("shortened", seen["审核招募文字"])
        self.assertIn("shortened", [e["kind"] for e in c.state["events"]])
        titles = [t["title"] for t in c.state["tasks"]]
        self.assertTrue(any(x.startswith("再拆一层：活动定位") for x in titles))
        self.assertFalse(any(x.startswith("再拆一层：再拆一层") for x in titles))

    def test_rate_limit_is_safe_to_retry_but_ambiguous_billing_requires_confirmation(self):
        faults = iter([Passing("平台拒绝了请求（429）：rate limited"), TimeoutError("dropped"), None])
        def call(tier, instructions, raw):
            fault = next(faults)
            if fault:
                raise fault
            return plan(), 400, 100
        c = Company(self.db, lambda *_: call, background=False)
        c.start(GOAL, TEST_KEY, "1")
        c.tick()
        self.assertEqual((c.find("plan")["status"], c.state["events"][-1]["kind"]), ("queued", "retrying"))
        self.assertIn("15 秒后自动再试", c.state["events"][-1]["detail"])
        self.assertFalse(c.tick())                       # Not before its turn.
        self.assertEqual(c.state["run"]["status"], "running")
        c.find("plan")["wait_until"] = 0
        c.tick()                                         # The connection drops: the reservation stays held.
        self.assertEqual(c.state["ledger"][-1]["status"], "uncertain")
        self.assertIn("可能已计费", c.state["events"][-1]["detail"])
        self.assertFalse(c.tick())
        self.assertEqual(len(c.state["ledger"]), 2)
        self.retry(c)
        c.tick()
        self.assertEqual(c.find("plan")["status"], "done")
        self.assertEqual(c.state["run"]["held"], c.state["ledger"][1]["reservation"])
        # A wrong key is not a passing problem and is never retried by itself.
        self.reject = True
        self.db = Path(self.db).with_name("wrong-key.db")
        c2 = self.company()
        c2.tick()
        self.assertEqual(c2.find("plan")["status"], "failed")

    def test_a_call_that_never_returns_is_reported_then_released(self):
        c = self.company()
        c.tick()
        with c.cv:
            work = c.prepare()  # Dispatched. The platform has not answered.
        entry = work[3]
        started, release = threading.Event(), threading.Event()
        def slow(*args):
            started.set()
            release.wait(10)
            return work[-1](*args)
        thread = threading.Thread(target=c.execute, args=((*work[:-1], slow),))
        thread.start()
        self.addCleanup(release.set)
        self.assertTrue(started.wait(3))
        self.assertEqual(c.find("brief")["status"], "running")
        with c.cv:
            c.watch(entry["started"] + 60)
            self.assertEqual(c.state["events"][-1]["kind"], "started_task")
            c.watch(entry["started"] + 130)
            c.watch(entry["started"] + 140)
        self.assertEqual([e["kind"] for e in c.state["events"]].count("slow"), 1)
        self.assertIn("已等待模型平台 2 分钟", c.state["events"][-1]["detail"])
        with c.cv:
            c.watch(entry["started"] + 301)
        self.assert_released(c, "brief")
        self.assertIn("等了 5 分钟", c.state["events"][-1]["detail"])
        held = c.state["run"]["held"]
        self.assertEqual((entry["status"], held), ("uncertain", entry["reservation"]))
        # The answer arrives after all. It is paid for and not used.
        spent = c.state["run"]["spent"]
        self.assertFalse(c.execute(work))  # A second worker must not send it again.
        release.set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual((entry["status"], c.state["run"]["held"]), ("settled", 0))
        self.assertGreater(c.state["run"]["spent"], spent)
        self.assertEqual(c.find("brief")["status"], "failed")
        self.assertFalse(any(a["task"] == "brief" for a in c.state["artifacts"]))
        self.retry(c)
        for _ in range(40):
            if not c.tick():
                break
        self.assertEqual(c.state["inbox"][-1]["kind"], "acceptance")


if __name__ == "__main__":
    unittest.main()
