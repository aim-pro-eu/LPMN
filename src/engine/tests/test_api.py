"""The engine side of docs/lpmn-api.md. Run: python3 -m unittest discover -s src/engine/tests"""
import json
import pathlib
import random
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from lpmn_engine import CourseApi, ModelError, load_model                               # noqa: E402
from lpmn_engine.model import load_yaml                                     # noqa: E402
from test_engine import FRAGMENT, HEAD, SOLO                                # noqa: E402

T0 = "2027-01-11T09:00:00Z"
BOTH = """
- activity: a
  type: ASSESSMENT
  performers: [TRAINER, LEARNER]
  outputs: [ { name: v, type: Int }, { name: w, type: Int } ]
  effects: [ course.x = $output.v ]
"""


def api(body, learners=2, processes="", **config):
    body = "\n".join("      " + line for line in body.strip("\n").splitlines())
    a = CourseApi(load_model(HEAD + "  - process: main\n    sequence:\n" + body + processes), "c", **config)
    a.n = 0
    r = send(a, "course.start", data={"process": "main", "people": {
        "TRAINER": ["T"], "LEARNER": [f"L{i + 1}" for i in range(learners)]}})
    assert r["status"] == "ACCEPTED", r
    return a


def send(a, type_, work=None, by=None, at=None, **rest):
    a.n += 1
    c = {"id": f"c{a.n}", "type": type_, **rest}
    if work:
        c["work"] = {"id": work}
    if by:
        c["actor"] = {"id": by}
    return a.submit(c, at or a.course()["now"] or T0)


def complete(a, work, by=None, at=None, **outputs):
    return send(a, "work.complete", work, by, at, data={"outputs": outputs})


def ids(a): return [i["id"] for i in a.work()["items"]]


def of(a, type_): return [e for e in a.events() if e["type"] == type_]


def valid(s, v):
    """Enough of JSON Schema for what `schema` generates."""
    types = s["type"] if isinstance(s["type"], list) else [s["type"]]
    is_type = {"boolean": isinstance(v, bool), "integer": isinstance(v, int) and not isinstance(v, bool),
               "number": isinstance(v, (int, float)) and not isinstance(v, bool), "string": isinstance(v, str),
               "array": isinstance(v, list), "object": isinstance(v, dict), "null": v is None}
    if not any(is_type[t] for t in types):
        return False
    if v is None:
        return True
    if "enum" in s and v not in s["enum"] or "pattern" in s and not re.search(s["pattern"], v):
        return False
    if isinstance(v, list):
        return all(valid(s["items"], x) for x in v)
    if isinstance(v, dict) and "properties" in s:
        return set(s["required"]) <= set(v) <= set(s["properties"]) and all(valid(s["properties"][k], x) for k, x in v.items())
    return True


