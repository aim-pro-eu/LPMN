"""The rules of docs/lpmn-runtime.md §3 that test_engine.py does not cover.

RULES lists every rule of §3 with the tests that cover it. test_coverage.py checks the list (SC-003).
"""
import unittest
from datetime import timedelta

from test_engine import HEAD, SOLO, actions, engine, finish, open_
from lpmn_engine import Engine, Refused, load_model
from lpmn_engine.expr import ElementRef

E, R, A, D, S, G = "test_engine.", "test_runtime.", "test_api.", "test_adaptive.", "test_soundness.", "test_agents."
RULES = [
    ("3.1", "people, inputs and defaults when the root process starts", R + "Processes.test_inputs_and_role_cardinalities"),
    ("3.1", "provided attributes: the value, else the default, else null, else refused; logged once", R + "Processes.test_provided_attributes"),
    ("3.1", "a called process gets the participants by role, and `with` values evaluated in the caller's scope", R + "Processes.test_called_process"),
    ("3.1", "`people(R)` is of the current process; `member` and `group` do not cross", R + "Processes.test_called_process"),
    ("3.1", "role cardinalities not met: onError", E + "Handlers.test_failure_in_a_called_process_reaches_the_caller"),
    ("3.1", "outputs become the caller's $output", R + "Processes.test_called_process"),
    ("3.1", "a failure propagates to the caller's onError", R + "Processes.test_failure_propagates"),
    ("3.2.1", "nodes in order; an empty sequence ends at once", R + "Blocks.test_sequence"),
    ("3.2.2", "decided once; null is else; logged", E + "Blocks.test_if_decides_once_and_null_is_false"),
    ("3.2.3", "every branch starts; ends when all have ended", E + "Blocks.test_parallel_waits_for_every_branch"),
    ("3.2.4", "offered to the choosers; first choice counts, later ones are refused", E + "Blocks.test_choice"),
    ("3.2.4", "no choosers: the process fails", E + "Blocks.test_choice_with_nobody_fails"),
    ("3.2.4", "timeout takes the default, chosen by nobody", R + "Blocks.test_choice_timeout"),
    ("3.2.4", "withdrawn when its scope is cancelled; a jump to the block asks again", R + "Blocks.test_choice_withdrawn_and_offered_again"),
    ("3.2.5", "until, maxIterations, new instances", E + "Blocks.test_repeat"),
    ("3.2.5", "attempt counters start again in each iteration; a jump to the block restarts at 1", R + "Blocks.test_repeat_counters_and_restart"),
    ("3.2.6", "after and at", E + "Blocks.test_wait"),
    ("3.2.6", "a time already past does not wait", R + "Blocks.test_wait_until_a_time_past"),
    ("3.3", "the set is fixed when the block is reached", E + "Runs.test_set_is_fixed_when_reached"),
    ("3.3", "every instance in a run has its member or group; nested blocks bind both", R + "Runs.test_nested_runs_bind_both"),
    ("3.3", "a run completes however its activities ended", R + "Runs.test_a_run_completes_however_its_activities_ended"),
    ("3.3", "PARALLEL: all at once", E + "Runs.test_own_pace"),
    ("3.3", "SEQUENTIAL: turns by orderBy, each sees the effects before it", E + "Runs.test_turns_follow_order_by"),
    ("3.3", "SEQUENTIAL: by id without orderBy", E + "Runs.test_default_order_is_natural"),
    ("3.3", "a handler's do runs within the turn; runs are logged", R + "Runs.test_a_remediation_keeps_the_turn"),
    ("3.3", "atLeast cancels the runs still going", E + "Runs.test_at_least_cancels_the_rest"),
    ("3.3", "waiting runs are skipped", R + "Runs.test_waiting_runs_are_skipped"),
    ("3.3", "atLeast is an expression", R + "Runs.test_limits_are_expressions"),
    ("3.3", "fraction", E + "Runs.test_fraction"),
    ("3.3", "completion timeout keeps what was handed in, and never runs onTimeout", E + "Runs.test_deadline_keeps_what_was_handed_in"),
    ("3.3", "the empty set", E + "Runs.test_empty"),
    ("3.4.1", "attempt counts within the run", E + "Handlers.test_remediation_is_per_run"),
    ("3.4.1", "every unmet prerequisite is in $unmet", R + "Activities.test_unmet_prerequisites"),
    ("3.4.1", "a person in two roles is an error", R + "Activities.test_two_roles"),
    ("3.4.1", "waits for an agent or a resource", E + "Activities.test_resources_and_agents_wait"),
    ("3.4.1", "handing in again replaces", R + "Activities.test_handing_in_again_replaces"),
    ("3.4.1", "done needs the required outputs", E + "Activities.test_done_needs_the_required_outputs"),
    ("3.4.1", "ensure fails: ENSURE_FAILED, and nothing is kept", R + "Activities.test_ensure"),
    ("3.4.1", "a missing optional output is null, a missing set empty", R + "Activities.test_missing_optional_outputs"),
    ("3.4.1", "services", E + "Activities.test_services"),
    ("3.4.1", "update steps complete at once", R + "Blocks.test_sequence"),
    ("3.4.2", "agents hand in; what they see; AGENT_FAILED", A + "Kinds.test_agent"),
    ("3.4.2", "the identifier of the agent, in everything that results", G + "Recorded.test_in_everything_that_results"),
    ("3.4.2", "an agent sees only the state of its work", A + "Kinds.test_agent_sees_only_the_state_of_its_work"),
    ("3.4.2", "state changes and artifacts record the agent", R + "Activities.test_agents_are_recorded"),
    ("3.4.3", "artifacts: given, authors, previous", E + "Activities.test_artifacts"),
    ("3.4.3", "a set gives one artifact per element; authors by default; none from a service", R + "Activities.test_authors"),
    ("3.4.3", "groups: members, defaults, h.groups", E + "Activities.test_groups"),
    ("3.5", "completes with what was handed in; effects that read a missing output are skipped", E + "Timeouts.test_effects_that_read_a_missing_output_are_skipped"),
    ("3.5", "an output not handed in is not checked; artifacts of those handed in", R + "Timeouts.test_ensure_and_artifacts"),
    ("3.5", "a called process returns its outputs so far", E + "Timeouts.test_called_process_returns_its_outputs_so_far"),
    ("3.5", "without onTimeout the flow goes on; simultaneous deadlines", R + "Timeouts.test_simultaneous_deadlines"),
    ("3.6.1", "attempts, do, and resuming after the activity", R + "Handlers.test_do_without_jump"),
    ("3.6.1", "what a failed instance keeps; an error without a handler", E + "Handlers.test_error_keeps_nothing"),
    ("3.6.2", "FAIL, SKIP, PROCEED", E + "Handlers.test_exhausted"),
    ("3.6.2", "SKIP of onError and onTimeout", R + "Handlers.test_skip_keeps_what_the_ending_keeps"),
    ("3.6.2", "FAIL cancels every other run", E + "Handlers.test_one_learner_fails_the_whole_course"),
    ("3.6.3", "only the run concerned is remediated", E + "Handlers.test_remediation_is_per_run"),
    ("3.6.4", "leaving a parallel block cancels its branches", E + "Handlers.test_jump_out_of_parallel_cancels_every_branch"),
    ("3.6.4", "a jump to the parallel block starts its branches again", R + "Handlers.test_jump_to_a_parallel_block"),
    ("3.6.4", "a jump within a branch leaves the others", E + "Handlers.test_jump_inside_a_branch_leaves_the_others"),
    ("3.6.4", "into a branch of a choice: not asked again", E + "Handlers.test_jump_into_a_choice_branch_does_not_ask_again"),
    ("3.6.4", "into a branch of an if: not decided again", R + "Handlers.test_jump_into_an_if_branch"),
    ("3.6.4", "to a forEach block: a new aggregate; state is not undone", R + "Handlers.test_jump_to_a_for_each_block"),
    ("3.7", "every effect reads the state before the step", E + "Activities.test_effects_read_the_state_before"),
    ("3.7", "ADD of an element, a set and null; every write is logged", R + "Effects.test_add"),
    ("3.7", "the whole mastery map", R + "Effects.test_whole_mastery_map"),
    ("3.8", "generation, until, iterations, fallback", E + "NotationExample.test_sql_course"),
    ("3.8", "an invalid fragment is refused and may be tried again", A + "Kinds.test_generate"),
    ("3.8", "what a generator receives", D + "Acceptance.test_1_what_the_generator_is_given"),
    ("3.8", "the state a generator receives", A + "Kinds.test_state_passed_to_a_generator"),
    ("3.8", "every rule, every constraint, role cardinalities and outputs; every reason is given", D + "Acceptance.test_2_every_reason_for_a_refusal"),
    ("3.8", "soundness: it can always complete", S + "Unsound.test_a_room_that_the_called_process_also_needs"),
    ("3.8", "soundness: failing counts as completing, but it must be able to complete", S + "Unsound.test_it_can_only_fail"),
    ("3.8", "soundness: a forEach is explored with at most two runs", S + "Unsound.test_two_runs_competing_for_two_rooms"),
    ("3.8", "FRAGMENT_GENERATED and FRAGMENT_BOUND; an invalid one is DISCARDED", D + "Kept.test_every_fragment_is_stored"),
    ("3.8", "until holds: the activity completes with the fragment's outputs", D + "Acceptance.test_3_the_goal_is_reached"),
    ("3.8", "another iteration, then the fallback", D + "Acceptance.test_3_another_fragment_then_the_fallback"),
    ("3.8", "without a fallback: onError", D + "Acceptance.test_3_no_fragment"),
    ("3.9", "in a condition: false, and logged", R + "Errors.test_in_a_condition"),
    ("3.9", "in an activity: onError with EXPR_ERROR", R + "Errors.test_in_an_activity"),
    ("3.9", "outside an activity: the process fails", R + "Errors.test_outside_an_activity"),
    ("3.9", "a wrong value from a service", R + "Errors.test_a_wrong_value_from_a_service"),
]

