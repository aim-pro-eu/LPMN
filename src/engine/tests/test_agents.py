"""Which agent did the work (API §4, runtime §1, FR-032), and what agents and generators see (FR-017)."""
import unittest

from test_adaptive import CONFIG, VALID, Case
from test_engine import HEAD
from lpmn_engine import CourseApi, load_model
from lpmn_gateway import Gateway

T0 = "2027-01-11T09:00:00Z"
BODY = """
  - process: main
    sequence:
      - activity: make
        type: EXERCISE
        agents: [bot]
        outputs: [ { name: c, type: Card }, { name: level, type: Real }, { name: gs, type: Set<Group> } ]
        effects: [ course.board += $output.c, course.x = 3 ]
        onError: {}
      - activity: together
        type: EXERCISE
        agents: [bot]
        performers: [LEARNER]
        outputs: [ { name: d, type: Card } ]
        effects: [ course.x = 4 ]
      - { activity: call, invokes: lms, with: { sent: 1 } }
      - { choice: { go: [], stop: [] }, by: people(TRAINER) }
"""


class Recorded(unittest.TestCase):
    """`agent` in commands becomes `agentId` in what results."""

    def setUp(self):
        self.api, self.n = CourseApi(load_model(HEAD + BODY), "c", completion={"default": "ANY"}), 0
        self.ok(self.send("course.start", data={"process": "main", "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}}))

    def send(self, type_, work=None, actor=None, **rest):
        self.n += 1
        return self.api.submit({"id": str(self.n), "type": type_, **({"work": {"id": work}} if work else {}),
                                **({"actor": {"id": actor}} if actor else {}), **rest}, T0)

    def ok(self, receipt, code=None):
        self.assertEqual((receipt["status"], receipt.get("code")), ("REFUSED" if code else "ACCEPTED", code), receipt)

    def outputs(self, **values): return {"data": {"outputs": values}}

    def events(self, after): return [(e["type"], e["data"].get("agentId")) for e in self.api.events(after=after)]

    def test_in_everything_that_results(self):
        seq = self.api.seq
        self.ok(self.send("work.contribute", "make#1", "bot", agent="a-1", **self.outputs(level=0.5)))
        self.assertEqual(self.events(seq), [("work.updated", "a-1")])
        seq = self.api.seq
        self.ok(self.send("work.complete", "make#1", "bot", agent="a-2", **self.outputs(c={"ok": True}, gs=[{"members": ["L1"]}])))
        found = self.events(seq)
        self.assertEqual(found[:6], [("artifact.produced", "a-2"), ("group.formed", "a-2"), ("state.changed", "a-2"), ("state.changed", "a-2"),
                                     ("trace.activity_completed", "a-2"), ("work.closed", "a-2")])
        self.assertEqual({agent for _, agent in found[6:]}, {None})           # what follows is not its work
        self.assertEqual(self.api.engine.artifacts["Card#1"].agent_id, "a-2")

    def test_it_is_optional_and_the_last_one_named_counts(self):
        self.ok(self.send("work.contribute", "make#1", "bot", agent="a-1", **self.outputs(level=0.5, c={"ok": True}, gs=[])))
        self.ok(self.send("work.complete", "make#1", "bot"))
        self.assertEqual(self.api.engine.artifacts["Card#1"].agent_id, "a-1")
        self.setUp()
        self.ok(self.send("work.complete", "make#1", "bot", **self.outputs(level=0.5, c={"ok": True}, gs=[])))
        self.assertNotIn("agentId", str(self.api.events()))

    def test_an_agent_that_assists(self):
        """The artifact names it; the state was changed by the work of people."""
        self.test_it_is_optional_and_the_last_one_named_counts()
        self.ok(self.send("work.contribute", "together#1", "bot", agent="a-3", **self.outputs(d={"ok": True})))
        seq = self.api.seq
        self.ok(self.send("work.complete", "together#1", "L1"))
        self.assertEqual({type_ for type_, agent in self.events(seq) if agent}, {"artifact.produced"})

    def test_a_failure(self):
        seq = self.api.seq
        self.ok(self.send("work.fail", "make#1", "bot", agent="a-4", data={"code": "NO"}))
        self.assertEqual(self.events(seq)[:2], [("trace.activity_failed", "a-4"), ("work.closed", "a-4")])

    def test_refused(self):
        for agent in ("", "x" * 201, 7, None, ["a"], {"id": "a"}):
            with self.subTest(agent=agent):
                self.ok(self.send("work.complete", "make#1", "bot", agent=agent), "INVALID_COMMAND")
        self.ok(self.send("course.enrol", agent="a", data={"person": "L2", "roles": ["LEARNER"]}), "INVALID_COMMAND")
        self.ok(self.send("work.complete", "make#1", "bot", agent="x" * 200, **self.outputs(level=1, c={"ok": True}, gs=[])))
        self.ok(self.send("work.complete", "together#1", "L1", agent="a", **self.outputs(d={"ok": True})), "INVALID_COMMAND")
        self.ok(self.send("work.complete", "together#1", "L1", **self.outputs(d={"ok": True})))
        self.ok(self.send("work.complete", "call#1", agent="a", **self.outputs(receipt=1)), "INVALID_COMMAND")
        self.ok(self.send("work.complete", "call#1", **self.outputs(receipt=1)))
        self.ok(self.send("work.complete", "_choice_1#1", "T", agent="a", **self.outputs(option="go")), "INVALID_COMMAND")

    def test_it_gives_no_permission(self):
        self.ok(self.send("work.complete", "make#1", "L1", agent="bot"), "NOT_ALLOWED")
        self.ok(self.send("work.fail", "make#1", "L1", agent="bot", data={"code": "NO"}), "NOT_ALLOWED")
        self.ok(self.send("work.complete", "make#1", "bot", agent="a", **self.outputs(level=1, c={"ok": True}, gs=[])))
        self.ok(self.send("work.complete", "together#1", "bot", agent="a", **self.outputs(d={"ok": True})), "NOT_ALLOWED")    # it only assists


class ThroughTheGateway(Case):
    def test_generator_and_grader(self):
        self.ok(self.give(VALID, agent="gen-1"))
        made = self.trace("trace.fragment_generated", "trace.fragment_bound", "work.closed")
        self.assertEqual([e["data"]["agentId"] for e in made], ["gen-1"] * 3)
        self.assertEqual(self.store.fragments("c")[0]["agentId"], "gen-1")
        self.play(1, 0.9)
        self.g = Gateway(CONFIG, self.store)
        self.complete("grade#1", "grader", "tutor", {"agent": "model-7"}, level=0.8)
        self.assertEqual([e["data"].get("agentId") for e in self.trace("evidence.recorded")], [None, "model-7"])
        self.assertEqual(self.store.command("tutor", f"c{self.n}")["content"]["agent"], "model-7")

    def test_refused_at_once(self):
        """Not held first: the command could never be right."""
        for type_, rest in (("work.complete", {"work": {"ref": "later"}}), ("person.link", {"data": {"person": "L1", "ref": "r"}}),
                            ("course.enrol", {"data": {"person": "L9", "roles": []}})):
            receipt = self.g.submit("console", {"id": type_, "type": type_, "course": "c", "agent": 7, **rest}, "2027-01-11T10:00:00Z")
            self.ok(receipt, "REFUSED", "INVALID_COMMAND")

    def test_kept_over_a_restart_between_two_commands(self):
        self.gives_up("practice#1/1")
        self.complete("followGuide#1", guided={"correct": True})
        self.ok(self.send("tutor", "work.contribute", "grade#1", "grader", agent="model-8", data={"outputs": {"level": 0.7}}))
        self.g = Gateway(CONFIG, self.store)
        self.complete("grade#1", "grader", "tutor")
        self.assertEqual(self.trace("evidence.recorded")[-1]["data"]["agentId"], "model-8")


class Seen(Case):
    """FR-017. More in test_api.py: an agent sees only the state of its work; the process values a generator is given."""

    def test_a_generator_is_given_what_reads_lists_and_nothing_else(self):
        item = self.g.work("tutor")["items"][0]
        self.assertNotIn("private", str(item))
        self.assertEqual(set(item["input"]["state"]), {"member.mastery[@prompting]", "course.topic"})

    def test_a_grader_sees_the_member_and_the_course(self):
        self.gives_up("practice#1/1")
        self.complete("followGuide#1", guided={"correct": True})
        item = self.g.work("tutor")["items"][0]
        self.assertEqual((item["kind"], item["capabilities"]), ("AGENT", {"grader": ["grade", "explain"]}))
        self.assertEqual(set(item["state"]), {"member.mastery", "member.solution", "member.private", "course.topic", "course.solutions"})


if __name__ == "__main__":
    unittest.main()
