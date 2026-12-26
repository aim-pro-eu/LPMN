"""The client of adapters (src/engine/lpmn_client.py), over HTTP: commands, queries, errors, sending again, serving and following."""
import json
import logging
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

from support import FIXTURES, FixedClock, check_store, serving
import lpmn_client
from lpmn_client import CannotDo, Client, Event, Receipt, Ref, Refused, RequestError, Unavailable, Work, connect
from lpmn_config import EngineConfig
from lpmn_gateway import Gateway
from lpmn_store import Store

MODEL, CONFIG, RULES = ((FIXTURES / "client" / f"{name}.yaml").read_text() for name in ("essay", "engine", "rules"))
NINE = "2027-01-11T09:00:00Z"
ESSAY = {"text": {"words": 120, "content": "urn:example:1"}}
CHOICE = """
model: choice
processes:
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..* }
    sequence:
      - choice:
          short: [ { activity: brief, type: STUDY, performers: [LEARNER] } ]
          long: [ { activity: full, type: STUDY, performers: [LEARNER] } ]
        by: people(TRAINER)
"""
SERVICE = """
model: checking
services:
  - { name: count, inputs: [ { name: words, type: Int } ], outputs: [ { name: enough, type: Bool } ] }
processes:
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..* }
    sequence:
      - { activity: check, type: ASSESSMENT, invokes: count, with: { words: "120" }, onError: { do: { activity: look, type: ASSESSMENT, performers: [TRAINER] } } }
"""


class Case(unittest.TestCase):
    """The essay course of docs/lpmn-adapters.md on a server whose time stands still, and no pauses in the client."""
    config = CONFIG

    def setUp(self):
        self.store = Store()
        self.addCleanup(self.store.close)
        self.gateway, self.clock = Gateway(EngineConfig(self.config), self.store), FixedClock(NINE)
        self.url = serving(self, self.gateway, self.clock)
        pauses = unittest.mock.patch.object(lpmn_client, "PAUSES", (0,))
        pauses.start()
        self.addCleanup(pauses.stop)
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.trainer, self.lms, self.grader = (self.client(a) for a in ("trainer-console", "campus-lms", "essay-grader"))

    def client(self, adapter, attempts=6) -> Client: return connect(self.url, f"token-of-{adapter}", attempts)

    def start(self, course="c", learners=("L1",), model=MODEL, rules=RULES, **more) -> Receipt:
        name = self.trainer.save_model(model, rules)["model"]["name"]
        return self.trainer.start(course, name, {"TRAINER": ["T"], "LEARNER": list(learners)}, **more)

    def essays(self, course="c", learners=("L1",)):
        """The essays are written, so the work of the grader is open."""
        self.start(course, learners)
        for work in self.lms.work(course):
            work.complete(ESSAY, by=work.member)

    def refused(self, code, call, *args, **kwargs) -> Refused:
        with self.assertRaises(Refused) as e:
            call(*args, **kwargs)
        self.assertEqual(e.exception.code, code, e.exception)
        return e.exception

    def failing(self, times, arrives=False):
        """The next commands fail with 503, before or after the gateway has dealt with them. Notes every command."""
        real, sent = self.gateway.submit, []
        def submit(adapter, command, at):
            sent.append(command)
            if len(sent) > times:
                return real(adapter, command, at)
            if arrives:
                real(adapter, command, at)
            raise RuntimeError("no answer")
        patch = unittest.mock.patch.object(self.gateway, "submit", submit)
        patch.start()
        self.addCleanup(patch.stop)
        return sent

    def commands(self):
        """Everything the store has of commands and events, as one text."""
        rows = lambda q: [tuple(r) for r in self.store.db.execute(q)]
        return str(rows("SELECT * FROM command") + rows("SELECT * FROM log") + rows("SELECT body FROM feed_entry"))


