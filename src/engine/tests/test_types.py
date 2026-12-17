"""Static types of expressions (docs/lpmn-expressions.md §3 to §5, docs/lpmn-metamodel.md §11)."""
import re
import unittest

from support import ROOT
from lpmn_engine import load_model
from lpmn_engine.expr import parse
from lpmn_engine.types import Scope, Type, Typing

MODEL = load_model("""
model: typesModel
roles: [ { name: OBSERVER } ]
competences: [ { name: c1 } ]
goals: [ { name: G1, competence: c1, targetLevel: 0.5 } ]
artifactTypes: [ { name: Card, attributes: [ { name: ok, type: Bool | null } ] }, { name: Log } ]
services: [ { name: lms } ]
state:
  member:
    - { name: tries, type: Int, default: 0 }
    - { name: score, type: Real | null }
    - { name: card, type: Card | null }
    - { name: log, type: Log | null }
    - { name: pace, type: EModality, default: ONLINE_ASYNC }
  group: [ { name: rival, type: Group | null } ]
  course: [ { name: groups, type: Set<Group>, default: [] }, { name: cards, type: Set<Card>, default: [] }, { name: ends, type: Timestamp | null } ]
processes:
  - process: main
    inputs: [ { name: limit, type: Duration, default: 1h } ]
    outputs: [ { name: best, type: Human | null } ]
    sequence: [ { activity: study, type: STUDY, performers: [LEARNER] } ]
""")
TYPING = Typing(MODEL, MODEL.source.kinds)
SCOPE = Scope(frozenset(("member", "group", "course", "process")), MODEL.processes["main"],
              {"$attempt": Type("Int"), "$unmet": Type("Prerequisite", True)}, MODEL.artifact_types["Card"])


def infer(text): return str(TYPING.infer(parse(text), SCOPE))


def problems(text, want=None, scope=SCOPE): return TYPING.check(parse(text), scope, want and Type.parse(want))


