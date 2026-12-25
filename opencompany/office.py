"""Standing departments. Finance and HR apply fixed rules and cost nothing; legal reviews with a model.
Each settles routine matters itself and sends the exceptions to the CEO."""
import re
from uuid import uuid4

from .provider import Tier
from .workflow import MAX_INBOX, MAX_TASKS, agent, reserve_for, timestamp

NAMES = {"hr": "人事", "finance": "财务", "legal": "法务"}
HEADCOUNT = {"auto": 8, "lean": 4}  # workers, not counting the COO or legal
PERSONAL = (("邮箱", r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"), ("身份证号", r"(?<!\d)\d{17}[\dXx](?!\d)"),
            ("手机号", r"(?<!\d)1[3-9]\d{9}(?!\d)"), ("长数字串", r"(?<!\d)\d{13,19}(?!\d)"))
def usd(amount):
    return "$" + (f"{amount/1_000_000:.4f}".rstrip("0").rstrip(".") or "0")


def personal(text):
    found = []
    for name, pattern in PERSONAL:
        text, count = re.subn(pattern, " ", text)
        if count:
            found.append(f"{name} {count} 处")
    return found


class BackOffice:
    def office(self):
        return bool(self.state["run"].get("office"))

    def record(self, by, kind, title, detail, source=None, **data):
        """A decision a department made on its own. It sits in the same list as the CEO's."""
        if len(self.state["inbox"]) >= MAX_INBOX:
            return None
        item = dict(id=uuid4().hex, kind=kind, title=title, detail=detail, status="approved",
                    source=source, by=by, decided=timestamp(), comment="", **data)
        self.state["inbox"].append(item)
        self.event("office_decided", f"{NAMES[by]}：{title}", source and self.find(source),
                   approval=item["id"])
        return item

    def free(self):
        r = self.state["run"]
        return r["budget"] - r["spent"] - r["held"]

    # Finance: what the rest of the plan will cost, and which model each member runs on.

    def ratio(self):
        """Tasks reserve their ceiling and usually spend less. Use this project's record once it has one."""
        settled = [e for e in self.state["ledger"] if e["status"] == "settled" and e["reservation"]]
        if len(settled) < 3:
            return 0.5
        return min(1, max(0.1, sum(e["cost"] for e in settled) / sum(e["reservation"] for e in settled)))

    def outlook(self, extra=0):
        tasks = self.state["tasks"]
        people = {a["id"]: a for a in self.state["agents"]}
        ahead = sum(reserve_for(self.task_tier(t, people[t["agent"]])) for t in tasks
                    if t["status"] in ("queued", "waiting"))
        if not any(t["review"] and self.find(t["deps"][0]).get("final") for t in tasks):
            final = next((t for t in tasks if t.get("final")), None)
            reviewer = next((t["agent"] for t in tasks if t["review"] and final
                             and t["agent"] != final["agent"]), "coo")
            ahead += reserve_for(self.tier(people[reviewer]))
        if ("legal" in people and self.effort()["legal"] and
                not any(t["review"] and t["agent"] == "legal" and not t.get("replaced_by") for t in tasks)):
            ahead += reserve_for(self.tier(people["legal"]))
        return int((ahead + extra) * self.ratio())

    def cheapest(self, level):
        usable = [c for c in self.state["run"]["connections"] if self.has_key(c)]
        return min(usable, key=lambda c: reserve_for(self.limited(Tier(**c["tiers"][level]))))

    def switch(self, a, level):
        a.update(agent(a["id"], a["name"], a["department"], level, self.cheapest(level)))
        return f'{a["name"]} → {a["model"]}'

    def movable(self):
        return [a for a in self.state["agents"] if a["status"] == "idle" and not a.get("pinned")]

    def assign_models(self):
        """Each member the CEO has not placed runs on the cheapest connected model of its level."""
        moved = [self.switch(a, a["tier"]) for a in self.movable()
                 if self.cheapest(a["tier"])["id"] != a["provider"]]
        if moved:
            self.record("finance", "budget", "按价格分配模型", "、".join(moved))

    def budget_check(self):
        need, free = self.outlook(), self.free()
        if need <= free or len(self.state["inbox"]) >= MAX_INBOX:
            return
        seniors = any(a["tier"] == "senior" for a in self.movable())
        self.inbox("budget", "计划超出薪资预算",
                   f"财务估算后续薪资还需 {usd(need)}，可用 {usd(free)}。批准则追加 {usd(need - free)}。" +
                   ("不批准则资深岗位改用常规模型。" if seniors else "不批准则照常执行，不够时再请示。"),
                   None, amount=need - free, plan=True)

    def economize(self):
        moved = [self.switch(a, "standard") for a in self.movable() if a["tier"] == "senior"]
        if moved:
            self.record("finance", "budget", "资深岗位改用常规模型", "、".join(moved))

    # HR: routine hires go ahead; anything over headcount, level or budget goes to the CEO.

    def hire_concerns(self, candidate, first_task):
        r = self.state["run"]
        workers = sum(a["status"] != "removed" and not a.get("office") and a["id"] != "coo"
                      for a in self.state["agents"])
        return [reason for reason, hit in (
            ("超出编制", workers >= (r["team_size"] - 2 if r.get("team_size") else HEADCOUNT[r.get("staffing", "auto")])),
            ("申请资深模型", candidate["tier"] != "standard"),
            ("超出薪资预算", self.outlook(first_task) > self.free()),
            ("任务数已满", len(self.state["tasks"]) >= MAX_TASKS)) if hit]

    # Legal: personal data on the way in, privacy and policy on the way out.

    def screen_goal(self, goal):
        found = personal(goal)
        if found:
            self.inbox("legal", "目标里有疑似个人信息",
                       f'法务发现{"、".join(found)}。继续则原文发送给模型平台。', None,
                       blocking_task="plan")

    def legal_review(self, final, revision):
        tasks = self.state["tasks"]
        if not self.office() or not self.effort()["legal"] or not any(
                a["id"] == "legal" and a["status"] != "removed" for a in self.state["agents"]):
            return
        if any(t["review"] and t["agent"] == "legal" and t["deps"][0] == final["id"]
               and not t.get("replaced_by") for t in tasks):
            return
        if len(tasks) >= MAX_TASKS:
            final["status"] = "failed"
            self.event("review_failed", "任务数已满，无法完成法务审核", final)
            return
        self.add_task("法务审核", "legal", "审核最终稿的隐私与合规", [final["id"]], review=True, round_=revision)
