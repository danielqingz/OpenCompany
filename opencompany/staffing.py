"""The CEO's changes to the team, its models and its plan."""
from uuid import uuid4

from .provider import connection, env_key
from .workflow import MAX_TASKS, TERMINAL, agent, api_key, check_text, label


class Staffing:
    def connect(self, platform, key="", **custom):
        """Add another API account to the current project."""
        with self.cv:
            r = self.state["run"]
            if not r or r["status"] in TERMINAL or r.get("stopping") or r["mode"] == "sample" or self.planning():
                raise ValueError("当前项目不能添加 API")
            if len(r["connections"]) >= 8:
                raise ValueError("每个项目最多 8 个 API")
            conn = connection("c%d" % (len(r["connections"]) + 1), platform, **custom)
            if not key and not conn["keyless"] and env_key(platform):
                key, conn["key_env"] = env_key(platform), True
            self.keys[conn["id"]] = "" if conn["keyless"] and not key else api_key(key)
            r["connections"].append(conn)
            self.event("connected", "已添加 API " + conn["name"])
            if self.office() and not r.get("confirm_team"):
                self.assign_models()
            self.save()

    def request_team(self, pending=None):
        r = self.state["run"]

        def assignment(a):
            duties = [j["title"] for j in self.state["tasks"] if j["agent"] == a["id"] and j["id"] != "plan"]
            if duties:
                return "、".join(duties)
            if a.get("office") and self.effort()["legal"]:
                return "终审与隐私检查"
            return "组队与协调" if a["id"] == "coo" and not r.get("baseline") else "待命"

        roster = self.state["agents"]
        detail = "\n".join(f'{a["name"]} ({a["model"]})  {assignment(a)}' for a in roster)
        if pending is None:
            pending = self.inbox("team", f"这 {len(roster)} 人这样分工，可以吗？", detail, "plan")
        pending.update(detail=detail, estimate=self.outlook(), remaining=self.free(),
                       allocation={a["id"]: a["provider"] for a in roster})

    def assign(self, id_, member, provider):
        """Change a proposed assignment, without paying for another planning call."""
        with self.cv:
            r = self.state["run"]
            pending = next((i for i in self.state["inbox"] if i["kind"] == "team"
                            and i["id"] == id_ and i["status"] == "pending"), None)
            if not pending or r.get("stopping") or r["mode"] != "live" or r["status"] in TERMINAL or not self.planning():
                raise ValueError("分工已变更，请刷新")
            a = next((a for a in self.state["agents"] if a["id"] == member), None)
            if not a or not isinstance(provider, str) or not provider:
                raise ValueError("无效岗位或模型")
            conn = self.conn(provider)
            a.update(agent(member, a["name"], a["department"], a["tier"], conn), pinned=True)
            self.request_team(pending)
            self.event("staff_updated", f'{a["name"]} 改用 {a["model"]}')
            self.save()

    def staff(self, action, id_=None, name=None, department=None, tier=None, provider=None,
              instruction=None):
        """The CEO adds a member with a first assignment, changes a member's model or removes one."""
        with self.cv:
            r = self.state["run"]
            if not r or r["status"] in TERMINAL or r.get("stopping") or r["mode"] == "sample" or self.planning():
                raise ValueError("当前项目不能调整团队")
            agents, tasks = self.state["agents"], self.state["tasks"]
            if r.get("staffing") == "lean" and action in ("add", "update") and tier == "senior":
                raise ValueError("精简团队只使用常规模型")
            if action == "add":
                if any(t.get("final") and t["status"] not in ("queued", "waiting") for t in tasks):
                    raise ValueError("汇总已开始，不能再加成员")
                if sum(a["status"] != "removed" for a in agents) >= 100 or len(tasks) >= MAX_TASKS:
                    raise ValueError("已达到成员或任务上限")
                a = agent("a_" + uuid4().hex[:24], name, department, tier,
                          self.conn(provider) if provider else r["connections"][0])
                instruction = label(instruction, 3000)
                check_text(instruction, self.keys.values())
                a["pinned"] = True
                agents.append(a)
                self.add_task(instruction.splitlines()[0][:60], a["id"], instruction, ["plan"])
                self.event("hired", a["name"])
            else:
                a = next((x for x in agents if x["id"] == id_ and x["status"] != "removed"), None)
                if not a or a["status"] == "working":
                    raise ValueError("成员不存在或正在工作")
                if action == "update":
                    a.update(agent(a["id"], a["name"], a["department"], tier or a["tier"],
                                   self.conn(provider or a["provider"])), pinned=True)
                    self.event("staff_updated", f'{a["name"]} 改用 {a["model"]}')
                elif action == "remove" and a["id"] != "coo" and not a.get("office"):
                    others = ["coo"] + [x["id"] for x in agents if x["status"] != "removed"
                                        and not x.get("office") and x["id"] not in ("coo", a["id"])]
                    moves = [(t, self.heir(t, others)) for t in tasks if t["agent"] == a["id"]
                             and t["status"] in ("queued", "waiting", "failed")]
                    for t, heir in moves:
                        t["agent"] = heir
                    a["status"] = "removed"
                    self.event("removed", f'{a["name"]} 已离开，{len(moves)} 项未完成任务已改派')
                else:
                    raise ValueError("未知操作")
            if r["status"] == "running" and not self.ready():
                r["status"] = "needs_key"
            self.save()
            self.cv.notify_all()

    def heir(self, t, candidates):
        """Whoever takes over must not end up reviewing their own work."""
        tasks = self.state["tasks"]
        banned = ({self.find(t["deps"][0])["agent"]} if t["review"] else
                  {j["agent"] for j in tasks if j["review"] and j["deps"][0] == t["id"]})
        heir = next((c for c in candidates if c not in banned), None)
        if not heir:
            raise ValueError("没有其他成员可以接手审核")
        return heir

    def reset_team(self, plan):
        if plan.get("direct"):
            self.expand_plan(plan)
        plan.update(status="queued", title="组建公司并制定计划")
        self.state["tasks"] = [plan]
        self.state["agents"] = [a for a in self.state["agents"] if a["id"] in ("coo", "legal")]
        self.state["artifacts"] = []

    def expand_plan(self, plan):
        r = self.state["run"]
        r["effort"] = "medium"
        if r["auto_size"]:
            r["team_size"] = 5 if r["staffing"] == "lean" else 6
        plan.pop("direct")
        plan.update(status="queued", instruction="根据目标组队")
        self.event("expanded", "改用完整分工与法务终审", plan)
