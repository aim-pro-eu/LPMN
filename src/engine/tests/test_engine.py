"""One test per rule of docs/lpmn-runtime.md §3 (section in each docstring). Run: python3 -m unittest"""
import pathlib
import re
import sys
import unittest
from datetime import timedelta

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
from lpmn_engine import Engine, ModelError, Refused, load_model            # noqa: E402
from lpmn_engine import expr as X                                          # noqa: E402
from lpmn_engine import snapshot                                           # noqa: E402

HEAD = """
model: testModel
competences: [ { name: c1 }, { name: c2 } ]
goals: [ { name: G1, competence: c1, targetLevel: 0.5 } ]
artifactTypes: [ { name: Card, attributes: [ { name: ok, type: Bool } ] } ]
state:
  member:
    - { name: score, type: Real | null }
    - { name: n,     type: Int, default: 0 }
    - { name: card,  type: Card | null }
    - { name: vip,   type: Bool, provided: true, default: false }
  group:
    - { name: mark,  type: Real, default: 0 }
    - { name: rival, type: Group | null }
  course:
    - { name: x,      type: Int, default: 0 }
    - { name: trace,  type: Set<String>, default: [] }
    - { name: board,  type: Set<Card>, default: [] }
    - { name: groups, type: Set<Group>, default: [] }
services: [ { name: lms, inputs: [ { name: sent, type: Int } ], outputs: [ { name: receipt, type: Int } ] } ]
resources: [ { name: lab, type: LAB, capacity: 1 } ]
agents: [ { name: bot, capabilities: [grader] } ]
processes:
"""
SOLO = "type: STUDY, performers: { LEARNER: member }"


def engine(body, learners=3, data=None, **config):
    body = "\n".join("      " + line for line in body.strip("\n").splitlines())
    text = HEAD + "  - process: main\n    sequence:\n" + body
    eng = Engine(load_model(text), **config)
    eng.start("main", {"TRAINER": ["T"], "LEARNER": [f"L{i + 1}" for i in range(learners)]}, members=data)
    return eng


def finish(eng, activity, who=None, **outputs):
    """Hand in and say done for the open instance of `activity` (for member `who`)."""
    i = next(i for i in eng.open_instances() if i.activity == activity and who in (None, i.subject and i.subject.id))
    by = i.people.items[0].id if len(i.people) else i.agents[0]
    for k, v in outputs.items():
        eng.hand_in(i.id, k, v, by)
    eng.done(i.id, by)
    return i


def open_(eng): return sorted(i.activity + (f":{i.subject}" if i.subject else "") for i in eng.open_instances())


def actions(eng, action): return [e for e in eng.history if e.action == action]


class Expressions(unittest.TestCase):
    def value(self, text, **bound):
        class Host:
            course = None

            def navigate(self, base, attr, key): return base.get(attr)
        env = X.Env(Host())
        env.bound = bound
        return X.evaluate(X.parse(text), env)

    def test_precedence_and_types(self):
        self.assertEqual(self.value("1 + 2 * 3"), 7)
        self.assertTrue(self.value("not 1 > 2 and 2 in [1, 2]"))
        self.assertEqual(self.value("45min + 1.5h"), timedelta(minutes=135))
        self.assertEqual(self.value('"a\\"b"'), 'a"b')

    def test_null(self):
        """Expressions §6."""
        self.assertIsNone(self.value("null + 1"))
        self.assertFalse(self.value("null < 1"))
        self.assertTrue(self.value("null == null"))
        self.assertIsNone(self.value("a.b.c", a={"b": None}))
        self.assertEqual(self.value("max(null, 0.3)"), 0.3)
        self.assertIsNone(self.value("avg(x for x in [])"))
        self.assertEqual(len(self.value("[1, null, [1, 2]]")), 2)

    def test_short_circuit(self):
        self.assertFalse(self.value("false and 1 / 0 > 1"))
        with self.assertRaises(X.EvalError):
            self.value("1 / 0")

    def test_syntax_errors(self):
        for bad in ("1 < 2 < 3", "a.b[@c]", "all(x in [1])", "1 +", "filter", "a b"):
            with self.assertRaises(X.ExprSyntaxError, msg=bad):
                X.parse(bad)

    def test_documented_examples_parse(self):
        text = (HERE.parents[3] / "docs/lpmn-expressions.md").read_text()
        block = re.search(r"## 8\..*?```text\n(.*?)```", text, re.S).group(1)
        for line in filter(None, (re.sub(r"#.*", "", l).strip() for l in block.splitlines())):
            (X.parse_effect if re.search(r"[^=!<>]=[^=]", line) else X.parse)(line)


