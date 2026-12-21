"""Evidence for the existing editorial review. Never edit the submitted draft."""
import re

URL = re.compile(r"""https?://[^\s<>"'“”‘’「」【】。，！？；、（）)\]]+""", re.I)
LINK = re.compile(
    r"(?:(?:附上?|带上|包含|加入|加上|保留|给出|使用|放上?|写明|插入|贴上|加|链接为|链接必须是)"
    r"(?:准确的?|完整的?|以下|这个|该|原|仓库|项目|官网|地址|链接|网址|原样|github|repo|url|在文末|\s)*"
    r"|\b(?:include|append|keep|add|use|retain|link to)\b(?: the| this| exact| following| repo| github| link| url)*"
    r"|^(?:仓库链接|指定链接|准确链接|链接|URL)\s*[:：])"
    r'''[\s:：("「“\[]*$''', re.I)
NEGATIVE = re.compile(r"参考|示例|比如|例如|不要|无需|不必|不用|请勿|禁止|不可|不能|不应|不含|不加|不附|\b(?:not|never|avoid|without|don't)\b", re.I)
UNIT = r"\s*(?:个\s*)?(?:英文|中文)?(字符|字(?!节|母)|单词|words?\b|char(?:acter)?s?\b)"
LENGTH = re.compile(r"(?P<op>不超过|不得超过|至多|最多|上限为?|至少|不少于|不低于|最少|恰好|正好|"
                    r"at most|max(?:imum)?(?: of)?|at least|min(?:imum)?(?: of)?|exactly|<=|>=|≤|≥)?"
                    r"\s*(?<![\d.])(?P<n>\d{1,6})(?:\s*[-–—~～到至]\s*(?P<end>\d{1,6}))?" + UNIT +
                    r"(?P<suffix>以内|以下|以上|内| or fewer| or less| or more)?", re.I)
ONLY_FIRST = re.compile(r"(?:只|仅)(?:允许|能|需|需要|可|要)?(?:修改|改写|更改|调整|替换|改动|改|把|将|重写)?(?:首句|第一句|第1句)"
                        r"|\bonly (?:change|edit|rewrite|modify) (?:the )?first sentence\b", re.I)
KEEP_SECOND = re.compile(r"(?:第二句|第2句|其余|剩余|后文|后面|其他内容).{0,14}?(?:不变|不动|原样|别改|不改|不要改)"
                         r"|(?:保留|不改动?|不要改|原样保留)(?:第二句|第2句|其余内容)"
                         r"|keep (?:the )?(?:second sentence|rest) unchanged", re.I)
KEEP_URL = re.compile(r"(?:链接|URL).{0,8}(?:不变|不动|原样|不改)|(?:原样保留|保留原)(?:链接|URL)"
                      r"|keep (?:the )?(?:link|url) unchanged", re.I)
QUOTED = re.compile(r'(?:原样保留|逐字保留|保留原文|保留|keep|preserve|retain)\s*[:：]?\s*[「“"]([^」”"\n]+)[」”"]', re.I)
END = re.compile(r'(?:[。！？]+|[.!?]+(?=\s|$)|\n)')


def urls(text):
    return [m.group().rstrip(".,;:!?") for m in URL.finditer(text)]


def split_first(text):
    # A period inside a domain is not a sentence boundary. Keep every separator in the tail.
    match = END.search(text)
    if not match:
        return text, ""
    end = match.start() if match.group() == "\n" else match.end()
    return text[:end], text[end:]


def instructions(text):
    # Selection annotations are quoted data, not additional instructions.
    return re.sub(r"^〔v\d+ [^〕]+〕.*$", "", text, flags=re.M).strip()


def opening_edit(goal, text):
    """Offer a scoped replacement only for explicit first-sentence edits."""
    return bool(ONLY_FIRST.search(instructions(goal)) and split_first(text)[1])


def required_urls(task):
    for m in URL.finditer(task):
        prefix = re.split(r"[。；;，,\n]", task[:m.start()].rstrip())[-1].strip()
        if NEGATIVE.search(prefix) or not LINK.search(prefix):
            continue
        yield m.group().rstrip(".,;:!?")