T = "type: STUDY, performers: [TRAINER]"


def course(processes, people=None, **start):
    eng = Engine(load_model(HEAD + processes))
    eng.start("main", people or {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}, **start)
    return eng


class Processes(unittest.TestCase):
    ONE = """
  - process: main
    roles: { LEARNER: 1..2 }
    inputs: [ { name: level, type: Int }, { name: pace, type: EModality, default: ONLINE_ASYNC } ]
    outputs: [ { name: best, type: Int, default: 7 } ]
    sequence: [ { activity: a, type: STUDY, performers: [LEARNER] } ]
"""

    def test_inputs_and_role_cardinalities(self):
        """§3.1"""
        eng = course(self.ONE, inputs={"level": 2})
        self.assertEqual((eng.root.inputs, eng.root.outputs), ({"level": 2, "pace": "ONLINE_ASYNC"}, {"best": 7}))
        for people, inputs in (({"LEARNER": ["L1"]}, {}), ({"LEARNER": []}, {"level": 1}), ({"LEARNER": ["1", "2", "3"]}, {"level": 1}),
                               ({"LEARNER": ["L1"]}, {"level": "x"}), ({"LEARNER": ["L1"]}, {"level": 1, "pace": "SOMETIMES"})):
            with self.subTest(people=people, inputs=inputs), self.assertRaises(Refused):
                course(self.ONE, people, inputs=inputs)

    def test_provided_attributes(self):
        """§3.1, §1.10"""
        text = HEAD.replace("provided: true, default: false }", "provided: true, default: false }\n    - { name: dept, type: String | null, provided: true }"
                            "\n    - { name: hired, type: Int, provided: true }").replace(
            "    - { name: x,      type: Int, default: 0 }", "    - { name: x,      type: Int, default: 0 }\n    - { name: site, type: String, provided: true }")
        model = load_model(text + f"  - process: main\n    sequence: [ {{ activity: a, {T} }} ]")
        eng = Engine(model)
        for members, data in (({}, {"site": "s"}), ({"T": {"hired": 1}}, {}), ({"T": {"hired": 1, "n": 3}}, {"site": "s"})):
            with self.subTest(members=members), self.assertRaises(Refused):
                eng.start("main", {"TRAINER": ["T"]}, members=members, course=data)
        self.assertEqual(eng.history, [])
        eng.start("main", {"TRAINER": ["T"]}, members={"T": {"hired": 1, "vip": True}}, course={"site": "s"})
        eng.add_person("N", ["LEARNER"], {"hired": 2})
        self.assertEqual([(e.target, e.details["path"], e.details["new"], e.actor) for e in actions(eng, "STATE_UPDATED")], [
            ("main#1", "course.site", "s", None),
            ("T", "member.vip", True, None), ("T", "member.dept", None, None), ("T", "member.hired", 1, None),
            ("N", "member.vip", False, None), ("N", "member.dept", None, None), ("N", "member.hired", 2, None)])

    def test_called_process(self):
        """§3.1"""
        eng = course("""
  - process: main
    sequence:
      - forEach: people(LEARNER)
        activity: c
        calls: sub
        with: { given: member.n + 1 }
        performers: { LEARNER: member }
        effects: [ member.n = $output.out ]
  - process: sub
    inputs: [ { name: given, type: Int }, { name: other, type: Int, default: 5 } ]
    outputs: [ { name: out, type: Int, default: 0 } ]
    sequence:
      - { update: u, effects: [ process.out = process.given * 10 + process.other + size(people(LEARNER)) + size(people(TRAINER)) ] }
""")
        self.assertEqual([h.attributes["n"] for h in eng.humans.values()], [0, 16, 16])
        self.assertEqual(eng.status, "COMPLETED")

    def test_failure_propagates(self):
        """§3.1"""
        text = """
  - process: main
    sequence: [ { activity: c, calls: sub, performers: [TRAINER]%s } ]
  - process: sub
    sequence: [ { activity: a, type: STUDY, performers: [LEARNER] } ]
"""
        self.assertEqual(course(text % "").status, "FAILED")
        eng = course(text % ", onError: { do: { activity: b, type: STUDY, performers: [TRAINER] } }")
        self.assertEqual((open_(eng), [e.details["code"] for e in actions(eng, "ACTIVITY_FAILED")]), (["b"], ["NO_PERFORMERS", "PROCESS_FAILED"]))