class Commands(Case):
    def test_a_course_to_its_end(self):
        self.essays(learners=("L1", "L2"))
        work = self.grader.work()
        self.assertEqual([(w.kind, w.activity, w.member, w.completeBy) for w in work],
                         [("AGENT", "gradeEssay", "L1", ["grader"]), ("AGENT", "gradeEssay", "L2", ["grader"])])
        work[0].contribute({"mark": 0.1}, by="grader")
        self.assertEqual(self.grader.work()[0].outputs, {"mark": 0.1})
        work[0].complete({"mark": 0.8}, by="grader", agent="model-7")
        work[1].fail("TIRED", "not today", by="grader")
        by_hand, = self.trainer.work(activity="gradeByHand")
        by_hand.complete({"handMark": 0.5}, by="T")
        members = self.trainer.course("c")["state"]["members"]
        self.assertEqual({m: members[m]["score"] for m in ("L1", "L2")}, {"L1": 0.8, "L2": 0.5})
        self.assertEqual(self.trainer.courses()[0]["status"], "COMPLETED")
        self.assertIn("model-7", self.commands())
        self.refused("COURSE_ENDED", self.trainer.enrol, "c", "L3", ["LEARNER"])

    def test_models(self):
        first = self.trainer.save_model(MODEL, RULES)
        self.assertEqual((first["model"]["version"], first.held), (1, False))
        self.trainer.save_model(MODEL + "# second", RULES)
        self.assertEqual([(m["name"], m["version"]) for m in self.trainer.models()], [("essayCourse", 2)])
        self.assertEqual((self.trainer.model("essayCourse", 1)["model"], self.trainer.model("essayCourse")["version"]), (MODEL, 2))
        self.assertIn("trainer-console", self.trainer.save_model(MODEL.replace("essayCourse", "alone"))["rules"])
        self.start(version=1)
        self.assertEqual(self.trainer.course("c")["version"], 1)

    def test_start_and_enrol_with_attributes(self):
        model = MODEL.replace("  member:\n", "  course:\n    - { name: topic, type: String, provided: true }\n  member:\n"
                                             "    - { name: level, type: Int, provided: true }\n")
        self.assertIn("provided", model)
        self.start(model=model, members={"T": {"level": 0}, "L1": {"level": 1}}, attributes={"topic": "cats"})
        self.trainer.enrol("c", "L2", ["LEARNER"], {"level": 2})
        state = self.trainer.course("c")["state"]
        self.assertEqual((state["course"]["topic"], state["members"]["L2"]["level"]), ("cats", 2))

    def test_the_name_of_a_course_may_be_any_text(self):
        for name in ("a/b c", "50% é?&#", ".."):
            self.start(name)
            self.assertEqual(self.trainer.course(name)["course"], name)
            self.assertEqual([w.course for w in self.lms.work(name)], [name])

    def test_work_that_is_asked_for(self):
        self.start(learners=("L1", "L2"))
        work = self.lms.work("c", kind="PERFORM", activity="writeEssay", performer="L2")
        self.assertEqual(([w.member for w in work], work.seq), (["L2"], 2))
        self.assertEqual(self.lms.work(kind="AGENT"), [])

    def test_references(self):
        """Work and people under the names of the other system; a command that comes before its link is held."""
        self.start()
        early = self.lms.by_ref("essay-1").complete(ESSAY, by=Ref("user-7"), id="evt-1", occurred_at=datetime(2027, 1, 11, 8, 59, tzinfo=timezone.utc))
        self.assertEqual((early.held, early["status"], early["command"]), (True, "HELD", "evt-1"))
        work, = self.lms.work()
        self.lms.link_person("L1", "user-7")
        self.assertFalse(work.link("essay-1").held)
        self.assertEqual(self.lms.work(), [])
        settled = [e for e in self.lms.events(after=0) if e["type"] == "command.settled"]
        self.assertEqual([e["data"]["receipt"] for e in settled], [{"command": "evt-1", "status": "ACCEPTED"}])
        self.assertEqual(self.store.command("campus-lms", "evt-1")["content"]["occurredAt"], "2027-01-11T08:59:00+00:00")

    def test_when_it_happened(self):
        self.start()
        work, = self.lms.work()
        with self.assertRaises(ValueError):
            work.complete(ESSAY, by="L1", occurred_at=datetime(2027, 1, 11, 9))
        work.complete(ESSAY, by="L1", id="x", occurred_at=NINE)
        self.assertEqual(self.store.command("campus-lms", "x")["content"]["occurredAt"], NINE)

    def test_work_named_by_its_id(self):
        self.start()
        work = self.lms.by_id("c", self.lms.work()[0].id)
        self.assertEqual((work.course, work.item), ("c", None))
        with self.assertRaises(AttributeError):
            work.activity
        work.complete(ESSAY, by="L1")
        self.assertEqual(len(self.grader.work()), 1)

    def test_a_choice(self):
        self.start(model=CHOICE, rules=None)
        work, = self.trainer.work()
        self.assertEqual((work.kind, work.agents, work.service, work.outputs), ("CHOOSE", [], None, {}))
        work.complete({"option": "long"}, by="T")
        self.assertEqual([w.activity for w in self.trainer.work()], ["full"])

    def test_an_output_with_the_name_of_an_argument(self):
        self.start(model=MODEL.replace("name: mark,", "name: by,").replace("$output.mark ", "$output.by "))
        self.lms.work()[0].complete(ESSAY, by="L1")
        self.grader.work()[0].complete({"by": 0.7}, by="grader")
        self.assertEqual(self.trainer.course("c")["state"]["members"]["L1"]["score"], 0.7)

    def test_any_command(self):
        self.start()
        self.lms.send("person.link", data={"person": "L1", "ref": "user-7"}, id="p")
        self.assertEqual(self.lms.work()[0].people, {"L1": "user-7"})

    def test_the_feed(self):
        self.essays()
        self.assertEqual([e["seq"] for e in self.lms.events(limit=1)], [1])
        self.assertEqual(self.lms.events(after=1, limit=0), [])
        self.assertEqual([e["seq"] for e in self.lms.events()], [2])


