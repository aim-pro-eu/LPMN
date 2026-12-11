# LPMN draft 4 — proposals for readability and usability

Proposals to make the [LPMN Specification, draft 4](learning-process-language-spec-v4.md) ("spec" below) easier for people to read and write. They are based on the spec, the [execution semantics](lpmn-execution-semantics.md), the six [scenario models](examples/) and the GAP notes in them and in the [draft 4 evaluation](draft4-evaluation.md).

**Status:** applied in [draft 5](../v5/learning-process-language-spec-v5.md), Dec 2026 (see its [Appendix B](../v5/learning-process-language-spec-v5.md#appendix-b-changes-from-draft-4)). Each proposal says whether existing models keep working.

| Proposal | In draft 5 |
| --- | --- |
| P1 | applied: performer lists and defaults, `storeIn` / `appendTo`. The effects map form is not adopted (spec open decision 24) |
| P2 | applied: `where` / `for`, unquoted expressions, `T \| null` |
| P3 | applied: `as` |
| P4 | applied, as `update:`, `detailedIn`, `resumeAt` and `retry` |
| P5 | applied with the shorthands only: `continue`, `retry`; `duration.max` keeps its meaning. The word `skip` is dropped: it said the same as `continue` |
| P6 | applied: `activityTypes` |
| P7 | not applied: spec open decision 21 |
| P8 | not applied, except that `check_v5.py` checks the new notation and reports draft-4 keys |
| P9, P10 | applied in the spec (§3.0, §3.12, Appendix C, *(advanced)* markers) and the execution semantics (§0, §1.11) |
| P11 | applied, with two deviations: `decision` keeps its name (`branch` already names the parts of every block; open decision 22), and only values that expressions never read are lowercase (modalities, activity types and roles stay in capitals; open decision 23) |

---

## Contents

1. [Summary](#1-summary)
2. [Proposals](#2-proposals)
3. [Keeping "one way to say each thing"](#3-keeping-one-way-to-say-each-thing)
4. [Suggested order](#4-suggested-order)

---

## 1. Summary

| # | Proposal | Problem it solves | Existing models |
| --- | --- | --- | --- |
| P1 | Performer and effect shorthands | the same performer maps and effect pairs repeated throughout every model | still valid |
| P2 | Binder keywords instead of `:`, fewer quotes | every expression must be quoted because `:` clashes with YAML | binders need rewriting (mechanical) |
| P3 | Naming the `forEach` element | `learner` means "the element", whatever role it plays (`TRAINER: "learner"`) | still valid |
| P4 | Explicit modes and less overloaded names | update steps are implicit; `exclusive` vs `decision`; two meanings of `then` | renames (mechanical) |
| P5 | Handler shorthands and timeouts | `duration.max` does nothing alone; `onTimeout: {}` is cryptic | still valid |
| P6 | Model-defined activity types | closed `type` list (SCN02 GAP) | still valid |
| P7 | Multi-file models | 325–570-line files; catalogues repeated per scenario | still valid |
| P8 | Tooling | no editor support, no expression type-checking, hand-written overviews | — |
| P9 | Documentation structure | edge cases mixed into the introduction; no guide to choosing constructs | — |
| P10 | Execution semantics doc | terminology drift between spec and runtime model | — |
| P11 | Naming | words with two meanings, several words for one concept, vague keys, mixed casing and id styles | renames (mechanical) |

---

## 2. Proposals

### P1. Performer and effect shorthands

**Evidence.** Across the six examples, `performers: { TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)" }` occurs about 35 times and `performers: { LEARNER: "learner" }` about 20 times. Most activities with outputs store them with the same pair of effects: set a learner (or group) attribute, append to a shared collection.

**Performers.**

- **List of roles = everyone in each role.** `performers: [TRAINER, LEARNER]` stands for `{ TRAINER: people(TRAINER), LEARNER: people(LEARNER) }`. The map form stays for anything else, and the two can be combined: `performers: [TRAINER, { LEARNER: learner }]`.
- **Default in a per-learner or per-group activity.** With no `performers`, a per-learner activity has `{ LEARNER: learner }` and a per-group activity `{ LEARNER: group.members }`.

The default requires update steps to become explicit (P4): today an activity with no performers and no agents *is* an update step (spec §3.3), so the default would change its meaning.

**Effects.** The storage target goes on the output:

```yaml
# today
outputs: [ { name: card, type: ToolCard } ]
effects:
  - { target: learner.toolCard, value:  "$output.card" }
  - { target: context.board,    append: "$output.card" }

# proposed
outputs:
  - { name: card, type: ToolCard, storeIn: learner.toolCard, appendTo: context.board }
```

`storeIn` and `appendTo` desugar to the effects above, listed in the order of the outputs, before the activity's own `effects`. Computed updates keep `effects:`, which could also accept a map form:

```yaml
effects:
  set:    { learner.lastScore: $output.score }
  append: { context.gallery: $output.solution }
```

**Execution semantics.** None: both desugar to `Effect`s before translation (§1.6, §2.6 unchanged).

### P2. Binder keywords instead of `:`, fewer quotes

**Evidence.** Binders are written `filter(l in S : pred)` (spec §4.5). In YAML, `: ` inside a plain scalar starts a mapping, so the notation requires every expression to be quoted (spec §2, "Expressions are quoted strings"). Types ending in `?` must also be quoted, and the first example quotes `fraction: "0.8"` while `atLeast` takes a number.

**Proposal.**

- Binders with keywords, which read as English and need no quotes:

  ```text
  filter(l in people(LEARNER) where l.solution != null)
  count(l in people(LEARNER) where l.lastScore >= 0.8)
  all(t in $output.teams where t.challenger != null)
  collect(g.protocol for g in context.groups)
  avg(l.lastScore for l in people(LEARNER))
  ```

- Guidance changes from "expressions are quoted strings" to "quote an expression only when YAML needs it" (it starts with `@`, `[`, `{`, or contains `#` after a space). After the binder change, that is rare.
- Optional types: accept `Real | null` alongside `Real?`, or `{ type: Real, optional: true }`, so types need no quotes either.
- `fraction` takes a number, like `atLeast`.

**Migration.** Mechanical rewrite of binders; a converter can do it.

### P3. Naming the `forEach` element

**Evidence.** `learner` is the element of `forEach` "whatever role it plays" (spec §3.4). In `teach-segment` this gives `TRAINER: "learner"`, which the spec needs a paragraph to explain. In a per-group block with `forEach: "group.members"`, both `learner` and `group` are bound, and the reader must know which block binds which.

**Proposal.** An optional `as` names the element. `learner` and `group` remain the default names.

```yaml
- activity: teach-segment
  calls: teaching-segment
  forEach: people(LEARNER)
  as: trainee
  concurrency: SEQUENTIAL
  performers:
    TRAINER: trainee
    LEARNER: filter(p in people(LEARNER) where p != trainee)
  input: { trainee: trainee, plan: trainee.segmentPlan }
  effects:
    - { target: trainee.lastDecision, value: $output.decision }
```

Nested blocks become readable: `as: team` on the outer block, `as: member` on the inner one.

**Semantics.** The name is an alias of the `learner` or `group` root in its scope: effect targets `trainee.*` are `learner.*` targets, and agents' `reads`/`writes` keep using `learner.*`. Nothing changes in the runtime model or the CPN.

### P4. Explicit modes and less overloaded names

| Today | Problem | Proposed |
| --- | --- | --- |
| activity with no performers and no agents = update step (spec §3.3) | forgetting `performers` silently turns a human task into an engine step | node kind `update`: `- update: share-team-score` with `forEach` and `effects` only |
| activity with agents and no performers = agent-only | implicit, but unambiguous | unchanged; the validator reports it as agent-only in its summary |
| `exclusive` | workflow-pattern jargon; sounds the same as `decision` to most readers | `choice` (with `by`, `after`, `default` unchanged) |
| handler `then: <node>` | `then` is a list of nodes in `decision`/`exclusive` branches, but one jump target in handlers (SCN03 GAP, notation) | `resumeAt: <node>`; `retry: true` for the activity itself |
| `adaptive.exitCondition` | same idea as `repeat.until` under another name | `adaptive.until` |

A jump to the activity itself is by far the most common jump in the examples (all six real jumps kept from draft 3), so `retry: true` covers most handlers.

### P5. Handler shorthands and timeouts

**Evidence.** `duration.max` stops nothing unless the activity has `onTimeout`, and `onTimeout: {}` is "the usual way to stop an instance at `duration.max` and go on" (spec §3.9). A reader cannot guess either rule.

**Proposal.** A handler may be a single word when it has no `do`:

| Shorthand | Stands for |
| --- | --- |
| `onTimeout: continue` | `onTimeout: {}` |
| `onError: retry` | `onError: { resumeAt: <the activity> }` (`then` today) |
| `onError: skip` | `onError: {}` |

The full form gets `retry: true` (P4), and `exhausted` takes lowercase values like the shorthands:

```yaml
onPrerequisiteFailed:
  do: { activity: recap-choices, ... }
  retry: true
  maxAttempts: 2
  exhausted: proceed
```

**Alternative**, more invasive: `duration.max` stops the instance by default (as `onTimeout: continue`), and `duration: { expected: 20min, softMax: 25min }` keeps today's advisory meaning. This changes the meaning of existing models that set `max` without `onTimeout`, so it needs a migration note.

### P6. Model-defined activity types

**Evidence.** Roles are open: "custom roles are handled exactly like `TRAINER` and `LEARNER`". Activity `type` is a closed list of eight values, and SCN02 has a GAP because "no task type fits one person checking material on their own".

**Proposal.** `activityTypes:` declared like `roles:`, in addition to the predefined ones:

```yaml
activityTypes:
  - { id: SELF_CHECK, name: "Self-check", documentation: "One person checks material on their own" }
```

`type` has no execution meaning, so the semantics are unchanged. Adaptive `constraints.taskTypes` and `requiredTaskTypes` accept the declared types.

### P7. Multi-file models

**Evidence.** The examples are 325–570 lines in a single file, and the header of SCN05 needs a hand-written hierarchy tree to be navigable. Each scenario declares its own roles, competences and strategies, although several are shared (e.g. `OBSERVER`).

**Proposal.**

```yaml
model: scn05-borrow-and-adapt
imports:
  - catalogue/digicomp.lpmn.yaml        # competences, goals, strategies
  - catalogue/roles.lpmn.yaml           # OBSERVER, FACILITATOR
  - processes/team-review.lpmn.yaml     # a process called by session-2
```

- An imported file contains declarations and/or processes, never a second `model`.
- Ids share one namespace; a duplicate id is a validation error.
- The compiled model is the union of the files, so the metamodel, validation rules and semantics are unchanged.

### P8. Tooling

These give the largest usability gain for the effort, and none of them changes the language.

- **JSON Schema for the notation.** With yaml-language-server (VS Code and others), authors get autocomplete of keys, hover documentation from the spec, and inline errors, with no dedicated editor.
- **Expression type-checking in [check_v4.py](tools/check_v4.py).** It "does not type-check expressions" today. The expected type per slot is already defined (spec §4.6, rule 7).
- **Actionable messages.** Each message names the path and a fix, e.g. *`sequence[4].effects[0]`: `learner.*` written in a per-group activity; add an `update` step per member (spec §3.7)*.
- **Formatter.** `lpmn fmt` aligns flow mappings, removes unneeded quotes (P2), and with `--expand` shows the canonical form of every shorthand (§3 below).
- **Generated views.** The activity hierarchy (now hand-written in the example headers), an outline of each process, and a lane diagram with lanes from performer roles, which is the graphical view that spec decision 4 promises.

### P9. Documentation structure

- **"Which construct do I use?"** The evaluation found that in draft 4.0 five of six models used prerequisite + handler where they meant "if". A chooser at the start of spec §3:

  | I want to… | Use |
  | --- | --- |
  | do something for everyone at once | an activity with all roles as performers |
  | do something once per learner or group | `forEach` on the activity |
  | do several steps per learner or group | a `forEach` block |
  | branch on the state, for the whole class | `decision` |
  | branch on the state, per learner or group | `decision` inside a `forEach` block |
  | let a person pick the path | `exclusive` (`choice`, P4) |
  | redo something until it is good enough | `repeat` |
  | redo something after it went wrong | a handler with `retry` |
  | make sure someone is ready before a step | `prerequisites` + `onPrerequisiteFailed` |
  | hand work from one person to another | an artifact output, then `uses` |

- **Core and advanced.** Core: model, processes, activities, performers, `forEach`, `decision`, outputs and effects. Advanced: `completion` and what it stops, sequential turns, handlers and `exhausted`, what a handled instance keeps, artifact `set` and `previous`, adaptive activities, jumps. Today edge cases such as "what counts as completed" sit in §3.4, before most readers need them.
- **Cheat sheet.** One page: every key, its type, its default, and the section that explains it.
- **English ids in the normative examples.** `spiegazione`, `pratica`, `valutazione`, `valutatore` in spec §2 are a small barrier for an international audience.

### P10. Execution semantics doc

Its audience is engine builders, so this is lower priority.

- **Terminology bridge.** A table at the start: spec term → runtime class → CPN element. For example: activity instance → `ActivityInstance` → control token; activity with `forEach` → aggregate `RunInstance` + child runs → `t_fork` / `t_join`; jump → epoch increment of a scope. The spec still says an activity with `forEach` "has one instance per element" (spec §1.4), while the semantics speak of runs.
- **One traced example.** Spec §2's model, step by step: the tokens produced and consumed, and the records created, for two learners.
- **Long table cells as prose.** The `onTimeout` and "Handler attempts and `exhausted`" rows of §2.3 are paragraphs inside table cells; they read better as subsections of §2.4 or §2.7.

### P11. Naming

**Principles.**

1. **One word per concept, one concept per word.** Most of the problems below break this rule.
2. **Name what the reader sees, not how it is built.** "Exclusive" (from workflow patterns) and "epoch" (from the CPN translation) are implementation words.
3. **Declarations match expression roots.** If expressions read `learner.x`, the declaration is under `learner:`.

Renames already proposed elsewhere are not repeated here: `exclusive` → `choice`, handler `then` → `resumeAt` / `retry: true`, `adaptive.exitCondition` → `until` (P4), and the lowercase handler shorthands (P5).

**Words with two meanings.**

| Word | Meanings today | Proposal |
| --- | --- | --- |
| `set` | an output's preset attributes (`set: { trainee: ... }`, spec §3.8); the `Set<T>` type; the "value" effect in P1's map form | output presets become `fill:` |
| `input` / `inputs` | the values an activity passes vs. the interface's declaration, one letter apart | the activity key becomes `with:`: `calls: teaching-segment`, `with: { trainee: learner }` |
| `calls` / `invokes` | both "call": one runs a process, the other a tool | `calls` → `detailedIn:`, the wording of requirement R1 (spec §1.1) |
| tool | `tools:` (services called by agents or `invokes`) vs. the resource type `TOOL` (software people use) | `tools:` → `services:`; `TOOL` keeps its meaning |
| `decision` | the block, and a frequent domain word: SCN03's `decision-point`, `process.decision`, `DecisionLog` | the block becomes `branch:` (on the state), next to `choice:` (a person picks) |
| completion | the `forEach` end condition, the `completed(@a)` function, the `COMPLETED` state | `completion:` → `doneWhen:` |

**Several words for one concept.**

| Concept | Words today | Proposal |
| --- | --- | --- |
| goals something relates to | `interface.goals`, `adaptive.goals`, activity `contributes`, resource `covers` | `goals:` everywhere |
| a person | type `Human`, function `people()`, "participant" in prose and the runtime model | type `Person` |
| shared course-wide state | `contextAttributes`, root `context`, class `Context` | `course` (below) |

**Vague or long names.**

| Today | Problem | Proposal |
| --- | --- | --- |
| `stateSchema: { learnerAttributes, groupAttributes, contextAttributes }` | long, and does not match the roots | `state: { learner: [...], group: [...], course: [...] }` |
| root `context` | says nothing about what it holds | `course` |
| `prerequisites` / `onPrerequisiteFailed` | 20 characters for the most common handler | `requires:` / `onUnmet:` |
| `exhausted: FAIL` | an adjective as a key | `whenExhausted: fail` (with P5's lowercase values) |
| `provided: true` | does not say who provides it | `external: true` |
| `concurrency: SEQUENTIAL` | engineering term; `PARALLEL` is the default anyway | `inTurn: true` |
| `documentation` | long, on almost every declaration | `description` |

`ensure`, `forEach`, `orderBy`, `uses`, `fallback`, `generator`, `by`, `option` and `repeat` already read well and stay.

With these renames and P1, P4 and P5, a handler reads:

```yaml
requires:
  - { condition: learner.mastery[@D04.choices] >= 0.4, goal: G-identify }
onUnmet:
  do: { activity: recap-choices, ... }
  retry: true
  maxAttempts: 2
  whenExhausted: proceed
```

**Casing.**

| Kind | Today | Proposal |
| --- | --- | --- |
| keyword values (`SEQUENTIAL`, `IN_PERSON`, `FAIL`) | UPPER_CASE | lowercase (`in-person`, `fail`): they are notation, not data |
| roles | UPPER_CASE | unchanged: they stand out as the "who" in expressions |
| activity types (predefined and P6) | UPPER_CASE | unchanged, like roles |
| artifact types | PascalCase | unchanged: they are type names |

**Conventions for authors' ids.** The examples mix styles (`G1` and `G-tables`; Italian and English ids). A short section in the spec, followed by every normative example and checked by the linter (P8) as warnings:

| Element | Convention | Example |
| --- | --- | --- |
| activity | verb-object, kebab-case | `write-tool-card`, `defend-choice` |
| process | noun phrase, kebab-case | `teaching-segment`, `team-review` |
| timer | when, kebab-case | `one-week-later` |
| block id (jump target) | what it decides or offers | `choose-path` |
| goal | `G-` + verb | `G-justify`, `G-select` (not `G1`) |
| competence | dotted hierarchy | `sql.select`, `D11.adapt` |
| attribute | camelCase noun; `is`/`has` for `Bool`; plural for sets | `lastScore`, `isMentor`, `cards` |
| artifact type | singular PascalCase noun | `ToolCard`, `DecisionLog` |
| language | English in normative examples | `explain`, not `spiegazione` |

**Execution semantics.** None: renames change the notation and the metamodel's attribute names, not the runtime model or the CPN. The runtime classes (`Context`, `Human`) can follow the new names for consistency.

**Migration.** Mechanical; the converter of P2 can apply the renames too.

---

## 3. Keeping "one way to say each thing"

Spec §1.3 says no construct duplicates another. P1, P3 and P5 add shorter ways to write the same thing. They keep the principle if:

- the metamodel (Appendix A) knows only the canonical form; shorthands exist only in the notation and are expanded by the parser;
- every shorthand has exactly one expansion, documented next to it;
- `lpmn fmt --expand` shows the canonical form, so a reader can always see what a model means;
- generated fragments (spec §3.10) may use either form, since they go through the same parser.

P2, P4, P6 and P11 replace or extend rather than duplicate, so they do not touch the principle.

---

## 4. Suggested order

| Step | Proposals | Why |
| --- | --- | --- |
| 1 | P2, P8 (schema, type-checking) | improve every line of every model, low cost |
| 2 | P4 with P1, and P11 | the performer default needs explicit `update` steps; all renames land in one migration |
| 3 | P3, P5 | independent; small parser changes |
| 4 | P6, P7 | independent; no semantic change |
| any time | P9, P10 | documentation only |
