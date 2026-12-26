"""Saving and restoring a course (specs/001-lpmn-execution-engine/contracts/snapshot.md, rules 1 to 5).

    uv run python src/engine/tests/test_snapshot.py --store-examples      # new examples in fixtures/snapshots/
"""
import copy
import json
import sys
import unittest
import unittest.mock

from support import FIXTURES
from test_engine import HEAD, SOLO
from lpmn_engine import CourseApi, load_model
from lpmn_engine import snapshot
from lpmn_engine.snapshot import COMMON, FRAMES, SnapshotError

T = "type: STUDY, performers: [TRAINER]"
START = "2027-01-11T09:00:00Z"
EVERY_VALUE = HEAD.replace("    - { name: n, ", """    - { name: mate, type: Human | null }
    - { name: spent, type: Duration | null }
    - { name: at, type: Timestamp | null }
    - { name: aim, type: Goal | null }
    - { name: n, """)

# name → (model text after HEAD or a whole model, learners, commands that lead to the state to save, commands that follow)
#   a command is (minutes, work, actor, outputs[, type]) or (minutes,) for time alone
CASES = {
    "people": (f"- {{ forEach: people(LEARNER), activity: a, {SOLO}, timeout: 2h, outputs: [ {{ name: v, type: Int }} ], effects: [ member.n = $output.v ] }}", [
        (1, "a#1", "L1", {"v": 3}, "work.contribute")], [(2, "a#2", "L2", {"v": 4}), (180,)]),
    "turns": (f"- {{ forEach: people(LEARNER), concurrency: SEQUENTIAL, completion: {{ atLeast: 2 }}, activity: a, {SOLO} }}", [
        (1, "a#1", "L1", {})], [(2, "a#2", "L2", {})]),
    "deadline": (f"- {{ forEach: people(LEARNER), completion: {{ timeout: 1h }}, activity: a, {SOLO} }}\n- {{ activity: b, {T} }}", [], [(60,), (61, "b#1", "T", {})]),
    "choice": (f"- if: true\n  then:\n    - {{ choice: {{ go: [ {{ activity: a, {T} }} ], stop: [] }}, by: people(TRAINER), timeout: 1h, default: go }}", [], [
        (60,), (61, "a#1", "T", {})]),
    "chosen": (f"- {{ choice: {{ go: [ {{ activity: a, {T} }} ], stop: [] }}, by: people(TRAINER), timeout: 1h, default: stop }}", [
        (1, "_choice_1#1", "T", {"option": "go"})], [(90,), (91, "a#1", "T", {})]),
    "parallel": (f"- parallel:\n    one: [ {{ wait: w, after: 1h }} ]\n    two: [ {{ activity: a, {T} }} ]\n    three: [ {{ wait: w2, after: 1h }}, {{ activity: b, {T} }} ]", [], [
        (60,), (61, "a#1", "T", {}), (62, "b#1", "T", {})]),
    "repeat": (f"- repeat: [ {{ activity: a, {T}, timeout: 1h, onTimeout: {{ jumpTo: a }} }} ]\n  until: false\n  maxIterations: 3", [
        (60,), (61, "a#2", "T", {}), (121,)], [(122, "a#4", "T", {}), (123, "a#5", "T", {})]),
    "handler": (f"""
- forEach: people(LEARNER)
  activity: a
  type: STUDY
  performers: {{ LEARNER: member }}
  requires: [ member.n > 1, {{ if: "member.mastery[@c1] > 0.5", goal: G1 }} ]
  onUnmet: {{ do: {{ activity: help, {SOLO}, effects: [ member.n = member.n + size($unmet), "member.mastery[@c1] = 0.6" ] }}, jumpTo: a, maxAttempts: 2 }}
""", [(1, "help#1", "L1", {})], [(2, "help#2", "L2", {}), (3, "a#3", "L1", {}), (4, "a#4", "L2", {})]),
    "waiting": (f"- {{ forEach: people(LEARNER), activity: a, {SOLO}, resources: [lab], agents: [bot] }}", [], [(1, "a#1", "L1", {}), (2, "a#2", "L2", {})]),
    "called": ("""
  - process: main
    sequence: [ { activity: c, calls: sub, with: { given: 2 }, performers: [LEARNER], timeout: 3h, effects: [ course.x = $output.out ] } ]
  - process: sub
    inputs: [ { name: given, type: Int } ]
    outputs: [ { name: out, type: Int, default: 1 } ]
    sequence:
      - { activity: a, type: STUDY, performers: [LEARNER] }
      - { update: u, effects: [ process.out = process.given * 2 ] }
      - { name: late, if: elapsed(@a) > 30min, then: [ { activity: b, type: STUDY, performers: [LEARNER] } ] }
""", [(1,)], [(40, "a#1", "L1", {}), (41, "b#1", "L1", {})]),
    "service": ("- { activity: s, invokes: lms, with: { sent: 3 } }", [], [(1, "s#1", None, {"receipt": 1})]),
    "new things": (f"""
- {{ activity: form, {T}, outputs: [ {{ name: gs, type: Set<Group> }}, {{ name: c, type: Card }}, {{ name: cs, type: Set<Card> | null }} ],
    effects: [ course.groups = $output.gs, "course.board = [$output.c, $output.cs]" ] }}
- {{ forEach: course.groups, activity: a, type: STUDY, performers: {{ LEARNER: group.members }}, uses: course.board,
    outputs: [ {{ name: d, type: Card }} ] }}
""", [
        (1, "form#1", "T", {"gs": [{"label": "one", "members": ["L1"], "rival": "two"}, {"label": "two", "members": ["L2"], "rival": "one", "mark": 2}],
                            "c": {"ok": True, "content": "urn:x:1"}}, "work.contribute")],
        [(2, "form#1", "T", {}), (3, "a#1", "L1", {"d": {"ok": True}}), (4, "a#2", "L2", {"d": {"ok": False}})]),
    "every value": (EVERY_VALUE + f"""
  - process: main
    inputs: [ {{ name: pace, type: EModality, default: IN_PERSON }} ]
    outputs: [ {{ name: best, type: Human | null }} ]
    sequence:
      - {{ update: u, effects: [ 'course.trace = ["b", "a"]' ] }}
      - forEach: people(LEARNER)
        sequence:
          - {{ update: v, effects: [ member.spent = 1h - 2.5h, member.at = now() + 1.5s, member.aim = @G1, member.score = 1 / 3 ] }}
          - {{ activity: a, {SOLO}, outputs: [ {{ name: m, type: Human }} ], effects: [ member.mate = $output.m, member.score = member.score * 3 ] }}
""", [(1, "a#1", "L1", {"m": "L2"})], [(2, "a#2", "L2", {"m": "L1"})]),
    "fragment": ("- { activity: f, goals: [G1], adaptive: { until: course.x > 1, maxIterations: 3 }, performers: [LEARNER] }", [
        (1, "f#1/1", None, {"process": {"process": "made", "sequence": [
            {"if": "true", "then": [{"repeat": [{"activity": "inner", "type": "STUDY", "performers": ["LEARNER"], "effects": ["course.x = course.x + 1"]}],
                                     "until": "true", "maxIterations": 2}]}]}})], [
        (2, "inner#1", "L1", {}), (3, "f#1/2", None, {"process": {"process": "made", "sequence": [{"update": "fast", "effects": ["course.x = 5"]}]}})]),
    "asked for a fragment": ("- { activity: f, goals: [G1], adaptive: { until: true }, performers: [LEARNER] }", [], [(1, "f#1/1", None, {}, "work.fail")]),
    "fallback": ("""
  - process: main
    sequence: [ { activity: f, goals: [G1], adaptive: { until: true, fallback: plan }, performers: [LEARNER] } ]
  - process: plan
    sequence: [ { activity: a, type: STUDY, performers: [LEARNER] } ]
""", [(1, "f#1/1", None, {}, "work.fail")], [(2, "a#1", "L1", {})]),
}
COMPLETION = {"default": "ANY"}