class Commands(unittest.TestCase):
    def test_a_refused_command_keeps_nothing(self):
        a = api(BOTH)
        for outputs, code, details in (
                ({"v": 1}, "INCOMPLETE", {"missing": ["w"]}),
                ({"v": 1, "w": "two"}, "INVALID_VALUE", {"problems": {"w": "'two' is not a Int"}}),
                ({"v": 1, "w": 2, "z": 3}, "INVALID_VALUE", {"problems": {"z": "a has no output z"}})):
            seq = a.seq
            r = complete(a, "a#1", "T", **outputs)
            self.assertEqual((r["status"], r["code"], r["details"]), ("REFUSED", code, details))
            self.assertEqual((a.work()["items"][0]["outputs"], a.seq), ({}, seq))

    def test_contribute_then_complete(self):
        a = api(BOTH)
        send(a, "work.contribute", "a#1", "T", data={"outputs": {"v": 1}})
        send(a, "work.contribute", "a#1", "T", data={"outputs": {"v": 5}})
        self.assertEqual(a.work()["items"][0]["outputs"], {"v": 5})
        self.assertEqual(complete(a, "a#1", "T", w=2)["status"], "ACCEPTED")
        self.assertEqual(a.course()["state"]["course"]["x"], 5)
        self.assertEqual([e["data"]["outputs"] for e in of(a, "work.updated")], [["v"], ["v"]])

    def test_idempotent(self):
        a = api(BOTH)
        c = {"id": "evt-1", "type": "work.complete", "work": {"id": "a#1"}, "actor": {"id": "T"},
             "data": {"outputs": {"v": 1, "w": 2}}}
        first = a.submit(c, T0)
        seq = a.seq
        self.assertEqual(a.submit(json.loads(json.dumps(c)), "2027-02-01T00:00:00Z"), first)
        self.assertEqual((a.seq, a.course()["now"]), (seq, T0))
        c["data"]["outputs"]["v"] = 9
        self.assertEqual(a.submit(c, T0)["code"], "ID_REUSED")

    def test_a_refused_command_stays_refused(self):
        """The same id gives the same receipt even if it would be accepted by now."""
        a = api(BOTH)
        c = {"id": "e", "type": "work.complete", "work": {"id": "a#1"}, "actor": {"id": "T"}, "data": {"outputs": {"v": 1}}}
        self.assertEqual(a.submit(c, T0)["code"], "INCOMPLETE")
        send(a, "work.contribute", "a#1", "T", data={"outputs": {"w": 2}})
        self.assertEqual(a.submit(c, T0)["code"], "INCOMPLETE")

    def test_open_and_closed(self):
        a = api(BOTH + "- { activity: b, type: STUDY, performers: [TRAINER] }")
        self.assertEqual(complete(a, "b#1", "T")["code"], "NOT_OPEN")
        complete(a, "a#1", "T", v=1, w=2)
        r = complete(a, "a#1", "T", v=1, w=2)
        self.assertEqual((r["code"], r["details"]), ("CLOSED", {"reason": "COMPLETED"}))
        complete(a, "b#1", "T")
        self.assertEqual(complete(a, "b#1", "T")["code"], "COURSE_ENDED")

    def test_before_and_twice_started(self):
        a = CourseApi(load_model(HEAD + "  - process: main\n    sequence: [ { wait: w, after: 1d } ]"), "c")
        a.n = 0
        self.assertEqual(complete(a, "a#1", "T", T0)["code"], "NOT_STARTED")
        self.assertEqual(a.course()["status"], "CREATED")
        start = {"data": {"process": "main", "people": {"LEARNER": ["L1"]}}}
        self.assertEqual(send(a, "course.start", data={"process": "nope", "people": {}})["code"], "INVALID_VALUE")
        self.assertEqual(send(a, "course.start", **start)["nextWakeup"], "2027-01-12T09:00:00Z")
        self.assertEqual(send(a, "course.start", **start)["code"], "ALREADY_STARTED")

    def test_enrol(self):
        a = api(f"- {{ activity: a, type: STUDY, performers: [TRAINER] }}\n- {{ forEach: people(LEARNER), activity: b, {SOLO} }}", 1)
        self.assertEqual(send(a, "course.enrol", data={"person": "L9", "roles": ["LEARNER"], "attributes": {"vip": True}})["status"], "ACCEPTED")
        self.assertEqual(send(a, "course.enrol", data={"person": "L9", "roles": ["LEARNER"]})["code"], "INVALID_VALUE")
        complete(a, "a#1", "T")
        self.assertEqual([i["member"] for i in a.work(activity="b")["items"]], ["L1", "L9"])
        self.assertEqual(of(a, "person.enrolled")[0]["data"]["target"], "L9")

    def test_malformed_commands_are_refused_not_crashes(self):
        a = api(BOTH + "- choice: { x: [], y: [] }\n  by: people(TRAINER)")
        junk = [None, 1, "x", [], {}, [1], {"id": 3}, {"id": "a#1"}, {"outputs": None}, {"outputs": []},
                {"outputs": {"v": {}}}, {"outputs": {"v": [[]]}}, True, 1e9, {"code": 1}, {"process": [], "people": {"LEARNER": [1]}}]
        rng, before = random.Random(1), (a.seq, a.work())
        kinds = ["work.complete", "work.contribute", "work.fail", "course.start", "course.enrol", "nope", None, 7]
        for n in range(3000):
            c = {"id": f"j{n}", "type": rng.choice(kinds)}
            for key in ("work", "actor", "data"):
                if rng.random() < 0.8:
                    c[key] = rng.choice([{"id": "a#1"}, {"id": "T"}] + junk)
            r = a.submit(c, T0)
            self.assertEqual(r["status"], "REFUSED", c)
            json.dumps(r)
        self.assertEqual((a.seq, a.work()), before)
        for c in junk[:5] + [{"id": "n", "type": float("nan")}, {"id": "s", "type": {1, 2}}]:
            self.assertEqual(a.submit(c, T0)["code"], "INVALID_COMMAND")