def checks(task, text, before=None):
    """Opt in only on explicit requirements in the user's text, never planner suggestions."""
    out = []

    def record(kind, ok, detail):
        row = dict(kind=kind, ok=ok, detail=detail)
        if row not in out:
            out.append(row)

    task = instructions(task)
    actual = urls(text)
    for expected in required_urls(task):
        ok = expected in actual
        detail = f"链接 {expected}" if ok else f"要求 {expected}，实际 " + ("、".join(actual[:3]) or "缺少链接")
        record("url", ok, detail)

    plain = URL.sub("", task)
    for m in LENGTH.finditer(plain):
        op, n, end, unit, suffix = m.groups()
        prefix = plain[max(0, m.start()-5):m.start()]
        if not (op or end or suffix) or re.search(r"不要|无需|不用|不必|示例|例如|参考", prefix):
            continue
        words = unit.lower().startswith(("word", "单词"))
        count = len(text.split()) if words else len(text)
        n = int(n)
        if end:
            ok = n <= count <= int(end)
        elif ((op or "").lower() in ("至少", "不少于", "不低于", "最少", "at least", "min",
                                     "minimum", "minimum of", "min of", ">=", "≥")
              or (suffix or "").lower() in ("以上", " or more")):
            ok = count >= n
        elif (op or "").lower() in ("exactly", "恰好", "正好"):
            ok = count == n
        else:
            ok = count <= n
        record("length", ok, f'{m.group().strip()}，实际 {count} {"词" if words else "字符"}')

    for m in QUOTED.finditer(task):
        if not NEGATIVE.search(task[max(0, m.start()-4):m.start()]):
            record("literal", m[1] in text, f"原文「{m[1]}」")
    first_only = ONLY_FIRST.search(plain)
    if before is not None and first_only and re.search(r"改成问句|改为问句|变成问句|to a question|into a question", plain, re.I):
        first = split_first(text)[0]
        record("question", first.endswith(("?", "？")), "首句以问号结尾")
    if before is not None and KEEP_URL.search(plain):
        for expected in urls(before):
            record("url", expected in actual, f"保留原链接 {expected}")
    if before is not None and (first_only or KEEP_SECOND.search(plain)):
        _, old = split_first(before)
        _, new = split_first(text)
        label = "首句之后"
        if not first_only and re.search(r"第二句|第2句|second sentence", plain, re.I):
            old, new = split_first(old.lstrip())[0], split_first(new.lstrip())[0]
            label = "第二句"
        if label == "第二句" and not old:
            record("preserve", False, "原稿未识别到第二句，需人工核对")
        elif old == new:
            record("preserve", True, label + "逐字符一致")
        else:
            pos = next((i for i, (x, y) in enumerate(zip(old, new)) if x != y), min(len(old), len(new)))
            area = slice(max(0, pos - 12), pos + 32)
            record("preserve", False, f"{label}第 {pos+1} 个字符起有变化，原文 {old[area]!r}，新稿 {new[area]!r}")
    return out


def feedback_items(note):
    return [p.strip() for p in re.split(r"[，；。\n;]+|,\s+", instructions(note)) if p.strip()] or [note]


def comparison(before, after, note, findings):
    """Unsubstantiated claims stay open. Always show the actual hook and length."""
    old, new = split_first(before)[0], split_first(after)[0]
    hook = f"开头未变「{old[:110]}」" if old == new else f"开头「{old[:110]}」→「{new[:110]}」"
    lines = [f"{len(before)} → {len(after)} 字符　{hook}"]
    pending = False
    for i, request in enumerate(feedback_items(note)):
        row = findings[i] if isinstance(findings, list) and i < len(findings) else None
        if not isinstance(row, dict) or row.get("request") != request:
            row = {}
        change, gap = row.get("change"), row.get("remaining")
        evidence = all(isinstance(q, str) and q.strip() and q in draft for q, draft in
                       ((row.get("before"), before), (row.get("after"), after)))
        if not (evidence and isinstance(change, str) and change.strip() and isinstance(gap, str) and gap.strip()
                and not generic(change)):
            reason = "审核人未给出可核对的改动和遗留问题"
            if re.search(r"太短|加长|长一点|增加篇幅|too short", request, re.I):
                reason = f"增加 {len(after)-len(before)} 个字符，是否足够请确认" if len(after) > len(before) else "篇幅未增加"
            elif re.search(r"吸引|钩子|抓人|engaging|catchy", request, re.I):
                reason = "开头没有变化" if old == new else "审核人未说明新开头如何吸引读者"
            lines.append(f"待 CEO 判断　{request}　{reason}")
            pending = True
            continue
        status = row.get("status")
        if status == "met" and before != after and row["before"] != row["after"] and not re.search(
                r"吸引|有趣|抓人|生动|打动|精彩|太短|太长|语气|engaging|catchy|appealing", request, re.I):
            result = "已落实"
        else:
            result = "未解决" if status == "unresolved" else "待 CEO 判断"
            pending = True
        lines.append(f"{result}　{request}　{change[:240]}　{gap[:200]}")
        if row["before"] != old or row["after"] != new:
            lines.append(f'「{row["before"][:90]}」→「{row["after"][:90]}」')
    return "\n".join(lines), pending