class AnOldItem(unittest.TestCase):
    def test_keys_that_it_lacks_are_empty(self):
        """Events that were stored before specs/004 have items without them."""
        work = Work(None, {"id": "a#1", "course": "c", "kind": "SERVICE", "title": None})
        self.assertEqual((work.id, work.title, work.completeBy, work.outputs, work.state, work.refusal), ("a#1", None, [], {}, None, None))
        work.completeBy.append("x")
        self.assertEqual(Work(None, {}).completeBy, [])
        with self.assertRaises(AttributeError):
            work.colour


class Errors(Case):
    def test_refused(self):
        self.start()
        work, = self.lms.work()
        e = self.refused("INCOMPLETE", work.complete, by="L1", id="x")
        self.assertEqual((e.details, e.ended, e.receipt["command"]), ({"missing": ["text"]}, False, "x"))
        self.assertIn("text", str(e))
        work.complete(ESSAY, by="L1")
        self.assertTrue(self.refused("CLOSED", work.complete, ESSAY, by="L1").ended)
        self.refused("NOT_ALLOWED", self.lms.start, "d", "essayCourse", {})
        self.assertEqual(self.refused("UNKNOWN_MODEL", self.trainer.start, "d", "other", {}).details, {})

    def test_the_request_is_wrong(self):
        """It is sent once."""
        self.start()
        cases = [(400, None, lambda: self.lms.events(after=99)), (401, None, lambda: connect(self.url, "wrong").work()),
                 (403, "NOT_ALLOWED", lambda: self.lms.courses()), (403, "NOT_ALLOWED", lambda: self.lms.course("c")),
                 (404, "NOT_STARTED", lambda: self.trainer.course("d")), (404, "UNKNOWN_MODEL", lambda: self.trainer.model("d")),
                 (404, None, lambda: connect(self.url + "/elsewhere", "token-of-campus-lms").work())]
        for status, code, call in cases:
            with self.subTest(status=status, code=code), self.assertRaises(RequestError) as e:
                call()
            self.assertEqual((e.exception.status, e.exception.code), (status, code))
            self.assertNotIn("wrong", str(e.exception).replace("unknown token", ""))

    def test_a_lost_answer(self):
        """The command had arrived. Sent again it has the same id and content, so it counts once."""
        self.start()
        work, = self.lms.work()
        sent = self.failing(2, arrives=True)
        self.assertEqual(work.complete(ESSAY, by="L1")["status"], "ACCEPTED")
        self.assertEqual((len(sent), sent[1:]), (3, sent[:-1]))
        self.assertEqual(len(self.grader.work()), 1)

    def test_unavailable(self):
        self.start()
        work, = self.lms.work()
        sent = self.failing(6)
        with self.assertRaises(Unavailable) as e:
            work.complete(ESSAY, by="L1")
        self.assertEqual((len(sent), {c["id"] for c in sent}), (6, {e.exception.command_id}))
        work.complete(ESSAY, by="L1", id=e.exception.command_id)

    def test_what_is_no_address_or_token(self):
        for url, token in (("127.0.0.1:8731", "t"), ("file:///etc/hosts", "t"), (self.url, "t\n"), (self.url, "")):
            with self.assertRaises(ValueError) as e:
                connect(url, token)
            self.assertNotIn("t\\n", str(e.exception))


class Scripted(unittest.TestCase):
    """A server that answers as each test says."""

    def serve(self, *answers):
        """Each is a status, headers and a body; or None: the connection ends without an answer. The last one is repeated."""
        seen = self.seen = []

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                seen.append((self.path, self.headers["Authorization"], self.rfile.read(int(self.headers["Content-Length"] or 0))))
                answer = answers[min(len(seen), len(answers)) - 1]
                if answer:
                    self.send_response(answer[0])
                    for name, value in answer[1].items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(answer[2])
            do_GET = do_POST = answer

            def log_message(self, *args): pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        for step in (server.server_close, thread.join, server.shutdown):
            self.addCleanup(step)
        return f"http://127.0.0.1:{server.server_port}"

    def setUp(self):
        patch = unittest.mock.patch.object(lpmn_client.time, "sleep")
        self.sleep = patch.start()
        self.addCleanup(patch.stop)

    def test_the_pauses_grow(self):
        client = connect(self.serve(None), "t", attempts=7)
        with self.assertRaises(Unavailable) as e:
            client.send("x", id="c")
        self.assertEqual(([c.args[0] for c in self.sleep.call_args_list], len(self.seen)), ([0.5, 1, 2, 4, 8, 8], 7))
        self.assertEqual((e.exception.command_id, {body for _, _, body in self.seen}), ("c", {b'{"id": "c", "type": "x"}'}))

    def test_an_answer_that_breaks_off(self):
        cut = (200, {"Content-Length": "500"}, b'{"command"')
        ok = (200, {}, b'{"command": "c", "status": "ACCEPTED"}')
        self.assertEqual(connect(self.serve(cut, None, (503, {}, b""), ok), "t").send("x", id="c"), {"command": "c", "status": "ACCEPTED"})
        self.assertEqual(len(self.seen), 4)

    def test_a_server_in_front_that_does_not_reach_the_engine(self):
        ok = (200, {}, b"[]")
        self.assertEqual(connect(self.serve((502, {}, b"<html>"), (504, {}, b""), ok), "t").models(), [])

    def test_a_redirect_is_not_followed(self):
        """It would take the token elsewhere."""
        other = self.serve((200, {}, b"[]"))
        elsewhere = self.seen
        for status in (301, 302, 307, 308):
            with self.assertRaises(RequestError) as e:
                connect(self.serve((status, {"Location": other + "/models"}, b"")), "t").models()
            self.assertEqual((e.exception.status, len(self.seen), elsewhere), (status, 1, []))

    def test_an_answer_of_something_else(self):
        for status in (200, 500):
            with self.assertRaises(RequestError) as e:
                connect(self.serve((status, {}, b"<html>")), "t").models()
            self.assertEqual((e.exception.status, e.exception.code, len(self.seen)), (status, None, 1))


