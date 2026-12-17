"""The gateway of docs/lpmn-api.md. Run: python3 -m unittest discover -s src/engine/tests"""
import json
import pathlib
import random
import re
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from lpmn_engine import Refused                                             # noqa: E402
from lpmn_engine.model import load_yaml                                     # noqa: E402
from lpmn_gateway import FileStore, Gateway, MemoryStore                    # noqa: E402
from test_engine import FRAGMENT, HEAD, SOLO                                # noqa: E402

DEPLOY = """
course: main
adapters:
  lms:     { grace: %s }
  console: { manages: true }
  records: { observes: [facts] }
  debug:   { observes: [trace] }
routes:
  - { activity: a, to: lms, holdEarly: %s }
  - { kind: SERVICE, to: lms }
  - { kind: GENERATE, to: lms }
  - { to: console }
"""
QUIZ = f"""
- forEach: people(LEARNER)
  completion: {{ timeout: 1h }}
  activity: a
  {SOLO}
  outputs: [ {{ name: v, type: Int }} ]
  effects: [ member.n = $output.v ]
- {{ activity: z, type: STUDY, performers: [TRAINER] }}
- {{ wait: w, after: 1h }}
"""
QUIZ = QUIZ.replace(f"  {SOLO}", "  type: STUDY\n  performers: { LEARNER: member }")
RETRY = """
- activity: a
  type: STUDY
  performers: [LEARNER]
  timeout: 1h
  outputs: [ { name: v, type: Int, ensure: $output.v > 3 } ]
  effects: [ course.x = $output.v ]
  onError:   { jumpTo: a, maxAttempts: 5 }
  onTimeout: { jumpTo: a, maxAttempts: 5 }
"""


def t(clock): return f"2027-01-11T{clock}Z"


class Case(unittest.TestCase):
    def open(self, body, learners=2, grace="0s", hold="10min", store=None, start=True, deploy=DEPLOY):
        body = "\n".join("      " + line for line in body.strip("\n").splitlines())
        self.files = (HEAD + "  - process: main\n    sequence:\n" + body, deploy % (grace, hold))
        self.store, self.n = store or MemoryStore(), 0
        self.g = Gateway(*self.files, self.store)
        if start:
            self.ok(self.send("console", "course.start", "09:00:00", course="c", data={"people": {
                "TRAINER": ["T"], "LEARNER": [f"L{i + 1}" for i in range(learners)]}}))
        return self.g

    def send(self, adapter, type_, at, id=None, **rest):
        self.n += 1
        return self.g.submit(adapter, {"id": id or f"{adapter}{self.n}", "type": type_, **rest}, t(at))

    def ok(self, r, status="ACCEPTED", code=None):
        self.assertEqual((r["status"], r.get("code")), (status, code), r)
        return r

    def link(self, work, ref, at, adapter="lms"):
        return self.send(adapter, "work.link", at, course="c", work={"id": work}, data={"ref": ref})

    def hand_in(self, ref, at, v=5, by="L1", occurred=None, id=None):
        more = {"occurredAt": t(occurred)} if occurred else {}
        return self.send("lms", "work.complete", at, id, work={"ref": ref}, actor={"id": by}, data={"outputs": {"v": v}}, **more)

    def settled(self, adapter="lms"):
        return [(e["data"]["receipt"]["command"], e["data"]["receipt"]["status"], e["data"]["receipt"].get("code"))
                for e in self.g.events(adapter, 0) if e["type"] == "command.settled"]

    def ids(self, adapter): return [i["id"] for i in self.g.work(adapter)["items"]]

    def state(self, kind="course"): return self.g.course("records", "c")["state"][kind]

    def tearDown(self):
        """Whatever a test did, its store gives the same gateway, however often the clock was read."""
        if getattr(self, "g", None) and isinstance(self.store, MemoryStore) and not self.g._broken:
            for entries in (self.store.entries, [e for e in self.store.entries if "tick" not in e]):
                again = Gateway(*self.files, MemoryStore(entries))
                again.tick(self.g.now.isoformat()) if self.g.now else None
                for a in self.g.deployment.adapters:
                    self.assertEqual(again.events(a, 0), self.g.events(a, 0))
                    self.assertEqual(again.work(a), self.g.work(a))
                self.assertEqual(again.next_wakeup, self.g.next_wakeup)


