# LPMN v5 — simplification and renaming plan

Plan for the fifth draft of LPMN, starting from [draft 4.5](old/v4/learning-process-language-spec-v4.md) ("v4" below), its [execution semantics](old/v4/lpmn-execution-semantics.md), the six [v4 scenario models](old/v4/examples/) and the [draft-4 evaluation](old/v4/draft4-evaluation.md).

Goal: make the language easier for people to read and write, applying **one way to say each thing** strictly, **without changing what models can express or how they execute**. Every v4 model has a v5 equivalent, obtained by a mechanical rewrite.

**Status:** accepted, Dec 2026, with the decisions in §6. Applied in the v5 documents (§4).

---

## 1. What makes v4 hard to read and write

Measured on the six v4 scenario models (2,770 lines, 96 activities).

| # | Problem | Evidence |
| --- | --- | --- |
| F1 | **Two ways to repeat over people or groups.** `forEach`, `concurrency`, `orderBy` and `completion` exist both on `Activity` and on `ForEachBlock`; the metamodel carries both, and the validator warns when the "wrong" one is used | spec §3.4 "a one-activity block", A.6 (`Activity` and `ForEachBlock` repeat four attributes) |
| F2 | **Every expression is quoted.** The binder separator `:` clashes with YAML, so all expressions are written `"..."`; nullable types `"Real?"` must also be quoted | every example; spec §2 notation conventions |
| F3 | **Effects are verbose.** `effects: [ { target: learner.x, value: "$output.x" }, { target: context.y, append: "$output.x" } ]` for "store it, and add it to the board" | ~120 effects in the examples |
| F4 | **Performer boilerplate.** `performers: { TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)" }` | ~35 times in the examples |
| F5 | **`duration.max` does nothing on its own.** It stops an instance only if `onTimeout` is present; `onTimeout: {}` is the idiom for "stop and go on" | evaluation H3; four scenarios |
| F6 | **Implicit update steps.** An activity becomes an engine step because it *lacks* performers and agents; forgetting `performers` silently changes the meaning | spec §3.3, §5 |
| F7 | **Decision branches as a list.** `decision: [ { if, then }, { else } ]` for what is nearly always one `if` with an optional `else`; a `DecisionBranch` class with "the `else` is last" rules | every `decision` in the examples has one `if` |
| F8 | **Parallel branches as nested lists.** `parallel: [[...], [...]]` needs `- - activity:` or a comment-led style (evaluation A6) | spec §3.6 |
| F9 | **Several names for one concept.** "goals this relates to" is `interface.goals`, `contributes`, `covers` and `adaptive.goals`; "until done" is `repeat.until` and `adaptive.exitCondition`; "time limit" is `duration.max`, `exclusive.after` and `completion.deadline` | spec §3.2, §3.3, §3.6, §3.10, §3.11 |
| F10 | **One name for several concepts.** `then` is a list of nodes in a decision, a list in an exclusive option, and one node id in a handler (evaluation H6); `tools` (external services) vs the `TOOL` resource type (software for people); `input` (arguments of a call) vs `inputs` (parameters of a process); `type` is both a data type and an activity category; `exclusive` names a block although `decision` is exclusive too | evaluation H6; spec §3.3, §3.11 |
| F11 | **Vague or long names.** `context` (the shared state of one course run); `onPrerequisiteFailed`; `stateSchema.learnerAttributes`/`groupAttributes`/`contextAttributes`; `documentation`; `exitCondition`; `taskTypes`/`requiredTaskTypes`/`lastTaskType` while the enum is called `ETaskType` but the attribute `type` | spec A.5–A.11 |
| F12 | **Two ways to write a model's processes.** `process:` for one, `processes:` for several | spec §2 |
| F13 | **Metamodel mixes in notation and runtime concerns.** `ProcessDefinition.origin` (set by the engine), three `Expression` subclasses that only record an expected type, YAML-specific remarks inside class listings; the spec mixes the guide, the metamodel, the validation rules and runtime behaviour (what a timed-out instance keeps, when runs are cancelled) | spec §3.4, §3.9, A.5 |

---

## 2. Simplifications

Each item says what changes in the **metamodel** (abstract syntax) and in the **notation** (YAML). "Sugar" means a shorter notation with exactly one expansion into the metamodel; the notation document lists every expansion.