class Loading(unittest.TestCase):
    def refuses(self, body, text):
        with self.assertRaises(ModelError) as c:
            engine(body)
        self.assertIn(text, str(c.exception))

    def test_names_and_scopes(self):
        self.refuses("- if: course.nope == 1", "no attribute `nope`")
        self.refuses("- if: member.n == 1", "`member` is not available")
        self.refuses("- { update: u, effects: [ member.n = 1 ] }", "not available here")
        self.refuses("- if: completed(@ghost)", "@ghost is not an element")
        self.refuses(f"- {{ forEach: people(LEARNER), activity: a, {SOLO}, effects: [ member.vip = true ] }}",
                     "provided attribute")

    def test_jump_rules(self):
        """Metamodel §12.6: no jump into a parallel branch, a repeat or another run."""
        for block in ("- parallel: { one: [ { activity: t, type: STUDY, performers: [LEARNER] } ], two: [ { update: u } ] }",
                      "- { repeat: [ { activity: t, type: STUDY, performers: [LEARNER] } ], until: true, maxIterations: 1 }",
                      f"- {{ forEach: people(LEARNER), activity: t, {SOLO} }}"):
            self.refuses(block + "\n- { activity: a, type: STUDY, performers: [LEARNER], onError: { jumpTo: t } }",
                         "cannot be reached")

    def test_yaml_1_2_labels(self):
        eng = engine("- choice: { Yes: [], No: [] }\n  by: people(TRAINER)")
        self.assertEqual(eng.open_choices("T")[0].options, ["Yes", "No"])


class Blocks(unittest.TestCase):
    def test_if_decides_once_and_null_is_false(self):
        """§3.2.2"""
        eng = engine("""
- forEach: people(LEARNER)
  sequence:
    - if: member.score >= 0
      then: [ { update: t, effects: [ 'course.trace += "then"' ] } ]
      else: [ { update: e, effects: [ 'course.trace += "else"' ] } ]
""")
        self.assertEqual(eng.status, "COMPLETED")
        self.assertEqual(list(eng.course.attributes["trace"]), ["else"])

    def test_parallel_waits_for_every_branch(self):
        """§3.2.3"""
        eng = engine("""
- parallel:
    one: [ { activity: a, type: STUDY, performers: [LEARNER] } ]
    two: [ { activity: b, type: STUDY, performers: [TRAINER] } ]
- { activity: c, type: STUDY, performers: [TRAINER] }
""")
        finish(eng, "a")
        self.assertEqual(open_(eng), ["b"])
        finish(eng, "b")
        self.assertEqual(open_(eng), ["c"])

    CHOICE = """
- forEach: people(LEARNER)
  sequence:
    - choice:
        read: [ { update: r, effects: [ member.n = 1 ] } ]
        skip: []
      by: member
      timeout: 5min
      default: skip
"""

    def test_choice(self):
        """§3.2.4: choosers only, first choice counts, default at the timeout."""
        eng = engine(self.CHOICE, 2)
        c = eng.open_choices("L1")[0]
        with self.assertRaises(Refused):
            eng.choose(c.id, "read", "L2")
        eng.choose(c.id, "read", "L1")
        with self.assertRaises(Refused):
            eng.choose(c.id, "skip", "L1")
        eng.advance("5min")
        self.assertEqual(eng.status, "COMPLETED")
        self.assertEqual([h.attributes["n"] for h in eng.humans.values()][1:], [1, 0])
        self.assertIsNone(actions(eng, "CHOICE_MADE")[1].actor)

    def test_choice_with_nobody_fails(self):
        eng = engine("- choice: { a: [], b: [] }\n  by: filter(p in people(LEARNER) where p.vip)")
        self.assertEqual((eng.status, eng.root.error[0]), ("FAILED", "NO_CHOOSERS"))

    def test_repeat(self):
        """§3.2.5: until or maxIterations, handler counters start again in each iteration."""
        eng = engine("""
- repeat:
    - activity: a
      type: STUDY
      performers: [TRAINER]
      outputs: [ { name: v, type: Int, ensure: $output.v > 0 } ]
      effects: [ course.x = course.x + $output.v ]
      onError: { jumpTo: a }
  until: course.x >= 10
  maxIterations: 3
""")
        for v in (0, 1, 0, 2, 0, 3):
            finish(eng, "a", v=v)
        self.assertEqual((eng.status, eng.course.attributes["x"]), ("COMPLETED", 6))

    def test_wait(self):
        """§3.2.6"""
        eng = engine("- { wait: w, after: 7d }\n- { wait: v, at: now() + 1d }\n- { wait: past, at: now() - 1d }")
        eng.advance("7d")
        self.assertEqual(eng.status, "RUNNING")
        eng.advance("1d")
        self.assertEqual(eng.status, "COMPLETED")


