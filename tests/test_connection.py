"""What a flaky or picky platform does to a project, with in-memory answers only."""
import io
import json
import os
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from opencompany.provider import (Anthropic, Chat, KEY_ENV, NoGeneration, OpenAI, Passing, Tier, catalog,
                                  connection, estimate)
from opencompany.runtime import Company
from test_runtime import GOAL, TEST_KEY, plan
import test_http

TIER = Tier(**connection("c1", "deepseek")["tiers"]["standard"])
OTHER_KEY = "another-fake-test-key"


def http_error(code, message="x"):
    return urllib.error.HTTPError("https://example.org", code, message, {},
                                  io.BytesIO(json.dumps({"error": {"message": message}}).encode()))


def answer_with(error):
    opener = type("Opener", (), {"open": lambda self, *a, **k: (_ for _ in ()).throw(error)})
    return patch("urllib.request.build_opener", return_value=opener())


class AdapterErrors(unittest.TestCase):
    def raised(self, code, message="x"):
        with answer_with(http_error(code, message)):
            try:
                Chat(TEST_KEY, "https://example.org")(TIER, "i", "c")
            except Exception as error:
                return error

    def test_only_capacity_errors_are_retried_and_wrong_keys_are_recognised(self):
        for code in (429, 503, 529):
            self.assertIsInstance(self.raised(code), Passing)
        for code in (500, 502, 504):  # Generation may have started, so the charge is unknown.
            self.assertNotIsInstance(self.raised(code), NoGeneration)
        self.assertTrue(self.raised(401).bad_key)
        self.assertTrue(self.raised(400, "API key not valid").bad_key)
        self.assertFalse(self.raised(400, "context too long").bad_key)
        self.assertFalse(self.raised(403, "region not supported").bad_key)

    def test_overload_does_not_drop_openai_json_mode(self):
        a = OpenAI(TEST_KEY)
        tier = Tier(**{**TIER.__dict__, "tools": True, "salary": TIER.salary + 60000})
        with patch.object(a, "post", side_effect=[{"input_tokens": 5}, Passing("busy")]) as post:
            with self.assertRaises(Passing):
                a(tier, "i", "c")
        self.assertEqual(post.call_count, 2)

    def test_interrupted_anthropic_tool_loop_is_not_reported_as_free(self):
        a = Anthropic(TEST_KEY, "https://example.org")
        paused = dict(usage=dict(input_tokens=9, output_tokens=5), stop_reason="pause_turn", content=[])
        with patch.object(a, "post", side_effect=[{"input_tokens": 5}, paused, Passing("busy")]):
            with self.assertRaises(RuntimeError):
                a(TIER, "i", "c")

    def test_missing_usage_keeps_the_work_and_estimates_within_the_ceiling(self):
        reply = dict(choices=[dict(finish_reason="stop", message=dict(content='{"artifact":"好"}'))])
        for usage in ({}, dict(usage=None), dict(usage=dict(prompt_tokens=None, completion_tokens=2))):
            a = Chat("", "http://localhost:1")
            with patch.object(a, "post", return_value=dict(reply, **usage)):
                value, i, o = a(TIER, "i", "c")
            self.assertEqual((value, a.estimated), ({"artifact": "好"}, True))
            self.assertEqual(i, estimate("ic"))
            self.assertTrue(0 < o <= TIER.output and i + o <= TIER.salary)

    def test_unlisted_model_needs_a_price(self):
        with self.assertRaises(ValueError):
            connection("c1", "anthropic", model="claude-next")
        with self.assertRaises(ValueError):
            connection("c1", "anthropic", model="bad model", input_price="1", output_price="2")
        c = connection("c1", "anthropic", model="claude-next", input_price="1", output_price="2.50")
        self.assertEqual({(t["model"], t["input_rate"], t["output_rate"]) for t in c["tiers"].values()},
                         {("claude-next", 100, 250)})
        self.assertEqual([t["model"] for t in connection("c1", "anthropic")["tiers"].values()],
                         ["claude-haiku-5-5", "claude-opus-5-5"])
        self.assertLessEqual({"claude-sonnet-5-6", "claude-opus-5-6"},
                             {m["model"] for m in catalog()["anthropic"]["models"]})


class ProjectTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "company.db"
        self.fault, self.used = None, []
        self.c = self.open()
        clean = patch.dict(os.environ)
        clean.start()
        self.addCleanup(clean.stop)
        for name in KEY_ENV.values():
            os.environ.pop(name, None)

    def open(self):
        def factory(key, conn):
            def call(tier, instructions, raw):
                self.used.append(key)
                if self.fault:
                    raise self.fault
                task = json.loads(raw)["task_id"]
                return (plan() if task == "plan" else dict(artifact=task, verdict="pass")), 400, 100
            call.key = key
            return call
        return Company(self.db, factory, background=False)

    def drain(self):
        while self.c.tick():
            pass
        return self.c.state["run"]

    def reject_key(self):
        self.fault = NoGeneration("平台拒绝了请求（401）")
        self.fault.bad_key = True

    def test_overload_waits_and_recovers_by_itself(self):
        self.c.start(GOAL, TEST_KEY, "1")
        self.fault = Passing("平台拒绝了请求（529）")
        run = self.drain()
        self.assertEqual((run["status"], run["held"], self.c.find("plan")["status"]), ("running", 0, "queued"))
        self.fault = None
        self.c.find("plan")["wait_until"] = 0
        self.assertEqual(self.drain()["status"], "waiting")

    def test_failure_keeps_keys_for_a_retry(self):
        self.c.start(GOAL, TEST_KEY, "1")
        self.fault = NoGeneration("rejected")
        self.assertEqual(self.drain()["status"], "failed")
        self.fault = None
        self.c.control("retry")
        self.assertEqual(self.drain()["status"], "waiting")
        self.c.control("stop")
        self.assertEqual(self.c.keys, {})

    def test_wrong_key_is_forgotten_and_the_task_continues_with_the_next_one(self):
        self.c.start(GOAL, budget="1", connections=[dict(platform="openai", model="gpt-5.4", key=TEST_KEY),
                                                    dict(platform="openai", model="gpt-5.5"),
                                                    dict(platform="deepseek", key=OTHER_KEY)])
        self.reject_key()
        run = self.drain()
        self.assertEqual((run["status"], run["held"], run["spent"]), ("needs_key", 0, 0))
        self.assertEqual(set(self.c.keys), {"c3"})  # The shared copy goes too. The other platform stays.
        self.assertEqual(self.c.state["events"][-1]["kind"], "key_rejected")
        self.fault = None
        self.c.control("resume", keys={"c1": OTHER_KEY})
        self.assertEqual(self.drain()["status"], "waiting")
        self.assertEqual(self.used[-1], OTHER_KEY)

    def test_late_refusal_of_the_old_key_does_not_drop_the_new_one(self):
        self.c.start(GOAL, TEST_KEY, "1")
        work = self.c.prepare()
        self.c.keys["c1"] = OTHER_KEY
        self.reject_key()
        self.c.execute(work)
        self.assertEqual((self.c.keys, self.c.state["run"]["status"]), ({"c1": OTHER_KEY}, "running"))

    def test_environment_key_is_used_but_never_shown_or_stored(self):
        os.environ["DEEPSEEK_API_KEY"] = OTHER_KEY
        self.assertEqual(catalog()["deepseek"]["env"], "DEEPSEEK_API_KEY")
        self.assertEqual(catalog()["custom"]["env"], "")
        self.c.start(GOAL, budget="1", connections=[dict(platform="deepseek")])
        self.assertNotIn(OTHER_KEY, json.dumps([self.c.snapshot(), catalog()]))
        self.c = self.open()  # Restart: the key is back, but spending waits for the CEO.
        self.assertEqual(self.c.state["run"]["status"], "paused")
        self.assertFalse(self.used)
        self.c.control("resume")
        self.drain()
        self.assertEqual(self.used, [OTHER_KEY])
        self.assertNotIn(OTHER_KEY.encode(), self.db.read_bytes())

    def test_release_frees_the_reservation_once_and_reopens_the_blocked_task(self):
        self.c.start(GOAL, TEST_KEY, "0.06")
        self.fault = TimeoutError()
        while not any(i["kind"] == "budget" for i in self.c.state["inbox"]):
            if self.drain()["status"] == "failed":
                self.c.control("retry")
        run = self.c.state["run"]
        entry = self.c.state["ledger"][0]
        for bad in (("other", entry["attempt_id"]), (run["id"], "other")):
            with self.assertRaises(ValueError):
                self.c.release(*bad)
        held = run["held"]
        self.c.release(run["id"], entry["attempt_id"])
        self.assertEqual((run["held"], entry["status"], run["status"]),
                         (held - entry["reservation"], "released", "running"))
        with self.assertRaises(ValueError):
            self.c.release(run["id"], entry["attempt_id"])
        self.fault = None
        self.assertEqual(self.c.find("plan")["status"], "queued")
        self.drain()
        self.assertEqual(self.c.find("plan")["status"], "done")

    def test_a_late_charge_still_counts_after_release(self):
        self.c.start(GOAL, TEST_KEY, "1")
        t, a, tier, entry, *_ = self.c.prepare()
        entry["dispatched"] = True
        with self.c.cv:
            self.c.watch(entry["started"] + self.c.STUCK + 1)
        run = self.c.state["run"]
        self.c.release(run["id"], entry["attempt_id"])
        self.c.late(t, tier, entry, 400, 100, 0, False)
        self.assertEqual((run["held"], entry["status"]), (0, "settled"))
        self.assertGreater(run["spent"], 0)

    def test_delete_erases_a_finished_project_and_its_material(self):
        secret = "只存在于资料里的一句话"
        self.c.start(GOAL, TEST_KEY, "1", materials=[dict(name="notes.md", text=secret)])
        first = self.c.state["run"]["id"]
        with self.assertRaises(ValueError):
            self.c.delete(first)
        self.c.control("stop")
        self.c.advance("第二个里程碑", "1")
        second = self.c.state["run"]["id"]
        self.c.control("stop")
        self.c.delete(first)
        self.assertEqual([r["id"] for r in self.c.history()], [second])
        self.assertIn(secret.encode(), self.db.read_bytes())  # The company still has a project.
        self.c.delete(second)
        self.assertEqual((self.c.history(), self.c.snapshot()["run"]), ([], None))
        self.assertNotIn(secret.encode(), self.db.read_bytes())
        with self.assertRaises(ValueError):
            self.c.delete(second)
        self.c.start(GOAL, TEST_KEY, "1")


