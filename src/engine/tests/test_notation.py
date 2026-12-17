"""Reading the YAML notation (docs/lpmn-notation.md): shorthands, YAML 1.2, and text that is no model."""
import time
import unittest

from support import EXAMPLES
from lpmn_engine import ModelError, check_model, load_model
from lpmn_engine.model import load_yaml

HEAD = """
model: sample
roles: [ { name: OBSERVER } ]
competences: [ { name: c1 } ]
goals: [ { name: G1, competence: c1, targetLevel: 0.5 }, { name: G2, competence: c1, targetLevel: 0.9 } ]
state:
  member: [ { name: tries, type: Int, default: 0 } ]
  course: [ { name: groups, type: Set<Group>, default: [] } ]
processes:
"""


def process(sequence, rest=""):
    return HEAD + f"  - process: main\n{rest}    sequence:\n" + "\n".join("      " + l for l in sequence.strip("\n").splitlines())


def problems(text):
    return [(i.rule, i.message, i.line) for i in check_model(text)[1]]


class Shorthands(unittest.TestCase):
    """Each shorthand of §9 and its expansion give the same abstract model."""

    def same(self, short, full):
        a, b = load_model(short), load_model(full)
        self.assertEqual(a.processes, b.processes)
        self.assertEqual(a.state, b.state)

    def test_9_1_for_each_on_a_node(self):
        self.same(process("""
- activity: a
  type: EXERCISE
  forEach: course.groups
  concurrency: SEQUENTIAL
  orderBy: size(group.members)
  completion: { fraction: 0.5 }
  performers: { LEARNER: group.members }
- { update: u, forEach: people(LEARNER), effects: [ member.tries = 1 ] }
"""), process("""
- forEach: course.groups
  concurrency: SEQUENTIAL
  orderBy: size(group.members)
  completion: { fraction: 0.5 }
  sequence: [ { activity: a, type: EXERCISE, performers: { LEARNER: group.members } } ]
- forEach: people(LEARNER)
  sequence: [ { update: u, effects: [ member.tries = 1 ] } ]
"""))

    def test_9_2_performers(self):
        self.same(process("- { activity: a, type: STUDY, performers: [LEARNER, OBSERVER] }"),
                  process("- { activity: a, type: STUDY, performers: { LEARNER: people(LEARNER), OBSERVER: people(OBSERVER) } }"))

    def test_9_3_cardinalities(self):
        one = "- { activity: a, type: STUDY, performers: [LEARNER] }"
        roles = load_model(process(one, "    roles: { TRAINER: 1, LEARNER: 2..30, OBSERVER: 0..* }\n")).processes["main"].roles
        self.assertEqual(roles, {"TRAINER": (1, 1), "LEARNER": (2, 30), "OBSERVER": (0, None)})
        for wrong in ("many", "-1", "3..2", "1.5", "true"):
            with self.subTest(wrong):
                self.assertEqual([p[0] for p in problems(process(one, f"    roles: {{ LEARNER: {wrong} }}\n"))], ["notation 9.3"])

    def test_9_4_and_9_8_optional_types(self):
        text = process("- { activity: a, type: STUDY, performers: [LEARNER], outputs: [ { name: v, type: Int | null%s } ] }")
        for default in ("", ", default: null"):
            v = load_model(text % default).processes["main"].sequence[0].outputs[0]
            self.assertTrue(v.type.optional)
            self.assertIn(v.default, (None, ("lit", None)))

    def test_9_5_lists(self):
        adaptive = "- {{ activity: a, goals: {}, adaptive: {{ until: true }} }}"
        self.same(process(adaptive.format("[G1, G2]")), process(adaptive.format("'[@G1, @G2]'")))
        self.same(process(adaptive.format("[G1, G2]")), process(adaptive.format("['@G1', '@G2']")))

    def test_9_6_prerequisite(self):
        a = "- {{ activity: a, type: STUDY, performers: [LEARNER], requires: [ {} ], onUnmet: {{ exhausted: SKIP }} }}"
        self.same(process(a.format("size(course.groups) > 0")), process(a.format("{ if: size(course.groups) > 0 }")))