class Blocks(unittest.TestCase):
    def test_sequence(self):
        """§3.2.1, and update steps of §3.4.1"""
        eng = engine(f"""
- {{ update: one, effects: [ course.x = 1 ] }}
- {{ name: none, if: false, then: [ {{ activity: never, {T} }} ], else: [] }}
- {{ update: two, effects: [ course.x = course.x + 1 ] }}
- {{ activity: a, {T} }}
- {{ update: three, effects: [ course.x = 9 ] }}
""")
        self.assertEqual((eng.course.attributes["x"], open_(eng)), (2, ["a"]))
        finish(eng, "a")
        self.assertEqual((eng.course.attributes["x"], eng.status), (9, "COMPLETED"))

    def test_choice_timeout(self):
        """§3.2.4"""
        eng = engine(f"- {{ choice: {{ go: [ {{ activity: a, {T} }} ], stop: [] }}, by: people(TRAINER), timeout: 1h, default: go }}")
        eng.advance("59min")
        self.assertEqual(open_(eng), [])
        eng.advance("1min")
        self.assertEqual((open_(eng), actions(eng, "CHOICE_MADE")[0].actor, actions(eng, "CHOICE_MADE")[0].details["branch"]), (["a"], None, "go"))

    def test_choice_withdrawn_and_offered_again(self):
        """§3.2.4"""
        eng = engine(f"""
- name: both
  parallel:
    one: [ {{ name: pick, choice: {{ a: [], b: [] }}, by: people(TRAINER) }} ]
    two: [ {{ activity: w, {T}, timeout: 1h, onTimeout: {{ jumpTo: both }} }} ]
""")
        first = eng.open_choices("T")[0]
        eng.advance("1h")
        second = eng.open_choices("T")[0]
        self.assertEqual((first.state, second.state, first.id == second.id), ("WITHDRAWN", "OPEN", False))
        with self.assertRaises(Refused) as e:
            eng.choose(first.id, "a", "T")
        self.assertEqual(e.exception.code, "CLOSED")

    def test_repeat_counters_and_restart(self):
        """§3.2.5"""
        eng = engine(f"""
- name: loop
  repeat:
    - {{ activity: a, {T}, timeout: 1h, onTimeout: {{ jumpTo: a }} }}
  until: false
  maxIterations: 2
- {{ activity: z, {T}, timeout: 1h, onTimeout: {{ jumpTo: loop }} }}
""")
        for _ in range(2):                                                    # the one attempt is there again in each iteration
            eng.advance("1h")
            self.assertEqual(eng.open_instances()[0].attempt, 2)
            finish(eng, "a")
        self.assertEqual(open_(eng), ["z"])
        eng.advance("1h")
        self.assertEqual((open_(eng), [e.details["iteration"] for e in actions(eng, "ITERATION_STARTED")]), (["a"], [1, 2, 1]))

    def test_wait_until_a_time_past(self):
        """§3.2.6"""
        eng = engine(f"- {{ wait: w, at: now() - 1h }}\n- {{ activity: a, {T} }}")
        eng.advance("0s")
        self.assertEqual(open_(eng), ["a"])