def generic(text):
    return re.fullmatch(r"(?:无具体错误|格式正确|无|审核通过|通过|合格|none|pass|ok|[\s，。,.、/／])+", text, re.I)


def editorial_report(doc, old, task, findings, opinion, verdict):
    """Keep measured differences visible even when the reviewer claims success."""
    rows = doc.get("checks", [])
    lines = [("符合　" if c["ok"] else "不符　") + c["detail"] for c in rows]
    notes = doc.get("quality_notes", [])
    lines.extend("待核对　" + note for note in notes)
    pending = bool(notes) or any(not c["ok"] for c in rows)
    if verdict == "rework" and not pending and any(c["kind"] == "preserve" for c in rows):
        # A narrow edit passed the objective checks. Show objections without regenerating the text.
        lines.append("审核人建议返工，已通过原文保留检查，请 CEO 确认。")
        pending = True
    if old:
        report, open_items = comparison(old["text"], doc["text"], task["feedback"], findings)
        lines.append(report)
        pending = pending or open_items or verdict == "rework"
        if task.get("partial_review"):
            lines.append("复审仅收到两版节选，全文待 CEO 核对")
            pending = True
    if pending or old:
        # Preserve specific caveats, but don't repeat a bare pass over contradictory evidence.
        if opinion.strip() and not generic(opinion):
            lines.append("审核意见　" + opinion[:600])
    else:
        lines.append(opinion)
    return "\n".join(lines), pending


PROHIBITION = re.compile(
    r"\b(?:is|are) (?:strictly )?(?:not (?:allowed|permitted)|prohibited|forbidden|banned)\b"
    r"|\b(?:policy|platform|law|rules?) (?:forbids?|prohibits?|requires?)\b"
    r"|(?:平台|官方|政策|法律|规定|条款|系统)(?:明确|规定|要求|已)?(?:禁止|不允许|不支持|不得|必须|仅允许)"
    r"|(?:严禁|明令禁止|不被允许)", re.I)


def quality_notes(text, brief, *, self_contained):
    """Advisories, never new acceptance criteria. Only ask about policy in unsourced copy."""
    notes = []
    if not re.search(r"重复|反复|复沓|副歌|诗歌|歌词|逐字|repeat|refrain|lyrics|verbatim|poem", brief, re.I):
        last = ""
        for part in END.split(text):
            sentence = part.strip()
            if not sentence:
                continue
            if sentence == last and len(sentence) >= 12 and brief.count(sentence) < 2:
                notes.append(f"相邻句重复「{sentence[:80]}」")
                break
            last = sentence
    if (self_contained and not PROHIBITION.search(brief)
            and not re.search(r"翻译|译成|translate|禁令|禁止|不允许|不得|政策|policy|ban\b", brief, re.I)):
        match = PROHIBITION.search(text)
        if match:
            notes.append(f"请确认限制的依据「{text[max(0, match.start()-36):match.end()+32]}」")
    return notes


def review_echo(opinion, drafts):
    """Match an entire copied draft, ignoring only whitespace. Preserve genuine commentary."""
    value = " ".join(opinion.split())
    for draft in drafts:
        source = " ".join(draft.split())
        if source and value in (source, source + " " + source):
            return True
    return False
