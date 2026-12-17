"""Adaptive activities (runtime §3.8): the acceptance scenarios of User Story 5, and what is kept of each fragment."""
import copy
import unittest

from support import FIXTURES, check_store
from lpmn_config import EngineConfig
from lpmn_engine import CourseApi, load_model
from lpmn_gateway import Gateway
from lpmn_store import Store

TEXT = (FIXTURES / "adaptive.yaml").read_text()
CONFIG = EngineConfig("adapters: { console: { manages: true, observes: [facts, trace] }, tutor: {} }")
RULES = "course: main\nroutes: [ { kind: GENERATE, to: tutor }, { kind: AGENT, to: tutor }, { to: console } ]\ncompletion: { default: ANY }\n"
# what the simulated generator returns; `grading` gives the level that decides whether the goal is reached
VALID = {"process": "made", "strategies": ["workedExamples"], "outputs": [{"name": "found", "type": "Int", "default": 0}, {"name": "result", "type": "Solution | null"}],
         "sequence": [
    {"activity": "solve", "type": "EXERCISE", "modality": "ONLINE_ASYNC", "duration": "30min", "performers": ["LEARNER"], "resources": ["lab"],
     "outputs": [{"name": "mine", "type": "Solution"}], "effects": ["process.result = $output.mine"]},
    {"forEach": "people(LEARNER)", "activity": "check", "type": "ASSESSMENT", "performers": {"LEARNER": "member"},
     "outputs": [{"name": "attained", "type": "Real"}], "effects": ["member.mastery[@prompting] = $output.attained"]}]}


def changed(**more): return {**copy.deepcopy(VALID), **more}


def with_activity(**more):
    """The valid fragment with its first activity changed."""
    out = copy.deepcopy(VALID)
    out["sequence"][0].update(more)
    return out