class Yaml(unittest.TestCase):
    def test_version_1_2(self):
        """§1: labels such as No and On are text, a date is text, and 010 is ten."""
        self.assertEqual(load_yaml("[No, yes, On, 2026-12-16, 1:30, 010, 0x1F, true, null, ~, 1.5, '<<']"),
                         ["No", "yes", "On", "2026-12-16", "1:30", 10, "0x1F", True, None, None, 1.5, "<<"])

    def test_duplicate_and_unknown_keys(self):
        with self.assertRaises(ModelError) as e:
            load_yaml("a: 1\nb: 2\na: 3\nb: 4\n")
        self.assertEqual([(i.message, i.line, i.column) for i in e.exception.issues],
                         [("key 'a' is written twice", 3, 1), ("key 'b' is written twice", 4, 1)])
        self.assertEqual(problems(process("- activity: a\n  type: STUDY\n  performers: [LEARNER]\n  colour: red")),
                         [("notation 1.1", "unknown key `colour`", 15)])

    def test_reading_goes_on_after_a_problem(self):
        found = problems(process("- 3\n- { activity: a, type: NOPE, performers: 5 }\n- { wait: w, after: soon }"))
        self.assertEqual([p[2] for p in found], [12, 13, 13, 14])

    def test_a_syntax_error_has_its_place(self):
        (rule, message, line), = problems("model: a\nprocesses: [\n  }")
        self.assertEqual((rule, line), ("notation 1", 3))
        self.assertIn("not valid YAML", message)


class Hostile(unittest.TestCase):
    """Text that would cost too much is refused quickly, with a problem and not an exception."""

    def refused(self, text, part=""):
        began = time.perf_counter()
        found = problems(text)
        self.assertLess(time.perf_counter() - began, 5)
        self.assertTrue(any(part in p[1] for p in found), found[:3])

    def test_deep_nesting(self):
        self.refused("a: " + "[" * 200 + "]" * 200, "deep")
        self.refused("a: " + "[" * 50_000)
        self.refused("\n".join(" " * i + "a:" for i in range(500)), "deep")

    def test_aliases_that_multiply(self):
        bomb = "a0: &a0 [x, x, x, x, x, x, x, x, x, x]\n" + "".join(
            f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 10)}]\n" for i in range(1, 12))
        self.refused(bomb, "values")

    def test_an_alias_of_itself(self):
        self.refused("a: &a [*a]")

    def test_size(self):
        self.refused("model: " + "x" * (2 * 1024 * 1024), "longer")

    def test_tags_run_nothing(self):
        self.refused("model: !!python/object/apply:os.system ['true']")
        self.refused("model: !!python/name:os.system x")
        self.refused("model: !!int many")

    def test_long_number(self):
        self.refused(process("- { activity: a, type: STUDY, performers: [LEARNER], timeout: " + "9" * 5000 + " }"))
        self.refused(process("- { wait: w, after: " + "9" * 400 + "w }"))
        self.refused("model: " + "9" * 5000)

    def test_things_that_are_no_model(self):
        for text in ("", "3", "[]", "null", "model: 3", "model: {}", "processes: 3", "\0", "a: b: c", "? [a]\n: b",
                     "model: m\nprocesses: [3, null, {}, { process: [] }]", "model: m\nstate: []\nroles: {}\nprocesses: x",
                     "model: m\ngoals: [ { name: [] } ]\nprocesses: [ { process: p, sequence: { a: b }, roles: [x] } ]"):
            with self.subTest(text[:30]):
                self.refused(text)


class Examples(unittest.TestCase):
    def test_everything_named_has_a_place(self):
        """FR-006: so that every problem can be located."""
        for path in EXAMPLES:
            m = load_model(path.read_text())
            self.assertTrue(all(d.place for d in m.source.declared if d.name not in ("TRAINER", "LEARNER")), path.name)


if __name__ == "__main__":
    unittest.main()