class Runs(unittest.TestCase):
    GROUPS = """
- activity: form
  type: GROUP_FORMATION
  performers: [TRAINER]
  outputs: [ { name: made, type: Set<Group> } ]
  effects: [ course.groups = $output.made ]
"""

    def test_nested_runs_bind_both(self):
        """§3.3"""
        eng = engine(self.GROUPS + f"""
- forEach: course.groups
  sequence:
    - forEach: group.members
      sequence:
        - {{ activity: a, {T}, effects: [ member.n = size(group.members), group.mark = group.mark + 1 ] }}
""")
        finish(eng, "form", made=[{"label": "g1", "members": ["L1", "L2"]}, {"label": "g2", "members": ["L3"]}])
        self.assertEqual(open_(eng), ["a:L1", "a:L2", "a:L3"])
        for who in ("L1", "L2", "L3"):
            finish(eng, "a", who)
        self.assertEqual([eng.humans[p].attributes["n"] for p in ("L1", "L2", "L3")], [2, 2, 1])
        self.assertEqual([g.attributes["mark"] for g in eng.groups.values()], [2, 1])

    def test_a_run_completes_however_its_activities_ended(self):
        """§3.3"""
        eng = engine(f"""
- forEach: people(LEARNER)
  completion: {{ atLeast: 3 }}
  sequence:
    - {{ activity: a, {SOLO}, requires: [ member.vip ], onUnmet: {{ exhausted: SKIP }}, timeout: 1h }}
""", 3, {"L1": {"vip": True}, "L2": {"vip": True}})
        finish(eng, "a", "L1")
        eng.advance("1h")
        self.assertEqual((eng.status, [e.details["state"] for e in actions(eng, "RUN_ENDED")]), ("COMPLETED", ["COMPLETED"] * 3))

    def test_a_remediation_keeps_the_turn(self):
        """§3.3"""
        eng = engine(f"""
- forEach: people(LEARNER)
  concurrency: SEQUENTIAL
  activity: a
  type: STUDY
  performers: {{ LEARNER: member }}
  requires: [ member.vip ]
  onUnmet: {{ do: {{ activity: help, {SOLO} }} }}
""", 2)
        self.assertEqual(open_(eng), ["help:L1"])
        finish(eng, "help")
        self.assertEqual(open_(eng), ["help:L2"])
        self.assertEqual([e.target for e in eng.history if e.action in ("RUN_STARTED", "RUN_ENDED")],
                         ["_forEach_1[L1]", "_forEach_1[L1]", "_forEach_1[L2]"])

    def test_waiting_runs_are_skipped(self):
        """§3.3"""
        for completion, ended in (("atLeast: 1", ["COMPLETED", "SKIPPED", "SKIPPED"]), ("timeout: 1h", ["COMPLETED", "COMPLETED", "SKIPPED"])):
            with self.subTest(completion):
                eng = engine(f"- {{ forEach: people(LEARNER), concurrency: SEQUENTIAL, completion: {{ {completion} }}, activity: a, {SOLO} }}")
                finish(eng, "a", "L1")
                if eng.status == "RUNNING":
                    eng.advance("1h")
                self.assertEqual((eng.status, sorted(e.details["state"] for e in actions(eng, "RUN_ENDED"))), ("COMPLETED", sorted(ended)))

    def test_limits_are_expressions(self):
        """§3.3; metamodel §5.4"""
        for completion in ("atLeast: size(people(LEARNER)) - 1", "fraction: 1 / 2 + course.x"):
            with self.subTest(completion):
                eng = engine(f"- {{ forEach: people(LEARNER), completion: {{ {completion} }}, activity: a, {SOLO} }}")
                finish(eng, "a", "L1")
                self.assertEqual(eng.status, "RUNNING")
                finish(eng, "a", "L2")
                self.assertEqual(eng.status, "COMPLETED")


