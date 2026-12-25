import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.rules import CHARTER, PROCEDURES
from opencompany.runtime import Company
import test_http
from test_runtime import GOAL, TEST_KEY, plan


class RulesTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.seen = {}

    def company(self):
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                self.seen[item["role"] + "/" + item["task"]] = instructions
                if item["task_id"] == "plan":
                    return plan(), 400, 100
                return dict(artifact=item["task"], verdict="pass"), 100, 50
            return call
        return Company(self.db, factory, background=False)

    def finish(self, c):
        for _ in range(60):
            if not c.tick():
                return
        self.fail("Unbounded run")

    def test_each_task_gets_the_charter_and_only_its_own_procedure(self):
        c = self.company()
        c.rules({"charter": "所有文稿用繁體中文。", "review": "只看错别字。"})
        c.start(GOAL, TEST_KEY, "1", office=True)
        self.finish(c)
        texts = {name: text for name, (_, text) in PROCEDURES.items()}
        expected = {"运营负责人/组建公司并制定计划": "plan", "product/活动定位": "work", "qa/审核招募文字": "review",
                    "ops/全部资料": "final", "法务/法务审核": "legal"}
        for call, own in expected.items():
            prompt = self.seen[call]
            self.assertTrue(prompt.startswith("Return one JSON object"), call)
            self.assertIn("所有文稿用繁體中文。", prompt)
            self.assertNotIn(CHARTER[:12], prompt)
            self.assertIn("只看错别字。" if own == "review" else texts[own], prompt)
            for other, text in texts.items():
                if other != own:
                    self.assertNotIn(text, prompt, f"{call} must not carry the {other} procedure")
        self.assertNotIn(texts["review"], self.seen["qa/审核招募文字"])

    def test_edits_persist_reset_and_reject_bad_input(self):
        c = self.company()
        self.assertEqual(c.rules_view()["edited"], [])
        c.rules({"charter": CHARTER, "final": "  交付时附一段 50 字摘要。 "})
        self.assertEqual(c.rules_view()["edited"], ["final"])  # Unchanged text is not an edit.
        c = self.company()
        view = c.rules_view()
        self.assertEqual((view["rules"]["final"], view["rules"]["charter"]), ("交付时附一段 50 字摘要。", CHARTER))
        c.rules({"work": ""})  # A procedure may be switched off.
        c.start(GOAL, TEST_KEY, "1")
        c.tick(); c.tick()
        self.assertNotIn("Procedure for this task", self.seen["product/活动定位"])
        self.assertEqual(c.state["events"][-1]["kind"] != "rules_updated", True)
        c.rules(reset=["work", "final"])
        self.assertEqual(c.state["events"][-1]["kind"], "rules_updated")
        self.assertEqual(c.rules_view()["edited"], [])
        for bad in ({"charter": "长" * 801}, {"unknown": "x"}, {"review": 5},
                    {"work": "用这个密钥 sk-" + "a" * 24}, {"work": "密钥 " + TEST_KEY}):
            with self.assertRaises(ValueError):
                c.rules(bad)
        with self.assertRaises(ValueError):
            c.rules("charter")


class RulesRouteTest(test_http.RouteTest):
    def test_read_and_save_over_http(self):
        self.assertIn("legal", self.request("/api/rules")["names"])
        self.request("/api/rules", {"rules": {"charter": "少说废话。"}})
        self.assertEqual(self.request("/api/rules")["rules"]["charter"], "少说废话。")
        self.request("/api/rules", {"rules": {"charter": "x" * 900}}, expected=409)
        self.request("/api/rules", {"charter": "x"}, expected=400)
        self.request("/api/rules", {"reset": ["charter"]}, origin="https://untrusted.example", expected=403)
        self.assertEqual(self.request("/api/rules")["token_limits"], {"total": None, "output": None})
        self.request("/api/rules", {"token_limits": {"total": "unlimited", "output": 32000}})
        self.assertEqual(self.request("/api/rules")["token_limits"], {"total": "unlimited", "output": 32000})
        self.request("/api/rules", {"token_limits": {"total": 1000, "output": 2000}}, expected=409)
        self.request("/api/rules", {"token_limits": {"unknown": 1}}, expected=409)

    # Reuse the in-memory request helper only. The inherited cases run where they are defined.
    locals().update({name: None for name in dir(test_http.RouteTest) if name.startswith("test_")})


if __name__ == "__main__":
    unittest.main()
