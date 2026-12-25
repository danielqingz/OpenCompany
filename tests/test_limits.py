import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.provider import (LIMITS, PLATFORMS, Anthropic, Chat, NoGeneration, OpenAI, Tier,
                                  cost, input_room, reserve_tokens, tiers, token_limits, with_tools)
from opencompany.runtime import Company
from opencompany.workflow import reserve_for
from test_runtime import GOAL, TEST_KEY, plan


class LimitsSettingsTest(unittest.TestCase):
    def test_defaults_and_validation(self):
        self.assertEqual(LIMITS, {"standard": (48000, 16000), "senior": (96000, 32000)})
        self.assertEqual(token_limits({"total": None, "output": None}), {"total": None, "output": None})
        self.assertEqual(token_limits({"total": "unlimited", "output": 32000}),
                         {"total": "unlimited", "output": 32000})
        for bad in ({"total": 1000, "output": 2000}, {"total": True, "output": None},
                    {"total": 0, "output": None}, {"total": 64, "output": 65},
                    {"output": 10**8}, {"other": 1}, [], {"total": 2_000_001}):
            with self.assertRaises(ValueError, msg=bad):
                token_limits(bad)
        self.assertEqual(token_limits({"total": "200", "output": "64"}), {"total": 200, "output": 64})

    def test_settings_persist_and_apply_to_current_and_later_projects(self):
        with TemporaryDirectory() as temp:
            db = Path(temp) / "test.db"
            c = Company(db, lambda *_: None, background=False)
            self.assertEqual(c.rules_view()["token_limits"], {"total": None, "output": None})
            self.assertEqual(c.rules_view()["token_defaults"]["standard"], {"total": 48000, "output": 16000})
            c.rules(token_limits={"total": "unlimited", "output": 32000})
            self.assertEqual(c.rules_view()["token_limits"], {"total": "unlimited", "output": 32000})
            c = Company(db, lambda *_: None, background=False)
            self.assertEqual(c.rules_view()["token_limits"], {"total": "unlimited", "output": 32000})
            with self.assertRaises(ValueError):
                c.rules(token_limits={"total": 1000, "output": 2000})
            with self.assertRaises(ValueError):
                c.rules(token_limits={"unknown": 1})
            c.rules(token_limits={"total": 60000, "output": None})
            c.start(GOAL, TEST_KEY, "5")
            coo, t = c.state["agents"][0], c.find("plan")
            tier = c.task_tier(t, coo)
            self.assertEqual((tier.salary, tier.output), (52000, 8000))
            self.assertEqual(tier.salary - tier.output, 44000)  # Input room stays 60,000 - 16,000.
            c.rules(token_limits={"total": "unlimited", "output": "unlimited"})
            self.assertEqual([e["kind"] for e in c.state["events"]].count("limits_updated"), 1)
            tier = c.task_tier(t, coo)
            self.assertEqual((tier.salary, tier.output), (None, None))
            self.assertEqual(reserve_for(tier), cost(tier, 32000, 16000))

    def test_unlimited_tiers_keep_a_finite_reservation(self):
        with TemporaryDirectory() as temp:
            c = Company(Path(temp) / "test.db", lambda *_: None, background=False)
            c.start(GOAL, TEST_KEY, "5")
            coo, t = c.state["agents"][0], c.find("plan")
            c.rules(token_limits={"total": None, "output": "unlimited"})
            tier = c.task_tier(t, coo)
            self.assertEqual((tier.salary, tier.output), (48000, None))
            self.assertEqual(reserve_tokens(tier), (0, 48000))
            self.assertEqual(input_room(tier), 48000)
            c.rules(token_limits={"total": "unlimited", "output": 32000})
            tier = c.task_tier(t, coo)
            self.assertEqual((tier.salary, tier.output), (None, 8000))
            self.assertEqual(reserve_tokens(tier), (32000, 8000))
            self.assertIsNone(input_room(tier))