class References(Case):
    def test_link_then_answer(self):
        self.open(QUIZ)
        self.ok(self.send("lms", "person.link", "09:00:01", data={"person": "L1", "ref": "user-7"}))
        self.ok(self.link("a#1", "q/7", "09:00:02"))
        item = self.g.events("lms", 0)[0]["data"]["work"]
        self.assertEqual((item["id"], item["refs"], item["people"]), ("a#1", ["q/7"], {"L1": "user-7"}))
        self.assertEqual(self.g.work("lms")["items"][0]["refs"], ["q/7"])
        self.ok(self.send("lms", "work.complete", "09:05:00", "e1", work={"ref": "q/7"}, actor={"ref": "user-7"}, data={"outputs": {"v": 4}}))
        self.assertEqual(self.state("members")["L1"]["n"], 4)
        closed = [e for e in self.g.events("lms", 0) if e["type"] == "work.closed"]
        self.assertEqual([(e["cause"], e["data"]["work"]) for e in closed], [("lms/e1", "a#1")])
        self.ok(self.hand_in("q/7", "09:06:00"), "REFUSED", "CLOSED")

    def test_an_early_command_waits_for_its_link(self):
        self.open(QUIZ)
        r = self.ok(self.hand_in("q", "09:00:01", v=1, id="x"), "HELD")
        self.assertEqual(r["until"], t("09:10:01"))
        self.ok(self.hand_in("q", "09:00:02", v=1, id="x"), "HELD")           # delivered twice
        self.ok(self.hand_in("q", "09:00:03", v=2, id="y"), "HELD")
        self.ok(self.link("a#1", "q", "09:01:00"))
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None), ("y", "REFUSED", "CLOSED")])
        self.ok(self.hand_in("q", "09:02:00", v=1, id="x"))                   # the current receipt
        self.assertEqual(self.state("members")["L1"]["n"], 1)

    def test_it_also_waits_for_the_person(self):
        self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        c = dict(work={"ref": "q"}, actor={"ref": "u"}, data={"outputs": {"v": 1}})
        self.ok(self.send("lms", "work.complete", "09:00:02", "x", **c), "HELD")
        self.ok(self.send("lms", "person.link", "09:00:03", data={"person": "L1", "ref": "u"}))
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None)])
        self.ok(self.send("lms", "person.link", "09:00:04", data={"person": "L1", "ref": "u"}))
        self.ok(self.send("lms", "person.link", "09:00:04", data={"person": "L2", "ref": "u"}), "REFUSED", "REF_IN_USE")

    def test_it_expires(self):
        self.open(QUIZ)
        self.ok(self.hand_in("never", "09:00:01", id="x"), "HELD")
        self.assertEqual(self.g.next_wakeup, t("09:10:01"))
        self.g.tick(t("09:30:00"))
        e = self.g.events("lms", 0)[-1]
        self.assertEqual((self.settled(), e["time"], e["cause"]), ([("x", "REFUSED", "NOT_OPEN")], t("09:10:01"), None))

    def test_the_time_to_hold_is_that_of_the_route(self):
        """The reference alone does not tell the route, so the longest time of the adapter counts
        until the link shows which one applies."""
        body = QUIZ + "- { activity: s, invokes: lms, with: { sent: 1 } }"
        self.open(body, 1, hold="7d")
        self.assertEqual(self.ok(self.hand_in("q", "09:00:01", id="x"), "HELD")["until"], "2027-01-18T09:00:01Z")
        self.ok(self.send("lms", "work.complete", "09:00:01", "y", work={"ref": "job"}, data={"outputs": {"receipt": 1}}), "HELD")
        self.ok(self.link("a#1", "q", "09:30:00"))
        self.send("console", "work.complete", "09:31:00", course="c", work={"id": "z#1"}, actor={"id": "T"})
        self.g.tick(t("10:31:00"))
        self.ok(self.link("s#1", "job", "10:31:01"))
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None), ("y", "REFUSED", "NOT_OPEN")])
        self.assertEqual(self.ids("lms"), ["s#1"])

    def test_no_holding(self):
        self.open(QUIZ, hold="0s", deploy=DEPLOY.replace("to: lms }", "to: lms, holdEarly: 0s }"))
        self.ok(self.hand_in("q", "09:00:01"), "REFUSED", "NOT_OPEN")

    def test_one_open_item_per_reference(self):
        self.open(QUIZ)
        self.ok(self.link("a#1", "q", "09:00:01"))
        self.ok(self.link("a#1", "q", "09:00:02"))
        self.ok(self.link("a#1", "also", "09:00:02"))
        self.ok(self.link("a#2", "q", "09:00:03"), "REFUSED", "REF_IN_USE")
        self.assertEqual([i["refs"] for i in self.g.work("lms")["items"]], [["q", "also"], []])
        self.ok(self.link("a#9", "r", "09:00:04"), "REFUSED", "NOT_OPEN")

    def test_references_are_private(self):
        self.open(QUIZ + "- { activity: s, invokes: lms, with: { sent: 1 } }", 1)
        self.link("a#1", "q", "09:00:01")
        self.ok(self.send("console", "work.complete", "09:00:02", work={"ref": "q"}, actor={"id": "L1"}), "HELD")
        self.assertEqual(self.ids("lms"), ["a#1"])