class RefusedPeople(unittest.TestCase):
    """Every problem of a start or an enrolment, by path (docs/lpmn-api.md §4)."""
    TEXT = HEAD.replace("provided: true, default: false }", "provided: true, default: false }\n    - { name: hired, type: Int, provided: true }").replace(
        "  course:\n", "  course:\n    - { name: site, type: String, provided: true }\n") + """
  - process: main
    roles: { TRAINER: 1, LEARNER: 1..2 }
    inputs: [ { name: level, type: Int }, { name: pace, type: EModality, default: ONLINE_ASYNC }, { name: note, type: String | null } ]
    sequence: [ { activity: a, type: STUDY, performers: [LEARNER] } ]
"""
    GOOD = {"process": "main", "people": {"TRAINER": ["T"], "LEARNER": ["L1"]},
            "members": {"T": {"hired": 1}, "L1": {"hired": 2}}, "course": {"site": "s"}, "inputs": {"level": 1}}

    def created(self):
        a = CourseApi(load_model(self.TEXT), "c")
        a.n = 0
        return a

    def problems(self, a, type_, data):
        """After checking that the message has them all, and that nothing has changed."""
        before = a.seq, a.course(), a.work()
        r = send(a, type_, data=data)
        self.assertEqual((r["status"], r["code"]), ("REFUSED", "INVALID_VALUE"), r)
        self.assertEqual(r["message"], "; ".join(r["details"]["problems"].values()))
        self.assertEqual((a.seq, a.course(), a.work()), before)
        return r["details"]["problems"]

    def test_start(self):
        a = self.created()
        people, members = self.GOOD["people"], self.GOOD["members"]
        for change, path, message in (
                ({"people": {**people, "BOSS": ["B"]}, "members": {**members, "B": {"hired": 1}}}, "people.BOSS", "unknown role BOSS"),
                ({"people": {"TRAINER": ["T"]}}, "people.LEARNER", "main needs 1..2 LEARNER, not 0"),
                ({"people": {**people, "TRAINER": ["T", "L1"]}}, "people.TRAINER", "main needs 1..1 TRAINER, not 2"),
                ({"members": {**members, "L1": {"hired": 1, "n": 3}}}, "members.L1.n", "n is not a provided attribute of L1"),
                ({"members": {"T": {"hired": 1}}}, "members.L1.hired", "L1 has no value for the provided attribute hired"),
                ({"members": {**members, "L1": {"hired": "x"}}}, "members.L1.hired", "hired of L1: 'x' is not a Int"),
                ({"course": {"site": "s", "x": 1}}, "course.x", "x is not a provided attribute of the course"),
                ({"course": {}}, "course.site", "the course has no value for the provided attribute site"),
                ({"course": {"site": 1}}, "course.site", "site of the course: 1 is not a String"),
                ({"inputs": {}}, "inputs.level", "the input level is required"),
                ({"inputs": {"level": "x"}}, "inputs.level", "the input level: 'x' is not a Int")):
            with self.subTest(path=path, message=message):
                self.assertEqual(self.problems(a, "course.start", {**self.GOOD, **change}), {path: message})
        self.assertEqual(send(a, "course.start", data=self.GOOD)["status"], "ACCEPTED")

    def test_several_at_once(self):
        found = self.problems(self.created(), "course.start", {"process": "main", "people": {"LEARNER": ["L1", "a.b"], "BOSS": []}, "members": {"L1": {"vip": 1}}})
        self.assertEqual(list(found), ["people.BOSS", "people.TRAINER", "members.L1.vip", "members.L1.hired", "members.a.b.hired", "course.site", "inputs.level"])

    def test_enrol(self):
        a = self.created()
        send(a, "course.start", data=self.GOOD)
        good = {"person": "L2", "roles": ["LEARNER"], "attributes": {"hired": 1}}
        for change, problems in (
                ({"person": "L1"}, {"person": "L1 already takes part"}),
                ({"roles": ["BOSS"]}, {"roles.BOSS": "unknown role BOSS"}),
                ({"roles": ["TRAINER"]}, {"roles.TRAINER": "there is no place for another TRAINER"}),
                ({"attributes": {}}, {"attributes.hired": "L2 has no value for the provided attribute hired"}),
                ({"attributes": {"hired": "x", "n": 1}, "roles": ["LEARNER", "BOSS"]},
                 {"roles.BOSS": "unknown role BOSS", "attributes.n": "n is not a provided attribute of L2", "attributes.hired": "hired of L2: 'x' is not a Int"})):
            with self.subTest(change=change):
                self.assertEqual(self.problems(a, "course.enrol", {**good, **change}), problems)
        self.assertEqual(send(a, "course.enrol", data=good)["status"], "ACCEPTED")

    def test_a_wrong_form_has_no_problems(self):
        a = self.created()
        for change in ({"people": []}, {"people": {"LEARNER": "L1"}}, {"members": {"L1": 3}}, {"inputs": 7}):
            r = send(a, "course.start", data={**self.GOOD, **change})
            self.assertEqual((r["code"], "details" in r), ("INVALID_COMMAND", False))

    def test_what_is_ignored(self):
        """As before: an input that the process does not have, and attributes of someone who does not take part."""
        r = send(self.created(), "course.start", data={**self.GOOD, "inputs": {"level": 1, "other": 2}, "members": {**self.GOOD["members"], "X": {"no": 1}}})
        self.assertEqual(r["status"], "ACCEPTED")


