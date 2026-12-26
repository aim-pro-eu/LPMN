"""The engine inside a program (src/engine/lpmn_local.py), and that it answers like a server (spec 004, SC-004)."""
import logging
import pathlib
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone

from support import FIXTURES, MINIMAL, FixedClock, check_store, serving, store_path
import lpmn_client
import lpmn_gateway
from lpmn_client import Refused, RequestError, Unavailable, connect
from lpmn_config import ConfigError, EngineConfig
from lpmn_engine import CourseApi
from lpmn_gateway import MAX_COMMAND, Gateway
from lpmn_local import LocalEngine
from lpmn_store import Store, StoreError

MODEL, CONFIG, RULES = ((FIXTURES / "client" / f"{name}.yaml").read_text() for name in ("essay", "engine", "rules"))
ESSAY = {"text": {"words": 120, "content": "urn:example:1"}}
NINE = "2027-01-11T09:00:00Z"
PEOPLE = {"TRAINER": ["T"], "LEARNER": ["L1"]}
TIMED = """
model: timed
processes:
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..* }
    sequence:
      - { activity: first, type: STUDY, performers: [LEARNER], timeout: 1d, onTimeout: { do: { activity: help, type: STUDY, performers: [TRAINER] } } }
      - { activity: second, type: STUDY, performers: [LEARNER], timeout: 2h, onTimeout: { do: { activity: talk, type: STUDY, performers: [TRAINER] } } }
"""


def moment(text) -> datetime: return datetime.fromisoformat(text)


class Case(unittest.TestCase):
    def engine(self, *args, **kwargs) -> LocalEngine:
        engine = LocalEngine(*args, **kwargs)
        self.addCleanup(engine.close)
        return engine

    def timed(self, **kwargs):
        """An engine with one course, whose first work has a day."""
        engine = self.engine(**{"start": NINE, **kwargs})
        me = engine.client()
        me.save_model(TIMED)
        me.start("c", "timed", PEOPLE)
        return engine, me

    def open(self, client): return [w.activity for w in client.work()]


class Programs(Case):
    def test_a_course_in_memory(self):
        """Without a configuration, a file or rules (US3, scenario 1)."""
        me = self.engine().client()
        self.assertIn("local", me.save_model(MODEL)["rules"])
        me.start("c", "essayCourse", PEOPLE)
        me.work(kind="PERFORM")[0].complete(ESSAY, by="L1")
        self.assertEqual(me.serve_once(lambda work: {"mark": 0.8}, "AGENT"), 1)
        self.assertEqual(me.course("c")["status"], "COMPLETED")
        self.assertEqual(me.follow_once(lambda event: None), len(me.events(after=0)))
        self.assertIn("trace.run_started", {e["type"] for e in me.events(after=0)}, "it observes the trace")

    def test_a_file(self):
        """The course goes on where it was (scenario 2), and a server can take the file over."""
        path = pathlib.Path(store_path(self))
        with LocalEngine(path, start=NINE) as engine:
            me = engine.client()
            me.save_model(TIMED)
            me.start("c", "timed", PEOPLE)
            engine.advance("3h")
        with LocalEngine(path, start=NINE) as engine:
            self.assertEqual(engine.now, moment("2027-01-11T12:00:00Z"), "the later time counts")
            work, = engine.client().work()
            work.complete(by="L1")
        store = Store(str(path))
        self.addCleanup(store.close)
        check_store(self, store)
        server = connect(serving(self, Gateway(EngineConfig("adapters: { local: { observes: [facts] } }"), store),
                                 FixedClock("2027-01-11T12:00:00Z")), "token-of-local")
        self.assertEqual(self.open(server), ["second"])

    def test_what_cannot_be_opened(self):
        path = store_path(self)
        first = self.engine(path)
        with self.assertRaisesRegex(StoreError, "in use"):
            LocalEngine(path)
        first.close()
        with self.assertRaises(ConfigError):
            LocalEngine(path, config="adapters: { a: { sings: true } }")
        with self.assertRaises(ValueError):
            LocalEngine(path, start="yesterday")
        self.engine(path)                                                    # nobody has kept it

    def test_a_course_that_cannot_be_restored_frees_the_file(self):
        path = store_path(self)
        with LocalEngine(path, start=NINE) as engine:
            me = engine.client()
            me.save_model(MINIMAL)
            me.start("c", "minimal", PEOPLE)
        for _ in range(2):
            with self.assertRaisesRegex(StoreError, "cannot be restored"):
                LocalEngine(path, config="adapters: { other: {} }")
        self.engine(path)

    def test_closed(self):
        engine, me = self.timed()
        engine.close()
        engine.close()
        for call in (me.work, lambda: me.enrol("c", "L2", ["LEARNER"]), engine.advance):
            with self.assertRaisesRegex(ValueError, "closed"):
                call()

    def test_adapters(self):
        """Each has its own permissions and work (scenario 4)."""
        engine = self.engine(config=CONFIG, start=NINE)
        for name in (None, "local"):
            with self.assertRaisesRegex(ValueError, "campus-lms"):
                engine.client(name)
        trainer, lms, grader = (engine.client(a) for a in ("trainer-console", "campus-lms", "essay-grader"))
        with self.assertRaises(Refused) as e:
            lms.save_model(MODEL)
        self.assertEqual(e.exception.code, "NOT_ALLOWED")
        trainer.save_model(MODEL, RULES)
        trainer.start("c", "essayCourse", PEOPLE)
        self.assertEqual([self.open(c) for c in (trainer, lms, grader)], [[], ["writeEssay"], []])
        lms.work()[0].complete(ESSAY, by="L1")
        self.assertEqual([self.open(c) for c in (trainer, lms, grader)], [[], [], ["gradeEssay"]])


