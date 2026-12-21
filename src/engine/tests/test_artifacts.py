"""The artifacts of a course: `artifactTypes` and `artifacts` (docs/lpmn-api.md §2, *The state of a course*).
Run: python3 -m unittest discover -s src/engine/tests"""
import json
import pathlib
import random
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from lpmn_engine import CourseApi, load_model                               # noqa: E402
from lpmn_engine.api import _artifact                                       # noqa: E402
from simulate import cast                                                   # noqa: E402
from test_api import send                                                   # noqa: E402

FIXTURES = HERE.parent / "fixtures/artifacts"
EXAMPLES = HERE.parents[3] / "docs/examples"


def start(text, people, members=None, process="main"):
    model = load_model(text)
    a = CourseApi(model, "c")
    a.n = 0
    r = send(a, "course.start", data={"process": process, "people": people, **({"members": members} if members else {})})
    assert r["status"] == "ACCEPTED", r
    return a


def fixture(name, learners=1):
    return start((FIXTURES / f"{name}.yaml").read_text(), {"TRAINER": ["T"], "LEARNER": [f"L{i + 1}" for i in range(learners)]})


def value(s, item):
    """A value that `s` accepts; an id of `uses` where an artifact is asked for."""
    t = s.get("type")
    t = next((x for x in t if x != "null"), None) if isinstance(t, list) else t
    if "enum" in s:
        return s["enum"][0]
    if s.get("x-lpmn-type") == "Human":
        return item["completeBy"][0]
    if s.get("x-lpmn-type"):
        return next((u["artifact"] for u in item["uses"] if isinstance(u, dict)), None)
    if t == "object":
        return {k: value(s["properties"][k], item) for k in s.get("required", [])}
    if t == "array":
        return [value(s["items"], item)] if s.get("minItems") else []
    return {"integer": 3, "number": 0.8, "boolean": True, "string": "text"}.get(t)


def finish(a, **extra):
    """Complete the open work, first item first, skipping to deadlines, until the course ends."""
    while a.status == "RUNNING":
        items = [i for i in a.work()["items"] if i["kind"] in ("PERFORM", "CHOOSE")]
        if not items:
            assert a.next_wakeup, "the course waits for nothing"
            a.tick(a.next_wakeup)
            continue
        i = items[0]
        outputs = {"option": i["accepts"]["option"]["schema"]["enum"][0]} if i["kind"] == "CHOOSE" else \
                  {k: value(o["schema"], i) for k, o in i["accepts"].items() if o["required"]}
        r = send(a, "work.complete", i["id"], i["completeBy"][0], data={"outputs": outputs}, **extra)
        assert r["status"] == "ACCEPTED", r


class Artifacts(unittest.TestCase):
    def test_no_artifact_types(self):
        a = start((HERE.parent / "fixtures/progress/sequence.yaml").read_text(), {"TRAINER": ["T"]})
        self.assertEqual((a.course()["artifactTypes"], a.course()["artifacts"]), ([], []))

    def test_the_types(self):
        """In model order, with the title (null if none) and the declared attributes."""
        self.assertEqual(fixture("agent").course()["artifactTypes"],
                         [{"name": "Feedback", "title": "Feedback on a prompt", "attributes": ["score", "comment"]}])
        self.assertEqual(fixture("revisions", 2).course()["artifactTypes"],
                         [{"name": "Draft", "title": None, "attributes": ["words"]}])

    def test_an_artifact(self):
        """The form of `uses`: the agents of the activity, and the agent's id only when the command gave one."""
        a = fixture("agent")
        item = a.work()["items"][0]
        r = send(a, "work.complete", item["id"], "L1", data={"outputs": {"feedback": {"score": 4, "content": "https://example.org/f"}}})
        self.assertEqual(r["status"], "ACCEPTED", r)
        item = a.work()["items"][0]
        self.assertEqual(item["kind"], "AGENT")
        r = send(a, "work.complete", item["id"], "reviewer", agent="reviewer-7", data={"outputs": {"summary": {"score": 5}}})
        self.assertEqual(r["status"], "ACCEPTED", r)
        now = a.course()["now"]
        self.assertEqual(a.course()["artifacts"], [
            {"artifact": "Feedback#1", "type": "Feedback", "attributes": {"score": 4, "comment": None}, "authors": ["L1"],
             "agents": ["reviewer"], "activity": "reviewPrompt", "createdAt": now, "previous": None,
             "content": "https://example.org/f"},
            {"artifact": "Feedback#2", "type": "Feedback", "attributes": {"score": 5, "comment": None}, "authors": [],
             "agents": ["reviewer"], "activity": "summarise", "createdAt": now, "previous": None,
             "content": None, "agentId": "reviewer-7"}])
        self.assertEqual(a.course()["artifacts"], [_artifact(x) for x in a.engine.artifacts.values()])

    def test_revisions(self):
        """A chain of three versions, and two revisions of the first (metamodel §8: of the same type)."""
        a = fixture("revisions", 2)
        finish(a)
        made = a.course()["artifacts"]
        before = {}
        for x in made:
            if x["previous"]:
                self.assertIn(x["previous"], before)                         # an earlier artifact
                self.assertEqual(before[x["previous"]]["type"], x["type"])
            before[x["artifact"]] = x
        previous = {x["artifact"]: x["previous"] for x in made}
        self.assertEqual(previous, {"Draft#1": None, "Draft#2": "Draft#1", "Draft#3": "Draft#2",
                                    "Draft#4": "Draft#1", "Draft#5": "Draft#1"})
        self.assertEqual([x["authors"] for x in made[3:]], [["L1"], ["L2"]])

    def test_the_order(self):
        """As recorded, also for artifacts of several types recorded at one time, and after a restore (R3)."""
        people, members = cast("SCN01", random.Random(1))
        text = (EXAMPLES / "SCN01-lpmn.yaml").read_text()
        a = start(text, people, members, "firstBusinessPromptWorkshop")
        finish(a)
        made = a.course()["artifacts"]
        self.assertEqual([x["artifact"] for x in made], list(a.engine.artifacts))
        self.assertEqual(made, [_artifact(x) for x in a.engine.artifacts.values()])
        at_once = {}
        for x in made:
            at_once.setdefault(x["createdAt"], set()).add(x["type"])
        self.assertTrue(any(len(types) > 1 for types in at_once.values()), at_once)
        again = CourseApi.restore(load_model(text), "c", json.loads(json.dumps(a.save())))
        self.assertEqual(again.course()["artifacts"], made)
        self.assertEqual(again.course()["artifactTypes"], a.course()["artifactTypes"])


if __name__ == "__main__":
    unittest.main()