### S1. One repetition concept: `ForEachBlock` (F1)

- **Metamodel:** `forEach`, `concurrency`, `orderBy` and `completion` are removed from `Activity`. Only `ForEachBlock` has them.
- **Notation (sugar):** an activity (or update step) written with `forEach` stands for a `ForEachBlock` whose sequence is that node alone; the block takes `forEach`, `concurrency`, `orderBy` and `completion`, the node takes the rest. The validator's warning about single-activity blocks goes: both spellings now mean the same object.

### S2. Expressions without quotes (F2)

- Binders read as English and contain no `:`. Predicate binders use `where`: `count(l in people(LEARNER) where l.lastScore < 0.6)`; value binders use `for`: `avg(l.lastScore for l in people(LEARNER))`, `collect(g.protocol for g in course.groups)` (§6, D2).
- Nullable types are written `T | null` instead of `T?` (`type: Real | null`). The metamodel keeps an `optional` flag.
- Result: expressions are plain YAML scalars in block style. Inside a flow collection (`{ }` or `[ ]`) an expression that contains a comma is quoted; the notation document gives the one rule; the expression language has its own document (§4).
- **Sugar:** in an expression slot, a YAML list is the set literal of its items: `uses: [learner.decisionLog, learner.feedbackNotes]`.

### S3. Effects as assignments (F3)

- **Metamodel:** `Effect { target: StatePath, operator: SET | ADD, value: Expression }` (one class, no "exactly one of `value`/`append`" rule).
- **Notation:** one line per effect: `learner.solution = $output.solution`, `course.gallery += $output.solution`. `+=` adds an element or a set to a set.

```yaml
# v4                                                   # v5
effects:                                               effects:
  - { target: learner.solution, value: "$output.s" }     - learner.solution = $output.s
  - { target: context.gallery, append: "$output.s" }     - course.gallery += $output.s
```

### S4. Performers: a role list (F4)

- **Sugar:** `performers: [TRAINER, LEARNER]` stands for `{ TRAINER: people(TRAINER), LEARNER: people(LEARNER) }`. The map form stays for any other binding. No default performers: an activity says who does it.

### S5. Time limits always stop (F5, F9)

- `duration` is the expected duration (planning and documentation). `timeout` is the limit: reaching it **always** stops the instance, which completes with what was handed in, and the flow goes on.
- `onTimeout` is needed only to do something on timeout (`do`) or to resume elsewhere (`jumpTo`). `onTimeout: {}` disappears.
- The same word is used for every time limit: `timeout` on an activity, on a `choice` block (v4 `after`, with `default`), and in a `forEach` block's `completion` (v4 `completion.deadline`, now `completion.timeout`).
- *Behavioural change only for models that set `duration.max` without `onTimeout`* (none of the six): in v4 such a limit did nothing.

### S6. Update steps are a node of their own (F6)

- **Metamodel:** `UpdateStep extends FlowNode { effects }`. `Activity` always has performers or agents (or `invokes`, `calls`, `adaptive`). The "plain activity with no performers, no agents, no type, no outputs" rule goes.
- **Notation:** `- update: next-session` followed by `effects:`.

### S7. `if` blocks (F7)

- **Metamodel:** `IfBlock { condition, then: Sequence, else: Sequence }`; `DecisionBranch` goes. A many-way decision is an `if` in an `else`, which keeps first-match semantics without an "else is last" rule.
- **Notation:** `- if: <condition>` with `then:` and optional `else:`.

```yaml
- if: avg(l in people(LEARNER) | l.lastScore) < 0.6
  then:
    - activity: recap
      ...
```

### S8. Labelled branches for `parallel` and `choice` (F8, F10)

- **Metamodel:** one `Branch { label, sequence }` class, used by `ParallelBlock` and `ChoiceBlock` (v4 `ExclusiveBlock`).
- **Notation:** a map from label to sequence. The label documents a parallel branch and is the option shown to people in a choice. No more `- -` nesting, and `then` keeps a single meaning.

```yaml
- parallel:
    learners write cases:
      - activity: draft-cases ...
    trainer prepares rubric:
      - activity: prepare-rubric ...

- choice:
    Study a worked example first:
      - activity: worked-example ...
    Go straight to the exercise: []
  by: learner
  timeout: 5min
  default: Go straight to the exercise
```

