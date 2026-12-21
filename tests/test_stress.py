"""Many companies run against a model that misbehaves at random. Whatever it does, the company must
never hang, lose track of money or stop without saying why, and most runs must reach sign-off."""
import contextlib
import io
import json
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from opencompany.provider import NoGeneration
from opencompany.runtime import TERMINAL, Company
from test_runtime import GOAL, TEST_KEY, plan

RUNS = 60


def noisy(rng):
    def call(tier, instructions, raw):
        item = json.loads(raw)
        roll = rng.random()
        if roll < 0.02:
            raise NoGeneration("平台拒绝了请求（429）：rate limited")
        if roll < 0.04:
            raise TimeoutError("timed out")
        if item["task_id"] == "plan":
            return plan(), 400, 100
        if roll < 0.08:
            return None, 100, tier.output                      # cut off at the output limit
        if roll < 0.12:
            return {"note": "忘了写成果"}, 100, 50
        if roll < 0.20:
            return {"artifact": "直接写了正文，没有其他字段。结论：" + rng.choice(["通过", "退回", "还行"])}, 100, 50
        data = dict(artifact=item["task"] + "的成果 " + "正文。" * rng.randint(1, 800))
        if item["review"]:
            data["verdict"] = rng.choice(["pass", "pass", "rework", "maybe"])
        elif not item["final"] and roll < 0.55:
            data["action"] = rng.choice([
                dict(kind="task", title="请同事补一段", detail="补充", agent=rng.choice(["op", "mk", "nobody"])),
                dict(kind="consult", title="问一个问题", detail="口径是什么？", agent=rng.choice(["pr", "qa"])),
                dict(kind="hire", title="加一个人", detail="人手不够", name="助理", department="ops",
                     tier=rng.choice(["standard", "senior", "boss"]), instruction="协助整理"),
                dict(kind="direction", title="换个方向？", detail="两种做法", instruction="改成另一种做法"),
                dict(kind="budget", title="多要点预算", detail="不够用", amount=rng.choice(["0.50", "abc"]), currency="USD"),
                dict(kind="teleport"), "not even an object"])
        if rng.random() < 0.3:
            data["memory"] = rng.choice(["记一笔", "", 5])
        return data, rng.randint(50, 900), rng.randint(20, 600)
    return call


class StressTest(unittest.TestCase):
    def check_books(self, c, seed):
        s = c.state
        self.assertFalse([t["id"] for t in s["tasks"] if t["status"] == "running"], seed)
        self.assertFalse([a["id"] for a in s["agents"] if a["status"] == "working"], seed)
        self.assertFalse([e for e in s["ledger"] if e["status"] == "reserved"], seed)
        self.assertEqual(s["run"]["held"], sum(e["reservation"] for e in s["ledger"] if e["status"] == "uncertain"), seed)
        self.assertEqual(s["run"]["spent"], sum(e["cost"] for e in s["ledger"] if e["status"] == "settled"), seed)

    def run_one(self, root, seed):
        rng = random.Random(seed)
        c = Company(root / f"{seed}.db", lambda *_: noisy(rng), background=False)
        c.RETRY_WAIT = 0  # No real waiting between automatic retries in a test.
        c.start(GOAL, TEST_KEY, "20", office=True, effort=rng.choice(["instant", "medium", "high"]))
        retries = 0
        manual_failures = 0
        for _ in range(400):
            while c.tick():
                pass
            self.check_books(c, seed)
            r = c.state["run"]
            pending = [i for i in c.state["inbox"] if i["status"] == "pending"]
            if pending:
                item = rng.choice(pending)
                approve = rng.random() < 0.8
                c.decide(item["id"], approve, "" if approve else "请改短一些")
            elif r["status"] == "failed" and not r.get("halted") and retries < 6:
                retries += 1
                uncertain = {e["attempt_id"] for e in c.state["ledger"] if e["status"] == "uncertain"}
                # A deliberately withheld resend is a billing decision. Count other
                # failures separately, including simultaneous failures on another desk.
                if any(t.get("attempt_id") not in uncertain for t in c.state["tasks"] if t["status"] == "failed"):
                    manual_failures += 1
                c.control("retry", TEST_KEY)
            elif r["status"] in TERMINAL:
                break
            else:
                self.fail(f"seed {seed}: nothing to do and not finished ({r['status']})")
        else:
            self.fail(f"seed {seed}: did not finish")
        if r["status"] != "completed":
            last = [e["detail"] for e in c.state["events"] if e["kind"] == "failed"]
            self.assertTrue(last and len(last[-1]) > 8, f"seed {seed} stopped without a reason")
        return r["status"], retries, manual_failures

    def test_misbehaving_models_never_hang_a_company(self):
        with TemporaryDirectory() as root, contextlib.redirect_stderr(io.StringIO()) as noise:
            results = [self.run_one(Path(root), seed) for seed in range(RUNS)]
        self.assertNotIn("Traceback", noise.getvalue())  # No internal error was needed to survive.
        done = sum(status == "completed" for status, _, _ in results)
        unaided = sum(status == "completed" and not retries for status, retries, _ in results)
        print(f"stress: {done}/{RUNS} reached sign-off, {unaided} without a manual retry")
        self.assertEqual(done, RUNS)
        automatic = sum(not failures for _, _, failures in results)
        print(f"stress: {automatic}/{RUNS} without manual intervention outside uncertain billing")
        self.assertGreaterEqual(automatic, RUNS * 0.85)


if __name__ == "__main__":
    unittest.main()
