"""Soundness of generated fragments (runtime §3.8, research R8). What each fragment needs is in its text."""
import itertools
import random
import time
import unittest
import unittest.mock
from collections import Counter

from support import ROOT                                                    # noqa: F401  (sets the path)
from lpmn_engine import Engine, load_model
from lpmn_engine import model as M
from lpmn_engine import soundness
from lpmn_engine.model import load_yaml

ROOMS = """
model: rooms
competences: [ { name: c1 } ]
goals: [ { name: G1, competence: c1, targetLevel: 0.5 } ]
state: { course: [ { name: x, type: Int, default: 0 }, { name: groups, type: Set<Group>, default: [] } ] }
resources: [ { name: lab, type: LAB, capacity: 1 }, { name: hall, type: ROOM, capacity: 1 }, { name: big, type: ROOM, capacity: 2 }, { name: book, type: DOCUMENT, uri: "urn:x:book" } ]
agents: [ { name: bot }, { name: busy } ]
processes:
  - process: main
    sequence: [ { activity: start, type: STUDY, performers: [TRAINER] } ]
  - process: inLab
    sequence: [ { activity: useLab, type: STUDY, performers: [LEARNER], resources: [lab] } ]
  - process: inHall
    sequence: [ { activity: useHall, type: STUDY, performers: [LEARNER], resources: [hall] } ]
  - process: anywhere
    sequence: [ { activity: useNothing, type: STUDY, performers: [LEARNER] } ]
"""
MODEL = load_model(ROOMS)
ADAPTIVE = ROOMS.replace("{ activity: start, type: STUDY, performers: [TRAINER] }",
                         "{ activity: f, goals: [G1], performers: [LEARNER], adaptive: { until: true } }")
FREE = {"lab": 1, "hall": 1, "big": 2, "busy": 1}
WHO = "performers: [LEARNER]"
ACT = f"type: STUDY, {WHO}"


def problems(sequence, learners=2, free=None):
    """What is said about the fragment with this sequence, which must be valid apart from that."""
    raw = {"process": "made", "sequence": load_yaml(sequence)}
    fragment, issues = M.check_fragment(MODEL, raw)
    assert not issues, issues
    return soundness.check(MODEL, fragment, {"LEARNER": range(learners), "TRAINER": ["T"]}, {**FREE, **(free or {})})


class Sound(unittest.TestCase):
    def test_every_kind_of_block(self):
        lab = lambda name, more="": f"{{ activity: {name}, {ACT}, resources: [lab]{more} }}"
        for name, sequence in {
            "update and wait": "- { update: u, effects: [ course.x = 1 ] }\n- { wait: w, after: 1h }\n- { wait: v, at: now() }",
            "sequence": f"- {lab('a')}\n- {lab('b')}",
            "if": f"- if: course.x > 1\n  then: [ {lab('a')} ]\n  else: [ {lab('b')} ]",
            "parallel": f"- parallel: {{ one: [ {lab('a')} ], two: [ {lab('b')}, {lab('c')} ], three: [ {{ activity: d, {ACT} }} ] }}",
            "choice": f"- choice: {{ go: [ {lab('a')} ], stop: [] }}\n  by: people(TRAINER)",
            "repeat": f"- repeat: [ {lab('a')} ]\n  until: course.x > 1\n  maxIterations: 3",
            "forEach": f"- {{ forEach: people(LEARNER), activity: a, {ACT}, resources: [lab] }}",
            "in turns": f"- {{ forEach: people(LEARNER), concurrency: SEQUENTIAL, activity: a, {ACT}, resources: [lab], agents: [busy] }}",
            "some of them": f"- {{ forEach: people(LEARNER), completion: {{ atLeast: 1 }}, activity: a, {ACT}, resources: [lab] }}",
            "until a time": f"- {{ forEach: people(LEARNER), completion: {{ timeout: 1h }}, activity: a, {ACT}, resources: [lab] }}",
            "handlers": f"""
- activity: a
  type: STUDY
  {WHO}
  resources: [lab]
  timeout: 1h
  requires: [ course.x > 1 ]
  onUnmet: {{ do: {lab('help')}, jumpTo: a, exhausted: PROCEED }}
  onTimeout: {{ do: {lab('remind')} }}
  onError: {{ jumpTo: a, exhausted: SKIP }}
""",
            "a jump out of a block": f"- {lab('a')}\n- parallel: {{ one: [ {lab('b', ', onError: { jumpTo: a }')} ], two: [ {lab('c')} ] }}",
            "a jump into a branch": f"- if: course.x > 1\n  then: [ {lab('a')} ]\n- {lab('b', ', onError: { jumpTo: a }')}",
            "a call in another room": f"- {{ activity: a, calls: inLab, {WHO}, resources: [hall] }}",
            "a process without rooms": f"- {{ activity: a, calls: anywhere, {WHO}, resources: [lab] }}",
            "an adaptive activity": f"- {{ activity: a, {WHO}, goals: [G1], resources: [lab], adaptive: {{ until: true, fallback: inHall }} }}",
            "a book is not limited": f"- {{ activity: a, calls: anywhere, {WHO}, resources: [book], agents: [bot] }}",
        }.items():
            with self.subTest(name):
                self.assertEqual(problems(sequence), [])

    def test_blocks_without_rooms_cost_nothing(self):
        """Otherwise a large fragment that is sound by construction would be refused for its size."""
        branches = "\n".join(f"    b{i}: [ {', '.join(f'{{ activity: a{i}_{k}, {ACT} }}' for k in range(5))} ]" for i in range(12))
        with unittest.mock.patch.object(soundness, "MAX_STATES", 10):
            self.assertEqual(problems("- parallel:\n" + branches), [])


