"""The command src/tools/check_v5.py, and declarations it reports (metamodel section in each docstring)."""
import contextlib
import io
import pathlib
import tempfile
import unittest

from support import EXAMPLES, MINIMAL
from check_v5 import main
from lpmn_engine import check_model

MODEL = """
model: testModel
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
    return [str(i) for i in check_model(text)[1] if i.severity == "ERROR"]


def command(*texts):
    """Exit status and output of the command on files with these texts."""
    with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as out:
        paths = [pathlib.Path(folder) / f"{i}.yaml" for i in range(len(texts))]
        for path, text in zip(paths, texts):
            path.write_text(text)
        return main(list(map(str, paths))), out.getvalue()


class Command(unittest.TestCase):
    def test_exit_status(self):
        """0 without errors, 1 if any file has one."""
        self.assertEqual(main(list(map(str, EXAMPLES[:1]))), 0)
        status, out = command(MINIMAL, MODEL % ("skills: [x]", ""))
        self.assertEqual(status, 1)
        self.assertEqual([line.split()[0] for line in out.splitlines() if not line.startswith(" ")], ["OK", "FAIL"])

    def test_rule_line_and_hint_for_draft_4(self):
        _, out = command(MINIMAL.replace("type: STUDY", "type: STUDY, prerequisites: []"))
        self.assertIn("line 6: study: unknown key `prerequisites` (draft 4: use requires) [notation 1.1]", out)

    def test_a_missing_file_is_reported(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["/nowhere/model.yaml"]), 1)
        self.assertIn("FAIL", out.getvalue())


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
                self.assertEqual(errors(f"{key}: [x]"), [f"tutor: unknown key `{key}`"])

    def test_resource_has_no_goals_or_difficulty(self):
        """§9"""
        self.assertEqual(errors(resource=", goals: [G1]"), ["slides: unknown key `goals`"])
        self.assertEqual(errors(resource=", difficulty: 0.5"), ["slides: unknown key `difficulty`"])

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
