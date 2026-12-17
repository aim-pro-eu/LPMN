"""Every rule of runtime §3, every log action and every refusal code has a test (SC-003)."""
import importlib
import re
import unittest

from support import ROOT, TESTS
from test_runtime import RULES


def document(name): return (ROOT / "docs" / name).read_text()


class Coverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tests = "\n".join(p.read_text() for p in TESTS.glob("test_*.py") if p.name != "test_coverage.py")

    def test_sections(self):
        """A section with subsections is covered through them."""
        text = document("lpmn-runtime.md").split("\n## 3. ")[1].split("\n## 4. ")[0]
        sections = re.findall(r"^#{3,4} (3(?:\.\d+)+)", text, re.M)
        leaves = {s for s in sections if not any(o.startswith(s + ".") for o in sections)}
        self.assertEqual(leaves, {section for section, _, _ in RULES})

    def test_the_tests_of_the_rules_exist(self):
        for _, rule, name in RULES:
            with self.subTest(rule):
                module, case, test = name.split(".")
                self.assertTrue(callable(getattr(getattr(importlib.import_module(module), case), test)))

    def named(self, names):
        self.assertEqual([n for n in names if not re.search(rf"\b{n}\b", self.tests)], [])

    def test_refusal_codes(self):
        table = document("lpmn-api.md").split("| `code` | Meaning |")[1].split("\n\n")[0]
        codes = re.findall(r"`([A-Z_]+)`", "\n".join(line.split("|")[1] for line in table.splitlines() if line.count("|") > 2))
        self.assertGreater(len(codes), 15)
        self.named(codes)

    def test_log_actions(self):
        enum = document("lpmn-runtime.md").split("enum ELogAction {")[1].split("}\n")[0]
        actions = re.findall(r"^\s+([A-Z_, ]+)", re.sub(r"//.*", "", enum), re.M)
        self.named([a for line in actions for a in re.findall(r"[A-Z_]+", line)])


if __name__ == "__main__":
    unittest.main()