class Unsound(unittest.TestCase):
    def stuck(self, sequence, *parts, **more):
        found = problems(sequence, **more)
        self.assertEqual(len(found), 1, found)
        self.assertEqual((found[0].rule, found[0].severity), ("runtime 3.8", "ERROR"))
        for part in parts:
            self.assertIn(part, found[0].message)
        return found[0]

    def test_a_room_that_the_called_process_also_needs(self):
        call = f"- {{ activity: a, calls: inLab, {WHO}, resources: [lab]%s }}"
        self.assertEqual(self.stuck(call % "", "useLab waits for lab").element, "useLab")
        self.stuck(call % ", onError: { exhausted: SKIP }", "useLab waits for lab")      # nothing fails while it waits
        self.assertEqual(problems(call % ", timeout: 1h"), [])                # the limit of the caller ends the waiting
        self.assertEqual(problems(call % "", free={"lab": 2}), [])

    def test_the_fallback_of_an_adaptive_activity(self):
        self.stuck(f"- {{ activity: a, {WHO}, goals: [G1], resources: [lab], adaptive: {{ until: true, fallback: inLab }} }}", "useLab waits for lab")

    def test_two_runs_competing_for_two_rooms(self):
        runs = (f"- forEach: people(LEARNER)\n  %ssequence:\n    - {{ activity: a, calls: inHall, {WHO}, resources: [lab] }}\n"
                f"    - {{ activity: b, calls: inLab, {WHO}, resources: [hall] }}")
        self.stuck(runs % "", "useHall waits for hall", "useLab waits for lab")
        self.assertEqual(problems(runs % "concurrency: SEQUENTIAL\n  "), [])
        self.assertEqual(problems(runs % "", learners=1), [])                 # nobody to compete with
        self.assertEqual(problems(runs % "completion: { timeout: 2h }\n  "), [])
        part = runs.replace("people(LEARNER)", "filter(p in people(LEARNER) where p in people(LEARNER))") % ""
        self.assertEqual((problems(part, learners=1), len(problems(part))), ([], 1))
        self.stuck(runs.replace("people(LEARNER)", "course.groups") % "", "waits", learners=1)      # how many is not known

    def test_two_branches_competing_for_two_rooms(self):
        self.stuck(f"- parallel:\n    one: [ {{ activity: a, calls: inHall, {WHO}, resources: [lab] }} ]\n"
                   f"    two: [ {{ activity: b, calls: inLab, {WHO}, resources: [hall] }} ]", "useHall waits for hall", "useLab waits for lab")

    def test_an_end_that_is_never_reached(self):
        one = f"- {{ activity: a, {ACT}, resources: [lab], timeout: 1h }}"
        self.stuck(one, "a waits for lab", free={"lab": 0})                   # its time limit counts only once it runs
        self.stuck(f"- {{ activity: a, {ACT}, agents: [busy] }}", "a waits for busy", free={"busy": 0})
        self.stuck(f"- if: course.x > 1\n  then: [ {{ activity: a, {ACT}, resources: [lab] }} ]", "lab", free={"lab": 0})      # in one branch only

    def test_it_can_only_fail(self):
        nobody = f"- {{ forEach: people(LEARNER), completion: {{ atLeast: %s }}, activity: a, {ACT} }}"
        self.assertIn("never complete", problems(nobody % 1, learners=0)[0].message)
        self.assertEqual(problems(nobody % 0, learners=0), [])

    def test_the_limit_on_states(self):
        rooms = "\n".join(f"    b{i}: [ {{ activity: a{i}, {ACT}, resources: [big] }}, {{ activity: c{i}, {ACT}, resources: [big] }} ]" for i in range(4))
        self.assertEqual(problems("- parallel:\n" + rooms), [])
        with unittest.mock.patch.object(soundness, "MAX_STATES", 20):
            self.assertIn("more than 20 states", problems("- parallel:\n" + rooms)[0].message)

    def test_a_hostile_fragment_is_refused_in_time(self):
        branches = "\n".join(f"    b{i}: [ {{ activity: a{i}, {ACT}, resources: [big] }}, {{ activity: c{i}, {ACT}, resources: [big] }} ]" for i in range(25))
        began = time.monotonic()
        self.assertIn("more than", problems("- parallel:\n" + branches)[0].message)
        print(f"\nsoundness: {soundness.MAX_STATES} states in {time.monotonic() - began:.1f} s")

    def test_the_same_answer_every_time(self):
        """FR-012."""
        sequence = (f"- parallel:\n    one: [ {{ activity: a, calls: inHall, {WHO}, resources: [lab] }} ]\n"
                    f"    two: [ {{ activity: b, calls: inLab, {WHO}, resources: [hall] }} ]")
        self.assertEqual(len({str(problems(sequence)) for _ in range(5)}), 1)


