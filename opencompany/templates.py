"""Portable staffing plans. Nothing from the source run is deserialized as runtime state."""
import json
import unicodedata
from pathlib import Path

from .office import personal
from .workflow import DEPARTMENTS, agent, check_text, task

FORMAT = "opencompany/v1"
DIRECTORY = Path(__file__).parent / "web" / "templates"
DUTIES = {
    "product": "明确目标用户、核心需求和本轮取舍。",
    "engineering": "给出可行实现，指出关键限制和需要验证的行为。",
    "design": "梳理信息层次、视觉风格和交互细节。",
    "qa": "检查边界情况和遗漏，给出可复现的核对步骤。",
    "data": "区分事实与推测，核对数据来源和口径。",
    "marketing": "从受众的具体痛点出发，提出清晰的行动邀请。",
    "ops": "整理执行顺序、交接事项和依赖。",
    "hr": "检查分工、缺失能力和替代方案。",
    "finance": "核算费用，列出假设及低成本替代方案。",
    "legal": "标记隐私、授权和未经证实的承诺。",
}
DUTIES_EN = {
    "product": "Define the target user, the core need and the trade-offs of this round.",
    "engineering": "Give a workable implementation. Point out key limits and behavior that needs checking.",
    "design": "Work out the information hierarchy, visual style and interaction details.",
    "qa": "Check edge cases and omissions with steps others can repeat.",
    "data": "Separate facts from inference. Check data sources and definitions.",
    "marketing": "Start from the audience's specific problem and make a clear invitation.",
    "ops": "Organize the order of work, handoffs and dependencies.",
    "hr": "Check the division of work, missing skills and alternatives.",
    "finance": "Work out the costs, list assumptions and cheaper alternatives.",
    "legal": "Flag privacy, licensing and unproven promises.",
}
# What an exported template says when the project itself has no public wording for it.
WORDING = {
    "zh": dict(duties=DUTIES, author="整合团队意见，交付可直接使用的完整成果。",
               reviewer="逐项核对目标和验收标准，指出未解决的问题。", role="岗位 {}", web="应用工作室", document="创作工作室",
               web_criteria="能离线打开，主要交互可用。", criteria="满足目标中的格式要求，逐项核对事实和链接。"),
    "en": dict(duties=DUTIES_EN, author="Combine the team's input into finished work that can be used as it is.",
               reviewer="Check the goal and criteria item by item and point out open problems.", role="Role {}",
               web="App studio", document="Creative studio",
               web_criteria="Opens offline and the main interactions work.",
               criteria="Meets the format the goal asks for. Facts and links are checked one by one."),
}


def validate(value, keys=()):
    """One strict wire format for the gallery, downloads, file preview and launch."""
    if not isinstance(value, dict) or value.get("format") != FORMAT:
        raise ValueError("请选择 OpenCompany v1 公司模板")
    if set(value) != {"format", "title", "example", "delivery", "criteria", "roles"}:
        raise ValueError("模板字段不完整或含有额外设置")
    if value["delivery"] not in ("document", "web"):
        raise ValueError("模板交付类型应为文稿或 Web 应用")

    def public(text, limit, optional=False, single_line=False):
        if (not isinstance(text, str) or len(text) > limit or (not optional and not text.strip())
                or (single_line and len(text.splitlines()) > 1)
                or any(unicodedata.category(ch) in ("Cc", "Cf", "Cs") and ch != "\n" for ch in text)):
            raise ValueError(f"模板文字为空、含隐藏字符或超过 {limit} 字")
        check_text(text, keys)
        return text.strip()

    roles = value["roles"]
    if not isinstance(roles, list) or not 2 <= len(roles) <= 7:
        raise ValueError("模板需要 2–7 个业务岗位，负责人和法务自动加入")
    seats = []
    for role in roles:
        if (not isinstance(role, dict) or set(role) != {"name", "department", "job", "duty"}
                or role["department"] not in DEPARTMENTS or role["job"] not in ("support", "author", "reviewer")):
            raise ValueError("模板岗位或部门无效")
        seats.append(dict(name=public(role["name"], 48, single_line=True), department=role["department"],
                          job=role["job"], duty=public(role["duty"], 240)))
    if any(sum(r["job"] == job for r in seats) != 1 for job in ("author", "reviewer")):
        raise ValueError("请指定一位交付人和另一位审核人")
    return dict(format=FORMAT, title=public(value["title"], 48, single_line=True), example=public(value["example"], 600, True),
                delivery=value["delivery"], criteria=public(value["criteria"], 500), roles=seats)


def gallery(lang="zh"):
    folder = DIRECTORY / "en" if lang == "en" else DIRECTORY
    return [validate(json.loads(file.read_text(encoding="utf8"))) for file in sorted(folder.glob("*.json"))]


def share_draft(state):
    """Allowlist roles and their generic duties. Never copy task content into public fields."""
    run = state["run"]
    people = [a for a in state["agents"] if a["id"] not in ("coo", "legal") and a["status"] != "removed"]
    if run["mode"] != "live" or len(people) < 2:
        raise ValueError("团队分工确定后即可导出")
    final = next((t for t in reversed(state["tasks"]) if t.get("final") and not t.get("replaced_by")), {})
    author = next((a for a in people if a["id"] == final.get("agent")), people[0])
    others = [a for a in people if a != author]
    checks = [t for t in state["tasks"] if t["review"] and not t.get("replaced_by")]
    checks.sort(key=lambda t: t["deps"] != [final.get("id")])
    reviewer = next((a for t in checks for a in others if a["id"] == t["agent"]),
                    next((a for a in others if a["department"] == "qa"), others[-1]))
    previous = run.get("template", {})
    words = WORDING[run.get("lang", "zh")]
    roles = []
    for a in people:
        job = "author" if a == author else "reviewer" if a == reviewer else "support"
        dept = a["department"]
        fallback = words["duties"][dept]
        if job == "author":
            fallback = words["author"]
        elif job == "reviewer":
            fallback = words["reviewer"]
        name = a["name"]
        if personal(name):
            name = words["role"].format(len(roles) + 1)
        roles.append(dict(name=name, department=dept, job=job,
                          duty=a.get("template_duty", fallback)))
    web = run.get("delivery") == "web"
    return dict(format=FORMAT, title=previous.get("title", words["web" if web else "document"]),
                delivery="web" if web else "document", example=previous.get("example", ""),
                criteria=previous.get("criteria", words["web_criteria" if web else "criteria"]),
                roles=roles)


def build_team(template, pool):
    """Compile user-reviewed seats into a bounded fan-in and independent review."""
    people, jobs = [], []
    for index, role in enumerate(template["roles"]):
        seat = agent(f"role{index+1}", role["name"], role["department"], "standard", pool[index % len(pool)])
        seat["template_duty"] = role["duty"]
        people.append(seat)
        if role["job"] == "support":
            jobs.append(task(f"input{index+1}", role["name"] + "提供意见", seat["id"], "按岗位职责提供交付所需的具体材料。", ["plan"]))
        elif role["job"] == "author":
            author = seat
        else:
            reviewer = seat
    web = template["delivery"] == "web"
    final = task("deliver", "交付 Web 应用" if web else "交付文稿", author["id"],
                 "结合团队意见和当前目标交付完整成果。", [t["id"] for t in jobs] or ["plan"])
    check = task("check", "独立审核", reviewer["id"], "对照目标与验收标准逐项核对成果。", ["deliver"], review=True)
    return people, [*jobs, dict(final, paired=True, final=True, web=web), dict(check, paired=True, web_review=web)]