class Time(Case):
    def test_it_stands_still(self):
        engine, me = self.timed()
        self.assertEqual((engine.now, engine.now.tzinfo), (moment(NINE), timezone.utc))
        self.assertEqual(me.course("c")["now"], NINE)

    def test_of_this_computer(self):
        engine, me = self.timed(start=None)
        before = datetime.now(timezone.utc)
        self.assertLessEqual(before, engine.now)
        self.assertLess(engine.now - before, timedelta(minutes=1))
        ahead = engine.advance("25h")
        self.assertLess(abs(ahead - before - timedelta(hours=25)), timedelta(minutes=1))
        self.assertLess(ahead, engine.now, "it goes on")
        self.assertEqual(self.open(me), ["help"])

    def test_of_this_computer_with_a_file(self):
        """What was ahead when it was closed stays ahead, and still goes on."""
        path = store_path(self)
        with LocalEngine(path) as engine:
            ahead = engine.advance("2d")
        now = self.engine(path).now
        self.assertLessEqual(ahead, now)
        self.assertLess(now - ahead, timedelta(minutes=1))

    def test_advance(self):
        engine, me = self.timed()
        for to, now, work in (("30min", "2027-01-11T09:30:00Z", "first"),
                              (timedelta(minutes=30), "2027-01-11T10:00:00Z", "first"),
                              (moment("2027-01-11T12:00:00+01:00"), "2027-01-11T11:00:00Z", "first"),
                              ("2027-01-11T12:00:00Z", "2027-01-11T12:00:00Z", "first"),
                              (None, "2027-01-12T09:00:00Z", "help"),
                              (None, "2027-01-12T09:00:00Z", "help"),        # nothing is due
                              ("0s", "2027-01-12T09:00:00Z", "help")):
            with self.subTest(to=to):
                self.assertEqual(engine.advance(to), moment(now))
                self.assertEqual((engine.now, self.open(me)), (moment(now), [work]))
        me.work()[0].complete(by="T")
        self.assertEqual(engine.advance(), moment("2027-01-12T11:00:00Z"), "the time of the second work began when it opened")

    def test_not_back(self):
        engine, me = self.timed()
        before = me.course("c"), me.events(after=0)
        for to in ("2027-01-11T08:59:59Z", timedelta(seconds=-1), moment(NINE) - timedelta(1), "soon", "-1d",
                   datetime(2028, 1, 1), "9999999w", "99999999999999w"):
            with self.subTest(to=to), self.assertRaises(ValueError):
                engine.advance(to)
        self.assertEqual((engine.now, (me.course("c"), me.events(after=0))), (moment(NINE), before))

    def test_due_before_every_operation(self):
        """The time of the computer passes a deadline while the program does something else (FR-013)."""
        for name, ask in (("query", lambda me, work: self.assertEqual(self.open(me), ["help"])),
                          ("command", lambda me, work: self.assertRaises(Refused, work.complete, by="L1"))):
            with self.subTest(name):
                engine, me = self.timed()
                work, = me.work()
                engine._at += timedelta(days=1)
                ask(me, work)

    def test_a_held_command(self):
        """It is refused when its time is over, as the next moment at which something happens."""
        rules = "course: main\nroutes: [ { to: local, holdEarly: 1h } ]"
        engine = self.engine(start=NINE)
        me = engine.client()
        me.save_model(MODEL, rules)
        me.start("c", "essayCourse", PEOPLE)
        self.assertTrue(me.by_ref("w1").complete(ESSAY, by="L1", id="early").held)
        self.assertEqual(engine.advance(), moment("2027-01-11T10:00:00Z"))
        settled = []
        me.follow_once({"command.settled": lambda event: settled.append(event.receipt)})
        self.assertEqual([(r["command"], r["status"]) for r in settled], [("early", "REFUSED")])


