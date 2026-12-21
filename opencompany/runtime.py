"""Single-operator event-driven orchestration for persistent text work."""
import copy
import json
import re
import os
import sqlite3
import threading
import time
import traceback
from contextlib import closing
from dataclasses import replace
from uuid import uuid4

from .provider import (Tier, connect, connection, cost, usage_count, NoGeneration,
                       with_tools, tool_reserve, estimate, light, shorten, TOOL_ROOM, TOOL_OVERHEAD)
from .workflow import (DECISIONS, EFFORT, MAX_TASKS, MAX_INBOX,
                      timestamp, label, api_key, money, agent, task, parse_plan, direct_plan, short_copy,
                      attach_reviews, reserve_for, check_text)
from .sample import SAMPLE_GOAL, BUTTONS, sample_response
from .legacy_sample import sample_response as legacy_response
from .decisions import affected, communication
from .continuity import handoff, revision_jobs, change_excerpts
from .review import (checks as text_checks, editorial_report, feedback_items, opening_edit,
                     quality_notes, review_echo, split_first)
from .office import BackOffice
from .delivery import target, interactive, web_files
from .library import Library, gather, no_secrets
from .rules import clean, defaults, prompt, LIMITS, PROCEDURES
from . import templates
from .accounting import delivery_costs

TERMINAL = ("failed", "completed", "stopped")


def company_title(name, keys):
    if not isinstance(name, str) or len(name.strip()) > 48:
        raise ValueError("公司名称限 48 个字符")
    title = " ".join(name.split()) or "OpenCompany"
    check_text(title, keys)
    return title


