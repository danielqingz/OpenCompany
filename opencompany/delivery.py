"""Offline web deliverables. Never execute model output on the host or use it as a path."""
import io
import re
import zipfile
from html.parser import HTMLParser

from .workflow import check_text, label


def target(goal, mode="auto"):
    if mode not in ("auto", "document", "web"):
        raise ValueError("请选择交付类型")
    if mode != "auto":
        return mode
    if re.search(r"文案|招人|建议书|需求分析|改写|翻译|润色|营销|招募|调研|可行性|推广|宣传|需求文档|计划书|开发报告|计划$|规划$|方案$|开发计划|策划案|技术方案|评估|评审|"
                 r"\b(plan|proposal|strategy|research|report|copywriting|marketing|specification|PRD)\b", goal, re.I):
        return "document"
    product = r"(?:(?<![a-z])app(?![a-z])|应用|小游戏|游戏|网页|网站|单页|落地页|小程序|index\.html|\b(?:website|webpage|game|landing page|web app)\b)"
    build = r"(?:开发|写|做(?!成)|实现|搭建|制作|创建|构建|生成|交付|可玩|可运行|\b(?:build|make|create|implement|develop|code|write|playable)\b)"
    return "web" if re.search(product, goal, re.I) and re.search(build, goal, re.I) else "document"


def interactive(goal):
    return bool(re.search(r"游戏|剪刀布|可玩|交互|(?<![a-z])app(?![a-z])|应用|\bgame\b|interactive", goal, re.I))


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = set()
        self.scripting = False
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        a = dict(attrs)
        if tag in ("iframe", "object", "embed", "base", "frame") or (tag == "meta" and "http-equiv" in a):
            raise ValueError("网页不能嵌入其他页面、修改安全策略或自动跳转")
        if tag == "script":
            self.in_script = True
        if tag == "link" or any(k in a and not (a[k] or "").startswith(("data:", "#"))
                                for k in ("src", "href", "action", "formaction")):
            raise ValueError("请移除外部链接和资源。style.css 和 app.js 由系统自动载入")
        if any(k.startswith("on") and v for k, v in attrs):
            self.scripting = True

    def handle_data(self, data):
        if self.in_script and data.strip():
            self.scripting = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False


def web_files(value, keys, needs_script):
    raw = value.get("files")
    if raw is None:
        # Also accept an entire HTML answer, optionally fenced, never a snippet inside a report.
        html = label(value.get("artifact"), 32000)
        fence = re.fullmatch(r"```html\s*(.*?)\s*```", html, re.I | re.S)
        raw = {"index.html": fence[1] if fence else html}
    if not isinstance(raw, dict) or "index.html" not in raw or raw.keys() - {"index.html", "style.css", "app.js"}:
        raise ValueError("必须交付 files.index.html，可另附 style.css 和 app.js")
    files = {name: label(text, 32000) for name, text in raw.items()}
    if sum(map(len, files.values())) > 32000:
        raise ValueError("请精简应用源码至 32000 字符以内")
    for text in files.values():
        if "\x00" in text:
            raise ValueError("源码包含空字符")
        text.encode("utf-8")
        check_text(text, keys)
    html = files["index.html"]
    if (not re.match(r"(?:<!doctype\s+html>\s*)?<html\b", html, re.I)
            or not re.search(r"</body>\s*</html>\s*$", html, re.I)):
        raise ValueError("没有完整的 index.html。请返回可直接运行的 HTML 源码，不能交计划或报告")
    # Accept one conventional reference per file as well as our automatic linking convention.
    for name, tag, attr in (("app.js", "script", "src"), ("style.css", "link", "href")):
        if name in files:
            if re.search(r"</(?:style|script)\b", files[name], re.I):
                raise ValueError("独立 CSS 或 JS 文件不能含结束标签")
            pattern = rf"""<{tag}\b[^>]*\b{attr}\s*=\s*["'](?:\./)?{re.escape(name)}["'][^>]*>"""
            html = re.sub(pattern + (r"\s*</script>" if tag == "script" else ""), "", html, flags=re.I)
    page = Page()
    page.feed(html)
    page.close()
    if "body" not in page.tags or page.in_script:
        raise ValueError("HTML 缺少 body 或脚本未闭合")
    if needs_script and not (page.scripting or "app.js" in files):
        raise ValueError("交互应用缺少 JavaScript，请实现核心操作")
    if "style.css" in files:
        if not re.search("</head>", html, re.I):
            raise ValueError("请在 index.html 包含完整的 head")
        html = re.sub("</head>", '<link rel="stylesheet" href="style.css"></head>', html, count=1, flags=re.I)
    if "app.js" in files:
        html = re.sub(r"</body>\s*</html>\s*$", '<script src="app.js"></script></body></html>', html, flags=re.I)
    files["index.html"] = html
    return files


def project_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("index.html", "style.css", "app.js"):
            if name in files:
                z.writestr(name, files[name].encode("utf-8"))
    return buf.getvalue()
