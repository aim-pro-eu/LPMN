"""Nothing is lost on a restart: the acceptance scenarios of User Story 3 (specs/001-lpmn-execution-engine/spec.md)."""
import multiprocessing
import os
import unittest
import unittest.mock

from support import check_store, store_path
from test_gateway import CONFIG, QUIZ, RETRY, RULES, Case, t
from test_engine import HEAD
import lpmn_engine.engine
from lpmn_config import EngineConfig
from lpmn_gateway import Gateway
from lpmn_store import Store, StoreError


class Restart(Case):
    def setUp(self):
        self.path = store_path(self)

    def open(self, body, *args, **options):
        return super().open(body, *args, store=Store(self.path), **options)

    def restart(self, config=None):
        self.store.close()
        self.store = Store(self.path)
        self.config = config or self.config
        self.g = Gateway(self.config, self.store)
        return self.g

    def seen(self):
        return ({a: self.g.events(a, 0) for a in self.config.adapters}, {a: self.g.work(a) for a in self.config.adapters},
                self.g.course("records", "c"), self.g.next_wakeup)

    def tearDown(self):
        super().tearDown()
        if not self.g.broken:
            check_store(self, self.store)
        self.store.close()

    def test_1_state_work_and_events_are_identical(self):
        self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        self.ok(self.hand_in("q", "09:01:00"))
        before = self.seen()
        self.restart()
        self.assertEqual(self.seen(), before)
        self.ok(self.hand_in("q", "09:02:00"), "REFUSED", "CLOSED")

    def test_2_what_was_accepted_survives_a_kill(self):
        self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        self.store.close()

        def accept_and_die(pipe):
            self.store = Store(self.path)
            self.g = Gateway(self.config, self.store)
            pipe.send(self.hand_in("q", "09:01:00", v=4, id="x"))
            os._exit(9)
        here, there = multiprocessing.get_context("fork").Pipe()
        child = multiprocessing.get_context("fork").Process(target=accept_and_die, args=(there,))
        child.start()
        receipt = here.recv()
        child.join()
        self.assertEqual((child.exitcode, receipt["status"]), (9, "ACCEPTED"))
        self.restart()
        self.assertEqual(self.state("members")["L1"]["n"], 4)

    def test_3_a_command_repeated_after_a_crash_counts_once(self):
        self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        with unittest.mock.patch.object(self.store, "save_course", side_effect=KeyboardInterrupt):       # the program is stopped
            with self.assertRaises(KeyboardInterrupt):
                self.hand_in("q", "09:01:00", v=4, id="x")
        self.restart()
        self.assertEqual(self.state("members")["L1"]["n"], 0)
        for _ in range(2):
            self.ok(self.hand_in("q", "09:01:00", v=4, id="x"))
        self.assertEqual(len([e for e in self.g.events("lms", 0) if e["type"] == "work.closed"]), 1)

    def test_4_a_deadline_that_passed_meanwhile_fires_first(self):
        self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        self.restart()
        self.ok(self.hand_in("q", "11:30:00"), "REFUSED", "CLOSED")           # the limit was 10:00
        closed = [(e["time"], e["cause"]) for e in self.g.events("lms", 0) if e["type"] == "work.closed"]
        self.assertEqual(closed, [(t("10:00:00"), None)] * 2)
        self.assertEqual(self.g.work("console")["items"][0]["openedAt"], t("10:00:00"))

    def test_5_a_course_keeps_its_model_version(self):
        self.open("- { activity: a, type: STUDY, performers: [TRAINER] }")
        second = HEAD + "  - process: main\n    sequence: [ { activity: other, type: STUDY, performers: [TRAINER] } ]"
        self.store.save_model("testModel", second, RULES.replace("activity: a", "activity: other") % "1h", t("09:30:00"), None, [])
        self.restart()
        self.ok(self.start("d", "09:31:00"))
        self.assertEqual([(i["course"], i["activity"]) for i in self.g.work("lms")["items"]], [("c", "a"), ("d", "other")])
        self.assertEqual([(c["course"], c["model"]["version"]) for c in self.g.courses("console")], [("c", 1), ("d", 2)])
        started = [e["data"]["model"] for e in self.g.events("records", 0) if e["type"] == "course.started"]
        self.assertEqual(started, [{"name": "testModel", "version": 1}, {"name": "testModel", "version": 2}])

    def test_6_a_new_engine_changes_only_what_comes_next(self):
        """FR-030: here the new version decides every `if` the other way round."""
        branch = "- if: course.x == 0\n  then: [ { activity: %s, type: STUDY, performers: [TRAINER] } ]\n  else: [ { wait: %s, after: 1h } ]\n"
        self.open(branch % ("a", "w1") + branch % ("b", "w2"), 1, rules=RULES.replace("activity: a", "kind: PERFORM"))
        before, log = self.seen(), self.store.log("c")
        condition = lpmn_engine.engine.Engine.condition
        with unittest.mock.patch.object(lpmn_engine.engine.Engine, "condition", lambda *a: not condition(*a)):
            self.restart()
            self.assertEqual(self.seen(), before)
            self.ok(self.send("lms", "work.complete", "09:10:00", course="c", work={"id": "a#1"}, actor={"id": "T"}))
            after = self.store.log("c")
        self.assertEqual(after[:len(log)], log)
        self.assertEqual([e["data"]["branch"] for e in after if e["type"] == "trace.if_decided"], ["THEN", "ELSE"])

    def test_7_what_cannot_be_stored_is_not_accepted(self):
        self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        self.store.db.execute("PRAGMA query_only = ON")
        with self.assertRaises(StoreError):
            self.hand_in("q", "09:01:00", id="x")
        with self.assertRaises(StoreError):
            self.hand_in("q", "09:01:00", id="x")
        self.restart()
        self.assertEqual(self.state("members")["L1"]["n"], 0)
        self.ok(self.hand_in("q", "09:01:00", id="x"))

    def test_held_commands_and_grace(self):
        self.open(QUIZ, grace="5min", hold="2h")
        self.link("a#1", "q1", "09:00:01")
        self.ok(self.hand_in("q2", "09:00:02", v=6, by="L2", id="early"), "HELD")
        self.restart()
        self.ok(self.link("a#2", "q2", "09:00:03"))
        self.assertEqual(self.settled(), [("early", "ACCEPTED", None)])
        enrol = dict(course="c", data={"person": "L9", "roles": ["LEARNER"]})
        self.ok(self.send("console", "course.enrol", "10:01:00", "e", **enrol), "HELD")
        self.restart()
        self.assertEqual(self.g.next_wakeup, t("10:05:00"))
        self.ok(self.hand_in("q1", "10:02:00", occurred="09:59:00"))          # ends the pause
        self.assertEqual(self.settled("console"), [("e", "ACCEPTED", None)])

    def test_a_new_grace_counts_for_running_courses(self):
        self.open(QUIZ, grace="5min")
        self.assertEqual(self.g.next_wakeup, t("10:05:00"))
        self.restart(EngineConfig(CONFIG % "1min"))
        self.assertEqual(self.g.next_wakeup, t("10:01:00"))

    def test_an_adapter_is_missing(self):
        """It stops the start only if a running course needs it."""
        self.open(QUIZ, 1)
        without = EngineConfig("adapters: { console: { manages: true }, records: { observes: [facts] } }")
        with self.assertRaisesRegex(StoreError, "course c .*lms"):
            self.restart(without)
        self.restart(EngineConfig(CONFIG % "0s"))
        self.g.tick(t("10:00:00"))
        self.ok(self.send("console", "work.complete", "10:01:00", course="c", work={"id": "z#1"}, actor={"id": "T"}))
        self.g.tick(t("12:00:00"))
        self.restart(without)
        self.ok(self.start("d", "12:01:00"), "REFUSED", "INVALID_RULES")
        self.assertEqual(self.g.course("records", "c")["status"], "COMPLETED")

    def test_a_stricter_engine_continues_running_courses(self):
        """Research R4: a stored model is not validated again, except for a new course."""
        self.open("- { activity: a, type: STUDY, performers: [TRAINER] }")
        issue = lpmn_engine.ValidationIssue("12.6", "a new rule", "a", "ERROR", 1, 1)
        with unittest.mock.patch("lpmn_engine.validate.validate", return_value=[issue]):
            self.restart()
            refused = self.ok(self.start("d", "09:00:01"), "REFUSED", "INVALID_MODEL")
            self.assertEqual(refused["details"]["problems"], [issue.as_json()])
            self.ok(self.send("lms", "work.complete", "09:00:02", course="c", work={"id": "a#1"}, actor={"id": "T"}))
        self.assertEqual(self.g.course("records", "c")["status"], "COMPLETED")