class Case(unittest.TestCase):
    """One learner and a gateway, so that what is stored is checked too."""

    def setUp(self):
        self.store, self.n = Store(), 0
        self.addCleanup(self.store.close)
        self.g = Gateway(CONFIG, self.store)
        self.store.save_model("adaptivePractice", TEXT, RULES, "2027-01-11T08:00:00Z", None, [])
        self.ok(self.send("console", "course.start", data={"model": {"name": "adaptivePractice"}, "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}}))

    def send(self, adapter, type_, work=None, actor=None, **rest):
        self.n += 1
        return self.g.submit(adapter, {"id": f"c{self.n}", "type": type_, "course": "c", **({"work": {"id": work}} if work else {}),
                                       **({"actor": {"id": actor}} if actor else {}), **rest}, f"2027-01-11T{9 + self.n // 60:02}:{self.n % 60:02}:00Z")

    def ok(self, receipt, status="ACCEPTED", code=None):
        self.assertEqual((receipt["status"], receipt.get("code")), (status, code), receipt)
        return receipt

    def give(self, process, work="practice#1/1", **rest): return self.send("tutor", "work.complete", work, data={"outputs": {"process": process}}, **rest)

    def complete(self, work, actor="L1", adapter="console", more=None, **outputs):
        return self.ok(self.send(adapter, "work.complete", work, actor, data={"outputs": outputs}, **(more or {})))

    def gives_up(self, work, actor=None, **rest): return self.ok(self.send("tutor", "work.fail", work, actor, data={"code": "TIRED"}, **rest))

    def play(self, n, level):
        """Do the work of the n-th valid fragment."""
        self.complete(f"solve#{n}", mine={"correct": True})
        self.complete(f"check#{n}", attained=level)

    def open(self): return [i["id"] for a in ("console", "tutor") for i in self.g.work(a)["items"]]

    def trace(self, *types): return [e for e in self.store.log("c") if e["type"] in types]


class Acceptance(Case):
    def test_1_what_the_generator_is_given(self):
        item = self.g.work("tutor")["items"][0]
        self.assertEqual((item["id"], item["kind"], item["capabilities"]), ("practice#1/1", "GENERATE", {"tutor": ["generate-practice"]}))
        self.assertEqual(item["input"], {
            "generator": "tutor", "iteration": 1, "maxIterations": 2, "performers": {"LEARNER": ["L1"]},
            "goals": [{"goal": "G_prompt", "competence": "prompting", "targetLevel": 0.6}], "outputs": {"result": "Solution | null"},
            "constraints": {"maxActivities": 3, "maxDuration": "2h", "modalities": ["ONLINE_ASYNC"], "types": ["STUDY", "EXERCISE", "ASSESSMENT"],
                            "requiredTypes": ["EXERCISE"], "lastType": "ASSESSMENT", "agents": ["grader"], "resources": ["lab"], "strategies": ["workedExamples"]},
            "state": {"member.mastery[@prompting]": 0.0, "course.topic": "prompts"}})
        self.give(VALID), self.play(1, 0.9)
        self.gives_up("grade#1", "grader")
        self.complete("gradeByHand#1", "T", levelByHand=0.9)
        everything = self.g.work("tutor")["items"][0]["input"]["state"]       # `extend` has no `reads`
        self.assertEqual(set(everything), {"course.topic", "course.solutions"})

    def test_2_every_reason_for_a_refusal(self):
        for process, rule, parts in (
                (with_activity(colour="red"), "notation 1.1", ["colour"]),
                (with_activity(effects=["member.nope = 1"]), "12.5", ["member.nope"]),
                (with_activity(modality="IN_PERSON"), "12.7", ["modalities", "IN_PERSON"]),
                (with_activity(duration="3h"), "12.7", ["longer than 2h"]),
                (with_activity(type="STUDY"), "12.7", ["no EXERCISE"]),
                (with_activity(agents=["tutor"]), "12.7", ["agents", "tutor"]),
                (changed(strategies=["peerTeaching"]), "12.7", ["strategies", "peerTeaching"]),
                (changed(outputs=[{"name": "result", "type": "Int", "default": 0}]), "12.7", ["result"]),
                (changed(roles={"LEARNER": "2..*"}), "12.7", ["2..* LEARNER"]),
                (changed(sequence=VALID["sequence"][::-1]), "12.7", ["last activity"]),
                ("no process", "notation 1.1", [])):
            with self.subTest(parts or process):
                problems = self.ok(self.give(process), "REFUSED", "INVALID_FRAGMENT")["details"]["problems"]
                self.assertEqual(set(problems[0]), {"rule", "severity", "element", "message", "line", "column"})
                for part in parts:
                    self.assertTrue(any(part in p["message"] and p["rule"] == rule for p in problems), problems)
                self.assertEqual(self.open(), ["practice#1/1"])               # it can be tried again
        several = with_activity(modality="IN_PERSON", duration="3h", effects=["member.nope = 1"])
        self.assertEqual({p["rule"] for p in self.give(several)["details"]["problems"]}, {"12.5", "12.7"})
        self.ok(self.give(None), "REFUSED", "INCOMPLETE")
        self.ok(self.give(VALID))
        self.assertEqual(self.open(), ["solve#1"])

    def test_2_an_unsound_fragment(self):
        """Its first activity has the lab, and calls a process that needs it too."""
        call = {"activity": "both", "calls": "guidedPractice", "type": "EXERCISE", "performers": ["LEARNER"], "resources": ["lab"]}
        receipt = self.ok(self.give(changed(sequence=[call, VALID["sequence"][1]])), "REFUSED", "INVALID_FRAGMENT")
        self.assertEqual([p["rule"] for p in receipt["details"]["problems"]], ["runtime 3.8"])
        self.assertIn("followGuide waits for lab", receipt["message"])
        self.assertEqual(self.open(), ["practice#1/1"])
        call.pop("resources")
        self.ok(self.give(changed(sequence=[call, VALID["sequence"][1]])))

    def test_2_a_room_that_the_adaptive_activity_holds(self):
        """What the activities around a fragment hold is not free for it."""
        text = TEXT.replace("            uses: course.solutions\n", "            uses: course.solutions\n            resources: [lab]\n")
        api = CourseApi(load_model(text), "c")
        api.submit({"id": "1", "type": "course.start", "data": {"process": "main", "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}}}, "2027-01-11T09:00:00Z")
        receipt = api.submit({"id": "2", "type": "work.complete", "work": {"id": "practice#1/1"}, "data": {"outputs": {"process": VALID}}}, "2027-01-11T09:01:00Z")
        self.assertIn("solve waits for lab", self.ok(receipt, "REFUSED", "INVALID_FRAGMENT")["message"])

    def test_3_another_fragment_then_the_fallback(self):
        self.ok(self.give(VALID))
        self.play(1, 0.3)
        self.assertEqual(self.open(), ["practice#1/2"])                       # the goal is not reached, and one iteration remains
        self.assertEqual(self.g.work("tutor")["items"][0]["input"]["state"]["member.mastery[@prompting]"], 0.3)
        self.ok(self.give(VALID, "practice#1/2"))
        self.play(2, 0.4)
        self.assertEqual(self.open(), ["followGuide#1"])
        self.complete("followGuide#1", guided={"correct": False})
        self.assertEqual(self.open(), ["grade#1"])
        check_store(self, self.store)

    def test_3_the_goal_is_reached(self):
        self.ok(self.give(VALID))
        self.play(1, 0.6)
        self.assertEqual(self.open(), ["grade#1"])
        self.assertEqual(self.g.course("console", "c")["state"]["members"]["L1"]["solution"], "Solution#1")

    def test_3_no_fragment(self):
        self.gives_up("practice#1/1")
        self.assertEqual(self.open(), ["followGuide#1"])
        self.complete("followGuide#1", guided={"correct": True})
        self.complete("grade#1", "grader", "tutor", level=0.8)
        self.gives_up("extend#1/1")                                               # no fallback: onError
        self.assertEqual(self.trace("trace.activity_failed")[-1]["data"]["code"], "ADAPTATION_FAILED")
        self.assertEqual(self.open(), ["discuss#1"])
        self.complete("discuss#1", "T")
        self.assertEqual(self.g.course("console", "c")["status"], "COMPLETED")
        check_store(self, self.store)

    def test_4_a_grader_that_cannot(self):
        self.gives_up("practice#1/1")
        self.complete("followGuide#1", guided={"correct": True})
        self.gives_up("grade#1", "grader")
        self.assertEqual(self.trace("trace.activity_failed")[-1]["data"]["code"], "AGENT_FAILED")
        self.assertEqual(self.open(), ["gradeByHand#1"])

    def test_5_who_graded(self):
        for agent, more in (("model-7@example", {"agent": "model-7@example"}), (None, {})):
            with self.subTest(agent=agent):
                self.doCleanups(), self.setUp()
                self.gives_up("practice#1/1")
                self.complete("followGuide#1", guided={"correct": True})
                self.complete("grade#1", "grader", "tutor", more, level=0.8)
                evidence = self.trace("evidence.recorded")[-1]["data"]
                self.assertEqual((evidence["actor"], evidence.get("agentId"), evidence["value"]), ("grader", agent, 0.8))


class Kept(Case):
    def test_every_fragment_is_stored(self):
        """Runtime §1.8; data-model.md, fragment."""
        self.ok(self.give(with_activity(duration="3h"), agent="gen-1"), "REFUSED", "INVALID_FRAGMENT")
        self.ok(self.give([1, {"a": None}]), "REFUSED", "INVALID_FRAGMENT")
        self.ok(self.give(VALID, agent="gen-2"))
        self.play(1, 0.3)
        self.ok(self.give(VALID, "practice#1/2"))
        kept = self.store.fragments("c")
        self.assertEqual([(f["instance"], f["iteration"], f["attempt"], f["status"], f["agentId"]) for f in kept], [
            ("practice#1", 1, 1, "DISCARDED", "gen-1"), ("practice#1", 1, 2, "DISCARDED", None), ("practice#1", 1, 3, "BOUND", "gen-2"),
            ("practice#1", 2, 1, "BOUND", None)])
        self.assertEqual([f["validation"]["valid"] for f in kept], [False, False, True, True])
        self.assertIn("longer than 2h", kept[0]["validation"]["issues"][0]["message"])
        self.assertEqual((kept[1]["process"], kept[2]["process"], kept[2]["generator"]), ([1, {"a": None}], VALID, "tutor"))
        self.assertEqual(kept[3]["input"], {"state": {"member.mastery[@prompting]": 0.3, "course.topic": "prompts"}, "uses": []})

    def test_every_fragment_is_logged(self):
        """FRAGMENT_GENERATED and FRAGMENT_BOUND (runtime §1.10); a refused one changes nothing else."""
        before = self.g.course("console", "c")["state"]
        self.ok(self.give(with_activity(duration="3h")), "REFUSED", "INVALID_FRAGMENT")
        self.assertEqual(self.g.course("console", "c")["state"], before)
        self.ok(self.give(VALID))
        found = self.trace("trace.fragment_generated", "trace.fragment_bound")
        self.assertEqual([(e["type"].split("_")[1], e["data"].get("attempt"), e["data"].get("valid")) for e in found], [
            ("generated", 1, False), ("generated", 2, True), ("bound", None, None)])
        self.assertEqual((found[0]["data"]["target"], found[0]["data"]["fragment"], found[0]["data"]["actor"]), ("practice#1", "made", "tutor"))

    def test_what_the_generator_saw_is_kept_though_the_state_changes(self):
        """Runtime §1.8, inputSnapshot: also after a restart."""
        self.gives_up("practice#1/1")
        self.complete("followGuide#1", guided={"correct": True})
        self.complete("grade#1", "grader", "tutor", level=0.8)
        shown = self.g.work("tutor")["items"][0]["input"]["state"]
        self.g._live["c"].api.engine.course.attributes["topic"] = "something else"
        c = self.g._live["c"]
        self.g._save(c)
        self.g = Gateway(CONFIG, self.store)
        self.assertEqual(self.g.work("tutor")["items"][0]["input"]["state"], shown)
        self.ok(self.give({"process": "more", "sequence": [{"wait": "pause", "after": "1h"}]}, "extend#1/1"))
        self.assertEqual(self.store.fragments("c")[-1]["input"]["state"], shown)

    def test_deleted_with_the_course(self):
        """FR-031."""
        self.ok(self.give(VALID, agent="gen-of-L1"))
        self.play(1, 0.9)
        self.complete("grade#1", "grader", "tutor", level=0.8)
        self.ok(self.give({"process": "more", "sequence": [{"wait": "pause", "after": "1h"}]}, "extend#1/1"))
        self.g.tick("2027-01-12T09:00:00Z")
        self.assertEqual(len(self.store.fragments("c")), 2)
        self.store.delete_course("c", self.g.now)
        self.assertEqual(self.store.fragments("c"), [])

    def test_a_running_fragment_survives_a_restart(self):
        self.ok(self.give(VALID))
        self.g = Gateway(CONFIG, self.store)
        self.play(1, 0.9)
        self.assertEqual(self.open(), ["grade#1"])


if __name__ == "__main__":
    unittest.main()
