"""Rules of docs/lpmn-metamodel.md checked by src/tools/check_v5.py (section in each docstring)."""
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
from check_v5 import Checker                                               # noqa: E402

MODEL = """
model: t
agents: [ { name: tutor, %s } ]
resources: [ { name: slides, type: SLIDES, uri: "https://example.org/s"%s } ]
processes:
  - process: main
    sequence: [ { activity: a, type: STUDY, performers: [LEARNER], resources: [slides] } ]
"""


ADAPTIVE = """
  - process: personal
    inputs: [ { name: given, type: Int, default: 0 } ]
    sequence:
      - { activity: b, goals: [G1], forEach: people(LEARNER), performers: { LEARNER: member },
          adaptive: { generator: tutor, reads: %s } }
competences: [ { name: c1 } ]
goals: [ { name: G1, competence: c1, targetLevel: 0.5 } ]
state:
  member: [ { name: vip, type: Bool, provided: true, default: false } ]
  group: [ { name: mark, type: Real, default: 0 } ]
  course: [ { name: x, type: Int, default: 0 } ]
"""


def errors(agent="capabilities: [ai-tutor]", resource=""):
    return check(MODEL % (agent, resource))


def check(text):
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "model.yaml"
        path.write_text(text)
        checker = Checker(str(path))
        checker.run()
        return checker.errors


class Declarations(unittest.TestCase):
    def test_capabilities_are_kebab_case(self):
        """§7, §12.1"""
        self.assertEqual(errors(), [])
        for label in ("AiTutor", "ai_tutor", "ai--tutor", "-tutor"):
            with self.subTest(label):
                self.assertEqual(len(errors(f"capabilities: [{label}]")), 1)

    def test_agent_has_no_unknown_key(self):
        """§7"""
        for key in ("skills", "services", "reads", "writes"):
            with self.subTest(key):
                self.assertEqual(errors(f"{key}: [x]"), [f"agent tutor: unknown key `{key}`"])

    def test_resource_has_no_goals_or_difficulty(self):
        """§9"""
        self.assertEqual(errors(resource=", goals: [G1]"), ["resource slides: unknown key `goals`"])
        self.assertEqual(errors(resource=", difficulty: 0.5"), ["resource slides: unknown key `difficulty`"])

    def test_reads_of_an_adaptive_activity(self):
        """§12.7"""
        def found(reads):
            text = MODEL % ("capabilities: [ai-tutor]", "") + ADAPTIVE % reads
            return check(text)
        self.assertEqual(found('["member.mastery[@c1]", member.vip, course.x, process.given]'), [])
        for wrong in ("[]", "course.x", "[member.nope]", '["member.mastery[@nope]"]', "[group.mark]", "[process.nope]", "[member]"):
            with self.subTest(wrong):
                self.assertEqual(len(found(wrong)), 1)


if __name__ == "__main__":
    unittest.main()