class Attempts(Case):
    def test_an_old_event_does_not_count_for_the_next_attempt(self):
        self.open(RETRY, 1)
        self.link("a#1", "q", "09:00:01")
        self.ok(self.hand_in("q", "09:10:00", v=1))                           # wrong: a#2 opens
        self.ok(self.link("a#2", "q", "09:10:05"))
        self.ok(self.hand_in("q", "09:11:00", v=9, occurred="09:09:00"), "REFUSED", "STALE")
        self.assertEqual((self.ids("lms"), self.state()["x"]), (["a#2"], 0))
        self.ok(self.hand_in("q", "09:12:00", v=8, occurred="09:11:30"))
        self.assertEqual(self.state()["x"], 8)

    def test_a_first_link_accepts_what_happened_before_the_work_opened(self):
        self.open(RETRY, 1)
        self.ok(self.hand_in("q", "09:00:01", occurred="08:00:00", id="x"), "HELD")
        self.link("a#1", "q", "09:00:02")
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None)])

    def test_the_next_attempt_before_its_link(self):
        """The learner is faster than the adapter: the work is kept, not refused as closed."""
        self.open(RETRY, 1)
        self.link("a#1", "q", "09:00:01")
        self.ok(self.hand_in("q", "09:10:00", v=1))
        self.ok(self.hand_in("q", "09:10:01", v=9, occurred="09:09:59", id="old"), "REFUSED", "CLOSED")
        self.ok(self.hand_in("q", "09:10:02", v=7, id="new"), "HELD")
        self.ok(self.link("a#2", "q", "09:10:03"))
        self.assertEqual((self.settled(), self.state()["x"]), ([("new", "ACCEPTED", None)], 7))

    def test_the_next_attempt_gets_another_reference(self):
        self.open(RETRY, 1)
        self.link("a#1", "q1", "09:00:01")
        self.hand_in("q1", "09:10:00", v=1)
        self.ok(self.hand_in("q1", "09:10:02", v=7, id="x"), "HELD")
        self.link("a#2", "q2", "09:10:03")
        self.assertEqual((self.settled(), self.ids("lms")), ([("x", "REFUSED", "CLOSED")], ["a#2"]))


