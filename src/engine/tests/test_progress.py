"""The state of a course: `competences`, `progress` and `runs` (docs/lpmn-api.md §2, *The state of a course*).
Run: python3 -m unittest discover -s src/engine/tests"""
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from lpmn_engine import CourseApi, load_model                               # noqa: E402
from test_api import complete, send                                         # noqa: E402

FIXTURES = HERE.parent / "fixtures/progress"


def course(fixture, learners=1):
    model = load_model((FIXTURES / f"{fixture}.yaml").read_text())
    a = CourseApi(model, "c")
    a.n = 0
    r = send(a, "course.start", data={"process": "main", "people": {
        "TRAINER": ["T"], "LEARNER": [f"L{i + 1}" for i in range(learners)]}})
    assert r["status"] == "ACCEPTED", r
    a.model_ = model
    return a


def done(a, activity, n=0, **outputs):
    """Complete the `n`-th open work item of `activity`, as the first person who may."""
    item = [i for i in a.work()["items"] if i["activity"] == activity][n]
    r = complete(a, item["id"], item["completeBy"][0], **outputs)
    assert r["status"] == "ACCEPTED", r


def choose(a, option):
    item = next(i for i in a.work()["items"] if i["kind"] == "CHOOSE")
    r = complete(a, item["id"], "T", option=option)
    assert r["status"] == "ACCEPTED", r


def status(a): return {p["activity"]: p["status"] for p in a.course()["progress"]}


def runs(a, activity): return next(p["runs"] for p in a.course()["progress"] if p["activity"] == activity)


def counts(started=0, open=0, completed=0, timedOut=0, failed=0, cancelled=0):
    return {"started": started, "open": open, "completed": completed, "timedOut": timedOut, "failed": failed,
            "cancelled": cancelled}


