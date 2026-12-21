"""Scripted provider responses. The launch copy below is a fixture, not a live transcript."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from opencompany.review import checks, quality_notes
from opencompany.runtime import Company
from test_runtime import TEST_KEY, plan

REPO = "https://github.com/danielqingz/OpenCompany"
GOAL = f"写一条英文 X 首发草稿，附上准确仓库链接：{REPO}，不发布。"
NOTE = "太短了也，毫无吸引力"
FIRST = "Meet OpenCompany. Run your own AI team. " + REPO
SECOND = "Introducing OpenCompany. Your AI company is ready for you. " + REPO
QUESTION = "Ready to run your own AI company? Your AI company is ready for you. " + REPO


class Requirements(unittest.TestCase):
    def test_exact_url_not_a_substring(self):
        for ending, ok in [("", True), (".", True), ("/", False), ("-fork", False), ("?x=1", False)]:
            check, = checks(GOAL, REPO + ending)
            self.assertIs(check["ok"], ok)
        missing, = checks(GOAL, "Hello")
        self.assertFalse(missing["ok"])
        self.assertIn("缺少链接", missing["detail"])
        self.assertIn(REPO, missing["detail"])

    def test_no_implicit_constraints(self):
        for goal in ["给 X 写篇短文，吸引人一点", "参考仓库链接：" + REPO, "不要附上链接 " + REPO,
                     "Read " + REPO, "研究 100 字符的样本", "〔v1 原文〕保留「例子」\n换一种开头"]:
            self.assertEqual(checks(goal, "Hello", "Original"), [], goal)

    def test_lengths_and_verbatim(self):
        for requirement, ok in [("3–5 字符", True), ("不超过 4 个字符", False),
                                ("至少 6 字", False), ("at most 2 words", True),
                                ("exactly 5 characters", True), ("保留原文「A B」", False),
                                ("保留「A  B」", True)]:
            row, = checks(requirement, "A  B!", "Example")
            self.assertIs(row["ok"], ok, requirement)

    def test_first_sentence_only_includes_separators_and_link(self):
        for after in [QUESTION, QUESTION.replace("ready", "waiting"), QUESTION.replace("? ", "?  "),
                      QUESTION.replace("company is", "company’s"), QUESTION + "/"]:
            rows = {r["kind"]: r["ok"] for r in checks("只把第一句改成问句", after, SECOND)}
            self.assertEqual(rows, {"question": True, "preserve": after == QUESTION})
        rows = checks("第二句和链接逐字符不变", QUESTION + "-fork", SECOND)
        self.assertEqual({r["kind"]: r["ok"] for r in rows}, {"url": False, "preserve": True})
        self.assertFalse(checks("第二句逐字符不变", "开工吗？有方案。", "开工吧。有方案！")[0]["ok"])
        self.assertTrue(checks("只改首句", "See github.com?\nHi.", "Go.\nHi.")[0]["ok"])


class ReviewFlow(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.calls = []
        self.draft = FIRST
        self.reply = dict(artifact="无具体错误，格式正确", verdict="pass")
        self.c = Company(Path(temp.name) / "test.db", lambda key, conn: self.call, background=False)

    def call(self, tier, prompt, raw):
        d = json.loads(raw)
        self.calls.append((d, prompt))
        if d["task_id"] == "plan":
            p = plan()
            p["tasks"][-1]["instruction"] = "英文首发文稿，不发布"
            if d["max_tasks"] == 2:
                p = dict(writer="文案", checker="校对", instruction="英文首发文稿，不发布")
            return p, 100, 30
        if d["review"] and d["role"] != "法务":
            return self.reply, 100, 30
        return dict(artifact=self.draft if d["final"] else "团队核对", verdict="pass"), 100, 30

    def wait(self, kind="acceptance"):
        for _ in range(25):
            if not self.c.tick():
                break
        item, = [i for i in self.c.state["inbox"] if i["status"] == "pending"]
        self.assertEqual(item["kind"], kind)
        return item

    def test_copy_quality_advisories_preserve_the_draft(self):
        self.draft = "Copying between AIs is not allowed. Copying between AIs is not allowed. " + REPO
        self.c.start(GOAL, TEST_KEY, "5", effort="auto")
        self.c.decide(self.wait("team")["id"], True)
        item = self.wait()
        self.assertEqual(len(self.calls), 3)
        review, prompt = self.calls[-1]
        self.assertNotIn('"verdict":"pass"', prompt)
        self.assertEqual(len(review["quality_notes"]), 2)
        self.assertEqual([r["kind"] for r in review["constraint_checks"]], ["url"])
        for phrase in ("相邻句重复", "限制的依据"):
            self.assertIn(phrase, item["detail"])
        self.assertNotIn("格式正确", item["detail"])
        self.assertEqual(self.c.artifact_for(self.c.find(item["source"]))["text"], self.draft)
        self.assertEqual(self.c.find(item["check"])["verdict"], "needs_ceo")

    def test_quoted_policy_and_requested_refrain_are_not_defects(self):
        sentence = "Smoking here is strictly prohibited."
        for brief in ("Translate: " + sentence, "请原样保留「" + sentence + "」", "翻译：此处禁止吸烟"):
            self.assertEqual(quality_notes(sentence, brief, self_contained=True), [])
        self.assertEqual(quality_notes(sentence, "根据资料写通知", self_contained=False), [])
        self.assertEqual(quality_notes(sentence * 2, "Repeat: " + sentence, self_contained=True), [])

    def test_review_echo_or_empty_pass_is_not_an_independent_opinion(self):
        for reply in (FIRST, "", None):
            with self.subTest(reply=reply):
                self.calls.clear()
                self.reply = dict(verdict="pass", artifact=reply)
                self.c.start(GOAL, TEST_KEY, "5", effort="auto")
                self.c.decide(self.wait("team")["id"], True)
                item = self.wait()
                self.assertEqual(len(self.calls), 3)
                self.assertNotIn(FIRST, item["detail"])
                self.assertIn("审核人", item["detail"])
                self.assertEqual(self.c.artifact_for(self.c.find(item["source"]))["review_status"], "needs_ceo")
                self.c.decide(item["id"], True)

    def test_generic_pass_cannot_hide_unresolved_feedback(self):
        self.c.start(GOAL, TEST_KEY, "5", office=True)
        first = self.wait()
        count = len(self.calls)
        self.c.decide(first["id"], False, NOTE)
        self.draft = SECOND
        item = self.wait()
        self.assertEqual(len(self.calls) - count, 3)  # author, original reviewer, legal
        d, prompt = self.calls[-2]
        self.assertEqual(d["feedback"], NOTE)
        self.assertEqual(d["goal"], GOAL)
        self.assertEqual(d["criteria"], "英文首发文稿，不发布")
        self.assertEqual(d["revision_review"], dict(before=FIRST, after=SECOND, requests=["太短了也", "毫无吸引力"]))
        self.assertIn("findings", prompt)
        self.assertEqual(self.calls[-1][0]["role"], "法务")
        self.assertEqual(item["detail"].count("待 CEO 判断"), 2)
        for phrase in ("Meet OpenCompany.", "Introducing OpenCompany.", f"{len(FIRST)} → {len(SECOND)}"):
            self.assertIn(phrase, item["detail"])
        self.assertNotIn("格式正确", item["detail"])
        self.assertEqual(self.c.find(item["check"])["verdict"], "needs_ceo")
        self.assertEqual(self.c.artifact_for(self.c.find(item["source"]))["review_status"], "needs_ceo")

    def test_specific_evidence_no_subjective_rewrite_loop(self):
        self.c.start(GOAL, TEST_KEY, "5")
        self.c.decide(self.wait()["id"], False, NOTE)
        count = len(self.calls)
        self.draft = SECOND
        self.reply = dict(artifact="需要更有趣", verdict="rework", findings=[
            dict(request="太短了也", before="Run your own AI team.", after="Your AI company is ready for you.",
                 change="延长了第二句", remaining="没有增加产品细节", status="unresolved"),
            dict(request="毫无吸引力", before="Meet", after="Introducing", change="从见面邀请换成品牌介绍",
                 remaining="仍没有具体使用场景", status="met")])
        item = self.wait()
        self.assertEqual(len(self.calls) - count, 2)
        for phrase in ("未解决", "延长了第二句", "没有增加产品细节", "待 CEO 判断", "从见面邀请换成品牌介绍", "仍没有具体使用场景"):
            self.assertIn(phrase, item["detail"])
        self.c.decide(item["id"], False, "只改首句，改成问句")
        self.draft = QUESTION
        self.reply = {"artifact": "通过", "verdict": "pass"}
        third = self.wait()
        self.assertEqual(self.calls[-1][0]["revision_review"]["before"], SECOND)
        self.assertIn("首句之后逐字符一致", third["detail"])

    def test_checks_reach_reviewer_and_ceo_despite_pass(self):
        self.draft = "Hello. " + REPO + "-fork"
        self.c.start(GOAL + "最多 20 字符。", TEST_KEY, "5")
        item = self.wait()
        d = self.calls[-1][0]
        self.assertEqual([r["ok"] for r in d["constraint_checks"]], [False, False])
        for r in d["constraint_checks"]:
            self.assertIn(r["detail"], item["detail"])
        self.assertIn(REPO + "-fork", item["detail"])
        self.assertEqual(self.c.artifact_for(self.c.find(item["source"]))["text"], self.draft)
        self.assertEqual(self.c.find(item["check"])["verdict"], "needs_ceo")
        self.assertEqual(len(self.calls), 7)

    def test_approved_version_positive_and_negative(self):
        self.draft = SECOND
        self.c.start(GOAL, TEST_KEY, "5", mission="经营 OpenCompany")
        self.c.decide(self.wait()["id"], True)
        self.c.advance("只改首句，改成问句", based_on=self.c.state["run"]["id"])
        self.c.decide(self.wait("team")["id"], True)
        count = len(self.calls)
        self.draft = QUESTION
        item = self.wait()
        self.assertEqual(len(self.calls) - count, 2)
        self.assertIn("首句之后逐字符一致", item["detail"])
        self.assertEqual(self.c.find(item["check"])["verdict"], "pass")
        self.c.decide(item["id"], False, "只改首句")
        self.draft = QUESTION.replace("ready", "waiting")
        item = self.wait()
        self.assertIn("ready", item["detail"])
        self.assertIn("waiting", item["detail"])
        self.assertFalse(next(r["ok"] for r in self.calls[-1][0]["constraint_checks"] if r["kind"] == "preserve"))

    def test_direct_review_and_fabricated_evidence(self):
        self.c.start("写一句英文广告语", TEST_KEY, "5", effort="auto")
        self.c.decide(self.wait("team")["id"], True)
        self.c.decide(self.wait()["id"], False, "补具体使用体验")
        self.draft = SECOND
        self.reply = dict(verdict="pass", findings=[dict(request="补具体使用体验", before="Meet",
                          after="nonexistent quote", change="已修改", remaining="无", status="met")])
        item = self.wait()
        self.assertEqual(len(self.calls), 5)
        self.assertNotIn("Check objective errors only", self.calls[-1][1])
        self.assertIn("待 CEO 判断", item["detail"])
        self.assertNotIn("已落实", item["detail"])

    def test_verified_change_can_pass_and_long_partial_review_cannot(self):
        for size in (1, 15000):
            with self.subTest(size=size):
                self.draft = "旧标题。" + "文" * size
                self.c.start(GOAL, TEST_KEY, "5")
                self.draft += " " + REPO
                self.c.decide(self.wait()["id"], False, "换成新标题")
                self.draft = self.draft.replace("旧标题", "新标题")
                self.reply = dict(verdict="pass", artifact="无", findings=[dict(
                    request="换成新标题", before="旧标题", after="新标题", change="已替换标题", remaining="无", status="met")])
                item = self.wait()
                self.assertIn("已替换标题", item["detail"])
                check = self.c.find(item["check"])
                if size > 1:
                    self.assertIn("仅收到两版节选", item["detail"])
                    self.assertEqual(check["verdict"], "needs_ceo")
                else:
                    self.assertEqual(check["verdict"], "pass")
                self.c.decide(item["id"], True)

    def test_reviewer_repeating_a_satisfied_request_does_not_restart_writing(self):
        self.draft = SECOND
        self.c.start(GOAL, TEST_KEY, "5", mission="经营 OpenCompany")
        self.c.decide(self.wait()["id"], True)
        self.c.advance("只改首句，改成问句", based_on=self.c.state["run"]["id"])
        self.c.decide(self.wait("team")["id"], True)
        self.draft = QUESTION
        self.reply = dict(verdict="rework", artifact="第一句应该以问号结尾")
        count = len(self.calls)
        item = self.wait()
        self.assertEqual(len(self.calls) - count, 2)
        self.assertIn("第一句应该以问号结尾", item["detail"])
        self.assertIn("首句之后逐字符一致", item["detail"])
        self.assertEqual(self.c.find(item["check"])["verdict"], "needs_ceo")

    def test_explicit_opening_patch_keeps_the_accepted_suffix(self):
        self.draft = SECOND
        self.c.start(GOAL, TEST_KEY, "5", mission="经营 OpenCompany")
        self.c.decide(self.wait()["id"], True)
        self.c.advance("只改首句，改成问句", based_on=self.c.state["run"]["id"])
        self.c.decide(self.wait("team")["id"], True)
        work = self.c.prepare()
        self.assertEqual(json.loads(work[4])["edit_target"], "Introducing OpenCompany.")
        self.c.execute((*work[:-1], lambda *_: (dict(replacement="Ready to run your own AI company?"), 70, 30)))
        item = self.wait()
        self.assertEqual(self.c.artifact_for(self.c.find(item["source"]))["text"], QUESTION)
        self.assertEqual(self.c.find(item["check"])["verdict"], "pass")
        self.assertIn("首句之后逐字符一致", item["detail"])
        self.assertTrue(any(e["kind"] == "opening_edit" for e in self.c.state["events"]))

    def test_return_uses_current_draft_for_a_patch_and_flags_bad_full_drafts(self):
        self.draft = SECOND
        self.c.start(GOAL, TEST_KEY, "5")
        self.c.decide(self.wait()["id"], False, "只改首句，改成问句")
        work = self.c.prepare()
        self.assertEqual(json.loads(work[4])["edit_target"], "Introducing OpenCompany.")
        self.c.execute((*work[:-1], lambda *_: (dict(replacement="Ready to run your own AI company?"), 70, 30)))
        item = self.wait()
        self.assertEqual(self.c.artifact_for(self.c.find(item["source"]))["text"], QUESTION)
        self.c.decide(item["id"], False, "只改首句")
        work = self.c.prepare()
        bad = "Ready? This second sentence changed."
        self.c.execute((*work[:-1], lambda *_: (dict(replacement=bad), 70, 30)))
        item = self.wait()
        self.assertIn("首句之后第", item["detail"])
        self.assertEqual(self.c.artifact_for(self.c.find(item["source"]))["text"], bad)
