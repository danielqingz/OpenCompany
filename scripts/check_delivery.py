"""Opt-in two-version check with a local OpenAI-compatible model, no production DB."""
import argparse
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencompany.runtime import Company
from opencompany.review import split_first

LINK = "https://github.com/danielqingz/OpenCompany"
TEAM = dict(format="opencompany/v1", title="Launch", example="", delivery="document",
            criteria=f"Include the exact URL {LINK} and use at most 280 characters.",
            roles=[dict(name="Editor", department="marketing", job="author",
                        duty="Write only the English post in artifact. No headings or explanations."),
                   dict(name="Reviewer", department="qa", job="reviewer",
                        duty="Check the post against the request. Return verdict and artifact.")])
GOAL = ("Write an English X draft for OpenCompany. Write two short sentences followed by the "
        "exact URL in the acceptance criteria. First describe how copying text between AI tools takes time. "
        "Then explain that OpenCompany lets users review team drafts. Use only these two facts, no rules "
        "or policy claims, no label. Do not post it.")
EDIT = ("Only change the first sentence to a question ending in '?'. Copy everything after it "
        "including the second sentence, whitespace and link exactly from accepted_text. Return the full post.")


def wait(company, kind):
    for _ in range(18):
        if not company.tick():
            break
    state = company.snapshot()
    pending = [i for i in state["inbox"] if i["status"] == "pending"]
    if len(pending) != 1 or pending[0]["kind"] != kind:
        raise RuntimeError(f"Expected {kind}, got {state['run']['status']} / "
                           f"{[i['kind'] for i in pending]} / {state['events'][-1]['detail']}")
    return pending[0]


def verify(company, connection):
    company.start(GOAL, budget="1", mission="Prepare launch drafts", template=TEAM, effort="auto",
                  connections=[connection])
    previous = None
    for version in (1, 2):
        if previous:
            company.advance(EDIT, based_on=previous["run"]["id"])
        team = wait(company, "team")
        company.decide(team["id"], True)
        item = wait(company, "acceptance")
        s = company.snapshot()
        doc = next(a for a in s["artifacts"] if a["task"] == item["source"])
        post = doc["text"]
        first, tail = split_first(post)
        print(f"v{version} | {doc['costs']['calls']} calls | "
              f"{sum(e['input'] or 0 for e in s['ledger'])} input / "
              f"{sum(e['output'] or 0 for e in s['ledger'])} output tokens")
        print(post)
        print(item["detail"], item.get("legal", ""))
        observed = {row["kind"] for row in doc.get("checks", [])}
        if (doc["version"] != version or s["run"]["held"] or s["run"]["spent"] != 0
                or not {"url", "length"} <= observed or not post.endswith(LINK) or len(post) > 280
                or len(re.findall(r"[.!?](?=\s|$)", post.removesuffix(LINK))) != 2
                or "OpenCompany" not in tail.removesuffix(LINK) or "review" not in tail.lower()
                or re.search("not allowed|prohibited|forbidden", post, re.I)
                or not re.search(r"[a-zA-Z]", tail.removesuffix(LINK))
                or not all(c["ok"] for c in doc.get("checks", []))):
            raise RuntimeError("Draft, ledger or acceptance check failed")
        if previous:
            if "preserve" not in observed or any(e["task"] == "plan" for e in s["ledger"]):
                raise RuntimeError("Missing preservation check or unexpected replanning")
            original = s["run"]["baseline"]["text"]
            if first == split_first(original)[0] or not first.endswith("?") or tail != split_first(original)[1]:
                raise RuntimeError("Unexpected edit outside the opening sentence")
        elif not first.endswith("."):
            raise RuntimeError("First draft must start with a statement")
        company.decide(item["id"], True)
        previous = company.history(s["run"]["id"])
        if previous["run"]["status"] != "completed":
            raise RuntimeError("Sign-off not saved")
    print("PASS: two saved versions, same team, exact suffix and URL, zero external spend")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=11434)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        verify(Company(Path(temp) / "run.db", background=False),
               dict(platform="custom", model=args.model, base_url=f"http://127.0.0.1:{args.port}/v1",
                    input_price="0", output_price="0"))