class Progress(unittest.TestCase):
    def test_a_sequence(self):
        """*Can still start*, a sequence at position i: the nodes at positions ≥ i (runtime §3.2)."""
        a = course("sequence")
        self.assertEqual(status(a), {"a": "OPEN", "b": "NOT_REACHED", "c": "NOT_REACHED"})
        self.assertEqual(runs(a, "a"), counts(1, open=1))
        done(a, "a")
        self.assertEqual(status(a), {"a": "COMPLETED", "b": "OPEN", "c": "NOT_REACHED"})
        self.assertEqual(runs(a, "a"), counts(1, completed=1))
        done(a, "b", v=1)
        done(a, "c")
        self.assertEqual((a.course()["status"], set(status(a).values())), ("COMPLETED", {"COMPLETED"}))

    def test_the_entries(self):
        p = course("sequence").course()["progress"]
        self.assertEqual([(e["activity"], e["title"], e["process"], e["depth"]) for e in p],
                         [("a", "Read the card", "main", 0), ("b", None, "main", 0), ("c", None, "main", 0)])

    def test_a_failed_course(self):
        """In an ended course nothing can start: no `NOT_REACHED` and no `OPEN` remain."""
        a = course("sequence")
        done(a, "a")
        done(a, "b", v=0)                                                    # breaks `ensure`, no handler
        self.assertEqual(a.course()["status"], "FAILED")
        self.assertEqual(status(a), {"a": "COMPLETED", "b": "COMPLETED", "c": "SKIPPED"})
        self.assertEqual(runs(a, "b"), counts(1, failed=1))

    def test_branches(self):
        """An `if`: the branch its condition chose. A choice: every branch until it is made (runtime §1.4, §3.2)."""
        a = course("branches")
        self.assertEqual(status(a), {"first": "OPEN", "high": "NOT_REACHED", "low": "NOT_REACHED",
                                     "l": "NOT_REACHED", "r": "NOT_REACHED"})
        done(a, "first")
        self.assertEqual(status(a), {"first": "COMPLETED", "high": "SKIPPED", "low": "OPEN",
                                     "l": "NOT_REACHED", "r": "NOT_REACHED"})
        done(a, "low")
        self.assertEqual((status(a)["l"], status(a)["r"]), ("NOT_REACHED", "NOT_REACHED"))   # offered, not made
        choose(a, "right")
        self.assertEqual((status(a)["l"], status(a)["r"]), ("SKIPPED", "OPEN"))
        done(a, "r")
        self.assertEqual(set(status(a).values()), {"COMPLETED", "SKIPPED"})

    def test_for_each(self):
        """A forEach: its body, while runs are running or still to start (runtime §3.3)."""
        a = course("foreach", learners=3)
        self.assertEqual((status(a)["a"], runs(a, "a")), ("OPEN", counts(3, open=3)))
        done(a, "a")
        done(a, "a")
        self.assertEqual((status(a)["a"], runs(a, "a")), ("OPEN", counts(3, open=1, completed=2)))
        done(a, "a")
        self.assertEqual(status(a), {"a": "COMPLETED", "z": "OPEN"})

    def test_calls(self):
        """A running activity with `calls` reaches the process it runs (runtime §4.7). A process called by
        two activities is listed once, under the first, with the counts of both calls."""
        a = course("calls")
        c = a.course()
        self.assertEqual([(e["activity"], e["process"], e["depth"]) for e in c["progress"]],
                         [("before", "main", 0), ("first", "main", 0), ("inner", "sub", 1), ("last", "sub", 1),
                          ("second", "main", 0)])
        self.assertEqual(c["runs"], [])
        done(a, "before")
        c = a.course()
        self.assertEqual(c["runs"], [{"process": "sub", "calledBy": "first#1", "member": None, "group": None,
                                      "inputs": {"n": 1}, "outputs": {"done": False}}])
        self.assertEqual(status(a), {"before": "COMPLETED", "first": "OPEN", "inner": "OPEN", "last": "NOT_REACHED",
                                     "second": "NOT_REACHED"})
        done(a, "inner")
        done(a, "last")
        self.assertEqual(a.course()["runs"][0]["calledBy"], "second#1")       # the first call has ended
        self.assertEqual((status(a)["first"], status(a)["inner"], runs(a, "inner")),
                         ("COMPLETED", "OPEN", counts(2, open=1, completed=1)))
        self.assertEqual(runs(a, "first"), counts(1, completed=1))           # it had no work item of its own
        done(a, "inner")
        done(a, "last")
        self.assertEqual((a.course()["status"], a.course()["runs"]), ("COMPLETED", []))
        self.assertEqual(set(status(a).values()), {"COMPLETED"})

    def test_parallel(self):
        """A parallel block: its branches that have not ended (runtime §3.2)."""
        a = course("parallel")
        self.assertEqual(status(a), {"a": "OPEN", "b": "OPEN", "c": "NOT_REACHED", "d": "NOT_REACHED"})
        done(a, "a")
        self.assertEqual(status(a), {"a": "COMPLETED", "b": "OPEN", "c": "NOT_REACHED", "d": "NOT_REACHED"})

    def test_repeat(self):
        """A repeat: its body, until the block ends."""
        a = course("repeat")
        done(a, "a")
        self.assertEqual((status(a)["a"], runs(a, "a")), ("OPEN", counts(1, completed=1)))    # it can start again
        done(a, "b", v=1)
        self.assertEqual(runs(a, "a"), counts(2, open=1, completed=1))
        done(a, "a")
        done(a, "b", v=1)                                                    # `until` holds
        self.assertEqual(status(a), {"a": "COMPLETED", "b": "COMPLETED", "z": "OPEN"})

    def test_a_jump_back(self):
        """A jump back (runtime §4.10) makes a `COMPLETED` activity `OPEN` again."""
        a = course("jump")
        done(a, "a")
        self.assertEqual(status(a)["a"], "COMPLETED")
        done(a, "b", v=0)                                                    # `onError` jumps to `a`
        self.assertEqual((status(a)["a"], runs(a, "a")), ("OPEN", counts(2, open=1, completed=1)))
        self.assertEqual((status(a)["b"], runs(a, "b")), ("OPEN", counts(1, failed=1)))   # reached again after `a`

    def test_competences(self):
        """Every competence, in model order, also when nobody has a value for it."""
        c = course("sequence").course()
        self.assertEqual(c["competences"], [{"name": "c1", "title": "Writing a first prompt"}, {"name": "c2", "title": None}])
        self.assertEqual(c["state"]["members"]["L1"]["mastery"], {})

    def test_after_a_restart(self):
        """The counts come from the saved state: they are the same after a restore."""
        a = course("calls")
        for activity in ("before", "inner", "last"):
            done(a, activity)
        saved = json.loads(json.dumps(a.save()))
        b = CourseApi.restore(a.model_, "c", saved)
        self.assertEqual((b.course()["progress"], b.course()["runs"]), (a.course()["progress"], a.course()["runs"]))


if __name__ == "__main__":
    unittest.main()
