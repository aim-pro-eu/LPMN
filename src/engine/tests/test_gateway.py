"""The gateway of docs/lpmn-api.md. Run: python3 -m unittest discover -s src/engine/tests"""
import json
import pathlib
import random
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from lpmn_engine import Refused                                             # noqa: E402
from lpmn_engine.model import load_yaml                                     # noqa: E402
from lpmn_config import EngineConfig                                        # noqa: E402
from lpmn_gateway import Gateway                                            # noqa: E402
from lpmn_store import Store, StoreError                                            # noqa: E402
from test_engine import FRAGMENT, HEAD, SOLO                                # noqa: E402

CONFIG = """
adapters:
  lms:     { grace: %s }
  console: { manages: true }
  records: { observes: [facts] }
  debug:   { observes: [trace] }
"""
RULES = """
course: main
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
    def open(self, body, learners=2, grace="0s", hold="10min", store=None, start=True, rules=RULES):
        body = "\n".join("      " + line for line in body.strip("\n").splitlines())
        self.config, self.store, self.n = EngineConfig(CONFIG % grace), store or Store(), 0
        self.addCleanup(self.store.close)
        self.store.save_model("testModel", HEAD + "  - process: main\n    sequence:\n" + body, rules % hold, t("08:00:00"), None, [])
        self.g = Gateway(self.config, self.store)
        if start:
            self.ok(self.start("c", "09:00:00", learners))
        return self.g

    def start(self, course, at, learners=1, **rest):
        return self.send("console", "course.start", at, course=course, data={"model": {"name": "testModel"}, "people": {
            "TRAINER": ["T"], "LEARNER": [f"L{i + 1}" for i in range(learners)]}, **rest})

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
        """Whatever a test did, its store gives the same gateway."""
        if getattr(self, "g", None) and not self.g.broken:
            again = Gateway(self.config, self.store)
            for a in self.config.adapters:
                self.assertEqual(again.events(a, 0), self.g.events(a, 0))
                self.assertEqual(again.work(a), self.g.work(a))
            for c in self.store.courses():
                self.assertEqual(again.course("records", c["name"]), self.g.course("records", c["name"]))
            self.assertEqual((again.next_wakeup, again.now), (self.g.next_wakeup, self.g.now))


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
        self.open(QUIZ, hold="0s", rules=RULES.replace("to: lms }", "to: lms, holdEarly: 0s }"))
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
                  rules=RULES.replace("{ activity: a, to: lms, holdEarly: %s }", "{ kind: AGENT, to: lms, holdEarly: %s }"))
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
        self.ok(self.start("d", "09:30:00"))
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
        about = self.g.model("console", "testModel")["start"]
        self.assertEqual(about["roles"], {r: {"min": 0, "max": None} for r in ("TRAINER", "LEARNER")})   # none declared
        self.assertEqual({k: (a["type"], a["required"]) for k, a in about["members"].items()}, {"vip": ("Bool", False)})
        for ask in (self.g.models, self.g.courses, lambda a: self.g.model(a, "testModel")):
            with self.assertRaises(Refused):
                ask("lms")

    def test_who_sees_what(self):
        self.open(RETRY, 1)
        self.send("lms", "work.complete", "09:01:00", course="c", work={"id": "a#1"}, actor={"id": "L1"}, data={"outputs": {"v": 9}})
        kinds = {a: {e["type"].split(".")[0] for e in self.g.events(a, 0)} for a in self.config.adapters}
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
        bad = dict(course="c", data={"model": {"name": "testModel"}, "people": {"BOSS": ["T"]}})
        self.assertEqual(self.send("console", "course.start", "09:00:00", **bad)["status"], "REFUSED")
        good = dict(course="c", data={"model": {"name": "testModel"}, "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}})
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
        config, store = EngineConfig("adapters: { tutor: {}, console: { manages: true } }"), Store()
        self.addCleanup(store.close)
        store.save_model("sqlCourse", text, "course: introSql\nroutes: [ { kind: GENERATE, to: tutor }, { to: console } ]", t("08:00:00"), None, [])
        g = Gateway(config, store)
        send = lambda a, id, type_, **c: self.ok(g.submit(a, {"id": id, "type": type_, "course": "c", **c}, t("09:00:00")))
        send("console", "1", "course.start", data={"model": {"name": "sqlCourse"}, "people": {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}, "members": {p: {"priorSql": True} for p in ("T", "L1", "L2")}})
        send("console", "2", "work.complete", work={"id": "lecture#1"}, actor={"id": "T"})
        self.assertEqual([i["kind"] for i in g.work("tutor")["items"]], ["GENERATE"] * 2)
        send("tutor", "3", "work.complete", work={"id": "practice#1/1"}, data={"outputs": {"process": load_yaml(FRAGMENT.replace("%d", "1"))}})
        self.assertIn("solve_1", [i["activity"] for i in g.work("console")["items"]])


class Shorter(Case):
    """What may be left out, and what a refusal says (docs/lpmn-api.md §3, §4)."""
    AGENT = "- { activity: a, type: ASSESSMENT, agents: [bot], outputs: [ { name: v, type: Int } ], effects: [ course.x = $output.v ] }\n- { activity: z, type: STUDY, performers: [TRAINER] }"

    def test_an_agents_work_without_an_actor(self):
        """Held until its reference is linked, and sent again after that."""
        self.open(self.AGENT)
        command = dict(work={"ref": "q"}, data={"outputs": {"v": 5}})
        self.ok(self.send("lms", "work.complete", "09:00:01", id="x", **command), "HELD")
        self.ok(self.link("a#1", "q", "09:00:02"))
        self.assertEqual(self.settled(), [("x", "ACCEPTED", None)])
        self.assertEqual(self.state()["x"], 5)
        again = self.ok(self.send("lms", "work.complete", "09:00:03", id="x", **command))
        self.assertEqual(self.ok(self.send("lms", "work.complete", "09:00:04", id="x", **command)), again)
        self.assertEqual([e["data"].get("actor") for e in self.g.events("records", 0) if e["type"] == "state.changed" and e["cause"]][-1:], ["bot"])

    def test_the_keys_that_the_gateway_adds(self):
        self.open(self.AGENT)
        item, = self.g.work("lms")["items"]
        self.assertEqual((item["refs"], item["people"], item["service"]), ([], {}, None))
        self.assertEqual(self.g.events("lms", 0)[0]["data"]["work"], item)

    def test_why_people_were_refused(self):
        self.open(QUIZ)
        r = self.send("console", "course.start", "09:00:01", course="d", data={"model": {"name": "testModel"}, "people": {"LEARNER": ["L1"]},
                                                                                "members": {"L1": {"vip": 3}}, "course": {"x": 1}})
        self.ok(r, "REFUSED", "INVALID_VALUE")
        self.assertEqual(set(r["details"]["problems"]), {"members.L1.vip", "course.x"})
        r = self.send("console", "course.enrol", "09:00:02", course="c", data={"person": "L1", "roles": ["BOSS"]})
        self.assertEqual(self.ok(r, "REFUSED", "INVALID_VALUE")["details"], {"problems": {"person": "L1 already takes part", "roles.BOSS": "unknown role BOSS"}})


class Storage(Case):
    def test_a_failed_write_stops_the_gateway(self):
        """The adapter gets no receipt, sends the command again, and it is applied once (FR-021)."""
        g = self.open(QUIZ)
        self.link("a#1", "q", "09:00:01")
        before = self.store.log("c")
        self.store.db.execute("CREATE TEMP TRIGGER full BEFORE INSERT ON log BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        with self.assertRaisesRegex(StoreError, "disk full"):
            self.hand_in("q", "09:00:02", id="x")
        self.assertTrue(g.broken)
        with self.assertRaisesRegex(StoreError, "open the gateway again"):
            g.events("lms", 0)
        self.store.db.execute("DROP TRIGGER full")
        self.g = Gateway(self.config, self.store)
        self.assertEqual((self.store.log("c"), self.ids("lms")), (before, ["a#1", "a#2"]))
        self.ok(self.hand_in("q", "09:00:03", id="x"))

    def test_positions(self):
        self.open(QUIZ)
        for wrong in (-1, 99):
            with self.assertRaises(ValueError):
                self.g.events("lms", wrong)
        self.assertEqual(len(self.g.events("lms", 0, limit=1)), 1)
        self.assertEqual([e["seq"] for e in self.g.events("lms")], [1, 2])
        self.g.events("lms", 1)
        self.assertEqual([e["seq"] for e in Gateway(self.config, self.store).events("lms")], [2])

    def test_a_limit_of_0_only_confirms(self):
        """docs/lpmn-api.md §9"""
        self.open(QUIZ)
        self.assertEqual(self.g.events("lms", 0, limit=0), [])
        self.assertEqual([e["seq"] for e in self.g.events("lms")], [1, 2])
        self.assertEqual(self.g.events("lms", 1, limit=0), [])
        self.assertEqual([e["seq"] for e in self.g.events("lms")], [2])


if __name__ == "__main__":
    unittest.main()