class Isolation(Case):
    """FR-013: no course can affect another, not even through a bug of the engine."""

    def broken(self, course):
        tick = lpmn_engine.CourseApi.tick
        submit = lpmn_engine.CourseApi.submit

        def check(api):
            if api.course_id == course:
                raise ZeroDivisionError("of learner L1")
        return (unittest.mock.patch.object(lpmn_engine.CourseApi, "tick", lambda api, at: (check(api), tick(api, at))[1]),
                unittest.mock.patch.object(lpmn_engine.CourseApi, "submit", lambda api, c, at: (check(api), submit(api, c, at))[1]))

    def test_a_bug_at_a_deadline_stops_one_course(self):
        self.open(QUIZ, 1)
        self.ok(self.start("d", "09:00:00"))
        with self.broken("c")[0], self.assertLogs("lpmn") as logs:
            self.g.tick(t("10:00:00"))
            self.g.tick(t("10:00:01"))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("course c has stopped: ZeroDivisionError", logs.output[0])
        self.assertNotIn("L1", logs.output[0])                                # FR-028
        self.assertEqual([(i["course"], i["activity"]) for i in self.g.work("console")["items"]], [("d", "z")])
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            self.send("console", "course.enrol", "10:00:02", course="c", data={})
        self.g = Gateway(self.config, self.store)                             # the bug is corrected
        self.g.tick(t("10:00:03"))
        self.assertEqual([(i["course"], i["openedAt"]) for i in self.g.work("console")["items"]], [(c, t("10:00:00")) for c in "cd"])

    def test_a_bug_in_a_command_changes_nothing(self):
        self.open(QUIZ, 1)
        with self.broken("c")[1], self.assertRaises(ZeroDivisionError):
            self.send("lms", "work.complete", "09:01:00", "x", course="c", work={"id": "a#1"}, actor={"id": "L1"}, data={"outputs": {"v": 3}})
        self.assertEqual(self.ids("lms"), ["a#1"])
        self.ok(self.send("lms", "work.complete", "09:01:00", "x", course="c", work={"id": "a#1"}, actor={"id": "L1"}, data={"outputs": {"v": 3}}))

    def test_a_bug_in_a_held_command_does_not_stop_the_links_of_other_courses(self):
        self.open(QUIZ, 1)
        self.ok(self.start("d", "09:00:00"))
        done = dict(actor={"ref": "user"}, data={"outputs": {"v": 3}})
        self.ok(self.send("lms", "work.complete", "09:00:01", "x", course="c", work={"id": "a#1"}, **done), "HELD")
        with self.broken("c")[1], self.assertLogs("lpmn"):
            self.ok(self.send("lms", "person.link", "09:00:02", data={"person": "L1", "ref": "user"}))
            self.ok(self.send("lms", "work.link", "09:00:03", course="d", work={"id": "a#1"}, data={"ref": "other"}))
            self.ok(self.send("lms", "work.complete", "09:00:04", work={"ref": "other"}, **done))
        self.assertEqual(self.store.command("lms", "x")["state"], "WAITING_FOR_LINK")
        self.g = Gateway(self.config, self.store)                             # the bug is corrected
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None)])


if __name__ == "__main__":
    unittest.main()