### S9. One word per concept (F9)

| Concept | v4 | v5 |
| --- | --- | --- |
| goals something works towards | `interface.goals`, `Activity.contributes`, `EducationalResource.covers`, `adaptive.goals` | `goals` everywhere. An adaptive activity's fragment works towards the activity's `goals` |
| stop condition of a loop | `repeat.until`, `adaptive.exitCondition` | `until` |
| time limit | `duration.max`, `exclusive.after`, `completion.deadline` | `timeout` |
| model processes | `process:` or `processes:` | `processes:` |
| prerequisite failure variable | `$missing` with `onPrerequisiteFailed` | `$unmet` with `onUnmet` |

### S10. Flatter metamodel (F13)

- `ProcessInterface` is folded into `Process`: `roles`, `goals`, `strategies`, `inputs`, `outputs` are written directly under the process. Role cardinalities get a short form: `TRAINER: 1`, `LEARNER: 2..*`, `OBSERVER: 0..2`.
- `Predicate`, `ValueExpr` and `BindingExpr` collapse into `Expression`; each attribute states its expected type.
- `ProcessDefinition.origin` moves to the runtime model (a generated fragment is a runtime record).
- `AttributeDef` / `OutputDef` become `Attribute` / `Output`.

### S11. Kept as they are

Concepts that were considered and kept, because each is the one way to say its thing: `repeat` blocks; handler retries (`jumpTo` the activity itself) for retrying after a failure; `exhausted: FAIL | SKIP | PROCEED`; `requires` if and only if `onUnmet` (a prerequisite with no handler would become a second way of writing `if`); `calls` / `adaptive` / `invokes`; artifacts and `previous`; `ensure`; `concurrency` and `orderBy`; provided attributes; the `@` marker inside expressions.

---

## 3. Names

Renames, in the metamodel and the notation. Enumerations keep capital literals.

| v4 | v5 | Why |
| --- | --- | --- |
| `context`, `contextAttributes` | `course` | "context" means many things in education; this is the state shared by one run of the root process (a course, a workshop) |
| `stateSchema: { learnerAttributes, groupAttributes, contextAttributes }` | `state: { learner, group, course }` | the scope names are the roots used in expressions (`learner.x`, `group.x`, `course.x`) |
| `documentation` | `description` | shorter, usual word |
| `ProcessDefinition` | `Process` | there is no other kind of process in the metamodel; instances are in the runtime model |
| `interface: { people: ... }` | `roles:` under the process | the key says what it holds (people per role) |
| `TimerEvent`, `timer:` | `Wait`, `wait:` | reads as an instruction in a sequence; there are no events in the language |
| `DecisionBlock`, `decision:` | `IfBlock`, `if:` | S7 |
| `ExclusiveBlock`, `exclusive:` | `ChoiceBlock`, `choice:` | a `decision` is exclusive too; the block is a choice made by a person |
| `ExclusiveBranch.option` + `then` | `Branch.label` (map key) | S8 |
| `exclusive.after` | `choice.timeout` | S5 |
| handler `then` | `jumpTo` | `then` was a list in blocks and one node id here (evaluation H6); the spec already calls it a jump |
| `prerequisites` | `requires` | shorter, reads as a sentence: "requires: ..." |
| `Prerequisite.condition` | `Prerequisite.if` | the key used for every other condition (`if` blocks); see §6, D3 |
| `onPrerequisiteFailed`, `$missing` | `onUnmet`, `$unmet` | shorter; the variable and the handler share the word |
| `duration: { expected, max }` | `duration`, `timeout` | S5 |
| `completion.deadline` | `completion.timeout` | S5 |
| `Tool`, `tools:` (model, agent profile) | `Service`, `services:` | `TOOL` is also an educational resource type (software for people); a service is called by the engine or an agent |
| `Activity.input` | `Activity.with` | `input` vs `inputs` differed by one letter and meant different things (arguments vs parameters) |
| `OutputDef.set` | `Output.given` | `set` now names the effect operator; these are the attributes the model gives, not the performers |
| `Activity.contributes`, `Resource.covers`, `adaptive.goals` | `goals` | S9 |
| `adaptive.exitCondition` | `adaptive.until` | S9 |
| `ETaskType`, constraints `taskTypes`, `requiredTaskTypes`, `lastTaskType` | `EActivityType`, `types`, `requiredTypes`, `lastType` | the attribute is `Activity.type`; "task" appeared nowhere else |
| `LearningGoal`, `PedagogicalStrategy` | `Goal`, `Strategy` | match the YAML keys `goals`, `strategies` |
| `AttributeDef`, `OutputDef` | `Attribute`, `Output` | S10 |
| `EducationalResource.estimatedDuration` | `duration` | same word as on activities |
| `Effect { target, value \| append }` | `Effect { target, operator, value }`, written `=` / `+=` | S3 |
| binder `b(x in S : body)` | `b(x in S where p)` for `all`, `any`, `count`, `filter`; `b(e for x in S)` for `collect`, `avg` | S2 |
| `T?` | `T \| null` (notation), `optional` (metamodel) | S2 |