class Activities(unittest.TestCase):
    def test_unmet_prerequisites(self):
        """§3.4.1"""
        eng = engine(f"""
- activity: a
  type: STUDY
  performers: [TRAINER]
  requires: [ course.x > 0, course.x == 0, {{ if: course.x > 1, goal: G1 }} ]
  onUnmet: {{ do: {{ activity: b, {T}, outputs: [ {{ name: c, type: Int }} ], effects: [ course.x = size($unmet) * 10 + size(goals($unmet)) ] }} }}
""")
        self.assertEqual(actions(eng, "PREREQUISITE_UNMET")[0].details["unmet"], [0, "G1"])
        finish(eng, "b", c=1)
        self.assertEqual((eng.course.attributes["x"], eng.instance("a#1").state, eng.status), (21, "SKIPPED", "COMPLETED"))

    def test_two_roles(self):
        """§3.4.1"""
        eng = engine("- { activity: a, type: STUDY, performers: { TRAINER: people(LEARNER), LEARNER: people(LEARNER) } }", 1)
        self.assertEqual((eng.status, actions(eng, "ACTIVITY_FAILED")[0].details["code"]), ("FAILED", "ROLE_CONFLICT"))

    def test_handing_in_again_replaces(self):
        """§3.4.1"""
        eng = engine(f"- {{ activity: a, {T}, outputs: [ {{ name: v, type: Int }} ], effects: [ course.x = $output.v ] }}")
        for v in (1, 2):
            eng.hand_in("a#1", "v", v, "T")
        eng.done("a#1", "T")
        self.assertEqual(eng.course.attributes["x"], 2)

    def test_ensure(self):
        """§3.4.1"""
        body = f"""
- activity: a
  type: STUDY
  performers: [TRAINER]
  outputs: [ {{ name: v, type: Int, ensure: $output.v > 3 }}, {{ name: c, type: Card }} ]
  effects: [ course.x = $output.v, course.board += $output.c ]
  onError: {{ jumpTo: a }}
"""
        eng = engine(body)
        finish(eng, "a", v=1, c={"ok": True})
        self.assertEqual((actions(eng, "ACTIVITY_FAILED")[0].details["code"], eng.course.attributes["x"], len(eng.artifacts), open_(eng)),
                         ("ENSURE_FAILED", 0, 0, ["a"]))
        finish(eng, "a", v=4, c={"ok": True})
        self.assertEqual((eng.course.attributes["x"], len(eng.artifacts), eng.status), (4, 1, "COMPLETED"))

    def test_missing_optional_outputs(self):
        """§3.4.1"""
        eng = engine(f"- {{ activity: a, {T}, outputs: [ {{ name: v, type: Int | null }}, {{ name: s, type: Set<Card> | null }} ],"
                     " effects: [ course.x = size($output.s), 'course.trace = [\"kept\"]', course.board += $output.s ] }")
        finish(eng, "a")
        self.assertEqual((eng.instance("a#1").outputs["v"], len(eng.instance("a#1").outputs["s"]), eng.course.attributes["x"]), (None, 0, 0))

    def test_agents_are_recorded(self):
        """§3.4.2"""
        eng = engine("""
- { activity: alone, type: STUDY, agents: [bot], outputs: [ { name: c, type: Card } ], effects: [ course.x = 1 ], onError: { exhausted: SKIP } }
- { activity: helped, type: STUDY, performers: [TRAINER], agents: [bot], outputs: [ { name: d, type: Card } ], effects: [ course.x = 2 ] }
""")
        finish(eng, "alone", c={"ok": True})
        finish(eng, "helped", d={"ok": True})
        self.assertEqual([e.actor for e in actions(eng, "STATE_UPDATED") if e.details["path"] == "course.x"], ["bot", None])
        self.assertEqual([(a.agents, [h.id for h in a.authors]) for a in eng.artifacts.values()], [(["bot"], []), (["bot"], ["T"])])

    def test_authors(self):
        """§3.4.3"""
        eng = engine("- { activity: a, type: STUDY, performers: [LEARNER], outputs: [ { name: cs, type: Set<Card> } ] }", 2)
        finish(eng, "a", cs=[{"ok": True}, {"ok": False}])
        self.assertEqual([(a.id, sorted(h.id for h in a.authors), a.activity) for a in eng.artifacts.values()],
                         [("Card#1", ["L1", "L2"], "a"), ("Card#2", ["L1", "L2"], "a")])
        text = HEAD.replace("{ name: receipt, type: Int }", "{ name: drawn, type: Card }")
        eng = Engine(load_model(text + "  - process: main\n    sequence: [ { activity: s, invokes: lms, with: { sent: 1 }, effects: [ course.board += $output.drawn ] } ]"))
        eng.start("main", {"LEARNER": ["L1"]})
        eng.service_succeeded("s#1", {"drawn": {"ok": True}})
        self.assertEqual([list(a.authors) for a in eng.artifacts.values()], [[]])