class Grace(Case):
    def links(self):
        self.link("a#1", "q1", "09:00:01")
        self.link("a#2", "q2", "09:00:01")

    def test_without_grace_arrival_decides(self):
        self.open(QUIZ)
        self.links()
        self.ok(self.hand_in("q1", "10:00:00", occurred="09:59:00"), "REFUSED", "CLOSED")

    def test_grace(self):
        self.open(QUIZ, grace="5min")
        self.links()
        self.assertEqual(self.g.next_wakeup, t("10:05:00"))
        self.ok(self.hand_in("q2", "10:01:00", v=6, by="L2", occurred="10:00:30", id="late"), "HELD")
        self.ok(self.hand_in("q1", "10:02:00", v=5, occurred="09:59:00", id="ontime"))
        self.assertEqual(self.ids("console"), [])                             # the course still waits
        self.g.tick(t("10:05:00"))
        self.assertEqual(self.settled(), [("late", "REFUSED", "CLOSED")])
        self.assertEqual([self.state("members")[p]["n"] for p in ("L1", "L2")], [5, 0])
        self.assertEqual(self.g.work("console")["items"][0]["openedAt"], t("10:00:00"))

    def test_the_pause_ends_when_nothing_is_left_to_wait_for(self):
        self.open(QUIZ, 1, grace="5min")
        self.link("a#1", "q1", "09:00:01")
        enrol = dict(course="c", data={"person": "L9", "roles": ["LEARNER"]})
        self.ok(self.send("console", "course.enrol", "10:01:00", "e", **enrol), "HELD")
        self.ok(self.hand_in("q1", "10:02:00", occurred="09:59:00"))
        self.assertEqual((self.settled("console"), self.ids("console")), ([("e", "ACCEPTED", None)], ["z#1"]))

    def test_too_late_for_the_grace(self):
        self.open(QUIZ, grace="5min")
        self.links()
        self.ok(self.hand_in("q1", "10:05:00", occurred="09:59:00"), "REFUSED", "CLOSED")

    def test_grace_is_only_for_the_work_of_that_adapter(self):
        self.open("- { activity: z, type: STUDY, performers: [TRAINER], timeout: 1h }", grace="5min",
                  deploy=DEPLOY.replace("{ activity: a, to: lms, holdEarly: %s }", "{ kind: AGENT, to: lms, holdEarly: %s }"))
        self.assertEqual(self.g.next_wakeup, t("10:00:00"))

    def test_a_late_command_may_be_for_the_next_attempt(self):
        self.open(RETRY, 1, grace="5min")
        self.link("a#1", "q", "09:00:01")
        self.ok(self.hand_in("q", "10:01:00", v=9, occurred="10:00:30", id="x"), "HELD")
        self.g.tick(t("10:05:00"))                                            # a#1 timed out, a#2 is open
        self.assertEqual(self.settled(), [])
        self.link("a#2", "q", "10:05:10")
        self.assertEqual((self.settled(), self.state()["x"]), ([("x", "ACCEPTED", None)], 9))

    def test_courses_do_not_wait_for_each_other(self):
        self.open(QUIZ, 1, grace="5min")
        self.ok(self.send("console", "course.start", "09:30:00", course="d", data={"people": {"TRAINER": ["T"], "LEARNER": ["L1"]}}))
        self.ok(self.send("lms", "work.complete", "10:01:00", course="d", work={"id": "a#1"}, actor={"id": "L1"}, data={"outputs": {"v": 1}}))
        self.assertEqual([(i["course"], i["id"]) for i in self.g.work("lms")["items"]], [("c", "a#1")])
        self.assertEqual(self.g.work("lms", course="d")["items"], [])


class Permissions(Case):
    def test_only_routed_work(self):
        self.open(QUIZ)
        c = dict(course="c", work={"id": "a#1"}, actor={"id": "L1"}, data={"outputs": {"v": 1}})
        self.ok(self.send("console", "work.complete", "09:00:01", **c), "REFUSED", "NOT_ALLOWED")
        self.ok(self.link("a#1", "q", "09:00:01", adapter="console"), "REFUSED", "NOT_ALLOWED")
        self.assertEqual((self.ids("console"), self.ids("records"), self.ids("lms")), ([], [], ["a#1", "a#2"]))
        self.ok(self.send("lms", "work.complete", "09:00:02", **{**c, "actor": {"id": "T"}}), "REFUSED", "NOT_ALLOWED")

    def test_only_managers_start_and_enrol(self):
        self.open(QUIZ)
        for type_ in ("course.start", "course.enrol"):
            self.ok(self.send("lms", type_, "09:00:01", course="d", data={}), "REFUSED", "NOT_ALLOWED")

    def test_what_a_start_needs(self):
        self.open(QUIZ)
        about = self.g.about("console")
        self.assertEqual(about["roles"], {r: {"min": 0, "max": None} for r in ("TRAINER", "LEARNER")})   # none declared
        self.assertEqual({k: (a["type"], a["required"]) for k, a in about["members"].items()}, {"vip": ("Bool", False)})
        for ask in (self.g.about, self.g.courses):
            with self.assertRaises(Refused):
                ask("lms")

    def test_who_sees_what(self):
        self.open(RETRY, 1)
        self.send("lms", "work.complete", "09:01:00", course="c", work={"id": "a#1"}, actor={"id": "L1"}, data={"outputs": {"v": 9}})
        kinds = {a: {e["type"].split(".")[0] for e in self.g.events(a, 0)} for a in self.g.deployment.adapters}
        self.assertEqual(kinds, {"lms": {"work"}, "console": set(), "records": {"course", "state"}, "debug": {"trace"}})
        with self.assertRaises(Refused):
            self.g.course("lms", "c")
        with self.assertRaises(ValueError):
            self.g.events("stranger")


