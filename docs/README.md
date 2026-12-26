# LPMN draft 5

LPMN (Learning Process Modeling Notation) models learning processes (courses, workshops, exercises, assessments), in person, online or blended, with Coloured Petri Nets as the basis for execution and simulation.

Draft 5 makes draft 4.5 simpler to read and write, with one way to say each thing, splits the specification by level, and makes the metamodel directly implementable in Jjodel. Models express the same things and execute the same way, except for the one change to time limits noted below.

## Documents

| Document | What it defines | Read it if you |
| --- | --- | --- |
| [lpmn-metamodel.md](lpmn-metamodel.md) | the concepts, the classes of the abstract syntax, the types and the validation rules | want to know what the language means, or build tools |
| [lpmn-notation.md](lpmn-notation.md) | the YAML notation, the shorthands and what they stand for, a modeling guide and a quick reference | write models |
| [lpmn-expressions.md](lpmn-expressions.md) | the expression language: grammar, types, roots and variables, functions and binders, null rules, state paths and effect lines | write conditions, bindings and effects, or build a parser or type checker |
| [lpmn-runtime.md](lpmn-runtime.md) | the runtime model, the execution semantics of every construct, the mapping to Coloured Petri Nets | build engines, simulators or verifiers |
| [lpmn-api.md](lpmn-api.md) | the APIs and interfaces of an engine: work items, commands, events, the gateway, the engine configuration and the deployment rules | build an engine, or want to connect an engine to an LMS, an agent or alm |
| [lpmn-adapters.md](lpmn-adapters.md) | how to write an adapter with the Python client: an AI grader, an LMS and a records system; and the messages, for other languages. Not normative | want to connect a system to an engine |
| [lpmn-engine-library.md](lpmn-engine-library.md) | how to run courses inside a Python program, without a server: the local engine, `CourseApi` for programs with their own storage, and reading models. Not normative | want to run or test courses from Python |
| [lpmn-engine-internals.md](lpmn-engine-internals.md) | the modules inside the Python engine: `Engine`, its records, expressions and types. Not normative | want to change the engine |
| [simplification-plan.md](old/simplification-plan.md) | the analysis of draft 4 and the decisions behind draft 5 | want to know why |
| [examples/](examples/) | the six Rennes scenarios (SCN01–SCN06) in the v5 notation | want complete models |
| [jjodel/](../jjodel/) | the metamodel as a Jjodel JjScript and the structural rules as JjEL validation rules | want to edit or validate models in Jjodel |
| [src/tools/check_v5.py](../src/tools/check_v5.py) | checks models against every rule of metamodel §12: `uv run python src/tools/check_v5.py docs/examples/*.yaml`, from the repository root | write models |
| [src/engine/](../src/engine/) | an engine that executes models, with an HTTP API and a trainer console, and a simulator for the six scenarios | want to run models, or build an engine |

**First read for authors:** notation §2 (an example), §10 (which construct to use), §11 (quick reference); then the expression language §1 (at a glance).

## Changes from draft 4

| # | Change | v4 | v5 |
| --- | --- | --- | --- |
| 1 | **One repetition concept.** Only `ForEachBlock` has `forEach`, `concurrency`, `orderBy`, `completion`; on an activity they are notation shorthand | both `Activity` and `ForEachBlock`; a warning for single-activity blocks | `forEach` on an activity or update step = a block around it |
| 2 | **Unquoted expressions.** Binders without `:`; optional types without `?` | `"count(l in S : p)"`, `"Real?"` | `count(l in S where p)`, `avg(e for l in S)`, `Real \| null` |
| 3 | **Effects as assignments** | `{ target: p, value: "e" }`, `{ target: p, append: "e" }` | `p = e`, `p += e` |
| 4 | **Role-list performers** | `{ TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)" }` | `[TRAINER, LEARNER]` |
| 5 | **Time limits always stop.** `timeout` stops the instance, which completes with what was handed in; `onTimeout` only adds `do` / `jumpTo`. *Behavioural change* for v4 models with `duration.max` and no `onTimeout` (none of the six scenarios) | `duration: { expected, max }`, `onTimeout: {}` | `duration`, `timeout` |
| 6 | **Explicit update steps** | an activity with no performers and no agents | `update: <name>` |
| 7 | **`if` blocks** | `decision: [ { if, then }, { else } ]` | `if:`, `then:`, `else:`; many-way = `if` in `else` |
| 8 | **Labelled branches** | `parallel: [[...], [...]]`; `exclusive: [ { option, then } ]` | `parallel:` / `choice:` map from label to sequence |
| 9 | **One word per concept**: `goals`, `until`, `timeout`, `processes` | `contributes`, `covers`, `adaptive.goals`; `exitCondition`; `duration.max`, `after`, `deadline`; `process:` or `processes:` | see the rename table |
| 10 | **Flatter metamodel** | `ProcessInterface`, `DecisionBranch`, `ExclusiveBranch`, `Predicate`/`ValueExpr`/`BindingExpr`, `ProcessDefinition.origin` | folded into `Process`, `IfBlock`, `Branch`, `Expression`; `origin` is runtime |
| 11 | **Four documents** | spec (guide, expressions, rules, metamodel) + execution semantics | metamodel, notation, expression language, runtime |
| 12 | **Jjodel-compatible** metamodel: an element's name is its identity and its Jjodel instance name; names are identifiers unique in the model; expressions and state paths are primitive values; no maps; no reserved names (metamodel §2.1) | `id` (unique per kind or process) and `name` (free text); kebab-case ids; `Expression` class; `Map<K, V>` | `name` (unique in the model) and `title`; camelCase / `_` names; `activityType`, `dataType`, `defaultValue`, `arguments`, … in the metamodel, same YAML keys |
| 13 | **Leaner agent profiles and resources.** An agent profile has only `capabilities`, descriptive labels: an agent sees the state of the work it is assigned to, and changes it only through outputs and effects; educational resources lose their goals and difficulty, which had no effect on execution | agent `tools`, `reads`, `writes`; resource `covers`, `difficulty` | agent `capabilities` |
| 14 | **State passed to a generator.** `adaptive.reads` lists the state paths a fragment generator receives; without it, all the activity sees | `reads` of the generator's profile | `adaptive: { reads: [...] }` |

