"""User Story 2: the seven acceptance scenarios, through the API of one course (docs/lpmn-api.md)."""
import json
import unittest

import support                                                              # noqa: F401  (sets the path)
from test_engine import HEAD, SOLO
from lpmn_engine import CourseApi, load_model

T = "type: STUDY, performers: [TRAINER]"


class Scenarios(unittest.TestCase):
    def open(self, body, learners=("L1", "L2"), **people):
        body = "\n".join("      " + line for line in body.strip("\n").splitlines())
        self.api, self.n = CourseApi(load_model(HEAD + "  - process: main\n    roles: { LEARNER: 1..3 }\n    sequence:\n" + body), "c"), 0
        return self.send("course.start", "09:00", process="main", people={"TRAINER": ["T", "U"], "LEARNER": list(learners)}, **people)

    def send(self, type_, at, work=None, actor=None, **data):
        self.n += 1
        return self.api.submit({"id": str(self.n), "type": type_, "data": data, **({"work": {"id": work}} if work else {}),
                                **({"actor": {"id": actor}} if actor else {})}, f"2027-01-11T{at}:00Z")

    def complete(self, work, actor, at="10:00", **outputs):
        return self.send("work.complete", at, work, actor, outputs=outputs)

    def items(self): return {i["id"]: i for i in self.api.work()["items"]}

    def accepted(self, receipt): self.assertEqual(receipt["status"], "ACCEPTED", receipt)

    def test_1_the_first_activities_open_for_their_performers(self):
        self.accepted(self.open(f"- {{ forEach: people(LEARNER), activity: a, {SOLO} }}"))
        self.assertEqual({k: i["performers"] for k, i in self.items().items()}, {"a#1": {"LEARNER": ["L1"]}, "a#2": {"LEARNER": ["L2"]}})
        self.assertEqual(self.open("- { wait: w, after: 1h }", learners=())["status"], "REFUSED")

    def test_2_completion_creates_applies_and_goes_on(self):
        self.open(f"""
- {{ activity: a, {T}, outputs: [ {{ name: c, type: Card }}, {{ name: gs, type: Set<Group> }} ],
    effects: [ course.board += $output.c, course.groups = $output.gs, course.x = size(course.groups) ] }}
- {{ activity: b, {T} }}
""")
        self.accepted(self.complete("a#1", "T", c={"ok": True}, gs=[{"label": "one", "members": ["L1", "L2"]}]))
        state = self.api.course()["state"]
        self.assertEqual((state["course"]["board"], state["course"]["groups"], state["course"]["x"]), (["Card#1"], ["group#1"], 0))
        self.assertEqual(list(self.items()), ["b#1"])

    def test_3_a_missing_output_is_named_and_nothing_changes(self):
        self.open(f"- {{ activity: a, {T}, outputs: [ {{ name: v, type: Int }}, {{ name: w, type: Int }} ], effects: [ course.x = $output.v ] }}")
        before = json.dumps([self.api.course(), self.items()])
        receipt = self.complete("a#1", "T", "09:00", v=1)
        self.assertEqual((receipt["status"], receipt["code"], receipt["details"]), ("REFUSED", "INCOMPLETE", {"missing": ["w"]}))
        self.assertEqual(json.dumps([self.api.course(), self.items()]), before)

    def test_4_a_timeout_keeps_what_was_handed_in_and_erases_nothing(self):
        self.open(f"""
- {{ update: u, effects: [ course.x = 5 ] }}
- {{ activity: a, {T}, timeout: 1h, outputs: [ {{ name: v, type: Int }}, {{ name: s, type: String }} ],
    effects: [ course.x = $output.v, course.trace += $output.s ] }}
- {{ activity: b, {T} }}
""")
        self.accepted(self.send("work.contribute", "09:30", "a#1", "T", outputs={"s": "note"}))
        self.api.tick("2027-01-11T10:00:00Z")
        state = self.api.course()["state"]["course"]
        self.assertEqual((state["x"], state["trace"], list(self.items())), (5, ["note"], ["b#1"]))
        self.assertEqual(self.complete("a#1", "T", "10:01")["code"], "CLOSED")

    def test_5_only_the_learner_concerned_is_remediated(self):
        self.open(f"""
- forEach: people(LEARNER)
  activity: a
  type: STUDY
  performers: {{ LEARNER: member }}
  requires: [ member.vip or member.n > 0 ]
  onUnmet: {{ do: {{ activity: help, {SOLO}, effects: [ member.n = 1 ] }}, jumpTo: a }}
""", members={"L1": {"vip": True}})
        self.assertEqual({i["activity"]: i["member"] for i in self.items().values()}, {"a": "L1", "help": "L2"})
        self.accepted(self.complete("help#1", "L2"))
        self.assertEqual({i["member"]: i["activity"] for i in self.items().values()}, {"L1": "a", "L2": "a"})

    def test_6_the_first_choice_counts(self):
        self.open(f"- {{ choice: {{ go: [ {{ activity: a, {T} }} ], stop: [] }}, by: people(TRAINER) }}")
        work = next(iter(self.items()))
        self.accepted(self.complete(work, "U", option="go"))
        self.assertEqual(self.complete(work, "T", option="stop")["code"], "CLOSED")
        self.assertEqual(list(self.items()), ["a#1"])

    def test_7_a_jump_out_of_a_parallel_block_cancels_only_that_block(self):
        self.open(f"""
- parallel:
    inner:
      - {{ activity: start, {T} }}
      - parallel:
          one: [ {{ activity: a, {T}, timeout: 1h, onTimeout: {{ jumpTo: start }} }} ]
          two: [ {{ activity: b, {T} }} ]
    outer: [ {{ activity: z, {T} }} ]
""")
        self.accepted(self.complete("start#1", "T", "09:00"))
        self.api.tick("2027-01-11T10:00:00Z")
        self.assertEqual(sorted(self.items()), ["start#2", "z#1"])
        closed = {e["data"]["work"]: e["data"]["reason"] for e in self.api.events() if e["type"] == "work.closed"}
        self.assertEqual(closed, {"start#1": "COMPLETED", "a#1": "TIMED_OUT", "b#1": "CANCELLED"})


if __name__ == "__main__":
    unittest.main()