class Alone(unittest.TestCase):
    def test_the_file_needs_nothing_else(self):
        """FR-002: an adapter elsewhere has only a copy of it."""
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(lpmn_client.__file__, folder)
            code = f"import sys; sys.path.insert(0, {folder!r}); import lpmn_client; print(lpmn_client.__file__)"
            out = subprocess.run([sys.executable, "-I", "-S", "-c", code], capture_output=True, text=True)
            self.assertEqual((out.returncode, pathlib.Path(out.stdout.strip()).parent.resolve()), (0, pathlib.Path(folder).resolve()), out.stderr)


class Stop(BaseException):
    """Ends `serve`, which goes on after every other error of the function."""


class Serving(Case):
    def serve(self, function, kind="AGENT", client=None, **more):
        return (client or self.grader).serve_once(function, kind, pause=0, **more)

    def score(self, member="L1"): return self.trainer.course("c")["state"]["members"][member]["score"]

    def closed(self, adapter="essay-grader"):
        return [e["data"] for e in self.client(adapter).events(after=0) if e["type"] == "work.closed"]

    def test_a_function_that_returns_outputs(self):
        self.essays(learners=("L1", "L2"))
        seen = []
        def grade(work):
            seen.append((work.member, work.uses[0]["content"], work.refusal))
            return {"mark": 0.9}
        self.assertEqual(self.serve(grade, agent="model-7"), 2)
        self.assertEqual((seen, self.score("L2")), ([("L1", "urn:example:1", None), ("L2", "urn:example:1", None)], 0.9))
        self.assertEqual((self.serve(grade), len(seen)), (0, 2))
        self.assertIn("model-7", self.commands())
        check_store(self, self.store)

    def test_a_function_that_fails(self):
        """Three times, then `onError` runs. What the error says stays here: it may have a learner's text (FR-009)."""
        for tries in (3, 1):
            course = f"c{tries}"
            self.essays(course)
            calls = []
            def grade(work):
                calls.append(work.id)
                raise KeyError("secret")
            self.serve(grade, tries=tries)
            self.assertEqual(len(calls), tries)
            self.assertEqual([w.activity for w in self.trainer.work(course)], ["gradeByHand"])
        self.assertIn("ADAPTER_ERROR: KeyError", self.commands())
        self.assertNotIn("secret", self.commands())

    def test_a_function_that_fails_once(self):
        self.essays()
        self.serve(unittest.mock.Mock(side_effect=[OSError, {"mark": 0.4}]))
        self.assertEqual(self.score(), 0.4)

    def test_the_pause_between_tries(self):
        self.essays()
        with unittest.mock.patch.object(lpmn_client.time, "sleep") as sleep:
            self.grader.serve_once(unittest.mock.Mock(side_effect=OSError), "AGENT")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])

    def test_work_that_cannot_be_done(self):
        self.essays()
        function = unittest.mock.Mock(side_effect=CannotDo("UNREADABLE", "the file is empty"))
        self.serve(function)
        self.assertEqual((function.call_count, len(self.trainer.work())), (1, 1))
        self.assertIn("UNREADABLE: the file is empty", self.commands())

    def test_wrong_outputs(self):
        """The next try can see why; after the last one the work fails with that code."""
        self.essays()
        refusals = []
        def grade(work):
            refusals.append(work.refusal and work.refusal.code)
            return [None, {"mark": "good"}, {"mark": 0.6}][len(refusals) - 1]
        self.serve(grade)
        self.assertEqual((refusals, self.score()), ([None, "INCOMPLETE", "INVALID_VALUE"], 0.6))
        self.essays("d")
        self.serve(lambda work: {"mark": "good"})
        self.assertEqual([w.activity for w in self.trainer.work("d")], ["gradeByHand"])
        self.assertIn('"code": "INVALID_VALUE"', self.commands())

    def test_a_result_that_is_no_message(self):
        """It is an error of the function, like an exception."""
        for n, result in enumerate((0.8, {"mark": {1, 2}}, {"mark": float("nan")}, {"mark": "\ud800"})):
            self.essays(f"c{n}")
            self.serve(lambda work: result)
            self.assertEqual([w.activity for w in self.trainer.work(f"c{n}")], ["gradeByHand"])

    def test_a_refusal_for_another_reason(self):
        """The routes or the program are wrong, so trying again does not help."""
        self.essays()
        self.refused("INVALID_COMMAND", self.serve, lambda work: {"mark": 0.5}, agent="x" * 201)
        self.assertEqual(len(self.grader.work()), 1)

    def test_work_that_ends_meanwhile(self):
        self.essays(learners=("L1", "L2"))
        def grade(work):
            if work.member == "L1":
                self.grader.by_id("c", work.id).complete({"mark": 0.1}, by="grader")
            return {"mark": 0.9}
        self.serve(grade)
        self.assertEqual((self.score("L1"), self.score("L2")), (0.1, 0.9))
        self.assertEqual([c["reason"] for c in self.closed()], ["COMPLETED"] * 2)

    def test_only_what_is_asked_for(self):
        self.essays()
        function = unittest.mock.Mock(return_value={"mark": 1})
        self.assertEqual((self.serve(function, activity="other"), self.serve(function, "SERVICE")), (0, 0))
        function.assert_not_called()
        self.assertEqual(self.serve(function, activity="gradeEssay"), 1)

    def test_not_for_people(self):
        for kind in ("PERFORM", "CHOOSE", "agent"):
            for serve in (self.lms.serve, self.lms.serve_once):
                with self.assertRaises(ValueError):
                    serve(lambda work: None, kind)
        with self.assertRaises(ValueError):
            self.serve(lambda work: None, tries=0)
        with self.assertRaises(ValueError):
            self.serve(lambda work: None, "SERVICE", agent="x")

    def test_two_agent_profiles(self):
        self.start(model=MODEL.replace("agents:\n", "agents:\n  - { name: second, capabilities: [grading] }\n", 1).replace("[grader]", "[grader, second]"))
        self.lms.work()[0].complete(ESSAY, by="L1")
        self.assertEqual(len(self.grader.work()[0].completeBy), 2)
        self.serve(lambda work: {"mark": 0.3})
        self.assertEqual(self.score(), 0.3)

    def test_a_service(self):
        self.start(model=SERVICE, rules=None)
        self.assertEqual(self.serve(lambda work: {"enough": work.input["words"] > 100}, "SERVICE", self.trainer), 1)
        self.assertEqual(self.trainer.courses()[0]["status"], "COMPLETED")
        self.start("d", model=SERVICE, rules=None)
        self.serve(unittest.mock.Mock(side_effect=CannotDo("DOWN")), "SERVICE", self.trainer)
        self.assertEqual([w.activity for w in self.trainer.work()], ["look"])

    def test_a_generator_that_corrects_its_fragment(self):
        from test_adaptive import TEXT, VALID, with_activity
        self.start(model=TEXT, rules=None)
        refusals = []
        def generate(work):
            refusals.append(work.refusal)
            return {"process": VALID if work.refusal else with_activity(type="PROJECT")}
        self.serve(generate, "GENERATE", self.trainer, activity="practice", agent="model-7")
        self.assertEqual((refusals[0], refusals[1].code), (None, "INVALID_FRAGMENT"))
        self.assertTrue(refusals[1].details["problems"])
        self.assertEqual([w.activity for w in self.trainer.work(kind="PERFORM")], ["solve"])

    def test_no_answer(self):
        """`serve_once` raises it. The answer is not lost: it is sent the next time, and the work not done again."""
        self.essays()
        function = unittest.mock.Mock(return_value={"mark": 0.5})
        sent = self.failing(6)
        with self.assertRaises(Unavailable):
            self.serve(function)
        self.assertEqual((self.serve(function), function.call_count, self.score()), (1, 1, 0.5))
        self.assertEqual(len({c["id"] for c in sent}), 1)

    def test_continuously(self):
        """It goes on when the engine cannot be reached, and does what opens later."""
        self.essays()
        self.failing(6)
        members = []
        def grade(work):
            members.append(work.course)
            if work.course == "d":
                raise Stop
            return {"mark": 0.5}
        def pause(seconds):
            if seconds == 7 and self.trainer.courses()[0]["status"] == "COMPLETED" and len(self.trainer.courses()) == 1:
                self.essays("d")
        with unittest.mock.patch.object(lpmn_client.time, "sleep", pause), self.assertRaises(Stop):
            self.grader.serve(grade, "AGENT", every=7)
        self.assertEqual((members, self.score()), (["c", "d"], 0.5))


