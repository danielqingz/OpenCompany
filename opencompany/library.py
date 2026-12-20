"""Material the CEO hands over about an existing product: text, files, folders and zip archives.
The company reads it once, in pieces, and keeps a one-page brief every later task can see."""
import base64
import binascii
import io
import re
import sqlite3
import urllib.error
import urllib.request
import zipfile
from contextlib import closing

from .office import personal, usd
from .provider import estimate
from .workflow import check_text, reserve_for, task

MAX_FILE = 200_000      # bytes per file
MAX_FILES = 600
MAX_TOTAL = 3_000_000   # characters kept per upload
PIECE = 6000            # estimated tokens of material per model call
MAX_PIECES = 12         # calls spent reading per milestone
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next",
             ".idea", ".vscode", "vendor", "target", ".pytest_cache", ".mypy_cache"}
SECRETS = re.compile(r"(^\.env|\.pem$|\.key$|\.p12$|\.pfx$|^id_(rsa|ed25519)|credentials|secrets?\.)", re.I)
NOISE = re.compile(r"(\.lock$|-lock\.json$|\.min\.(js|css)$|\.map$|\.svg$|\.ipynb$|\.sqlite3?$|\.db$)", re.I)
FIRST = re.compile(r"(^|/)(readme|changelog|todo|roadmap|contributing)[^/]*$|\.(md|rst|txt)$", re.I)
SECOND = re.compile(r"(^|/)(pyproject\.toml|package\.json|cargo\.toml|go\.mod|requirements[^/]*\.txt|dockerfile|makefile)$", re.I)
READ = "阅读 material 里的资料，为刚接手这家公司的同事写要点：产品是什么，现在做到哪了，已经定下的事和约束，还没解决的问题。只写资料里有的内容，不超过 600 字。"
BRIEF = "把各份要点合并成一页入职简报，依次写：公司与产品，现状与进度，约束，未决问题，资料没有覆盖的部分。如果已有 company_brief，在它的基础上更新。不超过 1500 字。"


REPO = re.compile(r"https://github\.com/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100}?)(\.git)?/?")
MAX_REPO = 30_000_000


def download(owner, repo):
    """The default branch of a public repository as a zip. GitHub serves it without a login."""
    url = f"https://codeload.github.com/{owner}/{repo}/zip/HEAD"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "opencompany"}),
                                    timeout=40) as response:
            data = response.read(MAX_REPO + 1)
    except (urllib.error.URLError, OSError):
        raise ValueError(f"无法下载 {owner}/{repo}，请确认它是公开仓库") from None
    if len(data) > MAX_REPO:
        raise ValueError(f"{owner}/{repo} 超过 30 MB，请改为上传需要的文件")
    return data


def gather(uploads):
    """Decode what the browser sent. Returns the readable documents and why the rest was left out."""
    if not isinstance(uploads, list) or len(uploads) > MAX_FILES:
        raise ValueError(f"一次最多 {MAX_FILES} 个文件")
    docs, skipped, total = [], {}, 0

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    def add(name, raw):
        nonlocal total
        parts = name.replace("\\", "/").strip("/").split("/")
        if SKIP_DIRS.intersection(parts[:-1]) or NOISE.search(parts[-1]):
            return skip("依赖或生成文件")
        if SECRETS.search(parts[-1]):
            return skip("可能含密钥")
        if len(raw) > MAX_FILE:
            return skip("超过 200 KB")
        try:
            text = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            return skip("不是文本")
        if not text or "\0" in text:
            return skip("不是文本")
        if total + len(text) > MAX_TOTAL or len(docs) >= MAX_FILES:
            return skip("超出总量上限")
        total += len(text)
        docs.append(dict(name="/".join(parts)[:300], text=text))

    for item in uploads:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
            raise ValueError("资料格式无效")
        if isinstance(item.get("text"), str):
            add(item["name"], item["text"].encode("utf-8"))
            continue
        if "url" in item:
            match = REPO.fullmatch(item["url"]) if isinstance(item["url"], str) else None
            if not match:
                raise ValueError("请填写 GitHub 公开仓库的地址，例如 https://github.com/owner/repo")
            raw = download(match[1], match[2])
        else:
            try:
                if not isinstance(item.get("data"), str):
                    raise ValueError
                raw = base64.b64decode(item["data"], validate=True)
            except (binascii.Error, ValueError):
                raise ValueError("资料格式无效") from None
            if not item["name"].lower().endswith(".zip"):
                add(item["name"], raw)
                continue
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    if info.file_size > MAX_FILE:  # Checked before reading, so a zip bomb is never expanded.
                        skip("超过 200 KB")
                    else:
                        add(info.filename, archive.read(info))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
            skip("无法解压")
    return docs, skipped


def no_secrets(docs, skipped, keys=()):
    """Leave out files that seem to hold a key. Only refuses when nothing else is left."""
    clean = []
    keys = tuple(keys)
    for d in docs:
        try:
            check_text(d["text"] + d["name"], keys)
            clean.append(d)
        except ValueError:
            skipped["可能含密钥"] = skipped.get("可能含密钥", 0) + 1
    if not clean and skipped.get("可能含密钥"):
        name = docs[0]["name"] if len(docs) == 1 else ""
        try:
            check_text(name, keys)
        except ValueError:
            name = ""
        raise ValueError(f"{name or '资料'} 里有疑似密钥。请从本次导入排除该文件，无需删除源码。")
    return clean