class Company(BackOffice, Library):
    MAX_CONCURRENT = 3
    # A member who has heard nothing from the platform for this long is reported, then released.
    SLOW, STUCK, STUCK_WITH_TOOLS = 120, 300, 900
    # Retry only known pre-generation failures. Never replay an ambiguous billable call.
    NETWORK_RETRIES, RETRY_WAIT = 2, 15

    def __init__(self, db, provider=connect, *, background=True):
        self.db = db
        self.provider = provider
        self.keys = {}  # connection id -> API key, memory only
        self.cv = threading.Condition()
        # Restrict new SQLite files, including journals, to the local operator.
        fd = os.open(db, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("CREATE TABLE IF NOT EXISTS runs (seq INTEGER PRIMARY KEY, id TEXT UNIQUE, state TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS rules (name TEXT PRIMARY KEY, text TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS companies (id TEXT PRIMARY KEY, data TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS materials (company TEXT, name TEXT, text TEXT, read INTEGER)")
            c.execute("CREATE TABLE IF NOT EXISTS intake (run TEXT, n INTEGER, text TEXT)")
            edited = dict(c.execute("SELECT name, text FROM rules"))
            row = c.execute("SELECT state FROM runs ORDER BY seq DESC LIMIT 1").fetchone()
        self.state = json.loads(row[0]) if row else dict(run=None, agents=[], tasks=[], inbox=[],
                                                       artifacts=[], events=[], ledger=[], memory=[])
        # Only what the operator changed is stored. Everything else follows the shipped defaults.
        self.edited = {k: v for k, v in edited.items() if k in LIMITS}
        r = self.state["run"]
        self.firm = self.load_firm()
        if r and "connections" not in r:  # Projects saved before multiple platforms.
            r["connections"] = [connection("c1")]
            for a in self.state["agents"]:
                a["provider"] = "c1"
        if r and r["status"] not in TERMINAL:
            if r["mode"] == "sample":
                if r["status"] != "paused":
                    r["status"] = "running"
            else:
                r["status"] = "needs_key"
            interrupted = []
            for t in self.state["tasks"]:
                if t["status"] == "running":
                    interrupted.append(t)
                    t.update(status="failed", retryable=True)
                    self.event("interrupted", f'{t["title"]} 中断，费用继续保留，不自动重跑。', t)
            for a in self.state["agents"]:
                if a["status"] != "removed":
                    a["status"] = "idle"
            for entry in self.state["ledger"]:
                if entry["status"] == "reserved":
                    entry["status"] = "uncertain"
            if (interrupted and all(t["review"] for t in interrupted)
                    and not any(t["status"] == "queued" for t in self.state["tasks"])
                    and not any(i["status"] == "pending" for i in self.state["inbox"])):
                r["status"] = "failed"  # The retry form collects any missing keys directly.
            if r.get("stopping") and not any(job["status"] == "running" for job in self.state["tasks"]):
                self.stop()
            self.save()
        if background:
            threading.Thread(target=self.worker, daemon=True).start()

    def save(self, state=None):
        state = self.state if state is None else state
        # Each transition updates all views and its audit trail in one SQLite transaction.
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("""INSERT INTO runs(id,state) VALUES(?,?) ON CONFLICT(id)
                         DO UPDATE SET state=excluded.state""",
                      (state["run"]["id"], json.dumps(state, ensure_ascii=False)))

    def event(self, kind, detail, t=None, **data):
        self.state["events"].append(dict(kind=kind, detail=detail, at=timestamp(),
                                         task=t["id"] if t else None,
                                         agent=t["agent"] if t else None, **data))

    def snapshot(self):
        with self.cv:
            s = copy.deepcopy(self.state)
            for c in (s["run"] or {}).get("connections", []):
                c["ready"] = self.has_key(c)
            # Project current dependencies rather than persisting a stale count in the inbox.
            members = {a["id"]: a for a in s["agents"]}
            for item in s["inbox"]:
                if item["status"] != "pending" or item.get("superseded"):
                    continue
                jobs = affected(item, s["tasks"])
                item["affected"] = list(dict.fromkeys(t["agent"] for t in jobs))
                gated = [t for t in s["tasks"] if t.get("gate") == item["id"] and t["status"] == "waiting"]
                if gated and s["run"]["mode"] == "live":
                    item["reserve"] = sum(self.reservation(t, members[t["agent"]]) for t in gated)
            s["firm"] = copy.deepcopy(self.firm)
            return delivery_costs(s)

    # A company outlives its milestones. Each milestone is one run: plan, work, deliver, sign-off.

    def load_firm(self):
        r = self.state["run"]
        if not r:
            return None
        with closing(sqlite3.connect(self.db)) as c:
            row = c.execute("SELECT data FROM companies WHERE id=?", (r.get("company") or r["id"],)).fetchone()
        return json.loads(row[0]) if row else dict(mission=r.get("mission", ""), backlog=[])

    def save_firm(self):
        r = self.state["run"]
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO companies(id, data) VALUES(?, ?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                      (r.get("company") or r["id"], json.dumps(self.firm, ensure_ascii=False)))

    def goals(self, mission=None, goal=None, backlog=None):
        """Change the long-term goal, the milestone in progress or the milestones still to come."""
        with self.cv:
            r = self.state["run"]
            if not r or r["mode"] == "sample":
                raise ValueError("没有可调整的目标")
            firm = dict(self.firm)
            if mission is not None:
                firm["mission"] = label(mission, 4000)
            if backlog is not None:
                if not isinstance(backlog, list) or len(backlog) > 20:
                    raise ValueError("最多保留 20 个待办里程碑")
                firm["backlog"] = [label(text, 4000) for text in backlog]
            if goal is not None:
                if r["status"] in TERMINAL or r.get("stopping"):
                    raise ValueError("当前里程碑已结束")
                goal = label(goal, 4000)
            for text in [firm["mission"], *firm["backlog"], goal or ""]:
                check_text(text, self.keys.values())
            if goal and goal != r["goal"]:
                plan = self.find("plan")
                delivery = target(goal, r.get("delivery_mode", "auto"))
                changed = delivery != r.get("delivery", "document")
                if plan and self.planning() and (plan.get("direct") or changed):
                    r["delivery"] = delivery
                    plan["web"] = delivery == "web"
                    if plan["status"] == "running":
                        plan["scope_changed"] = True
                    elif plan["status"] == "done":
                        for item in self.state["inbox"]:
                            if item["kind"] == "team" and item["status"] == "pending":
                                item["status"] = "superseded"
                        self.reset_team(plan)
                        if r["status"] == "waiting":
                            r["status"] = "running" if self.ready() else "needs_key"
                    elif plan["status"] == "queued" and plan.get("direct"):
                        self.expand_plan(plan)
                    self.screen_goal(goal)
                    self.cv.notify_all()
                r["goal"] = goal
                self.event("goal_updated", "CEO 调整了当前里程碑，之后的任务按新目标执行")
            self.firm = firm
            r["mission"] = firm["mission"]
            self.save_firm()
            self.save()

    def advance(self, goal=None, budget=None, delivery="auto", based_on=None):
        """Start the next milestone with the same company, models and settings."""
        with self.cv:
            r = self.state["run"]
            if not r or r["mode"] == "sample" or r["status"] not in TERMINAL:
                raise ValueError("当前里程碑还在进行")
            reuse = None
            if based_on is not None:
                if not goal or delivery != "auto":
                    raise ValueError("请填写修改要求，交付类型沿用上版")
                reuse = handoff(self.state, based_on)
                delivery = "web" if "files" in reuse[0] else "document"
            queued = not goal and self.firm["backlog"]
            if not goal and not queued:
                raise ValueError("请先写下一个里程碑")
            text = label(goal or self.firm["backlog"][0], 4000)
            check_text(text, self.keys.values())
            target(text, delivery)
            budget = money(budget) if budget is not None else r["budget"]
            done = next((a["text"] for a in self.state["artifacts"] if a["task"] == r.get("accepted")), None)
            earlier = (r.get("earlier") or []) + ([dict(goal=r["goal"], result=done[:600])] if done else [])
            pool = copy.deepcopy(r["connections"])
            # A company that began with a single goal adopts it as the long-term one.
            self.firm = dict(self.firm, mission=self.firm["mission"] or r["goal"],
                             backlog=self.firm["backlog"][1:] if queued else self.firm["backlog"])
            self._start(text, dict(self.keys), budget, "live", r["staffing"], pool, r.get("office", False),
                        None if r.get("auto_size") else r.get("team_size"), r.get("confirm_team"), r.get("company_name") or "OpenCompany",
                        mission=self.firm["mission"], company=r.get("company") or r["id"],
                        earlier=earlier[-3:], tools=bool(r.get("tools")),
                        effort=r.get("effort_mode", r.get("effort", "high")), delivery=delivery, reuse=reuse,
                        template=r.get("template") if reuse else None)

    def conn(self, id_):
        found = next((c for c in self.state["run"]["connections"] if c["id"] == id_), None)
        if not found:
            raise ValueError("未知的 API 连接")
        return found

    def effort(self):
        return EFFORT[self.state["run"].get("effort", "high")]

    def task_cap(self):
        """Every worker needs a task and the plan needs its final one, whatever the effort."""
        r = self.state["run"]
        return max(self.effort()["tasks"], (r["team_size"] - 1) if r.get("team_size") else 0)

    def tier(self, a, name=None, tools=None):
        conn = self.conn(a["provider"])
        tier = Tier(**conn["tiers"][name or a["tier"]])
        # With tools switched on for the company, members on a platform that offers them get more room.
        wanted = self.state["run"].get("tools") if tools is None else tools
        return with_tools(tier, conn["api"]) if wanted else tier

    def task_tier(self, t, a, name=None):
        tier = self.tier(a, name, tools=bool(self.state["run"].get("tools"))
                         and t["id"] != "plan" and not t.get("intake"))
        if not t.get("direct"):
            return tier
        # Limit output without shrinking the space for the original request or feedback.
        output = min(tier.output, 2048 if t.get("final") else 1024)
        return replace(tier, output=output, salary=tier.salary - tier.output + output)

    def reservation(self, t, a):
        tier = self.task_tier(t, a)
        return reserve_for(tier) + (tool_reserve(self.conn(a["provider"])["api"]) if tier.tools else 0)

    def has_key(self, c):
        return c["keyless"] or c["id"] in self.keys or self.state["run"]["mode"] == "sample"

    def ready(self):
        if self.planning():
            return all(self.has_key(c) for c in self.state["run"]["connections"])
        return all(self.has_key(self.conn(a["provider"]))
                   for a in self.state["agents"] if a["status"] != "removed")

    def load_keys(self, key=None, keys=None):
        if keys is not None and not isinstance(keys, dict):
            raise ValueError("请输入该平台的 API Key")
        for id_, value in {**({self.state["run"]["connections"][0]["id"]: key} if key else {}),
                           **(keys or {})}.items():
            self.keys[self.conn(id_)["id"]] = api_key(value)
        for c in self.state["run"]["connections"]:
            source = c.get("shared_with")
            if source in self.keys:
                origin = self.conn(source)
                if (origin["platform"], origin["base_url"]) == (c["platform"], c["base_url"]):
                    self.keys[c["id"]] = self.keys[source]

    def _load_run(self, run_id):
        with closing(sqlite3.connect(self.db)) as c:
            row = c.execute("SELECT state FROM runs WHERE id=?", (run_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def history(self, run_id=None):
        if run_id:
            with self.cv:
                saved = self._load_run(run_id)
                return delivery_costs(saved) if saved else None
        with self.cv, closing(sqlite3.connect(self.db)) as c:
            return [dict(id=k, goal=g, status=v, opened=d, company_name=n, company=f) for k, g, v, d, n, f in c.execute(
                """SELECT id,json_extract(state,'$.run.goal'),json_extract(state,'$.run.status'),
                   json_extract(state,'$.run.opened'),json_extract(state,'$.run.company_name'),
                   json_extract(state,'$.run.company') FROM runs ORDER BY seq DESC""")]

    def rename(self, run_id, company_name):
        # Display metadata is local. Changing it never rewrites the model brief.
        with self.cv:
            run = self.state["run"]
            if not run or run["id"] != run_id:
                raise ValueError("项目已切换，请刷新")
            run["company_name"] = company_title(company_name, self.keys.values())
            self.save()

    def rulebook(self):
        return {**defaults(), **self.edited}

    def rules_view(self):
        with self.cv:
            return dict(rules=self.rulebook(), edited=sorted(self.edited), limits=LIMITS,
                        names={"charter": "公司章程", **{k: name for k, (name, _) in PROCEDURES.items()}})

    def rules(self, rules=None, reset=None):
        """Change the charter or procedures, or put named ones back to the default.
        Applies to model calls dispatched from now on, in this project and later ones."""
        if not isinstance(rules or {}, dict) or not isinstance(reset or [], list):
            raise ValueError("请求格式无效")
        with self.cv:
            shipped = defaults()
            edited = dict(self.edited)
            for name, text in (rules or {}).items():
                text = clean(name, text, self.keys.values())
                edited.pop(name, None)
                if text != shipped[name]:
                    edited[name] = text
            for name in reset or []:
                edited.pop(name, None)
            if edited == self.edited:
                return
            with closing(sqlite3.connect(self.db)) as c, c:
                c.execute("DELETE FROM rules")
                c.executemany("INSERT INTO rules(name, text) VALUES(?, ?)", edited.items())
            self.edited = edited
            r = self.state["run"]
            if r and r["status"] not in TERMINAL:
                self.event("rules_updated", "CEO 更新了公司制度")
                self.save()

    def sample(self):
        conn = connection("c1", "ollama", model="sample")
        conn.update(platform="sample", name="离线示例")
        self._start(SAMPLE_GOAL, {}, 0, "sample", "auto", [conn], True, 7, True, "小满手帐")

    def start(self, goal="", key="", budget=None, staffing="auto", platform="openai", office=False,
              connections=None, team_size=None, confirm_team=None, company_name="", mission="",
              materials=None, tools=False, effort="high", delivery="auto", template=None, **custom):
        # The long-term goal is optional. Without a first milestone the team works on it directly.
        mission = label(mission, 4000) if mission != "" else ""
        goal, budget = label(goal or mission, 4000), money(budget)
        target(goal, delivery)
        if staffing not in ("auto", "lean"):
            raise ValueError("请选择自动或精简团队")
        if not isinstance(effort, str) or (effort != "auto" and effort not in EFFORT):
            raise ValueError("请选择工作强度")
        if (type(office) is not bool or type(tools) is not bool
                or (confirm_team is not None and type(confirm_team) is not bool)):
            raise ValueError("无效设置")
        if effort == "auto":
            office = confirm_team = True
        if team_size is not None:
            if type(team_size) is not int or not 4 <= team_size <= (5 if staffing == "lean" else 9):
                raise ValueError("请选择 4–9 人，精简模式最多 5 人")
            office = True
        confirm_team = bool(confirm_team or connections is not None or team_size is not None)
        if connections is None:
            connections = [dict(platform=platform, key=key, **custom)]
        elif key or custom or platform != "openai":
            raise ValueError("请把每个模型和密钥放在同一行")
        if not isinstance(connections, list) or not 1 <= len(connections) <= 8:
            raise ValueError("请选择 1–8 个模型")
        # Validate the whole batch before acquiring the project lock or dispatching a call.
        pool, keys = [], {}
        for pos, row in enumerate(connections, 1):
            if (not isinstance(row, dict) or "platform" not in row or
                    row.keys() - {"platform","model","key","input_price","output_price","base_url"}):
                raise ValueError(f"第 {pos} 个模型配置无效")
            opts = row.copy()
            secret = opts.pop("key", "")
            try:
                conn = connection(f"c{pos}", **opts)
                # A second model from the same platform may leave the key blank and share the first one.
                if not secret and not conn["keyless"]:
                    source = next((c["id"] for c in pool if c["platform"] == conn["platform"]
                                   and c["base_url"] == conn["base_url"] and c["id"] in keys), None)
                    if source:
                        conn["shared_with"] = source
                        secret = keys[source]
                if not conn["keyless"] or secret:
                    keys[conn["id"]] = api_key(secret)
            except ValueError as exc:
                raise ValueError(f"第 {pos} 个模型，{exc}") from exc
            pool.append(conn)
        check_text(goal + mission, keys.values())
        if template is not None:
            template = templates.validate(template, keys.values())
            size = len(template["roles"]) + 2
            if team_size not in (None, size) or (staffing == "lean" and size > 5):
                raise ValueError("团队人数与模板不符")
            if delivery not in ("auto", template["delivery"]):
                raise ValueError("交付类型与模板不符")
            delivery, team_size = template["delivery"], size
            office = confirm_team = True
        docs, skipped = gather(materials) if materials else ([], {})
        docs = no_secrets(docs, skipped, keys.values())
        for c in pool:
            for value in [c["base_url"], *(level["model"] for level in c["tiers"].values())]:
                check_text(value, keys.values())
        self._start(goal, keys, budget, "live", staffing, pool, office, team_size, confirm_team,
                    company_title(company_name, keys.values()), mission=mission, intake=(docs, skipped), tools=tools,
                    effort=effort, delivery=delivery, template=template)

    def planning(self):
        run = self.state["run"]
        return run.get("confirm_team") and not run.get("team_confirmed")

    def connect(self, platform, key="", **custom):
        """Add another API account to the current project."""
        with self.cv:
            r = self.state["run"]
            if not r or r["status"] in TERMINAL or r.get("stopping") or r["mode"] == "sample" or self.planning():
                raise ValueError("当前项目不能添加 API")
            if len(r["connections"]) >= 8:
                raise ValueError("每个项目最多 8 个 API")
            conn = connection("c%d" % (len(r["connections"]) + 1), platform, **custom)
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

    def _start(self, goal, keys, budget, mode, staffing, pool, office, team_size, confirm_team,
               company_name="OpenCompany", mission="", company=None, earlier=(), intake=None, tools=False,
               effort="high", delivery="auto", reuse=None, template=None):
        conn = pool[0]
        with self.cv:
            if self.state["run"] and self.state["run"]["status"] not in TERMINAL:
                raise ValueError("请先完成当前项目")
            if not company:
                self.firm = dict(mission=mission, backlog=[])
            self.state = dict(run=dict(id=uuid4().hex, goal=goal, company_name=company_name,
                                       company=company or uuid4().hex, mission=mission, earlier=list(earlier),
                                       tools=tools, effort=effort,
                                       budget=budget, spent=0, held=0,
                                       status="running", mode=mode, staffing=staffing, opened=timestamp(),
                                       connections=pool, office=office, team_size=team_size,
                                       confirm_team=confirm_team, team_confirmed=False),
                              agents=[agent("coo", "运营负责人", "ops", "standard", conn)],
                              tasks=[task("plan", "组建公司并制定计划", "coo", "根据目标组队", [])],
                              inbox=[], artifacts=[], events=[], ledger=[], memory=[])
            self.keys = keys
            if mode == "sample":
                self.state["run"]["sample_version"] = 2
            self.event("started", "已收到 CEO 目标")
            if office:
                self.state["agents"].append(dict(agent("legal", "法务", "legal", "standard", conn), office=True))
                self.screen_goal(goal)
            if mode != "sample":
                r = self.state["run"]
                r.update(delivery=target(goal, delivery), delivery_mode=delivery)
                if template:
                    r["template"] = template
                    if not reuse:
                        self.find("plan")["use_template"] = True
                if r["delivery"] == "web":
                    self.find("plan")["web"] = True
                    r["confirm_team"] = True
                # New material is offered now. Material added during the last milestone is offered too.
                self.take_in(*intake) if intake and intake[0] else self.offer_reading()
                self.save_firm()
                if effort == "auto":
                    r = self.state["run"]
                    direct = (not reuse and not template and r["delivery"] != "web" and team_size in (None, 4) and not tools and not self.state["inbox"]
                              and not self.firm.get("materials") and not self.firm.get("brief")
                              and short_copy(goal))
                    r.update(effort_mode="auto", auto_size=team_size is None,
                             effort="instant" if direct else "medium",
                             team_size=team_size or (4 if direct else 5 if staffing == "lean" else 6))
                    if direct:
                        self.find("plan").update(direct=True, instruction="分配起草和核对岗位")
                if reuse:
                    base, roster, writer, reviewer = reuse
                    r.update(baseline=base, confirm_team=True)
                    # Privacy and material intake checks take priority over the shortcut.
                    if not self.state["inbox"]:
                        self.state["agents"] = roster
                        plan = self.find("plan")
                        plan.update(title="沿用原团队", status="done")
                        jobs = revision_jobs(writer, reviewer, r["delivery"] == "web")
                        r["team_size"] = len(roster)
                        if (base["direct"] and short_copy(goal, edit=True) and not tools
                                and not self.firm.get("materials") and not self.firm.get("brief")):
                            r.update(effort="instant", team_size=len(roster))
                            for t in [plan, *jobs]:
                                t["direct"] = True
                        self.state["tasks"].extend(jobs)
                        self.artifact(plan, "沿用已验收版本的作者和审核人")
                        self.event("retained", "原团队接手修改，等待 CEO 确认", plan)
                        self.request_team()
                if not self.ready():
                    self.state["run"]["status"] = "needs_key"
            self.save()
            self.cv.notify_all()

    def control(self, action, key=None, keys=None, run_id=None, task_id=None, attempt_id=None):
        with self.cv:
            r = self.state["run"]
            if not r or r.get("halted") or r.get("stopping"):
                raise ValueError("没有可控制的项目")
            if run_id is not None and run_id != r["id"]:
                raise ValueError("项目已切换，请刷新")
            if action == "retry":
                if r["status"] != "failed":
                    raise ValueError("项目已恢复或重试已失效")
                retries = [t for t in self.state["tasks"] if t["status"] == "failed"]
                if task_id is not None:
                    retries = [t for t in retries if t["id"] == task_id]
                    if (not run_id or not retries or retries[0].get("attempt_id") != attempt_id
                            or retries[0].get("replaced_by")):
                        raise ValueError("这次重试已失效，请刷新")
                elif attempt_id is not None:
                    raise ValueError("请指定要恢复的任务")
                if not retries or not all(t.get("retryable") for t in retries):
                    raise ValueError("该项目不能重试")
                self.load_keys(key, keys)
                if not self.ready():
                    raise ValueError("请输入 API Key")
                for t in retries:
                    t.update(status="queued", blocked=False, retryable=False)
                    t.pop("wait_until", None)
                    self.event("retry", "CEO 授权重试「" + t["title"] + "」，保留原费用记录", t)
                # Only reopen dependants whose other blockers are cleared.
                while True:
                    blocked = [t for t in self.state["tasks"] if t.get("blocked") and all(
                        self.find(dep)["status"] not in ("failed", "cancelled") for dep in t["deps"])]
                    if not blocked:
                        break
                    for t in blocked:
                        t.update(status="queued", blocked=False)
                r["status"] = "running"
            elif r["status"] in TERMINAL:
                raise ValueError("没有可控制的项目")
            elif action == "stop":
                if any(t["status"] == "running" for t in self.state["tasks"]):
                    r.update(status="paused", stopping=True)
                    self.event("stopping", "等待在途调用结算")
                else:
                    self.stop()
            elif action == "pause":
                r["status"] = "paused"
                self.event("paused", "已暂停派新任务，在途请求仍会结算。")
            elif action == "resume":
                self.load_keys(key, keys)
                if not self.ready():
                    raise ValueError("服务已重启，请重新输入 API Key")
                r["status"] = "running"
                self.event("resumed", "已恢复派发")
            else:
                raise ValueError("未知操作")
            self.save()
            self.cv.notify_all()

    def stop(self):
        r = self.state["run"]
        r.update(status="failed" if r.get("halted") else "stopped", stopping=False)
        for t in self.state["tasks"]:
            if t["status"] in ("queued", "waiting"):
                t["status"] = "cancelled"
        for item in self.state["inbox"]:
            if item["status"] == "pending":
                item["status"] = "cancelled"
        self.keys.clear()
        if not r.get("halted"):
            self.event("stopped", "CEO 已结束项目")

    def inbox(self, kind, title, detail, source=None, **data):
        if len(self.state["inbox"]) >= MAX_INBOX:
            raise ValueError("审批数量已达上限")
        item = dict(id=uuid4().hex, kind=kind, title=title, detail=detail,
                    status="pending", source=source, **data)
        self.state["inbox"].append(item)
        self.event("approval_requested", title, source and self.find(source), approval=item["id"])
        return item

    def find(self, id_):
        return next((t for t in self.state["tasks"] if t["id"] == id_), None)

    def add_task(self, title, who, instruction, deps, **kwargs):
        if len(self.state["tasks"]) >= MAX_TASKS:
            raise ValueError("已达到项目任务上限")
        if any(a["id"] == who and a["status"] == "removed" for a in self.state["agents"]):
            who = "coo"
        t = task("t_" + uuid4().hex[:24], title, who, instruction, deps, **kwargs)
        if t["review"] and deps and (self.find(deps[0]) or {}).get("web"):
            t["web_review"] = True
        self.state["tasks"].append(t)
        self.event("task_created", title, t)
        return t

    def followup(self, title, who, instruction, source):
        t = self.add_task(title, who, instruction, [source])
        attach_reviews(t, self.state["tasks"])
        return t

    def decide(self, id_, approve, comment="", custom=False, preview=None):
        if type(approve) is not bool or type(custom) is not bool:
            raise ValueError("请选择批准或拒绝")
        with self.cv:
            r = self.state["run"]
            if not r or r["status"] in TERMINAL or r.get("stopping"):
                raise ValueError("没有待处理的项目")
            item = next((i for i in self.state["inbox"] if i["id"] == id_), None)
            if not item or item["status"] != "pending" or item.get("superseded"):
                raise ValueError("审批不存在或已处理")
            if comment != "":
                comment = label(comment, 2000 if item["kind"] == "brief" else 800)
                check_text(comment, self.keys.values())
            kind = item["kind"]
            if custom and (kind not in ("direction", "design") or not approve or not comment):
                raise ValueError("自定方案仅适用于方向或设计，请填写具体要求")
            if kind == "team":
                if approve:
                    r["team_confirmed"] = True
                    if self.office() and r["mode"] != "sample":
                        self.budget_check()
                else:
                    if r["mode"] == "sample":
                        raise ValueError("示例采用固定分工")
                    if not comment:
                        raise ValueError("请告诉负责人怎样调整分工")
                    if len(self.state["inbox"]) >= MAX_INBOX - 1:
                        raise ValueError("已达到审批上限")
                    plan = self.find("plan")
                    self.reset_team(plan)
                    plan["feedback"] = comment
                    self.event("replan", "负责人重新安排分工", plan)
            elif kind == "acceptance":
                source = self.find(item["source"])
                if approve:
                    if r.get("delivery") == "web" and (
                            not self.artifact_for(source).get("files") or preview != source["id"]):
                        raise ValueError("请先在预览中检查当前版本，再确认验收")
                    r.update(status="completed", accepted=source["id"])
                    self.artifact_for(source)["review_status"] = "accepted"
                    if not r.get("mission"):  # A company with a long-term goal keeps working after sign-off.
                        self.keys.clear()
                    self.event("completed", "CEO 已验收最终稿", source)
                else:
                    if not comment:
                        raise ValueError("请写下需要修改的内容")
                    if len(self.state["tasks"]) + 2 > MAX_TASKS or len(self.state["inbox"]) >= MAX_INBOX:
                        raise ValueError("已达到项目上限，请下载现有成果")
                    self.rework(self.find(item["check"]), comment, ceo=True)
            elif kind == "budget":
                if approve:
                    if item["amount"] + r["budget"] > 100_000_000:
                        raise ValueError("项目预算不能超过 $100")
                    r["budget"] += item["amount"]
                elif item.get("blocking_task"):
                    self.find(item["blocking_task"])["status"] = "cancelled"
                elif item.get("plan"):
                    self.economize()
            elif kind == "intake":
                if approve:
                    self.read_material()
            elif kind == "brief":
                if approve:  # The CEO may have corrected it. Their wording is what the company keeps.
                    self.firm["brief"] = comment or item["detail"]
                    self.save_firm()
                self.find("plan")["deps"] = []
            elif kind == "legal":
                if item.get("blocking_task"):
                    if not approve:
                        self.stop()
                elif approve:
                    review = self.find(item["check"])
                    review["verdict"] = "pass"
                    self.approve_artifact(self.find(item["source"]), review)
                else:
                    if len(self.state["tasks"]) + 2 > MAX_TASKS:
                        raise ValueError("已达到项目上限，请下载现有成果")
                    self.rework(self.find(item["check"]), comment or item["detail"], ceo=True)
            elif kind == "hire" and approve:
                self.hire(item)
            elif kind in ("direction", "design"):
                branches = [t for t in self.state["tasks"] if t["gate"] == id_
                            and t["status"] == "waiting"]
                if custom:
                    if not branches:
                        raise ValueError("当前决定没有可调整的后续任务")
                    item.update(custom=True, proposed=item["instruction"], instruction=comment)
                for branch in branches:
                    if custom:
                        branch.update(title="落实 CEO 方案", instruction=comment)
                    branch["status"] = "queued" if approve else "skipped"
                    if approve:
                        for t in self.state["tasks"]:
                            if (t is not branch and t["status"] == "queued" and not t["review"]
                                    and not t.get("supersedes") and item["source"] in t["deps"]):
                                t["deps"].append(branch["id"])
            item.update(status="approved" if approve else "rejected", decided=timestamp(), comment=comment)
            note = "批准：" if approve else "拒绝："
            self.event("approval_decided", note + item["title"], approval=id_)
            if r["status"] == "waiting":
                r["status"] = "running" if self.ready() else "needs_key"
            self.save()
            self.cv.notify_all()

    def hire(self, item):
        if len(self.state["agents"]) >= 100:
            raise ValueError("公司已达到 100 人上限")
        item["task"] = self.followup("新员工的首项工作", item["candidate"]["id"],
                                     item["instruction"], item["source"])["id"]
        self.state["agents"].append(item["candidate"])
        self.event("hired", item["candidate"]["name"])

    def consult(self, source, who, title, question):
        """Ask one colleague, then have the author apply the answer before handing off."""
        tasks = self.state["tasks"]
        if (who == source["agent"] or len(tasks) + 2 > MAX_TASKS
                or sum(t.get("consultation") == "reply" for t in tasks) >= 3):
            raise ValueError("协作请求已达上限或收件人无效")
        downstream = [t for t in tasks if t["status"] == "queued" and not t["review"]
                      and source["id"] in t["deps"]]
        reply = self.followup("答复 " + title[:100], who, question, source["id"])
        reply["consultation"] = "reply"
        apply = self.add_task("跟进 " + title[:100], source["agent"],
                              "结合答复更新交接要点，注明对下游工作的影响。", [source["id"], reply["id"]])
        apply["consultation"] = "apply"
        for consumer in downstream:
            consumer["deps"].append(apply["id"])
        self.event("question", question, source, to_agent=who)

    def action(self, source, proposal):
        if not isinstance(proposal, dict):
            raise ValueError("无效提议")
        kind = proposal["kind"]
        title, detail = label(proposal["title"], 120), label(proposal["detail"], 1000)
        instruction = proposal.get("instruction") or ""
        if instruction:
            instruction = label(instruction, 3000)
        if self.state["run"]["mode"] == "live":
            route = communication(source, proposal, self.state["tasks"])
            if route:
                message = detail if route == "progress" else "已安排相同工作，跳过重复请求：" + title
                self.event(route, message, source)
                return
        if kind in ("task", "consult"):
            if not any(a["id"] == proposal.get("agent") and a["status"] != "removed"
                       and not a.get("office") for a in self.state["agents"]):
                raise ValueError("未知员工")
            if self.state["run"].get("effort_mode") == "auto":
                used = any((t.get("consultation") == "reply" if kind == "consult" else t.get("followup"))
                           for t in self.state["tasks"])
                if used or not self.effort()["delegate"]:
                    self.event("scope_limit", f"本轮不再追加工作，保留现有成果：{title}", source)
                    return
            if kind == "consult":
                self.consult(source, proposal["agent"], title, detail)
            elif source.get("followup") or not self.effort()["delegate"]:
                # One step of delegation is enough, and none at the lightest effort.
                # Chains of follow-ups are how small goals grow large.
                raise ValueError("跟进任务不再派生新任务")
            else:
                self.followup(title, proposal["agent"], instruction or detail, source["id"])["followup"] = True
            return
        if kind not in DECISIONS:
            raise ValueError("无效审批类型")
        data = {}
        if kind == "hire":
            candidate = agent("a_" + uuid4().hex[:24], proposal["name"],
                              proposal["department"], proposal["tier"],
                              self.state["run"]["connections"][0])
            if self.state["run"].get("staffing") == "lean" and candidate["tier"] != "standard":
                raise ValueError("精简团队只接受常规员工")
            if self.office() and self.state["run"]["mode"] != "sample":
                self.switch(candidate, candidate["tier"])
            data = dict(candidate=candidate, instruction=instruction or detail,
                        reserve=reserve_for(self.tier(candidate)))
            if self.office() and self.state["run"]["mode"] != "sample":
                concerns = self.hire_concerns(candidate, data["reserve"])
                routine = not concerns and self.record("hr", "hire", title, detail, source["id"], **data)
                if routine:
                    return self.hire(routine)
                detail += "\n人事与财务：" + "、".join(concerns or ["审批记录已满"]) + "。"
        elif kind in ("budget", "external_spend"):
            if proposal.get("currency") != "USD":
                raise ValueError("请使用 USD")
            data = dict(amount=money(proposal["amount"]), currency="USD")
        elif kind in ("direction", "design"):
            if len(self.state["tasks"]) >= MAX_TASKS:
                raise ValueError("已达到项目任务上限")
            instruction = instruction or detail
            data = dict(instruction=instruction)
        item = self.inbox(kind, title, detail, source["id"], **data)
        if self.state["run"].get("sample_version") and kind in BUTTONS:
            item["captions"] = BUTTONS[kind]
        if kind in ("direction", "design") and instruction:
            branch = self.add_task("落实：" + title[:100], source["agent"], instruction,
                          [source["id"]], gate=item["id"])
            attach_reviews(branch, self.state["tasks"])

    def artifact_for(self, t):
        return next(a for a in self.state["artifacts"] if a["task"] == t["id"])

    def rework(self, review, feedback, ceo=False):
        original = self.find(review["deps"][0])
        if not ceo and (review["revision"] >= self.effort()["rework"]
                        or len(self.state["tasks"]) + 2 > MAX_TASKS):
            # Keep the work moving. The latest draft goes forward and the reviewer's remaining
            # objections travel with it to the CEO, who has the final say anyway.
            review.update(verdict="pass", reserved=True)
            self.event("review_reserved", f'{original["title"]}不再返工，带着审核人的保留意见继续', review)
            return False
        previous = list(self.state["tasks"])
        # A revision reads the previous draft, but no older rejected versions.
        inputs = [d for d in original["deps"] if not self.find(d).get("replaced_by")]
        revision = self.add_task("返工：" + original["title"][-100:], original["agent"],
                                 original["instruction"], inputs + [original["id"]])
        revision.update(supersedes=original["id"], feedback=feedback,
                        final=original.get("final", False))
        # A legal return also invalidates the content check. Restart with that reviewer.
        first = next((t for t in previous if t["review"] and t["agent"] != "legal"
                      and t["deps"][0] == original["id"] and not t.get("replaced_by")), review)
        check = self.add_task("复审：" + first["title"][-100:], first["agent"],
                              first["instruction"], [revision["id"]],
                              review=True, round_=0 if ceo else review["revision"]+1)
        if original.get("final") and not original.get("web"):
            # Keep the CEO's reference draft even across an intervening legal rewrite.
            if ceo:
                revision.update(ceo_source=original["id"], ceo_note=feedback)
            elif original.get("ceo_source"):
                revision.update(ceo_source=original["ceo_source"], ceo_note=original["ceo_note"])
            if revision.get("ceo_source"):
                check.update(ceo_review=True, feedback=revision["ceo_note"],
                             instruction="对照退回稿和新稿，逐条说明 CEO 意见落实情况和遗留问题。")
        if original.get("web"):
            revision["web"] = check["web_review"] = True
        if original.get("direct"):
            revision["direct"] = check["direct"] = True
        original["replaced_by"] = revision["id"]
        for other in previous:  # Every review of the old draft is void, whoever asked for the change.
            if other["review"] and other["deps"][0] == original["id"] and not other.get("replaced_by"):
                other["replaced_by"] = check["id"]
        self.artifact_for(original)["review_status"] = "superseded"
        replacements = {original["id"]: revision["id"], review["id"]: check["id"]}
        for t in previous:
            if t["status"] in ("queued", "waiting"):
                t["deps"] = [replacements.get(d, d) for d in t["deps"]]
        for item in self.state["inbox"]:
            if item["source"] == original["id"] and item["kind"] in ("publish", "external_spend"):
                item["superseded"] = True
            if item["status"] == "pending" and item["source"] == original["id"]:
                item["status"] = "superseded"
                for t in previous:
                    if t["gate"] == item["id"]:
                        t["status"] = "skipped"
        self.event("rework", f'{original["title"]}需要修改', review)
        return True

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

    def ready_to_assemble(self, final):
        if final.get("supersedes"):
            return True
        if any(i["status"] == "pending" for i in self.state["inbox"]):
            return False
        inputs = ["plan"] if final.get("direct") or final.get("paired") else []
        for t in self.state["tasks"]:
            # Short copy and edits have a preassigned checker who runs after the draft.
            if (t.get("direct") or t.get("paired")) and t["review"] and t["deps"] == [final["id"]]:
                continue
            if (t is final or t["id"] == "plan" or t.get("replaced_by") or t["status"] == "skipped"
                    or t.get("intake")):
                continue
            if t["status"] != "done":
                return False
            inputs.append(t["id"])
        final["deps"] = inputs
        return bool(inputs)

    def prepare(self):
        r = self.state["run"]
        if not r or r["status"] != "running" or not self.ready():
            return None
        if any(i["status"] == "pending" and (i["kind"] == "team" or r.get("sample_version"))
               for i in self.state["inbox"]):
            r["status"] = "waiting"
            self.save()
            return None
        tasks = self.state["tasks"]
        # Reservations and assignment happen under the same lock as settlement.
        busy = {t["agent"] for t in tasks if t["status"] == "running"}
        if len(busy) >= (1 if r["mode"] == "sample" else self.MAX_CONCURRENT):
            return None
        bad = {"failed", "cancelled"}
        while True:
            blocked = {t["id"] for t in tasks if t["status"] in bad}
            pulled = [t for t in tasks if t["status"] == "queued" and blocked.intersection(t["deps"])]
            if not pulled:
                break
            for t in pulled:
                t.update(status="cancelled", blocked=True)
                self.event("blocked", "前置工作未完成", t)
        done = {t["id"] for t in tasks if t["status"] == "done"}
        pending = {i["blocking_task"] for i in self.state["inbox"]
                   if i["status"] == "pending" and i.get("blocking_task")}
        now = time.time()
        ready = [t for t in tasks if t["status"] == "queued" and done.issuperset(t["deps"])
                 and t.get("wait_until", 0) <= now]
        gates = {i["source"] for i in self.state["inbox"]
                 if i["status"] == "pending" and i["kind"] in ("direction", "design")}
        for t in ready:
            if t["id"] == "plan" and t.get("direct") and (self.firm.get("materials") or t.get("scope_changed")):
                self.expand_plan(t)
            if t["id"] == "plan":
                t.pop("scope_changed", None)
            if t["agent"] in busy or t["id"] in pending or gates.intersection(t["deps"]):
                continue
            # Wait for the same privacy and material gates as ordinary planning.
            # Consume once. A later CEO request to replan goes to the COO.
            if t.pop("use_template", False):
                people, jobs = templates.build_team(r["template"], r["connections"])
                self.state["agents"].extend(people)
                self.state["tasks"].extend(jobs)
                t.update(status="done", title="套用公司模板")
                self.artifact(t, "使用模板 " + r["template"]["title"])
                self.event("org_created", "模板团队等待确认", t)
                self.request_team()
                r["status"] = "waiting"
                self.save()
                return None
            if t.get("final") and not self.ready_to_assemble(t):
                continue
            a = next(a for a in self.state["agents"] if a["id"] == t["agent"])
            # Planning and reading handed-over material never need the web or a sandbox.
            tier = self.task_tier(t, a)
            reserve = 0 if r["mode"] == "sample" else self.reservation(t, a)
            shortage = r["spent"] + r["held"] + reserve - r["budget"]
            if shortage > 0:
                # A concurrent reservation may be released for much less. Wait for settlement.
                if busy:
                    continue
                # One budget question at a time, including finance's question about the whole plan.
                if pending or any(i["status"] == "pending" and i["kind"] == "budget"
                                  for i in self.state["inbox"]):
                    continue
                if len(self.state["inbox"]) >= MAX_INBOX:
                    t["status"] = "failed"
                    self.event("failed", "预算不足且审批数量已达上限", t)
                    continue
                self.inbox("budget", "追加薪资预算", f'{t["title"]}开工前要预留薪资，现有预算不够。',
                           t["id"], amount=shortage, blocking_task=t["id"])
                pending.add(t["id"])
                continue
            try:
                c = self.context(t, a, tier)
            except ValueError as error:
                if not t.get("intake"):
                    raise
                t["status"] = "failed"
                self.event("failed", str(error), t)
                continue
            t["attempt_id"] = uuid4().hex
            entry = dict(task=t["id"], run_id=r["id"], attempt_id=t["attempt_id"],
                         status="reserved", input=None, output=None, cost=reserve,
                         model=tier.model, at=timestamp(), reservation=reserve,
                         started=time.time(), **(dict(with_tools=True) if tier.tools else {}))
            self.state["ledger"].append(entry)
            r["held"] += reserve
            t["status"], a["status"] = "running", "working"
            for p in t["deps"]:
                prior = self.find(p)
                if prior["agent"] != a["id"]:
                    self.event("handoff", f'{prior["title"]} → {t["title"]}', t,
                               from_agent=prior["agent"])
            self.event("review" if t["review"] else "started_task", t["title"], t)
            self.save()
            offline = sample_response if r.get("sample_version") else legacy_response
            provider = (offline if r["mode"] == "sample" else
                        self.provider(self.keys.get(a["provider"], ""), self.conn(a["provider"])))
            return t, a, tier, entry, c, provider
        if busy or any(t["status"] == "queued" and t.get("wait_until", 0) > now for t in tasks):
            return None  # Work is in flight, or a retry is waiting its turn.
        if any(i["status"] == "pending" for i in self.state["inbox"]):
            r["status"] = "waiting"
        else:
            checks = [t for t in tasks if t["review"] and not t.get("replaced_by")
                      and self.find(t["deps"][0]).get("final")]
            if (checks and all(t.get("verdict") in ("pass", "needs_ceo") for t in checks)
                    and all(t["status"] in ("done", "skipped") for t in tasks)
                    and len(self.state["inbox"]) < MAX_INBOX):
                # A CEO revision request goes back through the reviewer, then legal again.
                check = next((t for t in checks if t["agent"] != "legal"), checks[0])
                legal = next((self.artifact_for(t)["text"] for t in checks
                              if t["agent"] == "legal" and t is not check), None)
                final = self.find(check["deps"][0])
                if any(t["verdict"] == "needs_ceo" for t in checks):
                    self.artifact_for(final)["review_status"] = "needs_ceo"
                concerns = "\n\n".join(f'{t["title"]}：{self.artifact_for(t)["text"][:600]}' for t in tasks
                                       if t.get("reserved") and not t.get("replaced_by"))
                self.inbox("acceptance", "验收应用" if final.get("web") else "验收最终稿", self.artifact_for(check)["text"],
                           final["id"], check=check["id"], **(dict(legal=legal) if legal else {}),
                           **(dict(concerns=concerns) if concerns else {}))
                r["status"] = "waiting"
            else:
                r["status"] = "failed"
                # Say why, not only that it stopped: the latest failure is what the CEO has to fix.
                cause = next((e for e in reversed(self.state["events"]) if e.get("task") and e["kind"] in
                              ("failed", "review_failed", "refused", "interrupted")), None)
                self.event("failed", f'「{self.find(cause["task"])["title"]}」未完成。{cause["detail"]}'
                           if cause else "项目未通过验收，请检查任务与费用记录")
                self.keys.clear()
        self.save()
        return None

    def context(self, t, a, tier=None):
        r = self.state["run"]
        related = [f'{x["title"]} v{x.get("version", 1)}: {x["text"]}'
                   for x in self.state["artifacts"] if x["task"] in t["deps"] and x["task"] != "plan"]
        memory = [m["text"][:180] for m in self.state["memory"]
                  if not self.find(m["task"]).get("replaced_by")][-5:]
        decisions = [dict(kind=i["kind"], title=i["title"], status=i["status"], comment=i.get("comment", ""),
                          by=i.get("by", "ceo"),
                          choice=i.get("instruction", "") if i["status"] == "approved" else "")
                     for i in self.state["inbox"] if i["status"] in ("approved", "rejected") and not i.get("superseded")]
        data = dict(goal=self.state["run"]["goal"], task=t["title"], instruction=t["instruction"],
                    staffing=r.get("staffing", "auto"), budget_usd=r["budget"]/1_000_000,
                    available_usd=(r["budget"]-r["spent"]-r["held"])/1_000_000,
                    task_limits_usd={k: reserve_for(self.task_tier(t, a, k))/1_000_000 for k in ("standard", "senior")},
                    criteria=self.find("deliver")["instruction"] if self.find("deliver") else "",
                    task_id=t["id"], final=t.get("final", False), feedback=t.get("feedback", ""),
                    role=a["name"], department=a["department"], review=t["review"],
                    dependencies=related, memory=memory, prior_decisions=decisions,
                    teammates=[dict(id=x["id"], name=x["name"], department=x["department"])
                               for x in self.state["agents"]
                               if x["status"] != "removed" and not x.get("office")][:15])
        if r.get("template") and not t.get("intake"):
            template = r["template"]
            t["template_job"] = True
            data["template_criteria"] = template["criteria"]
            if t["id"] == "plan":
                data["suggested_team"] = template["roles"]
            elif a.get("template_duty"):
                data["role_brief"] = a["template_duty"]
        if t["review"] and a["id"] != "legal":
            draft = self.find(t["deps"][0])
            doc = self.artifact_for(draft)
            if doc.get("checks"):
                data["constraint_checks"] = doc["checks"]
            if doc.get("quality_notes"):
                data["quality_notes"] = doc["quality_notes"]
            if t.get("ceo_review"):
                old = self.artifact_for(self.find(draft["ceo_source"]))
                data["revision_review"] = dict(before=old["text"], after=doc["text"],
                                               requests=feedback_items(t["feedback"]))
                data["dependencies"] = []  # Send the new draft only once.
        if r.get("delivery") == "web":
            data["delivery"] = "offline_web_app"
            data["interactive"] = interactive(r["goal"]) or r.get("baseline", {}).get("interactive", False)
            # Keep the exact previous sources separate from prose handoffs, which fit() may trim.
            for doc in reversed(self.state["artifacts"]):
                if doc["task"] in t["deps"] and doc.get("files"):
                    data["source_files"] = doc["files"]
                    break
        base = r.get("baseline")
        if base and not t.get("intake"):
            data["previous_release"] = dict(goal=base["goal"], version=base["version"],
                                            product_decisions=base["choices"])
            if t["review"] and t["agent"] != "legal" and self.find(t["deps"][0]).get("final"):
                source = self.artifact_for(self.find(t["deps"][0]))
                if source.get("excerpts"):
                    data["change_excerpts"] = source["excerpts"]
            if t.get("final") and not t.get("supersedes"):
                if "files" in base:
                    data["source_files"] = base["files"]
                else:
                    data["accepted_text"] = base["text"]
        if t.get("final") and not t.get("web"):
            # Use only the current CEO instruction. A later legal rewrite has a different scope.
            t.pop("opening_edit", None)
            note, prior = r["goal"], data.get("accepted_text")
            if t.get("ceo_source") and t["ceo_source"] == t.get("supersedes"):
                note = t["ceo_note"]
                prior = self.artifact_for(self.find(t["ceo_source"]))["text"]
            if prior and opening_edit(note, prior):
                t["opening_edit"] = True
                data["edit_target"] = split_first(prior)[0]
                data["instruction"] = "只提交替换后的第一句，系统将保留首句之后的原文。"
        if r.get("mission"):
            if r["mission"] != r["goal"]:
                data["mission"] = r["mission"]
            data.update( earlier_milestones=r.get("earlier", []),
                        later_milestones=self.firm["backlog"][:5])
        if t.get("intake"):
            data["material"] = self.material_for(t) if t["intake"] != "brief" else ""
        if self.firm.get("brief"):
            data["company_brief"] = self.firm["brief"]
        if t["id"] == "plan" and len(r["connections"]) > 1:
            data["models"] = [dict(id=c["id"], name=c["name"] + " " + c["tiers"]["senior"]["model"],
                                   input_usd_per_million=c["tiers"]["senior"]["input_rate"] / 100,
                                   output_usd_per_million=c["tiers"]["senior"]["output_rate"] / 100)
                              for c in r["connections"] if self.has_key(c)]
        if t["id"] == "plan":
            data["max_tasks"] = 2 if t.get("direct") else self.task_cap()
        if t["id"] == "plan" and r.get("team_size"):
            if r.get("auto_size") and not t.get("direct"):
                data["max_workers"] = 3 if r["staffing"] == "lean" else 4
            else:
                data.update(team_size=r["team_size"], worker_count=r["team_size"] - 2)
        if t.get("consultation"):
            data["consultation"] = t["consultation"]
        if t["review"] or (t.get("direct") and t["id"] != "plan"):
            # These roles cannot delegate. Budget and roster fields invite unrelated advice.
            for field in ("teammates", "staffing", "task_limits_usd", "available_usd", "budget_usd"):
                data.pop(field, None)
            if base and data.get("earlier_milestones"):
                # The most recent signed-off version is already supplied separately.
                data["earlier_milestones"] = data["earlier_milestones"][:-1]
        if t.get("format_error"):
            data["format_error"] = t["format_error"]
        if tier and r["mode"] != "sample":
            self.fit(data, t, a, tier)
        return json.dumps(data, ensure_ascii=False)

    def fit(self, data, t, a, tier):
        """Make the request fit this member's input room instead of failing the task: drop background
        first, then shorten the work handed over, keeping its opening and end."""
        weigh = estimate if self.conn(a["provider"])["api"] == "chat" else light
        room = (tier.salary - tier.output - (TOOL_ROOM + TOOL_OVERHEAD if tier.tools else 0)
                - weigh(prompt(t, a, self.rulebook(), tier.tools)) - 400)
        size = lambda: weigh(json.dumps(data, ensure_ascii=False))
        if size() <= room:
            return
        for background in ("earlier_milestones", "memory"):
            if data.get(background) and size() > room:
                data[background] = []
        pair = data.get("revision_review")
        handed = [pair["before"], pair["after"]] if pair else data.get("dependencies") or []
        weight = sum(weigh(d) for d in handed)
        if handed and size() > room and weight:
            share = max(0.1, (weight - (size() - room)) / weight) * 0.95
            shorter = [shorten(d, int(len(d) * share)) for d in handed]
            if pair:
                pair["before"], pair["after"] = shorter
                t["partial_review"] = True
            else:
                data["dependencies"] = shorter
            data["shortened"] = ("Earlier work was shortened to fit. Work from what is shown and say "
                                 "so if something essential seems to be missing.")
            self.event("shortened", f'前序成果较长，交给{a["name"]}时已截短', t)


    def tick(self):
        with self.cv:
            work = self.prepare()
        if not work:
            return False
        return self.execute(work)

    def execute(self, work):
        t, a, tier, entry, context, provider = work
        with self.cv:
            # A dispatch may be handed to a worker only once, even after a timeout.
            if (entry.get("dispatched") or entry["status"] != "reserved"
                    or self.find(t["id"]) is not t or not any(e is entry for e in self.state["ledger"])
                    or entry["run_id"] != self.state["run"]["id"]
                    or entry["attempt_id"] != t.get("attempt_id") or t["status"] != "running"):
                return False
            entry["dispatched"] = True
        uncertain, reason, value, i, o, fee = False, "", None, 0, 0, 0
        try:
            value, i, o, *fees = provider(tier, prompt(t, a, self.rulebook(), tier.tools), context)
            usage_count(i)
            usage_count(o)
            fee = usage_count(fees[0]) if fees else 0
        except NoGeneration as rejected:
            value, i, o, reason = None, 0, 0, str(rejected)
        except Exception:
            uncertain = True
        with self.cv:
            try:
                if entry["status"] != "reserved":
                    self.late(t, tier, entry, i, o, fee, uncertain)
                else:
                    self.settle(t, a, tier, entry, value, i, o, fee, uncertain, reason,
                                getattr(provider, "note", ""))
            except Exception as error:  # Never leave a member "working" because of a bug here.
                self.crashed(error, t, a, entry)
            self.cv.notify_all()
        return True

    def settle(self, t, a, tier, entry, value, i, o, fee, uncertain, reason, note=""):
        r = self.state["run"]
        a["status"] = "idle"
        if uncertain:
            entry["status"] = "uncertain"
            t.update(status="failed", retryable=True)
            self.event("failed", "平台未确认结果，可能已计费。保留预留金额，等待你决定是否重试。", t)
        else:
            actual = cost(tier, i, o) + fee
            r["held"] -= entry["reservation"]
            r["spent"] += actual
            entry.update(status="settled", input=i, output=o, cost=actual, **(dict(tools=fee) if fee else {}))
            if tier.tools and actual > entry["reservation"]:
                # Tool loops are hard to bound in advance. Record the overrun and let the budget rules decide.
                self.event("tool_overrun", f'工具调用使这项任务超出预留 {actual - entry["reservation"]} 微美元', t)
            if not tier.tools and (i + o > tier.salary or o > tier.output or actual > entry["reservation"]):
                r.update(status="paused", halted=True, stopping=True)
                t["status"] = "failed"
                self.keys.clear()
                self.event("budget_conflict", "返回用量超出预留，已停止后续模型调用。", t)
            elif r.get("stopping"):
                t["status"] = "cancelled"
            else:
                try:
                    self.accept_atomically(t, value)
                except (ValueError, TypeError, KeyError, AttributeError) as error:
                    # Say what was wrong with the reply: the adapter's note, or what the check tripped on.
                    wrong = note or (f"缺少 {error}" if isinstance(error, KeyError) else str(error))
                    if value is None and o >= tier.output:
                        wrong = f"输出达到上限（{tier.output} tokens）被截断"
                    passing = reason and ("（429）" in reason or reason.startswith("无法连接模型平台"))
                    if passing and self.again(t, reason):
                        pass
                    elif not reason and not t.get("attempts") and r["mode"] != "sample":
                        # One bad reply should not stop a company. Ask once more, saying what was wrong.
                        t.update(status="queued", attempts=1, format_error=wrong)
                        self.event("retrying", f"回复不可用（{wrong}），自动再试一次", t)
                    else:
                        t.update(status="failed", retryable=True)
                        self.event("failed", reason or f"模型返回的内容不符合要求：{wrong}。已自动重试过一次，"
                                                       "可以把任务写得更具体，或换一个模型后重试。", t)
        if r.get("stopping") and not any(job["status"] == "running" for job in self.state["tasks"]):
            self.stop()
        self.save()

    def again(self, t, why):
        """Queue the task for another try after a short wait. False once its tries are used up."""
        r, tried = self.state["run"], t.get("network", 0)
        if r["mode"] == "sample" or r.get("stopping") or tried >= self.NETWORK_RETRIES:
            return False
        wait = self.RETRY_WAIT * (tried + 1)
        t.update(status="queued", network=tried + 1, wait_until=time.time() + wait)
        self.event("retrying", f"{why}。{wait} 秒后自动再试（第 {tried + 1} 次）", t)
        return True

    def late(self, t, tier, entry, i, o, fee, uncertain):
        """The watchdog already released this member. The answer is dropped, the cost is not."""
        if uncertain or entry["status"] != "uncertain":
            return
        # The CEO can move on after a timeout. Never debit the currently open run
        # for an older request, even if both have tasks named "deliver" or "check".
        current = entry["run_id"] == self.state["run"]["id"]
        state = self.state if current else self._load_run(entry["run_id"])
        if state is None:
            return
        target = next((e for e in state["ledger"] if e.get("attempt_id") == entry["attempt_id"]), None)
        if not target or target["status"] != "uncertain":
            return
        actual = cost(tier, i, o) + fee
        state["run"]["held"] -= target["reservation"]
        state["run"]["spent"] += actual
        target.update(status="settled", input=i, output=o, cost=actual, **(dict(tools=fee) if fee else {}))
        state["events"].append(dict(kind="late_result", task=t["id"], agent=t["agent"], at=timestamp(),
                                    detail="已结算超时请求的实际费用，未采用迟到结果。"))
        self.save(state)

    def crashed(self, error, t=None, a=None, entry=None):
        """An unexpected error inside the scheduler. Say so, free the desk and keep the company alive."""
        traceback.print_exc()
        detail = f"内部错误（{type(error).__name__}: {str(error)[:120]}）"
        try:
            if a and a["status"] == "working":
                a["status"] = "idle"
            if entry and entry["status"] == "reserved":
                entry["status"] = "uncertain"
            if t and t["status"] == "running":
                t.update(status="failed", retryable=True)
            self.event("failed", detail + "，这项任务可以重试。" if t else detail + "，项目已暂停。", t)
            if not t and self.state["run"]["status"] == "running":
                self.state["run"]["status"] = "paused"
            self.save()
        except Exception:
            traceback.print_exc()

    def watch(self, now=None):
        """Report calls that are taking long, and release members whose call never came back."""
        r = self.state["run"]
        if not r or r["mode"] == "sample":
            return
        now, changed = now or time.time(), False
        people = {a["id"]: a for a in self.state["agents"]}
        for entry in self.state["ledger"]:
            if entry["status"] != "reserved":
                continue
            t, waited = self.find(entry["task"]), now - entry.get("started", now)
            limit = self.STUCK_WITH_TOOLS if entry.get("with_tools") else self.STUCK
            if waited > limit:
                entry["status"] = "uncertain"
                t.update(status="failed", retryable=True)
                people[t["agent"]]["status"] = "idle"
                self.event("failed", f"等了 {int(waited // 60)} 分钟，模型平台没有回应。已停止等待，可以重试。"
                                     "这次请求可能仍会计费，预留金额先保留。", t)
                changed = True
            elif waited > self.SLOW and not entry.get("slow"):
                entry["slow"] = True
                self.event("slow", f'{people[t["agent"]]["name"]}已等待模型平台 {int(waited // 60)} 分钟，'
                                   f"最多再等 {int((limit - waited) // 60) + 1} 分钟", t)
                changed = True
        if changed:
            if r.get("stopping") and not any(job["status"] == "running" for job in self.state["tasks"]):
                self.stop()
            self.save()
            self.cv.notify_all()

    def accept_atomically(self, t, value):
        """Undo partial scheduling changes on error, keeping the already settled charge.

        Other threads still hold their original task and agent dictionaries, so restore
        these objects in place. The scheduler lock excludes concurrent settlements.
        """
        run = self.state["run"]
        previous = copy.deepcopy(run)
        rows = {key: list(self.state[key]) for key in ("tasks", "agents", "inbox", "artifacts")}
        backup = copy.deepcopy(rows)
        events, notes = len(self.state["events"]), len(self.state["memory"])
        try:
            self.accept(t, value)
        except Exception:
            run.clear()
            run.update(previous)
            for key, refs in rows.items():
                self.state[key] = refs
                for ref, saved in zip(refs, backup[key]):
                    ref.clear()
                    ref.update(saved)
            del self.state["events"][events:]
            del self.state["memory"][notes:]
            raise

    def accept(self, t, value):
        if not isinstance(value, dict):
            raise ValueError("无有效结果")
        if t["id"] == "plan":
            if t.pop("scope_changed", False):
                self.reset_team(t)
                return
            if "refusal" in value:
                self.artifact(t, label(value["refusal"], 2000))
                t["status"] = "failed"
                self.event("refused", "无法执行该目标", t)
                return
            r = self.state["run"]
            pool = r["connections"]
            count = None if r.get("auto_size") else r.get("team_size")
            check_text(json.dumps(value, ensure_ascii=False), self.keys.values())
            if t.get("direct") and value.get("needs_full_plan") is True:
                self.expand_plan(t)
                return
            if count and isinstance(value.get("agents"), list) and len(value["agents"]) != count - 2:
                t.update(status="failed", retryable=True,
                         feedback=f"上次岗位数有误。只生成 {count-2} 个业务岗位，不含负责人和法务。"
                                  + t.get("feedback", "")[-800:])
                self.event("failed", f"分工人数不符。需要 {count-2} 个业务岗位，可让负责人重试。", t)
                return
            if t.get("direct"):
                people, jobs = direct_plan(value, self.cheapest("standard"))
            else:
                people, jobs = parse_plan(value, r.get("staffing", "auto"), pool[0],
                                          count - 2 if count else None, pool, self.task_cap())
            if r.get("auto_size"):
                if len(people) > 4:
                    raise ValueError("自动组队最多 4 个业务岗位，请合并相近职责")
                r["team_size"] = len(people) + 2
            if t.get("web"):
                final = jobs[-1]
                final.update(web=True, title="交付可运行的 Web 应用",
                             instruction="按当前目标与 CEO 决定实现完整离线 Web 应用，交付可运行源码。")
            chosen = [member for member in people if member.pop("chosen")]
            for member in chosen:  # The planner matched this model to the work. Finance leaves it alone.
                member["pinned"] = True
            if self.planning():
                # Anyone the planner did not place is spread across the selected pool, legal included.
                rest = [m for m in people if m not in chosen] + [a for a in self.state["agents"] if a.get("office")]
                for n, member in enumerate(rest, 1):
                    member.update(agent(member["id"], member["name"], member["department"],
                                        member["tier"], pool[n % len(pool)]))
            self.state["agents"].extend(people)
            self.state["tasks"].extend(jobs)
            self.artifact(t, "\n".join(j["title"] for j in jobs))
            roster = self.state["agents"]
            self.event("org_created", f"创建 {len(roster)} 人团队")
            if self.planning():
                self.request_team()
            elif self.office():
                self.assign_models()
                self.budget_check()
        elif t.get("intake"):
            content = label(value["artifact"], 4000)
            self.artifact(t, content)
            if t["intake"] == "brief":
                self.inbox("brief", "这份入职简报准确吗？", content, t["id"], blocking_task="plan")
        else:
            files = None
            patch_applied = False
            if t.get("web") and t.get("final"):
                run = self.state["run"]
                needs_script = interactive(run["goal"]) or run.get("baseline", {}).get("interactive", False)
                files = web_files(value, self.keys.values(), needs_script)
                content = "离线 Web 应用" if "files" not in value else label(value.get("artifact") or "离线 Web 应用", 600)
            elif t.get("opening_edit") and "replacement" in value and not value.get("artifact"):
                # This is a scoped patch, not a repair of an incorrect full draft.
                opening = label(value["replacement"], 18000)
                prior = (self.artifact_for(self.find(t["ceo_source"])) if t.get("ceo_source")
                         else self.state["run"]["baseline"])
                tail = split_first(prior["text"])[1]
                patch_applied = not split_first(opening)[1]
                content = label(opening + tail, 18000) if patch_applied else opening
            elif (t.get("ceo_review") or
                  (t["review"] and value.get("verdict") == "pass" and self.find(t["deps"][0]).get("final")
                   and (value.get("artifact") is None or
                        isinstance(value["artifact"], str) and not value["artifact"].strip()))):
                # Incomplete findings are a review limitation, not a reason for another paid call.
                content = value["artifact"].strip() if isinstance(value.get("artifact"), str) else ""
            else:
                content = label(value["artifact"], 18000)
            base = self.state["run"].get("baseline") if t.get("final") else None
            if base:
                check_text(content, self.keys.values())
            changes = change_excerpts(base, dict(text=content, files=files)) if base else None
            if base and not changes:
                raise ValueError("交付与上一版完全相同，请落实修改并返回完整成果")
            verdict = value.get("verdict")
            unsure = False
            if t["review"] and verdict not in ("pass", "rework", *(["escalate"] * (t["agent"] == "legal"))):
                # A reviewer who wrote its opinion without the agreed field still reviewed. Read the
                # conclusion from the text. Failing that, let the work through with the opinion attached.
                said = re.search(r'verdict\W{0,6}(pass|rework)|结论\W{0,4}(通过|退回|返工)', content, re.I)
                verdict = {"通过": "pass", "退回": "rework", "返工": "rework"}.get(
                    said[2], (said[1] or "").lower()) if said else "pass"
                unsure = not said
            if t["review"]:
                draft = self.find(t["deps"][0])
                doc = self.artifact_for(draft)
                if draft.get("final") and verdict == "pass":
                    sources = [doc["text"], self.state["run"].get("baseline", {}).get("text", "")]
                    if draft.get("supersedes"):
                        sources.append(self.artifact_for(self.find(draft["supersedes"]))["text"])
                    if not content and not t.get("ceo_review"):
                        content = "审核人未说明通过依据。"
                        verdict, unsure = "needs_ceo", False
                    elif review_echo(content, sources):
                        content = "审核人仅复述了文稿，未给出独立判断。"
                        verdict, unsure = "needs_ceo", False
                if t["agent"] != "legal" and (t.get("ceo_review") or doc.get("checks") or doc.get("quality_notes")):
                    old = self.artifact_for(self.find(draft["ceo_source"])) if t.get("ceo_review") else None
                    content, pending = editorial_report(doc, old, t, value.get("findings"), content, verdict)
                    if pending or unsure:
                        verdict, unsure = "needs_ceo", False
            if t.get("final") and not t.get("direct") and not t.get("paired") and not t.get("supersedes") and len(self.state["tasks"]) >= MAX_TASKS:
                t["status"] = "failed"
                self.event("review_failed", "任务上限不足以安排最终审核", t)
                return
            self.artifact(t, content)
            if t.get("final") and not files:
                doc = self.artifact_for(t)
                if patch_applied:
                    self.event("opening_edit", "作者只提交了首句替换，后文沿用验收稿", t)
                previous = base["text"] if base else None
                run = self.state["run"]
                requirements = text_checks(run["goal"], doc["text"], previous)
                if run.get("template"):
                    for check in text_checks(run["template"]["criteria"], doc["text"], previous):
                        if check not in requirements:
                            requirements.append(check)
                if t.get("ceo_source"):
                    old = self.artifact_for(self.find(t["ceo_source"]))
                    requirements += text_checks(t["ceo_note"], doc["text"], old["text"])
                if requirements:
                    doc["checks"] = requirements
                brief = "\n".join((run["goal"], t.get("ceo_note", ""), previous or "",
                                   (run.get("template") or {}).get("criteria", ""), run.get("mission") or ""))
                notes = quality_notes(doc["text"], brief, self_contained=bool(
                    (t.get("direct") or t.get("template_job")) and not run.get("tools")
                    and not self.firm.get("brief") and not self.firm.get("materials")))
                if notes:
                    doc["quality_notes"] = notes
            if files:
                self.state["artifacts"][-1].update(files=files, interactive=needs_script)
            if base:
                doc = self.state["artifacts"][-1]
                if not t.get("supersedes"):
                    doc["version"] = base["version"] + 1
                doc.update(changes=list(changes), excerpts=changes)
            if t.get("consultation"):
                previous = self.find(t["deps"][-1])
                self.event(t["consultation"], self.artifact_for(t)["text"][:400], t,
                           to_agent=previous["agent"] if t["consultation"] == "reply" else None)
            if value.get("memory") and value["memory"] != value.get("artifact"):
                try:
                    note = label(value["memory"], 800)
                    check_text(note, self.keys.values())
                    self.state["memory"].append(dict(task=t["id"], text=note))
                    if not t.get("consultation"):
                        self.event("report", note, t)
                except ValueError:
                    self.event("note_ignored", "忽略无效项目笔记", t)
            if t["review"]:
                t["verdict"] = verdict
                if unsure:
                    t["reserved"] = True
                    self.event("review_reserved", "审核人没有给出明确结论，意见随稿交给 CEO", t)
                original = self.find(t["deps"][0])
                if verdict == "rework" and self.rework(t, content):
                    pass
                elif verdict == "escalate":
                    self.inbox("legal", "法务提请 CEO 决定", content, original["id"], check=t["id"])
                elif original.get("final") and self.office() and t["agent"] != "legal":
                    self.legal_review(original, t["revision"])
                else:
                    self.approve_artifact(original, t)
            elif t.get("final"):
                # rework() has already paired a revised draft with its new check.
                if not t.get("supersedes") and not t.get("direct") and not t.get("paired"):
                    reviewer = next((x["agent"] for x in self.state["tasks"]
                                     if x["review"] and x["agent"] != t["agent"]), "coo")
                    self.add_task("核对最终稿", reviewer,
                                  "逐项核对原始目标、CEO 决定和交付标准。缺项、矛盾或虚构执行结果须退回。",
                                  [t["id"]], review=True)
                if isinstance(value.get("action"), dict) and value["action"].get("kind") in ("publish", "external_spend"):
                    t["proposal"] = value["action"]
            elif value.get("action") and not t.get("consultation"):
                proposal = value["action"]
                # A proposal linked to a reviewed draft is only shown after it passes.
                if (isinstance(proposal, dict) and proposal.get("kind") in ("publish", "external_spend")
                        and any(j["review"] and j["deps"][0] == t["id"] for j in self.state["tasks"])):
                    t["proposal"] = proposal
                else:
                    self.propose(t, proposal)
        t["status"] = "done"
        self.event("finished_task", t["title"], t)

    def approve_artifact(self, original, review):
        """Only the last review releases a proposal, including after CEO risk acceptance."""
        pending = any(t.get("verdict") == "needs_ceo" and t["deps"] == [original["id"]]
                      and not t.get("replaced_by") for t in self.state["tasks"])
        self.artifact_for(original).update(review_status="needs_ceo" if pending else "approved",
                                           approved_by=review["agent"])
        proposal = original.get("proposal")
        if proposal and not any(i["source"] == original["id"] and i["kind"] == proposal.get("kind")
                                for i in self.state["inbox"]):
            self.propose(original, proposal)

    def propose(self, t, proposal):
        try:
            check_text(json.dumps(proposal, ensure_ascii=False), self.keys.values())
            self.action(t, proposal)
        except (ValueError, TypeError, KeyError):
            self.event("proposal_ignored", "忽略无效任务或审批提议，保留产物。", t)

    def artifact(self, t, content):
        for key in self.keys.values():
            if key:
                content = content.replace(key, "[已删除密钥]")
        prior = self.artifact_for(self.find(t["supersedes"])) if t.get("supersedes") else {}
        self.state["artifacts"].append(dict(task=t["id"], title=t["title"], text=content,
                                            artifact_id=prior.get("artifact_id", t["id"]),
                                            version=prior.get("version", 0)+1, author=t["agent"],
                                            supersedes=t.get("supersedes"), final=t.get("final", False),
                                            review_status="draft",
                                            created=timestamp()))

    def worker(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.state["run"] and
                                 self.state["run"]["status"] == "running" and self.ready())
                try:
                    self.watch()
                    work = self.prepare()
                except Exception as error:
                    self.crashed(error)
                    work = None
                if not work:
                    # No eligible desk. Wait for a decision or a completed call, and look in on
                    # calls in flight every few seconds.
                    if self.state["run"]["status"] == "running":
                        self.cv.wait(5)
                    continue
            threading.Thread(target=self.execute, args=(work,), daemon=True).start()