class Held(Case):
    """An answer is held while the course waits for work that another adapter may still deliver (docs/lpmn-api.md §7)."""
    config = CONFIG.replace("campus-lms:      {}", "campus-lms:      { grace: 2min }")
    MODEL = """
model: together
agents: [ { name: grader } ]
state: { course: [ { name: score, type: Real | null } ] }
processes:
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..* }
    sequence:
      - parallel:
          write: [ { activity: writeEssay, type: EXERCISE, performers: [LEARNER], timeout: 1h } ]
          grade: [ { activity: gradeEssay, type: ASSESSMENT, agents: [grader], outputs: [ { name: mark, type: Real } ], effects: [ course.score = $output.mark ],
                   onError: { do: { activity: gradeByHand, type: ASSESSMENT, performers: [TRAINER] } } } ]
"""

    def setUp(self):
        super().setUp()
        self.start(model=self.MODEL)
        self.move(60)
        self.function = unittest.mock.Mock(return_value={"mark": 0.5})

    def move(self, minutes):
        self.clock.at = (datetime.fromisoformat(NINE) + timedelta(minutes=minutes)).isoformat()

    def serve(self): return self.grader.serve_once(self.function, "AGENT", pause=0)

    def test_it_is_not_done_again(self):
        for _ in range(3):
            self.assertEqual((self.serve(), len(self.grader.work())), (0, 1))
        self.move(63)
        self.gateway.tick(self.clock.now())
        self.assertEqual((self.serve(), self.function.call_count), (0, 1))
        self.assertEqual(self.trainer.course("c")["state"]["course"]["score"], 0.5)

    def test_it_is_refused_in_the_end(self):
        """Nobody hears of it but the client, which then tries again."""
        self.function.side_effect = [{"mark": "good"}, {"mark": 0.7}]
        self.serve(), self.serve()
        self.assertEqual(self.function.call_count, 1)
        self.move(63)
        self.gateway.tick(self.clock.now())
        self.assertEqual((self.serve(), self.function.call_count), (1, 2))
        self.assertEqual(self.function.call_args.args[0].refusal.code, "INVALID_VALUE")
        self.assertEqual(self.trainer.course("c")["state"]["course"]["score"], 0.7)

    def test_serving_other_work_does_not_forget_it(self):
        self.serve()
        self.grader.serve_once(self.function, "SERVICE")
        self.assertEqual((self.serve(), self.function.call_count), (0, 1))