class PollingTest(test_http.RouteTest):
    locals().update({name: None for name in dir(test_http.RouteTest) if name.startswith("test_")})

    def get(self, path, **headers):
        from types import SimpleNamespace
        sent = io.BytesIO()
        lines = "".join(f"{k.replace('_', '-')}: {v}\r\n" for k, v in headers.items())
        wire = SimpleNamespace(makefile=lambda *_: io.BytesIO(f"GET {path} HTTP/1.1\r\n{lines}\r\n".encode()),
                               sendall=sent.write)
        with patch.object(test_http.Handler, "log_message"):
            test_http.Handler(wire, ("127.0.0.1", 1), SimpleNamespace(company=self.company))
        head, _, body = sent.getvalue().decode().partition("\r\n\r\n")
        return head, body

    def test_localhost_page_redirects_and_the_api_stays_closed(self):
        head, _ = self.get("/", Host="localhost:8741")
        self.assertIn(" 302 ", head)
        self.assertIn("Location: http://127.0.0.1:8741/", head)
        for path, host in (("/api/company", "localhost:8741"), ("/", "evil.example:8741"), ("/", "localhost:1")):
            self.assertIn(" 404 ", self.get(path, Host=host)[0])

    def test_unchanged_state_is_not_sent_twice(self):
        head, body = self.get("/api/company", Host=test_http.HOST)
        tag = next(line.split(": ")[1] for line in head.splitlines() if line.startswith("ETag"))
        self.assertTrue(body)
        head, body = self.get("/api/company", Host=test_http.HOST, If_None_Match=tag)
        self.assertIn(" 304 ", head)
        self.assertEqual(body, "")
        self.company.start(GOAL, TEST_KEY, "1")
        self.assertIn(" 200 ", self.get("/api/company", Host=test_http.HOST, If_None_Match=tag)[0])
        self.company.control("stop")


if __name__ == "__main__":
    unittest.main()