class Commands(Case):
    def test_ids_belong_to_an_adapter(self):
        self.open(QUIZ)
        self.ok(self.link("a#1", "q", "09:00:01"))
        self.ok(self.hand_in("q", "09:00:02", v=1, id="same"))
        self.ok(self.hand_in("q", "09:00:02", v=2, id="same"), "REFUSED", "ID_REUSED")
        self.ok(self.send("console", "person.link", "09:00:03", "same", data={"person": "T", "ref": "t"}))

    def test_courses(self):
        self.open(QUIZ, start=False)
        self.ok(self.link("a#1", "q", "09:00:00"), "REFUSED", "NOT_STARTED")
        bad = dict(course="c", data={"people": {"BOSS": ["T"]}})
        self.assertEqual(self.send("console", "course.start", "09:00:00", **bad)["status"], "REFUSED")
        good = dict(course="c", data={"people": {"TRAINER": ["T"], "LEARNER": ["L1"]}})
        self.ok(self.send("console", "course.start", "09:00:00", **good))     # nothing is left of the first
        self.ok(self.send("console", "course.start", "09:00:00", **good), "REFUSED", "ALREADY_STARTED")

    def test_malformed_commands(self):
        self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        junk = [None, 1, "x", "c", [], {}, {"id": 3}, {"id": "a#1"}, {"ref": "q"}, {"ref": ""}, {"id": "a#1", "ref": "q"},
                {"outputs": None}, {"outputs": {"v": {}}}, {"ref": "z", "person": 1}, t("09:00:00"), "yesterday", {"people": []}]
        rng, before = random.Random(2), (self.g.work("lms"), self.state())
        for n in range(3000):
            c = {"id": f"j{n}", "type": rng.choice(["work.complete", "work.contribute", "work.fail", "course.start", "course.enrol", "nope", 7, []])}
            for key in ("work", "actor", "data", "course", "occurredAt"):
                if rng.random() < 0.6:
                    c[key] = rng.choice(junk)
            r = self.g.submit(rng.choice(["lms", "console"]), c, t("09:00:02"))
            refs = [c.get(k) for k in ("work", "actor") if isinstance(c.get(k), dict) and c[k].get("ref")]
            self.assertIn(r["status"], ("REFUSED", "HELD") if refs else ("REFUSED",), c)   # a reference may get its link
        self.g.tick(t("09:30:00"))
        self.assertNotIn("ACCEPTED", [s for a in ("lms", "console") for _, s, _ in self.settled(a)])
        self.assertEqual((self.g.work("lms"), self.state()), before)
        for c in (None, [], {}, {"id": ""}, {"id": "n", "type": float("nan")}):
            self.ok(self.g.submit("lms", c, t("09:30:00")), "REFUSED", "INVALID_COMMAND")
        for extra in ({"occurredAt": "soon"}, {"when": 1}):
            self.ok(self.send("lms", "work.complete", "09:00:02", work={"ref": "q"}, **extra), "REFUSED", "INVALID_COMMAND")

    def test_generated_fragments(self):
        notation = (HERE.parents[3] / "docs/lpmn-notation.md").read_text()
        text = next(b for b in re.findall(r"```yaml\n(.*?)```", notation, re.S) if b.startswith("model: sqlCourse"))
        g = Gateway(text, "course: introSql\nadapters: { tutor: {}, console: { manages: true } }\n"
                          "routes: [ { kind: GENERATE, to: tutor }, { to: console } ]")
        send = lambda a, id, type_, **c: self.ok(g.submit(a, {"id": id, "type": type_, "course": "c", **c}, t("09:00:00")))
        send("console", "1", "course.start", data={"people": {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}, "members": {p: {"priorSql": True} for p in ("T", "L1", "L2")}})
        send("console", "2", "work.complete", work={"id": "lecture#1"}, actor={"id": "T"})
        self.assertEqual([i["kind"] for i in g.work("tutor")["items"]], ["GENERATE"] * 2)
        send("tutor", "3", "work.complete", work={"id": "practice#1/1"}, data={"outputs": {"process": load_yaml(FRAGMENT.replace("%d", "1"))}})
        self.assertIn("solve_1", [i["activity"] for i in g.work("console")["items"]])
        with self.assertRaisesRegex(ValueError, "generated fragments"):
            Gateway(text, "course: introSql\nadapters: { x: {} }\nroutes: [ { kind: GENERATE, to: x }, { activity: lecture, to: x } ]")