class Timeouts(unittest.TestCase):
    def test_ensure_and_artifacts(self):
        """§3.5"""
        eng = engine(f"""
- activity: a
  type: STUDY
  performers: [TRAINER]
  timeout: 1h
  outputs: [ {{ name: v, type: Int, ensure: $output.v > 3 }}, {{ name: c, type: Card }}, {{ name: d, type: Card }} ]
  effects: [ course.board += $output.c, course.board += $output.d ]
""")
        eng.hand_in("a#1", "c", {"ok": True}, "T")
        eng.advance("1h")
        self.assertEqual((list(eng.artifacts), eng.status, actions(eng, "ACTIVITY_TIMED_OUT")[0].details["missing"]),
                         (["Card#1"], "COMPLETED", ["d", "v"]))

    def test_a_limit_beyond_the_calendar_never_comes(self):
        eng = engine(f"- {{ activity: a, {T}, timeout: 99999999w }}\n- {{ wait: w, after: 99999999w }}")
        self.assertIsNone(eng.next_timer())
        finish(eng, "a")
        self.assertEqual((eng.status, eng.next_timer()), ("RUNNING", None))

    def test_simultaneous_deadlines(self):
        """§3.5; the edge case of the specification: in the order in which they were set"""
        eng = engine(f"- {{ forEach: people(LEARNER), activity: a, {SOLO}, timeout: 1h }}")
        eng.advance("1h")
        self.assertEqual([e.target for e in actions(eng, "ACTIVITY_TIMED_OUT")], ["a#1", "a#2", "a#3"])
        self.assertEqual(eng.status, "COMPLETED")


class Handlers(unittest.TestCase):
    def test_do_without_jump(self):
        """§3.6.1"""
        eng = engine(f"""
- forEach: people(LEARNER)
  sequence:
    - {{ activity: a, {SOLO}, timeout: 1h, onTimeout: {{ do: {{ activity: talk, {SOLO}, effects: [ member.n = 7 ] }} }} }}
    - {{ activity: z, {SOLO} }}
""", 2)
        finish(eng, "a", "L2")
        eng.advance("1h")
        self.assertEqual(open_(eng), ["talk:L1", "z:L2"])
        finish(eng, "talk")
        self.assertEqual((open_(eng), eng.humans["L1"].attributes["n"]), (["z:L1", "z:L2"], 7))

    def test_skip_keeps_what_the_ending_keeps(self):
        """§3.6.2"""
        eng = engine(f"""
- activity: late
  type: STUDY
  performers: [TRAINER]
  timeout: 1h
  outputs: [ {{ name: v, type: Int }} ]
  effects: [ course.x = $output.v ]
  onTimeout: {{ jumpTo: late, maxAttempts: 1, exhausted: SKIP }}
- activity: wrong
  type: STUDY
  performers: [TRAINER]
  outputs: [ {{ name: w, type: Int, ensure: false }} ]
  effects: [ course.x = $output.w ]
  onError: {{ jumpTo: wrong, maxAttempts: 1, exhausted: SKIP }}
""")
        for n in (1, 2):
            eng.hand_in(f"late#{n}", "v", n, "T")
            eng.advance("1h")
        finish(eng, "wrong", w=8)
        finish(eng, "wrong", w=9)
        self.assertEqual((eng.course.attributes["x"], eng.status), (2, "COMPLETED"))
        self.assertEqual([(e.details["handler"], e.details["exhausted"]) for e in actions(eng, "HANDLER_EXHAUSTED")],
                         [("onTimeout", "SKIP"), ("onError", "SKIP")])

    def test_jump_to_a_parallel_block(self):
        """§3.6.4"""
        eng = engine(f"""
- name: both
  parallel:
    one: [ {{ activity: a, {T}, timeout: 1h, onTimeout: {{ jumpTo: both }} }} ]
    two: [ {{ activity: b, {T} }}, {{ activity: c, {T} }} ]
""")
        finish(eng, "b")
        eng.advance("1h")
        self.assertEqual((open_(eng), eng.instance("c#1").state), (["a", "b"], "CANCELLED"))

    def test_jump_into_an_if_branch(self):
        """§3.6.4"""
        eng = engine(f"""
- {{ if: course.x > 0, then: [ {{ activity: a, {T} }}, {{ activity: b, {T} }} ] }}
- {{ activity: z, {T}, timeout: 1h, onTimeout: {{ jumpTo: b }} }}
""")
        eng.advance("1h")
        self.assertEqual((open_(eng), len(actions(eng, "IF_DECIDED"))), (["b"], 1))
        finish(eng, "b")
        self.assertEqual(open_(eng), ["z"])

    def test_jump_to_a_for_each_block(self):
        """§3.6.4"""
        eng = engine(f"""
- name: each
  forEach: people(LEARNER)
  sequence: [ {{ activity: a, {SOLO}, effects: [ member.n = member.n + 1 ] }} ]
- {{ activity: z, {T}, timeout: 1h, onTimeout: {{ jumpTo: each }} }}
""", 1)
        finish(eng, "a")
        eng.add_person("L9", ["LEARNER"])
        eng.advance("1h")
        self.assertEqual(open_(eng), ["a:L1", "a:L9"])
        self.assertEqual(eng.open_instances()[0].attempt, 1)                  # a new run counts anew
        finish(eng, "a", "L1")
        self.assertEqual(eng.humans["L1"].attributes["n"], 2)