def clock(minutes): return f"2027-01-11T{9 + minutes // 60:02}:{minutes % 60:02}:00Z"


def whole(text):
    """The complete text of the model of a case."""
    if not text.lstrip("\n").startswith(("  - process", "model:")):
        text = "  - process: main\n    sequence:\n" + "\n".join("      " + l for l in text.strip("\n").splitlines())
    return text if "model:" in text else HEAD + text


def give(api, commands, test, first=1):
    for n, c in enumerate(commands, first):
        if len(c) == 1:
            api.tick(clock(c[0]))
            continue
        minutes, work, actor, outputs, type_ = (*c, "work.complete")[:5]
        receipt = api.submit({"id": f"c{n}", "type": type_, "work": {"id": work}, **({"actor": {"id": actor}} if actor else {}),
                              "data": {"code": "NO"} if type_ == "work.fail" else {"outputs": outputs}}, clock(minutes))
        test.assertEqual(receipt["status"], "ACCEPTED", receipt)


def opened(name, test):
    """The course of a case, in the state to save."""
    text, before, _ = CASES[name]
    api = CourseApi(load_model(whole(text)), "c", completion=COMPLETION, agents={"bot": 1})
    test.assertEqual(api.submit({"id": "c0", "type": "course.start", "data": {"process": "main", "people": {
        "TRAINER": ["T"], "LEARNER": ["L1", "L2"]}}}, START)["status"], "ACCEPTED")
    give(api, before, test)
    return api


