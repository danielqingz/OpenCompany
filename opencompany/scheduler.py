"""Dispatch, settlement and recovery of model calls. Mixed into runtime.Company."""
import threading
import time
import traceback
from uuid import uuid4

from . import templates
from .legacy_sample import sample_response as legacy_response
from .office import usd
from .provider import NoGeneration, cost, usage_count
from .rules import prompt
from .sample import sample_response
from .workflow import MAX_INBOX, timestamp


class Scheduler:
    # A truncated reply can be retried with a larger output budget (doubling, up to the operator's cap).
    TRUNCATION_RETRIES = 2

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
                # Keys stay in memory so a retry does not ask for all of them again.
        self.save()
        return None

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
        uncertain, reason, value, i, o, fee = False, None, None, 0, 0, 0
        truncated, reasoning = False, 0
        try:
            value, i, o, *fees = provider(tier, prompt(t, a, self.rulebook(), tier.tools), context)
            usage_count(i)
            usage_count(o)
            fee = usage_count(fees[0]) if fees else 0
            truncated = bool(getattr(provider, "truncated", False))
            counted = getattr(provider, "reasoning", 0)
            reasoning = counted if type(counted) is int and counted >= 0 else 0
        except NoGeneration as rejected:
            value, i, o, reason = None, 0, 0, rejected
        except Exception:
            uncertain = True
        with self.cv:
            try:
                if entry["status"] != "reserved":
                    self.late(t, tier, entry, i, o, fee, uncertain)
                else:
                    self.settle(t, a, tier, entry, value, i, o, fee, uncertain, reason, provider,
                                truncated, reasoning)
            except Exception as error:  # Never leave a member "working" because of a bug here.
                self.crashed(error, t, a, entry)
            self.cv.notify_all()
        return True

    def settle(self, t, a, tier, entry, value, i, o, fee, uncertain, rejected, provider,
               truncated=False, reasoning=0):
        r = self.state["run"]
        reason, note = str(rejected or ""), getattr(provider, "note", "")
        a["status"] = "idle"
        if uncertain:
            entry["status"] = "uncertain"
            t.update(status="failed", retryable=True)
            self.event("failed", "平台未确认结果，可能已计费。保留预留金额，等待你决定是否重试。", t)
        else:
            actual = cost(tier, i, o) + fee
            r["held"] -= entry["reservation"]
            r["spent"] += actual
            truncated = truncated or (value is None and tier.output is not None and o >= tier.output)
            extra = {}
            if truncated:
                extra["truncated"] = True
            if reasoning:
                extra["reasoning"] = reasoning
            entry.update(status="settled", input=i, output=o, cost=actual, **(dict(tools=fee) if fee else {}),
                         **(dict(estimated=True) if getattr(provider, "estimated", False) else {}), **extra)
            over_salary = tier.salary is not None and i + o > tier.salary
            over_output = tier.output is not None and o > tier.output
            hard = tier.salary is not None and tier.output is not None
            if not tier.tools and (over_salary or over_output or (hard and actual > entry["reservation"])):
                r.update(status="paused", halted=True, stopping=True)
                t["status"] = "failed"
                self.keys.clear()
                self.event("budget_conflict", "返回用量超出预留，已停止后续模型调用。", t)
            elif r.get("stopping"):
                t["status"] = "cancelled"
            else:
                if actual > entry["reservation"]:
                    # Tool loops and unlimited limits are hard to bound in advance. Record the overrun.
                    self.event("tool_overrun" if tier.tools else "usage_overrun",
                               f'{"工具调用" if tier.tools else "无上限额度"}使这项任务超出预留 '
                               f'{actual - entry["reservation"]} 微美元', t)
                try:
                    self.accept_atomically(t, value)
                except (ValueError, TypeError, KeyError, AttributeError) as error:
                    # Say what was wrong with the reply: the adapter's note, or what the check tripped on.
                    wrong = note or (f"缺少 {error}" if isinstance(error, KeyError) else str(error))
                    if truncated:
                        limit = f"{tier.output} tokens" if tier.output is not None else "平台上限"
                        facts = [f"模型 {tier.model}", f"实际输出 {o} tokens"]
                        if reasoning:
                            facts.append(f"其中思考 {reasoning} tokens")
                        if note:
                            facts.append(note)
                        wrong = f"输出达到上限（{limit}）被截断（{'，'.join(facts)}）"
                    if rejected and rejected.passing and self.again(t, reason):
                        pass
                    elif rejected and rejected.bad_key and r["mode"] != "sample":
                        self.ask_key(t, a, reason, getattr(provider, "key", None))
                    elif not reason and truncated and r["mode"] != "sample" and self.escalate(t, a, tier):
                        pass
                    elif not reason and not t.get("attempts") and r["mode"] != "sample":
                        # One bad reply should not stop a company. Ask once more, saying what was wrong.
                        t.update(status="queued", attempts=1, format_error=wrong)
                        self.event("retrying", f"回复不可用（{wrong}），自动再试一次", t)
                    else:
                        t.update(status="failed", retryable=True)
                        if truncated:
                            retries = t.get("trunc_retries", 0) + t.get("attempts", 0)
                            hint = (f"已自动重试 {retries} 次；可在「高级」里调高最大总 tokens 或最大输出"
                                    "（也可设为无上限），或换一个模型后重试。")
                        else:
                            hint = "已自动重试过一次，可以把任务写得更具体，或换一个模型后重试。"
                        self.event("failed", reason or f"模型返回的内容不符合要求：{wrong}。{hint}", t)
        if r.get("stopping") and not any(job["status"] == "running" for job in self.state["tasks"]):
            self.stop()
        self.save()

    def escalate(self, t, a, tier):
        """Retry a truncated reply with a larger output budget when the configured cap leaves room."""
        tried, current = t.get("trunc_retries", 0), tier.output
        cap = self.base_tier(t, a).output
        if tried >= self.TRUNCATION_RETRIES or current is None:
            return False  # Already uncapped, or the cap has no room left: retry once with a shorter hint.
        next_output = current * 2 if cap is None else min(cap, current * 2)
        if next_output <= current:
            return False
        t.update(status="queued", output_limit=next_output, trunc_retries=tried + 1,
                 format_error=f"上次输出达到上限（{current} tokens）被截断，这次输出额度已提高到 "
                              f"{next_output} tokens。请直接返回完整的 JSON 对象，减少不必要的思考。")
        self.event("retrying", f"输出达到上限（{current} tokens）被截断，已把这项任务的输出额度提高到 "
                               f"{next_output} tokens 后重试（第 {tried + 1} 次）", t)
        return True

    def ask_key(self, t, a, why, used):
        """The platform refused the key. Forget that one key and wait for another, with the task
        back in the queue so nothing has to be retried by hand."""
        r, conn = self.state["run"], self.conn(a["provider"])
        t["status"] = "queued"
        if used is not None and used != self.keys.get(conn["id"]):
            return  # A call sent before the CEO entered the new key.
        root = conn.get("shared_with") or conn["id"]
        for c in r["connections"]:
            if root in (c["id"], c.get("shared_with")):
                self.keys.pop(c["id"], None)
                c.pop("key_env", None)
        if not conn["keyless"]:
            if r["status"] == "running":
                r["status"] = "needs_key"
            self.event("key_rejected", f'{conn["name"]} 不接受这个 API Key，请重新填写后继续。{why}', t)
        else:
            t.update(status="failed", retryable=True)
            self.event("failed", why, t)

    def release(self, run_id, attempt_id):
        """The CEO checked the platform's bill: this unconfirmed request was not charged."""
        with self.cv:
            r = self.state["run"]
            if not r or r["id"] != run_id:
                raise ValueError("项目已切换，请刷新")
            entry = next((e for e in self.state["ledger"] if e.get("attempt_id") == attempt_id
                          and e["status"] == "uncertain"), None)
            if not entry:
                raise ValueError("这笔费用已处理，请刷新")
            r["held"] -= entry["reservation"]
            entry.update(status="released", cost=0)
            self.event("released", f'CEO 确认未扣费，释放预留 {usd(entry["reservation"])}', self.find(entry["task"]))
            # A request for more budget may no longer be needed. Ask again only if it still is.
            for item in self.state["inbox"]:
                if item["kind"] == "budget" and item["status"] == "pending" and item.get("blocking_task"):
                    item["status"] = "superseded"
                    if r["status"] == "waiting":
                        r["status"] = "running" if self.ready() else "needs_key"
            self.save()
            self.cv.notify_all()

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
        if uncertain or entry["status"] not in ("uncertain", "released"):
            return
        # The CEO can move on after a timeout. Never debit the currently open run
        # for an older request, even if both have tasks named "deliver" or "check".
        current = entry["run_id"] == (self.state["run"] or {}).get("id")
        state = self.state if current else self._load_run(entry["run_id"])
        if state is None:
            return
        target = next((e for e in state["ledger"] if e.get("attempt_id") == entry["attempt_id"]), None)
        if not target or target["status"] not in ("uncertain", "released"):
            return
        actual = cost(tier, i, o) + fee
        if target["status"] == "uncertain":  # A released one no longer holds anything.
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
