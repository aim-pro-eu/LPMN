"""Engine configuration and deployment rules (docs/lpmn-api.md §7, §8)."""
import re
import unittest

from support import MINIMAL, ROOT
from lpmn_config import ConfigError, DeploymentRules, EngineConfig
from lpmn_engine import load_model
from lpmn_engine.expr import parse_duration

CONFIG = "adapters: { lms: { grace: 2min }, console: { manages: true, observes: [facts] }, designer: { authors: true } }"
RULES = "course: main\nroutes: [ { to: console } ]\n"
ADAPTIVE = """
model: adaptiveModel
competences: [ { name: c1 } ]
goals: [ { name: G1, competence: c1, targetLevel: 0.5 } ]
agents: [ { name: tutor } ]
services: [ { name: lab, inputs: [], outputs: [] } ]
processes:
  - process: main
    sequence:
      - { activity: practice, goals: [G1], adaptive: { until: true } }
      - { name: pick, choice: { a: [], b: [] }, by: people(TRAINER) }
"""


def problems(text, rules=None, model=MINIMAL):
    """What is wrong with a configuration, or with rules beside a good one."""
    try:
        config = EngineConfig(text)
        if rules is not None:
            DeploymentRules(load_model(model), rules, config)
    except ConfigError as e:
        return e.problems
    return []


class Configuration(unittest.TestCase):
    def test_values_and_defaults(self):
        a = EngineConfig(CONFIG).adapters
        self.assertEqual(a["lms"], {"authors": False, "manages": False, "observes": set(), "grace": parse_duration("2min")})
        self.assertEqual((a["console"]["manages"], a["console"]["observes"], a["designer"]["authors"]), (True, {"facts"}, True))

    def test_wrong_values_are_all_reported(self):
        found = problems('adapters: { "a/b": {}, x: { grace: soon, observes: [all], manages: 1, authors: 2, colour: red }, y: 3 }\nroutes: []')
        for part in ("'a/b'", "'soon'", "x.observes", "x.manages", "x.authors", "colour", "y is not a mapping", "unknown key routes"):
            self.assertTrue(any(part in p for p in found), (part, found))

    def test_without_adapters_nobody_can_use_the_engine(self):
        for text in ("", "adapters: {}", "[]"):
            self.assertTrue(problems(text), text)

    def test_text_that_is_not_yaml(self):
        self.assertTrue(problems("adapters: ["))


class Rules(unittest.TestCase):
    def test_accepted(self):
        self.assertEqual(problems(CONFIG, RULES), [])

    def test_each_check(self):
        for rules, part in (
                ("course: nope\nroutes: [ { to: console } ]", "'nope' is not a process"),
                ("routes: [ { to: console } ]", "None is not a process"),
                (RULES + "adapters: { console: { manages: true } }", "unknown key adapters"),
                ("course: main\nroutes: [ { to: nobody } ]", "unknown adapter 'nobody'"),
                ("course: main\nroutes: [ { activity: zz, to: lms }, { to: console } ]", "unknown activity 'zz'"),
                ("course: main\nroutes: [ { kind: ZZ, to: lms }, { to: console } ]", "unknown kind 'ZZ'"),
                ("course: main\nroutes: [ { service: zz, to: lms }, { to: console } ]", "unknown service 'zz'"),
                ("course: main\nroutes: [ { to: console, holdEarly: 3 } ]", "holdEarly: 3"),
                ("course: main\nroutes: 3", "routes is a list"),
                ("course: main", "no route for PERFORM study"),
                ("course: main\nroutes: [ { kind: AGENT, to: lms } ]", "no route for PERFORM study"),
                (RULES + "completion: { default: BOSS }", "BOSS"),
                (RULES + "agents: { grader: 5 }", "grader"),
                ("course: [main]\nroutes: [ { to: console } ]", "['main'] is not a process"),
                ("course: main\nroutes: [ { to: [console] } ]", "unknown adapter ['console']"),
                ("course: main\nroutes: [ { activity: { study: 1 }, to: console } ]", "unknown activity {'study': 1}"),
                (RULES + "completion: 3", "completion policy"),
                (RULES + "completion: { default: [LEARNER] }", "unknown role ['LEARNER']"),
                (RULES + "completion: { activities: [study] }", "completion policy"),
                (RULES + "completion: { activities: { study: ANY } }", "study is not a mapping"),
                (RULES + "completion: { activities: { study: { completeBy: [[LEARNER]] } } }", "study.completeBy"),
                ("[]", "is not a mapping")):
            with self.subTest(part):
                found = problems(CONFIG, rules)
                self.assertTrue(any(part in p for p in found), found)

    def test_agent_limits(self):
        good = "course: main\nroutes: [ { to: console } ]\nagents: { tutor: %s }"
        self.assertEqual(problems(CONFIG, good % 1, ADAPTIVE), [])
        for limit in ("0", "-1", "true", "1.5", "many"):
            with self.subTest(limit):
                self.assertTrue(any("tutor" in p for p in problems(CONFIG, good % limit, ADAPTIVE)))

    def test_work_a_fragment_could_add_needs_a_route(self):
        rules = "course: main\nroutes: [ { activity: practice, to: lms }, { activity: pick, to: lms }, { kind: PERFORM, to: lms } ]"
        found = problems(CONFIG, rules, ADAPTIVE)
        self.assertEqual(sorted(p for p in found), [
            "no route for AGENT work of generated fragments", "no route for CHOOSE work of generated fragments",
            "no route for GENERATE work of generated fragments", "no route for SERVICE work of generated fragments (lab)"])

    def test_the_ones_in_the_document_fit_scn01(self):
        found = re.findall(r"^( *)```yaml\n(.*?)```", (ROOT / "docs/lpmn-api.md").read_text(), re.S | re.M)
        blocks = [re.sub(f"^{indent}", "", text, flags=re.M) for indent, text in found]
        configs = [EngineConfig(b) for b in blocks if b.startswith("adapters:")]
        rules = [b.replace("agents: { grader: 5 }", "#") for b in blocks if b.startswith("course:")]
        self.assertEqual((len(configs), len(rules)), (2, 3))
        model = load_model((ROOT / "docs/examples/SCN01-lpmn.yaml").read_text())
        for text in rules:
            DeploymentRules(model, text, configs[-1])                            # the one with all the adapters


if __name__ == "__main__":
    unittest.main()
