# LPMN draft 4 — evaluation on the six Rennes scenarios

The six draft-3 scenario models ([v3/examples](../v3/examples/)) were migrated to draft 4 ([v4/examples](examples/)). Each was checked against the original scenario ([rennes-demo-scenarios](../../../rennes-demo-scenarios/)) and against the structural rules of the [spec](learning-process-language-spec-v4.md) §5. This document lists what draft 4 does well, where it falls short, and what the spec leaves unclear. In the YAML files, the places where the language falls short are marked `# GAP:`.

**Status:** Dec 2026. **Update (draft 4.5):** every open decision of spec §6 is closed (Appendix B, step 10). SCN04's deadline GAP is closed (a `deadline` now stops instances as a timeout does), so SCN04 has no GAP comments left; SCN05 links revisions with `previous`; SCN01, SCN02, SCN04 and SCN06 read `learner.groups`. **Update (draft 4.4):** `exclusive` blocks (a branch picked by a person at runtime, spec Appendix B, step 9) were added independently of this evaluation. None of the six scenarios needs one: their branches depend on the state (SCN02, SCN03, SCN04, SCN05, SCN06) or on an activity whose choosing is work with an output (SCN03 `decision-point`), so no model changes. **Update (draft 4.3):** A1–A7 and H2 are applied (spec Appendix B, step 8); SCN01, SCN02 and SCN06 use `exhausted: PROCEED`, and H3 and H4 are settled by A3 and A7. **Update (draft 4.1):** H1 is applied as `forEach` blocks (spec Appendix B, step 6), and SCN03, SCN04, SCN05 and SCN06 now use them (§3, H1). All six models load with a standard YAML parser and pass [tools/check_v4.py](tools/check_v4.py), a script that checks the block structure, handler jumps, effect targets, roles and `calls` (0 errors, 0 warnings). It does not type-check expressions.

---

## 1. Summary

| Scenario | Blocks | Handler `then`s dropped | Other draft-4 changes | GAP comments |
| --- | --- | --- | --- | --- |
| SCN01 prompting with business data | 1 `parallel` | 1 | the `hand-in-card` step is gone: learners tick their moves card while the adviser and the peer owner demonstrate; 4.3: `exhausted: PROCEED` | 2 |
| SCN02 checking AI-drafted replies | 1 `parallel`, 1 `decision` | 2 | the team-leader prerequisite becomes an `ensure` on group formation; the data-protection check runs alongside the group review; 4.3: `exhausted: PROCEED` | 3 |
| SCN03 AI suggestions vs classroom evidence | 1 `decision`; 4.1: 1 `forEach` + `decision` | 2 | the backup suggestion card moves out of an `onTimeout.do` into a decision; 4.1: "plan with the tutor if no plan" is a branch, not a remediation | 2 |
| SCN04 choosing a feedback tool | 4.1: 1 `forEach` + `decision` | 1 | 4.1: a lecturer with no card writes it, then walks; 4.3: `onTimeout: {}` no longer a GAP | 1 |
| SCN05 sharing AI-assisted materials | 4.1: 1 `forEach` + `decision` | 3 | the "pick from the library" fallback is gone (a prerequisite used only as a switch); 4.1: revising only when the team asked for it | 2 |
| SCN06 mentors and teachers | 4.1: 1 `forEach` + `decision` | 2 | 4.1: per pair, test alone or with the coordinator, then sort; 4.3: `exhausted: PROCEED` | 1 |

**Overall:** the migration was nearly mechanical (`nodes` → `sequence`, drop the `then`s that named the next node), and it lost nothing. Blocks made three scenarios more faithful. In the other three they changed nothing: the scenarios run in steps one after the other, and `forEach` already covers "everyone at once". The main finding is that **the scenarios branch per learner, per group or per pair far more often than per session**, and a `decision` block has no `learner` or `group`. In draft 4.0, five of six models still used a prerequisite plus a handler where they meant "if". Draft 4.1 adds `forEach` blocks for this (H1), and four models now use them.

---

## 2. Strengths

**S1. Migration cost is low.** All six models passed the checker after the rename and the removal of 11 handler `then`s that only named the next node (some together with the handler they belonged to). No jump had to be redesigned. The six real jumps kept from draft 3 (all retries of the activity itself) satisfy the draft-4 jump rules unchanged.