class Runs(unittest.TestCase):
    def test_own_pace(self):
        """§3.3: each run goes on without waiting for the others."""
        eng = engine(f"- forEach: people(LEARNER)\n  sequence: [ {{ activity: a, {SOLO} }}, {{ activity: b, {SOLO} }} ]", 2)
        finish(eng, "a", "L1")
        self.assertEqual(open_(eng), ["a:L2", "b:L1"])

    def test_turns_follow_order_by(self):
        eng = engine(f"""
- {{ forEach: people(LEARNER), activity: s, {SOLO}, outputs: [ {{ name: v, type: Real }} ], effects: [ member.score = $output.v ] }}
- {{ forEach: people(LEARNER), concurrency: SEQUENTIAL, orderBy: member.score, activity: t, {SOLO} }}
""")
        for who, v in (("L1", 0.9), ("L2", 0.1), ("L3", 0.5)):
            finish(eng, "s", who, v=v)
        order = []
        while eng.status == "RUNNING":
            self.assertEqual(len(open_(eng)), 1)
            order.append(finish(eng, "t").subject.id)
        self.assertEqual(order, ["L2", "L3", "L1"])

    def test_default_order_is_natural(self):
        eng = engine(f"- {{ forEach: people(LEARNER), concurrency: SEQUENTIAL, activity: t, {SOLO} }}", 11)
        order = [finish(eng, "t").subject.id for _ in range(11)]
        self.assertEqual(order, [f"L{i}" for i in range(1, 12)])

    def test_at_least_cancels_the_rest(self):
        eng = engine(f"- {{ forEach: people(LEARNER), completion: {{ atLeast: 1 }}, activity: a, {SOLO}, "
                     "outputs: [ { name: v, type: Int } ], effects: [ member.n = $output.v ] }")
        i = eng.tasks("L2")[0]
        eng.hand_in(i.id, "v", 7, "L2")
        finish(eng, "a", "L1", v=1)
        self.assertEqual(eng.status, "COMPLETED")
        self.assertEqual([eng.humans[p].attributes["n"] for p in ("L1", "L2", "L3")], [1, 0, 0])
        self.assertEqual(i.state, "CANCELLED")

    def test_fraction(self):
        eng = engine(f"- {{ forEach: people(LEARNER), completion: {{ fraction: 0.8 }}, activity: a, {SOLO} }}", 5)
        for p in ("L1", "L2", "L3"):
            finish(eng, "a", p)
        self.assertEqual(eng.status, "RUNNING")
        finish(eng, "a", "L4")
        self.assertEqual(eng.status, "COMPLETED")

    def test_deadline_keeps_what_was_handed_in(self):
        """§3.3, completion timeout: effects of what was handed in apply; the rest of the run does not."""
        eng = engine(f"""
- forEach: people(LEARNER)
  completion: {{ timeout: 1d }}
  sequence:
    - {{ activity: a, {SOLO}, outputs: [ {{ name: v, type: Int }} ], effects: [ member.n = $output.v ], timeout: 3d, onTimeout: {{}} }}
    - {{ update: after, effects: [ 'course.trace += "after"' ] }}
""", 2)
        eng.hand_in(eng.tasks("L1")[0].id, "v", 4, "L1")
        eng.advance("1d")
        self.assertEqual(eng.status, "COMPLETED")
        self.assertEqual([eng.humans[p].attributes["n"] for p in ("L1", "L2")], [4, 0])
        self.assertEqual(len(eng.course.attributes["trace"]), 0)

    def test_set_is_fixed_when_reached(self):
        eng = engine(f"- {{ forEach: people(LEARNER), activity: a, {SOLO} }}\n"
                     f"- {{ forEach: people(LEARNER), activity: b, {SOLO} }}", 1)
        eng.add_person("L9", ["LEARNER"])
        finish(eng, "a")
        self.assertEqual(open_(eng), ["b:L1", "b:L9"])

    def test_empty(self):
        self.assertEqual(engine(f"- {{ forEach: people(LEARNER), activity: a, {SOLO} }}", 0).status, "COMPLETED")
        eng = engine(f"- {{ forEach: people(LEARNER), completion: {{ atLeast: 1 }}, activity: a, {SOLO} }}", 0)
        self.assertEqual(eng.status, "FAILED")


