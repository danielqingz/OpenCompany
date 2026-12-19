"""An explicit handoff from one signed-off version to the next. No model calls here."""
from .workflow import task


def handoff(state, run_id):
    r = state["run"]
    if r["id"] != run_id or r["status"] != "completed" or r["mode"] != "live":
        raise ValueError("只能继续当前已验收的版本，请刷新项目")
    doc = next((a for a in state["artifacts"] if a["task"] == r.get("accepted")
                and a.get("review_status") == "accepted" and a.get("final")), None)
    if not doc:
        raise ValueError("找不到已验收的成果")
    # Copy only the latest result, never a chain of snapshots or past financial authorizations.
    previous = r.get("baseline", {})
    choices = list(previous.get("choices", []))
    for i in state["inbox"]:
        if (i["kind"] not in ("direction", "design") or i.get("by") or i.get("superseded")
                or i["status"] not in ("approved", "rejected")):
            continue
        choice = i.get("instruction", "") if i["status"] == "approved" else "未采用该提议"
        choices.append(dict(title=i["title"], choice=choice[:400], note=i.get("comment", "")[:200]))
    baseline = dict(run=run_id, task=doc["task"], goal=r["goal"], version=doc["version"], text=doc["text"],
                    choices=choices[-5:], direct=any(t.get("direct") and t.get("final") for t in state["tasks"]),
                    interactive=doc.get("interactive", False))
    if doc.get("files"):
        baseline["files"] = doc["files"]
    check = next((t for t in state["tasks"] if t["review"] and t["agent"] != "legal"
                  and t["deps"] == [doc["task"]] and not t.get("replaced_by")), None)
    active = [dict(a, status="idle") for a in state["agents"] if a["status"] != "removed"]
    ids = {a["id"] for a in active}
    if not check or doc["author"] not in ids or check["agent"] not in ids or doc["author"] == check["agent"]:
        raise ValueError("原作者或审核人已离开，请重新分工")
    return baseline, active, doc["author"], check["agent"]


def revision_jobs(author, reviewer, web):
    draft = dict(task("deliver", "更新应用" if web else "修改文稿", author,
                      "以上一版验收成果为基础，落实本次修改，保留未要求改变的功能或内容。", ["plan"]),
                 final=True, paired=True, web=web)
    check = dict(task("check", "核对改动", reviewer, "核对本次修改要求，检查是否破坏原有成果。",
                      ["deliver"], review=True), paired=True, web_review=web)
    return [draft, check]


def change_excerpts(base, doc):
    """Bounded evidence for the reviewer and CEO, including added and removed files."""
    before = base.get("files") or {"文稿": base["text"].strip()}
    after = doc.get("files") or {"文稿": doc["text"].strip()}
    changes = {}
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name, ""), after.get(name, "")
        if old == new:
            continue
        pos = next((n for n, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
        start, end = max(0, pos - 40), pos + 120

        def excerpt(text):
            return ("…" if start else "") + text[start:end] + ("…" if len(text) > end else "")

        changes[name] = dict(before=excerpt(old), after=excerpt(new))
    return changes
