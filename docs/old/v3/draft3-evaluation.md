# LPMN draft 3 — evaluation on the six Rennes scenarios

The six scenario models of draft 2 ([v2/examples](../v2/examples/)) were migrated to draft 3 ([v3/examples](examples/)), checking each one against the original scenario ([rennes-demo-scenarios](../../../rennes-demo-scenarios/)) and against the validation rules of the [spec](learning-process-language-spec-v3.md) §5. This document lists what draft 3 does well, where it still falls short, and what the spec leaves unclear. The places where the language falls short are marked `# GAP:` in the YAML files.

**Status:** Dec 2026. All six models pass a scripted check of the §5 rules. **Update:** clarifications A1–A9 (§4) are now in the spec (Appendix B, step 20), and the six models have been converted to the new notation: they now load with a standard YAML parser.

---

## 1. Summary

| Scenario | Draft-3 features used | GAP comments |
| --- | --- | --- |
| SCN01 prompting with business data | custom role `PEER_OWNER`, 4 artifact types, `append` (prompt collection), group attributes + update step, `SEQUENTIAL` | 3 |
| SCN02 checking AI-drafted replies | 3 provided attributes (`register-role` removed), roles `MODERATOR`, `DATA_PROTECTION_LEAD`, 6 artifact types, `append`, group attributes + update step, `SEQUENTIAL`, `deadline` | 3 |
| SCN03 AI suggestions vs classroom evidence | process outputs (decision, log, score), `learner` as `TRAINER`, `SEQUENTIAL` turns, `OBSERVER`, 3 artifact types, provided attributes, update step | 5 |
| SCN04 choosing a feedback tool | group relation `challenger`, group attributes, 5 artifact types, board with `append`, process output, `SEQUENTIAL` defences, `OBSERVER`, provided `discipline` | 3 |
| SCN05 sharing AI-assisted materials | 6 artifact types, shared technique library with `append`, `OBSERVER`, provided `programme`, nested `SEQUENTIAL` reviews, process outputs | 6 |
| SCN06 mentors and teachers | provided `isMentor`, 6 artifact types, shared pools with `append`, group attributes + update step, `SEQUENTIAL`, `deadline` | 4 |

**Overall:** each of the six draft-3 extensions removed a workaround from at least two scenarios, and the simplifications blocked nothing. Several models are now **more faithful** to the original scenario than in draft 2. The remaining gaps cluster around four needs:

- passing data *into* a called process;
- collecting values across a set;
- keeping partial work on timeout;
- shaping the artifacts and groups an activity produces.

---

## 2. Strengths

**S1. Artifacts and `append` (all six scenarios).** About 25 `String?` attributes became typed artifacts:

| Scenario | Artifacts |
| --- | --- |
| SCN01 | moves cards |
| SCN02 | cases, checklists |
| SCN03 | decision logs |
| SCN04 | tool cards, selection matrices |
| SCN05 | making-of records |
| SCN06 | task cases, practice logs |

Their attributes now drive decisions and links. For example, `CaseSet` counts the fine drafts, `TaskSorting.basedOn` ties a sorting to the test report it relies on, and `TransferNote.worked` records whether a borrowed technique worked. Shared collections that were impossible before are now plain `append`s: the SCN04 board, the SCN05 technique library, the SCN03 log archive, the SCN06 unclear-case pool, and the SCN02 error types named by each group.

**S2. Provided attributes (5 scenarios).** Facts known before the course are now declared as provided attributes instead of collected by extra steps:

| Scenario | Provided attributes | What they replace |
| --- | --- | --- |
| SCN02 | `teamLeader`, `dataProtectionLead`, `department` | the `register-role` activity |
| SCN06 | `isMentor` | a question in `bring-task` |
| SCN04 | `discipline` | a field on the tool card |
| SCN05 | `programme` | a value written by the worksheet output |
| SCN03 | `careerChanger`, `aiExperience` | new; draft 2 could not use them at all |

**S3. `forEach`, `learner` whatever the role, and `SEQUENTIAL` (all six).** Turn-by-turn activities now say so directly:

- SCN03: trainees teach in turn.
- SCN04: teams defend one after the other.
- SCN05: reviews run in turn within a team, in parallel across teams.
- Every scenario with a single facilitator who assesses everyone.

The capacity-1 rooms and slots that forced turns in draft 2 are gone. In SCN03, the trainee is `TRAINER` of the segment and still `learner` for the effects.

**S4. Process outputs (3 scenarios).** Each of these called processes now returns its result to the calling activity:

| Scenario | Called process | Returns |
| --- | --- | --- |
| SCN03 | `teaching-segment` | the decision, the log and the tutor's score |
| SCN04 | `team-defence` | the defence record |
| SCN05 | `material-review` | the revisions |

This also made the models more faithful. In SCN03, the log and the feedback now happen inside each trainee's turn, as the scenario says; in draft 2 they came after everyone had taught.