class AgainstTheEngine(unittest.TestCase):
    """Random fragments, run by the engine in random ways: one that was found sound never gets stuck."""

    def sequence(self, rng, names, depth):
        return [self.node(rng, names, depth) for _ in range(rng.randint(1, 2))]

    def node(self, rng, names, depth):
        name = f"n{next(names)}"
        rooms = rng.sample(["lab", "hall", "big"], rng.choice([0, 1, 1, 2]))
        limit = {"timeout": "1h"} if rng.random() < 0.1 else {}
        kind = rng.choice(["activity", "call", "call", "parallel", "if", "forEach", "repeat"] if depth else ["activity", "call"])
        if kind == "activity":
            return {"activity": name, "type": "STUDY", "performers": ["LEARNER"], "resources": rooms, **limit}
        if kind == "call":
            return {"activity": name, "calls": rng.choice(["inLab", "inHall", "anywhere"]), "performers": ["LEARNER"], "resources": rooms, **limit}
        inside = lambda: self.sequence(rng, names, depth - 1)
        return {"parallel": lambda: {"parallel": {"one": inside(), "two": inside()}},
                "if": lambda: {"if": rng.choice(["true", "false"]), "then": inside(), "else": inside()},
                "forEach": lambda: {"forEach": "people(LEARNER)", "sequence": inside()},
                "repeat": lambda: {"repeat": inside(), "until": "false", "maxIterations": 2}}[kind]()

    def test_random_fragments(self):
        rng, seen = random.Random(7), Counter()
        start = load_model(ADAPTIVE)
        for _ in range(400):
            raw = {"process": "made", "sequence": self.sequence(rng, itertools.count(), 2)}
            fragment, issues = M.check_fragment(start, raw)
            if issues:                                                       # a forEach in a forEach
                continue
            sound = not soundness.check(start, fragment, {"LEARNER": range(2)}, {"lab": 1, "hall": 1, "big": 2})
            stuck = any(self.stuck(start, fragment, raw, rng) for _ in range(12))
            self.assertFalse(sound and stuck, raw)
            seen[sound, stuck] += 1
        self.assertGreater(min(seen[True, False], seen[False, True]), 50, seen)
        print(f"\nsoundness: {seen[True, False]} random fragments sound and never stuck, {seen[False, True]} unsound and stuck, "
              f"{seen[False, False]} unsound and not seen stuck")

    @staticmethod
    def stuck(model, fragment, raw, rng):
        eng = Engine(model)
        eng.start("main", {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]})
        eng._awaiting("f#1", "FRAGMENT").bind_fragment(fragment, raw, None)      # without the check, to see what would happen
        eng._drain()
        while eng.status == "RUNNING":
            work = eng.open_instances("PEOPLE")
            if work:
                eng.done(rng.choice(work).id, "L1")
            elif eng.next_timer():
                eng.advance(eng.next_timer().isoformat())
            else:
                return True
        return False


if __name__ == "__main__":
    unittest.main()
