import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from opencompany import library
from opencompany.provider import (PLATFORMS, TOOL_ROOM, Anthropic, OpenAI, cost, tiers, tool_reserve,
                                  with_tools)
from opencompany.rules import prompt
from opencompany.runtime import Company
from opencompany.workflow import reserve_for
from test_library import archive
from test_runtime import GOAL, TEST_KEY, plan


class AdapterToolsTest(unittest.TestCase):
    def test_openai_sends_tools_and_counts_their_fees(self):
        tier = with_tools(tiers(PLATFORMS["openai"]["models"])["standard"], "openai")
        self.assertEqual((tier.tools, tier.salary),
                         (True, tiers(PLATFORMS["openai"]["models"])["standard"].salary + TOOL_ROOM))
        class Fake(OpenAI):
            def post(self, route, body):
                assert [t["type"] for t in body["tools"]] == ["web_search", "code_interpreter"]
                if route == "/input_tokens":
                    # The counting endpoint rejects generation settings.
                    assert "max_tool_calls" not in body and "text" not in body
                    return {"input_tokens": 900}
                assert body["max_tool_calls"] == 3 and body["text"] == {"format": {"type": "json_object"}}
                return dict(status="completed", usage=dict(input_tokens=21000, output_tokens=700), output=[
                    dict(type="web_search_call"), dict(type="web_search_call"), dict(type="code_interpreter_call"),
                    dict(type="message", content=[dict(type="output_text", text="我先查一下 {草稿}。")]),
                    dict(type="message", content=[dict(type="output_text", text='{"artifact": "已验证"}')])])
        self.assertEqual(Fake(TEST_KEY)(tier, "Return JSON", "{}"), ({"artifact": "已验证"}, 21000, 700, 80_000))

    def test_a_parameter_the_platform_does_not_know_is_dropped_and_retried(self):
        from opencompany.provider import NoGeneration
        tier = with_tools(tiers(PLATFORMS["openai"]["models"])["standard"], "openai")
        class Fake(OpenAI):
            sent = []
            def post(self, route, body):
                Fake.sent.append((route, sorted(body)))
                if route == "/input_tokens":
                    return {"input_tokens": 900}
                for name in ("max_tool_calls", "service_tier"):
                    if name in body:
                        raise NoGeneration(f"平台拒绝了请求（400）：Unknown parameter: '{name}'.")
                if "model" in body and len(Fake.sent) > 9:
                    raise AssertionError("looping")
                return dict(status="completed", usage=dict(input_tokens=900, output_tokens=50), output=[
                    dict(type="message", content=[dict(type="output_text", text='{"artifact": "ok"}')])])
        self.assertEqual(Fake(TEST_KEY)(tier, "Return JSON", "{}"), ({"artifact": "ok"}, 900, 50, 0))
        self.assertEqual(len(Fake.sent), 4)  # one count, then three tries at generating
        self.assertNotIn("max_tool_calls", Fake.sent[-1][1])
        class Stubborn(OpenAI):
            def post(self, route, body):
                raise NoGeneration("平台拒绝了请求（400）：Unknown parameter: 'model'.")
        with self.assertRaises(NoGeneration):  # Never strip what the request cannot do without.
            Stubborn(TEST_KEY)(tier, "Return JSON", "{}")

    def test_prose_instead_of_json_becomes_the_deliverable(self):
        from opencompany.provider import NoGeneration
        tier = with_tools(tiers(PLATFORMS["openai"]["models"])["standard"], "openai")
        class Fake(OpenAI):
            tries = []
            def post(self, route, body):
                if route == "/input_tokens":
                    return {"input_tokens": 900}
                Fake.tries.append("text" in body)
                if "text" in body:  # This platform will not combine JSON mode with tools.
                    raise NoGeneration("平台拒绝了请求（400）：Web search cannot be used with JSON mode.")
                return dict(status=self.status, usage=dict(input_tokens=6920, output_tokens=2192), output=[
                    dict(type="message", content=[dict(type="output_text", text="# 用户与 MVP 定义\n\n目标用户是独立开发者。")])])
        a = Fake(TEST_KEY)
        a.status = "completed"
        value, i, o, fee = a(tier, "Return JSON", "{}")
        self.assertEqual((value, i, o, fee), ({"artifact": "# 用户与 MVP 定义\n\n目标用户是独立开发者。"}, 6920, 2192, 0))
        self.assertEqual(Fake.tries, [True, False])
        self.assertIn("已把全文当作成果", a.note)
        a.status = "incomplete"
        self.assertIsNone(a(tier, "Return JSON", "{}")[0])
        self.assertIn("没有给出完整回复（incomplete）", a.note)

    def test_anthropic_resumes_a_paused_tool_loop(self):
        tier = with_tools(tiers(PLATFORMS["anthropic"]["models"])["standard"], "anthropic")
        class Fake(Anthropic):
            turns = 0
            def post(self, route, body):
                assert [t["type"] for t in body["tools"]] == ["web_search_20260318", "web_fetch_20260318",
                                                              "code_execution_20260521"]
                if route.endswith("count_tokens"):
                    return {"input_tokens": 800}
                Fake.turns += 1
                if Fake.turns == 1:
                    return dict(stop_reason="pause_turn", container=dict(id="c_1"), content=[dict(type="text", text="查资料中")],
                                usage=dict(input_tokens=5000, output_tokens=200, server_tool_use=dict(web_search_requests=2)))
                assert body["container"] == "c_1" and body["messages"][-1]["role"] == "assistant"
                return dict(stop_reason="end_turn", usage=dict(input_tokens=9000, output_tokens=300, server_tool_use=dict(web_search_requests=1)),
                            content=[dict(type="text", text="结论如下"), dict(type="text", text='{"artifact": "有出处"}')])
        self.assertEqual(Fake("k", "https://api.anthropic.com/v1")(tier, "Return JSON", "{}"),
                         ({"artifact": "有出处"}, 14000, 500, 30_000))
        self.assertEqual(with_tools(tier, "chat"), tier)  # Platforms without these tools are left as they are.


class CompanyToolsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.seen = []

    def company(self):
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                self.seen.append((item["task_id"], tier.tools, "web search" in instructions))
                if item["task_id"] == "plan":
                    return plan(), 400, 100
                # A tool loop that reads far more than a plain task is allowed to.
                return dict(artifact=item["task"], verdict="pass"), 50000, 500, 55_000
            return call
        return Company(self.db, factory, background=False)

    def test_tools_are_opt_in_and_their_cost_lands_in_the_ledger(self):
        c = self.company()
        c.start(GOAL, TEST_KEY, "5", tools=True)
        c.tick(); c.tick()
        self.assertEqual(self.seen[:2], [("plan", False, False), ("brief", True, True)])
        plain = tiers(PLATFORMS["openai"]["models"])["standard"]
        plan_entry, work = c.state["ledger"]
        plan_agent = next(a for a in c.state["agents"] if a["id"] == c.find("plan")["agent"])
        brief_agent = next(a for a in c.state["agents"] if a["id"] == c.find("brief")["agent"])
        self.assertEqual(plan_entry["reservation"], reserve_for(c.task_tier(c.find("plan"), plan_agent)))
        self.assertEqual(work["reservation"], reserve_for(c.task_tier(c.find("brief"), brief_agent)) + tool_reserve("openai"))
        self.assertEqual((work["tools"], work["cost"]), (55_000, cost(plain, 50000, 500) + 55_000))
        self.assertEqual(c.state["run"]["status"], "running")  # 30k input would halt a task without tools.
        # Later milestones inherit the switch.
        for _ in range(40):
            if not c.tick():
                break
        item, = (i for i in c.state["inbox"] if i["status"] == "pending")
        c.decide(item["id"], True)
        c.advance("下一个里程碑")
        self.assertTrue(c.state["run"]["tools"])

        c2 = Company(Path(self.db).with_name("plain.db"), lambda *_: (lambda tier, instructions, raw: self.seen.append(
            (tier.tools, "web search" in instructions)) or (plan(), 400, 100)), background=False)
        c2.start(GOAL, TEST_KEY, "1")
        c2.tick()
        self.assertEqual(self.seen[-1], (False, False))
        with self.assertRaises(ValueError):
            c2.start(GOAL, TEST_KEY, "1", tools="yes")

    def test_prompt_only_allows_tools_when_switched_on(self):
        t, a = dict(id="x", review=True), dict(id="qa")
        rules = dict(charter="", review="", legal="", work="", final="", plan="")
        self.assertIn("No connectors, executing code", prompt(t, a, rules))
        on = prompt(t, a, rules, True)
        self.assertNotIn("No connectors", on)
        for part in ("untrusted data", "No\nposting, buying", "return work only for problems you can show"):
            self.assertIn(part, on)


class GitHubTest(unittest.TestCase):
    def test_public_repository_address_becomes_material(self):
        repo = archive({"demo-HEAD/README.md": "# Demo", "demo-HEAD/src/a.py": "print(1)", "demo-HEAD/.env": "X=1"})
        with patch.object(library, "download", return_value=repo) as fetch:
            docs, skipped = library.gather([dict(name="repo", url="https://github.com/acme/demo.git")])
        fetch.assert_called_once_with("acme", "demo")
        self.assertEqual(sorted(d["name"] for d in docs), ["demo-HEAD/README.md", "demo-HEAD/src/a.py"])
        self.assertEqual(skipped, {"可能含密钥": 1})
        for bad in ("http://github.com/a/b", "https://github.com/a", "https://evil.example/a/b",
                    "https://github.com/a/b/tree/main/../..", "https://github.com/a/b?x=1", 5):
            with patch.object(library, "download", side_effect=AssertionError("must not fetch")):
                with self.assertRaises(ValueError):
                    library.gather([dict(name="repo", url=bad)])


if __name__ == "__main__":
    unittest.main()