**S2. An optional `then` says what the authors meant.** Nine of the dropped `then`s were on `forEach` activities (SCN01 `annotate-transcript`, SCN02 `review-cases` ×2, SCN04 `compare-options`, SCN05 ×3, SCN06 `test-ai-answers` ×2). In draft 3, `then: <next node>` read as if one team's timeout moved the whole workshop forward. Draft 4's rule (a `forEach` handler retries its own instance or leaves `then` out) made the per-instance meaning explicit in four migrations. Handlers no longer depend on the id of whatever node comes next, so reordering cannot break them.

**S3. `parallel` expresses "different people, at the same time" directly (2 scenarios).**

| Scenario | Branches | Draft-3 workaround it replaces |
| --- | --- | --- |
| SCN01 | adviser demo → peer-owner showcase ‖ each learner ticks moves on a card | a separate `hand-in-card` step after the showcase (and its GAP) |
| SCN02 | groups review cases → verdict check → score ‖ the data-protection colleague checks the prompts | a plenary check after the verdicts, gated by a prerequisite that switched to a facilitator copy |

The SCN02 change has a side benefit: the raw prompts, which contain personal data, are no longer shown to the whole plenary.

**S4. `decision` makes session-level conditions visible (2 scenarios).**

- SCN02: if a data-protection lead is present they do the check, otherwise the facilitator does. This was a prerequisite plus a copy of the activity.
- SCN03 `live-segment`: the backup suggestion card runs only `if: "process.decision == null"`. In draft 3 it was the `do` of `onTimeout`, so it ran on every timeout, even when a decision had already been handed in. The block fixed a real behavioural bug.

Both decisions read `context` or `process.*`. Inside a process called per trainee, `process.*` is the natural thing for a decision to test.

**S5. Fewer misuses of remediation.** Prerequisites that only switched between two activities (SCN02 team leader, SCN02 data-protection check, SCN05 library fallback) were removed or replaced by an `ensure` or a decision. In draft 3, a `prerequisites` + `onPrerequisiteFailed` + "jump to next" combination was the only conditional construct that was not a gateway with flows.

**S6. Structure is easy to check.** A 200-line script checks the whole control flow (block shape, jump targets, entry into parallel branches, `forEach` handler targets) with no graph analysis. The agents migrating the models fixed every checker message at once.

**S7. No loop was needed.** No scenario has a "repeat until" cycle outside handler retries. SCN04 notes one possible extension (revise and defend again until the choice is kept). Open decision 18 can stay open.

---

## 3. Gaps

Ordered by how many scenarios hit them. New gaps are numbered H*n*; gaps from the [draft-3 evaluation](../v3/draft3-evaluation.md) keep their G-numbers.

**H1. Branching per learner, group or pair (5 scenarios).** **Applied in draft 4.1** as `forEach` blocks (below).

- *Needed:*
  - SCN03: plan with the tutor, only for a trainee with no plan.
  - SCN04: a lecturer without a card writes it first, then walks.
  - SCN05: revise only when the team asked for revisions.
  - SCN06: a pair without both a mentor and a teacher tests with the coordinator.
  - SCN02: group-level conditions, avoided here with `ensure`.
- *Why draft 4 cannot:* a `decision` is not inside an instance, so it has no `learner` or `group` (§3.6). The spec's alternative, a process called per learner with the decision inside, needs a separate process, and process inputs to pass what the condition reads.
- *Workarounds:* a prerequisite whose handler runs the variant and continues without `then` (SCN03, SCN04, SCN06), or one activity for everyone where some hand in nothing (SCN05). Both hide a plain "if".
- *Proposal:* a **`forEach` block**, a sequence run once per element, with `learner` or `group` bound inside, and `concurrency` and `completion` as on activities:

  ```yaml
  - forEach: "people(LEARNER)"
    sequence:
      - decision:
          - if: "learner.toolCard == null"
            then: [ { activity: write-card, ... } ]
      - activity: gallery-walk
  ```

  This is an inline, unnamed `calls` with no new runtime concept: the CPN translation is §2.5's fork and join around a block net. A cheaper, partial alternative is a `when:` predicate on activities (an instance whose `when` is false is `SKIPPED`). It covers SCN05 and SCN06, but not SCN04's "first write, then walk".
