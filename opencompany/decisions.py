"""Local decision context and routing. No requests to model providers."""
import re


def affected(item, tasks):
    """Jobs held by this decision, including downstream consumers, excluding optional work."""
    active = [t for t in tasks if t["status"] in ("queued", "waiting") and not t.get("replaced_by")]
    if item["kind"] == "team":
        return active
    if item["kind"] in ("direction", "design"):
        blocked = {t["id"] for t in active if item["source"] in t["deps"] and not t.get("gate")}
    elif item.get("blocking_task"):
        blocked = {item["blocking_task"]}
    else:
        blocked = set()
    # The last assembly waits for the inbox even without a declared dependency.
    blocked.update(t["id"] for t in active if t.get("final") and not t.get("supersedes"))
    while True:
        more = {t["id"] for t in active if blocked.intersection(t["deps"])} - blocked
        if not more:
            return [t for t in active if t["id"] in blocked]
        blocked.update(more)


def communication(source, proposal, tasks):
    """Only suppress explicit status messages, acknowledgments, or identical assignments."""
    kind = proposal["kind"]
    if kind == "update":
        return "progress"
    if kind not in ("task", "consult"):
        return None
    request = (proposal.get("instruction") or proposal["detail"]) if kind == "task" else proposal["detail"]

    def normalize(text):
        return " ".join(text.lower().split()).rstrip("。.!！ ")

    body = normalize(request)
    if re.fullmatch(r"收到|好的|谢谢|已收到|已完成|已知悉|无需回复|请知悉|ok|noted|thanks|thank you|acknowledged|done", body):
        return "progress"
    for job in tasks:
        if (job["agent"] != proposal.get("agent") or job.get("replaced_by") or job["review"]
                or job["status"] in ("skipped", "cancelled", "failed")):
            continue
        if (kind == "consult") != (job.get("consultation") == "reply"):
            continue
        if (source["id"] in job["deps"] or source is job) and normalize(job["instruction"]) == body:
            return "duplicate_request"
    return None
