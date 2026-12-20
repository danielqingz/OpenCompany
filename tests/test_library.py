import base64
import io
import json
import sqlite3
from contextlib import closing
from unittest.mock import patch
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.library import MAX_PIECES, gather, pieces
from opencompany.runtime import Company
from test_runtime import TEST_KEY, plan


def upload(name, data):
    return dict(name=name, data=base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode())


def archive(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buffer.getvalue()


class GatherTest(unittest.TestCase):
    def test_keeps_text_and_says_what_it_left_out(self):
        repo = archive({"app/README.md": "# 小满手帐\n一款手帐应用。", "app/src/main.py": "print('hi')",
                        "app/.env": "TOKEN=1", "app/node_modules/x/index.js": "x", "app/logo.png": b"\x89PNG\x00\x01",
                        "app/.git/config": "[core]", "app/package-lock.json": "{}", "app/big.txt": "a" * 250_000,
                        "app/id_rsa": "KEY"})
        docs, skipped = gather([upload("app.zip", repo), dict(name="说明", text="接手后先修登录。"),
                                upload("notes.txt", "会议记录"), upload("photo.jpg", b"\xff\xd8\xff\x00")])
        self.assertEqual(sorted(d["name"] for d in docs), ["app/README.md", "app/src/main.py", "notes.txt", "说明"])
        self.assertEqual(skipped, {"可能含密钥": 2, "依赖或生成文件": 3, "不是文本": 2, "超过 200 KB": 1})
        bomb = archive({"zeros.txt": b"0" * 5_000_000})
        self.assertLess(len(bomb), 20_000)
        self.assertEqual(gather([upload("bomb.zip", bomb)]), ([], {"超过 200 KB": 1}))
        self.assertEqual(gather([upload("broken.zip", b"not a zip")]), ([], {"无法解压": 1}))
        for bad in ("x", [dict(name="a")], [dict(name="", text="x")], [dict(name="a", data="@@@")], [1]):
            with self.assertRaises(ValueError):
                gather(bad)

    def test_documentation_is_read_first_and_the_rest_is_reported(self):
        docs = [dict(name=f"src/m{i:02}.py", text="x = 1\n" * 2500) for i in range(20)]
        docs += [dict(name="README.md", text="# 产品说明"), dict(name="pyproject.toml", text="[project]")]
        packed, unread = pieces(docs)
        self.assertEqual(len(packed), MAX_PIECES)
        self.assertTrue(packed[0].startswith("=== README.md ==="))
        self.assertIn("=== pyproject.toml ===", packed[0])
        self.assertTrue(unread and all(name.startswith("src/") for name in unread))
        long, _ = pieces([dict(name="长文.md", text="字" * 20000)])
        self.assertIn("（已截断）", long[0])


class IntakeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.calls = []

    def company(self):
        def factory(key, conn):
            def call(tier, instructions, raw):
                item = json.loads(raw)
                self.calls.append(item)
                if item["task_id"] == "plan":
                    return plan(), 400, 100
                if item["task_id"].startswith("intake"):
                    seen = item.get("material") or " + ".join(item["dependencies"])
                    return dict(artifact="要点：" + seen[:60], action=dict(kind="hire", title="x", detail="y")), 300, 80
                return dict(artifact=item["task"], verdict="pass"), 100, 50
            return call
        return Company(self.db, factory, background=False)

    def pending(self, c):
        for _ in range(60):
            if not c.tick():
                break
        return [i for i in c.state["inbox"] if i["status"] == "pending"]

    MATERIAL = [dict(name="README.md", text="# 小满手帐\n已上线 iOS 版，联系 team@example.com。"),
                dict(name="docs/roadmap.md", text="下一步做安卓版。")]

    def test_repository_exclusion_and_rescan_before_reading(self):
        c = self.company()
        secret = "sk-" + "x" * 25
        blocked = "OpenCompany-HEAD/tests/test_platforms.py"
        repo = archive({blocked: "sensitive fixture " + secret,
                        "README.md": "clean document", "added.md": "pending document",
                        "notes.txt": TEST_KEY, secret + ".txt": "unsafe name"})
        with patch("opencompany.library.download", return_value=repo):
            c.start("接手产品", TEST_KEY, "1", materials=[
                dict(name="repo", url="https://github.com/danielqingz/OpenCompany")])
        ask, = self.pending(c)
        self.assertIn("已从本次导入排除 3 个", ask["detail"])
        self.assertEqual([d["name"] for d in c.unread()], ["README.md", "added.md"])
        self.assertFalse(self.calls)
        # Simulate a staged file changing between intake and CEO approval.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE materials SET text=? WHERE name='added.md'", ("changed " + secret,))
        c.decide(ask["id"], True)
        brief, = self.pending(c)
        self.assertEqual(brief["kind"], "brief")
        self.assertEqual(len(self.calls), 2)
        self.assertIn("clean document", self.calls[0]["material"])
        with closing(sqlite3.connect(self.db)) as db:
            packed = db.execute("SELECT text FROM intake").fetchall()
        output = json.dumps([c.snapshot(), self.calls, packed], ensure_ascii=False)
        for forbidden in (blocked, secret, TEST_KEY, "sensitive fixture", "unsafe name", "added.md"):
            self.assertNotIn(forbidden, output)

    def test_secret_only_does_not_echo_filename_or_content(self):
        c = self.company()
        secret = "sk-" + "p" * 22
        for name in ("tests/test_platforms.py", secret + ".txt", ".env"):
            with self.assertRaises(ValueError) as error:
                c.start("接手产品", TEST_KEY, "1", materials=[upload(name, secret)])
            self.assertIn("从本次导入排除该文件", str(error.exception))
            self.assertNotIn(secret, str(error.exception))
            self.assertIsNone(c.state["run"])
        self.assertFalse(self.calls)

    def test_changed_key_blocks_staged_piece_before_dispatch(self):
        c = self.company()
        key = "temporary-test-credential"
        c.start("接手产品", TEST_KEY, "1", materials=[upload("notes.txt", key)])
        ask, = self.pending(c)
        c.decide(ask["id"], True)
        c.keys["c1"] = key
        self.pending(c)
        self.assertEqual(c.find("intake_1")["status"], "failed")
        self.assertFalse(self.calls)
        self.assertFalse(c.state["ledger"])
        self.assertNotIn(key, json.dumps(c.snapshot()))

    def test_material_is_read_once_briefed_and_carried_into_every_task(self):
        c = self.company()
        c.start(mission="把小满手帐做成最好用的手帐应用", key=TEST_KEY, budget="1", materials=self.MATERIAL)
        ask, = self.pending(c)
        self.assertEqual((ask["kind"], self.calls), ("intake", []))  # Nothing is sent before the CEO agrees.
        for part in ("收到 2 个文件", "2 次模型调用", "邮箱 1 处"):
            self.assertIn(part, ask["detail"])
        self.assertNotIn("小满手帐", json.dumps(c.snapshot()["tasks"], ensure_ascii=False))
        c.decide(ask["id"], True)
        brief, = self.pending(c)
        self.assertEqual(brief["kind"], "brief")
        self.assertEqual([x["task_id"] for x in self.calls], ["intake_1", "intake_brief"])
        self.assertIn("=== README.md ===", self.calls[0]["material"])
        self.assertIn("下一步做安卓版", self.calls[0]["material"])
        self.assertFalse(any(i["kind"] == "hire" for i in c.state["inbox"]))  # Reading raises no proposals.
        c.decide(brief["id"], True, "小满手帐已上线 iOS，下一步做安卓版。")  # The CEO corrects the brief.
        self.assertEqual(c.snapshot()["firm"]["brief"], "小满手帐已上线 iOS，下一步做安卓版。")
        accept, = self.pending(c)
        self.assertEqual(accept["kind"], "acceptance")
        work = [x for x in self.calls if not x["task_id"].startswith("intake")]
        self.assertTrue(all(x["company_brief"] == "小满手帐已上线 iOS，下一步做安卓版。" for x in work))
        self.assertFalse(any("material" in x for x in work))
        final = next(t for t in c.state["tasks"] if t.get("final"))
        self.assertFalse(any(d.startswith("intake") for d in final["deps"]))
        c.decide(accept["id"], True)

        # Material added later waits for the next milestone and only the new part is read.
        c.materials([dict(name="用户反馈.txt", text="安卓用户最想要同步功能。")])
        c.advance("做安卓版")
        ask, = self.pending(c)
        self.assertIn("收到 1 个文件", ask["detail"])
        c.decide(ask["id"], True)
        before = len(self.calls)
        brief, = self.pending(c)
        self.assertNotIn("=== README.md ===", self.calls[before]["material"])
        self.assertEqual(self.calls[before + 1]["company_brief"], "小满手帐已上线 iOS，下一步做安卓版。")

    def test_the_ceo_can_skip_reading_and_secrets_never_get_in(self):
        c = self.company()
        with self.assertRaises(ValueError) as error:
            c.start(mission="x 目标", key=TEST_KEY, budget="1",
                    materials=[dict(name="config.py", text="KEY = 'sk-" + "a" * 30 + "'")])
        self.assertIn("config.py", str(error.exception))
        self.assertIsNone(c.state["run"])
        # One suspicious file among others is left out, not a reason to refuse the upload.
        c.start(mission="接手一个产品", key=TEST_KEY, budget="1",
                materials=self.MATERIAL + [dict(name="tests/fixture.py", text="KEY = 'sk-" + "a" * 30 + "'")])
        ask, = self.pending(c)
        self.assertNotIn("fixture.py", json.dumps(c.snapshot(), ensure_ascii=False))
        c.decide(ask["id"], False)
        self.pending(c)
        self.assertEqual(self.calls[0]["task_id"], "plan")
        self.assertNotIn("company_brief", self.calls[0])
        with self.assertRaises(ValueError):
            c.materials([dict(name="logo.png", data=base64.b64encode(b"\x00\x01").decode())])


if __name__ == "__main__":
    unittest.main()