class LikeAServer(Case):
    """The same program gives the same in both, with the same ids and times (FR-015)."""

    def both(self, config, program):
        """`program` gets a function that gives the client of an adapter. What it returns, locally and over HTTP."""
        store = Store()
        self.addCleanup(store.close)
        self.gateway = Gateway(EngineConfig(config), store)
        self.local = self.engine(config=config, start=NINE)
        url = serving(self, self.gateway, FixedClock(NINE))
        pauses = unittest.mock.patch.object(lpmn_client, "PAUSES", (0,))
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        with pauses:
            return [program(client) for client in (self.local.client, lambda a: connect(url, f"token-of-{a}"))]

    def raised(self, call):
        with self.assertRaises((Refused, RequestError, Unavailable)) as e:
            call()
        e = e.exception
        return type(e), getattr(e, "status", None), getattr(e, "code", None), getattr(e, "command_id", None), \
            None if isinstance(e, Unavailable) else str(e)

    def test_errors(self):
        def program(client):
            trainer, lms = client("trainer-console"), client("campus-lms")
            trainer.save_model(MODEL, RULES, id="m")
            trainer.start("c", "essayCourse", PEOPLE, id="s")
            work, = lms.work()
            return [self.raised(call) for call in (
                lambda: work.complete(by="L1", id="1"), lambda: lms.start("d", "essayCourse", PEOPLE, id="2"),
                lambda: lms.events(after=99), lambda: lms.events(after=-1), lambda: lms.events(limit="x"), lambda: lms.events(after=10**20),
                lms.courses, lms.models, lambda: lms.course("c"), lambda: trainer.course("d"), lambda: trainer.course("a/b"),
                lambda: trainer.course(""), lambda: trainer.model("d"), lambda: trainer.model("essayCourse", 7),
                lambda: trainer.model("essayCourse", -7))] + [lms.work(course="").seq, len(lms.work(course="")), len(lms.work(course="d"))]
        local, http = self.both(CONFIG, program)
        self.assertEqual(local, http)
        self.assertEqual([e[:3] for e in local[:15]], [
            (Refused, None, "INCOMPLETE"), (Refused, None, "NOT_ALLOWED"), *[(RequestError, 400, None)] * 4,
            *[(RequestError, 403, "NOT_ALLOWED")] * 3, *[(RequestError, 404, "NOT_STARTED")] * 3,
            *[(RequestError, 404, "UNKNOWN_MODEL")] * 2, (RequestError, 400, None)])

    def test_values_that_are_not_json(self):
        def program(client):
            errors = []
            for value in (float("nan"), object()):
                with self.assertRaises((ValueError, TypeError)) as e:
                    client("trainer-console").start("c", "m", {}, inputs={"x": value})
                errors.append(type(e.exception))
            return errors
        self.assertEqual(*self.both(CONFIG, program))

    def test_too_long(self):
        """Not compared: a server may close the connection before the client has sent everything."""
        me = self.engine().client()
        self.assertEqual(self.raised(lambda: me.save_model("#" * MAX_COMMAND))[:2], (RequestError, 413))
        self.assertEqual(me.models(), [])

    def test_an_error_of_the_engine(self):
        """It stops the course, and its message, which may have someone's data, is not passed on."""
        def program(client):
            trainer, lms = client("trainer-console"), client("campus-lms")
            trainer.save_model(MODEL, RULES)
            trainer.start("c", "essayCourse", PEOPLE)
            work, = lms.work()
            with unittest.mock.patch.object(CourseApi, "submit", side_effect=KeyError("the essay of L1")):
                with self.assertRaises(Unavailable) as e:
                    work.complete(ESSAY, by="L1", id="x")
            self.assertNotIn("essay of", str(e.exception))
            self.assertEqual(e.exception.command_id, "x")
            return work.complete(ESSAY, by="L1", id="x")                     # nothing of it was stored
        self.assertEqual(*self.both(CONFIG, program))

    def test_the_store_fails(self):
        engine, me = self.timed()
        engine._gateway._store.db.execute("PRAGMA query_only = ON")
        for _ in range(2):
            self.assertEqual(self.raised(lambda: me.enrol("c", "L2", ["LEARNER"], id="x"))[::3], (Unavailable, "x"))


