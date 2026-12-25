"""What each member is told: the request context, cut to fit their input room."""
import json

from .delivery import interactive
from .provider import TOOL_OVERHEAD, TOOL_ROOM, estimate, input_room, light, shorten
from .review import feedback_items, opening_edit, split_first
from .rules import prompt
from .workflow import reserve_for


class Briefing:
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
        if r.get("lang") == "en":
            # Built-in task titles are Chinese. They must not decide the language of the work.
            data["default_language"] = "English, unless the goal asks for another language"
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
        ceiling = input_room(tier, TOOL_ROOM + TOOL_OVERHEAD if tier.tools else 0)
        if ceiling is None:  # Unlimited total tokens: nothing to trim for.
            return
        room = ceiling - weigh(prompt(t, a, self.rulebook(), tier.tools)) - 400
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
