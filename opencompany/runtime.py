"""Single-operator event-driven orchestration for persistent text work."""
import copy
import json
import os
import sqlite3
import threading
from contextlib import closing
from dataclasses import replace
from uuid import uuid4

from . import templates
from .accounting import delivery_costs
from .briefing import Briefing
from .continuity import handoff, revision_jobs
from .decisions import affected
from .delivery import target
from .library import Library, gather, no_secrets
from .office import BackOffice
from .provider import (Tier, connect, connection, env_key, tool_reserve, with_tools,
                       token_limits as check_token_limits, LIMITS as MODEL_LIMITS)
from .results import Results
from .rules import LIMITS, PROCEDURES, clean, defaults
from .sample import SAMPLE_GOAL
from .scheduler import Scheduler
from .staffing import Staffing
from .workflow import (EFFORT, MAX_INBOX, MAX_TASKS, TERMINAL, agent, api_key, attach_reviews, check_text,
                       label, money, reserve_for, short_copy, task, timestamp)

EMPTY = dict(run=None, agents=[], tasks=[], inbox=[], artifacts=[], events=[], ledger=[], memory=[])


def company_title(name, keys):
    if not isinstance(name, str) or len(name.strip()) > 48:
        raise ValueError("公司名称限 48 个字符")
    title = " ".join(name.split()) or "OpenCompany"
    check_text(title, keys)
    return title