**S5. Custom roles (5 scenarios).** `OBSERVER` (SCN03, SCN04, SCN05), `PEER_OWNER` (SCN01), `MODERATOR` and `DATA_PROTECTION_LEAD` (SCN02) replace comments such as "observers are not performers" and replace the use of a second `TRAINER`.

**S6. Group attributes and relations (4 scenarios).** In SCN04, each team now defends to exactly one challenger team (`group.challenger`); draft 2 had all other teams challenge. Team results are stored once on the group (SCN01, SCN02, SCN04, SCN06), and an update step copies a score to each member's mastery where needed.

**S7. Simplifications held up.** No scenario needed `mode`, `$self`, message flows, lanes, `peer()` or `TRAINER_FEEDBACK` back. An explicit `forEach` (no default) made it clearer who each activity runs for. The one cost is SCN05's lender choice, which used `peer()` (G4).

---

## 3. Gaps

Ordered by how many scenarios hit them.

**G1. Collecting across a set; combining sets (5 scenarios).**

- *Needed:* "the `protocol` of every group" (SCN02), "the making-of records of the team members" (SCN05), "the mentor's practice log" (SCN06), and several collections in one `uses` (SCN03, SCN04: logs plus feedback notes; the board plus matrices plus defence records).
- *Workaround:* every producer also appends to an extra shared collection, and the model filters it by `authors`. This adds state, ties the models to the order of activities, and in SCN05 posts records earlier than the scenario says.
- *Proposal:* a `collect(x in S : expr)` binder that returns the set of values, flattening sets. Allow `uses` (and set literals) to combine several expressions into one set: `uses: ["learner.decisionLog", "learner.feedbackNotes"]`.
- **Applied** (spec Appendix B, step 22). There is no list in `uses`: sets do not nest, so a set literal of sets is their union, `uses: "[learner.decisionLog, learner.feedbackNotes]"`, and this works in every slot. The workarounds are gone: `context.protocols` (SCN02) and `context.defences` (SCN04) are removed; SCN05 posts the making-of records after the team discussion, as the scenario says; SCN03 lists the trainee's plan in `open-segment`.

**G2. Partial work lost on timeout (5 scenarios: SCN01, SCN02, SCN04, SCN05, SCN06).**

- *Needed:* when time runs out, keep what the learners or the team have produced so far (an annotation, a protocol, a matrix, a worksheet, a test report).
- *Workaround:* a handler `do` step that hands the work in, or nothing at all, because "an instance that ends through a handler applies no effects".
- *Proposal:* on timeout, the instance completes with the outputs handed in so far. Its effects apply, with missing outputs set to `null`. `onTimeout` then only says where the flow goes. Alternatively, a `keepOutputs: true` flag on the handler.
- **Applied** (spec Appendix B, step 21), without the flag. Effects that read a missing output are skipped rather than writing `null`, so a timeout never erases a stored value. The workarounds in SCN01, SCN02, SCN04, SCN05 and SCN06 are gone.

**G3. Reaching the instance's subject inside a called process (3 scenarios).**

- *Needed:*
  - SCN03 `open-segment`: the trainee's segment plan;
  - SCN04 `present-choice`: the team's matrix;
  - SCN05 `material-review`: the author's borrowed material.
- *Workaround:* a shared context collection filtered by `authors` or by a `trainee` attribute.
- *Proposal:* **process inputs**, symmetric to outputs. `interface.inputs` declares them; the `calls` activity passes them as `input: { plan: "learner.segmentPlan" }`, like `invokes`. They are read as `process.<name>`. This is more general than letting `learner` cross into the called process (open decision 15): it also passes artifacts and group data, and it keeps processes self-contained.
- **Applied** (spec Appendix B, step 23), closing open decision 15. `input` is now an `Activity` key shared by `calls` and `invokes`. SCN03 passes the trainee's plan, SCN04 the team's matrix (`context.matrices` is removed), SCN05 the author.

**G4. Picking one person, or bounding parallelism (2 scenarios).**

- *Needed:*
  - SCN05: one lender per teacher (draft 2 used `peer()`).
  - SCN01: two coaches checking two pairs at a time, one coach each.
- *Workaround:* SCN05 runs the handover per team and records the choice in an artifact. SCN01 makes the checks `SEQUENTIAL` with both coaches together.
- *Proposal:* `concurrency: { max: n }` to bound parallel instances. For assignments, form the assignment as groups (pairs, coach–pair groups) in a `GROUP_FORMATION` activity, possibly with roles inside groups. Avoid an engine-defined "pick" function, which would bring back the problem of `peer()`.

**G5. Shaping what an output produces (3 scenarios).**

- *Needed:*
  - SCN03: artifact attributes taken from context; a `DecisionPoint` is authored by the tutor but is about a trainee in a given session.
  - SCN04: conditions on formed groups; each team has all four disciplines, and a challenger that is not itself.
  - SCN06: one artifact per unclear case.