class Policy(unittest.TestCase):
    def test_the_trainer_by_default(self):
        a = api(BOTH)
        self.assertEqual(a.work()["items"][0]["completeBy"], ["T"])
        self.assertEqual(complete(a, "a#1", "L1", v=1, w=2)["code"], "NOT_ALLOWED")
        self.assertEqual(send(a, "work.contribute", "a#1", "L1", data={"outputs": {"v": 1}})["code"], "NOT_ALLOWED")
        self.assertEqual(complete(a, "a#1", "nobody", v=1, w=2)["code"], "NOT_ALLOWED")

    def test_any_performer_without_a_trainer(self):
        a = api("- { activity: a, type: STUDY, performers: [LEARNER] }")
        self.assertEqual(complete(a, "a#1", "T")["code"], "NOT_ALLOWED")
        self.assertEqual(complete(a, "a#1", "L2")["status"], "ACCEPTED")

    def test_a_learner_in_the_trainer_role(self):
        a = api("- { forEach: people(LEARNER), activity: a, type: LECTURE, performers: { TRAINER: member, LEARNER: filter(p in people(LEARNER) where p != member) } }")
        self.assertEqual(complete(a, "a#1", "L2")["code"], "NOT_ALLOWED")
        self.assertEqual(complete(a, "a#1", "L1")["status"], "ACCEPTED")

    def test_hand_in_and_complete_apart(self):
        a = api(BOTH, completion={"activities": {"a": {"contributeBy": ["LEARNER"], "completeBy": ["TRAINER"]}}})
        self.assertEqual(complete(a, "a#1", "T", v=1, w=2)["code"], "NOT_ALLOWED")
        self.assertEqual(send(a, "work.contribute", "a#1", "L1", data={"outputs": {"v": 1, "w": 2}})["status"], "ACCEPTED")
        self.assertEqual(complete(a, "a#1", "L1")["code"], "NOT_ALLOWED")
        self.assertEqual(complete(a, "a#1", "T")["status"], "ACCEPTED")

    def test_all(self):
        a = api("- { activity: a, type: STUDY, performers: [LEARNER] }", completion={"activities": {"a": {"completeBy": "ALL"}}})
        self.assertEqual(complete(a, "a#1", "L1")["status"], "ACCEPTED")
        self.assertEqual(a.work()["items"][0]["doneBy"], ["L1"])
        complete(a, "a#1", "L1")
        self.assertEqual(ids(a), ["a#1"])
        complete(a, "a#1", "L2")
        self.assertEqual(a.course()["status"], "COMPLETED")

    def test_a_wrong_policy_is_reported(self):
        for bad in ({"default": "BOSS"}, {"activities": {"zz": {}}}, {"activities": {"a": {"completeBy": ["OBSERVER"]}}},
                    {"activities": {"a": {"doneBy": "ANY"}}}, {"activities": {"a": {"contributeBy": "ALL"}}}, {"x": 1}):
            with self.assertRaises(ValueError, msg=bad):
                api(BOTH, completion=bad)


