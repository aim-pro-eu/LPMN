# Learning Process Modeling Language — Specification (draft 2)

A BPMN-like language for modeling learning processes (courses, workshops, exercises, assessments), in person, online or blended. Coloured Petri Nets (CPN) are the backbone for execution and simulation.

**Status:** second working draft, Dec 2026. Draft 1 is [learning-process-language-spec.md](../v1/learning-process-language-spec.md). What changed is listed in [Appendix B](#appendix-b-changes-from-draft-1).

**Audience.** This document is for people who write models: course designers, trainers, and generators of adaptive fragments. Read §2 for a first example and §3 for each concept. The class listings are in [Appendix A](#appendix-a-metamodel), for tool builders. How models execute (runtime model, CPN mapping) is in [LPMN Execution Semantics](lpmn-execution-semantics.md).

---

## Contents

1. [Overview](#1-overview)
2. [A first example](#2-a-first-example)
3. [Language guide](#3-language-guide)
4. [Expression language](#4-expression-language)
5. [Validation rules](#5-validation-rules)
6. [Open decisions](#6-open-decisions)
- [Appendix A. Metamodel](#appendix-a-metamodel)
- [Appendix B. Changes from draft 1](#appendix-b-changes-from-draft-1)

---

## 1. Overview

### 1.1 Requirements

| # | Requirement | Main constructs |
| --- | --- | --- |
| R1 | **Hierarchy**: an activity can be detailed in a linked diagram | `calls` (§3.3), process interface (§3.2) |
| R2 | **Real-time adaptation**: abstract activities defined by goals, constraints and prerequisites, realised at runtime. A failed prerequisite triggers a remediation path that may rejoin the main flow at a different point | `adaptive` (§3.9), prerequisites and handlers (§3.8) |
| R3 | **Roles and participants**: who does what. TRAINER and LEARNER are interchangeable among people. Software agents are not roles: an activity declares which agents it needs | `performers`, `mode` (§3.4), `agents` (§3.5) |
| R4 | **Tools and resources**: educational resources linked to activities, external tools declared in advance | `resources`, `tools`, `invokes` (§3.10) |

### 1.2 Three levels

1. **Notation** (concrete syntax): a YAML-based text format, used throughout this document. A graphical notation may follow (open decision 4).
2. **Metamodel** (abstract syntax): the concepts and their relations, listed in [Appendix A](#appendix-a-metamodel). YAML keys are the metamodel's attribute names.
3. **Semantics**: every construct translates to CPN. The runtime model and the CPN mapping are in [LPMN Execution Semantics](lpmn-execution-semantics.md). Authors do not need it to write models.

### 1.3 Principles

- **Every construct has a CPN translation.** Constructs that cannot be compiled ahead of time (adaptive activities) have a fixed CPN interface whose content is bound at runtime.
- **One contract for authors and generators.** Fragments generated at runtime are written in the same language and go through the same compiler and validator as hand-written diagrams.
- **Pure expressions.** Conditions, prerequisites and bindings never change state. State changes only through an activity's `effects`.
- **Small marking.** Only what is needed to decide *what can happen next* becomes a CPN token. History and details are engine-side records.

### 1.4 Terminology

- **Role**: a responsibility in a given activity (`TRAINER` or `LEARNER`). **Participant**: who someone is, a person or a software agent. A role is never an attribute of a participant.
- **Instance**: one execution of an activity. A per-learner activity has one instance per learner.
- **Remediation**: the recovery path taken when prerequisites fail.
- **Fragment**: a process generated at runtime by an adaptive activity.

---

## 2. A first example

An introductory SQL course: a lecture, personalised practice, automatic grading, a peer review and a final discussion.

```yaml
model: sql-course
competences:
  - { id: sql.tables }
  - { id: sql.select }
goals:
  - { id: G-tables, competence: @sql.tables, targetLevel: 0.5 }
  - { id: G1,       competence: @sql.select, targetLevel: 0.7 }
strategies:
  - { id: worked-examples, name: "Worked examples" }
  - { id: peer-learning,   name: "Peer learning" }
stateSchema:
  learnerAttributes:
    - { name: lastScore, type: Real?, default: null }
agents:
  - id: tutor-sql
    tools: [@sql-sandbox]
    reads: [learner.mastery]
  - id: valutatore
    writes: [learner.mastery, learner.lastScore]
tools:
  - id: sql-sandbox
    inputs:  [ { name: query,  type: String } ]
    outputs: [ { name: result, type: String } ]
resources:
  - { id: slides-select, type: SLIDES, uri: "https://example.org/sql/select.pdf", covers: [@G1] }

process: intro-sql
interface:
  trainers: { min: 1, max: 1 }
  learners: { min: 2 }
  goals: [@G1]
  strategies: [@worked-examples, @peer-learning]
nodes:
  - activity: spiegazione
    type: LECTURE
    modality: IN_PERSON
    mode: SHARED
    performers: { TRAINER: "$process.trainers", LEARNER: "$process.learners" }
    resources: [@slides-select]

  - activity: pratica
    adaptive:
      goals: [@G1]
      constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC],
                     strategies: [@worked-examples] }
      generator: @tutor-sql
      maxIterations: 2                     # exitCondition defaults to reached(@G1)
      fallback: @pratica-standard          # a hand-written process, not shown
    prerequisites:
      - { condition: "mastery(@sql.tables) >= 0.5", goal: @G-tables }
    mode: PER_PARTICIPANT
    completion: { kind: PERCENT, value: "0.8" }
    performers: { LEARNER: "$process.learners" }
    agents: [@tutor-sql]
    tools: [@sql-sandbox]
    onPrerequisiteFailed:
      do: { adaptive: { goals: "goals($missing)", generator: @tutor-sql } }
      then: @pratica                       # back to pratica, which checks the prerequisite again
      maxAttempts: 2

  - activity: valutazione
    type: ASSESSMENT
    mode: PER_PARTICIPANT                  # completion defaults to ALL
    agents: [@valutatore]                  # no performers: the agent does the task
    outputs: [ { name: score, type: Real } ]
    effects:
      - { target: learner.lastScore, value: "$output.score" }
      - { target: "learner.mastery[@sql.select]",
          value: "max(learner.mastery[@sql.select], $output.score)" }

  - activity: peer-review
    type: FEEDBACK
    mode: PER_PARTICIPANT
    performers:
      LEARNER: "$self"
      TRAINER: "peer($self)"               # the peer reviews: a learner acting as TRAINER

  - activity: discussione-finale
    type: DISCUSSION
    modality: IN_PERSON
    mode: SHARED
    performers: { TRAINER: "$process.trainers", LEARNER: "$process.learners" }
```

**Notation conventions.** The text format is illustrative until open decision 4 is settled.

- Keys are the attribute names of the metamodel (Appendix A). Optional attributes can be left out.
- A node starts with its kind and id: `activity: pratica`. Gateways and timers are written the same way (`decision:`, `parallel:`, `timer:`).
- When a process has no `flows`, its nodes run in the order written, between an implicit start and end event.
- `@id` refers to another element of the model. Expressions (§4) are quoted strings.

**What the example shows.**

| Activity | Shows |
| --- | --- |
| `spiegazione` | a plain activity with everyone together (`SHARED`) and a resource (§3.3, §3.4, §3.10) |
| `pratica` | an adaptive activity, run once per learner, with an AI tutor available, a prerequisite and a remediation (§3.5, §3.8, §3.9) |
| `valutazione` | an activity done by an agent alone, whose output updates the learner model (§3.5, §3.7) |
| `peer-review` | a learner acting as `TRAINER` for a peer (§3.4) |

---

## 3. Language guide

Each section explains one concept with its YAML form. The full list of attributes is in Appendix A.

### 3.1 Model

A model is one file. It declares once everything its processes share:

| Key | Content | See |
| --- | --- | --- |
| `competences` | what can be learned, optionally in a hierarchy (`parent`) | §3.7 |
| `goals` | a target mastery level for a competence | §3.7 |
| `strategies` | pedagogical strategies that processes can implement | §3.7 |
| `stateSchema` | the variables kept per learner and for the whole course | §3.7 |
| `agents` | agent profiles | §3.5 |
| `tools`, `resources` | external tools and learning material, rooms, labs | §3.10 |
| `process` | one block per process | §3.2 |

### 3.2 Processes

```yaml
process: intro-sql
interface:
  trainers: { min: 1, max: 1 }
  learners: { min: 2 }
  goals: [@G1]                  # goals the process works towards
  strategies: [@worked-examples] # pedagogical strategies it implements to reach them
nodes: [ ... ]
flows: [ ... ]                  # optional: without flows, nodes run in order
```

- **People.** The people of a process are its **trainers** and its **learners**, available in expressions as `$process.trainers` and `$process.learners`. The interface says how many of each the process needs. For the root process they are set when it is started. For a process run by an activity (`calls` or `adaptive`), they are that activity's `TRAINER` and `LEARNER` performers.
- **Goals and strategies.** The interface states which goals the process works towards and which pedagogical strategies it implements to reach them (§3.7).
- **Nodes** are activities (§3.3), gateways and events (§3.6).
- **Single entry and exit.** Every process has exactly one start and one end event. This keeps processes composable and easy to validate.
- **Lanes** (optional) group the activities of one role in the diagram. They have no effect on execution.

### 3.3 Activities

An activity is a step that people, agents or a tool carry out. Its `type` says what is done: `LECTURE`, `STUDY`, `EXERCISE`, `ASSESSMENT`, `DISCUSSION`, `TRAINER_FEEDBACK`, `FEEDBACK`, `APPROVAL` or `GROUP_FORMATION`. At most one of three keys says how its content is defined:

| Key | Meaning | Example |
| --- | --- | --- |
| none | plain activity, done by its performers and/or agents | lecture, exercise, grading |
| `calls: @process` | runs another process, which details it (hierarchy) | a workshop detailed in its own diagram |
| `adaptive: { ... }` | its content is generated at runtime from goals and constraints (§3.9) | personalised practice |
| `invokes: { tool, input }` | the process calls a tool itself, with no performers (§3.10) | export grades to the LMS |

`type` can be left out with `calls` or `adaptive`, since the called or generated process may contain several kinds of activity.

The other keys of an activity:

| Key | Meaning | See |
| --- | --- | --- |
| `performers`, `mode`, `completion` | who takes part, how many instances run, when the activity is done | §3.4 |
| `agents` | the agents the activity needs | §3.5 |
| `modality` | `IN_PERSON`, `ONLINE_SYNC` or `ONLINE_ASYNC` | |
| `duration` | `expected` and `max` duration | §3.8 for `max` |
| `prerequisites`, `onPrerequisiteFailed` | what must hold before starting, and what to do if it does not | §3.8 |
| `onTimeout`, `onError` | what to do when `duration.max` is reached or an error occurs | §3.8 |
| `outputs`, `effects` | named results, and how they change the state | §3.7 |
| `contributes` | goals the activity works towards, with an optional expected mastery gain | |
| `resources`, `tools` | material and tools used | §3.10 |

`ASSESSMENT` and `TRAINER_FEEDBACK` activities are where the system **measures** learners and updates their learner models or the context, so they are usually followed by a decision.

### 3.4 Who takes part

- **Role**: `TRAINER` or `LEARNER`, the responsibility a person has in a given activity. The two are interchangeable across activities: a learner can be the `TRAINER` of a peer review.
- **Performers** map each role to a binding expression (§4), resolved at runtime to a set of people:

```yaml
performers: { TRAINER: "$process.trainers", LEARNER: "$process.learners" }
performers: { LEARNER: "filter(l in $process.learners : l.mastery[@sql.select] < 0.5)" }
```

A person plays at most one role in a single activity instance. Software agents are not performers: see §3.5.

**Execution modes.** `mode` says how many instances of the activity run:

| Mode | Instances | Example |
| --- | --- | --- |
| `SINGLE` | one, with one performer | trainer prepares material |
| `PER_PARTICIPANT` | one per learner (`$self` is that learner) | same exercise assigned to everyone |
| `PER_GROUP` | one per group (`$group` is that group) | group project |
| `SHARED` | one, with everyone | plenary discussion |

**Completion.** A `PER_PARTICIPANT` or `PER_GROUP` activity completes according to `completion`:

| `kind` | The activity completes when |
| --- | --- |
| `ALL` (default) | every instance has completed |
| `AT_LEAST` | `value` instances have completed |
| `PERCENT` | the fraction `value` of instances has completed |
| `DEADLINE` | `value` time has passed since the start; unfinished instances are cancelled |

**Different people doing different things** is modeled with a parallel split whose branches have different performers, message flows for hand-offs (learner submits, trainer reviews), and a parallel join to synchronise. Groups are formed by an explicit `GROUP_FORMATION` activity, often done by an agent, that writes `context.groups`.

### 3.5 Agents

Software agents (an AI tutor, a grader, a fragment generator) are declared once as **agent profiles**:

```yaml
agents:
  - id: tutor-sql
    tools: [@sql-sandbox]                       # tools the agent may call
    reads: [learner.mastery]                    # state it may read
  - id: valutatore
    writes: [learner.mastery, learner.lastScore]  # state it may write (implies read)
```

An activity lists the agents it needs in `agents`. The language does not model how agents interact with each other or with people: that is up to the agents and the engine.

- **People and agents**: the performers do the activity, and the agents are available to them (e.g. an AI tutor during an exercise).
- **Agents only**: with no `performers`, the agents do the activity (e.g. grading, group formation).
- **Fragment generation**: the agent named in `adaptive.generator` generates fragments (§3.9). It does not need to be in `agents`.

At runtime the engine assigns one available agent of each listed profile to each activity instance. How many activities one agent can serve at once is engine configuration.

**Access.** `reads` and `writes` list state paths (§4.7). A path covers everything below it: `learner.mastery` covers `learner.mastery[@sql.select]`. `learner.*` paths apply only to the learners of the instances the agent is assigned to (or generates a fragment for). `context.*` paths apply to the shared context.

Good practice:

- **Human in the loop**: high-stakes decisions (final grades, progression) can be followed by an `APPROVAL` activity for the `TRAINER`.
- **Traceability**: every state change made by an agent is logged with the agent's id.

### 3.6 Flow: gateways, events and flows

**Sequence flows** connect nodes. A flow leaving a decision has a `condition` and an `order`.

**Gateways.** There are two, each used both to split and to join:

| Gateway | Split (one incoming, several outgoing flows) | Join (several incoming, one outgoing flow) |
| --- | --- | --- |
| `decision` | conditions are checked in `order`, and the first true one is taken. If none is true, `defaultFlow` is taken | continue as soon as one branch arrives |
| `parallel` | all branches start | wait until all branches arrive |

To run "every branch whose condition holds", use a parallel split and start each branch with a decision, or with an activity whose prerequisites skip it when not needed.

```yaml
- decision: after-test
  defaultFlow: @to-recap
flows:
  - { id: to-advanced, source: @after-test, target: @advanced, order: 1,
      condition: "learner.lastScore >= 0.8" }
  - { id: to-recap,    source: @after-test, target: @recap }
```

**Events.** Besides the start and end events there is only the **timer**, which waits in the flow: `after` a duration, or until a time `at`.

```yaml
- timer: one-week-later
  after: 7d
```

What can go wrong *during* an activity is handled by the activity's handlers (§3.8), not by events.

**Message flows** connect activities or lanes for hand-offs between people, such as a submission and its review.

### 3.7 State and knowledge

**Competences and goals.** A competence is something that can be learned. A goal sets a target mastery level, in [0, 1], for one competence, with an optional Bloom level. Mastery per competence is built into every learner model.

**Pedagogical strategies.** A strategy is a named teaching approach, such as worked examples, peer learning or flipped classroom. It is declared once in the model, with an id, a name and an optional description, and has no attributes of its own. A process lists in its interface the strategies it implements to reach its goals:

```yaml
strategies:
  - { id: worked-examples, name: "Worked examples", documentation: "Learners study solved problems before solving their own" }
```

Strategies do not change how a process runs. They tell authors, reviewers and generators how the process is meant to teach, and they can restrict generated fragments (§3.9).

**State schema.** It declares the other variables: per-learner attributes (one copy per learner) and context attributes (one shared copy). Each has a name, a type and an optional default.

```yaml
stateSchema:
  learnerAttributes:
    - { name: preferredModality, type: EModality,     default: ONLINE_ASYNC }
    - { name: attempts,          type: Int,           default: 0 }
    - { name: lastScore,         type: Real?,         default: null }
    - { name: completed,         type: Set<Activity>, default: [] }
  contextAttributes:
    - { name: remainingTime,     type: Duration }
    - { name: groups,            type: Set<Group>,    default: [] }
    - { name: labAvailable,      type: Bool,          default: true }
```

Declaring the state explicitly lets the validator catch typos and type errors, gives the CPN translation its token types, tells generators exactly what they may read and write, and lets agents' `reads` and `writes` be checked.

**State paths** address a location in the state, for reading or writing (§4.7):

| Path | Meaning |
| --- | --- |
| `learner.mastery[@sql.select]` | current learner's mastery of `sql.select` |
| `learner.lastScore` | current learner's last score |
| `context.groups` | groups formed so far |

**Outputs and effects.** An activity's `outputs` are its named results, read as `$output.<name>`. Its `effects` are the only way to change state: each sets a `target` path to a `value` expression when the activity completes.

```yaml
outputs: [ { name: score, type: Real } ]
effects:
  - { target: learner.lastScore, value: "$output.score" }
```

In a `PER_GROUP` instance, an effect on `learner.*` applies to every member of the group.

**Prerequisites** are conditions that must hold for an activity to start, each optionally linked to the `goal` that satisfies it (§3.8).

### 3.8 Handlers and remediation

An activity has up to three handlers. Each says what to do (`do`, optional), then where the flow resumes (`then`):

```yaml
onPrerequisiteFailed:
  do: { adaptive: { goals: "goals($missing)" } }   # remediation
  then: @pratica                                   # back to the activity itself
  maxAttempts: 2                                   # default 1
```

| Handler | Runs when | If missing |
| --- | --- | --- |
| `onPrerequisiteFailed` | a prerequisite is false when the activity starts | not allowed: an activity has `prerequisites` if and only if it has `onPrerequisiteFailed` |
| `onTimeout` | `duration.max` is reached; the activity is cancelled | the activity keeps running |
| `onError` | a tool call fails or an expression error occurs (§4.6) | the activity fails, and so does its process instance |

**Where the flow resumes.** `then` is any node of the same process:

| `then` points to | Effect | Example |
| --- | --- | --- |
| the activity itself | it starts again and checks its prerequisites again | retry the exercise after remediation |
| the node after the activity | the flow continues as if the activity had completed | skip a timed-out discussion |
| any other node, earlier or later | the flow jumps there | back to the lecture, or forward to the final discussion |

Branches of any parallel block the jump leaves are cancelled. A jump may not enter a parallel block. In a `PER_PARTICIPANT` or `PER_GROUP` activity, `then` can only be the activity itself or the node after it, because the handler acts on one instance and not on the whole flow. When `maxAttempts` is used up, the activity fails, and so does its process instance.

**Remediation** is what `onPrerequisiteFailed` is for:

1. When an activity starts, its prerequisites are checked once per instance: for each learner (`$self`) in a `PER_PARTICIPANT` activity, for each group (`$group`) in a `PER_GROUP` activity, and once otherwise. If any fail, the handler runs for that instance, with the failed prerequisites in `$missing`.
2. `do` runs the remediation: a hand-written process (`calls`) or an adaptive activity with `goals: "goals($missing)"`, the goals linked to the failed prerequisites.
3. The flow resumes at `then`.

Only the instance that failed does the remediation. The other instances go on, and the activity completes according to its `completion`. Jumping forward is safe because every activity checks its own prerequisites: if the jump skipped something needed, the next check starts another remediation. `maxAttempts` prevents loops.

### 3.9 Adaptive activities

An adaptive activity is defined by goals and constraints. Its content, a **fragment**, is generated at runtime in this same language.

```yaml
adaptive:
  goals: [@G1]
  constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC] }
  generator: @tutor-sql
  maxIterations: 2
  fallback: @pratica-standard
```

| Key | Meaning | Default |
| --- | --- | --- |
| `goals` | goals the fragment must work towards: a list, or an expression such as `goals($missing)` | required |
| `constraints` | limits on the fragment (below) | no limits |
| `generator` | the agent profile that generates fragments, whatever technique it uses (rules, an LLM, or both) | the engine's default generator |
| `exitCondition` | when the activity is done | every goal in `goals` is reached |
| `maxIterations` | how many fragments may be generated in turn | 1 |
| `fallback` | a hand-written process used if generation fails | `onError` runs |

**Constraints.** Every key is optional, and an empty list means no restriction: `maxActivities`, `maxDuration`, `modalities` (allowed), `taskTypes` (allowed), `requiredTaskTypes` (must appear at least once), `lastTaskType` (e.g. `ASSESSMENT`), `agents` (that the fragment may use), `resources` (that the fragment may use) and `strategies` (that the fragment may implement: every strategy in the fragment's interface must be in this list).

**Lifecycle.** Activation → prerequisite check → generation → validation → execution → exit check. If the exit condition is false, a new fragment is generated, up to `maxIterations`. If generation or validation fails, or the exit condition is still false after the last iteration, `fallback` runs. Without a `fallback`, the activity's `onError` runs.

**Validation** of a fragment checks:

- every rule in §5;
- every constraint;
- `trainers` and `learners` numbers that the people of the generating instance meet (e.g. exactly one learner in a `PER_PARTICIPANT` instance);
- **soundness** (the fragment can always complete, and completes properly), checkable by state-space exploration because fragments are small.

### 3.10 Tools and resources

**Resources** are declared in the model and listed by the activities that use them (`resources: [@slides-select]`).

- An **educational resource** is material: a `type` (`DOCUMENT`, `SLIDES`, `VIDEO`, `DATASET`, `INTERACTIVE`, `LINK`), a `uri`, the goals it `covers`, and optionally difficulty, modality and estimated duration.
- A **physical resource** (`ROOM`, `LAB`, `DEVICE`, `OTHER`) has a `capacity`. It is reserved while the activity runs, one unit per activity instance: a lab with `capacity: 20` holds 20 learners of a `PER_PARTICIPANT` activity at once.

**Tools** are external services declared once in the model, with named `inputs` and `outputs`. They are used in three ways:

| Use | Declared in | Effect on state |
| --- | --- | --- |
| people use a tool during an activity (e.g. a SQL sandbox) | `Activity.tools` | none |
| agents use a tool | the agent profile's `tools` | none |
| the process calls a tool itself | `Activity.invokes` | the tool's outputs become the activity's `$output.<name>`, which its `effects` can write to state |

```yaml
- activity: export-grades
  invokes: { tool: @lms-export, input: { score: "learner.lastScore" } }
  mode: PER_PARTICIPANT
```

Tools never change learner or context state directly: only an activity's `effects` do. A failed call runs the activity's `onError`.

---

## 4. Expression language

A small language, **pure** (no side effects) and **always terminating**. Expressions become CPN guards, they must be safe for an LLM to generate, and they must be statically type-checkable. It contains only what models need: reading state, comparing, combining conditions, and a few functions over learners and sets.

### 4.1 At a glance

| Feature | Examples |
| --- | --- |
| Literals | `0.8`, `3`, `"text"`, `45min`, `1.5h`, `true`, `false`, `null`, `ONLINE_ASYNC`, `[@G1, @G2]` |
| State | `learner.attempts`, `learner.mastery[@sql.select]`, `context.labAvailable` |
| Variables | `$self`, `$group`, `$process.learners`, `$output.score`, `$attempt`, `$missing` |
| Model elements | `@sql.select`, `@G1` |
| Arithmetic | `+ - * /` |
| Comparison | `== != < <= > >= in` |
| Logic | `and or not` |
| Functions | `mastery(@c)`, `reached(@g)`, `completed(@a)`, `goals(s)`, `peer(h)`, `groupOf(h)`, `size(s)`, `round(x)`, `min(a, b)`, `max(a, b)`, `now()`, `elapsed(@a)` |
| Binders | `all`, `any`, `count`, `filter`, `avg`, e.g. `count(l in $process.learners : reached(@G1))` |

### 4.2 Grammar (W3C EBNF)

```ebnf
Expression      ::= OrExpr
OrExpr          ::= AndExpr ( 'or' AndExpr )*
AndExpr         ::= NotExpr ( 'and' NotExpr )*
NotExpr         ::= 'not' NotExpr
                  | Comparison

/* non-associative: "a < b < c" is a syntax error */
Comparison      ::= Additive ( CompOp Additive )?
CompOp          ::= '==' | '!=' | '<' | '<=' | '>' | '>=' | 'in'

Additive        ::= Multiplicative ( ( '+' | '-' ) Multiplicative )*
Multiplicative  ::= Postfix ( ( '*' | '/' ) Postfix )*
Postfix         ::= Primary ( '.' IDENT ( '[' ElementRef ']' )? )*   /* [ ] only after .mastery */

Primary         ::= Literal
                  | Root
                  | Variable
                  | ElementRef
                  | BinderCall
                  | Call
                  | '(' Expression ')'

Root            ::= 'learner' | 'context'
Variable        ::= '$' IDENT
ElementRef      ::= '@' REF_NAME

Call            ::= IDENT '(' ( Expression ( ',' Expression )* )? ')'
BinderCall      ::= Binder '(' IDENT 'in' Expression ':' Expression ')'
Binder          ::= 'all' | 'any' | 'count' | 'filter' | 'avg'

Literal         ::= NUMBER | STRING | DURATION
                  | 'true' | 'false' | 'null'
                  | CONST_NAME                    /* enum constant, e.g. ONLINE_ASYNC */
                  | SetLiteral
SetLiteral      ::= '[' ( Expression ( ',' Expression )* )? ']'

/* ---- StatePath: writable locations only ---- */
StatePath       ::= ( 'learner' | 'context' ) '.' IDENT ( '[' ElementRef ']' )?

/* ---- Lexical rules (whitespace ignored between tokens) ---- */
Digit           ::= [0-9]
NUMBER          ::= Digit+ ( '.' Digit+ )?
DURATION        ::= NUMBER DurationUnit          /* no whitespace: 45min, 1.5h */
DurationUnit    ::= 's' | 'min' | 'h' | 'd' | 'w'
STRING          ::= '"' ( [^"\] | Escape )* '"'
Escape          ::= '\' ( '"' | '\' | 'n' | 't' )
IDENT           ::= [a-z_] [A-Za-z0-9_]*          /* excluding reserved words */
CONST_NAME      ::= [A-Z] [A-Z0-9_]*
REF_NAME        ::= [A-Za-z0-9_] ( [A-Za-z0-9_.#x2D]* [A-Za-z0-9_] )?
```

**Reserved words:** `and or not in true false null learner context all any count filter avg`

- **`@` marks references to model elements** (competences, goals, strategies, activities and other flow nodes, tools, agent profiles, resources). Without it, `learner.mastery[sql.select]` would be ambiguous. `REF_NAME` is recognised only right after `@`.
- **Enum constants** are written bare (`ONLINE_ASYNC`). Their enumeration is known from the type expected where they appear.
- **`[ ]`** is the only collection literal, and collections are sets.

**Precedence** (lowest to highest): `or`, `and`, `not`, comparisons, `+ -`, `* /`, `.` and `[ ]`.

### 4.3 Types

```text
Bool, Int, Real, String, Duration, Timestamp
Enum constants (ONLINE_ASYNC, ASSESSMENT, ...)
Set<T>
Human, Group                                             // runtime instances (read-only)
Competence, LearningGoal, PedagogicalStrategy, Activity, FlowNode,
Resource, Tool, AgentProfile, Prerequisite               // model elements (via @)
T?                                                       // optional: may be null
```

Implicit promotions: `Int → Real`, and `T → Set<T>` where a set is expected (a single person in a `BindingExpr`).

| Operator | Types |
| --- | --- |
| `+ -` | numeric; `Duration ± Duration`, `Timestamp ± Duration` |
| `* /` | numeric; `Duration * number`, `Duration / number` |
| `< <= > >=` | numeric, `Duration`, `Timestamp` |
| `== !=` | any two values of the same type, or a value and `null` |
| `in` | `T` in `Set<T>` |
| `and or not` | `Bool` |

### 4.4 Navigation and variables

- `learner` is the learner the current instance refers to (same as `$self`). On any `Human` `h`, `.` accesses its learner model: `h.attempts`, `h.mastery[@sql.select]` (`Real`, 0.0 if never assessed), `h.completed`.
- `context` gives the context attributes: `context.labAvailable`, `context.groups`.
- On a `Group` `g`, `g.members` is a `Set<Human>`.

| Variable | Type | Available in |
| --- | --- | --- |
| `$self` | `Human` | `PER_PARTICIPANT` instances, including their prerequisites |
| `$group` | `Group` | `PER_GROUP` instances |
| `$process.trainers` / `$process.learners` | `Set<Human>` | everywhere; the people of the current process |
| `$output.<name>` | type of the output (`Activity.outputs`, or the tool's outputs with `invokes`) | only in `Effect`s and post-completion conditions |
| `$attempt` | `Int` | inside an activity |
| `$missing` | `Set<Prerequisite>` | inside an `onPrerequisiteFailed` handler |

### 4.5 Built-in functions and binders

| Group | Functions |
| --- | --- |
| Knowledge | `mastery(c: Competence): Real` (the current learner's, same as `learner.mastery[c]`), `reached(g: LearningGoal): Bool`, `completed(a: Activity): Bool`, `goals(p: Set<Prerequisite>): Set<LearningGoal>` (the non-null `p.goal` values) |
| People | `peer(h: Human): Human?`, `groupOf(h: Human): Group?` |
| Sets | `size(s): Int` |
| Numbers | `round(x)`, `min(a, b)`, `max(a, b)` |
| Time | `now(): Timestamp`, `elapsed(a: Activity): Duration?` |

`mastery`, `reached` and `completed` refer to the current learner. For another person, navigate: `l.mastery[@sql.select]`.

**Binders** introduce a variable that ranges over a finite set:

| Binder | Result |
| --- | --- |
| `all(x in S : pred)` | `true` if every element satisfies `pred` |
| `any(x in S : pred)` | `true` if at least one element satisfies `pred` |
| `count(x in S : pred)` | number of elements that satisfy `pred` |
| `filter(x in S : pred)` | the elements that satisfy `pred` |
| `avg(x in S : expr)` | average of `expr`, `null` on an empty set |

### 4.6 Semantic rules

1. **Purity.** No expression modifies state. Writes happen only through `Effect` (target path + value).
2. **Termination.** No user-defined functions, no recursion, binders only over finite sets.
3. **Determinism.** The only exception is `now()`. `peer()` follows a deterministic engine rule (e.g. rotation over sorted ids, or pairs formed by a `GROUP_FORMATION` task).
4. **Null.** An attribute of type `T?` may be `null` (e.g. `learner.lastScore` before any assessment). Arithmetic with `null` gives `null`. A comparison with `null` is `false`, except `== null` and `!= null`. A `Predicate` that evaluates to `null` counts as `false`. So `learner.lastScore >= 0.8` is simply `false` when there is no score yet.
5. **Short-circuit.** `and`/`or` evaluate left to right and stop as soon as the result is known.
6. **Runtime errors** (division by zero, `peer()` with no result in a binding): in a `Predicate` the result is `false` and the error is logged. In an `Effect` or `BindingExpr`, the activity's `onError` handler runs (error code `EXPR_ERROR`).
7. **Expected type per slot.** `Predicate` → `Bool`. `BindingExpr` → `Set<Human>`. `ValueExpr` → the type of the target path.

### 4.7 StatePath

A `StatePath` names a writable location: `learner` or `context`, one attribute, and for `mastery` an optional competence (grammar in §4.2).

- Valid: `learner.lastScore`, `learner.mastery[@sql.select]`, `learner.mastery` (every competence), `context.groups`
- Invalid: `learner.attempts + 1` (not a location), `$output.score` (not state)

In a `PER_GROUP` instance, an effect on `learner.*` applies to every member of the group.

### 4.8 Examples per slot

```yaml
# Predicate – individual prerequisite
"mastery(@sql.tables) >= 0.5 and learner.attempts < 3"

# Predicate – group prerequisite
"avg(m in $group.members : m.mastery[@sql.select]) >= 0.6"

# Predicate – DecisionGateway conditions
"learner.lastScore >= 0.8"
"learner.preferredModality == ONLINE_ASYNC and context.remainingTime > 30min"

# Predicate – adaptive activity exit condition
"all(g in [@G1, @G2] : reached(g))"

# BindingExpr
"$process.trainers"  // trainer(s) of the current process
"filter(l in $process.learners : l.mastery[@sql.select] < 0.5)" // learners who have not mastered SQL SELECT
"peer($self)" // the peer of the current learner, if any

# ValueExpr in Effects
"$output.score"
"learner.attempts + 1"
"max(learner.mastery[@sql.select], $output.score)"

# ValueExpr in a TimerEvent
"now() + 7d"
```

---

## 5. Validation rules

Checked by the validator on hand-written models and on generated fragments.

- Every `ProcessDefinition` has exactly one `StartEvent` and one `EndEvent`.
- `performers` bindings resolve only to humans.
- When an activity with `calls` starts, its performers meet the `trainers` and `learners` cardinalities of the called process. Otherwise its `onError` handler runs.
- An `Activity` sets at most one of `calls`, `adaptive` and `invokes`.
- A plain `Activity` (none of the three set) has `type`, and at least one performer or at least one agent in `agents`.
- An `Activity` with `invokes` has no performers and no `outputs` of its own: its outputs are the tool's.
- A `ToolInvocation` gives a value of the right type for every input of the tool.
- A person plays at most one role in a single activity instance.
- Only `PER_PARTICIPANT` and `PER_GROUP` activities have `completion`.
- A gateway has either one incoming and several outgoing flows (split) or several incoming and one outgoing flow (join).
- The outgoing flows of a splitting `DecisionGateway` other than `defaultFlow` have a `condition` and distinct `order` values.
- Parallel blocks are structured: every branch from a splitting `ParallelGateway` reaches the same joining `ParallelGateway`.
- An activity has non-empty `prerequisites` if and only if it has `onPrerequisiteFailed`.
- An activity with `onTimeout` has `duration.max`.
- A `TimerEvent` has exactly one of `after` and `at`.
- A `Handler`'s `then` is a node of the same `ProcessDefinition` as its activity.
- A `Handler`'s `then` is not inside a parallel branch that does not also contain its activity (a jump may leave parallel blocks, but not enter one).
- In a `PER_PARTICIPANT` or `PER_GROUP` activity, a `Handler`'s `then` is the activity itself (the instance starts again) or the target of the activity's outgoing flow (the instance ends and counts as completed), because the handler acts on one instance and not on the whole flow.
- In an activity with no performers, every `Effect` target is covered by the `writes` of a declared agent profile.
- No cycles in `Activity.calls` → `ProcessDefinition` references (no recursion).
- A generated fragment satisfies every field of its `AdaptationSpec`'s `constraints`.
- A generated fragment's `trainers` and `learners` cardinalities are met by the people of the adaptive activity instance that generates it: for a `PER_PARTICIPANT` instance, one learner; for `PER_GROUP`, the group's members; otherwise the activity's performers. A fragment that breaks this rule is invalid, so generation is retried or `fallback` is used.
- A `CompletionCondition` with `AT_LEAST`, `PERCENT` or `DEADLINE` has `value`. With `ALL` it has none.
- If an `onPrerequisiteFailed` handler's `do` is an adaptive `Activity` whose goals use `$missing`, then **every** prerequisite of the attached activity has `goal` set, so `goals($missing)` is never empty.
- Every expression type-checks against the type expected by its slot (§4.6), and every variable is used only where it is available (§4.4).

---

## 6. Open decisions

| # | Question | Current position |
| --- | --- | --- |
| 1 | Who generates adaptive fragments (rules, LLM, hybrid), and how much freedom do they have? | The generator is an agent profile (`adaptive.generator`); how it works is up to the agent. Validation is mandatory regardless |
| 2 | Granularity of the learner model | Mastery per competence + schema attributes. Finer means more adaptivity but more states |
| 3 | Cancellation semantics on jumps | Decided: jumps out of a parallel block cancel the other branches (no `SUSPEND`) |
| 4 | Primary concrete syntax (textual, graphical, both) | Textual used in examples. Textual is easier to generate and version |
| 5 | Deterministic rule for `peer()` | To be defined by the engine (rotation, or pairs from `GROUP_FORMATION`) |
| 6 | Effects on `learner.*` inside `PER_GROUP` | Applied to every member. To be confirmed |
| 7 | Mixed prerequisites (with and without `goal`) before an adaptive remediation | Forbidden statically (§5). Alternative: runtime fallback |
| 8 | Engine | Dedicated engine with CPN semantics + late binding. CPN Tools for simulation/verification of static parts |

---

## Appendix A. Metamodel

The classes behind the YAML notation, for tool builders. Section 3 explains what they mean.

### A.1 Notation and mapping to a metamodel

- `T?` optional, `T[]` list, `Set<T>` set, `Map<K,V>` map
- `extends` inheritance, `abstract` non-instantiable
- References to other elements are by id

- Classes with `extends` become metamodel classes with inheritance. Multiple inheritance is allowed.
- `abstract class` are abstract metamodel classes.
- Enumerations start with `E` and are declared next to the class that first uses them.
- Primitive types: `Bool`, `Int`, `Real`, `String`, `Duration`, `Timestamp`, `ID`, `URI`, and `DataType` (a type of §4.3 written as text, e.g. `Real?` or `Set<Activity>`).
- A class with no attributes is written with an empty body: `class StartEvent extends Event {}`.
- `Ref<T>` attributes become metamodel references.
- `T`, `T?` and `T[]` attributes become metamodel attributes with multiplicity 1, 0..1, 0..\*, respectively.
- This holds when `T` is a primitive type (Bool, Int, Real, String, Duration, Timestamp, Enum). Otherwise they become containment references.
- `Set<T>` attributes become unordered containment references.
- `Map<K,V>` attributes become unordered containment of object of class `<K>To<V>MapEntry` with attributes `key: K` and `value: V`.

### A.2 Packages

| Package | Content |
| --- | --- |
| **Core** | `Element`, expressions, `StatePath`, `DurationSpec` |
| **Process** | model root, process definitions, interfaces, lanes |
| **Flow** | activities, events, gateways, handlers, flows |
| **Knowledge** | competences, learning goals, pedagogical strategies, state schema, prerequisites, effects |
| **Participation** | agent profiles, performers, execution modes, completion |
| **Resources & Tools** | educational and physical resources, tools |
| **Adaptation** | adaptive specs, constraints, remediation |

### A.3 Class hierarchy

```text
Element
├── Model                         (root)
├── ProcessDefinition
├── FlowNode
│   ├── Activity
│   ├── Event
│   │   ├── StartEvent
│   │   ├── EndEvent
│   │   └── TimerEvent
│   └── Gateway
│       ├── DecisionGateway
│       └── ParallelGateway
├── Flow
│   ├── SequenceFlow
│   └── MessageFlow
├── Competence, LearningGoal, PedagogicalStrategy
├── AgentProfile
├── Resource
│   ├── EducationalResource
│   └── PhysicalResource
└── Tool
```

### A.4 Core

```typescript
abstract class Element {
  id: ID
  name: String
  documentation: String?
}

abstract class Expression {               // written in the expression language (§4)
  body: String
}

class Predicate extends Expression {}     // → Bool
class ValueExpr extends Expression {}     // → a value of the type expected by the slot
class BindingExpr extends Expression {}   // → Set<Human>

class StatePath {                         // restricted sub-grammar, see §4.7
  path: String
}

class DurationSpec {
  expected: Duration?
  max: Duration?
}

abstract class IMessage {}                // a type for MessageFlow.source/target, not a model element
```

### A.5 Process

```typescript
class Model extends Element {               // root: everything shared
  competences: Competence[]
  goals: LearningGoal[]
  strategies: PedagogicalStrategy[]
  stateSchema: StateSchema
  agents: AgentProfile[]
  tools: Tool[]
  resources: Resource[]
  processes: ProcessDefinition[]
}

class ProcessDefinition extends Element {
  interface: ProcessInterface
  nodes: FlowNode[]
  flows: Flow[]
  lanes: Lane[]
  origin: EProcessOrigin
}

enum EProcessOrigin { AUTHORED, GENERATED }

class ProcessInterface {
  trainers: Cardinality                   // e.g. 1..1
  learners: Cardinality                   // e.g. 2..*
  goals: Ref<LearningGoal>[]              // exposed goals
  strategies: Ref<PedagogicalStrategy>[]  // strategies the process implements to reach its goals
  prerequisites: Prerequisite[]           // exposed prerequisites
}

class Cardinality {
  min: Int
  max: Int?                               // null = unbounded
}

class Lane extends Element, IMessage {    // groups the activities of one role in the diagram
  role: ERole
  nodes: FlowNode[]
}

enum ERole { TRAINER, LEARNER }
```

### A.6 Flow

#### Activities

```typescript
abstract class FlowNode extends Element {}

class Activity extends FlowNode, IMessage {
  type: ETaskType?                        // what is done; may be omitted with calls or adaptive

  // How the content is defined: at most one of the three. None = a plain activity.
  calls: Ref<ProcessDefinition>?          // R1: detailed in another process
  adaptive: AdaptationSpec?               // R2: generated at runtime
  invokes: ToolInvocation?                // the process itself calls a tool

  performers: Map<ERole, BindingExpr>     // who plays each role, e.g. { LEARNER: "$process.learners" }
  mode: EExecutionMode
  completion: CompletionCondition?        // for PER_PARTICIPANT / PER_GROUP; default ALL
  modality: EModality?
  duration: DurationSpec?
  prerequisites: Prerequisite[]
  effects: Effect[]
  contributes: GoalContribution[]
  resources: Ref<Resource>[]              // material used; physical resources are reserved
  tools: Ref<Tool>[]                      // tools the performers may use during the activity
  agents: Ref<AgentProfile>[]             // agents the activity needs (§3.5)
  outputs: AttributeDef[]                 // named results, read as $output.<name>
  onPrerequisiteFailed: Handler?          // §3.8
  onTimeout: Handler?                     // duration.max reached
  onError: Handler?                       // tool or expression error
}

enum ETaskType      { LECTURE, STUDY, EXERCISE, ASSESSMENT, DISCUSSION, TRAINER_FEEDBACK, FEEDBACK, APPROVAL, GROUP_FORMATION }
enum EExecutionMode { SINGLE, PER_PARTICIPANT, PER_GROUP, SHARED }
enum EModality      { IN_PERSON, ONLINE_SYNC, ONLINE_ASYNC }
```

#### Events

```typescript
abstract class Event extends FlowNode {}
class StartEvent extends Event {}
class EndEvent extends Event {}

class TimerEvent extends Event {          // wait, then continue
  after: Duration?                        // exactly one of after / at
  at: ValueExpr?                          // → Timestamp
}
```

#### Handlers

```typescript
class Handler {
  do: Activity?                           // what to do first (e.g. remediation); none = nothing
  then: Ref<FlowNode>                     // the node where the flow resumes
  maxAttempts: Int                        // how often the handler may run for the same activity; default 1
}
```

#### Gateways and flows

```typescript
abstract class Gateway extends FlowNode {}

class DecisionGateway extends Gateway {   // choose one branch
  defaultFlow: Ref<SequenceFlow>
}

class ParallelGateway extends Gateway {}  // run all branches / wait for all branches

abstract class Flow extends Element {}

class SequenceFlow extends Flow {
  source: Ref<FlowNode>
  target: Ref<FlowNode>
  condition: Predicate?
  order: Int?                             // evaluation order after a DecisionGateway
}

class MessageFlow extends Flow {
  source: Ref<IMessage>
  target: Ref<IMessage>
  messageType: String
}
```

### A.7 Knowledge

```typescript
class Competence extends Element {
  parent: Ref<Competence>?                // hierarchical taxonomy
}

class LearningGoal extends Element {
  competence: Ref<Competence>
  targetLevel: Real                       // mastery threshold in [0, 1]
  bloomLevel: EBloomLevel?
}

enum EBloomLevel { REMEMBER, UNDERSTAND, APPLY, ANALYZE, EVALUATE, CREATE }

class PedagogicalStrategy extends Element {}   // a named teaching approach; described in `documentation`

class GoalContribution {
  goal: Ref<LearningGoal>
  expectedDelta: Real?
}

class StateSchema {
  learnerAttributes: AttributeDef[]       // one copy per learner
  contextAttributes: AttributeDef[]       // one shared copy
}

class AttributeDef extends Element {
  type: DataType
  default: ValueExpr?
}

class Prerequisite {
  condition: Predicate                    // checked per instance, see §3.8
  goal: Ref<LearningGoal>?                // the goal that satisfies this prerequisite
}

class Effect {
  target: StatePath
  value: ValueExpr
}
```

### A.8 Participation

```typescript
class AgentProfile extends Element {
  tools: Ref<Tool>[]                      // tools the agent may call
  reads: StatePath[]                      // state the agent may read
  writes: StatePath[]                     // state the agent may write (implies read)
}

class CompletionCondition {
  kind: EConditionKind
  value: ValueExpr?                       // AT_LEAST: Int, PERCENT: Real, DEADLINE: Duration; none for ALL
}

enum EConditionKind { ALL, AT_LEAST, PERCENT, DEADLINE }
```

### A.9 Resources & Tools

```typescript
abstract class Resource extends Element {}

class EducationalResource extends Resource {
  type: EResourceType
  uri: URI
  covers: Ref<LearningGoal>[]
  difficulty: Real?
  modality: EModality?
  estimatedDuration: Duration?
}

enum EResourceType { DOCUMENT, SLIDES, VIDEO, DATASET, INTERACTIVE, LINK }

class PhysicalResource extends Resource {
  type: EPhysicalResourceType
  capacity: Int
}

enum EPhysicalResourceType { ROOM, LAB, DEVICE, OTHER }

class Tool extends Element {
  inputs: AttributeDef[]
  outputs: AttributeDef[]
}

class ToolInvocation {                     // for Activity.invokes
  tool: Ref<Tool>
  input: Map<String, ValueExpr>           // keys = names in tool.inputs
}
```

### A.10 Adaptation

```typescript
class AdaptationSpec {
  goals: ValueExpr                        // → Set<LearningGoal>, e.g. [@G1] or goals($missing)
  constraints: AdaptationConstraints?
  generator: Ref<AgentProfile>?           // none = the engine's default generator
  exitCondition: Predicate?               // default: every goal in `goals` is reached
  maxIterations: Int                      // default 1
  fallback: Ref<ProcessDefinition>?       // none = the activity's onError runs
}

class AdaptationConstraints {             // every field is optional; empty list = no restriction
  maxActivities: Int?
  maxDuration: Duration?
  modalities: EModality[]                 // allowed modalities
  taskTypes: ETaskType[]                  // allowed activity types
  requiredTaskTypes: ETaskType[]          // types that must appear at least once
  lastTaskType: ETaskType?                // e.g. ASSESSMENT
  agents: Ref<AgentProfile>[]             // agents the fragment may declare
  resources: Ref<Resource>[]              // resources the fragment may use
  strategies: Ref<PedagogicalStrategy>[]  // strategies the fragment's interface may list
}
```

---

## Appendix B. Changes from draft 1

Draft 2 simplifies the language step by step. Each step is listed here. Section numbers in this table refer to the draft in force at that step.

| Step | Change |
| --- | --- |
| 1 | Runtime model (old §4) and CPN mapping (old §5) moved to [LPMN Execution Semantics](lpmn-execution-semantics.md). Small consistency fixes: one `2.2` heading, `ERole` used everywhere, `MessageFlow` ends typed as `Ref<IMessage>`, `EModality` on resources, `concurrentBranchesPolicy` name in §2.12 |
| 2 | Agent interactions removed. An activity lists the agents it needs in `agents: Ref<AgentProfile>[]`, and with no human performers the agents do it. Removed: `InteractionTask`, `SupportAssignment`, `Capability`, the `AGENT` role, `agent()` / `agentsOf()`, `EInteractionPattern`, `EAggregation`, `ESupportActivation` |
| 3 | One `Activity` class instead of `Task`, `ServiceTask`, `CompositeTask` and `AdaptiveTask`. An activity has an optional `type` and at most one of `calls` (sub-process), `adaptive` (generated at runtime) and `invokes` (tool call). `taskType` renamed `type` |
| 4 | Gateways: only `DecisionGateway` (first true condition, else default) and `ParallelGateway`, each used to split and to join. Removed `LONGEST`, `ALL`, OR-joins, `JoinGateway`, `EventBasedGateway` and condition length. Events: only start, end and `TimerEvent`. Boundary events and triggers replaced by three activity handlers, `onPrerequisiteFailed`, `onTimeout`, `onError`, sharing one `Handler` shape (`do`, `then`). `onPrerequisiteFailed` is required exactly when the activity has prerequisites. `RemediationHandler` fields `remediation` / `reentry` renamed `do` / `then` |
| 5 | Participants: `performers` is a map from role to binding (`{ LEARNER: "..." }`); `PerformerAssignment` and aliases removed. A process has only `trainers` and `learners` (`Cardinality` in the interface) instead of named `RoleParameter`s. A called or generated process takes its people from the calling activity's performers, so `SubProcessCall`, `RoleBinding` and `$parent` are removed. Lanes no longer have a binding. Completion: `ALL` is the default and `EXPRESSION` / `$instances` are removed. A generated fragment's cardinalities must fit the people of the instance that generates it |
| 6 | Adaptation: one `AdaptationSpec` class (`goals` is an expression, so static lists and `goals($missing)` look alike). The six `StructuralConstraint` classes become one `AdaptationConstraints` record, which also replaces `resourcePool`. `generator` is an agent profile (`GeneratorSpec`, `EGeneratorKind` removed). `exitCondition`, `maxIterations`, `fallback` have defaults. Remediation: `RemediationHandler` and its `scope` removed, since the failing instance is the one remediated. `ReentryPolicy` classes become `then: RETRY / SKIP / TO_ANCHOR`, `NextFeasible` removed. Jumps always cancel other branches (`EBranchCancellation` removed). `Prerequisite.evaluatedOn` removed: prerequisites are checked per instance |
| 7 | Agent profiles: `tools`, `reads` and `writes` only. `StatePermission`, `EAccessType` and `EAccessScope` removed: `learner.*` access always means the learners the agent is assigned to. `maxConcurrency` moved to engine configuration |
| 8 | Expression language reduced to a core: removed `if-then-else`, `??`, unary minus, `%`, `not in`, `subsetof`, indexing other than `mastery[...]`, named arguments, `Type.CONST` enum form, quoted reference names, lists (only sets, written `[ ]`), `Record`, the binders `none`, `sum`, `min`, `max`, and the functions `confidence`, `members`, `union`, `intersect`, `minus`, `isEmpty`, `abs`, `floor`, `ceil`, `isNull`. `least`/`greatest` renamed `min`/`max`. Fixed draft 1 examples where `??` precedence and `mastery()` inside binders gave wrong results. New §3.1 overview table |
| 9 | `Anchor` and `EReentry` removed. A handler's `then` names the flow node where the flow resumes: the activity itself (retry), the next node (skip), or any other node of the same process. A jump may leave parallel blocks but not enter one |
| 10 | Tools and resources: an activity lists `resources` and `tools` as plain references (`ResourceUsage`, `EResourceUsage`, `ToolAccess`, roles and `maxCalls` removed). A physical resource takes one unit per instance. `Tool` has only named `inputs` and `outputs` (`allowedRoles`, `effects`, `invocation`, `errors` removed): tools never write state, and `invokes` passes the tool's outputs to the activity's `$output`, so `outputMapping` is removed. Activity `outputs` are `AttributeDef`s (`OutputSpec`, `EOutputType` removed) |
| 11 | Presentation: the document opens with a complete example (§2) and a language guide by concept with YAML snippets (§3). Validation rules are §5. Class listings moved to Appendix A, and this change log to Appendix B. The example now declares its state schema, tool and resource |
| 12 | Appendix A: classes without attributes get an empty body `{}`, one-line class bodies are expanded, primitive types (`ID`, `URI`, `DataType`, ...) are listed in A.1, and each enumeration is declared next to the class that first uses it (the separate enumerations section is removed) |
| 13 | Pedagogical strategies added: `PedagogicalStrategy` (a plain named element) declared in `Model.strategies`, listed in `ProcessInterface.strategies` for the strategies a process implements to reach its goals, and `AdaptationConstraints.strategies` for the strategies a generated fragment may implement |