- *Workaround:* attributes typed in by hand, rules only in documentation, and one bundled artifact.
- *Proposal:*
  - An output may bind some attributes with expressions: `{ name: point, type: DecisionPoint, set: { trainee: "learner", session: "context.session" } }`.
  - An output may declare an `ensure` predicate, checked when the instance completes, that runs `onError` if false.
  - State in §3.8 that a `Set<ArtifactType>` output creates one artifact per element.
- **Applied** (spec Appendix B, step 24): `set` and `ensure` on outputs. SCN03 sets the trainee and session of decision points and logs; SCN04 states the team rules as an `ensure` (counting disciplines with `collect`, from G1) and forms the teams again on failure; SCN06 produces one `UnclearCase` per case.

**G6. Errors that only people can see (SCN03).**

- *Needed:* the live AI tool misbehaves during the decision point.
- *Workaround:* a short `duration.max`, with `onTimeout` switching to the backup card.
- *Proposal:* let performers end an instance as failed, which runs `onError` with code `REPORTED`.

**G7. A time limit over several activities (SCN03).**

- *Needed:* a 15-minute cap on the whole segment, which spans three activities.
- *Workaround:* cap only the last activity.
- *Proposal:* put the activities in a called process and allow `duration.max` on the `calls` activity, which bounds the whole call. This is mostly a clarification, since `duration` is already per instance.
- **Applied** (spec Appendix B, step 25). SCN03 moves the live segment into its own process, `live-segment`, called by `run-segment` with `duration.max: 15min`.

**G8. Collections of mixed artifact types (SCN05).**

- *Needed:* one technique library holding materials, making-of records and transfer notes.
- *Workaround:* `Set<Artifact>`, which hides the typed attributes.
- *Proposal:* artifact type inheritance (`extends: LibraryEntry`) with shared attributes.

**G9. Minor.**

- SCN06: apprentices take part in the workplace month but are not people of the process. They stay in documentation, which is acceptable.
- SCN01, SCN02: no activity type fits a plain "hand in" step. It could be `STUDY`/`EXERCISE`, or disappear with G2. (Gone: G2 is applied.)

---

## 4. Spec ambiguities to fix

These are clarifications, with no new constructs needed.

| # | Issue | Where | Proposed wording |
| --- | --- | --- | --- |
| A1 | Does a handler's `do` activity apply its own outputs and effects? (all three migrations assumed yes) | §3.9 | "The handled instance applies no effects; the `do` activity completes normally and applies its own." |
| A2 | `Set<ArtifactType>` outputs | §3.8 | one artifact per element (already in Execution Semantics §1.5) |
| A3 | `null` in functions and sets: `max(x, null)`, appending a `null` `T?`, `null` in a set literal, a `null` `uses` | §4.6 | `min`/`max` ignore a `null` argument; appending `null` adds nothing; set literals drop `null`; a `null` `uses` is the empty set |
| A4 | Set literal of different artifact types | §4.3 | its type is `Set<Artifact>` (the nearest common supertype) |
| A5 | "the target of the activity's outgoing flow" in a process without `flows` | §5 | "the next node in the order written" |
| A6 | `learner` and called processes | §4.4 | "a per-learner activity inside a called process has its own `learner`; the calling instance's `learner` does not cross into it" |
| A7 | One person in several concurrent instances (a single facilitator); one person in two roles at process level | §3.4 | state that both are allowed, and that `SEQUENTIAL` serialises the instances. Every migration used `SEQUENTIAL` wherever one facilitator serves everyone |
| A8 | Observers become `authors` of artifacts | §3.8, open decision 10 | settle it: authors are the performers in roles other than `OBSERVER`, or an output names its authors. Two migrations ran into this |
| A9 | **The notation is not valid YAML.** `@ref` cannot start a plain scalar, and `T?` inside `{ ... }` breaks PyYAML. The draft-2 files had the same problem, plus `>-` block scalars inside flow mappings | §2 conventions, open decision 4 | write references **without `@`** in YAML slots typed `Ref<...>` (the metamodel knows the slot type), and keep `@` only inside expressions. Quote types with `?` in flow mappings, or use block style |

---

## 5. Recommended next changes

In order of value for cost:

1. **Clarifications A1–A8**, and **the YAML notation fix A9**, so that models can be checked by standard YAML tools.
2. **G2, timeout keeps outputs.** One rule change, and it removes workarounds in five scenarios. *(Applied.)*
3. **G1, the `collect` binder and `uses` lists.** It removes the duplicate shared collections. *(Applied, with set union instead of lists.)*
4. **G3, process inputs.** This settles open decision 15 and completes the process interface. *(Applied.)*
5. **G5, output attribute bindings and `ensure`.** *(Applied.)*
6. **G4 (`concurrency: { max: n }`), G6, G8** if further scenarios need them.

G7 needs no change beyond stating that `duration.max` on a `calls` activity bounds the whole call. *(Applied.)*