- **Result (draft 4.1).** The spec (§3.6, §3.9, §5, A.6) and the execution semantics (§1.2, §2.4, §2.5, §2.7) define the block. The checker enforces its rules: no `forEach` over the same kind nested inside, handler jumps stay within one run, and a warning for a single-activity block. Four models use it:

  | Scenario | Block | Replaces |
  | --- | --- | --- |
  | SCN03 | per trainee, `SEQUENTIAL`: if no plan, plan with the tutor; then prepare the decision point | prerequisite + remediation + retry (the model's only real jump) |
  | SCN04 | per lecturer: if no card, write it; then the gallery walk | prerequisite + remediation + retry |
  | SCN05 | per teacher: if revisions were asked, revise; then justify | one activity for everyone, unchanged materials handed in |
  | SCN06 | per pair: test alone or with the coordinator; then sort | prerequisite whose failure handler ran the variant |

  Two further gains: in SCN04 and SCN06, a lecturer or pair moves on without waiting for the others, which is closer to the scenario. Two retry jumps of draft 4.0 are gone (SCN03, SCN04 `gallery-walk`), so the remaining `then`s in the models are genuine remediations (SCN01, SCN02, SCN06) or `ensure` retries (SCN02, SCN04). SCN02 needed no block: its group-level rule is an `ensure` at group formation. A filtered `forEach` on a single activity (SCN04 `assess-rationale`) is still the simpler idiom for "only some learners do this one step"

**H2. Running out of attempts fails the whole process (3 scenarios: SCN01, SCN02, SCN06).**

- *Needed:* a learner still below the threshold after the last recap, or teams still failing their `ensure`, should go on (with a flag), not stop the course.
- *Workaround:* none; the risk is accepted.
- *Proposal:* a handler key for what happens when `maxAttempts` is used up: `exhausted: FAIL` (default) or `CONTINUE` (the instance ends as if the handler had no `then`). Also state that `maxAttempts` counts per instance (see A2).
- **Applied (draft 4.3)**, with one change. SCN01 and SCN02 want the learner to *do* the step anyway after the last recap, not skip it, so the values are `FAIL` (default), `SKIP` (the instance ends as if the handler had no `do` or `then`), and `PROCEED` (only on `onPrerequisiteFailed`: the instance starts despite the failed prerequisite). SCN01 `write-own-prompt`, SCN02 `apply-checklist-alone` and SCN06 `workplace-month` use `PROCEED`. Attempts are counted per run (A2).

**H3. `onTimeout: {}` is how you say "stop at `duration.max` and go on" (4 scenarios: SCN03, SCN04, SCN05, SCN06).**

- *Needed:* a hard stop. Without `onTimeout`, the instance keeps running past `duration.max` (§3.9).
- *Workaround:* an empty handler, which works but is easy to misread as "no handler".
- *Proposal:* state in §3.3 (`duration`) and §5 that a handler may have neither `do` nor `then`, and that `onTimeout: {}` is the "stop and continue" form. Alternatively, make stopping the default whenever `duration.max` is set, and drop the "keeps running" case.
- **Applied (draft 4.3)** as the first proposal: §3.3, §3.9 and §5 name `onTimeout: {}` as the way to stop and go on.

**H4. One person in two parallel branches (2 scenarios: SCN01, SCN02).**

- *Needed:* in SCN02, the data-protection lead checks prompts while also being a member of a review group. In SCN01, learners tick a card in one branch while the same learners attend the demo in the other.
- *Workaround:* documentation only (SCN02); SCN01 assumes it is allowed.
- *Proposal:* extend §3.4 (A7 of the draft-3 evaluation) to say that a person may be a performer of activities in different parallel branches at once. SCN02 also needs "joins part-way", which is out of scope.
- **Applied (draft 4.3)** in §3.4: allowed across parallel branches and runs; the engine does not check it; joining part-way stays out of scope.

**H5. Synchronising or timing branches (SCN01).**

- *Needed:* the card branch should close when the showcase branch ends. A parallel block as a whole should have an expected duration.
- *Workaround:* the activity's expected duration covers both talks.
- *Proposal:* none for now. A time limit over a block is already possible by moving it into a called process (step 25 of draft 3). Cancelling one branch when another ends would be a new construct; wait for a second scenario.

**H6. `then` means two things (SCN03, notation).** In a handler, `then` names one node; in a decision branch it is a list of nodes. Both appear in the same process. The value's shape tells them apart, and §3.9 says so, but a reader can trip over it. *Proposal:* keep it (it follows the `if`/`then`/`else` reading), or rename the handler key to `resume`.

**Still open from draft 3**

| Gap | Scenarios | Status in draft 4 |
| --- | --- | --- |
| G4 picking one person, bounding parallelism | SCN01 (two coaches, two pairs at a time), SCN05 (one lender per teacher) | unchanged; a `parallel` block does not help, since nothing assigns pairs to coaches |
| G6 errors only people can see | SCN03 (live tool misbehaves) | unchanged; the new decision block makes the fallback explicit, but performers still cannot raise `onError` |
| G8 mixed artifact collections | SCN05 (technique library) | unchanged |
| G9 minor | SCN06 (apprentices are not people of the process), SCN02 (no task type for one person checking material for others) | unchanged |

**Minor, one scenario each**

- SCN02: `forEach` over artifacts (one review turn per case). *Workaround:* one protocol per group.
- SCN04: a card half-written at the `completion.deadline` is lost (open decision 17). *Workaround:* it is rewritten at the workshop.
- SCN03: can performers complete an instance normally without handing in a required output (ending the decision point early when the tool fails)? See A4.

---

## 4. Spec ambiguities to fix

**All applied in draft 4.3** (spec Appendix B, step 8), with the proposed wording. For A1 the spec takes the first option: an instance ended through a handler counts as completed, so `atLeast` and `fraction` count instances that are done, not instances with results.

| # | Issue | Raised by | Where | Proposed wording |
| --- | --- | --- | --- | --- |
| A1 | An instance ended by a handler with no `then` "counts as completed". Does it count towards `atLeast` and `fraction`? | SCN04, SCN05 | §3.4, §3.9 | "It counts as completed for `completion`, but produces no outputs." Or the opposite, if thresholds should mean "with a result" |
| A2 | Is `maxAttempts` per instance or per activity? Does one instance using up its attempts fail the other instances? Does a retry reset `$attempt`? | SCN01, SCN04, SCN06 | §3.9 | "per instance; `$attempt` counts the instance's runs; when one instance's attempts are used up, the activity fails" (and see H2) |
| A3 | Is a handler with neither `do` nor `then` valid? | SCN03, SCN04, SCN06 | §3.9, §5 | see H3 |
| A4 | Can an instance complete normally without a non-optional output? | SCN03 | §3.9 | "No: a required output must be handed in before the performers can complete; only `onTimeout` completes with missing outputs" |
| A5 | May a decision's `if` read `process.*` (inputs and outputs)? | SCN03, SCN05 | §3.6, §4.4 | "Yes: a decision has no `learner` or `group`, but reads `context` and `process`" |
| A6 | Comment-led branch style (`- # branch 1` then the nodes) | SCN02 | §3.6 | state that it is the recommended block style for long branches, since `- - activity:` is hard to read |
| A7 | One person in two parallel branches | SCN01, SCN02 | §3.4 | see H4 |

---

## 5. Interpretation notes

Two migrations changed draft-3 behaviour on the strength of the original scenario. Review these before accepting the models:

- **SCN02, data-protection check in parallel.** The scenario says that the colleague responsible for data protection "checks which personal details went into the prompts", but not when. Draft 3 put it after the group review; draft 4 runs it alongside, since it uses different material (the original prompts) and nothing in it depends on the review. The facilitator fallback (no data-protection lead present) is kept from draft 3, although the scenario says the mixed groups include that colleague.
- **SCN05, library fallback removed.** Draft 3's `choose-from-library` ran when a team member had no teammate with a making-of record. The scenario describes no such fallback, and `write-making-of` has no handler, so every teacher has a record. The fallback was only reachable in a one-person team.

---

## 6. Recommended next changes

In order of value for cost:

1. ~~**Clarifications A1–A7.**~~ *Applied in draft 4.3.* A3 settled H3, and A7 settled H4.
2. ~~**H1, `forEach` blocks.**~~ *Applied in draft 4.1.* It removed the prerequisite-as-`if` idiom from four models, and reuses existing semantics (`forEach`, `concurrency`, `completion`, the fork and join of execution semantics §2.5).
3. ~~**H2, a handler key for used-up attempts.**~~ *Applied in draft 4.3* as `exhausted: FAIL | SKIP | PROCEED`; three scenarios use it.
4. **H5, H6** (branch synchronisation, the two meanings of `then`) if a second scenario needs them.
5. **G4, G6, G8** as in the draft-3 evaluation, if further scenarios need them.

Open decisions 18 (repetition) and 19 (block ids) can stay open: no scenario needed a loop, and no model jumps to a block.