class Activities(unittest.TestCase):
    def test_done_needs_the_required_outputs(self):
        """§3.4.1 step 5"""
        eng = engine("- { activity: a, type: STUDY, performers: [LEARNER], outputs: [ { name: v, type: Int }, "
                     "{ name: o, type: Int | null } ] }")
        i = eng.tasks("L1")[0]
        with self.assertRaises(Refused):
            eng.done(i.id, "L1")
        with self.assertRaises(Refused):
            eng.hand_in(i.id, "v", "three", "L1")
        with self.assertRaises(Refused):
            eng.hand_in(i.id, "v", 3, "T")
        eng.hand_in(i.id, "v", 3, "L1")
        eng.done(i.id, "L2")
        self.assertEqual(eng.status, "COMPLETED")

    def test_done_by_all(self):
        eng = engine("- { activity: a, type: STUDY, performers: [LEARNER] }", 2, completion={"activities": {"a": {"completeBy": "ALL"}}})
        i = eng.tasks("L1")[0]
        eng.done(i.id, "L1")
        self.assertEqual(eng.status, "RUNNING")
        eng.done(i.id, "L2")
        self.assertEqual(eng.status, "COMPLETED")

    def test_effects_read_the_state_before(self):
        """§3.7"""
        eng = engine("- { update: u, effects: [ course.x = course.x + 1 ] }\n"
                     "- { forEach: people(LEARNER), update: v, effects: [ member.n = course.x, course.x = member.n + 5 ] }", 1)
        self.assertEqual((eng.humans["L1"].attributes["n"], eng.course.attributes["x"]), (1, 5))

    def test_artifacts(self):
        """§3.4.3: authors, given, previous; immutable and registered only on completion."""
        eng = engine("""
- activity: a
  type: STUDY
  performers: [TRAINER, LEARNER]
  outputs: [ { name: first, type: Card, authors: people(TRAINER) } ]
  effects: [ course.board += $output.first ]
- forEach: people(LEARNER)
  activity: b
  type: STUDY
  performers: { LEARNER: member }
  outputs: [ { name: second, type: Card, given: { ok: member.vip }, previous: member.card } ]
  effects: [ member.card = $output.second, course.board += $output.second ]
""", 1, {"L1": {"vip": True}})
        with self.assertRaises(Refused):
            eng.hand_in(eng.tasks("T")[0].id, "first", {}, "T")               # `ok` is missing
        finish(eng, "a", first={"ok": False})
        finish(eng, "b", second={"ok": False})
        one, two = eng.course.attributes["board"]
        self.assertEqual([p.id for p in one.authors], ["T"])
        self.assertEqual((two.attributes["ok"], two.previous, two.activity), (True, None, "b"))

    def test_groups(self):
        eng = engine("""
- activity: form
  type: GROUP_FORMATION
  performers: [TRAINER]
  outputs: [ { name: gs, type: Set<Group>, ensure: all(g in $output.gs where g.rival != null and g.rival != g) } ]
  effects: [ course.groups = $output.gs ]
  onError: { jumpTo: form, maxAttempts: 1 }
- { forEach: course.groups, update: m, effects: [ group.mark = size(group.rival.members) ] }
- { forEach: people(LEARNER), update: s, effects: [ member.score = avg(g.mark for g in member.groups) ] }
""", 3)
        finish(eng, "form", gs=[{"members": ["L1", "L2", "L3"]}])
        self.assertEqual(eng.groups, {})                                      # the ensure failed: nothing is kept
        finish(eng, "form", gs=[{"label": "A", "members": ["L1", "L2"], "rival": "B"},
                                {"label": "B", "members": ["L3"], "rival": "A"}])
        self.assertEqual([eng.humans[p].attributes["score"] for p in ("L1", "L3")], [1, 2])

    def test_resources_and_agents_wait(self):
        """§3.4.1 step 3"""
        eng = engine(f"- {{ forEach: people(LEARNER), activity: a, {SOLO}, resources: [lab] }}\n"
                     "- { forEach: people(LEARNER), activity: g, type: ASSESSMENT, agents: [bot] }", 2, agents={"bot": 1})
        for name in ("a", "a", "g", "g"):
            running = [i for i in eng.open_instances() if i.state == "RUNNING"]
            self.assertEqual(len(running), 1)
            eng.done(running[0].id, "bot" if name == "g" else running[0].subject.id)
        self.assertEqual(eng.status, "COMPLETED")

    def test_services(self):
        body = ("- { activity: a, invokes: lms, with: { sent: course.x + 1 }, effects: [ course.x = $output.receipt ], "
                "onError: { do: { activity: r, type: STUDY, performers: [TRAINER] } } }")
        eng = engine(body)
        i = eng.open_instances("SERVICE")[0]
        self.assertEqual(eng.instances[i.id].arguments_sent, {"sent": 1})
        eng.service_succeeded(i.id, {"receipt": 42})
        self.assertEqual((eng.status, eng.course.attributes["x"]), ("COMPLETED", 42))
        for answer in (lambda e, i: e.service_failed(i, "HTTP_500"), lambda e, i: e.service_succeeded(i, {"receipt": "x"})):
            eng = engine(body)
            answer(eng, eng.open_instances("SERVICE")[0].id)
            self.assertEqual(open_(eng), ["r"])

    def test_nobody_bound(self):
        eng = engine("- { activity: a, type: STUDY, performers: { LEARNER: 'filter(p in people(LEARNER) where p.vip)' } }")
        self.assertEqual(eng.root.error[0], "NO_PERFORMERS")