class DeploymentFile(Case):
    def test_problems_are_reported_together(self):
        deploy = DEPLOY + "completion: { default: BOSS }\n"
        with self.assertRaisesRegex(ValueError, "BOSS"):
            self.open(QUIZ, deploy=deploy)
        bad = """
course: nope
adapters: { "a/b": {}, x: { grace: soon, observes: [all], manages: 1, colour: red } }
routes: [ { activity: zz, to: y }, { kind: PERFORM, activity: a, to: x, holdEarly: 3 } ]
"""
        with self.assertRaises(ValueError) as e:
            Gateway(HEAD + "  - process: main\n    sequence: [ { activity: a, type: STUDY, performers: [TRAINER] }, { name: pick, choice: { Y: [], N: [] }, by: people(TRAINER) } ]", bad)
        for part in ("'nope'", "'a/b'", "'soon'", "x.observes", "x.manages", "colour", "'zz'", "'y'", "holdEarly: 3", "no route for CHOOSE pick"):
            self.assertIn(part, str(e.exception))
        for text in ("", "[]", "course: main", "course: main\nroutes: 3\nadapters: [x]"):
            with self.assertRaises(ValueError):
                Gateway(self.files[0], text)

    def test_the_one_in_the_document_fits_scn01(self):
        root = HERE.parents[3]
        blocks = re.findall(r"```yaml\n(.*?)```", (root / "docs/lpmn-api.md").read_text(), re.S)
        Gateway((root / "docs/examples/SCN01-lpmn.yaml").read_text(), next(b for b in blocks if "adapters:" in b))


class Storage(Case):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = pathlib.Path(self.dir.name) / "courses.jsonl"

    def test_restart(self):
        g = self.open(QUIZ, grace="5min", store=FileStore(self.path))
        self.ok(self.hand_in("q1", "09:00:01", v=3, id="x"), "HELD")
        self.assertEqual([e["seq"] for e in g.events("lms")], [1, 2])
        g.events("lms", 1)
        with self.assertRaisesRegex(RuntimeError, "in use"):
            FileStore(self.path)
        before = g.events("lms", 0)
        g.close()
        with open(self.path, "ab") as f:
            f.write(b'{"adapter": "lms", "comm')                             # it crashed while writing
        self.g = g = Gateway(*self.files, FileStore(self.path))
        self.assertEqual((g.events("lms", 0), [e["seq"] for e in g.events("lms")]), (before, [2]))
        self.ok(self.link("a#1", "q1", "09:01:00"))
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None)])
        g.close()
        self.g = Gateway(*self.files, FileStore(self.path))
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None)])
        self.g.close()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        store = FileStore(self.path)
        with self.assertRaisesRegex(ValueError, "another model"):
            Gateway(self.files[0], self.files[1] + "\n# changed", store)
        store.close()

    def test_a_failed_write_stops_the_gateway(self):
        """The adapter gets no receipt, sends the command again, and it is applied once."""
        g, entries = self.open(QUIZ), self.store.entries
        self.link("a#1", "q", "09:00:01")
        def full(entry): raise OSError("disk full")
        self.store.append = full
        with self.assertRaises(OSError):
            self.hand_in("q", "09:00:02", id="x")
        with self.assertRaisesRegex(RuntimeError, "open the gateway again"):
            g.events("lms", 0)
        self.store = MemoryStore(entries)
        self.g = Gateway(*self.files, self.store)
        self.assertEqual(self.ids("lms"), ["a#1", "a#2"])
        self.ok(self.hand_in("q", "09:00:03", id="x"))

    def test_positions(self):
        self.open(QUIZ)
        for wrong in (-1, 99):
            with self.assertRaises(ValueError):
                self.g.events("lms", wrong)
        self.assertEqual(len(self.g.events("lms", 0, limit=1)), 1)


if __name__ == "__main__":
    unittest.main()