def restored(api, snapshot=None):
    return CourseApi.restore(api.model, "c", json.loads(json.dumps(snapshot or api.save(), allow_nan=False)), completion=COMPLETION, agents={"bot": 1})


class Restoring(unittest.TestCase):
    def test_saving_again_gives_the_same(self):
        """Rule 2."""
        for name in CASES:
            with self.subTest(name):
                api = opened(name, self)
                self.assertEqual(restored(api).save(), api.save())

    def test_the_course_goes_on_as_if_never_interrupted(self):
        """Rule 3, also when it is restored after each command."""
        for name, (_, _, after) in CASES.items():
            with self.subTest(name):
                api = opened(name, self)
                again, seq = restored(api), api.seq
                self.assertEqual((again.work(), again.course(), again.next_wakeup), (api.work(), api.course(), api.next_wakeup))
                for n, command in enumerate(after):
                    give(api, [command], self, 100 + n)
                    give(again, [command], self, 100 + n)
                    self.assertEqual(again.events(after=seq), api.events(after=seq))
                    self.assertEqual((again.work(), again.course(), again.save()), (api.work(), api.course(), api.save()))
                    again, seq = restored(again), api.seq
                self.assertIn(api.course()["status"], ("COMPLETED", "FAILED"))

    def test_every_kind_of_frame_is_among_the_cases(self):
        kinds = {f["kind"] for name in CASES for f in opened(name, self).save()["frames"]}
        self.assertEqual(kinds, set(FRAMES) - {"update"})                     # an update step ends at once

    def test_timers_due_together_keep_their_order(self):
        api = opened("parallel", self)
        self.assertEqual(len(api.save()["timers"]), 2)
        again, seq = restored(api), api.seq
        for a in (api, again):
            a.tick(clock(60))
        self.assertEqual(again.events(after=seq), api.events(after=seq))

    def test_an_ended_and_a_new_course(self):
        api = opened("service", self)
        give(api, CASES["service"][2], self, 50)
        self.assertEqual(restored(api).course(), api.course())
        new = CourseApi(api.model, "c")
        self.assertEqual(restored(new).save(), new.save())

    def test_events_from_before_are_not_there(self):
        again = restored(opened("people", self))
        self.assertEqual(again.events(after=again.seq), [])
        with self.assertRaisesRegex(ValueError, "before"):
            again.events(after=0)


class Declared(unittest.TestCase):
    def test_no_field_is_forgotten(self):
        """The safeguard of research R2: a new field of a frame, instance or course must be declared."""
        for name in CASES:
            api = opened(name, self)
            api.save()
            frames, found = [api.engine.root], 0
            while frames:
                f = frames.pop()
                frames += f.children
                kind = next(k for k, (cls, _) in FRAMES.items() if type(f) is cls)
                self.assertLessEqual(set(vars(f)), COMMON | set(FRAMES[kind][1]), (name, kind))
                found += 1
            self.assertGreater(found, 1)

    def test_a_forgotten_field_stops_saving(self):
        api = opened("people", self)
        api.engine.root.children[0].surprise = 1
        with self.assertRaisesRegex(SnapshotError, "surprise"):
            api.save()

    def test_not_in_the_middle_of_a_step(self):
        """Rule 1."""
        api = opened("people", self)
        api.engine.post(api.engine.root, lambda: None)
        with self.assertRaisesRegex(SnapshotError, "nothing left to do"):
            api.save()