class Timeouts(unittest.TestCase):
    def test_effects_that_read_a_missing_output_are_skipped(self):
        """§3.5"""
        eng = engine("""
- { update: u, effects: [ course.x = 9 ] }
- activity: a
  type: STUDY
  performers: [TRAINER]
  timeout: 10min
  outputs: [ { name: v, type: Int }, { name: t, type: String } ]
  effects: [ course.x = $output.v, course.trace += $output.t, 'course.trace += "end"' ]
  onTimeout: { do: { activity: after, type: STUDY, performers: [TRAINER] } }
""")
        eng.hand_in(eng.tasks("T")[0].id, "t", "got", "T")
        eng.advance("10min")
        self.assertEqual(eng.course.attributes["x"], 9)
        self.assertEqual(set(eng.course.attributes["trace"]), {"got", "end"})
        self.assertEqual(open_(eng), ["after"])

    def test_called_process_returns_its_outputs_so_far(self):
        text = HEAD + """
  - process: main
    sequence:
      - { activity: c, calls: sub, performers: [LEARNER], timeout: 1h, effects: [ course.x = $output.out ] }
  - process: sub
    outputs: [ { name: out, type: Int, default: 0 } ]
    sequence:
      - { update: one, effects: [ process.out = 5 ] }
      - { activity: never, type: STUDY, performers: [LEARNER] }
"""
        eng = Engine(load_model(text))
        eng.start("main", {"LEARNER": ["L1"]})
        eng.advance("1h")
        self.assertEqual((eng.status, eng.course.attributes["x"]), ("COMPLETED", 5))
        self.assertEqual(eng.instance("never#1").state, "CANCELLED")