SIMULATED = """
adapters:
  lms:     { grace: 2min }
  console: { authors: true, manages: true }
  records: { observes: [facts, trace] }
"""


class Scenarios(Case):
    """SC-004: the courses of the simulator, given to a local engine and to a server."""

    def recorded(self, scenario, seed):
        """What the simulator sends in one course: adapter, command, time and receipt; and the rules it made."""
        import simulate                                                      # it changes the gateway, so not for all tests
        sent, rules = [], []

        class Recording(Gateway):
            def __init__(self, config, store):
                super().__init__(config, store)
                rules[:] = [store.model(m["name"])["rules"] for m in store.models()]

            def submit(self, adapter, command, at):
                receipt = super().submit(adapter, command, at)
                sent.append((adapter, command, at, receipt))
                return receipt

        with unittest.mock.patch.object(simulate, "Gateway", Recording):
            self.assertEqual(simulate.play(scenario, simulate.SCENARIOS[scenario].read_text(), seed)[0], "COMPLETED")
        return simulate.SCENARIOS[scenario].read_text(), rules[0], sent

    def replay(self, client, move, model, rules, sent):
        """The receipts, and all that can be asked at the end."""
        clients = {a: client(a) for a in ("lms", "console", "records")}
        clients["console"].save_model(model, rules, id="model")
        receipts = []
        for adapter, command, at, _ in sent:
            move(at)
            try:
                receipts.append(dict(clients[adapter].send(**command)))
            except Refused as e:
                receipts.append(e.receipt)
        move("2099-01-01T00:00:00Z")                                         # all that was held is settled
        console, records = clients["console"], clients["records"]
        course, = console.courses()
        return receipts, {"events": {a: c.events(after=0) for a, c in clients.items()}, "work": [list(c.work()) for c in clients.values()],
                          "courses": course, "course": records.course(course["course"]), "models": console.models()}

    def test_the_same_locally_and_over_http(self):
        for scenario in ("SCN01", "SCN02", "SCN03", "SCN04", "SCN05", "SCN06", "ADAPTIVE"):
            with self.subTest(scenario):
                model, rules, sent = self.recorded(scenario, 1)
                self.assertGreater(len(sent), 20)
                store, clock = Store(), FixedClock(NINE)
                self.addCleanup(store.close)
                with unittest.mock.patch.object(lpmn_gateway, "CourseApi", CourseApi):     # not the one of the simulator
                    gateway = Gateway(EngineConfig(SIMULATED), store)
                    url = serving(self, gateway, clock)

                    def move(at):
                        """The server's own thread does this twice a second, which is too slow here."""
                        clock.at = at
                        gateway.tick(at)

                    engine = self.engine(config=SIMULATED, start=NINE)
                    local = self.replay(engine.client, engine.advance, model, rules, sent)
                    http = self.replay(lambda a: connect(url, f"token-of-{a}"), move, model, rules, sent)
                self.assertEqual(local[0], [receipt for *_, receipt in sent], "not what the simulator got")
                self.assertEqual(local[0], http[0])
                self.assertEqual(local[1], http[1])
                self.assertEqual(local[1]["course"]["status"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