class Following(Case):
    def setUp(self):
        super().setUp()
        self.start(learners=("L1", "L2", "L3"))

    def confirmed(self): return self.store.position("campus-lms")[1]

    def test_every_event_once(self):
        """Also if there are more than fit in one answer."""
        for size in (1, 2, 100):
            with self.subTest(size), unittest.mock.patch.object(lpmn_client, "BATCH", size):
                self.start(f"c{size}", ("L1", "L2", "L3"))
                seen = []
                count = self.lms.follow_once(lambda e: seen.append(e["seq"]))
                self.assertEqual((seen, count), (sorted(set(seen)), len(seen)))
                self.assertEqual((self.confirmed(), self.lms.follow_once(seen.append)), (seen[-1], 0))

    def test_a_function_for_each_type(self):
        """What has no function is confirmed all the same."""
        self.lms.work()[0].complete(ESSAY, by="L1")
        closed = []
        self.assertEqual(self.lms.follow_once({"work.closed": closed.append}), 4)
        self.assertEqual([(e["data"]["reason"], e.work.id, e.work.course) for e in closed], [("COMPLETED", "writeEssay#1", "c")])
        self.assertEqual(self.confirmed(), 4)

    def test_a_function_that_fails(self):
        """Its event comes again, also to a program that has started anew, and those before it do not."""
        def stop_at_2(event):
            if event["seq"] == 2:
                raise KeyError("no such user")
        with self.assertRaises(KeyError):
            self.lms.follow_once(stop_at_2)
        self.assertEqual(self.confirmed(), 1)
        with self.assertRaises(KeyError):
            self.lms.follow_once(stop_at_2)
        seen = []
        self.client("campus-lms").follow_once(lambda e: seen.append(e["seq"]))
        self.assertEqual(seen, [2, 3])

    def test_the_error_of_the_function_is_not_hidden(self):
        """Not even if the events before it cannot be confirmed."""
        def fail_at_2(event):
            if event["seq"] == 2:
                patch = unittest.mock.patch.object(self.gateway, "events", side_effect=RuntimeError)
                patch.start()
                self.addCleanup(patch.stop)
                raise KeyError
        with self.assertRaises(KeyError):
            self.lms.follow_once(fail_at_2)

    def test_work_in_events(self):
        """The same for the three types, though only the first has the whole item."""
        seen = {}
        self.lms.work()[0].contribute(ESSAY, by="L1")
        self.lms.work()[0].complete(by="L1")
        self.lms.follow_once(lambda e: seen.setdefault(e["type"], e))
        self.assertEqual({k: (e.work.course, e.work.id, e.receipt) for k, e in seen.items()},
                         {f"work.{k}": ("c", "writeEssay#1", None) for k in ("opened", "updated", "closed")})
        self.assertEqual((seen["work.opened"].work.title, seen["work.opened"].work.service), ("Write a short essay", None))
        self.assertTrue(self.refused("CLOSED", seen["work.closed"].work.complete, ESSAY, by="L1").ended)
        facts = []
        self.trainer.follow_once({"course.started": facts.append})
        self.assertEqual((facts[0].work, facts[0].receipt), (None, None))

    def test_an_lms(self):
        """Acceptance scenarios 1 and 2: its own names, and submissions that come before their link."""
        self.lms.link_person("L1", "user-1"), self.lms.link_person("L2", "user-2")
        pass_on = lambda n, client=self.lms: client.by_ref(f"essay/{n}").complete(ESSAY, by=Ref(f"user-{n}"), id=f"submission-{n}", occurred_at=NINE)
        receipts = []
        self.assertTrue(pass_on(1).held)
        self.lms.follow_once({"work.opened": lambda e: e.work.link("essay/" + e.work.member[1:]),
                              "command.settled": lambda e: receipts.append(e.receipt)})
        self.assertFalse(pass_on(2).held)
        self.assertTrue(self.refused("CLOSED", lambda: self.lms.by_ref("essay/2").complete(ESSAY, by=Ref("user-2"))).ended)
        self.assertEqual(receipts, [{"command": "submission-1", "status": "ACCEPTED"}])
        self.assertEqual([w.member for w in self.grader.work()], ["L1", "L2"])
        self.assertEqual(pass_on(2)["status"], "ACCEPTED")                     # the LMS delivers again
        self.assertEqual(len(self.grader.work()), 2)

    def test_a_submission_that_nobody_linked_in_time(self):
        self.assertTrue(self.lms.by_ref("lost").complete(ESSAY, by="L1", id="x").held)
        self.clock.at = "2027-01-11T09:10:01Z"
        self.gateway.tick(self.clock.now())
        receipts = []
        self.lms.follow_once({"command.settled": lambda e: receipts.append(e.receipt)})
        self.assertEqual([(r["command"], r["status"], r["code"], r.held) for r in receipts], [("x", "REFUSED", "NOT_OPEN", False)])

    def test_continuously(self):
        """It goes on when the engine cannot be reached, and ends with an error of the function."""
        real, down, seen = self.gateway.events, [True] * 6, []
        def events(*args):
            if down:
                raise RuntimeError(down.pop())
            return real(*args)
        def pause(seconds):
            if seconds == 7 and len(seen) == 3:
                self.start("d")
        def handle(event):
            seen.append(event["course"])
            if event["course"] == "d":
                raise KeyError
        with unittest.mock.patch.object(self.gateway, "events", events), unittest.mock.patch.object(lpmn_client.time, "sleep", pause):
            with self.assertRaises(KeyError):
                self.lms.follow(handle, every=7)
        self.assertEqual((seen, down), (["c"] * 3 + ["d"], []))