class AdapterUnlimitedTest(unittest.TestCase):
    def test_unlimited_omits_max_tokens_and_detects_truncation_and_reasoning(self):
        tier = Tier("m", 100, 200, 48000, None)
        class FakeChat(Chat):
            def post(self, route, body):
                assert "max_tokens" not in body and body["model"] == "m"
                return dict(usage=dict(prompt_tokens=30, completion_tokens=9000,
                                       completion_tokens_details=dict(reasoning_tokens=7000)),
                            choices=[dict(finish_reason="length", message=dict(content='{"artifact":"cut'))])
        a = FakeChat("k", "https://example.com/v1")
        self.assertEqual(a(tier, "Return JSON", "x"), (None, 30, 9000))
        self.assertTrue(a.truncated)
        self.assertEqual(a.reasoning, 7000)
        with self.assertRaises(NoGeneration):
            a(replace(tier, salary=100), "Return JSON", "x" * 5000)

        class FakeOpenAI(OpenAI):
            def post(self, route, body):
                if route == "/input_tokens":
                    return {"input_tokens": 10}
                assert "max_output_tokens" not in body
                return dict(status="incomplete", incomplete_details=dict(reason="max_output_tokens"),
                            usage=dict(input_tokens=10, output_tokens=9000,
                                       output_tokens_details=dict(reasoning_tokens=8000)), output=[])
        b = FakeOpenAI("k", "https://api.openai.com/v1")
        self.assertEqual(b(tier, "Return JSON", "x"), (None, 10, 9000, 0))
        self.assertTrue(b.truncated and b.reasoning == 8000)

        class FakeAnthropic(Anthropic):
            expected = 64000
            def post(self, route, body):
                if route == "/messages/count_tokens":
                    return {"input_tokens": 10}
                assert body["max_tokens"] == self.expected
                return dict(stop_reason="max_tokens", usage=dict(input_tokens=10, output_tokens=9000), content=[])
        uncapped = Tier("m", 100, 200, None, None)
        d = FakeAnthropic("k", "https://api.anthropic.com/v1")
        self.assertEqual(d(uncapped, "Return JSON", "x"), (None, 10, 9000, 0))
        self.assertTrue(d.truncated)
        # A finite total cap stays a numeric ceiling for Anthropic.
        capped = Tier("claude", 100, 200, 20000, None)
        e = FakeAnthropic("k", "https://api.anthropic.com/v1")
        e.expected = 20000
        self.assertEqual(e(capped, "Return JSON", "x")[0], None)

    def test_tools_add_room_without_breaking_unlimited_total(self):
        unlimited = Tier("m", 100, 200, None, 1000)
        self.assertIsNone(with_tools(unlimited, "openai").salary)
        self.assertTrue(with_tools(unlimited, "openai").tools)


class TruncationRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "test.db"

    def company(self, reply):
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                return reply(tier, item)
            return call
        return Company(self.db, factory, background=False)

    def test_truncated_task_retries_with_a_larger_budget_and_reserves_it(self):
        seen = []

        def reply(tier, item):
            if item["task_id"] == "plan":
                return plan(), 400, 100
            seen.append((item["task_id"], tier.output, tier.salary))
            if item["task_id"] == "brief" and sum(x[0] == "brief" for x in seen) == 1:
                return None, 100, tier.output
            return dict(artifact=item["task"] + "产物", verdict="pass"), 100, 50

        c = self.company(reply)
        c.start(GOAL, TEST_KEY, "5")
        for _ in range(30):
            if not c.tick():
                break
        brief = [x for x in seen if x[0] == "brief"]
        self.assertEqual(brief[:2], [("brief", 8000, 40000), ("brief", 16000, 48000)])
        ledger = [e for e in c.state["ledger"] if e["task"] == "brief"]
        self.assertEqual((ledger[0]["status"], ledger[0]["truncated"], ledger[0]["output"]), ("settled", True, 8000))
        self.assertLess(ledger[0]["reservation"], ledger[1]["reservation"])
        self.assertEqual(c.state["run"]["held"], 0)
        self.assertEqual(c.state["run"]["spent"], sum(e["cost"] for e in c.state["ledger"]))
        retry = [e for e in c.state["events"] if e["kind"] == "retrying" and "提高到 16000" in e["detail"]]
        self.assertEqual(len(retry), 1)
        self.assertEqual(c.find("brief")["status"], "done")

    def test_truncation_at_the_configured_cap_explains_how_to_raise_it(self):
        def reply(tier, item):
            if item["task_id"] == "plan":
                return plan(), 400, 100
            if item["task_id"] == "brief":
                return None, 100, tier.output
            return dict(artifact=item["task"] + "产物", verdict="pass"), 100, 50

        c = self.company(reply)
        c.rules(token_limits={"total": None, "output": 4000})
        c.start(GOAL, TEST_KEY, "5")
        for _ in range(20):
            if not c.tick():
                break
        brief = c.find("brief")
        self.assertEqual((brief["status"], brief.get("retryable"), brief.get("attempts")), ("failed", True, 1))
        last = [e for e in c.state["events"] if e["kind"] == "failed"][-1]["detail"]
        self.assertIn("输出达到上限（4000 tokens）被截断", last)
        self.assertIn("gpt-5.4-mini", last)
        self.assertIn("高级", last)
        self.assertEqual(c.state["run"]["held"], 0)

    def test_unlimited_limits_do_not_halt_on_large_usage_but_record_the_overrun(self):
        def reply(tier, item):
            if item["task_id"] == "plan":
                return plan(), 100000, 50000
            return dict(artifact=item["task"] + "产物", verdict="pass"), 1000, 500

        c = self.company(reply)
        c.rules(token_limits={"total": "unlimited", "output": "unlimited"})
        c.start(GOAL, TEST_KEY, "10")
        self.assertTrue(c.tick())
        self.assertEqual(c.find("plan")["status"], "done")
        state = c.state["run"]
        self.assertFalse(state.get("halted"))
        self.assertNotEqual(state["status"], "paused")
        self.assertIn("usage_overrun", [e["kind"] for e in c.state["events"]])
        ledger = c.state["ledger"][0]
        self.assertFalse(ledger.get("truncated", False))
        self.assertEqual(c.state["run"]["spent"], ledger["cost"])


if __name__ == "__main__":
    unittest.main()