Kept, after review: `learner` and `group` (the element of a `forEach`, whatever role it plays: the domain word wins over a neutral `each`); `performers`; `agents` (the YAML key for agent profiles); `uses`; `artifactTypes`; `maxAttempts`, `maxIterations`; `concurrency`, `orderBy`; `provided`; `exhausted`; `ensure`; `authors`; `previous`.

---

## 4. Document split

v4 has one spec (guide + expressions + rules + metamodel) and one execution-semantics document. v5 has four documents, each normative for one level, plus an index:

| File | Content | Normative for |
| --- | --- | --- |
| [README.md](README.md) | what LPMN is, reading paths per audience, changes from v4 and migration | — |
| [lpmn-metamodel.md](lpmn-metamodel.md) | requirements and principles; every class of the abstract syntax, by package, with the concept it stands for; the type system; the well-formedness rules (validation), attached to the classes | structure: what a valid model is |
| [lpmn-notation.md](lpmn-notation.md) | the YAML notation construct by construct with examples; every piece of sugar and its expansion; a modeling guide (which construct to use when); a complete example; a one-page quick reference | concrete syntax |
| [lpmn-expressions.md](lpmn-expressions.md) | the expression language: grammar, types and operators, roots, navigation and variables, functions and binders, null rules, state paths, effect lines (added after the first split, so that the sublanguage used inside every model has one home for parsers, type checkers and generators) | expressions |
| [lpmn-runtime.md](lpmn-runtime.md) | runtime model (instances, runs, state, artifacts, log); execution semantics of every construct (instances and runs, completion, effects, handlers and what a handled instance keeps, choices, iterations, adaptation lifecycle, resources); mapping to Coloured Petri Nets | behaviour |

Rule for overlap: each fact is stated normatively in one document; the others link to it. The notation's modeling guide explains behaviour informally and links to the runtime document.

Also in v5:

- `docs/examples/SCN01-lpmn.yaml` … `SCN06-lpmn.yaml`: the six v4 models rewritten in the v5 notation, same behaviour.
- `src/tools/check_v5.py`: structural checker for the v5 notation (node kinds, sugar expansion, jumps, effect targets, roles, calls), which also reports v4 keys with their v5 replacement.

---

## 5. Work order

1. Metamodel document (S1, S3, S6, S7, S8, S10 and the renames fix the classes).
2. Notation document (S2, S3, S4, S8, sugar table, guide, expressions).
3. Runtime document (S5 behaviour, renames in the runtime classes and the CPN mapping).
4. README with the change list and the migration rules.
5. Examples, rewritten and checked with the new checker.

---

## 6. Decisions

| # | Question | Decided |
| --- | --- | --- |
| D1 | Name of the shared state root (v4 `context`) | `course` |
| D2 | Binder syntax | `where` for predicate binders, `for` for value binders: `count(l in people(LEARNER) where l.score < 0.6)`, `avg(l.score for l in people(LEARNER))` |
| D3 | Prerequisite shape | `requires: [ { if: <condition>, goal: G1 } ]`, and a plain condition when there is no goal |
| D4 | `timeout` always stops (S5) | yes |
| D5 | S3 (effects as `=` / `+=`), S7 (`if` blocks), S8 (labelled branches) | accepted |