class Crash(Exception):
    """The adapter's program ends."""


class SimulatedLms:
    """What an LMS keeps while its adapter comes and goes, for one course."""

    def __init__(self, course: str):
        self.course, self.assignments, self.submissions = course, {}, {}     # by work, and by id
        self.waiting, self.settled = [], {}                                  # not passed on yet; the final receipts

    def assign(self, work: str, user: str) -> str:
        self.assignments.setdefault(work, user)
        return f"{self.course}/{work}/{user}"

    def submit(self, work: str):
        """Every submission has another number of words, so that it is known again in the results."""
        id = f"{self.course}-submission-{len(self.submissions) + 1}"
        self.submissions[id] = {"id": id, "user": self.assignments[work], "ref": self.assign(work, self.assignments[work]),
                                "words": 100 + len(self.submissions)}
        self.waiting.append(id)


class Adapter:
    """The adapter of docs/lpmn-adapters.md §5 with the client. It may crash after creating an assignment and before linking it."""

    def __init__(self, client: Client, lms: SimulatedLms, chance: random.Random):
        self.client, self.lms, self.chance = client, lms, chance

    def follow(self): self.client.follow_once({"work.opened": self.on_opened, "command.settled": self.on_settled})

    def lose_place(self):
        for e in self.client.events(after=0):
            if e["course"] == self.lms.course:
                {"work.opened": self.on_opened, "command.settled": self.on_settled}.get(e["type"], id)(Event(self.client, e))

    def on_opened(self, event: Event):
        if event.work.refs:
            return
        ref = self.lms.assign(event.work.id, event.work.people[event.work.member])
        if self.chance.random() < 0.7:
            raise Crash
        event.work.link(ref)

    def on_settled(self, event: Event): self.lms.settled[event.receipt["command"]] = event.receipt

    def pass_on(self):
        for id in list(self.lms.waiting):
            s = self.lms.submissions[id]
            receipt = self.client.by_ref(s["ref"]).complete({"text": {"words": s["words"], "content": "urn:example:" + id}},
                                                            by=Ref(s["user"]), id=id, occurred_at=NINE)
            if not receipt.held:
                self.lms.settled[id] = receipt
            if self.chance.random() < 0.8:                                   # otherwise the LMS delivers it again
                self.lms.waiting.remove(id)