class Effects(unittest.TestCase):
    def test_add(self):
        """§3.7"""
        eng = engine("- { update: u, effects: [ 'course.trace += \"a\"', 'course.trace += [\"a\", \"b\"]', 'course.trace += null' ] }")
        self.assertEqual(list(eng.course.attributes["trace"]), ["a", "b"])
        self.assertEqual([(e.details["operator"], e.details["added"]) for e in actions(eng, "STATE_UPDATED") if e.target == "u"],
                         [("ADD", ["a"]), ("ADD", ["b"]), ("ADD", [])])

    def test_whole_mastery_map(self):
        """§3.7; expressions §4, §7"""
        text = HEAD.replace("    - { name: n, ", "    - { name: mate, type: Human | null }\n    - { name: n, ") + f"""
  - process: main
    sequence:
      - forEach: people(LEARNER)
        sequence:
          - {{ activity: meet, {SOLO}, outputs: [ {{ name: found, type: Human }} ], effects: [ member.mate = $output.found ] }}
          - {{ update: copy, effects: [ member.mastery = member.mate.mastery ] }}
"""
        eng = Engine(load_model(text))
        eng.start("main", {"LEARNER": ["L1", "L2"]})
        eng.humans["L1"].mastery, eng.humans["L2"].mastery = {"c1": 0.5, "c2": 0.2}, {"c1": 0.5, "c2": 0.9}
        finish(eng, "meet", "L1", found="L2")
        self.assertEqual(eng.humans["L1"].mastery, {"c1": 0.5, "c2": 0.9})
        eng.humans["L2"].mastery["c1"] = 0.1                                  # it is a copy
        self.assertEqual(eng.humans["L1"].mastery["c1"], 0.5)
        self.assertEqual([(e.details["competence"], e.details["value"]) for e in actions(eng, "EVIDENCE_RECORDED")], [("c2", 0.9)])
        change = actions(eng, "STATE_UPDATED")[-1].details
        self.assertEqual((change["path"], change["old"], change["new"]), ("member.mastery", {"c1": 0.5, "c2": 0.2}, {"c1": 0.5, "c2": 0.9}))


class Errors(unittest.TestCase):
    def test_in_a_condition(self):
        """§3.9"""
        eng = engine(f"- {{ if: 1 / course.x > 0, then: [ {{ activity: a, {T} }} ], else: [ {{ activity: b, {T} }} ] }}")
        self.assertEqual((open_(eng), len(actions(eng, "EXPRESSION_ERROR"))), (["b"], 1))

    def test_in_an_activity(self):
        """§3.9"""
        card = "performers: { LEARNER: member }, outputs: [ { name: c, type: Card%s } ]"
        for part in ("performers: { LEARNER: member.card.authors }", card % ", authors: member.card.authors", card % ", given: { ok: 1 / 0 > 1 }",
                     card % "" + ", effects: [ member.score = 1 / 0 ]", card % "" + ", effects: [ 'member.mastery[@c1] = 2' ]"):
            with self.subTest(part):
                eng = engine(f"- {{ forEach: people(LEARNER), activity: a, type: STUDY, {part}, onError: {{ exhausted: SKIP }} }}", 1)
                if eng.status == "RUNNING":
                    finish(eng, "a", **({"c": {"ok": True}} if "name: c" in part else {}))
                self.assertEqual((eng.status, actions(eng, "ACTIVITY_FAILED")[0].details["code"]), ("COMPLETED", "EXPR_ERROR"))
                self.assertEqual(eng.artifacts, {})

    def test_outside_an_activity(self):
        """§3.9"""
        for body in ("{ forEach: people(LEARNER), concurrency: SEQUENTIAL, orderBy: 1 / 0, update: u, effects: [ course.x = 1 ] }",
                     "{ update: u, effects: [ course.x = round(1 / 0) ] }", "{ wait: w, at: now() + 1h / 0 }",
                     "{ forEach: people(LEARNER), sequence: [ { choice: { a: [], b: [] }, by: member.card.authors } ] }"):
            with self.subTest(body):
                eng = engine("- " + body)
                self.assertEqual((eng.status, eng.root.error[0]), ("FAILED", "EXPR_ERROR"))

    def test_a_wrong_value_from_a_service(self):
        """§3.9"""
        eng = engine("- { activity: a, invokes: lms, with: { sent: 1 }, onError: { exhausted: SKIP } }")
        eng.service_succeeded("a#1", {"receipt": "many"})
        self.assertEqual((eng.status, actions(eng, "ACTIVITY_FAILED")[0].details["code"]), ("COMPLETED", "EXPR_ERROR"))


