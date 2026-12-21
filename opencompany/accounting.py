"""Project the existing ledger onto final versions. No extra billing or model calls."""
from collections import defaultdict


def delivery_costs(state):
    if not state.get("run") or state["run"]["mode"] != "live":
        return state
    tasks = {t["id"]: t for t in state["tasks"]}
    docs = [d for d in state["artifacts"] if d.get("final")]
    if not docs:
        return state
    # A milestone produces one deliverable, potentially revised. Its first version
    # owns shared expenses (planning, research and intermediate reviews) exactly once.
    first = docs[0]["task"]
    totals = defaultdict(lambda: dict(preparation=0, writing=0, review=0, legal=0,
                                      settled=0, uncertain=0, reserved=0, calls=0))
    for e in state["ledger"]:
        task = tasks.get(e["task"], {})
        owner, phase = first, "preparation"
        if task.get("final"):
            owner, phase = task["id"], "writing"
        elif task.get("review") and tasks.get(task["deps"][0], {}).get("final"):
            owner = task["deps"][0]
            phase = "legal" if task["agent"] == "legal" else "review"
        bill = totals[owner]
        bill["calls"] += 1
        if e["status"] == "settled":
            bill[phase] += e["cost"]
            bill["settled"] += e["cost"]
        elif e["status"] in ("uncertain", "reserved"):
            bill[e["status"]] += e["reservation"]
    for doc in docs:
        doc["costs"] = totals[doc["task"]]
    return state
