"""Every sentence people can read has an English version. New wording without one fails here."""
import ast
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "opencompany"
CJK = re.compile(r"[\u4e00-\u9fff]")
# Prompts for models, matching rules and default texts with their own English version.
SKIP_FILES = {"sample", "legacy_sample", "preview"}
SKIP_NAMES = {"DUTIES", "WORDING", "CHARTER", "PROCEDURES", "BRIEF", "READ"}
NOT_SHOWN = {
    "只提交替换后的第一句，系统将保留首句之后的原文。", "交付完整、可离线打开的应用。", "离线示例", "OpenCompany 已停止。",
    "上次岗位数有误。只生成 {} 个业务岗位，不含负责人和法务。", "（已截断）", "单词", "[密钥]", "[已删除密钥]",
    "{}\n…（中间略去 {} 字）…\n{}"}


def server_strings():
    for file in sorted(ROOT.glob("*.py")):
        if file.stem in SKIP_FILES:
            continue
        tree = ast.parse(file.read_text(encoding="utf8"))
        skip = set()
        for node in ast.walk(tree):
            hidden = (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                      or isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in SKIP_NAMES)
            # Patterns and word lists read the user's text. They are never displayed.
            hidden = hidden or isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and (
                getattr(node.func.value, "id", "") == "re")
            hidden = hidden or isinstance(node, ast.Compare) and isinstance(node.ops[0], ast.In)
            if hidden:
                skip.update(id(child) for child in ast.walk(node))
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                skip.update(id(part) for part in node.values)
        for node in ast.walk(tree):
            if id(node) in skip:
                continue
            if isinstance(node, ast.JoinedStr):
                text = "".join(p.value if isinstance(p, ast.Constant) else "{}" for p in node.values)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
            else:
                continue
            if CJK.search(text) and "\\" not in text and "|" not in text:
                error = re.fullmatch(r'\{"error":"(.+)"\}', text)
                yield f"{file.name}:{node.lineno}", error[1] if error else text


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class EnglishTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        script = ("global.document={documentElement:{getAttribute:()=>'en'}};"
                  "require(process.argv[1]);const {EN,say,localize}=globalThis.I18N;"
                  "console.log(JSON.stringify({EN,said:JSON.parse(process.argv[2]).map(say)}))")
        cls.samples = {
            "「写稿」未完成。平台拒绝了请求（429）：rate limited": "“写稿” was not finished. The platform refused the request (429): rate limited",
            "返工：核对最终稿": "Rework: Check the final draft",
            "法务发现邮箱 1 处、手机号 2 处。继续则原文发送给模型平台。":
                "Legal found email address ×1, phone number ×2. Continuing sends it to the model platform as is.",
            "符合　最多 280 字符，实际 127 字符\n审核意见　Looks fine": "Met　最多 280 字符, actual 127 characters\nReview notes　Looks fine",
            "第 2 个模型，还没有填 API Key": "Model 2: the API key is missing",
            "用户自己写的标题": "用户自己写的标题", "Plain English、fine": "Plain English、fine"}
        out = subprocess.run(["node", "-e", script, str(ROOT / "web" / "i18n.js"), json.dumps(list(cls.samples))],
                             capture_output=True, check=True, encoding="utf8").stdout
        data = json.loads(out)
        cls.english, cls.said = data["EN"], data["said"]

    def test_server_wording(self):
        keys = list(self.english)
        missing = [f"{where} {text}" for where, text in server_strings()
                   if text.strip() not in NOT_SHOWN and not any(text.strip() in key for key in keys)]
        self.assertEqual(missing, [])

    def test_page_wording(self):
        missing = set()
        for name in ("app.js", "templates.js"):
            source = (ROOT / "web" / name).read_text(encoding="utf8")
            for text in re.findall(r"\btr\('((?:[^'\\]|\\.)*)'\)", source):
                text = text.replace("\\n", "\n")
                if text not in self.english:
                    missing.add(text)
            code = re.sub(r"^\s*//.*$|/\^?[^/\n]*[\u4e00-\u9fff][^/\n]*/\w*\.test", "", source, flags=re.M)
            labels = re.search(r"const labels = \{(.*?)\n\};", code, re.S)
            if labels:
                missing.update(x for x in re.findall(r":\s*'([^']+)'", labels[1])
                               if CJK.search(x) and x not in self.english)
                code = code.replace(labels[0], "")
            bare = re.findall(r"(?<!tr\()'((?:[^'\\\n]|\\.)*[\u4e00-\u9fff](?:[^'\\\n]|\\.)*)'", code)
            missing.update(f"not wrapped in tr(): {x}" for x in bare if x != "中文")
        page = (ROOT / "web" / "index.html").read_text(encoding="utf8")
        for found in re.findall(r'>([^<>]+)<|(?:placeholder|title|aria-label)="([^"]*)"', page):
            text = "".join(found).strip()
            if CJK.search(text) and text not in self.english:
                missing.add(text)
        self.assertEqual(sorted(missing), [])

    def test_no_chinese_left_and_placeholders_match(self):
        for key, value in self.english.items():
            self.assertFalse(CJK.search(value), key)
            self.assertEqual({int(n) for n in re.findall(r"\{(\d)\}", value)}, set(range(key.count("{}"))), key)

    def test_composed_sentences(self):
        self.assertEqual(self.said, list(self.samples.values()))


if __name__ == "__main__":
    unittest.main()
