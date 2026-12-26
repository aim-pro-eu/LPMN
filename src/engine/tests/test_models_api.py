"""Saving, listing and fetching models through the API (docs/lpmn-api.md §2, §4 and §8; FR-018, FR-019)."""
import contextlib
import json
import unittest

from support import EXAMPLES, FIXTURES, MINIMAL, check_store
from test_gateway import t
from lpmn_config import EngineConfig
from lpmn_engine import Refused, check_model
from lpmn_gateway import Gateway
from lpmn_store import Store

CONFIG = EngineConfig("adapters: { designer: { authors: true }, console: { manages: true }, lms: {} }")
RULES = "course: main\nroutes: [ { to: console } ]\n"


class Models(unittest.TestCase):
    def setUp(self):
        self.store, self.n = Store(), 0
        self.addCleanup(self.store.close)
        self.g = Gateway(CONFIG, self.store)

    def send(self, adapter, type_, id=None, **rest):
        self.n += 1
        return self.g.submit(adapter, {"id": id or f"c{self.n}", "type": type_, **rest}, t("09:00:00"))

    def save(self, model=MINIMAL, rules=RULES, adapter="designer", id=None):
        return self.send(adapter, "model.save", id, data={"model": model, "rules": rules})

    def start(self, course, model):
        return self.send("console", "course.start", course=course, data={"model": model, "people": {"LEARNER": ["L1"], "TRAINER": ["T"]}})

    def refused(self, receipt, code):
        self.assertEqual((receipt["status"], receipt.get("code")), ("REFUSED", code), receipt)
        return receipt

    def test_versions(self):
        self.assertEqual(self.save(id="s"), {"command": "s", "status": "ACCEPTED", "model": {"name": "minimal", "version": 1, "new": True}, "warnings": []})
        self.assertEqual(self.save()["model"], {"name": "minimal", "version": 1, "new": False})
        self.assertEqual(self.save(rules=RULES + "# note")["model"], {"name": "minimal", "version": 2, "new": True})
        self.assertEqual(self.save()["model"], {"name": "minimal", "version": 3, "new": True})

    def test_the_same_command_again(self):
        """It keeps its receipt, though its content is erased: the version has the texts."""
        first = self.save(id="s")
        self.save(MINIMAL + "# second")
        self.assertEqual(self.save(id="s"), first)
        self.refused(self.save(MINIMAL + "# third", id="s"), "ID_REUSED")
        self.assertIsNone(self.store.command("designer", "s")["content"])
        self.assertEqual(len(self.store.models()), 2)

    def test_list_and_fetch(self):
        self.assertEqual(self.g.models("designer"), [])
        self.save(), self.save(MINIMAL.replace("- process: main", "- process: main\n    title: Second"))
        self.assertEqual(self.g.models("console"), [{"name": "minimal", "title": "Second", "version": 2, "savedAt": t("09:00:00")}])
        latest, first = self.g.model("designer", "minimal"), self.g.model("console", "minimal", 1)
        self.assertEqual((latest["version"], first["version"], first["model"], first["rules"]), (2, 1, MINIMAL, RULES))
        self.assertEqual([(v["version"], v["savedBy"]) for v in first["versions"]], [(1, "designer"), (2, "designer")])
        self.assertEqual((first["start"]["process"], first["start"]["roles"]["LEARNER"]), ("main", {"min": 0, "max": None}))
        for name, version in (("other", None), ("minimal", 3), ("minimal", 0)):
            with self.assertRaises(Refused) as e:
                self.g.model("console", name, version)
            self.assertEqual(e.exception.code, "UNKNOWN_MODEL")

    def test_every_problem_is_listed(self):
        bad = MINIMAL.replace("type: STUDY", "colour: red").replace("model: minimal", "model: minimal\nshape: round")
        receipt = self.refused(self.save(bad), "INVALID_MODEL")
        problems = receipt["details"]["problems"]
        self.assertGreaterEqual(len(problems), 3)
        self.assertEqual(set(problems[0]), {"rule", "severity", "element", "message", "line", "column"})
        self.refused(self.save("model: [", RULES), "INVALID_MODEL")
        receipt = self.refused(self.save(rules="course: nope\nadapters: { x: {} }\nroutes: [ { to: stranger } ]"), "INVALID_RULES")
        for part in ("nope", "adapters", "stranger"):
            self.assertIn(part, str(receipt["details"]["problems"]))
        self.assertEqual(self.store.models(), [])

    def test_the_problems_are_those_of_the_checker(self):
        """SC-003: a refused model.save lists what check_v5.py prints, so the console shows the same."""
        for path in sorted((FIXTURES / "invalid").glob("*.yaml")):
            text = path.read_text()
            _, issues = check_model(text)
            if not any(i.severity == "ERROR" for i in issues):
                continue
            with self.subTest(path.name):
                receipt = self.refused(self.save(text), "INVALID_MODEL")
                self.assertEqual(receipt["details"]["problems"],
                                 [{"rule": i.rule, "severity": i.severity, "element": i.element, "message": i.message,
                                   "line": i.line, "column": i.column} for i in issues])

    def test_warnings_do_not_refuse(self):
        receipt = self.save((FIXTURES / "invalid/12.6-agents-alone.yaml").read_text())
        self.assertEqual((receipt["status"], [w["severity"] for w in receipt["warnings"]]), ("ACCEPTED", ["WARNING"]))

    def test_permissions(self):
        for adapter in ("console", "lms"):
            self.refused(self.save(adapter=adapter), "NOT_ALLOWED")
        self.save()
        for ask in (self.g.models, lambda a: self.g.model(a, "minimal")):
            ask("designer"), ask("console")
            with self.assertRaises(Refused) as e:
                ask("lms")
            self.assertEqual(e.exception.code, "NOT_ALLOWED")
        self.refused(self.send("designer", "course.start", course="c", data={"model": {"name": "minimal"}}), "NOT_ALLOWED")

    def test_malformed(self):
        for data in (None, 3, {}, {"rules": RULES}, {"model": MINIMAL, "rules": None}, {"model": MINIMAL, "rules": 3}, {"model": MINIMAL, "rules": RULES, "name": "x"}):
            self.refused(self.send("designer", "model.save", data=data), "INVALID_COMMAND")
        self.refused(self.send("designer", "model.save", course="c", data={"model": MINIMAL, "rules": RULES}), "INVALID_COMMAND")

    # -- without rules (docs/lpmn-api.md §8, Default rules)

    def save_alone(self, model=MINIMAL, adapter="designer", id=None):
        return self.send(adapter, "model.save", id, data={"model": model})

    def test_default_rules(self):
        """`designer` has no other permission than `authors`."""
        rules = 'course: main\nroutes:\n  - { to: "designer" }\n'
        first = self.save_alone(id="s")
        self.assertEqual(first, {"command": "s", "status": "ACCEPTED", "warnings": [], "rules": rules,
                                 "model": {"name": "minimal", "version": 1, "new": True}})
        self.assertEqual(self.save_alone(id="s"), first)
        self.assertEqual(self.g.model("designer", "minimal")["rules"], rules)
        self.assertNotIn("rules", self.save(rules=rules))
        self.assertEqual(self.start("c", {"name": "minimal"})["status"], "ACCEPTED")
        self.assertEqual([i["activity"] for i in self.g.work("designer")["items"]], ["study"])
        check_store(self, self.store)

    def test_default_rules_saved_again(self):
        """No new version, also if the latest one has the default rules in another form; its text is kept."""
        written = "routes: [ to: designer ]  # everything\ncourse: main\n"
        self.save(rules=written)
        receipt = self.save_alone()
        self.assertEqual((receipt["model"], receipt["rules"]), ({"name": "minimal", "version": 1, "new": False}, written))
        self.assertEqual(self.save_alone(MINIMAL + "# second")["model"]["version"], 2)
        renamed = self.save_alone(MINIMAL.replace("process: main", "process: other"))
        self.assertEqual((renamed["model"]["version"], renamed["rules"].splitlines()[0]), (3, "course: other"))

    def test_rules_that_someone_wrote_are_not_lost(self):
        for rules in (RULES, "course: main\nroutes: [ { kind: PERFORM, to: designer }, { to: designer } ]",
                      "course: main\nroutes: [ { to: designer, holdEarly: 1d } ]",
                      "course: main\nroutes: [ { to: designer } ]\ncompletion: { default: ANY }"):
            with self.subTest(rules):
                self.save(rules=rules)
                versions = len(self.store.models())
                self.assertIn("latest version", self.refused(self.save_alone(), "INVALID_RULES")["message"])
                self.assertEqual(len(self.store.models()), versions)

    def test_the_root_process(self):
        """The only one that no other process uses. Otherwise the message names the candidates."""
        two = MINIMAL + "  - process: spare\n    sequence:\n      - { activity: read, type: STUDY, performers: [LEARNER] }\n"
        receipt = self.refused(self.save_alone(two), "INVALID_RULES")
        self.assertIn("main, spare", receipt["message"])
        self.assertEqual(receipt["details"]["problems"], [receipt["message"]])
        called = two.replace("{ activity: study, type: STUDY, performers: [LEARNER] }", "{ activity: study, calls: spare }")
        self.assertEqual(self.save_alone(called)["status"], "ACCEPTED")
        for path in [*EXAMPLES, FIXTURES / "adaptive.yaml"]:                 # fallbacks and handlers too
            with self.subTest(path.name):
                self.assertEqual(self.save_alone(path.read_text())["status"], "ACCEPTED")

    def test_a_model_with_problems_is_no_matter_of_rules(self):
        for bad in ("model: [", "model: m", MINIMAL.replace("type: STUDY", "colour: red")):
            self.refused(self.save_alone(bad), "INVALID_MODEL")
        self.refused(self.save_alone(adapter="console"), "NOT_ALLOWED")

    def test_the_name_of_the_adapter_is_quoted(self):
        for name in ("a: b", 'say "hi" # now', "null", "7", "é\\n🙂", "- x"):
            with self.subTest(name), contextlib.closing(Store()) as store:
                g = Gateway(EngineConfig(json.dumps({"adapters": {name: {"authors": True}}}, ensure_ascii=False)), store)
                for n in (1, 2):
                    receipt = g.submit(name, {"id": str(n), "type": "model.save", "data": {"model": MINIMAL}}, t("09:00:00"))
                    self.assertEqual((receipt["status"], receipt["model"]["version"]), ("ACCEPTED", 1), receipt)

    def test_a_course_from_a_named_and_from_the_latest_version(self):
        self.save(), self.save(MINIMAL.replace("activity: study", "activity: read"))
        self.assertEqual([self.start(c, m)["status"] for c, m in (("a", {"name": "minimal"}), ("b", {"name": "minimal", "version": 1}))], ["ACCEPTED"] * 2)
        self.assertEqual([i["activity"] for i in self.g.work("console")["items"]], ["read", "study"])
        for n, model in enumerate(({"name": "other"}, {"name": "minimal", "version": 9}, {"name": "minimal", "version": 10 ** 30})):
            self.refused(self.start(f"x{n}", model), "UNKNOWN_MODEL")
        for n, model in enumerate((None, "minimal", {}, {"version": 1}, {"name": "minimal", "version": "1"}, {"name": "minimal", "version": True})):
            self.refused(self.start(f"y{n}", model), "INVALID_COMMAND")
        check_store(self, self.store)


if __name__ == "__main__":
    unittest.main()
