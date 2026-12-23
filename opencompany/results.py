"""What happens to a reply: artifacts, reviews, rework and proposals."""
import copy
import json
import re
from uuid import uuid4

from .continuity import change_excerpts
from .decisions import communication
from .delivery import interactive, web_files
from .review import checks as text_checks, editorial_report, quality_notes, review_echo, split_first
from .sample import BUTTONS
from .workflow import (DECISIONS, MAX_TASKS, agent, attach_reviews, check_text, direct_plan, label, money,
                       parse_plan, reserve_for, timestamp)


class Results:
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
        handle = (self.accept_plan if t["id"] == "plan" else
                  self.accept_reading if t.get("intake") else self.accept_work)
        if handle(t, value) is False:
            return  # The handler decided what happens to the task next.
        t["status"] = "done"
        self.event("finished_task", t["title"], t)

    def accept_plan(self, t, value):
        if t.pop("scope_changed", False):
            self.reset_team(t)
            return False
        if "refusal" in value:
            self.artifact(t, label(value["refusal"], 2000))
            t["status"] = "failed"
            self.event("refused", "无法执行该目标", t)
            return False
        r = self.state["run"]
        pool = r["connections"]
        count = None if r.get("auto_size") else r.get("team_size")
        check_text(json.dumps(value, ensure_ascii=False), self.keys.values())
        if t.get("direct") and value.get("needs_full_plan") is True:
            self.expand_plan(t)
            return False
        if count and isinstance(value.get("agents"), list) and len(value["agents"]) != count - 2:
            t.update(status="failed", retryable=True,
                     feedback=f"上次岗位数有误。只生成 {count-2} 个业务岗位，不含负责人和法务。"
                              + t.get("feedback", "")[-800:])
            self.event("failed", f"分工人数不符。需要 {count-2} 个业务岗位，可让负责人重试。", t)
            return False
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

    def accept_reading(self, t, value):
        content = label(value["artifact"], 4000)
        self.artifact(t, content)
        if t["intake"] == "brief":
            self.inbox("brief", "这份入职简报准确吗？", content, t["id"], blocking_task="plan")

    def accept_work(self, t, value):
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
            return False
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