class Log(unittest.TestCase):
    """The entries of §1.10: what is logged, about what, in which order."""

    def entries(self, eng, *leave_out):
        return [(e.action, e.target) for e in eng.history if not e.action.startswith("WORK_") and e.action not in leave_out
                and e.details.get("path") != "member.vip"]

    def test_an_activity(self):
        eng = engine(f"- {{ activity: a, {T}, outputs: [ {{ name: c, type: Card }}, {{ name: g, type: Group }} ],"
                     " effects: [ course.board += $output.c, course.groups += $output.g ] }", 1)
        finish(eng, "a", c={"ok": True}, g={"members": ["L1"]})
        self.assertEqual(self.entries(eng), [
            ("PROCESS_STARTED", "main#1"), ("ACTIVITY_STARTED", "a#1"), ("ARTIFACT_PRODUCED", "Card#1"), ("GROUP_FORMED", "group#1"),
            ("STATE_UPDATED", "a#1"), ("STATE_UPDATED", "a#1"), ("ACTIVITY_COMPLETED", "a#1"), ("PROCESS_ENDED", "main#1")])
        self.assertEqual(actions(eng, "PROCESS_ENDED")[0].details["state"], "COMPLETED")

    def test_a_handler(self):
        eng = engine(f"""
- name: both
  parallel:
    one:
      - activity: a
        type: STUDY
        performers: [TRAINER]
        requires: [ course.x > 0 ]
        onUnmet: {{ do: {{ activity: help, {T}, effects: [ course.x = 1 ] }}, jumpTo: both }}
    two: [ {{ activity: b, {T} }} ]
""")
        finish(eng, "help")
        self.assertEqual(self.entries(eng, "PROCESS_STARTED"), [
            ("PREREQUISITE_UNMET", "a#1"), ("REMEDIATION_STARTED", "a#1"), ("ACTIVITY_STARTED", "help#1"), ("ACTIVITY_STARTED", "b#1"),
            ("STATE_UPDATED", "help#1"), ("ACTIVITY_COMPLETED", "help#1"), ("JUMP", "a#1"), ("ACTIVITY_CANCELLED", "b#1"),
            ("ACTIVITY_STARTED", "a#2"), ("ACTIVITY_STARTED", "b#2")])
        self.assertEqual(actions(eng, "JUMP")[0].details["to"], "both")

    def test_a_service_and_a_fragment(self):
        eng = engine("""
- { activity: s, invokes: lms, with: { sent: 3 } }
- { activity: f, goals: [G1], adaptive: { until: true } }
""")
        self.assertEqual(actions(eng, "SERVICE_CALLED")[0].details, {"service": "lms", "input": {"sent": 3}})
        eng.service_succeeded("s#1", {"receipt": 1})
        eng.provide_fragment("f#1", {"process": "made", "sequence": [{"wait": "pause", "after": "1h"}]})
        bound = actions(eng, "FRAGMENT_BOUND")[0]
        self.assertEqual((bound.target, bound.details), ("f#1", {"fragment": "made", "iteration": 1}))


class Values(unittest.TestCase):
    """What may enter the engine (metamodel §11)."""

    def test_enumerations_and_elements(self):
        eng = engine(f"- {{ activity: a, {T}, outputs: [ {{ name: m, type: EModality }}, {{ name: g, type: Goal }}, {{ name: r, type: Role }} ] }}")
        for name, good, wrong in (("m", "IN_PERSON", ("SOMETIMES", 3, "LECTURE")), ("g", "@G1", ("G1", "@c1", "@nope", 1)), ("r", "LEARNER", ("BOSS", None))):
            eng.hand_in("a#1", name, good, "T")
            for value in wrong:
                with self.subTest(name, value=value), self.assertRaises(Refused):
                    eng.hand_in("a#1", name, value, "T")
        self.assertEqual(eng.instance("a#1").outputs["g"], ElementRef("G1"))

    def test_a_failing_course_does_not_touch_another(self):
        """Edge case of the specification."""
        model = load_model(HEAD + f"  - process: main\n    sequence: [ {{ activity: a, {T}, outputs: [ {{ name: v, type: Int, ensure: false }} ] }} ]")
        a, b = Engine(model), Engine(model)
        for eng in (a, b):
            eng.start("main", {"TRAINER": ["T"]})
        finish(a, "a", v=1)
        self.assertEqual((a.status, b.status, open_(b)), ("FAILED", "RUNNING", ["a"]))
        self.assertEqual(a.now - b.now, timedelta(0))


if __name__ == "__main__":
    unittest.main()