class Handlers(unittest.TestCase):
    REMEDY = """
- forEach: people(LEARNER)
  activity: work
  type: EXERCISE
  performers: { LEARNER: member }
  requires: [ { if: "member.mastery[@c1] >= 0.5", goal: G1 } ]
  onUnmet:
    do:
      activity: help
      type: FEEDBACK
      performers: { TRAINER: people(TRAINER), LEARNER: member }
      outputs: [ { name: v, type: Real } ]
      effects: [ "member.mastery[@c1] = $output.v" ]
    jumpTo: work
    maxAttempts: 2
    exhausted: %s
"""

    def test_remediation_is_per_run(self):
        """§3.6.3: only the run whose prerequisite failed is affected, and it checks again."""
        eng = engine(self.REMEDY % "FAIL", 2)
        finish(eng, "help", "L1", v=0.8)
        self.assertEqual(open_(eng), ["help:L2", "work:L1"])
        self.assertEqual(eng.tasks("L1")[0].attempt, 2)

    def test_exhausted(self):
        """§3.6.2"""
        for how, status, still in (("PROCEED", "RUNNING", ["work:L1"]), ("SKIP", "COMPLETED", []), ("FAIL", "FAILED", [])):
            eng = engine(self.REMEDY % how, 1)
            finish(eng, "help", v=0.1)
            finish(eng, "help", v=0.2)
            self.assertEqual((eng.status, open_(eng)), (status, still), how)

    def test_one_learner_fails_the_whole_course(self):
        eng = engine(self.REMEDY % "FAIL", 2)
        finish(eng, "help", "L1", v=0.9)
        finish(eng, "help", "L2", v=0)
        finish(eng, "help", "L2", v=0)
        self.assertEqual(eng.status, "FAILED")
        self.assertEqual(eng.instance("work#3").state, "CANCELLED")

    def test_error_keeps_nothing(self):
        """§3.6.1: without a handler the process fails; with one the flow goes on."""
        body = """
- activity: a
  type: STUDY
  performers: [TRAINER]
  outputs: [ { name: v, type: Int } ]
  effects: [ 'course.trace += "no"', course.x = round(1 / $output.v) ]
"""
        eng = engine(body)
        finish(eng, "a", v=0)
        self.assertEqual((eng.status, eng.root.error[0], len(eng.course.attributes["trace"])), ("FAILED", "EXPR_ERROR", 0))
        eng = engine(body + "  onError: {}")
        finish(eng, "a", v=0)
        self.assertEqual((eng.status, len(eng.course.attributes["trace"])), ("COMPLETED", 0))

    def test_jump_out_of_parallel_cancels_every_branch(self):
        """§3.6.4"""
        eng = engine("""
- { activity: start, type: STUDY, performers: [TRAINER] }
- parallel:
    one:
      - { activity: a, type: STUDY, performers: [TRAINER], timeout: 1h, onTimeout: { jumpTo: start } }
    two:
      - { activity: b, type: STUDY, performers: [LEARNER] }
""")
        finish(eng, "start")
        eng.advance("1h")
        self.assertEqual(open_(eng), ["start"])
        self.assertEqual(eng.instance("b#1").state, "CANCELLED")
        finish(eng, "start")
        self.assertEqual(open_(eng), ["a", "b"])
        eng.advance("1h")                                                     # maxAttempts 1 is used up
        self.assertEqual(eng.status, "FAILED")

    def test_jump_inside_a_branch_leaves_the_others(self):
        eng = engine("""
- parallel:
    one:
      - { activity: s, type: STUDY, performers: [TRAINER] }
      - { activity: a, type: STUDY, performers: [TRAINER], timeout: 1h, onTimeout: { jumpTo: s } }
    two:
      - { activity: b, type: STUDY, performers: [LEARNER] }
""")
        finish(eng, "s")
        eng.advance("1h")
        self.assertEqual(open_(eng), ["b", "s"])
        self.assertEqual(eng.instance("b#1").state, "RUNNING")

    def test_jump_into_a_choice_branch_does_not_ask_again(self):
        eng = engine("""
- choice:
    long: [ { activity: p, type: STUDY, performers: [TRAINER] }, { activity: q, type: STUDY, performers: [TRAINER] } ]
    short: []
  by: people(TRAINER)
- { activity: z, type: STUDY, performers: [TRAINER], timeout: 1h, onTimeout: { jumpTo: q } }
""")
        eng.choose(eng.open_choices("T")[0].id, "short", "T")
        eng.advance("1h")
        self.assertEqual(open_(eng), ["q"])
        self.assertEqual(len(actions(eng, "CHOICE_OFFERED")), 1)
        finish(eng, "q")
        self.assertEqual(open_(eng), ["z"])

    def test_failure_in_a_called_process_reaches_the_caller(self):
        """§3.1"""
        text = HEAD + """
  - process: main
    sequence:
      - { activity: c, calls: sub, performers: [LEARNER], onError: { do: { activity: plan_b, type: STUDY, performers: [LEARNER] } } }
  - process: sub
    roles: { LEARNER: 2..* }
    sequence: [ { activity: a, type: STUDY, performers: [LEARNER] } ]
"""
        eng = Engine(load_model(text))
        eng.start("main", {"LEARNER": ["L1"]})
        self.assertEqual(open_(eng), ["plan_b"])
        self.assertEqual(actions(eng, "ACTIVITY_FAILED")[0].details["code"], "ROLES_UNMET")