class Kinds(unittest.TestCase):
    def test_service(self):
        body = ("- { activity: a, invokes: lms, with: { sent: course.x + 1 }, effects: [ course.x = $output.receipt ], "
                "onError: { do: { activity: r, type: STUDY, performers: [TRAINER] } } }")
        a = api(body)
        item = a.work(kind="SERVICE")["items"][0]
        self.assertEqual((item["service"], item["input"], item["accepts"]["receipt"]["type"]), ("lms", {"sent": 1}, "Int"))
        self.assertEqual(send(a, "work.contribute", "a#1", data={"outputs": {"receipt": 1}})["code"], "INVALID_COMMAND")
        complete(a, "a#1", receipt=4)
        self.assertEqual(a.course()["state"]["course"]["x"], 4)
        a = api(body)                                                         # a wrong value is the activity's error
        self.assertEqual((complete(a, "a#1", receipt="x")["status"], ids(a)), ("ACCEPTED", ["r#1"]))
        a = api(body)
        send(a, "work.fail", "a#1", data={"code": "HTTP_500", "message": "down"})
        self.assertEqual(of(a, "work.closed")[0]["data"],
                         {"reason": "FAILED", "work": "a#1", "code": "SERVICE_FAILED", "detail": "HTTP_500: down"})
        self.assertEqual(ids(a), ["r#1"])

    def test_agent(self):
        body = ("- { forEach: people(LEARNER), activity: g, type: ASSESSMENT, agents: [bot], outputs: [ { name: s, type: Real } ], "
                "effects: [ 'member.mastery[@c1] = $output.s' ]%s }")
        a = api(body % "", 1)
        self.assertEqual(a.work()["items"][0]["kind"], "AGENT")
        self.assertEqual(a.work()["items"][0]["capabilities"], {"bot": ["grader"]})
        self.assertEqual(complete(a, "g#1", "L1", s=1)["code"], "NOT_ALLOWED")
        complete(a, "g#1", "bot", s=0.7)
        e = of(a, "evidence.recorded")[0]["data"]
        self.assertEqual((e["member"], e["competence"], e["value"], e["actor"]), ("L1", "c1", 0.7, "bot"))
        a = api(body % "", 1)
        send(a, "work.fail", "g#1", "bot", data={"code": "NO_MODEL"})
        self.assertEqual(a.course()["error"], ["AGENT_FAILED", "g#1: NO_MODEL"])
        a = api(body % ", onError: { do: { activity: r, type: ASSESSMENT, performers: [TRAINER] } }", 1)
        self.assertEqual(send(a, "work.fail", "g#1", "L1", data={"code": "X"})["code"], "NOT_ALLOWED")
        send(a, "work.fail", "g#1", "bot", data={"code": "X"})
        self.assertEqual(ids(a), ["r#1"])

    def test_the_actor_may_be_left_out_for_one_profile(self):
        """docs/lpmn-api.md §4, Actor"""
        body = "- { activity: g, type: ASSESSMENT, agents: [%s], outputs: [ { name: s, type: Real }, { name: u, type: Real } ], effects: [ course.x = 1 ], onError: { do: { activity: r, type: STUDY, performers: [TRAINER] } } }"
        for commands in ([("work.contribute", {"outputs": {"s": 0.5}}), ("work.complete", {"outputs": {"u": 1}})], [("work.fail", {"code": "X"})]):
            without, named = api(body % "bot", 1), api(body % "bot", 1)
            for type_, data in commands:
                with self.subTest(type_):
                    self.assertEqual(send(without, type_, "g#1", agent="model-7", data=data)["status"], "ACCEPTED")
                    send(named, type_, "g#1", "bot", agent="model-7", data=data)
            self.assertEqual(without.events(), named.events())

    def test_the_actor_is_needed_otherwise(self):
        head = HEAD.replace("agents: [ ", "agents: [ { name: second }, ")
        def course(body):
            a = CourseApi(load_model(head + "  - process: main\n    sequence: [ " + body + " ]"), "c")
            a.n = 0
            send(a, "course.start", data={"process": "main", "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}})
            return a
        out = "outputs: [ { name: s, type: Real } ]"
        for body, work, outputs in (("{ activity: g, type: ASSESSMENT, agents: [bot, second], %s }" % out, "g#1", {"s": 1}),
                                    ("{ activity: g, type: ASSESSMENT, performers: [LEARNER], agents: [bot], %s }" % out, "g#1", {"s": 1}),
                                    ("{ name: pick, choice: { Yes: [], No: [] }, by: people(TRAINER) }", "pick#1", {"option": "Yes"})):
            a = course(body)
            for type_, data in (("work.complete", {"outputs": outputs}), ("work.contribute", {"outputs": outputs}), ("work.fail", {"code": "X"})):
                with self.subTest(body, type=type_):
                    r = send(a, type_, work, data=data)
                    self.assertEqual((r["status"], r["code"]), ("REFUSED", "NOT_ALLOWED" if type_ == "work.fail" and "second" not in body else "INVALID_COMMAND"))
        a = course("{ activity: g, type: ASSESSMENT, agents: [bot] }")
        self.assertEqual(send(a, "work.complete", "g#1", actor=None)["code"], "INVALID_COMMAND")     # it was not left out
        self.assertEqual(send(a, "work.complete", "g#1", "second")["code"], "NOT_ALLOWED")

    def test_every_kind_has_the_same_keys(self):
        """docs/lpmn-api.md §3, The keys. The gateway adds `refs` and `people`."""
        a = api("""
- parallel:
    one: [ { activity: p, type: STUDY, performers: [LEARNER] } ]
    two: [ { activity: g, type: ASSESSMENT, agents: [bot] } ]
    three: [ { activity: s, invokes: lms, with: { sent: "1" } } ]
    four: [ { activity: f, goals: [G1], performers: [LEARNER], adaptive: { generator: bot, until: course.x > 0 } } ]
    five: [ { name: pick, choice: { Yes: [], No: [] }, by: people(TRAINER) } ]
""")
        items = {i["kind"]: i for i in a.work()["items"]}
        self.assertEqual(set(items), {"PERFORM", "AGENT", "SERVICE", "GENERATE", "CHOOSE"})
        empty = {"agents": [], "capabilities": {}, "completeBy": [], "contributeBy": [], "doneBy": [], "outputs": {}, "service": None, "input": None, "state": None}
        applies = {"PERFORM": {"completeBy", "contributeBy"}, "AGENT": {"agents", "capabilities", "completeBy", "contributeBy", "state"},
                   "SERVICE": {"service", "input"}, "GENERATE": {"capabilities", "input"}, "CHOOSE": {"completeBy"}}
        always = {"id", "course", "kind", "activity", "title", "description", "attempt", "openedAt", "accepts", "member", "group", "dueAt",
                  "performers", "uses", "resources"}
        for kind, item in items.items():
            with self.subTest(kind):
                self.assertEqual(set(item), always | set(empty))
                self.assertEqual({k for k in empty if item[k] != empty[k]}, applies[kind])
        self.assertEqual({e["data"]["work"]["id"]: e["data"]["work"] for e in of(a, "work.opened")}, {i["id"]: i for i in items.values()})
        items["CHOOSE"]["uses"].append("x")
        self.assertEqual(a.work(kind="CHOOSE")["items"][0]["uses"], [], "each item has values of its own")

    def test_agent_sees_only_the_state_of_its_work(self):
        """runtime §3.4.2"""
        a = api("- { forEach: people(LEARNER), activity: g, type: ASSESSMENT, agents: [bot] }\n"
                "- { activity: whole, type: ASSESSMENT, agents: [bot] }", 2)
        for item in a.work()["items"]:
            own = a.course()["state"]["members"][item["member"]]
            seen = {k[len("member."):]: v for k, v in item["state"].items() if k.startswith("member.")}
            self.assertEqual(seen, own)
            self.assertIn("course.x", item["state"])
            complete(a, item["id"], "bot")
        self.assertEqual({k.split(".")[0] for k in a.work()["items"][0]["state"]}, {"course"})

    def test_state_passed_to_a_generator(self):
        """runtime §3.8, metamodel §12.7"""
        body = ("- forEach: people(LEARNER)\n  activity: p\n  goals: [G1]\n  performers: { LEARNER: member }\n"
                "  adaptive: { generator: bot%s }")
        item = api(body % "", 1).work()["items"][0]
        self.assertEqual(item["capabilities"], {"bot": ["grader"]})
        self.assertTrue({"member.mastery", "member.vip", "course.x"} <= set(item["input"]["state"]))
        item = api(body % ', reads: ["member.mastery[@c1]", member.vip, course.x]', 1).work()["items"][0]
        self.assertEqual(item["input"]["state"], {"member.mastery[@c1]": 0.0, "member.vip": False, "course.x": 0})
        for wrong in ("[]", "member.n", "[member.nope]", '["member.mastery[@nope]"]', "[group.mark]", "[process.nope]", "[member]"):
            with self.subTest(wrong), self.assertRaises(ModelError):
                api(body % f", reads: {wrong}", 1)

    def test_process_values_passed_to_a_generator(self):
        """runtime §3.8"""
        inner = ("\n  - process: inner\n    inputs: [ { name: given, type: Int } ]\n    sequence:\n"
                 "      - { activity: p, goals: [G1], performers: [LEARNER], adaptive: { until: course.x > 0%s } }")
        outer = "- { activity: call, calls: inner, performers: [LEARNER], with: { given: 7 } }"
        state = lambda reads: api(outer, 1, inner % reads).work()["items"][0]["input"]["state"]
        self.assertEqual(state("")["process.given"], 7)
        self.assertFalse([k for k in state("") if k.startswith("member.")])      # `member` does not cross into a call
        self.assertEqual(state(", reads: [process.given]"), {"process.given": 7})

    def test_choice(self):
        a = api("- name: pick\n  choice: { Yes: [], No: [] }\n  by: people(TRAINER)\n  timeout: 1h\n  default: No")
        item = a.work()["items"][0]
        self.assertEqual((item["kind"], item["accepts"]["option"]["schema"]["enum"], item["dueAt"]),
                         ("CHOOSE", ["Yes", "No"], "2027-01-11T10:00:00Z"))
        self.assertEqual(complete(a, "pick#1", "L1", option="Yes")["code"], "NOT_ALLOWED")
        self.assertEqual(complete(a, "pick#1", "T", option="Maybe")["code"], "INVALID_VALUE")
        self.assertEqual(complete(a, "pick#1", "T")["code"], "INCOMPLETE")
        self.assertEqual(send(a, "work.fail", "pick#1", "T", data={"code": "X"})["code"], "NOT_ALLOWED")
        self.assertEqual(complete(a, "pick#1", "T", option="Yes")["status"], "ACCEPTED")

    def test_generate(self):
        """Each fragment is a work item of its own; an invalid one leaves it open."""
        notation = (HERE.parents[3] / "docs/lpmn-notation.md").read_text()
        text = next(b for b in re.findall(r"```yaml\n(.*?)```", notation, re.S) if b.startswith("model: sqlCourse"))
        a = CourseApi(load_model(text), "c")
        a.n = 0
        people = {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}
        send(a, "course.start", data={"process": "introSql", "people": people, "members": {p: {"priorSql": True} for p in ("T", "L1", "L2")}})
        complete(a, "lecture#1", "T")
        item = a.work(kind="GENERATE")["items"][0]
        self.assertEqual((item["id"], item["member"], item["input"]["goals"][0]["goal"], item["input"]["constraints"]["maxActivities"],
                          item["input"]["state"]["member.mastery"]), ("practice#1/1", "L1", "G_select", 4, {}))
        fragment = lambda n: load_yaml(FRAGMENT.replace("%d", str(n)))
        bad = fragment(1)
        bad["sequence"][0]["modality"] = "IN_PERSON"
        for wrong in (bad, {}, [], "x", {"process": "p", "sequence": 3}):
            self.assertEqual(complete(a, item["id"], process=wrong)["code"], "INVALID_FRAGMENT", wrong)
        complete(a, item["id"], process=fragment(1))
        complete(a, "solve_1#1", "L1", mine_1={"exercise": "e", "passesTests": True}, level_1=0.2)
        self.assertEqual([i["id"] for i in a.work(kind="GENERATE")["items"]], ["practice#2/1", "practice#1/2"])   # as they opened
        self.assertEqual(a.work(kind="GENERATE")["items"][1]["input"]["state"], {
            "member.mastery": {"sql_select": 0.2}, "member.priorSql": True, "member.lastScore": None,
            "member.solution": None, "course.gallery": [], "course.groups": []})
        send(a, "work.fail", "practice#1/2", data={"code": "TIRED"})
        self.assertEqual(a.course()["error"][0], "ADAPTATION_FAILED")


class Events(unittest.TestCase):
    def test_feed(self):
        a = api(BOTH)
        r = complete(a, "a#1", "T", v=3, w=0)
        mine = [e for e in a.events() if e["cause"] == r["command"]]
        self.assertEqual([e["type"] for e in mine], ["state.changed", "trace.activity_completed", "work.closed", "course.ended"])
        self.assertEqual((mine[0]["data"]["path"], mine[0]["data"]["old"], mine[0]["data"]["new"]), ("course.x", 0, 3))
        self.assertEqual(a.events(after=r["seq"]), [])
        self.assertEqual([e["seq"] for e in a.events(after=2, limit=2)], [3, 4])

    def test_timers_fire_before_the_command_and_have_no_cause(self):
        a = api("- { activity: a, type: STUDY, performers: [TRAINER], timeout: 1h }\n- { wait: w, after: 1d }")
        self.assertEqual(complete(a, "a#1", "T", "2027-01-11T10:00:00Z")["details"], {"reason": "TIMED_OUT"})
        closed = of(a, "work.closed")[0]
        self.assertEqual((closed["cause"], closed["time"]), (None, "2027-01-11T10:00:00Z"))

    def test_an_item_that_opens_and_ends_in_one_tick_is_published_in_full(self):
        a = api("- { wait: w, after: 1h }\n- { activity: a, title: Hello, type: STUDY, performers: [TRAINER], timeout: 1h }")
        a.tick("2027-02-01T00:00:00Z")
        item = of(a, "work.opened")[0]["data"]["work"]
        self.assertEqual((item["title"], item["openedAt"], item["dueAt"]), ("Hello", "2027-01-11T10:00:00Z", "2027-01-11T11:00:00Z"))
        self.assertEqual(a.course()["status"], "COMPLETED")

    def test_a_growing_set_reports_only_what_was_added(self):
        a = api(f"- {{ forEach: people(LEARNER), activity: a, {SOLO}, outputs: [ {{ name: c, type: Card }} ], effects: [ course.board += $output.c ] }}")
        for n in ("1", "2"):
            complete(a, "a#" + n, "L" + n, c={"ok": True, "content": "urn:x:" + n})
        changes = [e["data"] for e in of(a, "state.changed") if e["data"]["path"] == "course.board"]
        self.assertEqual([d["added"] for d in changes], [["Card#1"], ["Card#2"]])
        self.assertNotIn("new", changes[1])
        self.assertEqual((of(a, "artifact.produced")[1]["data"]["content"], of(a, "artifact.produced")[1]["data"]["authors"]), ("urn:x:2", ["L2"]))

    def test_the_clock_does_not_go_back(self):
        a = api(BOTH)
        a.tick("2027-01-11T12:00:00Z")
        self.assertEqual(complete(a, "a#1", "T", "2027-01-11T11:59:00Z", v=1, w=2)["status"], "ACCEPTED")
        self.assertEqual(a.events()[-1]["time"], "2027-01-11T12:00:00Z")
        with self.assertRaises(ValueError):
            a.tick("yesterday")

    def test_due_is_the_first_deadline_around_the_work(self):
        a = api("- { activity: c, calls: sub, performers: [LEARNER], timeout: 2h }", processes=f"""
  - process: sub
    sequence: [ {{ forEach: people(LEARNER), completion: {{ timeout: 3h }}, activity: a, {SOLO}, timeout: 5h }} ]
""")
        self.assertEqual({i["dueAt"] for i in a.work()["items"]}, {"2027-01-11T11:00:00Z"})


class Schemas(unittest.TestCase):
    def test_schema_agrees_with_the_engine(self):
        a = api("""
- activity: a
  type: GROUP_FORMATION
  performers: [TRAINER]
  outputs:
    - { name: i,  type: Int | null }
    - { name: r,  type: Real | null }
    - { name: d,  type: Duration | null }
    - { name: t,  type: Timestamp | null }
    - { name: h,  type: Set<Human> }
    - { name: c,  type: Card | null }
    - { name: g,  type: Set<Group> }
    - { name: fixed, type: Card | null, given: { ok: true } }
""")
        accepts = a.work()["items"][0]["accepts"]
        self.assertEqual((accepts["i"]["required"], accepts["g"]["required"]), (False, True))
        values = [None, 1, 0.5, True, "45min", "soon", T0, [], ["L1"], [1], {"ok": True}, {"ok": 1}, {}, {"ok": True, "z": 1},
                  [{"members": ["L1"], "label": "A", "rival": "A"}], [{"label": "A"}], [{"members": ["L1"], "mark": "x"}]]
        for name, entry in accepts.items():
            for v in values:
                accepted = send(a, "work.contribute", "a#1", "T", data={"outputs": {name: v}})["status"] == "ACCEPTED"
                if name == "t" and isinstance(v, str) and v != T0 or v is None and name in ("h", "g"):
                    continue                                                  # the engine is stricter on `format`, and takes null as an empty set
                self.assertEqual(valid(entry["schema"], v), accepted, (name, v))


class Proposal(unittest.TestCase):
    def test_the_policy_in_the_document_fits_scn01(self):
        root = HERE.parents[3]
        blocks = re.findall(r"```yaml\n(.*?)```", (root / "docs/lpmn-api.md").read_text(), re.S)
        policy = next(load_yaml(b)["completion"] for b in blocks if "completion:" in b)
        CourseApi(load_model((root / "docs/examples/SCN01-lpmn.yaml").read_text()), "c", completion=policy)


class Host(unittest.TestCase):
    """What a host needs to store a course."""

    def test_events_are_taken_once(self):
        a = api(BOTH)
        first, seq = a.take_events(), a.seq
        self.assertEqual((len(first), a.take_events()), (seq, []))
        complete(a, "a#1", "L1", v=1, w=2)
        self.assertEqual([e["seq"] for e in a.take_events()], list(range(seq + 1, a.seq + 1)))


if __name__ == "__main__":
    unittest.main()
