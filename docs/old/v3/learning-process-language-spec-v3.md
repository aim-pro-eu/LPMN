# Learning Process Modeling Language — Specification (draft 3)

A BPMN-like language for modeling learning processes (courses, workshops, exercises, assessments), in person, online or blended. Coloured Petri Nets (CPN) are the backbone for execution and simulation.

**Status:** third working draft, Dec 2026. Draft 2 is [learning-process-language-spec-v2.md](../v2/learning-process-language-spec-v2.md). What changed is listed in [Appendix B](#appendix-b-changes-from-draft-2).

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
- [Appendix B. Changes from draft 2](#appendix-b-changes-from-draft-2)

---

## 1. Overview

### 1.1 Requirements

| # | Requirement | Main constructs |
| --- | --- | --- |
| R1 | **Hierarchy**: an activity can be detailed in a linked diagram, which receives data from it and can return results to it | `calls` (§3.3), process interface, inputs and outputs (§3.2) |
| R2 | **Real-time adaptation**: abstract activities defined by goals, constraints and prerequisites, realised at runtime. A failed prerequisite triggers a remediation path that may rejoin the main flow at a different point | `adaptive` (§3.10), prerequisites and handlers (§3.9) |
| R3 | **Roles and participants**: who does what. `TRAINER`, `LEARNER` and model-defined roles are interchangeable among people. Software agents are not roles: an activity declares which agents it needs | `roles`, `performers`, `forEach` (§3.4), `agents` (§3.5) |
| R4 | **Tools, resources and artifacts**: educational resources and tools linked to activities, external services declared in advance, and the artifacts that learners and trainers produce | `resources`, `tools`, `invokes` (§3.11), `artifactTypes` (§3.8) |

### 1.2 Three levels

1. **Notation** (concrete syntax): a YAML-based text format, used throughout this document. A graphical notation may follow (open decision 4).
2. **Metamodel** (abstract syntax): the concepts and their relations, listed in [Appendix A](#appendix-a-metamodel). YAML keys are the metamodel's attribute names.
3. **Semantics**: every construct translates to CPN. The runtime model and the CPN mapping are in [LPMN Execution Semantics](lpmn-execution-semantics.md). Authors do not need it to write models.

### 1.3 Principles

- **Every construct has a CPN translation.** Constructs that cannot be compiled ahead of time (adaptive activities) have a fixed CPN interface whose content is bound at runtime.
- **One contract for authors and generators.** Fragments generated at runtime are written in the same language and go through the same compiler and validator as hand-written diagrams.
- **Pure expressions.** Conditions, prerequisites and bindings never change state. State changes only through an activity's `effects`.
- **Small marking.** Only what is needed to decide *what can happen next* becomes a CPN token. History, details and the content of artifacts are engine-side records.
- **One way to say each thing.** No construct duplicates another: one name per variable, one way to repeat an activity (`forEach`), one way to hand work over (artifacts).

### 1.4 Terminology

- **Role**: a responsibility in a given activity (`TRAINER`, `LEARNER` or a role the model declares). **Participant**: who someone is, a person or a software agent. A role is never an attribute of a participant.
- **Instance**: one execution of an activity. An activity with `forEach` has one instance per element; otherwise it has one.
- **Per-learner / per-group activity**: an activity whose `forEach` ranges over people / over groups.
- **Artifact**: something a learner, a trainer or an agent produces during an activity (a draft, a tool card, a decision log). It is recorded with its producer and can be referenced from state.
- **Remediation**: the recovery path taken when prerequisites fail.
- **Fragment**: a process generated at runtime by an adaptive activity.

---

## 2. A first example

An introductory SQL course: a lecture, personalised practice that produces a solution, automatic grading, a review in pairs and a final discussion of the solutions.

```yaml
model: sql-course
roles:
  - { id: OBSERVER, name: "Observer", documentation: "Watches and takes notes; is not assessed" }
competences:
  - { id: sql.tables }
  - { id: sql.select }
goals:
  - { id: G-tables, competence: sql.tables, targetLevel: 0.5 }
  - { id: G1,       competence: sql.select, targetLevel: 0.7 }
strategies:
  - { id: worked-examples, name: "Worked examples" }
  - { id: peer-learning,   name: "Peer learning" }
artifactTypes:
  - id: SqlSolution
    attributes:
      - { name: exercise,    type: String }
      - { name: passesTests, type: Bool }
stateSchema:
  learnerAttributes:
    - { name: priorSql,  type: Bool, provided: true }   # known at enrolment, read-only
    - { name: lastScore, type: "Real?",        default: null }
    - { name: solution,  type: "SqlSolution?", default: null }
  contextAttributes:
    - { name: gallery,   type: Set<SqlSolution>, default: [] }
    - { name: groups,    type: Set<Group>,       default: [] }   # review pairs
agents:
  - id: tutor-sql
    tools: [sql-sandbox]
    reads: [learner.mastery]
    writes: [context.groups]
  - id: valutatore
    writes: [learner.mastery, learner.lastScore]
tools:
  - id: sql-sandbox                        # called by the tutor agent
    inputs:  [ { name: query,  type: String } ]
    outputs: [ { name: result, type: String } ]
resources:
  - { id: slides-select, type: SLIDES, uri: "https://example.org/sql/select.pdf", covers: [G1] }
  - { id: sandbox-web,   type: TOOL,   uri: "https://example.org/sql/sandbox" }   # used by learners

process: intro-sql
interface:
  people: { TRAINER: { min: 1, max: 1 }, LEARNER: { min: 2 }, OBSERVER: { min: 0, max: 2 } }
  goals: [G1]
  strategies: [worked-examples, peer-learning]
nodes:
  - activity: spiegazione
    type: LECTURE
    modality: IN_PERSON
    performers: { TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)",
                  OBSERVER: "people(OBSERVER)" }
    resources: [slides-select]

  - activity: pratica
    adaptive:
      goals: [G1]
      constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC],
                     strategies: [worked-examples] }
      generator: tutor-sql
      maxIterations: 2                     # exitCondition defaults to reached(@G1)
      fallback: pratica-standard          # a hand-written process, not shown
    prerequisites:
      - { condition: "learner.priorSql or learner.mastery[@sql.tables] >= 0.5", goal: G-tables }
    forEach: "people(LEARNER)"             # one instance per learner
    completion: { fraction: "0.8" }
    performers: { LEARNER: "learner" }
    agents: [tutor-sql]
    resources: [sandbox-web]
    outputs: [ { name: solution, type: SqlSolution } ]   # every fragment must return it
    effects:
      - { target: learner.solution, value:  "$output.solution" }
      - { target: context.gallery,  append: "$output.solution" }
    onPrerequisiteFailed:
      do: { adaptive: { goals: "goals($missing)", generator: tutor-sql } }
      then: pratica                       # back to pratica, which checks the prerequisite again
      maxAttempts: 2

  - activity: valutazione
    type: ASSESSMENT
    forEach: "filter(l in people(LEARNER) : l.solution != null)"   # only who has a solution
    agents: [valutatore]                  # no performers: the agent does the task
    uses: "learner.solution"
    outputs: [ { name: score, type: Real } ]
    effects:
      - { target: learner.lastScore, value: "$output.score" }
      - { target: "learner.mastery[@sql.select]",
          value: "max(learner.mastery[@sql.select], $output.score)" }

  - activity: form-pairs
    type: GROUP_FORMATION
    agents: [tutor-sql]
    outputs: [ { name: pairs, type: Set<Group> } ]
    effects:
      - { target: context.groups, value: "$output.pairs" }

  - activity: peer-review
    type: FEEDBACK
    forEach: "context.groups"              # one instance per pair
    performers: { LEARNER: "group.members" }
    uses: "filter(s in context.gallery : any(a in s.authors : a in group.members))"

  - activity: discussione-finale
    type: DISCUSSION
    modality: IN_PERSON
    performers: { TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)",
                  OBSERVER: "people(OBSERVER)" }
    uses: "context.gallery"
```

**Notation conventions.** The text format is illustrative until open decision 4 is settled.

- Keys are the attribute names of the metamodel (Appendix A). Optional attributes can be left out.
- A node starts with its kind and id: `activity: pratica`. Gateways and timers are written the same way (`decision:`, `parallel:`, `timer:`).
- When a process has no `flows`, its nodes run in the order written, between an implicit start and end event.
- A reference to another element of the model is written as its plain id where the key expects a reference: `calls: teaching-segment`, `goals: [G1, G2]`, `then: pratica`. Inside expressions, references are marked with `@` (`learner.mastery[@sql.select]`, §4.2).
- Expressions (§4) are quoted strings.
- Every model is valid YAML. Types that end in `?` are quoted (`type: "Real?"`), because a `?` inside a flow mapping `{ ... }` is YAML syntax. Long text inside a flow mapping is a quoted string, not a `>-` block.
- A model with several processes lists them under `processes:`, since a YAML mapping cannot repeat the `process:` key.

**What the example shows.**

| Element | Shows |
| --- | --- |
| `roles`, `spiegazione` | a custom role (`OBSERVER`) and an activity with everyone together (§3.4) |
| `priorSql` | an attribute provided by the runtime and read-only (§3.7) |
| `pratica` | an adaptive activity, run once per learner, with an AI tutor, a tool resource, a prerequisite, a remediation, and an artifact appended to a shared collection (§3.5, §3.8, §3.9, §3.10, §3.11) |
| `valutazione` | an activity done by an agent alone, run only for the learners in its `forEach`, whose output updates the learner model (§3.4, §3.7) |
| `form-pairs`, `peer-review` | groups formed by an agent, and an activity run once per group on the group's artifacts (§3.4, §3.7, §3.8) |

---

## 3. Language guide

Each section explains one concept with its YAML form. The full list of attributes is in Appendix A.

### 3.1 Model

A model is one file. It declares once everything its processes share:

| Key | Content | See |
| --- | --- | --- |
| `roles` | roles in addition to `TRAINER` and `LEARNER` | §3.4 |
| `competences` | what can be learned, optionally in a hierarchy (`parent`) | §3.7 |
| `goals` | a target mastery level for a competence | §3.7 |
| `strategies` | pedagogical strategies that processes can implement | §3.7 |
| `artifactTypes` | the kinds of artifact that activities produce | §3.8 |
| `stateSchema` | the variables kept per learner, per group and for the whole course | §3.7 |
| `agents` | agent profiles | §3.5 |
| `tools`, `resources` | external services, and learning material, tools for people, rooms, labs | §3.11 |
| `process` / `processes` | one block per process | §3.2 |

### 3.2 Processes

```yaml
process: teaching-segment
interface:
  people:                                        # how many people each role needs
    TRAINER:  { min: 1, max: 1 }
    LEARNER:  { min: 2 }
    OBSERVER: { min: 0, max: 1 }
  goals: [G-justify]                            # goals the process works towards
  strategies: [ai-assisted-microteaching]       # strategies it implements to reach them
  inputs:                                        # data passed in by the calling activity
    - { name: trainee, type: Human }
    - { name: plan,    type: "SegmentPlan?", default: null }
  outputs:                                       # results returned to the calling activity
    - { name: decision, type: "String?", default: null }
nodes: [ ... ]
flows: [ ... ]                                   # optional: without flows, nodes run in order
```

- **People.** The people of a process are grouped by role, and `people(R)` gives those in role `R` (`people(TRAINER)`, `people(LEARNER)`, `people(OBSERVER)`). The interface's `people` says how many each role needs; a role it does not list may have any number of people, including none. For the root process the people are set when it is started. For a process run by an activity (`calls` or `adaptive`), they are that activity instance's performers, role by role.
- **Goals and strategies.** The interface states which goals the process works towards and which pedagogical strategies it implements to reach them (§3.7).
- **Inputs and outputs.** The interface can declare named data that the process receives, and named results that it returns (below).
- **Nodes** are activities (§3.3), gateways and events (§3.6).
- **Single entry and exit.** Every process has exactly one start and one end event. This keeps processes composable and easy to validate.

**Process inputs.** A called process does not see the calling instance's `learner` or `group` (§4.4). What it needs from the caller is passed as inputs. Each input has a name and a type, and optionally a default. The calling activity gives their values in `input`, evaluated when its instance starts, in that instance's scope (its `learner` or `group`). Inside the process, inputs are read as `process.<name>` and cannot be written:

```yaml
- activity: teach-segment                     # in the calling process
  calls: teaching-segment
  forEach: "people(LEARNER)"
  input: { trainee: "learner", plan: "learner.segmentPlan" }

- activity: open-segment                      # inside teaching-segment
  uses: "process.plan"
```

An input with no default and no optional type must be given by every activity that calls the process. The inputs of the root process are given by the runtime when it is started, like its people. A process with required inputs cannot be the `fallback` of an adaptive activity, nor a generated fragment, since nothing passes them.

**Process outputs.** Whatever is decided inside a process can be returned to the activity that runs it. Each output has a name, a type and a default. Inside the process, effects write it as `process.<name>` (§3.7). When the process ends, its outputs become the calling activity's `$output.<name>`, which the activity's own effects can store:

```yaml
# inside teaching-segment
- activity: decision-point
  type: EXERCISE
  performers: { TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)" }
  outputs: [ { name: decision, type: String } ]       # ACCEPT / ADAPT / REJECT
  effects:
    - { target: process.decision, value: "$output.decision" }

# in the calling process
- activity: teach-segment
  calls: teaching-segment
  forEach: "people(LEARNER)"
  performers: { TRAINER: "learner", LEARNER: "filter(p in people(LEARNER) : p != learner)" }
  input: { trainee: "learner", plan: "learner.segmentPlan" }
  effects:
    - { target: learner.lastDecision, value: "$output.decision" }
```

An output that is never written keeps its default, so every output has a `default` or an optional type (`T?`, default `null`). An activity whose instances run in parallel can only `append` to an output (§3.7), since its instances would otherwise overwrite each other.

### 3.3 Activities

An activity is a step that people, agents or a tool carry out. Its `type` says what is done: `LECTURE`, `STUDY`, `EXERCISE`, `ASSESSMENT`, `DISCUSSION`, `FEEDBACK`, `APPROVAL` or `GROUP_FORMATION`. At most one of three keys says how its content is defined:

| Key | Meaning | `$output` comes from | Example |
| --- | --- | --- | --- |
| none | plain activity, done by its performers and/or agents | the activity's `outputs` | lecture, exercise, grading |
| `calls: <process>` | runs another process, which details it (hierarchy) | the called process's outputs | a workshop detailed in its own diagram |
| `adaptive: { ... }` | its content is generated at runtime from goals and constraints (§3.10) | the activity's `outputs`, returned by the fragment | personalised practice |
| `invokes: <tool>` | the process calls a tool itself, with no performers (§3.11) | the tool's outputs | export grades to the LMS |

With `calls` and `invokes`, `input` gives the values of the process's or the tool's inputs: `input: { trainee: "learner" }`.

`type` can be left out with `calls` or `adaptive`, since the called or generated process may contain several kinds of activity.

**Update steps.** A plain activity with no performers and no agents is done by the engine: it completes as soon as it starts and only applies its `effects`. It has no `type` and no `outputs`. It is used to copy or compute state, e.g. to give each member a team's result (§3.7).

The other keys of an activity:

| Key | Meaning | See |
| --- | --- | --- |
| `performers`, `forEach`, `concurrency`, `completion` | who takes part, which people or groups the instances run for, whether they run in parallel or in turn, when the activity is done | §3.4 |
| `agents` | the agents the activity needs | §3.5 |
| `modality` | `IN_PERSON`, `ONLINE_SYNC` or `ONLINE_ASYNC` | |
| `duration` | `expected` and `max` duration of each instance | §3.9 for `max` |
| `prerequisites`, `onPrerequisiteFailed` | what must hold before starting, and what to do if it does not | §3.9 |
| `onTimeout`, `onError` | what to do when `duration.max` is reached or an error occurs | §3.9 |
| `outputs`, `effects` | named results, and how they change the state | §3.7 |
| `uses` | the artifacts the performers work on | §3.8 |
| `contributes` | goals the activity works towards (documentation for authors and generators) | |
| `resources` | material, tools and places used | §3.11 |

`ASSESSMENT` and `FEEDBACK` activities are where the system **measures** learners and updates their learner models or the context, so they are usually followed by a decision. Who gives the feedback (a trainer, or a peer acting as `TRAINER`) is said by the performers.

### 3.4 Who takes part

**Roles.** A role is the responsibility a person has in a given activity. `TRAINER` and `LEARNER` are predefined. A model can declare more:

```yaml
roles:
  - { id: OBSERVER,    name: "Observer",    documentation: "Watches and takes notes; is not assessed" }
  - { id: FACILITATOR, name: "Facilitator", documentation: "Moderates a group's discussion" }
```

Role ids are written in capitals, like the predefined ones. A role has no built-in behaviour: it names a responsibility so that the right people are bound to the activity and passed to a called process. Roles are interchangeable among people: a learner can be the `TRAINER` of a peer review, or the `OBSERVER` of another team's defence.

**Performers** map each role to a binding expression (§4), resolved at runtime to a set of people:

```yaml
performers: { TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)" }
performers: { LEARNER: "filter(l in people(LEARNER) : l.mastery[@sql.select] < 0.5)" }
performers: { FACILITATOR: "filter(m in group.members : m.teamLeader)",
              LEARNER: "filter(m in group.members : not m.teamLeader)",
              OBSERVER: "people(TRAINER)" }
```

A person plays at most one role in a single activity instance. Software agents are not performers: see §3.5.

The same person may take part in several instances at once, e.g. the only trainer of a per-learner activity is a performer of every instance. Use `concurrency: SEQUENTIAL` (below) when that person can serve only one instance at a time. At process level, a person may be among the people of several roles (a learner who is also `OBSERVER` of the process); in each activity instance they still play only one.

**Instances: `forEach`.** An activity runs once, or once per element of its `forEach`, an expression evaluated when the activity starts:

| `forEach` | Instances | In each instance | Example |
| --- | --- | --- | --- |
| none | one, with all its performers | | trainer prepares material; plenary discussion |
| a set of people (`Set<Human>`) | one per person | `learner` is that person | same exercise assigned to everyone |
| a set of groups (`Set<Group>`) | one per group | `group` is that group | group project |

`learner` always means the element of `forEach`, **whatever role it plays** in the instance, and even if it plays none. This is what lets a learner act as a trainer and still be the one whose state changes:

```yaml
- activity: teach-segment
  calls: teaching-segment
  forEach: "people(LEARNER)"
  concurrency: SEQUENTIAL                                # one trainee at a time
  performers:
    TRAINER: "learner"                                   # the trainee teaches ...
    LEARNER: "filter(p in people(LEARNER) : p != learner)"   # ... the peers act as pupils
  effects:
    - { target: learner.lastDecision, value: "$output.decision" }   # learner = the trainee

- activity: valutazione
  forEach: "filter(l in people(LEARNER) : l.solution != null)"   # only who has submitted
  agents: [valutatore]                                  # learner = the learner being graded
```

An activity without `forEach` has no `learner` or `group`, except a handler's `do` activity, which runs for the instance it handles (§3.9).

**Concurrency.** `concurrency` says whether the instances of an activity with `forEach` run at the same time or in turn:

| `concurrency` | Instances | Example |
| --- | --- | --- |
| `PARALLEL` (default) | all start together and run independently | everyone does the same exercise |
| `SEQUENTIAL` | one at a time: an instance starts only when the previous one has ended | trainees teach their segment in turn while the others act as pupils; teams defend their choice one after the other |

In a `SEQUENTIAL` activity:

- the engine chooses the order of the turns (by default, the order of the elements' ids) and logs it;
- each instance checks its prerequisites when its turn starts, so it sees the effects of the instances before it;
- a turn lasts until its instance ends, including any remediation run by its handlers; `duration.max` bounds each turn;
- instances never overlap, so their effects never conflict.

**Completion.** An activity with `forEach` completes when every instance has completed, unless `completion` says otherwise, with one of:

| `completion` | The activity completes when |
| --- | --- |
| `{ atLeast: n }` | `n` instances have completed |
| `{ fraction: x }` | the fraction `x` of instances has completed |
| `{ deadline: d }` | `d` time has passed since the activity started |

When the activity completes, instances still running are cancelled, and in a `SEQUENTIAL` activity the instances whose turn has not come are skipped. `completion` bounds the activity as a whole; `duration.max` bounds each instance (§3.9).

**Different people doing different things** is modeled with a parallel split whose branches have different performers, and a parallel join to synchronise. A **hand-off** (a learner submits, a trainer reviews) is an artifact: the first activity produces it and stores it in state, the second `uses` it (§3.8). Groups are formed by an explicit `GROUP_FORMATION` activity, often done by an agent, that writes a `Set<Group>` attribute such as `context.groups` (§3.7).

### 3.5 Agents

Software agents (an AI tutor, a grader, a fragment generator) are declared once as **agent profiles**:

```yaml
agents:
  - id: tutor-sql
    tools: [sql-sandbox]                       # tools the agent may call
    reads: [learner.mastery]                    # state it may read
  - id: valutatore
    writes: [learner.mastery, learner.lastScore]  # state it may write (implies read)
```

An activity lists the agents it needs in `agents`. The language does not model how agents interact with each other or with people: that is up to the agents and the engine.

- **People and agents**: the performers do the activity, and the agents are available to them (e.g. an AI tutor during an exercise).
- **Agents only**: with no `performers`, the agents do the activity (e.g. grading, group formation).
- **Fragment generation**: the agent named in `adaptive.generator` generates fragments (§3.10). It does not need to be in `agents`.

At runtime the engine assigns one available agent of each listed profile to each activity instance. How many activities one agent can serve at once is engine configuration.

**Access.** `reads` and `writes` list state paths (§4.7). A path covers everything below it: `learner.mastery` covers `learner.mastery[@sql.select]`. `learner.*` and `group.*` paths apply only to the learners and groups of the instances the agent is assigned to (or generates a fragment for). `context.*` paths apply to the shared context. Provided attributes (§3.7) can be read but never written.

Good practice:

- **Human in the loop**: high-stakes decisions (final grades, progression) can be followed by an `APPROVAL` activity for the `TRAINER`.
- **Traceability**: every state change made by an agent is logged with the agent's id, and every artifact records the agents of the instance that produced it (§3.8).

### 3.6 Flow: gateways, events and flows

**Sequence flows** connect nodes. A flow leaving a decision may have a `condition`.

**Gateways.** There are two, each used both to split and to join:

| Gateway | Split (one incoming, several outgoing flows) | Join (several incoming, one outgoing flow) |
| --- | --- | --- |
| `decision` | the conditions are checked in the order the flows are listed, and the first true one is taken. If none is true, the one flow without a condition (the default) is taken | continue as soon as one branch arrives |
| `parallel` | all branches start | wait until all branches arrive |

To run "every branch whose condition holds", use a parallel split and start each branch with a decision, or with an activity whose prerequisites skip it when not needed.

```yaml
nodes:
  - decision: after-test
flows:
  - { id: to-advanced, source: after-test, target: advanced,
      condition: "avg(l in people(LEARNER) : l.lastScore) >= 0.8" }
  - { id: to-recap,    source: after-test, target: recap }      # no condition: the default
```

A decision is not inside an instance, so it has no `learner` or `group`. To branch differently for each learner, put the branch in a process and call it from a per-learner activity; inside it, `people(LEARNER)` is that one learner.

**Events.** Besides the start and end events there is only the **timer**, which waits in the flow: `after` a duration, or until a time `at`.

```yaml
- timer: one-week-later
  after: 7d
```

What can go wrong *during* an activity is handled by the activity's handlers (§3.9), not by events.

### 3.7 State and knowledge

**Competences and goals.** A competence is something that can be learned. A goal sets a target mastery level, in [0, 1], for one competence, with an optional Bloom level. Mastery per competence is built into every learner model.

**Pedagogical strategies.** A strategy is a named teaching approach, such as worked examples, peer learning or flipped classroom. It is declared once in the model, with an id, a name and an optional description, and has no attributes of its own. A process lists in its interface the strategies it implements to reach its goals:

```yaml
strategies:
  - { id: worked-examples, name: "Worked examples", documentation: "Learners study solved problems before solving their own" }
```

Strategies do not change how a process runs. They tell authors, reviewers and generators how the process is meant to teach, and they can restrict generated fragments (§3.10).

**State schema.** It declares the other variables, in three scopes: per-learner attributes (one copy per learner), per-group attributes (one copy per group) and context attributes (one shared copy). Each has a name, a type and a default.

```yaml
stateSchema:
  learnerAttributes:
    - { name: isMentor,          type: Bool,          provided: true }   # known before the course
    - { name: programme,         type: String,        provided: true }
    - { name: preferredModality, type: EModality,     default: ONLINE_ASYNC }
    - { name: attempts,          type: Int,           default: 0 }
    - { name: lastScore,         type: "Real?",         default: null }
    - { name: completed,         type: Set<Activity>, default: [] }
  groupAttributes:
    - { name: choice,            type: "String?",       default: null }    # the team's choice
    - { name: score,             type: Real,          default: 0 }       # the team's score
    - { name: challenger,        type: "Group?",        default: null }    # a relation to another group
  contextAttributes:
    - { name: remainingTime,     type: Duration,      provided: true }
    - { name: groups,            type: Set<Group>,    default: [] }
    - { name: labAvailable,      type: Bool,          default: true }
```

Declaring the state explicitly lets the validator catch typos and type errors, gives the CPN translation its token types, tells generators exactly what they may read and write, and lets agents' `reads` and `writes` be checked.

**Provided attributes.** Some facts are known before the process runs and are not the process's to change: whether a learner is a company mentor, their programme or discipline, whether they lead a team, the time available for the course. An attribute with `provided: true` gets its value from the runtime (enrolment data, the LMS, HR records): learner attributes when the person joins the root process, context attributes when the root process starts. Provided attributes are **read-only**: no effect may write them, and no agent profile may list them in `writes`. If the runtime has no value, the `default` is used, or `null` for an optional type; otherwise the person cannot join the process (or, for a context attribute, the process cannot start).

**Groups and relations between groups.** A `Group` has its `members` and the attributes declared in `groupAttributes`. Groups are created by an activity output of type `Group` or `Set<Group>`, usually a `GROUP_FORMATION` activity; whoever forms the groups may also give values to their attributes. Inside a per-group instance, `group.<name>` reads and writes the attributes of that group. A group attribute of type `Group?` or `Set<Group>` is a **relation between groups**: which team challenges which, which pairs review each other's work.

```yaml
- activity: form-teams
  type: GROUP_FORMATION
  performers: { TRAINER: "people(TRAINER)" }
  outputs: [ { name: teams, type: Set<Group> } ]   # each team is formed with its challenger
  effects:
    - { target: context.groups, value: "$output.teams" }

- activity: defend-choice
  type: DISCUSSION
  forEach: "context.groups"                        # one instance per team
  performers:
    TRAINER:  "group.members"                      # the defending team
    LEARNER:  "group.challenger.members"           # the team that challenges it
    OBSERVER: "people(TRAINER)"
```

A relation can also be set later by an effect, e.g. `{ target: group.challenger, value: "..." }` in a per-group activity.

**State paths** address a location in the state, for reading or writing (§4.7):

| Path | Meaning |
| --- | --- |
| `learner.mastery[@sql.select]` | current learner's mastery of `sql.select` |
| `learner.lastScore` | current learner's last score |
| `group.choice` | current group's choice |
| `context.groups` | groups formed so far |
| `process.decision` | an output of the current process (§3.2) |

**Outputs and effects.** An activity's `outputs` are its named results, read as `$output.<name>`. Its `effects` are the only way to change state. Each effect names a `target` path and either:

- `value`: the target is **set** to the value; or
- `append`: the value is **added** to the target, which must be a set. The value can be one element or a set of elements.

```yaml
outputs: [ { name: score, type: Real }, { name: card, type: ToolCard } ]
effects:
  - { target: learner.lastScore, value:  "$output.score" }
  - { target: context.board,     append: "$output.card" }   # add a card to the shared board
```

Effects are applied when the activity instance completes, all in one step: every expression is evaluated on the state as it was before the step, then the targets are written in the order listed. Appends from concurrent instances never conflict: ten learners appending their cards to `context.board` give the same board in any order. Sets from concurrent instances to the same shared target do conflict (the last one wins), and the validator warns about them (§5). Instances of a `SEQUENTIAL` activity are not concurrent: each one sees the effects of the previous turns.

**Where effects may write.** `learner.*` only in per-learner activities, `group.*` only in per-group activities; `context.*` and `process.*` anywhere. A per-group activity records the team's result in `group.*`. To give each member the team's result, follow it with a per-learner update step (§3.3):

```yaml
- activity: share-team-score                     # update step: no performers, no agents
  forEach: "filter(l in people(LEARNER) : any(g in context.groups : l in g.members))"
  effects:
    - { target: "learner.mastery[@D09.criteria]",
        value: "max(learner.mastery[@D09.criteria],
                    avg(g in filter(t in context.groups : learner in t.members) : g.score))" }
```

**Prerequisites** are conditions that must hold for an activity to start, each optionally linked to the `goal` that satisfies it (§3.9).

### 3.8 Artifacts

Cases, drafts, tool cards, making-of records, decision logs and checklists are what learners and trainers produce, and often what a process is about. They are **artifacts**: records created by an activity, linked to the people and agents who produced them, and referenced from state. They are also how work is handed from one person to another.

**Artifact types** are declared once in the model. A type's id is used as a type name, so it is written in PascalCase. A type may declare attributes: the facts about the artifact that the process needs in order to decide what happens next. The content itself (a text, a file, a board card) is held by the engine and is not visible to expressions.

```yaml
artifactTypes:
  - id: ToolCard
    documentation: "One lecturer's experience with an AI tool"
    attributes:
      - { name: tool,     type: String }
      - { name: approved, type: Bool }      # allowed by the institutional guidance
  - id: DecisionLog
    attributes:
      - { name: decision, type: String }    # ACCEPT / ADAPT / REJECT
  - id: Checklist
```

**Producing artifacts.** An activity output whose type is an artifact type creates a new artifact when the instance completes; an output of type `Set<T>`, with `T` an artifact type, creates one artifact per element (e.g. one card per unclear case). The performers fill in the attributes and content. The engine records:

| Built-in attribute | Type | Meaning |
| --- | --- | --- |
| `authors` | `Set<Human>` | the output's `authors` binding if it has one, otherwise all the performers of the instance that produced it |
| `activity` | `Activity` | the activity that produced it |
| `createdAt` | `Timestamp` | when it was produced |

The agents of that instance are recorded too, for traceability (§3.5). An artifact produced by an `invokes` activity or an agent-only activity has no authors.

When not every performer is an author (an observer is present, or the trainer only facilitates), the output names its authors with a binding expression:

```yaml
outputs:
  - { name: record, type: DefenceRecord, authors: "group.members" }   # not the observer
```

**Attributes set by the model.** Some attributes are known from the context and should not be typed in by the performers: the trainee a tutor's plan is about, or the session it belongs to. The output sets them with `set`, a map from attribute names to expressions. They are evaluated when the instance completes, in its scope, and the performers fill in only the other attributes. In a `Set<T>` output, every element gets the same values.

```yaml
outputs:
  - { name: point, type: DecisionPoint, authors: "people(TRAINER)",
      set: { trainee: "learner", session: "context.session" } }      # the tutor fills in the rest
```

**Storing and sharing artifacts.** Effects store references to artifacts in state, typed with the artifact type: a learner's own artifact (`learner.toolCard: ToolCard?`), a team's (`group.matrix: Matrix?`), or a shared collection (`context.board: Set<ToolCard>`) to which instances `append`.

```yaml
- activity: post-tool-card
  type: EXERCISE
  forEach: "people(LEARNER)"
  performers: { LEARNER: "learner" }
  outputs: [ { name: card, type: ToolCard } ]
  effects:
    - { target: learner.toolCard, value:  "$output.card" }
    - { target: context.board,    append: "$output.card" }

- activity: compare-tools
  type: EXERCISE
  forEach: "context.groups"
  performers: { LEARNER: "group.members" }
  uses: "filter(c in context.board : c.approved)"     # the team works on the approved cards
```

**Using artifacts.** `uses` lists the artifacts the performers work on: an expression of an artifact type or a set of them. The engine makes them available to the performers and agents of the instance. Like `resources`, `uses` does not change state. A set literal combines several sources, and `collect` gathers an attribute over a set (§4.5):

```yaml
uses: "[learner.decisionLog, learner.feedbackNotes]"                  # a log and a set of notes
uses: "collect(g in context.groups : g.protocol)"                      # every group's protocol
uses: "[context.board, collect(g in context.groups : [g.matrix, g.defence])]"
```

**Artifacts are immutable.** An artifact never changes after it is produced. A revised draft or an updated log is a new artifact, which an effect stores in place of (or next to) the old one:

```yaml
- activity: reconsider-decision
  forEach: "people(LEARNER)"
  performers: { LEARNER: "learner" }
  uses: "learner.decisionLog"
  outputs: [ { name: revised, type: DecisionLog } ]
  effects:
    - { target: learner.decisionLog, value:  "$output.revised" }
    - { target: learner.logHistory,  append: "$output.revised" }
```

### 3.9 Handlers and remediation

An activity has up to three handlers. Each says what to do (`do`, optional), then where the flow resumes (`then`):

```yaml
onPrerequisiteFailed:
  do: { adaptive: { goals: "goals($missing)" } }   # remediation
  then: pratica                                   # back to the activity itself
  maxAttempts: 2                                   # default 1
```

| Handler | Runs when | If missing |
| --- | --- | --- |
| `onPrerequisiteFailed` | a prerequisite is false when the instance starts | not allowed: an activity has `prerequisites` if and only if it has `onPrerequisiteFailed` |
| `onTimeout` | the instance reaches `duration.max`; it stops and completes with the outputs handed in so far | the instance keeps running |
| `onError` | a tool call fails, an expression error occurs (§4.6), or an output fails its `ensure` (below) | the activity fails, and so does its process instance |

**Time limits over several activities.** The `duration` of a `calls` or `adaptive` activity covers the whole run of the process it starts, so `duration.max` there bounds every activity inside it together. To cap a part of a process (e.g. a 15-minute live segment followed by a debrief that must not be cut), move that part into a process of its own and call it with `duration.max`. On timeout the called process is cancelled, wherever it is, and its outputs are returned as they are.

Handlers act on one instance. The `do` activity of a handler on an activity with `forEach` runs for the same instance: it sees the same `learner` or `group`. It has no `forEach` of its own.

**Where the flow resumes.** `then` is any node of the same process:

| `then` points to | Effect | Example |
| --- | --- | --- |
| the activity itself | it starts again and checks its prerequisites again | retry the exercise after remediation |
| the node after the activity (the target of its outgoing flow, or the next node written in a process without `flows`) | the flow continues as if the activity had completed | skip a timed-out discussion |
| any other node, earlier or later | the flow jumps there | back to the lecture, or forward to the final discussion |

Branches of any parallel block the jump leaves are cancelled. A jump may not enter a parallel block. In an activity with `forEach`, `then` can only be the activity itself or the node after it, because the handler acts on one instance and not on the whole flow. When `maxAttempts` is used up, the activity fails, and so does its process instance.

**What a handled instance keeps.** Performers hand in an activity's outputs while the instance runs, one by one; handing in an output again replaces it. An instance completes normally when its performers say it is done.

- **Timeout keeps the work done so far.** When `onTimeout` fires, the instance stops and completes with the outputs handed in so far; the others are `null` in `$output`. Its effects apply, except those whose expression reads an output that was not handed in: these are skipped, so a timeout never erases a value stored earlier. Artifacts are created for the outputs handed in. A `calls` activity that times out cancels its process instance and returns that process's outputs as they are at that moment; they all count as handed in. Then `do` runs, and the flow resumes at `then`. If `then` is the activity itself, the new instance starts from scratch: what the timed-out instance stored stays, and appends are not undone.
- **The other handlers keep nothing.** An instance that ends through `onPrerequisiteFailed` or `onError` has no `$output`, applies none of its effects and produces no artifacts. When the flow continues as if the activity had completed, the outputs of a `calls` activity's process are not returned either.

The handler's `do` activity is an activity like any other: when it completes it applies its own effects and produces its own artifacts.

```yaml
- activity: annotate-transcript
  forEach: "context.groups"
  performers: { LEARNER: "group.members" }
  duration: { expected: 20min, max: 25min }
  outputs: [ { name: annotation, type: AnnotatedTranscript } ]
  effects:
    - { target: group.annotation, value: "$output.annotation" }   # also on timeout, if handed in
  onTimeout:
    then: check-annotations       # unfinished pairs go on with what they have annotated
```

**Checking outputs.** An output may state a condition it must meet with `ensure`, a predicate over `$output`. Prerequisites are checked before an instance starts; `ensure` is checked when it completes, before its effects. If it is false, the instance ends through `onError` (error code `ENSURE_FAILED`): it applies no effects, and `then: <the activity itself>` lets the performers or the agent do it again. The engine may also check `ensure` when the output is handed in, so that the performers can correct it at once. On timeout, an output that was not handed in is not checked.

```yaml
- activity: form-teams
  type: GROUP_FORMATION
  performers: { TRAINER: "people(TRAINER)" }
  outputs:
    - name: teams
      type: Set<Group>
      ensure: "all(t in $output.teams : size(collect(m in t.members : m.discipline)) == 4
               and t.challenger != null and t.challenger != t
               and count(u in $output.teams : u.challenger == t) == 1)"
  effects:
    - { target: context.groups, value: "$output.teams" }
  onError:
    then: form-teams                # form the teams again
    maxAttempts: 3
```

**Remediation** is what `onPrerequisiteFailed` is for:

1. When an activity starts, its prerequisites are checked once per instance: for each person (`learner`) or group (`group`) of its `forEach`, or once if it has none. If any fail, the handler runs for that instance, with the failed prerequisites in `$missing`.
2. `do` runs the remediation: a hand-written process (`calls`) or an adaptive activity with `goals: "goals($missing)"`, the goals linked to the failed prerequisites.
3. The flow resumes at `then`.

Only the instance that failed does the remediation. The other instances go on, and the activity completes according to its `completion`. Jumping forward is safe because every activity checks its own prerequisites: if the jump skipped something needed, the next check starts another remediation. `maxAttempts` prevents loops.

### 3.10 Adaptive activities

An adaptive activity is defined by goals and constraints. Its content, a **fragment**, is generated at runtime in this same language.

```yaml
adaptive:
  goals: [G1]
  constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC] }
  generator: tutor-sql
  maxIterations: 2
  fallback: pratica-standard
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

**Outputs.** An adaptive activity declares its `outputs` like a plain activity. Every fragment, and the `fallback` process, must declare the same outputs in its interface and returns them like any called process (§3.2). The activity's `$output` holds the outputs of the last fragment that ran (or of the fallback).

**Lifecycle.** Activation → prerequisite check → generation → validation → execution → exit check. If the exit condition is false, a new fragment is generated, up to `maxIterations`. If generation or validation fails, or the exit condition is still false after the last iteration, `fallback` runs. Without a `fallback`, the activity's `onError` runs.

**Validation** of a fragment checks:

- every rule in §5;
- every constraint;
- the people numbers of its interface, role by role, against the performers of the generating instance (e.g. exactly one learner when the instance's only performer is `LEARNER: "learner"`);
- the outputs of the adaptive activity;
- **soundness** (the fragment can always complete, and completes properly), checkable by state-space exploration because fragments are small.

### 3.11 Tools and resources

**Resources** are declared in the model and listed by the activities that use them (`resources: [slides-select]`). They are prepared before the course; what is produced during it is an artifact (§3.8).

- An **educational resource** is material or software for people: a `type` (`DOCUMENT`, `SLIDES`, `VIDEO`, `DATASET`, `INTERACTIVE`, `LINK`, `TOOL`), a `uri`, the goals it `covers`, and optionally difficulty, modality and estimated duration. A `TOOL` is software the performers use during the activity, such as a SQL sandbox or an AI assistant. Using it changes no state.
- A **physical resource** (`ROOM`, `LAB`, `DEVICE`, `OTHER`) has a `capacity`. It is reserved while an instance runs, one unit per instance: a lab with `capacity: 20` holds 20 instances of a per-learner activity at once. To make instances take turns, use `concurrency: SEQUENTIAL` (§3.4) rather than a resource with `capacity: 1`.

**Tools** are external services declared once in the model, with named `inputs` and `outputs`, for when something calls them on the process's behalf:

| Use | Declared in | Effect on state |
| --- | --- | --- |
| agents call a tool | the agent profile's `tools` | none |
| the process calls a tool itself | `Activity.invokes` | the tool's outputs become the activity's `$output.<name>`, which its `effects` can write to state |

```yaml
- activity: export-grades
  invokes: lms-export
  input: { score: "learner.lastScore" }
  forEach: "people(LEARNER)"
```

Tools never change learner, group or context state directly: only an activity's `effects` do. A failed call runs the activity's `onError`.

---

## 4. Expression language

A small language, **pure** (no side effects) and **always terminating**. Expressions become CPN guards, they must be safe for an LLM to generate, and they must be statically type-checkable. It contains only what models need: reading state, comparing, combining conditions, and a few functions over people and sets.

### 4.1 At a glance

| Feature | Examples |
| --- | --- |
| Literals | `0.8`, `3`, `"text"`, `45min`, `1.5h`, `true`, `false`, `null`, `ONLINE_ASYNC`, `OBSERVER`, `[@G1, @G2]` |
| Roots | `learner`, `group`, `context`, `process` |
| State | `learner.attempts`, `learner.mastery[@sql.select]`, `group.choice`, `context.labAvailable`, `process.decision` |
| Variables | `$output.score`, `$attempt`, `$missing` |
| Model elements | `@sql.select`, `@G1` |
| Navigation | `group.challenger.members`, `learner.toolCard.approved`, `c.authors` |
| Arithmetic | `+ - * /` |
| Comparison | `== != < <= > >= in` |
| Logic | `and or not` |
| Functions | `people(R)`, `reached(@g)`, `completed(@a)`, `goals(s)`, `size(s)`, `round(x)`, `min(a, b)`, `max(a, b)`, `now()`, `elapsed(@a)` |
| Binders | `all`, `any`, `count`, `filter`, `collect`, `avg`, e.g. `count(l in people(LEARNER) : l.lastScore >= 0.8)`, `collect(g in context.groups : g.protocol)` |
| Sets | `[learner.decisionLog, learner.feedbackNotes]` (a set literal merges the sets it contains: union) |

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

Root            ::= 'learner' | 'group' | 'context' | 'process'
Variable        ::= '$' IDENT
ElementRef      ::= '@' REF_NAME

Call            ::= IDENT '(' ( Expression ( ',' Expression )* )? ')'
BinderCall      ::= Binder '(' IDENT 'in' Expression ':' Expression ')'
Binder          ::= 'all' | 'any' | 'count' | 'filter' | 'collect' | 'avg'

Literal         ::= NUMBER | STRING | DURATION
                  | 'true' | 'false' | 'null'
                  | CONST_NAME                    /* enum or role constant, e.g. ONLINE_ASYNC, OBSERVER */
                  | SetLiteral
SetLiteral      ::= '[' ( Expression ( ',' Expression )* )? ']'

/* ---- StatePath: writable locations only ---- */
StatePath       ::= Root '.' IDENT ( '[' ElementRef ']' )?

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

**Reserved words:** `and or not in true false null learner group context process all any count filter collect avg`

- **`@` marks references to model elements inside expressions** (competences, goals, strategies, activities and other flow nodes, tools, agent profiles, resources). Without it, `learner.mastery[sql.select]` would be ambiguous. `REF_NAME` is recognised only right after `@`. Outside expressions, in YAML keys that expect a reference, the plain id is written without `@` (§2).
- **Enum and role constants** are written bare (`ONLINE_ASYNC`, `OBSERVER`). Their enumeration is known from the type expected where they appear. Roles form an open enumeration: `TRAINER`, `LEARNER` and the roles the model declares.
- **`[ ]`** is the only collection literal, and collections are sets. Sets do not nest: an element of a set literal that is itself a set contributes its elements, so `[context.board, context.cardNotes]` is the union of the two sets, and `[]` adds nothing.

**Precedence** (lowest to highest): `or`, `and`, `not`, comparisons, `+ -`, `* /`, `.` and `[ ]`.

### 4.3 Types

```text
Bool, Int, Real, String, Duration, Timestamp
Enum constants (ONLINE_ASYNC, ASSESSMENT, ...)
Role                                                     // TRAINER, LEARNER and declared roles
Set<T>                                                   // T is never a set: sets do not nest
Human, Group                                             // runtime records (read-only)
Artifact, and each declared artifact type (ToolCard, ...) // runtime records (read-only)
Competence, LearningGoal, PedagogicalStrategy, Activity, FlowNode,
Resource, Tool, AgentProfile, Prerequisite               // model elements (via @)
T?                                                       // optional: may be null
```

Implicit promotions: `Int → Real`, `T → Set<T>` where a set is expected (a single person in a `BindingExpr`, a single element in an `append`), and every artifact type → `Artifact`. A set literal whose elements have different artifact types has type `Set<Artifact>`: `[learner.ownMaterial, learner.reviewNotes]`.

| Operator | Types |
| --- | --- |
| `+ -` | numeric; `Duration ± Duration`, `Timestamp ± Duration` |
| `* /` | numeric; `Duration * number`, `Duration / number` |
| `< <= > >=` | numeric, `Duration`, `Timestamp` |
| `== !=` | any two values of the same type, or a value and `null` |
| `in` | `T` in `Set<T>` |
| `and or not` | `Bool` |

### 4.4 Roots, navigation and variables

**Roots.**

| Root | Type | Available in |
| --- | --- | --- |
| `learner` | `Human` | per-learner instances, their prerequisites, effects and handlers: the element of `forEach`, whatever role it plays. It does not cross into a process called by the instance; a per-learner activity inside that process has its own `learner` |
| `group` | `Group` | per-group instances, their prerequisites, effects and handlers: the element of `forEach`. Like `learner`, it does not cross into a called process |
| `context` | the context attributes | everywhere |
| `process` | the inputs (read-only) and outputs of the current process (§3.2) | everywhere inside a process with inputs or outputs |

**Navigation** with `.`:

| On | Gives |
| --- | --- |
| a `Human` `h` | its learner model: `h.attempts`, `h.mastery[@sql.select]` (`Real`, 0.0 if never assessed), `h.completed` |
| a `Group` `g` | `g.members` (`Set<Human>`) and its group attributes: `g.choice`, `g.challenger` |
| an artifact `a` | `a.authors` (`Set<Human>`), `a.activity` (`Activity`), `a.createdAt` (`Timestamp`), and the attributes of its type: `a.approved` |

Navigating from `null` gives `null` (§4.6).

**Variables.**

| Variable | Type | Available in |
| --- | --- | --- |
| `$output.<name>` | type of the output (`Activity.outputs`, the called process's outputs with `calls`, or the tool's outputs with `invokes`) | only in `Effect`s, and in an output's `set` and `ensure` |
| `$attempt` | `Int` | inside an activity |
| `$missing` | `Set<Prerequisite>` | inside an `onPrerequisiteFailed` handler |

### 4.5 Built-in functions and binders

| Group | Functions |
| --- | --- |
| People | `people(r: Role): Set<Human>` (the people of the current process in role `r`) |
| Knowledge | `reached(g: LearningGoal): Bool`, `completed(a: Activity): Bool` (both for `learner`), `goals(p: Set<Prerequisite>): Set<LearningGoal>` (the non-null `p.goal` values) |
| Sets | `size(s): Int` |
| Numbers | `round(x)`, `min(a, b)`, `max(a, b)` |
| Time | `now(): Timestamp`, `elapsed(a: Activity): Duration?` |

`reached` and `completed` refer to `learner`, so they are available only where `learner` is. For another person, navigate: `l.mastery[@sql.select] >= 0.7`.

**Binders** introduce a variable that ranges over a finite set:

| Binder | Result |
| --- | --- |
| `all(x in S : pred)` | `true` if every element satisfies `pred` |
| `any(x in S : pred)` | `true` if at least one element satisfies `pred` |
| `count(x in S : pred)` | number of elements that satisfy `pred` |
| `filter(x in S : pred)` | the elements that satisfy `pred` |
| `collect(x in S : expr)` | the set of the values of `expr`. Set values are merged and `null` is dropped, so `expr` of type `T`, `T?` or `Set<T>` gives `Set<T>`: `collect(m in group.members : m.practiceLog)` |
| `avg(x in S : expr)` | average of `expr`, `null` on an empty set |

### 4.6 Semantic rules

1. **Purity.** No expression modifies state. Writes happen only through `Effect` (target path + `value` or `append`).
2. **Termination.** No user-defined functions, no recursion, binders only over finite sets.
3. **Determinism.** The only exception is `now()`.
4. **Null.** An attribute of type `T?` may be `null` (e.g. `learner.lastScore` before any assessment). Arithmetic with `null` gives `null`, and so does navigation from `null` (`group.challenger.members` when there is no challenger). A comparison with `null` is `false`, except `== null` and `!= null`. A `Predicate` that evaluates to `null` counts as `false`. So `learner.lastScore >= 0.8` is simply `false` when there is no score yet.
   - `min` and `max` ignore a `null` argument: `max(x, null)` is `x`; both `null` gives `null`.
   - Sets never contain `null`: a set literal and `collect` drop `null` values, `filter` and binders skip them, and appending `null` adds nothing.
   - A `uses` that evaluates to `null` is the empty set.
5. **Short-circuit.** `and`/`or` evaluate left to right and stop as soon as the result is known.
6. **Runtime errors** (division by zero, a `null` binding or `forEach`): in a `Predicate` the result is `false` and the error is logged. In an `Effect`, `BindingExpr` or `forEach`, the activity's `onError` handler runs (error code `EXPR_ERROR`).
7. **Expected type per slot.** `Predicate` → `Bool`. `BindingExpr` → `Set<Human>`. `forEach` → `Set<Human>` or `Set<Group>`. `uses` → an artifact type, or a set of them. `ValueExpr` in an effect → the type of the target path with `value`, its element type (or the set type) with `append`.

### 4.7 StatePath

A `StatePath` names a location in the state: a root (`learner`, `group`, `context` or `process`), one attribute, and for `mastery` an optional competence (grammar in §4.2).

- Valid: `learner.lastScore`, `learner.mastery[@sql.select]`, `learner.mastery` (every competence), `group.challenger`, `context.groups`, `process.decision`
- Invalid: `learner.attempts + 1` (not a location), `$output.score` (not state), `learner.toolCard.approved` (inside an artifact, which never changes), `group.members` (fixed when the group is formed)
- Not writable: provided attributes (§3.7). They can appear in `reads` but not in `writes` or effect targets.

### 4.8 Examples per slot

```text
# Predicate – individual prerequisite
"learner.mastery[@sql.tables] >= 0.5 and learner.attempts < 3"

# Predicate – group prerequisite
"avg(m in group.members : m.mastery[@sql.select]) >= 0.6"
"any(m in group.members : m.isMentor) and any(m in group.members : not m.isMentor)"

# Predicate – DecisionGateway conditions
"count(l in people(LEARNER) : l.lastScore < 0.6) == 0"
"context.labAvailable and context.remainingTime > 30min"

# Predicate – adaptive activity exit condition
"all(g in [@G1, @G2] : reached(g))"
"learner.decisionLog.decision != \"REJECT\""

# BindingExpr
"people(TRAINER)"                                    // trainer(s) of the current process
"people(OBSERVER)"                                   // observers of the current process
"filter(l in people(LEARNER) : l.mastery[@sql.select] < 0.5)"
"learner"                                            // the person of this instance
"group.challenger.members"                           // the members of the challenging team
"filter(m in people(LEARNER) : m != learner and any(g in context.groups : learner in g.members and m in g.members))"
                                                     // the learner's teammates

# forEach
"people(LEARNER)"
"filter(l in people(LEARNER) : l.toolCard != null)"
"filter(g in context.groups : g.choice != null)"

# uses
"learner.toolCard"
"filter(c in context.board : c.approved and not (learner in c.authors))"
"collect(m in group.members : m.practiceLog)"
"[learner.decisionLog, learner.feedbackNotes]"

# ValueExpr in Effects
"$output.score"
"learner.attempts + 1"
"max(learner.mastery[@sql.select], $output.score)"
"filter(g in context.groups : g != group)"           // for group.rivals: Set<Group>

# ValueExpr in a TimerEvent
"now() + 7d"
```

---

## 5. Validation rules

Checked by the validator on hand-written models and on generated fragments. Rules marked *(warning)* do not make a model invalid.

**Processes and flow**

- Every `ProcessDefinition` has exactly one `StartEvent` and one `EndEvent`.
- A gateway has either one incoming and several outgoing flows (split) or several incoming and one outgoing flow (join).
- Of the outgoing flows of a splitting `DecisionGateway`, exactly one has no `condition` (the default).
- Parallel blocks are structured: every branch from a splitting `ParallelGateway` reaches the same joining `ParallelGateway`.
- A `TimerEvent` has exactly one of `after` and `at`.
- No cycles in `Activity.calls` → `ProcessDefinition` references (no recursion).

**Activities**

- An `Activity` sets at most one of `calls`, `adaptive` and `invokes`.
- A plain `Activity` (none of the three set) either has `type` and at least one performer or agent, or is an update step: no `type`, no performers, no agents, no `outputs`.
- An `Activity` with `invokes` has no performers and no `outputs` of its own: its outputs are the tool's.
- An `Activity` with `calls` has no `outputs` of its own: its outputs are the called process's.
- `input` appears only with `calls` or `invokes`. Its keys are inputs of the called process or of the tool; each value has the input's type; every input with no default and no optional type is given.
- A process used as an adaptive `fallback`, and a generated fragment, have no required inputs.
- In a `ProcessInterface`, input and output names are distinct.
- `forEach` has type `Set<Human>` or `Set<Group>`.
- Only activities with `forEach` have `concurrency` and `completion`. A `CompletionCondition` sets at most one of `atLeast`, `fraction` and `deadline`.
- The `do` activity of a `Handler` has no `forEach`.

**People and roles**

- Role ids are unique and in capitals. `TRAINER` and `LEARNER` are predefined and are not declared again.
- Every key of `performers` and of `ProcessInterface.people` is a predefined or declared role.
- `performers` bindings resolve only to humans.
- A person plays at most one role in a single activity instance.
- When an activity instance with `calls` starts, its performers meet the `people` cardinalities of the called process, role by role. Otherwise its `onError` handler runs.

**State and effects**

- Attribute names are unique within their scope. A group attribute is not named `members`. An artifact type attribute is not named `authors`, `activity` or `createdAt`.
- Every artifact type id is in PascalCase and does not clash with a built-in type name.
- No attribute or output type is a set of sets (`Set<Set<T>>`).
- Only an output whose type is an artifact type, or a set of one, has `authors` and `set`. The keys of `set` are declared attributes of that type (not `authors`, `activity` or `createdAt`), and each value has the attribute's type.
- An expression in `set` does not read the output it belongs to. `ensure` is a `Predicate` and may read every output of the activity.
- An `Effect` has exactly one of `value` and `append`. With `append`, the target has a `Set` type.
- No `Effect` targets a provided attribute, and no agent profile lists one in `writes`.
- An effect target `learner.*` appears only in per-learner activities (and their handlers' `do`); `group.*` only in per-group activities (and their handlers' `do`); `process.<name>` only for an output declared in the interface of the enclosing process (never for an input).
- In an activity with `forEach` and `PARALLEL` concurrency, an effect on `process.*` uses `append`.
- *(warning)* In an activity with `forEach` and `PARALLEL` concurrency, an effect sets (`value`) a `context.*` path: concurrent instances overwrite each other.
- Every process output has a `default` or an optional type.
- In an activity with agents and no performers, every `Effect` target is covered by the `writes` of a declared agent profile.

**Handlers**

- An activity has non-empty `prerequisites` if and only if it has `onPrerequisiteFailed`.
- An activity with `onTimeout` has `duration.max`.
- A `Handler`'s `then` is a node of the same `ProcessDefinition` as its activity.
- A `Handler`'s `then` is not inside a parallel branch that does not also contain its activity (a jump may leave parallel blocks, but not enter one).
- In an activity with `forEach`, a `Handler`'s `then` is the activity itself (the instance starts again) or the next node: the target of the activity's outgoing flow, or in a process without `flows` the node written after it (the instance ends and counts as completed), because the handler acts on one instance and not on the whole flow.
- If an `onPrerequisiteFailed` handler's `do` is an adaptive `Activity` whose goals use `$missing`, then **every** prerequisite of the attached activity has `goal` set, so `goals($missing)` is never empty.

**Adaptation**

- A generated fragment satisfies every field of its `AdaptationSpec`'s `constraints`.
- A generated fragment's `people` cardinalities, role by role, are met by the performers of the adaptive activity instance that generates it. A fragment that breaks this rule is invalid, so generation is retried or `fallback` is used.
- A generated fragment, and the `fallback` process, declare in their interface every output of the adaptive activity, with the same type.

**Expressions**

- Every expression type-checks against the type expected by its slot (§4.6), and every root and variable is used only where it is available (§4.4).

---

## 6. Open decisions

| # | Question | Current position |
| --- | --- | --- |
| 1 | Who generates adaptive fragments (rules, LLM, hybrid), and how much freedom do they have? | The generator is an agent profile (`adaptive.generator`); how it works is up to the agent. Validation is mandatory regardless |
| 2 | Granularity of the learner model | Mastery per competence + schema attributes. Finer means more adaptivity but more states |
| 3 | Cancellation semantics on jumps | Decided: jumps out of a parallel block cancel the other branches (no `SUSPEND`) |
| 4 | Primary concrete syntax (textual, graphical, both) | Textual (valid YAML, §2) used in examples. Textual is easier to generate and version. Lanes and other layout belong to the graphical notation |
| 5 | Deterministic rule for `peer()` | Closed in draft 3: `peer()` removed; pairs are groups |
| 6 | Effects on `learner.*` inside per-group activities | Closed in draft 3: not allowed; team results go in `group.*`, and an update step copies them to members |
| 7 | Mixed prerequisites (with and without `goal`) before an adaptive remediation | Forbidden statically (§5). Alternative: runtime fallback |
| 8 | Engine | Dedicated engine with CPN semantics + late binding. CPN Tools for simulation/verification of static parts |
| 9 | Custom roles with built-in meaning | A role has none. Alternative: a role may `extend` `TRAINER` or `LEARNER`, so that a `FACILITATOR` counts among `people(TRAINER)` |
| 10 | Authors of an artifact | Closed in draft 3: all performers of the producing instance, unless the output names its `authors` with a binding (§3.8) |
| 11 | Revisions of an artifact | A revision is a new, unlinked artifact. Alternative: a built-in `previous` link, set by the output that revises it |
| 12 | Removing from a set | Only `append` exists. A `remove` effect (e.g. take a card off the board) may be added if scenarios need it |
| 13 | Provided attributes that change during the course | Read once, when the person joins. Alternative: the runtime may update them, as an external event |
| 14 | A learner's group | Without `groupOf()`, a learner's teammates and team need `any`/`filter` over `context.groups` (§3.7, §4.8). Alternative: a built-in `h.groups` navigation |
| 15 | `learner` inside a process called per learner | Closed in draft 3: `learner` and `group` do not cross into a called process; the caller passes what is needed as process inputs, e.g. `input: { trainee: "learner" }` (§3.2) |
| 16 | Order of the turns in a `SEQUENTIAL` activity | Chosen by the engine (by default, by id). Alternative: an `orderBy` expression (e.g. by score, or volunteers first) |
| 17 | Instances stopped by `completion` | Cancelled, with nothing kept (§3.4). Alternative: like a timeout, they complete with the outputs handed in so far (e.g. at a `deadline`) |

---

## Appendix A. Metamodel

The classes behind the YAML notation, for tool builders. Section 3 explains what they mean.

### A.1 Notation and mapping to a metamodel

- `T?` optional, `T[]` list, `Set<T>` set, `Map<K,V>` map
- `extends` inheritance, `abstract` non-instantiable
- References to other elements are by id. In the YAML notation a `Ref<T>` attribute holds the plain id (`calls: teaching-segment`); `@` is used only inside expressions

- Classes with `extends` become metamodel classes with inheritance. Multiple inheritance is allowed.
- `abstract class` are abstract metamodel classes.
- Enumerations start with `E` and are declared next to the class that first uses them.
- Primitive types: `Bool`, `Int`, `Real`, `String`, `Duration`, `Timestamp`, `ID`, `URI`, and `DataType` (a type of §4.3 written as text, e.g. `Real?`, `Set<Activity>` or `Set<ToolCard>`).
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
| **Process** | model root, process definitions, interfaces |
| **Flow** | activities, events, gateways, handlers, sequence flows |
| **Knowledge** | competences, learning goals, pedagogical strategies, state schema, prerequisites, effects |
| **Participation** | roles, agent profiles, completion |
| **Artifacts** | artifact types |
| **Resources & Tools** | educational and physical resources, tools |
| **Adaptation** | adaptive specs, constraints |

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
├── SequenceFlow
├── Competence, LearningGoal, PedagogicalStrategy
├── Role
├── AgentProfile
├── ArtifactType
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

class DurationSpec {                      // per activity instance
  expected: Duration?
  max: Duration?
}
```

### A.5 Process

```typescript
class Model extends Element {               // root: everything shared
  roles: Role[]                             // in addition to the predefined TRAINER and LEARNER
  competences: Competence[]
  goals: LearningGoal[]
  strategies: PedagogicalStrategy[]
  artifactTypes: ArtifactType[]
  stateSchema: StateSchema
  agents: AgentProfile[]
  tools: Tool[]
  resources: Resource[]
  processes: ProcessDefinition[]
}

class ProcessDefinition extends Element {
  interface: ProcessInterface
  nodes: FlowNode[]
  flows: SequenceFlow[]
  origin: EProcessOrigin
}

enum EProcessOrigin { AUTHORED, GENERATED }

class ProcessInterface {
  people: Map<Ref<Role>, Cardinality>     // e.g. TRAINER 1..1, LEARNER 2..*; a role not listed: 0..*
  goals: Ref<LearningGoal>[]              // goals the process works towards
  strategies: Ref<PedagogicalStrategy>[]  // strategies the process implements to reach its goals
  inputs: AttributeDef[]                  // given by the calling activity's input; read as process.<name>
  outputs: AttributeDef[]                 // returned to the calling activity as $output
}

class Cardinality {
  min: Int
  max: Int?                               // null = unbounded
}
```

### A.6 Flow

#### Activities

```typescript
abstract class FlowNode extends Element {}

class Activity extends FlowNode {
  type: ETaskType?                        // what is done; omitted with calls, adaptive, or in an update step

  // How the content is defined: at most one of the three. None = a plain activity.
  calls: Ref<ProcessDefinition>?          // R1: detailed in another process
  adaptive: AdaptationSpec?               // R2: generated at runtime
  invokes: Ref<Tool>?                     // the process itself calls a tool
  input: Map<String, ValueExpr>           // with calls or invokes: keys = the process's or tool's inputs; evaluated at start

  performers: Map<Ref<Role>, BindingExpr> // who plays each role, e.g. { LEARNER: "people(LEARNER)" }
  forEach: ValueExpr?                     // Set<Human> or Set<Group>: one instance per element; none = one instance
  concurrency: EConcurrency?              // only with forEach; default PARALLEL
  completion: CompletionCondition?        // only with forEach; none = all instances
  modality: EModality?
  duration: DurationSpec?
  prerequisites: Prerequisite[]
  effects: Effect[]
  contributes: Ref<LearningGoal>[]        // documentation for authors and generators
  resources: Ref<Resource>[]              // material and tools used; physical resources are reserved
  agents: Ref<AgentProfile>[]             // agents the activity needs (§3.5)
  uses: ValueExpr?                        // artifacts the performers work on (§3.8)
  outputs: OutputDef[]                    // named results, read as $output.<name>
  onPrerequisiteFailed: Handler?          // §3.9
  onTimeout: Handler?                     // duration.max reached; the instance completes with the outputs handed in
  onError: Handler?                       // tool or expression error
}

enum EConcurrency { PARALLEL, SEQUENTIAL }
enum ETaskType  { LECTURE, STUDY, EXERCISE, ASSESSMENT, DISCUSSION, FEEDBACK, APPROVAL, GROUP_FORMATION }
enum EModality  { IN_PERSON, ONLINE_SYNC, ONLINE_ASYNC }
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

class DecisionGateway extends Gateway {}  // first true condition, in flow order; else the flow without condition

class ParallelGateway extends Gateway {}  // run all branches / wait for all branches

class SequenceFlow extends Element {
  source: Ref<FlowNode>
  target: Ref<FlowNode>
  condition: Predicate?                   // only on flows leaving a DecisionGateway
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

class StateSchema {
  learnerAttributes: AttributeDef[]       // one copy per learner
  groupAttributes: AttributeDef[]         // one copy per group
  contextAttributes: AttributeDef[]       // one shared copy
}

class AttributeDef extends Element {
  type: DataType
  default: ValueExpr?
  provided: Bool                          // set by the runtime, read-only (§3.7); default false
}

class OutputDef extends AttributeDef {    // an activity output
  authors: BindingExpr?                   // artifact outputs only; default: all performers of the instance
  set: Map<String, ValueExpr>             // artifact outputs only: attributes set by the model, not by the performers
  ensure: Predicate?                      // checked at completion; false → onError (ENSURE_FAILED)
}

class Prerequisite {
  condition: Predicate                    // checked per instance, see §3.9
  goal: Ref<LearningGoal>?                // the goal that satisfies this prerequisite
}

class Effect {
  target: StatePath
  value: ValueExpr?                       // exactly one of value / append
  append: ValueExpr?                      // target is a Set; adds one element or a set
}
```

### A.8 Participation

```typescript
class Role extends Element {}             // TRAINER and LEARNER are predefined; ids in capitals

class AgentProfile extends Element {
  tools: Ref<Tool>[]                      // tools the agent may call
  reads: StatePath[]                      // state the agent may read
  writes: StatePath[]                     // state the agent may write (implies read); never provided attributes
}

class CompletionCondition {               // at most one field; none = all instances
  atLeast: ValueExpr?                     // → Int
  fraction: ValueExpr?                    // → Real in [0, 1]
  deadline: ValueExpr?                    // → Duration since the activity started
}
```

### A.9 Artifacts

```typescript
class ArtifactType extends Element {      // id in PascalCase, used as a type name
  attributes: AttributeDef[]              // set when an artifact is produced; never changed
}
```

Built-in attributes of every artifact (`authors`, `activity`, `createdAt`) are listed in §3.8. Artifacts themselves are runtime records (see [Execution Semantics](lpmn-execution-semantics.md) §1.5).

### A.10 Resources & Tools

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

enum EResourceType { DOCUMENT, SLIDES, VIDEO, DATASET, INTERACTIVE, LINK, TOOL }

class PhysicalResource extends Resource {
  type: EPhysicalResourceType
  capacity: Int
}

enum EPhysicalResourceType { ROOM, LAB, DEVICE, OTHER }

class Tool extends Element {               // an external service called by agents or by invokes
  inputs: AttributeDef[]
  outputs: AttributeDef[]
}

```

### A.11 Adaptation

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

## Appendix B. Changes from draft 2

Draft 3 first extends the language where the scenario models of draft 2 ([v2/examples](../v2/examples/)) had to work around it, then simplifies it. The changes from draft 1 to draft 2 are in [draft 2, Appendix B](../v2/learning-process-language-spec-v2.md#appendix-b-changes-from-draft-1).

**Extensions**

| Step | Change | Motivation |
| --- | --- | --- |
| 1 | **Process outputs.** `ProcessInterface.outputs` (`AttributeDef`s with a default or an optional type). Effects inside the process write them as `process.<name>`, a new state root. They become the `$output` of the `calls` activity, which has no `outputs` of its own. Activities with `forEach` may only `append` to them. An adaptive activity's outputs must be declared by every fragment and by the `fallback` | A `calls` activity had no `$output`, so what was decided inside a subprocess (the trainee's decision in SCN03) had to be entered again afterwards |
| 2 | **Custom roles.** `Model.roles` declares `Role` elements next to the predefined `TRAINER` and `LEARNER`; `ERole` is replaced by `Ref<Role>` in `performers`. A called process takes its people from the calling activity's performers, role by role | Observers and facilitators (SCN03, SCN04, SCN05) could not be bound as performers |
| 3 | **forEach.** `Activity.forEach` says which people or groups the instances run for. `learner` is always the element of `forEach`, whatever role it plays | It was implicit which people an instance ran for, and what `learner` meant when the learner played `TRAINER` (SCN03 `teach-segment`) |
| 4 | **Provided attributes.** `AttributeDef.provided`: the runtime sets the value (learner attributes when a person joins, context attributes at the start), and it is read-only for effects and agents | Facts known at the start (mentor or teacher, programme, team leader) had to be collected by an extra activity (SCN02 `register-role`) or given a misleading default |
| 5 | **Group attributes and group relations.** `StateSchema.groupAttributes`, read and written as `group.<name>` in per-group instances and as `g.<name>` on any group. Attributes of type `Group?` or `Set<Group>` relate groups. Groups formed by an output can carry attribute values | No way to say which team challenges which (SCN04 `defend-choice`), or to store a team result once rather than on every member |
| 6 | **Artifacts and `append`.** `Model.artifactTypes` declares `ArtifactType`s with attributes; their ids are types. An output of an artifact type creates an immutable artifact with `authors`, `activity` and `createdAt`. `Activity.uses` lists the artifacts worked on. `Effect` gets `append`, which adds to a set-typed target and commutes across concurrent instances | Cases, drafts, tool cards, making-of records, decision logs and checklists were `String?` attributes, and a card could not be added to a shared board |

**Simplifications**

| Step | Change | Removed |
| --- | --- | --- |
| 7 | **No execution mode.** `forEach` alone decides the instances: none = one instance, a set of people = per learner, a set of groups = per group. `forEach` has no default | `mode`, `EExecutionMode` (`SINGLE`, `PER_PARTICIPANT`, `PER_GROUP`, `SHARED`) |
| 8 | **One name per thing.** `learner` and `group` are both the instance's element (a `Human`, a `Group`) and the state root; `people(R)` gives the people of a role | `$self`, `$group`, `$process.trainers`, `$process.learners`, `mastery()` |
| 9 | **One people map.** `ProcessInterface.people: Map<Ref<Role>, Cardinality>` for every role | `trainers`, `learners` and `roles` in the interface |
| 10 | **Hand-offs are artifacts.** A submission and its review are an artifact produced by one activity and `used` by the next. Layout is left to the graphical notation | `MessageFlow`, `IMessage`, `Lane`, the abstract `Flow` |
| 11 | **Tools for people are resources.** Software the performers use is an `EducationalResource` of type `TOOL`. `Tool` is only for services called by agents or by `invokes` | `Activity.tools` |
| 12 | **Decisions in flow order.** Conditions are checked in the order the flows are listed; the default is the one flow without a condition | `SequenceFlow.order`, `DecisionGateway.defaultFlow` |
| 13 | **No per-member effects in per-group activities.** Team results go in `group.*`. New **update step** (an activity with only effects) to copy them to members | `learner.*` effects applied to every member |
| 14 | **Simpler completion.** `completion` is one of `atLeast`, `fraction`, `deadline`, or nothing (all). `duration` is per instance, `completion.deadline` for the whole activity. When the activity completes, unfinished instances are cancelled | `EConditionKind`, `ALL`, `CompletionCondition.value` |
| 15 | **No engine-defined people functions.** Pairs are groups | `peer()`, `groupOf()` |
| 16 | **No unused interface fields.** `contributes` is a plain list of goals | `ProcessInterface.prerequisites`, `GoalContribution`, `expectedDelta` |
| 17 | **One feedback type.** Who gives the feedback is said by the performers | `TRAINER_FEEDBACK` |

**Later additions**

| Step | Change | Motivation |
| --- | --- | --- |
| 19 | **Concurrency of instances.** `Activity.concurrency` (`EConcurrency`: `PARALLEL`, default, or `SEQUENTIAL`) for activities with `forEach`. Sequential instances run one at a time, in an order chosen by the engine; each checks its prerequisites at the start of its turn. The append-only rule for `process.*` and the overwrite warning apply only to `PARALLEL` | Turn-by-turn activities (trainees teaching in turn in SCN03, teams defending in turn in SCN04) were forced with a physical resource of `capacity: 1` |

| 20 | **Clarifications from the migration of the six scenarios** ([evaluation](draft3-evaluation.md), A1–A9): a handler's `do` applies its own effects (§3.9); a `Set<T>` output of an artifact type creates one artifact per element, and an output may name its `authors` (`OutputDef`, closing open decision 10) (§3.8); `null` in `min`/`max`, sets and `uses` (§4.6); mixed artifact set literals are `Set<Artifact>` (§4.3); "the node after" in a process without `flows` (§3.9, §5); `learner` and `group` do not cross into called processes (§4.4); one person in several instances or several process roles (§3.4); **valid YAML notation**: plain ids instead of `@id` outside expressions, quoted `T?` types (§2) | The draft-3 models could not be parsed by YAML tools, and the three migrations ran into the same unclear rules |
| 21 | **Timeout keeps outputs** ([evaluation](draft3-evaluation.md), G2). On `onTimeout` the instance completes with the outputs handed in so far; effects that read a missing output are skipped; a timed-out `calls` returns its process's outputs as they are. `onTimeout` only says what to do next (§3.9) | In five scenarios the work done before time ran out (an annotation, a protocol, a worksheet, a test report) was lost, or needed an extra "hand in" step as the handler's `do` |
| 22 | **`collect` and set union** ([evaluation](draft3-evaluation.md), G1). A `collect(x in S : expr)` binder gathers values over a set; sets do not nest, so a set literal of sets is their union, which also lets `uses` combine several sources in one expression (§4.2, §4.5, §3.8). The evaluation's alternative, a list of expressions in `uses`, is not needed: the set literal works in every slot (`uses`, bindings, `append`) | Five scenarios could not reach "every group's protocol" or "the members' records", nor list artifacts of several collections together; they kept extra shared collections filtered by `authors` |
| 23 | **Process inputs** ([evaluation](draft3-evaluation.md), G3). `ProcessInterface.inputs`, given by the calling activity's `input` (evaluated when its instance starts) and read-only as `process.<name>`. `input` is an `Activity` key shared by `calls` and `invokes`, so `invokes` is now just the tool. Closes open decision 15 (§3.2, §3.3, §3.11). Removed: `ToolInvocation` | Three scenarios could not reach the instance's subject inside a called process (the trainee's plan, the team's matrix, the author's materials), and had to search shared collections |
| 24 | **Shaping outputs** ([evaluation](draft3-evaluation.md), G5). An output may `set` attributes of the artifacts it creates from expressions (§3.8), and `ensure` a predicate, checked at completion, that runs `onError` if false (§3.9). The third part of G5, one artifact per element of a `Set<T>` output, was already stated in step 20 | The trainee and session of a tutor's plan were typed in by hand (SCN03); the rules on formed teams were only documentation (SCN04); a mentor's unclear cases were one bundled artifact (SCN06) |
| 25 | **Time limits over several activities** ([evaluation](draft3-evaluation.md), G7). Stated that `duration.max` on a `calls` or `adaptive` activity bounds the whole run of the called process; a part of a process is capped by moving it into a process of its own (§3.9). No new construct | SCN03 needed a 15-minute cap on a segment of three activities and could only cap the last one |

**Other**

| Step | Change |
| --- | --- |
| 18 | Effects are evaluated on the state before the activity completes and applied in order; navigation from `null` gives `null`; an instance ended by a handler applies no effects and returns no outputs; a decision has no `learner`; validation rules grouped by topic, with warnings; the §2 example shows the new constructs; §3.8 (artifacts) is new, so handlers, adaptive activities and tools are now §3.9–§3.11 |
