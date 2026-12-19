import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from threading import Thread
from urllib.request import build_opener, ProxyHandler

from opencompany.delivery import target, web_files
from opencompany.runtime import Company
from opencompany.server import local_server
from test_runtime import TEST_KEY

GOAL = "我要写一个单机化石头剪刀布app"
ROOT = Path(__file__).resolve().parents[1] / "examples" / "rock-paper-scissors"
FILES = {n: (ROOT/n).read_text(encoding="utf-8") for n in ("index.html", "style.css", "app.js")}


def team():
    return dict(agents=[dict(id="dev", name="前端工程师", department="engineering", tier="standard"),
                        dict(id="qa", name="测试工程师", department="qa", tier="standard")],
                tasks=[dict(id="logic", title="胜负规则", agent="dev", instruction="实现胜负判定", deps=[]),
                       dict(id="test", title="核对规则", agent="qa", instruction="核对九种组合",
                            deps=["logic"], review=True),
                       dict(id="deliver", title="汇总计划", agent="dev", instruction="写文档", deps=["test"])])


class WebDelivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "company.db"
        self.calls = []
        self.c = Company(self.db, lambda *_: self.reply, background=False)
        self.reports = 0

    def reply(self, tier, prompt, raw):
        d = json.loads(raw)
        self.calls.append((d, prompt))
        if d["task_id"] == "plan":
            return team(), 50, 50
        if d["final"]:
            if self.reports:
                self.reports -= 1
                return {"artifact": "# 计划\n可以开始开发。"}, 50, 50
            files = dict(FILES)
            if d["feedback"] or "重置" in d["goal"]:
                files["index.html"] = files["index.html"].replace("清零", "重置")
            if "重来" in d["feedback"]:
                files["index.html"] = files["index.html"].replace("重置", "重来")
            return dict(artifact="点击出招，连续对局。", files=files), 50, 50
        return dict(artifact="规则已核对", verdict="pass"), 50, 50

    def drain(self):
        for _ in range(25):
            if not self.c.tick():
                return [i for i in self.c.state["inbox"] if i["status"] == "pending"]
        self.fail("scheduler loop")

    def run_to_review(self):
        self.c.start(GOAL, TEST_KEY, "5", effort="auto")
        item, = self.drain()
        self.assertEqual(item["kind"], "team")
        self.assertNotIn("one user-ready Markdown", self.calls[0][1])
        self.assertTrue(self.c.find("deliver")["web"])
        self.c.decide(item["id"], True)
        return self.drain()

    def signed_off(self):
        first, = self.run_to_review()
        self.c.decide(first["id"], True, preview=first["source"])
        return self.c.state["run"]["id"]

    def test_handoff_reuses_sources_and_checks_new_version(self):
        original = self.signed_off()
        with self.assertRaises(ValueError):
            self.c.advance("继续", based_on="stale")
        count = len(self.calls)
        self.c.advance("清零按钮改成重置", based_on=original)
        item, = self.drain()
        self.assertEqual(item["kind"], "team")
        self.assertEqual(len(self.calls), count)
        self.assertEqual(self.c.state["run"]["spent"], 0)
        self.assertEqual(self.c.find("deliver")["agent"], "dev")
        self.assertEqual(self.c.find("check")["agent"], "qa")
        self.c.control("resume", key=TEST_KEY)
        self.c.decide(item["id"], True)
        second, = self.drain()
        self.assertEqual(len(self.calls) - count, 3)
        dev, qa, legal = [d for d, _ in self.calls[count:]]
        self.assertIn("清零", dev["source_files"]["index.html"])
        self.assertTrue(dev["interactive"])
        self.assertIn("重置", qa["source_files"]["index.html"])
        change = qa["change_excerpts"]["index.html"]
        self.assertIn("清零", change["before"])
        self.assertIn("重置", change["after"])
        self.assertEqual(legal["role"], "法务")
        doc = self.c.artifact_for(self.c.find(second["source"]))
        self.assertEqual((doc["version"], doc["changes"]), (2, ["index.html"]))
        self.c.decide(second["id"], True, preview=second["source"])
        self.assertIn("清零", self.c.state["run"]["baseline"]["files"]["index.html"])
        self.assertIn("重置", doc["files"]["index.html"])

    def test_rework_after_signoff_keeps_numbering_and_latest_source(self):
        self.c.advance("清零改成重置", based_on=self.signed_off())
        self.c.control("resume", key=TEST_KEY)
        item, = self.drain()
        self.c.decide(item["id"], True)
        second, = self.drain()
        self.c.decide(second["id"], False, "按钮改成重来")
        third, = self.drain()
        self.assertIn("重置", [d for d, _ in self.calls if d["final"]][-1]["source_files"]["index.html"])
        self.c.decide(third["id"], True, preview=third["source"])
        self.c.advance("继续修改", based_on=self.c.state["run"]["id"])
        base = self.c.state["run"]["baseline"]
        self.assertEqual(base["version"], 3)
        self.assertIn("重来", base["files"]["index.html"])
        self.assertNotIn("baseline", base)

    def test_replan_keeps_the_original_project(self):
        self.c.advance("请改为重置", based_on=self.signed_off())
        self.c.control("resume", key=TEST_KEY)
        item, = self.drain()
        self.c.decide(item["id"], False, "再核对一次规则")
        again, = self.drain()
        self.assertEqual(again["kind"], "team")
        self.assertEqual(self.calls[-1][0]["task_id"], "plan")
        self.c.decide(again["id"], True)
        approval, = self.drain()
        self.assertEqual(approval["kind"], "acceptance")
        self.assertIn("清零", [d for d, _ in self.calls if d["final"]][-1]["source_files"]["index.html"])

    def test_handoff_cannot_deliver_identical_sources(self):
        self.c.advance("再加个按钮", based_on=self.signed_off())
        self.c.control("resume", key=TEST_KEY)
        item, = self.drain()
        self.c.decide(item["id"], True)
        self.assertEqual(self.drain(), [])
        self.assertIn("完全相同", self.calls[-1][0]["format_error"])
        self.assertEqual(self.c.state["run"]["status"], "failed")

    def test_reject_reports_and_retry_once(self):
        self.reports = 2
        self.assertEqual(self.run_to_review(), [])
        self.assertEqual(self.c.state["run"]["status"], "failed")
        self.assertIn("index.html", self.calls[-1][0]["format_error"])
        self.assertFalse(any(a["final"] for a in self.c.state["artifacts"]))

    def test_correct_and_revise(self):
        self.reports = 1
        first, = self.run_to_review()
        self.assertEqual(first["kind"], "acceptance")
        self.assertEqual(self.calls[-1][0]["source_files"]["app.js"], FILES["app.js"].strip())
        with self.assertRaises(ValueError):
            self.c.decide(first["id"], True)
        self.c.decide(first["id"], False, "把清零改成重置")
        second, = self.drain()
        current = [d for d, _ in self.calls if d["final"]][-1]
        self.assertIn("清零", current["source_files"]["index.html"])
        self.assertIn("重置", current["feedback"])
        with self.assertRaises(ValueError):
            self.c.decide(second["id"], True, preview=first["source"])
        self.c.decide(second["id"], True, preview=second["source"])
        loaded = Company(self.db, background=False)
        versions = [a for a in loaded.state["artifacts"] if a["final"]]
        self.assertEqual([v["version"] for v in versions], [1, 2])
        self.assertIn("重置", versions[1]["files"]["index.html"])
        self.assertEqual(loaded.state["run"]["accepted"], second["source"])

    @unittest.skipIf(os.getenv("OPENCOMPANY_TEST_NO_LISTEN") == "1", "TCP disabled")
    def test_zip(self):
        item, = self.run_to_review()
        run = self.c.state["run"]["id"]
        self.c.decide(item["id"], True, preview=item["source"])
        self.c.advance("为这个 App 写一条招募文案")
        self.assertEqual(self.c.state["run"]["delivery"], "document")
        with local_server(self.db, port=0) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f'http://{server.local_host}/api/project/{run}/{item["source"]}.zip'
                with build_opener(ProxyHandler({})).open(url, timeout=3) as res:
                    self.assertEqual(res.headers["Content-Type"], "application/zip")
                    with zipfile.ZipFile(io.BytesIO(res.read())) as z:
                        self.assertEqual(set(z.namelist()), set(FILES))
                        self.assertEqual(z.read("app.js").decode(), FILES["app.js"].strip())
                        self.assertEqual(z.read("index.html").count(b'src="app.js"'), 1)
            finally:
                server.shutdown()
                thread.join()

    def test_format(self):
        for goal in (GOAL, "开发一个手帐 App", "Build a website", "搭建摄影作品集网页"):
            self.assertEqual(target(goal), "web")
        for goal in ("为 App 写一份需求文档", "评估网站开发成本", "开发 app 的计划", "给游戏写宣传文案"):
            self.assertEqual(target(goal), "document")
        self.assertEqual(target(GOAL, "document"), "document")
        self.assertEqual(target("我的作品集", "web"), "web")
        html = "<html><body><button onclick='this.textContent=1'>go</button></body></html>"
        self.assertEqual(web_files({"artifact":html}, [], True)["index.html"], html)
        for case in ({"index.html":"<html><body>报告</body></html>"},
                     {"index.html":html,"../app.js":"bad"},
                     {"index.html":html,"app.js":TEST_KEY},
                     {"index.html":html.replace("go",'<script src="https://example.org"></script>')}):
            with self.assertRaises(ValueError):
                web_files({"files":case}, [TEST_KEY], True)