class Faults(Case):
    """SC-003: answers are lost, commands arrive twice, and adapters start anew, in 100 courses."""
    COURSES, STEPS = 100, 200

    def break_the_connection(self, chance: random.Random):
        """Requests are lost before they arrive or after it, or arrive twice. Returns how often each happened."""
        happened = {"before": 0, "after": 0, "twice": 0}
        def faulty(real):
            def call(*args, **kwargs):
                fault = chance.choice(["before", "after", "twice", *[None] * 5])
                if fault:
                    happened[fault] += 1
                if fault == "before":
                    raise RuntimeError
                answer = real(*args, **kwargs)
                if fault == "after":
                    raise RuntimeError
                return real(*args, **kwargs) if fault == "twice" else answer
            return call
        for name in ("submit", "events", "work"):
            patch = unittest.mock.patch.object(self.gateway, name, faulty(getattr(self.gateway, name)))
            patch.start()
            self.addCleanup(patch.stop)
        return happened

    def until_it_arrives(self, send):
        for _ in range(self.STEPS):
            try:
                return send()
            except Unavailable:
                pass
        self.fail("it never arrived")

    def play(self, course: str, learners, chance: random.Random) -> SimulatedLms:
        """Let each part take steps in any order. An adapter that has no answer or crashes is replaced by a new one."""
        new = lambda name: self.client(name, attempts=2)
        lms, trainer = SimulatedLms(course), new("trainer-console")
        for person in learners:
            self.until_it_arrives(lambda: new("campus-lms").link_person(person, f"user-{person}"))
        self.until_it_arrives(lambda: trainer.start(course, "essayCourse", {"TRAINER": ["T"], "LEARNER": learners}, id=f"start-{course}"))
        adapter, grader = Adapter(new("campus-lms"), lms, chance), new("essay-grader")

        def grade(work):
            if chance.random() < 0.4:
                raise OSError
            return {"mark": work.uses[0]["attributes"]["words"] / 1000}

        def learners_submit():
            done = {s["ref"] for s in lms.submissions.values()}
            for work, user in lms.assignments.items():
                if lms.assign(work, user) not in done and chance.random() < 0.7:
                    lms.submit(work)

        def by_hand():
            for work in trainer.work(course, activity="gradeByHand"):
                work.complete({"handMark": work.uses[0]["attributes"]["words"] / 1000}, by="T")

        steps = [adapter.follow, adapter.pass_on, adapter.lose_place, learners_submit, by_hand, lambda: grader.serve_once(grade, "AGENT", pause=0)]
        for _ in range(self.STEPS):
            try:
                chance.choice(steps)()
            except (Unavailable, Crash):
                adapter.client, grader = new("campus-lms"), new("essay-grader")
            except Refused as e:
                if not e.ended:                                              # another answer to the same work was faster
                    raise
            if self.store.course(course)["status"] == "COMPLETED" and not lms.waiting:
                self.until_it_arrives(adapter.follow)
                return lms
        self.fail(f"{course} does not end")

    def test_every_submission_counts_once(self):
        self.trainer.save_model(MODEL, RULES)
        happened = self.break_the_connection(random.Random(0))
        held = 0
        for n in range(self.COURSES):
            chance = random.Random(n)
            course, learners = f"c{n}", [f"L{i + 1}" for i in range(chance.randint(1, 4))]
            with self.subTest(course):
                lms = self.play(course, learners, chance)
                events = self.store.log(course)
                closed = [(e["cause"], e["data"]["reason"]) for e in events if e["type"] == "work.closed" and e["data"]["work"].startswith("writeEssay")]
                self.assertEqual(sorted(closed), sorted((f"campus-lms/{id}", "COMPLETED") for id in lms.submissions))
                self.assertEqual({id: r["status"] for id, r in lms.settled.items()}, dict.fromkeys(lms.submissions, "ACCEPTED"))
                scores = {f"user-{p}": m["score"] for p, m in self.gateway.course("records", course)["state"]["members"].items() if p != "T"}
                self.assertEqual(scores, {s["user"]: s["words"] / 1000 for s in lms.submissions.values()})
                self.assertEqual(len(lms.submissions), len(learners))
                held += sum(e["type"] == "command.settled" and e["course"] == course for e in self.store.feed("campus-lms", 0))
        self.assertGreater(min(*happened.values(), held), 50, (happened, held))
        check_store(self, self.store)


if __name__ == "__main__":
    unittest.main()
