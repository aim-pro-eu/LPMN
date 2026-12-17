"""The validation rules of docs/lpmn-metamodel.md §12, one broken model each in fixtures/invalid/ (SC-002)."""
import pathlib
import re
import time
import unittest

from support import EXAMPLES, FIXTURES, MINIMAL, ROOT, store_path
from lpmn_engine import ModelError, check_model, load_model, read_model
from lpmn_store import Store

INVALID = sorted((FIXTURES / "invalid").glob("*.yaml"))
EXPECT_RE = re.compile(r"# expect: (\S+) (ERROR|WARNING) line (\d+)")

# bullets of §12 that no fixture can break, each with the reason
ELSEWHERE = {
    ("12.4", "A person plays at most one role"): "checked at runtime",
    ("12.4", "When an activity instance with `calls` starts"): "checked at runtime",
    ("12.7", "A generated fragment satisfies every constraint"): "about fragments: test_adaptive.py",
    ("12.7", "A fragment's role cardinalities"): "about fragments: test_adaptive.py",
    ("12.7", "A generated fragment declares every output"): "about fragments: test_adaptive.py",
}


class Rules(unittest.TestCase):
    def test_each_broken_model_gives_its_problem_and_no_other(self):
        """§12.1 to §12.8, with severity and line."""
        for path in INVALID:
            with self.subTest(path.stem):
                text = path.read_text()
                rule, severity, line = EXPECT_RE.match(text).groups()
                _, issues = check_model(text)
                self.assertEqual([(i.rule.split()[0], i.severity, i.line) for i in issues], [(rule, severity, int(line))],
                                 [str(i) for i in issues])
                self.assertTrue(issues[0].message)

    def test_every_section_has_a_fixture_for_each_kind_of_rule(self):
        """Every section of §12 is covered, and the rules left out are still in the document."""
        document = (ROOT / "docs/lpmn-metamodel.md").read_text()
        sections = re.findall(r"^### (12\.\d)", document, re.M)
        covered = {p.stem.split("-")[0] for p in INVALID}
        self.assertEqual(set(sections), covered - {"notation", "expressions"})
        for (section, text), _ in ELSEWHERE.items():
            self.assertIn(text, document.split(f"### {section}")[1].split("\n### ")[0])

    def test_constraints_that_hold_no_names(self):
        """They are a problem of the model, and not of the check that looks the names up."""
        text = (ROOT / "src/engine/tests/fixtures/adaptive.yaml").read_text()
        for value in ("[[lab]]", "[{ lab: 1 }]", "3"):
            with self.subTest(value):
                _, issues = check_model(text.replace("resources: [lab]", f"resources: {value}", 1))
                self.assertEqual([(i.rule, i.element) for i in issues if i.severity == "ERROR"], [("notation 5.7", "practice")])

    def test_the_whole_list_of_problems_at_once(self):
        """Three unrelated errors are reported together, each with element, rule and place (FR-006)."""
        text = """model: sample
state: { course: [ { name: x, type: Int, default: 0 } ] }
processes:
  - process: main
    sequence:
      - { activity: a, type: STUDY, performers: [LEARNER], skils: [1] }
      - { if: 'course.x == "one"', then: [] }
      - { activity: b, type: STUDY, performers: [LEARNER], onError: { jumpTo: nowhere } }
"""
        _, issues = check_model(text)
        self.assertEqual([(i.rule, i.line) for i in issues], [("notation 1.1", 6), ("12.8", 7), ("12.6", 8)])
        self.assertEqual([i.element for i in issues], ["a", "if block", "b"])
        with self.assertRaises(ModelError) as c:
            load_model(text)
        self.assertEqual(len(c.exception.issues), 3)

    def test_a_warning_does_not_refuse(self):
        text = (FIXTURES / "invalid/12.6-agents-alone.yaml").read_text()
        self.assertEqual([i.severity for i in check_model(text)[1]], ["WARNING"])
        load_model(text)

    def test_a_stored_model_is_read_without_the_rules(self):
        """A later and stricter validator does not stop a running course (research R4)."""
        text = (FIXTURES / "invalid/12.3-no-type.yaml").read_text()
        with self.assertRaises(ModelError):
            load_model(text)
        self.assertEqual(list(read_model(text).processes), ["main"])


class Examples(unittest.TestCase):
    def test_examples_are_valid_and_checked_within_two_seconds(self):
        """SC-001, SC-005."""
        self.assertEqual(len(EXAMPLES), 6)
        for path in EXAMPLES:
            with self.subTest(path.name):
                began = time.perf_counter()
                self.assertEqual(check_model(path.read_text())[1], [])
                self.assertLess(time.perf_counter() - began, 2)

    def test_saved_and_fetched_with_identical_text(self):
        """User Story 1, scenario 5."""
        path, texts = store_path(self), {load_model(p.read_text()).name: p.read_text() for p in EXAMPLES}
        store = Store(path)
        for name, text in texts.items():
            store.save_model(name, text, "course: x", "2027-01-11T09:00:00Z", None, [])
        store.close()
        store = Store(path)
        self.addCleanup(store.close)
        self.assertEqual([m["name"] for m in store.models()], sorted(texts))
        for name, text in texts.items():
            self.assertEqual(store.model(name)["model"], text)

    def test_minimal(self):
        self.assertEqual(check_model(MINIMAL)[1], [])


if __name__ == "__main__":
    unittest.main()