def pieces(docs):
    """Pack documents into model-sized pieces, documentation first. Returns pieces and unread names."""
    def rank(d):
        return (0 if FIRST.search(d["name"]) else 1 if SECOND.search(d["name"]) else 2,
                d["name"].count("/"), d["name"])
    packed, unread, current, size = [], [], [], 0
    for d in sorted(docs, key=rank):
        text = f'=== {d["name"]} ===\n{d["text"]}'
        while estimate(text) > PIECE:
            text = text[:int(len(text) * 0.8)] + "\n（已截断）"
        cost = estimate(text)
        if current and size + cost > PIECE:
            packed.append("\n\n".join(current))
            current, size = [], 0
        if len(packed) >= MAX_PIECES:
            unread.append(d["name"])
            continue
        current.append(text)
        size += cost
    if current:
        packed.append("\n\n".join(current))
    return packed, unread


class Library:
    def take_in(self, docs, skipped=None):
        """Store new material and ask the CEO whether the company should read it now."""
        r = self.state["run"]
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executemany("INSERT INTO materials(company, name, text, read) VALUES(?, ?, ?, 0)",
                          [(r["company"], d["name"], d["text"]) for d in docs])
        self.firm["materials"] = self.firm.get("materials", 0) + len(docs)
        if skipped and skipped.get("可能含密钥"):
            self.event("materials_excluded", f'已从本次导入排除 {skipped["可能含密钥"]} 个疑似含密钥的文件')
        return self.offer_reading(skipped or {})

    def unread(self):
        with closing(sqlite3.connect(self.db)) as c:
            return [dict(name=n, text=t) for n, t in c.execute(
                "SELECT name, text FROM materials WHERE company=? AND read=0 ORDER BY rowid",
                (self.state["run"]["company"],))]

    def offer_reading(self, skipped=()):
        r, docs = self.state["run"], self.unread()
        if not docs or r["mode"] == "sample" or self.find("plan")["status"] != "queued":
            return None  # Material that arrives mid-milestone waits for the next one.
        packed, left = pieces(docs)
        coo = next(a for a in self.state["agents"] if a["id"] == "coo")
        estimate_usd = (len(packed) + 1) * reserve_for(self.tier(coo)) // 2
        found = personal("\n".join(d["text"] for d in docs))
        notes = [f'收到 {len(docs)} 个文件，约 {sum(len(d["text"]) for d in docs):,} 字。'
                 f'读完需要 {len(packed) + 1} 次模型调用，财务估算薪资 {usd(estimate_usd)}。']
        if left:
            notes.append(f"资料太多，这次先读文档和靠前的 {len(docs) - len(left)} 个文件，其余 {len(left)} 个不读。")
        if skipped:
            if skipped.get("可能含密钥"):
                notes.append(f'已从本次导入排除 {skipped["可能含密钥"]} 个疑似含密钥的文件，无需删除源码。')
            other = [f"{reason} {count} 个" for reason, count in skipped.items() if reason != "可能含密钥"]
            if other:
                notes.append("已跳过：" + "、".join(other) + "。")
        if found:
            notes.append(f'法务发现{"、".join(found)}。阅读时会原文发送给模型平台。')
        return self.inbox("intake", "先读一遍你给的资料？", "\n".join(notes), None,
                          blocking_task="plan", pieces=len(packed))

    def read_material(self):
        """The CEO said yes: one reading task per piece, then one brief the CEO confirms."""
        r = self.state["run"]
        # Recheck the actual stored files against the current keys before packing.
        skipped = {}
        packed, _ = pieces(no_secrets(self.unread(), skipped, self.keys.values()))
        if skipped:
            self.event("materials_excluded", f'复查时排除 {skipped["可能含密钥"]} 个疑似含密钥的文件')
        for piece in packed:
            check_text(piece, self.keys.values())
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("DELETE FROM intake WHERE run=?", (r["id"],))
            c.executemany("INSERT INTO intake(run, n, text) VALUES(?, ?, ?)",
                          [(r["id"], n, text) for n, text in enumerate(packed, 1)])
            c.execute("UPDATE materials SET read=1 WHERE company=?", (r["company"],))
        readers = [dict(task(f"intake_{n}", f"读资料 {n}/{len(packed)}", "coo", READ, []), intake=n)
                   for n in range(1, len(packed) + 1)]
        brief = dict(task("intake_brief", "写入职简报", "coo", BRIEF, [t["id"] for t in readers]), intake="brief")
        self.state["tasks"] += [*readers, brief]
        self.find("plan")["deps"] = ["intake_brief"]

    def material_for(self, t):
        with closing(sqlite3.connect(self.db)) as c:
            row = c.execute("SELECT text FROM intake WHERE run=? AND n=?",
                            (self.state["run"]["id"], t["intake"])).fetchone()
        # Keys may change when an interrupted reading resumes. Check the exact outgoing piece.
        material = row[0] if row else ""
        try:
            check_text(material, self.keys.values())
        except ValueError:
            raise ValueError("阅读前复查发现疑似密钥，已阻止发送该批资料") from None
        return material

    def materials(self, uploads):
        """Add material to the company at any time. It is read when the next milestone starts."""
        docs, skipped = gather(uploads)
        with self.cv:
            r = self.state["run"]
            if not r or r["mode"] == "sample":
                raise ValueError("请先新建公司")
            docs = no_secrets(docs, skipped, self.keys.values())
            if not docs:
                raise ValueError("没有可读的文本资料")
            self.take_in(docs, skipped)
            self.event("materials", f"CEO 追加了 {len(docs)} 份资料")
            self.save_firm()
            self.save()
            self.cv.notify_all()