class Unknown(unittest.TestCase):
    """Rule 4: an unknown part is an error that names it."""

    def refused(self, change, part):
        api = opened("people", self)
        s = copy.deepcopy(api.save())
        change(s)
        with self.assertRaisesRegex(SnapshotError, part):
            restored(api, s)

    def test_parts(self):
        self.refused(lambda s: s.update(format=99), "format 99")
        self.refused(lambda s: s.pop("format"), "format")
        self.refused(lambda s: s.update(colour=1), "colour")
        self.refused(lambda s: s.pop("pools"), "pools")
        self.refused(lambda s: s["frames"][1].update(kind="dance"), "dance")
        self.refused(lambda s: s["frames"][1]["fields"].update(mood=1), "mood")
        self.refused(lambda s: s["frames"][1]["fields"].pop("index"), "index")
        self.refused(lambda s: s["frames"][1].update(node=["main", 7, "seq"]), "main")
        self.refused(lambda s: s["timers"][0].update(action="explode"), "explode")
        self.refused(lambda s: s["timers"][0].update(frame=999), "999")
        self.refused(lambda s: s["humans"]["L1"]["attributes"].update(n={"thing": 1}), "thing")
        self.refused(lambda s: s["humans"]["L1"]["attributes"].update(mate=1), "mate")
        self.refused(lambda s: s["humans"]["L1"]["attributes"].update(n={"human": "nobody"}), "nobody")


class Formats(unittest.TestCase):
    def test_an_older_format_is_converted(self):
        api = opened("people", self)
        old = {("persons" if k == "humans" else k): v for k, v in api.save().items()}
        old["format"] = 0
        convert = lambda d: {("humans" if k == "persons" else k): v for k, v in d.items()}
        with unittest.mock.patch.dict(snapshot.CONVERSIONS, {0: convert}):
            self.assertEqual(restored(api, old).save(), api.save())

    def test_stored_snapshots_of_every_format_still_work(self):
        """Rule 5, FR-030: what a released engine wrote can be restored and goes on as it did then."""
        folders = sorted((FIXTURES / "snapshots").glob("format-*"))
        self.assertEqual(folders[-1].name, f"format-{opened('people', self).save()['format']}")
        for folder in folders:
            files = sorted(folder.glob("*.json"))
            self.assertTrue(files)
            for path in files:
                with self.subTest(f"{folder.name}/{path.stem}"):
                    stored = json.loads(path.read_text())
                    api = CourseApi.restore(load_model(stored["model"]), "c", stored["snapshot"], completion=COMPLETION, agents={"bot": 1})
                    seq = api.seq
                    give(api, stored["after"], self, 100)
                    self.assertEqual(api.events(after=seq), [with_every_key(e) for e in stored["events"]])


def with_every_key(event):
    """Work items stored before 23 Dec 2026 lack the keys that did not apply to them (docs/lpmn-api.md §3, The keys)."""
    if event["type"] != "work.opened":
        return event
    empty = {"uses": [], "resources": [], "agents": [], "capabilities": {}, "completeBy": [], "contributeBy": [], "doneBy": [],
             "outputs": {}, "service": None, "input": None, "state": None}
    return {**event, "data": {"work": {**empty, **event["data"]["work"]}}}


def store_examples():
    """Write the examples of the present format: only while it is not released, or for a new one."""
    test = unittest.TestCase()
    for name, (text, _, after) in CASES.items():
        api = opened(name, test)
        snapshot, seq = json.loads(json.dumps(api.save())), api.seq
        give(api, after, test, 100)
        folder = FIXTURES / "snapshots" / f"format-{snapshot['format']}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name.replace(' ', '-')}.json").write_text(json.dumps(
            {"model": whole(text), "snapshot": snapshot, "after": after, "events": api.events(after=seq)}, indent=1) + "\n")


if __name__ == "__main__":
    store_examples() if sys.argv[1:] == ["--store-examples"] else unittest.main()