## Migrating a draft-4 model

The rewrite is mechanical. Apply in order:

| v4 | v5 |
| --- | --- |
| `process: x` + body at top level, or `processes:` | always `processes: [ { process: x, ... } ]` |
| `interface: { people, goals, strategies, inputs, outputs }` | the same keys directly under the process; `people` becomes `roles` |
| `{ min: 1, max: 1 }`, `{ min: 2 }`, `{ min: 0, max: 2 }` | `1`, `2..*`, `0..2` |
| `stateSchema: { learnerAttributes, groupAttributes, contextAttributes }` | `state: { member, group, course }` |
| `context.x` in expressions and paths | `course.x` |
| `learner.x` in expressions and paths, `learner` as the element of a run over people | `member.x`, `member` |
| `documentation:` | `description:` |
| `type: "T?"` | `type: T \| null` (an optional attribute without `default` defaults to `null`) |
| `tools:` (model) | `services:` |
| agent profile `tools`, `reads`, `writes` | remove them; describe the agent with `capabilities`. The `reads` of a generator go in `adaptive.reads` |
| `input:` on an activity | `with:` |
| `performers: { R1: "people(R1)", ... }` where every role is `people(R)` | `performers: [R1, ...]` |
| `duration: { expected: a, max: b }` | `duration: a`, `timeout: b` |
| `onTimeout: {}` | remove it (the timeout stops the instance) |
| `prerequisites: [ { condition: c, goal: g } ]` | `requires: [ { if: c, goal: g } ]`; without a goal: `requires: [ c ]` |
| `onPrerequisiteFailed`, `$missing` | `onUnmet`, `$unmet` |
| handler `then: x` | `jumpTo: x` |
| `contributes: [...]` | `goals: [...]` |
| resource `covers`, `difficulty` | remove them |
| resource `estimatedDuration` | `duration` |
| `adaptive: { goals: g, exitCondition: c, ... }` | `goals: g` on the activity; `adaptive: { until: c, ... }` |
| constraints `taskTypes`, `requiredTaskTypes`, `lastTaskType` | `types`, `requiredTypes`, `lastType` |
| output `set: { ... }` | `given: { ... }` |
| `effects: [ { target: p, value: e } ]` / `append: e` | `effects: [ p = e ]` / `p += e` |
| binders `all/any/count/filter(x in S : p)` | `all/any/count/filter(x in S where p)` |
| binders `collect/avg(x in S : e)` | `collect/avg(e for x in S)` |
| an activity with no performers, agents, `calls`, `adaptive` or `invokes` | `update: <name>` with its `effects` (and `forEach`) |
| `timer: x` | `wait: x` |
| `decision: [ { if: c, then: A }, { else: B } ]` | `if: c`, `then: A`, `else: B`; more `if` branches nest in `else` |
| `parallel: [ A, B ]` | `parallel: { <label A>: A, <label B>: B }` |
| `exclusive: [ { option: o, then: A } ]`, `after`, `default` | `choice: { o: A }`, `timeout`, `default` |
| `completion: { deadline: d }` | `completion: { timeout: d }` |
| `repeat: { until: c, maxIterations: n }` + `sequence: A` | `repeat: A`, `until: c`, `maxIterations: n` |
| quoted expressions | unquoted, except inside `{ }` / `[ ]` when they contain `,` `[` `]` `{` `}` |
| `id: x` and `name: "text"` on elements and blocks | `name: x` and `title: "text"` (attributes keep `name`) |
| kebab-case and dotted ids: `peer-review`, `G-justify`, `sql.select`, `@sql.select` | identifiers: `peerReview`, `G_justify`, `sql_select`, `@sql_select` |
| names repeated across kinds or scopes (an output named like a state attribute, two outputs or artifact attributes with the same name) | distinct names: names are unique in the model |
| output `given: { previous: x }` | `previous: x` on the output |
| an adaptive activity with `fallback` and `outputs` | no `outputs` on the activity: they are the fallback process's |
