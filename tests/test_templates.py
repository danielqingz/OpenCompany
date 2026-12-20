"""Portable teams use the same scheduler, approval gates and review path as live projects."""
import json
import tempfile
import unittest
from pathlib import Path

from opencompany import templates
from opencompany.runtime import Company
from test_runtime import TEST_KEY, plan
from test_web_delivery import FILES


class Templates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c = Company(Path(tmp.name) / "test.db", lambda *_: self.reply, background=False)
        self.calls = []
        self.gallery = templates.gallery()
        self.launch = json.loads((templates.DIRECTORY / "launch.json").read_text(encoding="utf8"))

    def reply(self, tier, prompt, raw):
        d = json.loads(raw)
        self.calls.append(d)
        if d["task_id"] == "plan":
            return plan(), 20, 20
        result = dict(artifact="Private draft", verdict="pass")
        if d["final"] and self.c.state["run"]["delivery"] == "web":
            result["files"] = FILES
        return result, 20, 20

    def pending(self, kind):
        for _ in range(24):
            if not self.c.tick():
                break
        item, = [i for i in self.c.state["inbox"] if i["status"] == "pending"]
        self.assertEqual(item["kind"], kind)
        return item

    def test_gallery_round_trip_through_real_scheduler(self):
        self.assertGreaterEqual(len(self.gallery), 3)
        for t in self.gallery:
            with self.subTest(team=t["title"]):
                self.calls.clear()
                self.c.start("Private task", TEST_KEY, "10", company_name="Private Co", template=t, effort="auto")
                team = self.pending("team")
                self.assertEqual(self.calls, [])
                self.assertEqual(self.c.state["ledger"], [])
                self.assertEqual(len(self.c.state["agents"]), len(t["roles"])+2)
                self.assertEqual(templates.share_draft(self.c.state), t)
                self.c.decide(team["id"], True)
                result = self.pending("acceptance")
                work = [d for d in self.calls if d.get("role_brief")]
                ordered = [r for job in ("support", "author", "reviewer") for r in t["roles"] if r["job"] == job]
                self.assertEqual([d["role_brief"] for d in work], [r["duty"] for r in ordered])
                self.assertEqual([d["task_id"] for d in work[-2:]], ["deliver", "check"])
                for d in work:
                    self.assertEqual(d["goal"], "Private task")
                    self.assertEqual(d["template_criteria"], t["criteria"])
                    if t["example"]:
                        self.assertNotIn(t["example"], json.dumps(d, ensure_ascii=False))
                self.c.decide(result["id"], True, preview=result["source"] if t["delivery"] == "web" else None)
                self.assertEqual(self.c.state["run"]["status"], "completed")
                state = self.c.history(self.c.state["run"]["id"])
                self.assertEqual(templates.validate(templates.share_draft(state)), t)

    def test_draft_uses_public_fields_only_and_actual_reviewer(self):
        self.c.start("Private goal", TEST_KEY, "1", template=self.launch)
        self.pending("team")
        state = self.c.state
        del state["run"]["template"]
        for a in state["agents"]:
            a.pop("template_duty", None)
        state["tasks"].insert(1, dict(review=True, deps=["plan"], agent="role1"))
        state["tasks"][-1]["instruction"] = "Private input"
        draft = templates.validate(templates.share_draft(state))
        self.assertEqual(draft["example"], "")
        self.assertEqual(draft["roles"][-1]["job"], "reviewer")
        for private in ("Private", TEST_KEY, "model", "provider", "budget", "goal", "inbox"):
            self.assertNotIn(private, json.dumps(draft))

    def test_regular_company_export_import_and_revision(self):
        self.c.start("Private goal", TEST_KEY, "2", team_size=7, office=True)
        self.c.decide(self.pending("team")["id"], True)
        self.c.decide(self.pending("acceptance")["id"], True)
        original = self.c.state["run"]["id"]
        draft = templates.validate(templates.share_draft(self.c.history(original)))
        self.assertNotIn("Private", json.dumps(draft))
        self.assertNotIn("招募", json.dumps(draft, ensure_ascii=False))
        self.assertEqual([r["name"] for r in draft["roles"] if r["job"] == "author"], ["ops"])
        self.calls.clear()
        self.c.start("Next task", TEST_KEY, "2", template=draft)
        self.c.decide(self.pending("team")["id"], True)
        self.assertFalse(self.calls)
        self.c.decide(self.pending("acceptance")["id"], True)
        self.c.advance("修改标题", based_on=self.c.state["run"]["id"])
        self.pending("team")
        self.assertEqual(templates.share_draft(self.c.state), draft)
        self.assertEqual(templates.share_draft(self.c.history(original)), draft)

    def test_file_cannot_change_permissions_or_skip_review(self):
        t = self.launch
        for change in (dict(format="v0"), dict(tools=True), dict(roles=[]), dict(delivery="auto"),
                       dict(criteria=TEST_KEY), dict(title="bad\u202etext"), dict(example="a"*601),
                       dict(roles=[dict(r, job="author") for r in t["roles"]]),
                       dict(roles=[dict(r, model="foo") for r in t["roles"]])):
            with self.subTest(change=next(iter(change))), self.assertRaises(ValueError):
                self.c.start("test", TEST_KEY, "1", template={**t, **change})
        self.assertIsNone(self.c.state["run"])
        self.c.start("test", TEST_KEY, "0.000001", template=t, confirm_team=False)
        self.c.decide(self.pending("team")["id"], True)
        self.pending("budget")
        self.assertFalse(self.calls)

    def test_intake_before_team_and_replanning(self):
        support = self.launch["roles"][0]
        t = dict(self.launch, roles=[*self.launch["roles"], dict(support, name="设计师"), dict(support, name="产品经理")])
        self.c.start("Private goal", TEST_KEY, "1", template=t, materials=[dict(name="notes.txt", text="Private")])
        item = self.pending("intake")
        self.assertFalse(self.calls)
        self.c.decide(item["id"], True)
        self.c.decide(self.pending("brief")["id"], True)
        item = self.pending("team")
        self.assertEqual([d["task_id"] for d in self.calls], ["intake_1", "intake_brief"])
        self.c.decide(item["id"], False, "请改分工")
        self.pending("team")
        self.assertEqual([d["task_id"] for d in self.calls], ["intake_1", "intake_brief", "plan"])
        self.assertEqual(self.calls[-1]["suggested_team"], t["roles"])