FRAGMENT = """
process: frag_%d
outputs: [ { name: submittedSolution, type: SqlSolution | null } ]
sequence:
  - activity: solve_%d
    type: EXERCISE
    modality: ONLINE_ASYNC
    forEach: people(LEARNER)
    concurrency: SEQUENTIAL
    duration: 20min
    performers: { LEARNER: member }
    outputs: [ { name: mine_%d, type: SqlSolution }, { name: level_%d, type: Real } ]
    effects: [ process.submittedSolution = $output.mine_%d, "member.mastery[@sql_select] = $output.level_%d" ]
"""


class NotationExample(unittest.TestCase):
    """The sqlCourse of notation §2: an adaptive activity, agents, fraction completion."""

    def test_sql_course(self):
        from lpmn_engine.model import load_yaml
        notation = (HERE.parents[3] / "docs/lpmn-notation.md").read_text()
        text = next(b for b in re.findall(r"```yaml\n(.*?)```", notation, re.S) if b.startswith("model: sqlCourse"))
        eng = Engine(load_model(text))
        people = {"TRAINER": ["T"], "LEARNER": ["L1", "L2", "L3"]}
        with self.assertRaises(Refused):                                      # README, finding 7
            eng.start("introSql", people, members={p: {"priorSql": True} for p in ("L1", "L2", "L3")})
        eng.start("introSql", people, members={"T": {"priorSql": True}, "L1": {"priorSql": True}, "L2": {"priorSql": True}, "L3": {"priorSql": False}})
        finish(eng, "lecture")
        fragment = lambda n: load_yaml(FRAGMENT.replace("%d", str(n)))
        wanting = {i.subject.id: i for i in eng.open_instances("FRAGMENT")}
        self.assertEqual({k: i.activity for k, i in wanting.items()}, {"L1": "practice", "L2": "practice", "L3": "catchUp"})
        bad = fragment(0)
        bad["sequence"][0]["modality"] = "IN_PERSON"
        with self.assertRaises(Refused):
            eng.provide_fragment(wanting["L1"].id, bad)
        # L1 reaches the goal with the second fragment, L2 with the first
        for n, (who, level) in enumerate((("L1", 0.4), ("L1", 0.9), ("L2", 0.8)), 1):
            eng.provide_fragment(wanting[who].id, fragment(n))
            finish(eng, f"solve_{n}", **{f"mine_{n}": {"exercise": "e", "passesTests": True}, f"level_{n}": level})
        self.assertEqual(wanting["L2"].state, "COMPLETED")
        # L3 still lacks sql_tables: 2 of 3 runs is under 0.8, so the block waits for them
        eng.generation_failed(wanting["L3"].id, "no generator")
        self.assertEqual((eng.status, eng.root.error[0]), ("FAILED", "ADAPTATION_FAILED"))


class Refusals(unittest.TestCase):
    def test_a_refused_command_leaves_no_trace(self):
        eng = engine("- { activity: a, type: STUDY, performers: [TRAINER], outputs: [ { name: v, type: Int } ] }")
        before = (len(eng.history), snapshot.save(eng))
        with self.assertRaises(Refused):
            eng.done("a#1", "T")
        self.assertEqual((len(eng.history), snapshot.save(eng)), before)


RESTARTING = (("SCN01", 20), ("ADAPTIVE", 22))                          # in these the simulator restarts the gateway


class Scenarios(unittest.TestCase):
    """A few random courses of each example and of the adaptive scenario; `play` also checks that the same commands give the same course, and that no work is left open."""

    def test_examples(self):
        import simulate
        for scenario, path in simulate.SCENARIOS.items():
            text = path.read_text()
            for seed in range(5):
                with self.subTest(path.name, seed=seed):
                    status, _, _, blocked = simulate.play(scenario, text, seed)
                    self.assertEqual(status, "COMPLETED", blocked)

    def test_restored_after_every_command(self):
        """Beside a course that is never interrupted (FR-030), also when the gateway restarts, which it does in these."""
        import simulate
        self.addCleanup(setattr, simulate.RecordedApi, "restore_every_command", False)
        simulate.RecordedApi.restore_every_command = True
        before = simulate.seen["restarts"]
        for scenario, seed in RESTARTING:
            with self.subTest(scenario, seed=seed):
                self.assertEqual(simulate.play(scenario, simulate.SCENARIOS[scenario].read_text(), seed)[0], "COMPLETED")
        self.assertGreater(simulate.seen["restarts"], before)


if __name__ == "__main__":
    unittest.main()