class Inference(unittest.TestCase):
    def test_each_operator_function_and_attribute(self):
        for text, expected in {
                "1": "Int", "1.5": "Real", '"a"': "String", "1h": "Duration", "true": "Bool", "@c1": "Competence", "@G1": "Goal",
                "@study": "Activity", "@lms": "Service",
                "1 + 1": "Int", "1 + 1.5": "Real", "1 / 1": "Real", "1h + 1h": "Duration", "now() + 1h": "Timestamp",
                "now() - 1h": "Timestamp", "1h * 2": "Duration", "1h / 2": "Duration", "member.score + 1": "Real | null",
                "1 < 2": "Bool", "1h < 2h": "Bool", "1 == 1.0": "Bool", "1 in [1]": "Bool", "not true": "Bool",
                "member": "Human", "group": "Group", "member.mastery[@c1]": "Real", "member.mastery": "Mastery",
                "member.groups": "Set<Group>", "group.members": "Set<Human>", "group.rival.members": "Set<Human> | null",
                "member.tries": "Int", "member.card": "Card | null", "member.card.ok": "Bool | null", "member.card.authors": "Set<Human> | null",
                "member.card.activity": "Activity | null", "member.card.createdAt": "Timestamp | null", "member.card.previous": "Card | null",
                "process.limit": "Duration", "process.best": "Human | null", "course.ends": "Timestamp | null",
                "$attempt": "Int", "$unmet": "Set<Prerequisite>", "$output.ok": "Bool | null",
                "people(LEARNER)": "Set<Human>", "reached(@G1)": "Bool", "completed(@study)": "Bool", "goals($unmet)": "Set<Goal>",
                "size(course.groups)": "Int", "round(1.5)": "Int", "min(1, 2)": "Int", "max(1, 2.5)": "Real", "now()": "Timestamp",
                "min(member.score, 1)": "Real", "elapsed(@study)": "Duration | null",
                "all(x in course.groups where true)": "Bool", "count(x in course.groups where true)": "Int",
                "filter(x in course.groups where size(x.members) > 1)": "Set<Group>",
                "collect(x.members for x in course.groups)": "Set<Human>", "avg(x.tries for x in people(LEARNER))": "Real | null",
                "[1, 2.5]": "Set<Real>", "[member.card, course.cards]": "Set<Card>", "[member.card, member.log]": "Set<Artifact>"}.items():
            with self.subTest(text):
                self.assertEqual(infer(text), expected)

    def test_constants_take_the_expected_enumeration(self):
        for text, want in (("IN_PERSON", "EModality"), ("OBSERVER", "Role"), ("TRAINER", "Role"), ("member.pace == IN_PERSON", "Bool"),
                           ("IN_PERSON == member.pace", "Bool"), ("member.pace in [IN_PERSON, ONLINE_SYNC]", "Bool"), ("[IN_PERSON]", "Set<EModality>")):
            with self.subTest(text):
                self.assertEqual(problems(text, want), [])
        for text, want in (("LECTURE", "EModality"), ("NOBODY", "Role"), ("IN_PERSON", None), ("IN_PERSON", "Int"), ("people(NOBODY)", None),
                           ("member.pace == LECTURE", "Bool")):
            with self.subTest(text):
                self.assertEqual(len(problems(text, want)), 1)

    def test_promotions(self):
        for text, want in (("1", "Real"), ("member", "Set<Human>"), ("member.card", "Artifact | null"), ("course.cards", "Set<Artifact>"),
                           ("[]", "Set<Human>"), ("null", "Int | null"), ("null", "Bool"), ("[member, people(LEARNER)]", "Set<Human>")):
            with self.subTest(text):
                self.assertEqual(problems(text, want), [])

    def test_errors(self):
        for text, want in (("1.5", "Int"), ("people(LEARNER)", "Human"), ("null", "Int"), ('"a"', "Int"), ("member.log", "Card"),
                           ('1 + "a"', None), ("1h + 1", None), ("1h * 1h", None), ("now() + now()", None), ("now() + 1", None),
                           ("true + true", None), ('1 == "a"', None), ("1 < 1h", None), ('"a" < "b"', None), ("member == group", None),
                           ("member < member", None), ("1 in [true]", None), ("course.groups in course.groups", None),
                           ("1 and true", None), ("not 1", None), ("member.nope", None), ("course.groups.members", None),
                           ("member.mastery[@G1]", None), ("member.mastery[@nope]", None), ("@nope", None), ("nope", None), ("nope(1)", None),
                           ("size()", None), ("reached(@c1)", None), ("completed(@G1)", None), ("[1, true]", None), ("member.card.nope", None),
                           ("round(true)", None), ("avg(x for x in people(LEARNER))", None), ("all(x in course.groups where 1)", None),
                           ("$nope", None), ("$output.nope", None), ("now().x", None)):
            with self.subTest(text):
                self.assertEqual(len(problems(text, want)), 1, problems(text, want))

    def test_one_mistake_is_reported_once(self):
        self.assertEqual(len(problems("member.nope + 1 > 2 and true", "Bool")), 1)
        self.assertEqual(len(problems("collect(x.nope for x in filter(y in course.groups where y.rival == null))", "Set<Int>")), 1)

    def test_roots_and_variables_only_where_they_exist(self):
        """§4"""
        bare = Scope(frozenset(("course",)))
        for text in ("member", "group", "process.limit", "$attempt", "$unmet", "$output.ok", "reached(@G1)", "completed(@study)"):
            with self.subTest(text):
                self.assertEqual(len(problems(text, scope=bare)), 1)

    def test_nested_binders_stay_fast(self):
        text = "course.groups"
        for i in range(30):
            text = f"filter(x{i} in {text} where true)"
        self.assertEqual(infer(text), "Set<Group>")

    def test_every_function_of_the_document_is_known(self):
        table = (ROOT / "docs/lpmn-expressions.md").read_text().split("## 5. Functions")[1].split("| Binder |")[0]
        from lpmn_engine.types import PARAMETERS
        self.assertEqual(set(re.findall(r"`(\w+)\(", "\n".join(l.split(" | ")[0] for l in table.splitlines()))), set(PARAMETERS))


if __name__ == "__main__":
    unittest.main()
