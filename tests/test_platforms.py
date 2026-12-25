import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.provider import (PLATFORMS, Anthropic, Chat, NoGeneration, OpenAI, catalog,
                                  connect, connection, cost, rate, tiers)
from opencompany.runtime import Company
from test_runtime import GOAL, TEST_KEY, plan


class CatalogTest(unittest.TestCase):
    def test_every_platform_builds_a_connection(self):
        for name, p in PLATFORMS.items():
            custom = {} if "models" in p else dict(model="vendor/model-1", input_price="1.25", output_price="10")
            if "base_url" not in p:
                custom["base_url"] = "https://llm.example.com/v1/"
            c = connection("c1", name, **custom)
            self.assertEqual(set(c["tiers"]), {"standard", "senior"})
            self.assertNotIn('"key"', json.dumps(c))
            self.assertIn(type(connect("k", c)), (OpenAI, Anthropic, Chat))
        self.assertEqual(connection("c1", "custom", **custom)["base_url"], "https://llm.example.com/v1")
        self.assertEqual(rate("0.47"), 47)
        self.assertEqual(cost(tiers(PLATFORMS["anthropic"]["models"])["senior"], 1_000_000, 1_000_000), 24_000_000)
        self.assertTrue(connection("c1", "ollama", model="qwen3")["keyless"])
        self.assertEqual(connection("c1", "ollama", model="qwen3")["tiers"]["senior"]["output_rate"], 0)
        self.assertTrue(all(p["pricing"].startswith("https://") for p in catalog().values() if p["models"]))

    def test_rejects_unsafe_or_incomplete_custom_settings(self):
        for custom in (dict(base_url="http://llm.example.com/v1", model="m", input_price="1", output_price="1"),
                       dict(base_url="https://llm.example.com/?x=1", model="m", input_price="1", output_price="1"),
                       dict(base_url="https://llm.example.com", model="m", input_price="1e3", output_price="1"),
                       dict(base_url="https://llm.example.com", model="", input_price="1", output_price="1"),
                       dict(base_url="https://llm.example.com", model="m")):
            with self.assertRaises(ValueError):
                connection("c1", "custom", **custom)
        with self.assertRaises(ValueError):
            connection("c1", "unknown")


class KeyTest(unittest.TestCase):
    def test_keys_from_any_provider_are_accepted_and_bad_ones_explained(self):
        from opencompany.workflow import api_key
        for key in ("sk-" + "proj-Abc_123-xyz", "id123.secretXYZ", "abc+def/ghi==", "user@gateway:token-42"):
            self.assertEqual(api_key(key), key)
        self.assertEqual(api_key("  sk-test-0000000000\u200b\n"), "sk-test-0000000000")
        for bad, reason in (("", "还没有填"), ("   ", "还没有填"), ("short", "长度不对，收到 5 个字符"),
                            ("sk-有中文的密钥-000", "不能用的字符"), ("sk-two words-000", "不能用的字符"), (None, "请输入")):
            with self.assertRaises(ValueError) as error:
                api_key(bad)
            self.assertIn(reason, str(error.exception))
            self.assertNotIn("sk-", str(error.exception))


class AdapterTest(unittest.TestCase):
    def test_chat_completions(self):
        tier = tiers(PLATFORMS["deepseek"]["models"])["standard"]
        class Fake(Chat):
            def post(self, route, body):
                assert route == "/chat/completions" and body["max_tokens"] == tier.output
                assert body["messages"][0]["role"] == "system" and "tools" not in body
                return dict(usage=dict(prompt_tokens=30, completion_tokens=9), choices=[
                    dict(finish_reason=self.finish, message=dict(content='```json\n{"x": 1}\n```'))])
        a = Fake("k", "https://api.deepseek.com")
        a.finish = "stop"
        self.assertEqual(a(tier, "Return JSON", "任务"), ({"x": 1}, 30, 9))
        a.finish = "length"
        self.assertEqual(a(tier, "Return JSON", "任务"), (None, 30, 9))
        with self.assertRaises(NoGeneration):
            a(tier, "Return JSON", "长" * 22000)

    def test_anthropic_messages(self):
        tier = tiers(PLATFORMS["anthropic"]["models"])["senior"]
        class Fake(Anthropic):
            def post(self, route, body):
                if route == "/messages/count_tokens":
                    assert "max_tokens" not in body
                    return {"input_tokens": self.count}
                assert body["max_tokens"] == tier.output and body["system"] == "Return JSON" and "thinking" not in body
                return dict(stop_reason="end_turn", usage=dict(input_tokens=40, output_tokens=12),
                            content=[dict(type="thinking", thinking=""), dict(type="text", text='{"x": 2}')])
        a = Fake("k", "https://api.anthropic.com/v1")
        a.count = 40
        self.assertEqual(a(tier, "Return JSON", "task"), ({"x": 2}, 40, 12, 0))
        self.assertEqual(a.headers()["x-api-key"], "k")
        a.count = 64000
        with self.assertRaises(NoGeneration):
            a(tier, "Return JSON", "task")


class CompanyTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.used = []

    def company(self):
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                self.used.append((item["role"], conn["platform"], key, tier.model))
                if item["task_id"] == "plan":
                    return plan(), 400, 100
                return dict(artifact=item["task"], verdict="pass"), 100, 50
            return call
        return Company(self.db, factory, background=False)

    def test_members_use_their_own_platform_key_and_price(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "1", platform="deepseek")
        self.assertTrue(c.tick())
        self.assertEqual(self.used[-1], ("运营负责人", "deepseek", TEST_KEY, "deepseek-flash"))
        self.assertEqual(c.state["run"]["spent"], cost(tiers(PLATFORMS["deepseek"]["models"])["standard"], 400, 100))
        c.connect("anthropic", "second-test-key")
        with self.assertRaises(ValueError):
            c.staff("update", "pr", provider="c9")
        c.staff("update", "pr", provider="c2", tier="senior")
        before = c.state["run"]["spent"]
        self.assertTrue(c.tick())
        self.assertEqual(self.used[-1], ("product", "anthropic", "second-test-key", "claude-opus-5-5"))
        self.assertEqual(c.state["run"]["spent"] - before, cost(tiers(PLATFORMS["anthropic"]["models"])["senior"], 100, 50))
        snapshot = json.dumps(c.snapshot())
        self.assertNotIn(TEST_KEY, snapshot)
        self.assertNotIn("second-test-key", snapshot)
        # After a restart every platform in use needs its key again.
        c = self.company()
        self.assertEqual(c.state["run"]["status"], "needs_key")
        with self.assertRaises(ValueError):
            c.control("resume", TEST_KEY)
        c.control("resume", keys={"c1": TEST_KEY, "c2": "second-test-key"})
        self.assertEqual(c.state["run"]["status"], "running")
        self.assertEqual([x["ready"] for x in c.snapshot()["run"]["connections"]], [True, True])

    def test_ceo_adds_and_removes_members(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "1")
        c.tick()
        c.staff("add", name="本地化编辑", department="marketing", tier="standard", instruction="补一版英文标题")
        added = c.state["agents"][-1]
        self.assertEqual(c.state["tasks"][-1]["agent"], added["id"])
        # qa only reviews mk's copy. Removing mk hands its draft to someone who is not the reviewer.
        c.staff("remove", "mk")
        copy = c.find("copy")
        self.assertNotIn(copy["agent"], ("mk", "qa"))
        c.staff("remove", "qa")
        self.assertNotEqual(c.find("review")["agent"], copy["agent"])
        with self.assertRaises(ValueError):
            c.staff("remove", "coo")
        with self.assertRaises(ValueError):
            c.staff("update", "mk", tier="senior")
        for _ in range(40):
            if not c.tick():
                break
        s = c.snapshot()
        self.assertEqual(s["inbox"][-1]["kind"], "acceptance")
        self.assertNotIn("mk", [a["id"] for a in s["agents"] if a["status"] != "removed"])
        self.assertFalse(any(role in ("marketing", "qa") for role, *_ in self.used))
        final = next(t for t in s["tasks"] if t.get("final"))
        self.assertIn(c.state["tasks"][6]["id"], final["deps"])
        with self.assertRaises(ValueError):
            c.staff("add", name="迟到的人", department="ops", tier="standard", instruction="x")

    def test_local_model_needs_no_key_and_costs_nothing(self):
        c = self.company()
        c.start(GOAL, "", "1", platform="ollama", model="qwen3:8b")
        c.tick()
        self.assertEqual(self.used[-1][1:], ("ollama", "", "qwen3:8b"))
        self.assertEqual(c.state["run"]["spent"], 0)
        c = self.company()
        self.assertEqual(c.state["run"]["status"], "needs_key")
        c.control("resume")
        self.assertEqual(c.state["run"]["status"], "running")


if __name__ == "__main__":
    unittest.main()