class Company(Scheduler, Briefing, Results, Staffing, BackOffice, Library):
    """One company and its current project. This module holds the state, its storage and the CEO's
    commands. The mixins hold what happens between them."""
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
            c.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS companies (id TEXT PRIMARY KEY, data TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS materials (company TEXT, name TEXT, text TEXT, read INTEGER)")
            c.execute("CREATE TABLE IF NOT EXISTS intake (run TEXT, n INTEGER, text TEXT)")
            edited = dict(c.execute("SELECT name, text FROM rules"))
            limit_row = c.execute("SELECT value FROM settings WHERE name='token_limits'").fetchone()
            row = c.execute("SELECT state FROM runs ORDER BY seq DESC LIMIT 1").fetchone()
        self.state = json.loads(row[0]) if row else copy.deepcopy(EMPTY)
        # Only what the operator changed is stored. Everything else follows the shipped defaults.
        self.edited = {k: v for k, v in edited.items() if k in LIMITS}
        self.token_limits = dict(total=None, output=None)
        if limit_row:
            try:
                self.token_limits = check_token_limits(json.loads(limit_row[0]))
            except (ValueError, TypeError):
                pass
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
            # Keys that came from the environment are there again after a restart. The CEO still
            # presses resume, so nothing is spent just because the server came back.
            for c in r.get("connections", []):
                if c.get("key_env") and env_key(c["platform"]):
                    self.keys[c["id"]] = env_key(c["platform"])
            if self.keys and r["status"] == "needs_key" and self.ready():
                r["status"] = "paused"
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
                        template=r.get("template") if reuse else None, lang=r.get("lang", "zh"))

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

    def limited(self, tier):
        """Apply the operator's Advanced token limits; unlimited is stored as None."""
        total, output = self.token_limits.get("total"), self.token_limits.get("output")
        if total == "unlimited":
            tier = replace(tier, salary=None)
        elif total is not None:
            tier = replace(tier, salary=total)
        if output == "unlimited":
            tier = replace(tier, output=None)
        elif output is not None:
            tier = replace(tier, output=output)
        if tier.salary is not None and tier.output is not None and tier.output > tier.salary:
            if output is None:  # Total lowered below the shipped output default: keep room for input.
                tier = replace(tier, output=max(64, tier.salary // 2))
            else:
                tier = replace(tier, output=tier.salary)
        return tier

    def tier(self, a, name=None, tools=None):
        conn = self.conn(a["provider"])
        tier = self.limited(Tier(**conn["tiers"][name or a["tier"]]))
        # With tools switched on for the company, members on a platform that offers them get more room.
        wanted = self.state["run"].get("tools") if tools is None else tools
        return with_tools(tier, conn["api"]) if wanted else tier

    def base_tier(self, t, a, name=None):
        return self.tier(a, name, tools=bool(self.state["run"].get("tools"))
                         and t["id"] != "plan" and not t.get("intake"))

    def task_output(self, t, cap):
        """Initial output budget by task type, or the raised budget after a truncated reply.
        cap is the member's configured maximum; None means unlimited (let the platform decide)."""
        boosted = t.get("output_limit")
        if boosted is not None:
            return boosted if cap is None else min(cap, boosted)
        if t.get("direct"):
            base = 2048 if t.get("final") else 1024
            return base if cap is None else min(cap, base)
        if cap is None:
            return None
        if t.get("final"):
            return cap
        if t.get("intake"):
            return min(cap, 4000)
        return min(cap, 8000)  # planning, ordinary work and review leave room to double on truncation

    def task_tier(self, t, a, name=None):
        tier = self.base_tier(t, a, name)
        output = self.task_output(t, tier.output)
        if output == tier.output:
            return tier
        salary = tier.salary
        if salary is not None and tier.output is not None and output is not None:
            # Preserve the input room while changing the output budget.
            salary = salary - tier.output + output
        return replace(tier, output=output, salary=salary)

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

    def delete(self, run_id):
        """Erase one finished project, and the company's shared material with its last project."""
        with self.cv:
            current = self.state["run"]
            if current and current["id"] == run_id and (current["status"] not in TERMINAL or current.get("stopping")):
                raise ValueError("请先结束项目，再删除记录")
            saved = self._load_run(run_id)
            if not saved:
                raise ValueError("项目不存在或已删除")
            company = saved["run"].get("company") or run_id
            with closing(sqlite3.connect(self.db)) as c:
                c.execute("PRAGMA secure_delete=ON")  # Overwrite the pages, not only unlink them.
                with c:
                    c.execute("DELETE FROM runs WHERE id=?", (run_id,))
                    c.execute("DELETE FROM intake WHERE run=?", (run_id,))
                    if not c.execute("SELECT 1 FROM runs WHERE json_extract(state,'$.run.company')=? LIMIT 1",
                                     (company,)).fetchone():
                        c.execute("DELETE FROM companies WHERE id=?", (company,))
                        c.execute("DELETE FROM materials WHERE company=?", (company,))
                row = c.execute("SELECT state FROM runs ORDER BY seq DESC LIMIT 1").fetchone()
            if current and current["id"] == run_id:
                # The workspace falls back to the latest remaining project, as it would on restart.
                self.keys.clear()
                self.state = json.loads(row[0]) if row else copy.deepcopy(EMPTY)
                self.firm = self.load_firm()
            self.cv.notify_all()

    def rename(self, run_id, company_name):
        # Display metadata is local. Changing it never rewrites the model brief.
        with self.cv:
            run = self.state["run"]
            if not run or run["id"] != run_id:
                raise ValueError("项目已切换，请刷新")
            run["company_name"] = company_title(company_name, self.keys.values())
            self.save()

    def rulebook(self, lang=None):
        return {**defaults(lang or (self.state["run"] or {}).get("lang")), **self.edited}

    def rules_view(self, lang="zh"):
        with self.cv:
            return dict(rules=self.rulebook(lang), edited=sorted(self.edited), limits=LIMITS,
                        names={"charter": "公司章程", **{k: name for k, (name, _) in PROCEDURES.items()}},
                        token_limits=dict(self.token_limits),
                        token_defaults={k: dict(total=v[0], output=v[1]) for k, v in MODEL_LIMITS.items()})

    def rules(self, rules=None, reset=None, token_limits=None):
        """Change the charter or procedures, or put named ones back to the default.
        Applies to model calls dispatched from now on, in this project and later ones."""
        if (not isinstance(rules or {}, dict) or not isinstance(reset or [], list)
                or (token_limits is not None and not isinstance(token_limits, dict))):
            raise ValueError("请求格式无效")
        with self.cv:
            shipped = [defaults(), defaults("en")]
            edited = dict(self.edited)
            for name, text in (rules or {}).items():
                text = clean(name, text, self.keys.values())
                edited.pop(name, None)
                if text not in [version[name] for version in shipped]:
                    edited[name] = text
            for name in reset or []:
                edited.pop(name, None)
            limits = self.token_limits
            if token_limits is not None:
                if token_limits.keys() - {"total", "output"}:
                    raise ValueError("无效的额度设置")
                limits = check_token_limits({**self.token_limits,
                                             **{k: token_limits[k] for k in token_limits}})
            rules_changed, limits_changed = edited != self.edited, limits != self.token_limits
            if not (rules_changed or limits_changed):
                return
            with closing(sqlite3.connect(self.db)) as c, c:
                if rules_changed:
                    c.execute("DELETE FROM rules")
                    c.executemany("INSERT INTO rules(name, text) VALUES(?, ?)", edited.items())
                if limits_changed:
                    c.execute("INSERT INTO settings(name, value) VALUES('token_limits', ?) "
                              "ON CONFLICT(name) DO UPDATE SET value=excluded.value", (json.dumps(limits),))
            r = self.state["run"]
            if rules_changed:
                self.edited = edited
                if r and r["status"] not in TERMINAL:
                    self.event("rules_updated", "CEO 更新了公司制度")
            if limits_changed:
                self.token_limits = limits
                if r and r["status"] not in TERMINAL:
                    self.event("limits_updated", "CEO 更新了模型 token 额度")
            if (rules_changed or limits_changed) and r and r["status"] not in TERMINAL:
                self.save()

    def language(self):
        """The interface language the operator chose, or None to follow the browser."""
        with closing(sqlite3.connect(self.db)) as c:
            row = c.execute("SELECT value FROM settings WHERE name='lang'").fetchone()
        return row[0] if row else None

    def settings(self, lang):
        if lang not in ("zh", "en"):
            raise ValueError("无效设置")
        with self.cv, closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO settings(name, value) VALUES('lang', ?) "
                      "ON CONFLICT(name) DO UPDATE SET value=excluded.value", (lang,))

    def sample(self):
        conn = connection("c1", "ollama", model="sample")
        conn.update(platform="sample", name="离线示例")
        self._start(SAMPLE_GOAL, {}, 0, "sample", "auto", [conn], True, 7, True, "小满手帐")

    def start(self, goal="", key="", budget=None, staffing="auto", platform="openai", office=False,
              connections=None, team_size=None, confirm_team=None, company_name="", mission="",
              materials=None, tools=False, effort="high", delivery="auto", template=None, lang="zh", **custom):
        # The long-term goal is optional. Without a first milestone the team works on it directly.
        mission = label(mission, 4000) if mission != "" else ""
        goal, budget = label(goal or mission, 4000), money(budget)
        target(goal, delivery)
        if lang not in ("zh", "en"):
            raise ValueError("无效设置")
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
                    elif env_key(conn["platform"]):
                        secret, conn["key_env"] = env_key(conn["platform"]), True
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
                    effort=effort, delivery=delivery, template=template, lang=lang)

    def planning(self):
        run = self.state["run"]
        return run.get("confirm_team") and not run.get("team_confirmed")

    def _start(self, goal, keys, budget, mode, staffing, pool, office, team_size, confirm_team,
               company_name="OpenCompany", mission="", company=None, earlier=(), intake=None, tools=False,
               effort="high", delivery="auto", reuse=None, template=None, lang="zh"):
        conn = pool[0]
        with self.cv:
            if self.state["run"] and self.state["run"]["status"] not in TERMINAL:
                raise ValueError("请先完成当前项目")
            if not company:
                self.firm = dict(mission=mission, backlog=[])
            self.state = dict(run=dict(id=uuid4().hex, goal=goal, company_name=company_name,
                                       company=company or uuid4().hex, mission=mission, earlier=list(earlier),
                                       tools=tools, effort=effort, lang=lang,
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
