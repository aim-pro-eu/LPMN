# Learning Process Modeling Language — Specification (draft 5)

A BPMN-like language for modeling learning processes (courses, workshops, exercises, assessments), in person, online or blended. Coloured Petri Nets (CPN) are the backbone for execution and simulation.

**Status:** fifth working draft, Dec 2026: draft 4.5 made easier to read and write, with no change to how models execute. Draft 4 is [learning-process-language-spec-v4.md](../v4/learning-process-language-spec-v4.md). What changed, and why, is listed in [Appendix B](#appendix-b-changes-from-draft-4); the proposals behind it are in [readability-proposals.md](../v4/readability-proposals.md).

**Audience.** This document is for people who write models: course designers, trainers, and generators of adaptive fragments. Read §2 for a first example, then §3: §3.0 tells you which construct to use, and §3.1–§3.7 are the core of the language. Sections marked *(advanced)* can wait until a model needs them. [Appendix C](#appendix-c-quick-reference) is a one-page reference of every key. The class listings are in [Appendix A](#appendix-a-metamodel), for tool builders. How models execute (runtime model, CPN mapping) is in [LPMN Execution Semantics](lpmn-execution-semantics.md).

---

## Contents

1. [Overview](#1-overview)
2. [A first example](#2-a-first-example)
3. [Language guide](#3-language-guide)
4. [Expression language](#4-expression-language)
5. [Validation rules](#5-validation-rules)
6. [Open decisions](#6-open-decisions)
- [Appendix A. Metamodel](#appendix-a-metamodel)
- [Appendix B. Changes from draft 4](#appendix-b-changes-from-draft-4)
- [Appendix C. Quick reference](#appendix-c-quick-reference)

---

## 1. Overview

### 1.1 Requirements

| # | Requirement | Main constructs |
| --- | --- | --- |
| R1 | **Hierarchy**: an activity can be detailed in a linked diagram, which receives data from it and can return results to it | `detailedIn` (§3.3), process interface, inputs and outputs (§3.2) |
| R2 | **Real-time adaptation**: abstract activities defined by goals, constraints and prerequisites, realised at runtime. A failed prerequisite triggers a remediation path that may rejoin the main flow at a different point | `adaptive` (§3.10), `requires` and handlers (§3.9) |
| R3 | **Roles and participants**: who does what. `TRAINER`, `LEARNER` and model-defined roles are interchangeable among people. Software agents are not roles: an activity declares which agents it needs | `roles`, `performers`, `forEach` (§3.4), `agents` (§3.5) |
| R4 | **Tools, resources and artifacts**: educational resources and tools linked to activities, external services declared in advance, and the artifacts that learners and trainers produce | `resources`, `services`, `invokes` (§3.11), `artifactTypes` (§3.8) |

### 1.2 Three levels

1. **Notation** (concrete syntax): a YAML-based text format, used throughout this document. It is the normative syntax; a graphical notation is a view generated from it (open decision 4).
2. **Metamodel** (abstract syntax): the concepts and their relations, listed in [Appendix A](#appendix-a-metamodel). YAML keys are the metamodel's attribute names. The notation's shorthands (§2) are expanded into the metamodel's form when a model is read.
3. **Semantics**: every construct translates to CPN. The runtime model and the CPN mapping are in [LPMN Execution Semantics](lpmn-execution-semantics.md). Authors do not need it to write models.

### 1.3 Principles

- **Every construct has a CPN translation.** Constructs that cannot be compiled ahead of time (adaptive activities) have a fixed CPN interface whose content is bound at runtime.
- **One contract for authors and generators.** Fragments generated at runtime are written in the same language and go through the same compiler and validator as hand-written diagrams.
- **Structured control flow.** A process is a sequence of nodes, and `parallel`, `decision`, `choice`, `forEach` and `repeat` blocks nest inside it. Every block has one entry and one exit by construction, so there are no flows to connect and no gateways to pair. Only handlers jump (§3.9).
- **Pure expressions.** Conditions, prerequisites and bindings never change state. State changes only through an activity's outputs (`storeIn`, `appendTo`) and `effects`.
- **Small marking.** Only what is needed to decide *what can happen next* becomes a CPN token. History, details and the content of artifacts are engine-side records.
- **One way to say each thing.** No construct duplicates another: one name per concept, one way to repeat a step for each person or group (`forEach`), one way to repeat it over time (`repeat`), one way to hand work over (artifacts). The notation has a few shorthands for what models write most often (§2); each has exactly one expansion, so a model always has one meaning, and a formatter can show it in full.
- **Names say what the reader sees.** A key means one thing wherever it appears, and is named for what it does in a course, not for how it is executed.

### 1.4 Terminology

- **Role**: a responsibility in a given activity (`TRAINER`, `LEARNER` or a role the model declares). **Participant**: who someone is, a person or a software agent. A role is never an attribute of a participant.
- **Instance**: one execution of an activity. An activity with `forEach` has one instance per element, and each instance is one **run** of the one-activity block that the activity stands for (§3.4); otherwise it has one instance.
- **Run**: one execution of the sequence of a `forEach` block, for one element.
- **Iteration**: one execution of the sequence of a `repeat` block.
- **Per-learner / per-group activity**: an activity whose `forEach` ranges over people / over groups, or any activity inside a `forEach` block that does.
- **Update step**: a node that only applies effects, written `update:` (§3.3).
- **Course state**: the state shared by everyone in a course, read and written as `course.*` (§3.7).
- **Artifact**: something a learner, a trainer or an agent produces during an activity (a draft, a tool card, a decision log). It is recorded with its producer and can be referenced from state.
- **Remediation**: the recovery path taken when prerequisites fail.
- **Fragment**: a process generated at runtime by an adaptive activity.
- **Block**: a `parallel`, `decision`, `choice`, `forEach` or `repeat` node, which contains one or more sequences of nodes. A **branch** is one of these sequences in a `parallel`, `decision` or `choice` block.
- **Choice**: the option a person picks in a `choice` block while the process runs (§3.6).

---

## 2. A first example

An introductory SQL course: a lecture, personalised practice that produces a solution, automatic grading, a review in pairs, a recap lecture if the class scored low, and a final discussion of the solutions.

```yaml
model: sql-course
roles:
  - { id: OBSERVER, name: "Observer", description: "Watches and takes notes; is not assessed" }
competences:
  - { id: sql.tables }
  - { id: sql.select }
goals:
  - { id: G-tables, competence: sql.tables, targetLevel: 0.5 }
  - { id: G-select, competence: sql.select, targetLevel: 0.7 }
strategies:
  - { id: worked-examples, name: "Worked examples" }
  - { id: peer-learning,   name: "Peer learning" }
artifactTypes:
  - id: SqlSolution
    attributes:
      - { name: exercise,    type: String }
      - { name: passesTests, type: Bool }
state:
  learner:
    - { name: priorSql,  type: Bool,               external: true }   # known at enrolment, read-only
    - { name: lastScore, type: Real | null,        default: null }
    - { name: solution,  type: SqlSolution | null, default: null }
  course:
    - { name: gallery,   type: Set<SqlSolution>,   default: [] }
    - { name: groups,    type: Set<Group>,         default: [] }      # review pairs
agents:
  - id: sql-tutor
    services: [sql-sandbox]
    reads: [learner.mastery]
    writes: [course.groups]
  - id: grader
    writes: [learner.mastery, learner.lastScore]
services:
  - id: sql-sandbox                        # called by the tutor agent
    inputs:  [ { name: query,  type: String } ]
    outputs: [ { name: result, type: String } ]
resources:
  - { id: slides-select, type: slides, uri: "https://example.org/sql/select.pdf", goals: [G-select] }
  - { id: sandbox-web,   type: tool,   uri: "https://example.org/sql/sandbox" }   # used by learners

process: intro-sql
interface:
  people: { TRAINER: { min: 1, max: 1 }, LEARNER: { min: 2 }, OBSERVER: { min: 0, max: 2 } }
  goals: [G-select]
  strategies: [worked-examples, peer-learning]
sequence:                                  # the nodes run in the order written
  - activity: explain-select
    type: LECTURE
    modality: IN_PERSON
    performers: [TRAINER, LEARNER, OBSERVER]   # everyone in each of these roles
    resources: [slides-select]

  - activity: practise
    adaptive:
      goals: [G-select]
      constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC],
                     strategies: [worked-examples] }
      generator: sql-tutor
      maxIterations: 2                     # until defaults to reached(@G-select)
      fallback: standard-practice          # a hand-written process, not shown
    forEach: people(LEARNER)               # one instance per learner
    doneWhen: { fraction: 0.8 }
    performers: { LEARNER: learner }       # with agents, performers are written out
    agents: [sql-tutor]
    resources: [sandbox-web]
    outputs:                               # every fragment must return it
      - { name: solution, type: SqlSolution, storeIn: learner.solution, appendTo: course.gallery }
    requires:
      - condition: learner.priorSql or learner.mastery[@sql.tables] >= 0.5
        goal: G-tables
    onUnmet:
      do: { adaptive: { goals: goals($missing), generator: sql-tutor } }
      retry: true                          # back to practise, which checks the prerequisite again
      maxAttempts: 2

  - activity: grade
    type: ASSESSMENT
    forEach: filter(l in people(LEARNER) where l.solution != null)   # only who has a solution
    agents: [grader]                       # no performers: the agent does the task
    uses: learner.solution
    outputs: [ { name: score, type: Real, storeIn: learner.lastScore } ]
    effects:
      - target: learner.mastery[@sql.select]
        value: max(learner.mastery[@sql.select], $output.score)

  - activity: form-pairs
    type: GROUP_FORMATION
    agents: [sql-tutor]
    outputs: [ { name: pairs, type: Set<Group>, storeIn: course.groups } ]

  - activity: peer-review
    type: FEEDBACK
    forEach: course.groups                 # one instance per pair; the performers are its members
    uses: filter(s in course.gallery where any(a in s.authors where a in group.members))

  - decision:                              # no else: if the class did well, nothing runs
      - if: avg(l.lastScore for l in people(LEARNER)) < 0.6
        then:
          - activity: recap
            type: LECTURE
            modality: IN_PERSON
            performers: [TRAINER, LEARNER]

  - activity: final-discussion
    type: DISCUSSION
    modality: IN_PERSON
    performers: [TRAINER, LEARNER, OBSERVER]
    uses: course.gallery
```

**Notation conventions.** The text format is the normative concrete syntax (open decision 4). A graphical notation, if any, is generated from it: lanes and layout are derived from the model, not written in it.

- Keys are the attribute names of the metamodel (Appendix A). Optional attributes can be left out.
- A process's body is its `sequence`: a list of nodes, run in the order written.
- An activity, an update step or a timer starts with its kind and id: `activity: practise`, `update: share-team-score`, `timer: one-week-later`. A block starts with its kind, whose value is its branches: `parallel: [[...], [...]]`, `decision: [{ if: ..., then: [...] }, { else: [...] }]`, `choice: [{ option: ..., then: [...] }, ...]` with `by` next to it. A `forEach` block gives its expression and its `sequence`: `{ forEach: people(LEARNER), sequence: [...] }`, and a `repeat` block its condition and its `sequence`: `{ repeat: { until: ..., maxIterations: n }, sequence: [...] }` (§3.6). Every branch and every `sequence` is again a list of nodes, so blocks nest.
- A reference to another element of the model is written as its plain id where the key expects a reference: `detailedIn: teaching-segment`, `goals: [G-select]`, `resumeAt: practise`. Inside expressions, references are marked with `@` (`learner.mastery[@sql.select]`, §4.2).
- Expressions (§4) are written as plain YAML values: `forEach: people(LEARNER)`, `if: course.labAvailable`. Quote one only when YAML requires it: when it starts with `[`, `{`, `@` or `"`, or contains `: ` or ` #`, or, inside a flow mapping `{ ... }` or a flow list `[ ... ]`, contains `,`, `[`, `]`, `{` or `}`. Such expressions read best in block style, one key per line, as for the effect of `grade` above; a long one can be a `>-` block.
- An optional type is written `T | null` (`type: Real | null`). It is the type `T?` of §4.3, spelled so that it needs no quotes (a `?` inside a flow mapping is YAML syntax).
- Ids follow the conventions of §3.12: activities are verb–object (`form-pairs`), goals are `G-` and a verb or topic (`G-select`), attribute names are camelCase.
- A model with several processes lists them under `processes:`, since a YAML mapping cannot repeat the `process:` key.

**Shorthands.** A few things are written so often that the notation has a short form for them. Each stands for exactly one long form, which is what the metamodel holds:

| Short form | Stands for | See |
| --- | --- | --- |
| `performers: [TRAINER, LEARNER]` | `performers: { TRAINER: people(TRAINER), LEARNER: people(LEARNER) }`; a list may also hold maps, `[TRAINER, { LEARNER: learner }]` | §3.4 |
| no `performers` and no `agents`, in a per-learner activity | `performers: { LEARNER: learner }` | §3.4 |
| no `performers` and no `agents`, in a per-group activity | `performers: { LEARNER: group.members }` | §3.4 |
| output `storeIn: P` / `appendTo: P` | an effect `{ target: P, value: $output.<name> }` / `{ target: P, append: $output.<name> }`, before the activity's own `effects` | §3.7 |
| handler `retry: true` | `resumeAt: <the activity itself>` | §3.9 |
| `onTimeout: continue` (any handler) | the empty handler `{}`: stop and go on after the activity | §3.9 |
| `onError: retry` (any handler) | `{ retry: true }` | §3.9 |

**What the example shows.**

| Element | Shows |
| --- | --- |
| `roles`, `explain-select` | a custom role (`OBSERVER`) and an activity with everyone in three roles (§3.4) |
| `priorSql` | an attribute that comes from outside the course and is read-only (§3.7) |
| `practise` | an adaptive activity, run once per learner, with an AI tutor, a tool resource, a prerequisite, a remediation, and an artifact stored for the learner and added to a shared collection (§3.5, §3.7, §3.8, §3.9, §3.10, §3.11) |
| `grade` | an activity done by an agent alone, run only for the learners in its `forEach`, whose output updates the learner model (§3.4, §3.7) |
| `form-pairs`, `peer-review` | groups formed by an agent, and an activity run once per group on the group's artifacts, with the default performers (§3.4, §3.7, §3.8) |
| the `decision` before `final-discussion` | a decision block with one conditioned branch and no `else` (§3.6) |

---

## 3. Language guide

Each section explains one concept with its YAML form. The full list of attributes is in Appendix A, and every key is on one page in [Appendix C](#appendix-c-quick-reference). §3.0–§3.7 are the core of the language. Sections and paragraphs marked *(advanced)* cover limits, failures, revisions and runtime generation; a first model rarely needs them.

### 3.0 Which construct do I use?

| I want to… | Use | See |
| --- | --- | --- |
| do something with everyone at once | an activity with all the roles as performers: `performers: [TRAINER, LEARNER]` | §3.4 |
| do something once per learner or per group | `forEach` on the activity | §3.4 |
| have several steps per learner or per group | a `forEach` block | §3.6 |
| take turns, one learner or team after the other | `inTurn: true` with `forEach` | §3.4 |
| let different people do different things at the same time | a `parallel` block | §3.6 |
| branch on the state, for the whole class | a `decision` block | §3.6 |
| branch on the state, per learner or per group | a `decision` block inside a `forEach` block | §3.6 |
| let a person pick the path | a `choice` block | §3.6 |
| redo something until it is good enough | a `repeat` block | §3.6 |
| redo something after it went wrong | a handler with `retry: true` | §3.9 |
| make sure someone is ready before a step | `requires` and `onUnmet` | §3.9 |
| hand work from one person to another | an artifact output, then `uses` | §3.8 |
| keep a result for later | `storeIn` or `appendTo` on the output | §3.7 |
| copy or compute state, with nobody doing anything | an update step, `update:` | §3.3 |
| detail a step in its own diagram | `detailedIn` | §3.2, §3.3 |
| let the system generate a step for a learner | `adaptive` | §3.10 |
| wait | a `timer` | §3.6 |

### 3.1 Model

A model is one file. It declares once everything its processes share:

| Key | Content | See |
| --- | --- | --- |
| `roles` | roles in addition to `TRAINER` and `LEARNER` | §3.4 |
| `competences` | what can be learned, optionally in a hierarchy (`parent`) | §3.7 |
| `goals` | a target mastery level for a competence | §3.7 |
| `strategies` | pedagogical strategies that processes can implement | §3.7 |
| `artifactTypes` | the kinds of artifact that activities produce | §3.8 |
| `state` | the variables kept per learner, per group and for the whole course | §3.7 |
| `agents` | agent profiles | §3.5 |
| `services`, `resources` | external services, and learning material, tools for people, rooms, labs | §3.11 |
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
    - { name: trainee, type: Person }
    - { name: plan,    type: SegmentPlan | null, default: null }
  outputs:                                       # results returned to the calling activity
    - { name: decision, type: String | null, default: null }
sequence: [ ... ]                                # the nodes, run in order
```

- **People.** The people of a process are grouped by role, and `people(R)` gives those in role `R` (`people(TRAINER)`, `people(LEARNER)`, `people(OBSERVER)`). The interface's `people` says how many each role needs; a role it does not list may have any number of people, including none. For the root process the people are set when it is started. For a process run by an activity (`detailedIn` or `adaptive`), they are that activity instance's performers, role by role.
- **Goals and strategies.** The interface states which goals the process works towards and which pedagogical strategies it implements to reach them (§3.7).
- **Inputs and outputs.** The interface can declare named data that the process receives, and named results that it returns (below).
- **Sequence.** The process's body is a list of nodes: activities and update steps (§3.3), timers, and blocks that contain further lists of nodes (§3.6).
- **Single entry and exit.** A process starts with the first node of its sequence and ends when the last one has ended. Every block also has one entry and one exit, so there are no start or end events to write. This keeps processes composable and easy to validate.

**Process inputs.** A called process does not see the calling instance's `learner` or `group` (§4.4). What it needs from the caller is passed as inputs. Each input has a name and a type, and optionally a default. The calling activity gives their values in `with`, evaluated when its instance starts, in that instance's scope (its `learner` or `group`). Inside the process, inputs are read as `process.<name>` and cannot be written:

```yaml
- activity: teach-segment                     # in the calling process
  detailedIn: teaching-segment
  forEach: people(LEARNER)
  with: { trainee: learner, plan: learner.segmentPlan }

- activity: open-segment                      # inside teaching-segment
  uses: process.plan
```

An input with no default and no optional type must be given by every activity that calls the process. The inputs of the root process are given by the runtime when it is started, like its people. A process with required inputs cannot be the `fallback` of an adaptive activity, nor a generated fragment, since nothing passes them.

**Process outputs.** Whatever is decided inside a process can be returned to the activity that runs it. Each output has a name, a type and a default. Inside the process, an activity writes it as `process.<name>`, with `storeIn` or an effect (§3.7). When the process ends, its outputs become the calling activity's `$output.<name>`, which the activity's own effects can store:

```yaml
# inside teaching-segment
- activity: decision-point
  type: EXERCISE
  performers: [TRAINER, LEARNER]
  outputs: [ { name: decision, type: String, storeIn: process.decision } ]   # ACCEPT / ADAPT / REJECT

# in the calling process
- activity: teach-segment
  detailedIn: teaching-segment
  forEach: people(LEARNER)
  performers: { TRAINER: learner, LEARNER: filter(p in people(LEARNER) where p != learner) }
  with: { trainee: learner, plan: learner.segmentPlan }
  effects:
    - { target: learner.lastDecision, value: $output.decision }
```

An output that is never written keeps its default, so every output has a `default` or an optional type (`T?`, default `null`). An activity whose instances run in parallel can only `append` to an output (§3.7), since its instances would otherwise overwrite each other.

### 3.3 Activities

An activity is a learning step that people, agents or a service carry out. Its `type` says what is done: `LECTURE`, `STUDY`, `EXERCISE`, `ASSESSMENT`, `DISCUSSION`, `FEEDBACK`, `APPROVAL`, `GROUP_FORMATION`, or a type the model declares (below). At most one of three keys says how its content is defined:

| Key | Meaning | `$output` comes from | Example |
| --- | --- | --- | --- |
| none | plain activity, done by its performers and/or agents | the activity's `outputs` | lecture, exercise, grading |
| `detailedIn: <process>` | runs another process, which details it (hierarchy) | the called process's outputs | a workshop detailed in its own diagram |
| `adaptive: { ... }` | its content is generated at runtime from goals and constraints (§3.10) | the activity's `outputs`, returned by the fragment | personalised practice |
| `invokes: <service>` | the process calls a service itself, with no performers (§3.11) | the service's outputs | export grades to the LMS |

With `detailedIn` and `invokes`, `with` gives the values of the process's or the service's inputs: `with: { trainee: learner }`.

`type` can be left out with `detailedIn` or `adaptive`, since the called or generated process may contain several kinds of activity.

Activities can be used to model **learning process structure** (modules in a course, sessions in a workshop to be detailed with `detailedIn` or `adaptive`) or **learning steps** (a lecture, an exercise, a discussion). The language does not distinguish them: the modeler chooses the right level of detail.

**Update steps.** A step that only copies or computes state, with nobody doing anything, is written `update:` with its id. The engine does it: it completes as soon as it starts and only applies its `effects`. It has `forEach` (with `as`, `inTurn`, `orderBy` and `doneWhen`), `effects` and an `onError` handler, and nothing else: no `type`, performers, agents or outputs. It is used, for instance, to give each member a team's result (§3.7):

```yaml
- update: share-team-score
  forEach: filter(l in people(LEARNER) where size(l.groups) > 0)
  effects:
    - target: learner.mastery[@D09.criteria]
      value: max(learner.mastery[@D09.criteria], avg(g.score for g in learner.groups))
```

Because update steps are written apart, a plain activity always has a `type`, and performers or agents (written, or the default of §3.4). A forgotten `performers` is reported by the validator; it cannot silently turn a task for people into a step done by the engine.

**Activity types.** Like roles, a model can declare activity types in addition to the predefined ones:

```yaml
activityTypes:
  - { id: SELF_CHECK, name: "Self-check", description: "One person checks material on their own" }
```

A type, predefined or declared, has no built-in behaviour: it tells readers, generated views and generators what is done, and the constraints of adaptive activities can name it (`taskTypes`, §3.10). Type ids are in capitals, like role ids.

The other keys of an activity:

| Key | Meaning | See |
| --- | --- | --- |
| `performers`, `forEach`, `as`, `inTurn`, `orderBy`, `doneWhen` | who takes part, which people or groups the instances run for and what the element is called, whether they run at the same time or in turn, when the activity is done | §3.4 |
| `agents` | the agents the activity needs | §3.5 |
| `modality` | `IN_PERSON`, `ONLINE_SYNC` or `ONLINE_ASYNC` | |
| `duration` | `expected` and `max` duration of each instance. `max` stops the instance only if the activity has `onTimeout`; `onTimeout: continue` stops it and goes on (§3.9) | §3.9 |
| `requires`, `onUnmet` | what must hold before starting, and what to do if it does not | §3.9 |
| `onTimeout`, `onError` | what to do when `duration.max` is reached or an error occurs | §3.9 |
| `outputs`, `effects` | named results, and how they change the state | §3.7 |
| `uses` | the artifacts the performers work on | §3.8 |
| `goals` | goals the activity works towards (documentation for authors and generators) | §3.7 |
| `resources` | material, tools and places used | §3.11 |

`ASSESSMENT` and `FEEDBACK` activities are where the system **measures** learners and updates their learner models or the course state, so they are usually followed by a decision. Who gives the feedback (a trainer, or a peer acting as `TRAINER`) is said by the performers.

### 3.4 Who takes part

**Roles.** A role is the responsibility a person has in a given activity. `TRAINER` and `LEARNER` are predefined. A model can declare more:

```yaml
roles:
  - { id: OBSERVER,    name: "Observer",    description: "Watches and takes notes; is not assessed" }
  - { id: FACILITATOR, name: "Facilitator", description: "Moderates a group's discussion" }
```

Role ids are written in capitals, like the predefined ones. A role has no built-in behaviour: it names a responsibility so that the right people are bound to the activity and passed to a called process. Roles are interchangeable among people: a learner can be the `TRAINER` of a peer review, or the `OBSERVER` of another team's defence.

**Performers** say who plays each role. A list of role names means everyone in each role; a map binds a role to a binding expression (§4), resolved at runtime to a set of people; a list may hold both:

```yaml
performers: [TRAINER, LEARNER]                  # = { TRAINER: people(TRAINER), LEARNER: people(LEARNER) }
performers:
  LEARNER: filter(l in people(LEARNER) where l.mastery[@sql.select] < 0.5)
performers:
  FACILITATOR: filter(m in group.members where m.teamLeader)
  LEARNER:     filter(m in group.members where not m.teamLeader)
  OBSERVER:    people(TRAINER)
performers: [TRAINER, { LEARNER: learner }]     # the trainer and this instance's learner
```

**Default performers.** A per-learner activity (below) with neither `performers` nor `agents` is done by its learner: `{ LEARNER: learner }`. A per-group one is done by the group's members: `{ LEARNER: group.members }`. An activity with agents and no performers is done by the agents alone (§3.5), so when people work with an agent their performers are written out. Outside a `forEach`, there is no default: an activity names its performers or its agents.

A person plays at most one role in a single activity instance. Software agents are not performers: see §3.5.

The same person may take part in several instances at once, e.g. the only trainer of a per-learner activity is a performer of every instance. Use `inTurn: true` (below) when that person can serve only one instance at a time. At process level, a person may be among the people of several roles (a learner who is also `OBSERVER` of the process); in each activity instance they still play only one.

The same holds across activities: a person may be a performer of activities that run at the same time, in different branches of a `parallel` block or in different runs (e.g. learners tick a card in one branch while attending a demonstration in the other). The engine does not check whether one person can be in two places at once: whether two activities may overlap for the same people is the model's decision. The language cannot say that a person joins or leaves an activity part-way.

**Instances: `forEach`.** An activity runs once, or once per element of its `forEach`, an expression evaluated when the activity starts:

| `forEach` | Instances | In each instance | Example |
| --- | --- | --- | --- |
| none | one, with all its performers | | trainer prepares material; plenary discussion |
| a set of people (`Set<Person>`) | one per person | `learner` is that person | same exercise assigned to everyone |
| a set of groups (`Set<Group>`) | one per group | `group` is that group | group project |

`learner` always means the element of `forEach`, **whatever role it plays** in the instance, and even if it plays none. This is what lets a learner act as a trainer and still be the one whose state changes:

```yaml
- activity: grade
  type: ASSESSMENT
  forEach: filter(l in people(LEARNER) where l.solution != null)   # only who has submitted
  agents: [grader]                                      # learner = the learner being graded

- activity: teach-segment
  detailedIn: teaching-segment
  forEach: people(LEARNER)
  as: trainee                                           # the element, named for its part here
  inTurn: true                                          # one trainee at a time
  performers:
    TRAINER: trainee                                    # the trainee teaches ...
    LEARNER: filter(p in people(LEARNER) where p != trainee)   # ... the peers act as pupils
  with: { trainee: trainee }
  effects:
    - { target: trainee.lastDecision, value: $output.decision }
```

**Naming the element: `as`.** When `learner` would read oddly, because the element plays another role or because blocks are nested, `as` gives it a name. In the activity or block, and in its handlers, the name is written where `learner` (or `group`) would be: `trainee.lastDecision` is the learner attribute `lastDecision` of this element. `learner` itself is then not available there, so the element has one name in its scope. In nested blocks, `as` tells the elements apart: `as: team` on a block over groups, `as: member` on an activity over `team.members` inside it. Agent profiles keep writing `learner.*` and `group.*` in `reads` and `writes` (§3.5), whatever the name.

An activity without `forEach` has no `learner` or `group`, except a handler's `do` activity, which runs for the instance it handles (§3.9), and an activity inside a `forEach` block, which runs for the block's element.

**Several steps per element.** When each learner (or group) goes through several steps of their own, or a step only some of them need, wrap the steps in a `forEach` block (§3.6) instead of giving each its own `forEach`. The block runs its whole sequence once per element, so a learner can go on to the next step without waiting for the others.

**`forEach` on an activity is a one-activity block.** An activity with `forEach` is shorthand for a `forEach` block whose sequence is that activity alone, with the activity's `forEach`, `as`, `inTurn`, `orderBy` and `doneWhen`. Each instance is one run of that block. So what this section says about instances holds for the runs of any `forEach` block, and what §3.6 and §3.9 say about blocks and runs holds for activities with `forEach`. The short form is the usual one: most repeated steps are a single activity.

**Taking turns: `inTurn`.** The instances of an activity with `forEach` run at the same time, unless `inTurn: true` makes them take turns:

| `inTurn` | Instances | Example |
| --- | --- | --- |
| `false` (default) | all start together and run independently | everyone does the same exercise |
| `true` | one at a time: an instance starts only when the previous one has ended | trainees teach their segment in turn while the others act as pupils; teams defend their choice one after the other |

```yaml
- activity: present-prompt
  type: DISCUSSION
  forEach: people(LEARNER)
  inTurn: true
  orderBy: learner.lastScore          # weakest first, so they get the most feedback time
  performers: [TRAINER, { LEARNER: learner }]
```

When instances take turns:

- the turns follow `orderBy`, if given: an expression evaluated for each element when the activity starts (with `learner` or `group` bound to it), in ascending order, ties broken by id. Without `orderBy`, the order of the elements' ids. The order is logged;
- each instance checks its prerequisites when its turn starts, so it sees the effects of the instances before it;
- a turn lasts until its instance ends, including any remediation run by its handlers; `duration.max` bounds each turn;
- instances never overlap, so their effects never conflict.

**When it is done: `doneWhen`.** An activity with `forEach` completes when every instance has completed, unless `doneWhen` says otherwise, with one of:

| `doneWhen` | The activity completes when |
| --- | --- |
| `{ atLeast: n }` | `n` instances have completed |
| `{ fraction: x }` | the fraction `x` of instances has completed |
| `{ deadline: d }` | `d` time has passed since the activity started |

*(advanced)* When the activity completes, what happens to the instances still running depends on why:

- **`deadline`**: they are stopped as on a timeout. Each completes with the outputs handed in so far, and its effects are applied, except those that read a missing output (§3.9). The activity's own `onTimeout` does not run: the deadline is the activity's limit, not the instance's. A deadline is a time limit for everyone, so the work done before it counts.
- **`atLeast`, `fraction`**: they are cancelled, with nothing kept. The activity has what it needs; the rest is not.

With `inTurn: true`, the instances whose turn has not come are skipped in both cases. `doneWhen` bounds the activity as a whole; `duration.max` bounds each instance (§3.9).

**What counts as completed** *(advanced)*. An instance counts as completed, for `doneWhen` and for the default "every instance", when it has ended and the flow has gone on: normally, on timeout, or through a handler that neither retries nor names a `resumeAt` (including an exhausted handler with `whenExhausted: skip`, §3.9). In a `forEach` block, what counts is the run reaching the end of its sequence. So `atLeast` and `fraction` count instances that are done, not instances with results: an instance ended through `onUnmet` or `onError` counts, although it has no outputs. An instance that is cancelled, skipped, or still retrying does not count.

**Different people doing different things** is modeled with a `parallel` block whose branches have different performers; the block ends when every branch has ended (§3.6). A **hand-off** (a learner submits, a trainer reviews) is an artifact: the first activity produces it and stores it in state, the second `uses` it (§3.8). Groups are formed by an explicit `GROUP_FORMATION` activity, often done by an agent, that writes a `Set<Group>` attribute such as `course.groups` (§3.7).

### 3.5 Agents

Software agents (an AI tutor, a grader, a fragment generator) are declared once as **agent profiles**:

```yaml
agents:
  - id: sql-tutor
    services: [sql-sandbox]                     # services the agent may call
    reads: [learner.mastery]                    # state it may read
  - id: grader
    writes: [learner.mastery, learner.lastScore]  # state it may write (implies read)
```

An activity lists the agents it needs in `agents`. The language does not model how agents interact with each other or with people: that is up to the agents and the engine.

- **People and agents**: the performers do the activity, and the agents are available to them (e.g. an AI tutor during an exercise).
- **Agents only**: with no `performers`, the agents do the activity (e.g. grading, group formation).
- **Fragment generation**: the agent named in `adaptive.generator` generates fragments (§3.10). It does not need to be in `agents`.

At runtime the engine assigns one available agent of each listed profile to each activity instance. How many activities one agent can serve at once is engine configuration.

**Access.** `reads` and `writes` list state paths (§4.7). A path covers everything below it: `learner.mastery` covers `learner.mastery[@sql.select]`. `learner.*` and `group.*` paths apply only to the learners and groups of the instances the agent is assigned to (or generates a fragment for). `course.*` paths apply to the course state. External attributes (§3.7) can be read but never written.

Good practice:

- **Human in the loop**: high-stakes decisions (final grades, progression) can be followed by an `APPROVAL` activity for the `TRAINER`.
- **Traceability**: every state change made by an agent is logged with the agent's id, and every artifact records the agents of the instance that produced it (§3.8).

### 3.6 Flow: sequences, blocks and timers

Control flow is **structured**: a process is a sequence of nodes, and five kinds of block nest inside it. There are no flows to draw and no gateways to pair: where a block ends is where the flow continues.

| Construct | Written | Runs |
| --- | --- | --- |
| sequence | a list of nodes: the process's `sequence`, and every branch of a block | the nodes one after the other, in the order written |
| `parallel` | a list of branches, each a list of nodes: `parallel: [[...], [...]]` | every branch at once; the block ends when every branch has ended |
| `decision` | a list of conditioned branches, optionally followed by an `else`: `decision: [{ if: ..., then: [...] }, { else: [...] }]` | the first branch whose `if` is true, checked in the order written; if none is true, the `else` branch, or nothing if there is no `else`. The block ends when that branch has ended |
| `choice` | a list of options, each a label and a list of nodes, and who chooses: `{ choice: [{ option: "...", then: [...] }, ...], by: people(TRAINER) }` | the one branch that a person in `by` picks when the flow reaches the block. The block ends when that branch has ended |
| `forEach` | an expression and a list of nodes: `{ forEach: people(LEARNER), sequence: [...] }`, with optional `as`, `inTurn`, `orderBy` and `doneWhen` | the sequence once per element (a **run**), in parallel or in turn; the block ends when the runs have ended, or when `doneWhen` holds |
| `repeat` | a condition, a bound and a list of nodes: `{ repeat: { until: ..., maxIterations: n }, sequence: [...] }` | the sequence once (an **iteration**), then again while `until` is false, at most `maxIterations` times; the block ends when `until` holds or the bound is reached |

A branch may contain any node, blocks included, so blocks nest to any depth:

```yaml
sequence:
  - activity: kickoff
    type: LECTURE
    performers: [TRAINER, LEARNER]

  - parallel:
      - # branch 1: the learners write their cases
        - activity: draft-cases
          type: EXERCISE
          forEach: people(LEARNER)            # each learner, on their own (default performers)
        - activity: refine-cases
          type: EXERCISE
          forEach: people(LEARNER)
      - # branch 2: meanwhile, the trainer prepares the rubric
        - activity: prepare-rubric
          type: STUDY
          performers: [TRAINER]

  - activity: test
    type: ASSESSMENT
    forEach: people(LEARNER)
    agents: [grader]

  - decision:
      - if: avg(l.lastScore for l in people(LEARNER)) >= 0.8
        then:
          - activity: advanced
            type: EXERCISE
            performers: [LEARNER]
      - else:
          - activity: recap
            type: LECTURE
            performers: [TRAINER, LEARNER]
```

A branch is written as a nested list. The recommended style for a branch of more than one node is a `-` line carrying a comment that names the branch, with the nodes below it (as above). `- - activity: ...` suits a branch of a single short node.

**Decisions.** The conditions are evaluated once, when the decision is reached, on the state at that moment. An `if` may read `course` and `process` (the inputs and outputs of the current process, e.g. `process.decision == null` inside a called process), and, inside a `forEach` block, `learner` or `group` (below). `then: []` and `else: []` are allowed and run nothing. A decision without `else` whose conditions are all false runs nothing, and the flow goes on after it: a decision never blocks.

To run "every branch whose condition holds", put a decision with a single `if` in each branch of a `parallel` block:

```yaml
- parallel:
    - - decision:
          - if: course.labAvailable
            then: [ { activity: lab-session, type: EXERCISE, performers: [LEARNER] } ]
    - - decision:
          - if: any(l in people(LEARNER) where l.lastScore < 0.5)
            then: [ { activity: tutoring, type: FEEDBACK, performers: [TRAINER] } ]
```

A decision outside a `forEach` block has no `learner` or `group`: it is taken once for the whole process. To branch differently for each learner or group, put the decision in a `forEach` block (below). Inside one, the decision is taken once per run, with that run's `learner` or `group`.

**Choices made by people.** A `decision` picks its branch by a condition on the state. When a person picks it instead, at the moment the flow gets there, use a `choice` block: like `parallel` it lists branches, but only one of them runs, the **option** chosen by someone in `by`.

```yaml
- forEach: people(LEARNER)                      # each learner chooses their own path
  sequence:
    - choice:
        - option: "Study a worked example first"
          then:
            - activity: worked-example
              type: STUDY
        - option: "Go straight to the exercise"
          then: []
      by: learner
    - activity: exercise
      type: EXERCISE
```

- When the flow reaches the block, `by` is evaluated and the options are offered to those people, labelled by `option`, in the order written. Nothing in the block starts until one of them chooses. The first choice made counts, and the options are withdrawn from the others.
- `by` is a binding (§4.6), like a performer's: `people(TRAINER)`, `learner` inside a `forEach` block over people (each learner chooses for their own run), `group.members` inside one over groups (any member chooses for the team). Inside a `forEach` block the choice is made once per run.
- If `by` is empty when the block is reached, nobody can choose, and the process instance fails, as with an error that has no handler.
- An option's `then` may be empty: choosing it runs nothing, and the flow goes on after the block.
- Without `after`, the block waits for as long as it takes. With `after` (a duration) and `default` (the label of one option), the default option is taken if nobody has chosen by then; the choice is logged as made by the engine. `after` and `default` go together:

```yaml
- choice:
    - option: "Study a worked example first"
      then: [ ... ]
    - option: "Go straight to the exercise"
      then: []
  by: learner
  after: 5min
  default: "Go straight to the exercise"
```

- A choice changes no state. It is logged with who made it (execution semantics §1.9). Nodes that depend on it go in its branch.
- Only people choose. When choosing is itself work (weighing evidence, writing a justification), or an agent makes the choice, write an activity with an output and a `decision` on that output, as with `decision-point` in §3.2. A `choice` block is for a choice that is only a choice: no output, no effects, no duration.

**`forEach` blocks.** A step that differs from learner to learner, or a few steps that each learner (or group) goes through in turn, are written as a `forEach` block: a sequence run once per element of its `forEach`. Each run is like one instance of an activity with `forEach` (§3.4): inside it, `learner` (or `group`) is that element, for every node of the sequence, decisions included.

```yaml
- forEach: people(LEARNER)                      # one run per lecturer
  sequence:
    - decision:
        - if: learner.toolCard == null          # only who has no card yet ...
          then:
            - activity: write-tool-card         # ... writes it first
              type: EXERCISE
              outputs:
                - { name: card, type: ToolCard, storeIn: learner.toolCard, appendTo: course.board }
    - activity: gallery-walk                    # then everyone walks
      type: DISCUSSION
      uses: filter(c in course.board where not (learner in c.authors))
```

- `forEach` is evaluated once, when the block is reached; the runs are fixed from then on.
- `as`, `inTurn`, `orderBy` and `doneWhen` work as on an activity (§3.4), with runs in place of instances: with `inTurn: true` runs go one at a time, and a turn lasts until the run's whole sequence has ended; when `doneWhen` holds, runs still going are stopped (`deadline`: the activity instance running in the run completes as on a timeout, and the rest of the run's sequence does not run) or cancelled (`atLeast`, `fraction`), and runs still waiting are skipped. The block ends when its runs have ended, or when `doneWhen` holds.
- Every activity inside the block is a per-learner (or per-group) activity: it runs once per run, its effects may write `learner.*` (or `group.*`), and it may not have a `forEach` over the same kind. A per-group block may contain a `forEach` over people, e.g. `forEach: group.members`; then both `learner` and `group` are bound (or the names given with `as`).
- `learner` and `group` do not cross into a process called from inside the block (§4.4): pass what it needs as inputs.
- Handlers of an activity inside the block act within its run: their `resumeAt` is a node of the same block, and a handler that neither retries nor resumes elsewhere continues the run (§3.9).

An activity with `forEach` is shorthand for a `forEach` block whose sequence is that activity alone (§3.4). So a block with a single activity is written as that activity with `forEach`; the validator warns otherwise (§5).

**Block ids.** A block may have an `id`, written next to its kind, so that a handler can jump to it (§3.9):

```yaml
- id: choose-path
  decision:
    - if: ...
      then: [ ... ]
```

Activities and timers always have an id; blocks need one only as a jump target. A jump to a `choice` block offers the choice again. A `forEach` block's id is written the same way, next to `forEach`.

**`repeat` blocks.** A part that is done again until it succeeds, without anything failing, is a `repeat` block. Its sequence runs once (an **iteration**); then `until` is evaluated on the state at that moment. If it holds, or if `maxIterations` iterations have run, the block ends and the flow goes on; otherwise the sequence runs again.

```yaml
- forEach: course.groups                        # each team, in turn
  inTurn: true
  sequence:
    - repeat: { until: group.choiceKept, maxIterations: 2 }
      sequence:
        - activity: defend-choice               # by the team's members (default performers)
          type: DISCUSSION
          outputs: [ { name: kept, type: Bool, storeIn: group.choiceKept } ]
        - decision:
            - if: not group.choiceKept
              then: [ { activity: revise-matrix, type: EXERCISE } ]
```

- `until` is a predicate, checked after each iteration, never before the first: the sequence runs at least once. It reads what the iteration has written, and `learner` or `group` inside a `forEach` block.
- `maxIterations` is required, so every loop is bounded (and so is the net that verifies it). Reaching it is not a failure: the flow goes on after the block. If what follows depends on success, follow the block with a `decision` on the same condition.
- Each iteration starts the sequence afresh: its activities are new instances, and their attempts are counted anew (§3.9).
- A handler inside the block jumps within the current iteration, may leave the block (which ends it), and may name the block itself to start again from the first iteration. A jump from outside never enters the block (§3.9).

The other ways to do something again remain: a handler with `retry: true`, or whose `resumeAt` names an earlier node, repeats it after a failure (§3.9), and an adaptive activity generates new fragments until its `until` holds (§3.10).

**Timers.** Besides activities and blocks, the only node is the **timer**, which waits: `after` a duration, or until a time `at`.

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
  - { id: worked-examples, name: "Worked examples", description: "Learners study solved problems before solving their own" }
```

Strategies do not change how a process runs. They tell authors, reviewers and generators how the process is meant to teach, and they can restrict generated fragments (§3.10).

**State.** `state` declares the other variables, in three scopes named like the roots that read them: `learner` (one copy per learner), `group` (one copy per group) and `course` (one copy shared by the whole course). Each attribute has a name, a type and a default.

```yaml
state:
  learner:
    - { name: isMentor,          type: Bool,          external: true }   # known before the course
    - { name: programme,         type: String,        external: true }
    - { name: preferredModality, type: EModality,     default: ONLINE_ASYNC }
    - { name: attempts,          type: Int,           default: 0 }
    - { name: lastScore,         type: Real | null,   default: null }
    - { name: completed,         type: Set<Activity>, default: [] }
  group:
    - { name: choice,            type: String | null, default: null }    # the team's choice
    - { name: score,             type: Real,          default: 0 }       # the team's score
    - { name: challenger,        type: Group | null,  default: null }    # a relation to another group
  course:
    - { name: remainingTime,     type: Duration,      external: true }
    - { name: groups,            type: Set<Group>,    default: [] }
    - { name: labAvailable,      type: Bool,          default: true }
```

Declaring the state explicitly lets the validator catch typos and type errors, gives the CPN translation its token types, tells generators exactly what they may read and write, and lets agents' `reads` and `writes` be checked.

**External attributes.** Some facts are known before the process runs and are not the process's to change: whether a learner is a company mentor, their programme or discipline, whether they lead a team, the time available for the course. An attribute with `external: true` gets its value from outside the course, through the runtime (enrolment data, the LMS, HR records): learner attributes when the person joins the root process, course attributes when the root process starts. External attributes are **read-only**: no output or effect may write them, and no agent profile may list them in `writes`. If the runtime has no value, the `default` is used, or `null` for an optional type; otherwise the person cannot join the process (or, for a course attribute, the process cannot start).

**Groups and relations between groups.** A `Group` has its `members` and the attributes declared in `state.group`. Groups are created by an activity output of type `Group` or `Set<Group>`, usually a `GROUP_FORMATION` activity; whoever forms the groups may also give values to their attributes. Inside a per-group instance, `group.<name>` reads and writes the attributes of that group. A group attribute of type `Group?` or `Set<Group>` is a **relation between groups**: which team challenges which, which pairs review each other's work.

```yaml
- activity: form-teams
  type: GROUP_FORMATION
  performers: [TRAINER]
  outputs:                                         # each team is formed with its challenger
    - { name: teams, type: Set<Group>, storeIn: course.groups }

- activity: defend-choice
  type: DISCUSSION
  forEach: course.groups                           # one instance per team
  performers:
    TRAINER:  group.members                        # the defending team
    LEARNER:  group.challenger.members             # the team that challenges it
    OBSERVER: people(TRAINER)
```

A relation can also be set later by an effect, e.g. `{ target: group.challenger, value: ... }` in a per-group activity.

**State paths** address a location in the state, for reading or writing (§4.7):

| Path | Meaning |
| --- | --- |
| `learner.mastery[@sql.select]` | current learner's mastery of `sql.select` |
| `learner.lastScore` | current learner's last score |
| `group.choice` | current group's choice |
| `course.groups` | groups formed so far |
| `process.decision` | an output of the current process (§3.2) |

**Outputs and effects.** An activity's `outputs` are its named results, read as `$output.<name>`. They are the only way to change state, in two ways. Most results are simply kept: the output says where, with `storeIn` (the path is **set** to the output) or `appendTo` (the output is **added** to a set, as one element or as a set of elements). Anything computed is an **effect**: a `target` path and either `value` (set) or `append` (add) with an expression.

```yaml
outputs:
  - { name: score, type: Real,     storeIn: learner.lastScore }
  - { name: card,  type: ToolCard, appendTo: course.board }       # add a card to the shared board
effects:
  - target: learner.mastery[@sql.select]                          # computed from an output
    value: max(learner.mastery[@sql.select], $output.score)
```

`storeIn: P` on output `n` is the effect `{ target: P, value: $output.n }`, and `appendTo: P` is `{ target: P, append: $output.n }`. They are applied together with `effects`, as if listed first, in the order of the outputs. An output has at most one `storeIn` and one `appendTo`; to keep it in a second place, write an effect. `storeIn` and `appendTo` belong to the activity's own outputs, so an activity with `detailedIn` or `invokes`, whose outputs come from the process or the service, stores them with effects.

Effects are applied when the activity instance completes, all in one step: every expression is evaluated on the state as it was before the step, then the targets are written in the order listed. Appends from concurrent instances never conflict: ten learners appending their cards to `course.board` give the same board in any order. Sets from concurrent instances to the same shared target do conflict (the last one wins), and the validator warns about them (§5). Instances that take turns (`inTurn: true`) are not concurrent: each one sees the effects of the previous turns.

**Where outputs and effects may write.** `learner.*` only in per-learner activities, `group.*` only in per-group activities; `course.*` and `process.*` anywhere. A per-group activity records the team's result in `group.*`. To give each member the team's result, follow it with a per-learner update step (§3.3):

```yaml
- update: share-team-score
  forEach: filter(l in people(LEARNER) where size(l.groups) > 0)   # who is in a team
  effects:
    - target: learner.mastery[@D09.criteria]
      value: max(learner.mastery[@D09.criteria], avg(g.score for g in learner.groups))
```

**Prerequisites** (`requires`) are conditions that must hold for an activity to start, each optionally linked to the `goal` that satisfies it (§3.9).

### 3.8 Artifacts

Cases, drafts, tool cards, making-of records, decision logs and checklists are what learners and trainers produce, and often what a process is about. They are **artifacts**: records created by an activity, linked to the people and agents who produced them, and referenced from state. They are also how work is handed from one person to another.

**Artifact types** are declared once in the model. A type's id is used as a type name, so it is written in PascalCase. A type may declare attributes: the facts about the artifact that the process needs in order to decide what happens next. The content itself (a text, a file, a board card) is held by the engine and is not visible to expressions.

```yaml
artifactTypes:
  - id: ToolCard
    description: "One lecturer's experience with an AI tool"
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
| `authors` | `Set<Person>` | the output's `authors` binding if it has one, otherwise all the performers of the instance that produced it |
| `activity` | `Activity` | the activity that produced it |
| `createdAt` | `Timestamp` | when it was produced |
| `previous` | the same artifact type, optional | the artifact this one revises, if the output says so (below); `null` otherwise |

The agents of that instance are recorded too, for traceability (§3.5). An artifact produced by an `invokes` activity or an agent-only activity has no authors.

When not every performer is an author (an observer is present, or the trainer only facilitates), the output names its authors with a binding expression:

```yaml
outputs:
  - { name: record, type: DefenceRecord, authors: group.members }     # not the observer
```

**Attributes set by the model.** Some attributes are known from the context and should not be typed in by the performers: the trainee a tutor's plan is about, or the session it belongs to. The output sets them with `fill`, a map from attribute names to expressions. They are evaluated when the instance completes, in its scope, and the performers fill in only the other attributes. In a `Set<T>` output, every element gets the same values.

```yaml
outputs:
  - { name: point, type: DecisionPoint, authors: people(TRAINER),
      fill: { trainee: learner, session: course.session } }          # the tutor fills in the rest
```

**Revisions** *(advanced)*. Artifacts never change. A revised draft is a new artifact, linked to the one it revises by `previous`, which the output sets like any attribute the model knows:

```yaml
outputs:
  - { name: revised, type: Material,
      fill: { previous: learner.material },     # read before the step: the version it revises
      storeIn: learner.material }               # the state points to the latest version
```

Following `previous` gives the history of a piece of work: `learner.material.previous.previous` is two revisions back.

**Storing and sharing artifacts.** An output's `storeIn` and `appendTo` (or an effect) store references to artifacts in state, typed with the artifact type: a learner's own artifact (`learner.toolCard: ToolCard?`), a team's (`group.matrix: Matrix?`), or a shared collection (`course.board: Set<ToolCard>`) to which instances append.

```yaml
- activity: post-tool-card
  type: EXERCISE
  forEach: people(LEARNER)
  outputs:
    - { name: card, type: ToolCard, storeIn: learner.toolCard, appendTo: course.board }

- activity: compare-tools
  type: EXERCISE
  forEach: course.groups
  uses: filter(c in course.board where c.approved)    # the team works on the approved cards
```

**Using artifacts.** `uses` lists the artifacts the performers work on: an expression of an artifact type or a set of them. The engine makes them available to the performers and agents of the instance. Like `resources`, `uses` does not change state. A set literal combines several sources, and `collect` gathers an attribute over a set (§4.5):

```yaml
uses: "[learner.decisionLog, learner.feedbackNotes]"                  # a log and a set of notes
uses: collect(g.protocol for g in course.groups)                       # every group's protocol
uses: "[course.board, collect([g.matrix, g.defence] for g in course.groups)]"
```

**Artifacts are immutable.** An artifact never changes after it is produced. A revised draft or an updated log is a new artifact, which an effect stores in place of (or next to) the old one:

```yaml
- activity: reconsider-decision
  type: EXERCISE
  forEach: people(LEARNER)
  uses: learner.decisionLog
  outputs:
    - { name: revised, type: DecisionLog, storeIn: learner.decisionLog, appendTo: learner.logHistory }
```

### 3.9 Handlers and remediation

An activity has up to three handlers. Each says what to do (`do`, optional), then where the flow resumes: `retry: true` starts the activity again, `resumeAt: <node>` jumps to another node, and neither goes on after the activity.

```yaml
onUnmet:
  do: { adaptive: { goals: goals($missing) } }     # remediation
  retry: true                                      # back to the activity itself
  maxAttempts: 2                                   # default 1
```

| Handler | Runs when | If missing |
| --- | --- | --- |
| `onUnmet` | a prerequisite (`requires`) is false when the instance starts | not allowed: an activity has `requires` if and only if it has `onUnmet` |
| `onTimeout` | the instance reaches `duration.max`; it stops and completes with the outputs handed in so far | the instance keeps running |
| `onError` | a service call fails, an expression error occurs (§4.6), or an output fails its `ensure` (below) | the activity fails, and so does its process instance |

**Short forms.** A handler with no `do` and no limits is written as one word:

| Short form | Long form | Meaning |
| --- | --- | --- |
| `continue` | `{}` | go on after the activity |
| `retry` | `{ retry: true }` | start the activity again |

```yaml
onTimeout: continue      # stop at duration.max and go on with what was handed in
onError: retry           # e.g. an output failed its ensure: do it again
```

**Where the flow resumes.**

| Written | Effect | Example |
| --- | --- | --- |
| neither `retry` nor `resumeAt` | the flow continues after the activity, as if it had completed: with the next node of its list, or, if it is the last, wherever the enclosing branch or process goes on | skip a timed-out discussion |
| `retry: true` | the activity starts again and checks its prerequisites again | retry the exercise after remediation |
| `resumeAt: <node>` | the flow jumps to that node of the same process: an activity, a timer, or a block with an `id` (§3.6), earlier or later | back to the lecture, forward to the final discussion, or back to a decision to take it again |

`retry: true` is a jump to the activity itself, the most common jump; written this way, it does not depend on the activity's id.

Handlers act on one instance. The `do` activity of a handler on an activity with `forEach` runs for the same instance: it sees the same `learner` or `group`. It has no `forEach` of its own.

A handler may have neither `do` nor a jump. `onTimeout: continue` is the usual way to stop an instance at `duration.max` and go on with what was handed in; without `onTimeout`, `duration.max` stops nothing: it only says how long an instance may take.

**Jumps and blocks** *(advanced)*. Because blocks are nested, a jump is checked against them:

- **Leaving a `parallel` block cancels it.** If the activity is in a branch of a `parallel` block and the target is not in that same branch, the jump leaves the block: every branch of the block is cancelled, wherever it is. A jump within one branch cancels nothing outside that branch.
- **No entering a `parallel` branch.** The target may be inside a branch of a `parallel` block only if the activity is in that same branch. The target may be the `parallel` block itself, which then starts all its branches again.
- **Decision and choice branches may be entered.** A jump may target a node inside a branch of a `decision` or a `choice` block; the flow runs the rest of that branch and goes on after the block, without evaluating its conditions or asking for a choice.

A handler acts within the run of its activity, not on the whole flow. Inside a `forEach` block, `resumeAt` is a node of the same block (at any depth), and the jump affects only that run; a handler without a jump continues the run. A jump never leaves a `forEach` block, and never enters one from outside. A jump never enters a `repeat` block from outside either; from inside, it stays in the current iteration, leaves the block, or names the block to start it again from the first iteration (§3.6). An activity with `forEach` is the only node of its own block (§3.4), so its handlers either retry or have no jump: the instance starts again, or it ends and counts as completed.

**Time limits over several activities** *(advanced)*. The `duration` of a `detailedIn` or `adaptive` activity covers the whole run of the process it starts, so `duration.max` there bounds every activity inside it together. To cap a part of a process (e.g. a 15-minute live segment followed by a debrief that must not be cut), move that part into a process of its own and run it with `detailedIn` and `duration.max`. On timeout the called process is cancelled, wherever it is, and its outputs are returned as they are.

**Attempts.** `maxAttempts` is how many times the handler may run for the activity within one run of it: for each instance of an activity with `forEach`, for each run of a `forEach` block, and otherwise once for the process instance. `$attempt` is 1 when the activity first starts in that run, and grows by one each time the flow comes back to the activity after one of its handlers. When the handler's condition occurs again after `maxAttempts` runs, the handler is **exhausted**, and its `whenExhausted` key says what happens:

| `whenExhausted` | Effect |
| --- | --- |
| `fail` (default) | the activity fails, with all its other instances, and so does its process instance |
| `skip` | the handler does not run again: the instance ends as if the handler had neither `do` nor a jump, and the flow (or the run) goes on after the activity. The instance keeps what its ending keeps (below): nothing after a failed prerequisite or an error, the outputs handed in after a timeout |
| `proceed` | only on `onUnmet`: the instance starts anyway, with its prerequisites still false, and runs as usual |

The exhaustion is logged in every case.

```yaml
- activity: write-own-prompt
  type: EXERCISE
  forEach: people(LEARNER)
  requires:
    - condition: learner.mastery[@D04.choices] >= 0.4
      goal: G-identify
  onUnmet:
    do: { activity: recap-choices, ... }
    retry: true                     # after the recap, check again
    maxAttempts: 2
    whenExhausted: proceed          # after two recaps, this learner writes the prompt anyway
```

`proceed` suits a prerequisite that is advice rather than a hard requirement: the learner still does the step, and the learner model keeps the evidence of the failed check. `skip` suits a step the rest of the process can do without. `fail` suits a step without which the process cannot sensibly go on.

**What a handled instance keeps** *(advanced)*. Performers hand in an activity's outputs while the instance runs, one by one; handing in an output again replaces it. An instance completes normally when its performers say it is done, and only once every output whose type is not optional has been handed in. An optional output (`T?`) that was not handed in is `null`; a `Set<T>` output that was not handed in is the empty set. Only a timeout completes an instance with a required output missing.

- **Timeout keeps the work done so far.** When `onTimeout` fires, the instance stops and completes with the outputs handed in so far; the others are `null` in `$output`. Its outputs are stored (`storeIn`, `appendTo`) and its effects apply, except those that read an output that was not handed in: these are skipped, so a timeout never erases a value stored earlier. Artifacts are created for the outputs handed in. A `detailedIn` activity that times out cancels its process instance and returns that process's outputs as they are at that moment; they all count as handed in. Then `do` runs, and the flow resumes as the handler says. If it retries, the new instance starts from scratch: what the timed-out instance stored stays, and appends are not undone.
- **The other handlers keep nothing.** An instance that ends through `onUnmet` or `onError` has no `$output`, stores no output, applies none of its effects and produces no artifacts. When the flow continues as if the activity had completed (no jump), the outputs of a `detailedIn` activity's process are not returned either.

The handler's `do` activity is an activity like any other: when it completes it applies its own outputs and effects and produces its own artifacts.

```yaml
- activity: annotate-transcript
  type: EXERCISE
  forEach: course.groups                       # by each pair's members (default performers)
  duration: { expected: 20min, max: 25min }
  outputs:                                     # stored also on timeout, if handed in
    - { name: annotation, type: AnnotatedTranscript, storeIn: group.annotation }
  onTimeout: continue                          # unfinished pairs go on with what they have annotated
```

**Checking outputs.** An output may state a condition it must meet with `ensure`, a predicate over `$output`. Prerequisites are checked before an instance starts; `ensure` is checked when it completes, before its outputs are stored. If it is false, the instance ends through `onError` (error code `ENSURE_FAILED`): it stores nothing, and `retry` lets the performers or the agent do it again. The engine may also check `ensure` when the output is handed in, so that the performers can correct it at once. On timeout, an output that was not handed in is not checked.

```yaml
- activity: form-teams
  type: GROUP_FORMATION
  performers: [TRAINER]
  outputs:
    - name: teams
      type: Set<Group>
      storeIn: course.groups
      ensure: >-
        all(t in $output.teams where size(collect(m.discipline for m in t.members)) == 4
          and t.challenger != null and t.challenger != t
          and count(u in $output.teams where u.challenger == t) == 1)
  onError:
    retry: true                     # form the teams again
    maxAttempts: 3
```

**Remediation** is what `onUnmet` is for:

1. When an activity starts, its prerequisites are checked once per instance: for each person (`learner`) or group (`group`) of its `forEach`, or once if it has none. If any fail, the handler runs for that instance, with the failed prerequisites in `$missing`.
2. `do` runs the remediation: a hand-written process (`detailedIn`) or an adaptive activity with `goals: goals($missing)`, the goals linked to the failed prerequisites.
3. The flow resumes as the handler says: the activity again (`retry`), the node named by `resumeAt`, or after the activity.

Only the instance that failed does the remediation. The other instances go on, and the activity completes according to its `doneWhen`. Jumping forward is safe because every activity checks its own prerequisites: if the jump skipped something needed, the next check starts another remediation. `maxAttempts` prevents loops.

### 3.10 Adaptive activities

*(advanced)* An adaptive activity is defined by goals and constraints. Its content, a **fragment**, is generated at runtime in this same language.

```yaml
adaptive:
  goals: [G-select]
  constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC] }
  generator: sql-tutor
  maxIterations: 2
  fallback: standard-practice
```

| Key | Meaning | Default |
| --- | --- | --- |
| `goals` | goals the fragment must work towards: a list, or an expression such as `goals($missing)` | required |
| `constraints` | limits on the fragment (below) | no limits |
| `generator` | the agent profile that generates fragments, whatever technique it uses (rules, an LLM, or both) | the engine's default generator |
| `until` | a predicate: when the activity is done, checked after each fragment, as in a `repeat` block | every goal in `goals` is reached |
| `maxIterations` | how many fragments may be generated in turn | 1 |
| `fallback` | a hand-written process used if generation fails | `onError` runs |

**Constraints.** Every key is optional, and an empty list means no restriction: `maxActivities`, `maxDuration`, `modalities` (allowed), `taskTypes` (allowed; predefined or declared, §3.3), `requiredTaskTypes` (must appear at least once), `lastTaskType` (e.g. `ASSESSMENT`), `agents` (that the fragment may use), `resources` (that the fragment may use) and `strategies` (that the fragment may implement: every strategy in the fragment's interface must be in this list).

**Outputs.** An adaptive activity declares its `outputs` like a plain activity. Every fragment, and the `fallback` process, must declare the same outputs in its interface and returns them like any called process (§3.2). The activity's `$output` holds the outputs of the last fragment that ran (or of the fallback).

**Lifecycle.** Activation → prerequisite check → generation → validation → execution → `until` check. If `until` is false, a new fragment is generated, up to `maxIterations`. If generation or validation fails, or `until` is still false after the last iteration, `fallback` runs. Without a `fallback`, the activity's `onError` runs.

**Validation** of a fragment checks:

- every rule in §5;
- every constraint;
- the people numbers of its interface, role by role, against the performers of the generating instance (e.g. exactly one learner when the instance's only performer is `LEARNER: learner`);
- the outputs of the adaptive activity;
- **soundness** (the fragment can always complete, and completes properly), checkable by state-space exploration because fragments are small.

### 3.11 Services and resources

**Resources** are declared in the model and listed by the activities that use them (`resources: [slides-select]`). They are prepared before the course; what is produced during it is an artifact (§3.8).

- An **educational resource** is material or software for people: a `type` (`document`, `slides`, `video`, `dataset`, `interactive`, `link`, `tool`), a `uri`, the `goals` it covers, and optionally difficulty, modality and estimated duration. A `tool` is software the performers use during the activity, such as a SQL sandbox or an AI assistant. Using it changes no state.
- A **physical resource** (`room`, `lab`, `device`, `other`) has a `capacity`. It is reserved while an instance runs, one unit per instance: a lab with `capacity: 20` holds 20 instances of a per-learner activity at once. To make instances take turns, use `inTurn: true` (§3.4) rather than a resource with `capacity: 1`.

**Services** are external systems (an LMS, a sandbox, a grading engine) declared once in the model under `services`, with named `inputs` and `outputs`, for when something calls them on the process's behalf. A tool that people use is a resource; a service is called by software:

| Use | Declared in | Effect on state |
| --- | --- | --- |
| agents call a service | the agent profile's `services` | none |
| the process calls a service itself | `Activity.invokes` | the service's outputs become the activity's `$output.<name>`, which its `effects` can write to state |

```yaml
- activity: export-grades
  invokes: lms-export
  with: { score: learner.lastScore }
  forEach: people(LEARNER)
```

Services never change learner, group or course state directly: only an activity's effects do. A failed call runs the activity's `onError`.

### 3.12 Naming conventions

Ids are what a reader of a model meets most. These conventions keep them predictable; the normative examples follow them, and the validator does not check them.

| Element | Convention | Example |
| --- | --- | --- |
| activity, update step | verb–object, kebab-case | `write-tool-card`, `share-team-score` |
| process | noun phrase, kebab-case | `teaching-segment`, `team-review` |
| timer | when, kebab-case | `one-week-later` |
| block id (a jump target) | what it decides or offers | `choose-path` |
| goal | `G-` and a verb or topic | `G-justify`, `G-select` (not `G1`) |
| competence | dotted hierarchy | `sql.select`, `D11.adapt` |
| attribute, output | camelCase noun; `is`/`has` for `Bool`; plural for sets | `lastScore`, `isMentor`, `cards` |
| artifact type | singular PascalCase noun | `ToolCard`, `DecisionLog` |
| role, activity type | capitals | `OBSERVER`, `SELF_CHECK` |
| agent profile, service, resource | what it is or does, kebab-case | `sql-tutor`, `grader`, `lms-export` |

Ids and labels in a shared model are in one language, English for the normative examples.

**Keys and values.** Keys are camelCase. Values that expressions can read are constants in capitals: modalities (`ONLINE_ASYNC`), activity types, roles. Values that only the notation uses are lowercase words: resource types (`slides`, `room`), `whenExhausted` (`fail`, `skip`, `proceed`), Bloom levels (`apply`), and the handler short forms (`continue`, `retry`).

---

## 4. Expression language

A small language, **pure** (no side effects) and **always terminating**. Expressions become CPN guards, they must be safe for an LLM to generate, and they must be statically type-checkable. It contains only what models need: reading state, comparing, combining conditions, and a few functions over people and sets.

In a model, an expression is a plain YAML value, quoted only when YAML requires it (§2). The binders use the words `where` and `for` rather than a colon, so that expressions read as sentences and seldom need quotes.

### 4.1 At a glance

| Feature | Examples |
| --- | --- |
| Literals | `0.8`, `3`, `"text"`, `45min`, `1.5h`, `true`, `false`, `null`, `ONLINE_ASYNC`, `OBSERVER`, `[@G-select, @G-tables]` |
| Roots | `learner`, `group`, `course`, `process` |
| State | `learner.attempts`, `learner.mastery[@sql.select]`, `group.choice`, `course.labAvailable`, `process.decision` |
| Variables | `$output.score`, `$attempt`, `$missing` |
| Model elements | `@sql.select`, `@G-select` |
| Navigation | `group.challenger.members`, `learner.toolCard.approved`, `c.authors` |
| Arithmetic | `+ - * /` |
| Comparison | `== != < <= > >= in` |
| Logic | `and or not` |
| Functions | `people(R)`, `reached(@g)`, `completed(@a)`, `goals(s)`, `size(s)`, `round(x)`, `min(a, b)`, `max(a, b)`, `now()`, `elapsed(@a)` |
| Binders | `all`, `any`, `count`, `filter`, `collect`, `avg`, e.g. `count(l in people(LEARNER) where l.lastScore >= 0.8)`, `collect(g.protocol for g in course.groups)` |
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

Root            ::= 'learner' | 'group' | 'course' | 'process' | IDENT   /* IDENT: a name given with `as` */
Variable        ::= '$' IDENT
ElementRef      ::= '@' REF_NAME

Call            ::= IDENT '(' ( Expression ( ',' Expression )* )? ')'
BinderCall      ::= Quantifier '(' IDENT 'in' Expression 'where' Expression ')'
                  | Mapper '(' Expression 'for' IDENT 'in' Expression ')'
Quantifier      ::= 'all' | 'any' | 'count' | 'filter'
Mapper          ::= 'collect' | 'avg'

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

**Reserved words:** `and or not in where for true false null learner group course process all any count filter collect avg`

- **`@` marks references to model elements inside expressions** (competences, goals, strategies, activities and other flow nodes, i.e. timers and blocks with an id, services, agent profiles, resources). Without it, `learner.mastery[sql.select]` would be ambiguous. `REF_NAME` is recognised only right after `@`. Outside expressions, in YAML keys that expect a reference, the plain id is written without `@` (§2).
- **Enum and role constants** are written bare (`ONLINE_ASYNC`, `OBSERVER`). Their enumeration is known from the type expected where they appear. Roles form an open enumeration: `TRAINER`, `LEARNER` and the roles the model declares.
- **Binders** name their variable first and their condition after `where` (`filter(l in people(LEARNER) where l.lastScore < 0.5)`), or their value first and their variable after `for` (`avg(l.lastScore for l in people(LEARNER))`), as one would say them.
- **Names given with `as`** (§3.4) are roots in their scope, like `learner` and `group`; a `Root` that is an `IDENT` is valid only there.
- **`[ ]`** is the only collection literal, and collections are sets. Sets do not nest: an element of a set literal that is itself a set contributes its elements, so `[course.board, course.cardNotes]` is the union of the two sets, and `[]` adds nothing.

**Precedence** (lowest to highest): `or`, `and`, `not`, comparisons, `+ -`, `* /`, `.` and `[ ]`.

### 4.3 Types

```text
Bool, Int, Real, String, Duration, Timestamp
Enum constants (ONLINE_ASYNC, ASSESSMENT, ...)
Role                                                     // TRAINER, LEARNER and declared roles
Set<T>                                                   // T is never a set: sets do not nest
Person, Group                                            // runtime records (read-only)
Artifact, and each declared artifact type (ToolCard, ...) // runtime records (read-only)
Competence, LearningGoal, PedagogicalStrategy, Activity, FlowNode,
Resource, Service, AgentProfile, Prerequisite            // model elements (via @)
T?                                                       // optional: may be null; written T | null in YAML (§2)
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
| `learner` | `Person` | per-learner instances, their prerequisites, effects and handlers, and every node inside a `forEach` block over people (decisions, the `by` of `choice` blocks, the `until` of `repeat` blocks and timers included): the element of `forEach`, whatever role it plays, unless `as` names it otherwise (§3.4). It does not cross into a process called by the instance; a per-learner activity inside that process has its own `learner` |
| `group` | `Group` | per-group instances, their prerequisites, effects and handlers, and every node inside a `forEach` block over groups: the element of `forEach`. Like `learner`, it does not cross into a called process |
| `course` | the course attributes (`state.course`) | everywhere |
| `process` | the inputs (read-only) and outputs of the current process (§3.2) | everywhere inside a process with inputs or outputs, decision conditions and `by` included |

**Navigation** with `.`:

| On | Gives |
| --- | --- |
| a `Person` `h` | its learner model: `h.attempts`, `h.mastery[@sql.select]` (`Real`, 0.0 if never assessed), `h.completed`; and `h.groups` (`Set<Group>`): the groups of `course.groups` that `h` is a member of |
| a `Group` `g` | `g.members` (`Set<Person>`) and its group attributes: `g.choice`, `g.challenger` |
| an artifact `a` | `a.authors` (`Set<Person>`), `a.activity` (`Activity`), `a.createdAt` (`Timestamp`), `a.previous` (same type, optional), and the attributes of its type: `a.approved` |

Navigating from `null` gives `null` (§4.6).

**Variables.**

| Variable | Type | Available in |
| --- | --- | --- |
| `$output.<name>` | type of the output (`Activity.outputs`, the called process's outputs with `detailedIn`, or the service's outputs with `invokes`) | only in `effects`, and in an output's `fill` and `ensure` |
| `$attempt` | `Int` | inside an activity: 1, then one more each time a handler brings the flow back to the activity within the same run (§3.9) |
| `$missing` | `Set<Prerequisite>` | inside an `onUnmet` handler |

### 4.5 Built-in functions and binders

| Group | Functions |
| --- | --- |
| People | `people(r: Role): Set<Person>` (the people of the current process in role `r`) |
| Knowledge | `reached(g: LearningGoal): Bool`, `completed(a: Activity): Bool` (both for `learner`), `goals(p: Set<Prerequisite>): Set<LearningGoal>` (the non-null `p.goal` values) |
| Sets | `size(s): Int` |
| Numbers | `round(x)`, `min(a, b)`, `max(a, b)` |
| Time | `now(): Timestamp`, `elapsed(a: Activity): Duration?` |

`reached` and `completed` refer to `learner`, so they are available only where `learner` is. For another person, navigate: `l.mastery[@sql.select] >= 0.7`.

**Binders** introduce a variable that ranges over a finite set:

| Binder | Result |
| --- | --- |
| `all(x in S where pred)` | `true` if every element satisfies `pred` |
| `any(x in S where pred)` | `true` if at least one element satisfies `pred` |
| `count(x in S where pred)` | number of elements that satisfy `pred` |
| `filter(x in S where pred)` | the elements that satisfy `pred` |
| `collect(expr for x in S)` | the set of the values of `expr`. Set values are merged and `null` is dropped, so `expr` of type `T`, `T?` or `Set<T>` gives `Set<T>`: `collect(m.practiceLog for m in group.members)` |
| `avg(expr for x in S)` | average of `expr`, `null` on an empty set |

### 4.6 Semantic rules

1. **Purity.** No expression modifies state. Writes happen only through an output's `storeIn` and `appendTo` and through `effects` (target path + `value` or `append`).
2. **Termination.** No user-defined functions, no recursion, binders only over finite sets.
3. **Determinism.** The only exception is `now()`.
4. **Null.** An attribute of type `T?` may be `null` (e.g. `learner.lastScore` before any assessment). Arithmetic with `null` gives `null`, and so does navigation from `null` (`group.challenger.members` when there is no challenger). A comparison with `null` is `false`, except `== null` and `!= null`. A `Predicate` that evaluates to `null` counts as `false`. So `learner.lastScore >= 0.8` is simply `false` when there is no score yet.
   - `min` and `max` ignore a `null` argument: `max(x, null)` is `x`; both `null` gives `null`.
   - Sets never contain `null`: a set literal and `collect` drop `null` values, `filter` and binders skip them, and appending `null` adds nothing.
   - A `uses` that evaluates to `null` is the empty set.
5. **Short-circuit.** `and`/`or` evaluate left to right and stop as soon as the result is known.
6. **Runtime errors** (division by zero, a `null` binding or `forEach`): in a `Predicate` the result is `false` and the error is logged. In an `Effect`, `BindingExpr` or `forEach`, the activity's `onError` handler runs (error code `EXPR_ERROR`).
7. **Expected type per slot.** `Predicate` → `Bool`. `BindingExpr` (performers, a `choice` block's `by`) → `Set<Person>`. `forEach` → `Set<Person>` or `Set<Group>`. `uses` → an artifact type, or a set of them. `ValueExpr` in an effect → the type of the target path with `value`, its element type (or the set type) with `append`.

### 4.7 StatePath

A `StatePath` names a location in the state: a root (`learner`, `group`, `course` or `process`), one attribute, and for `mastery` an optional competence (grammar in §4.2).

- Valid: `learner.lastScore`, `learner.mastery[@sql.select]`, `learner.mastery` (every competence), `group.challenger`, `course.groups`, `process.decision`
- Invalid: `learner.attempts + 1` (not a location), `$output.score` (not state), `learner.toolCard.approved` (inside an artifact, which never changes), `group.members` (fixed when the group is formed)
- Not writable: external attributes (§3.7). They can appear in `reads` but not in `writes`, `storeIn`, `appendTo` or effect targets.

### 4.8 Examples per slot

```text
# Written as plain YAML values: quote one only where YAML requires it (§2).

# Predicate – individual prerequisite
learner.mastery[@sql.tables] >= 0.5 and learner.attempts < 3

# Predicate – group prerequisite
avg(m.mastery[@sql.select] for m in group.members) >= 0.6
any(m in group.members where m.isMentor) and any(m in group.members where not m.isMentor)

# Predicate – decision conditions (`if`)
count(l in people(LEARNER) where l.lastScore < 0.6) == 0
course.labAvailable and course.remainingTime > 30min

# Predicate – the `until` of an adaptive activity or a repeat block
all(g in [@G-select, @G-tables] where reached(g))
learner.decisionLog.decision != "REJECT"

# BindingExpr
people(TRAINER)                                    // trainer(s) of the current process
people(OBSERVER)                                   // observers of the current process
filter(l in people(LEARNER) where l.mastery[@sql.select] < 0.5)
learner                                            // the person of this instance
group.challenger.members                           // the members of the challenging team
group.members                                      // in a choice block's `by`: any member chooses for the team
filter(m in people(LEARNER) where m != learner and any(g in learner.groups where m in g.members))
                                                   // the learner's teammates

# forEach
people(LEARNER)
filter(l in people(LEARNER) where l.toolCard != null)
filter(g in course.groups where g.choice != null)

# uses
learner.toolCard
filter(c in course.board where c.approved and not (learner in c.authors))
collect(m.practiceLog for m in group.members)
[learner.decisionLog, learner.feedbackNotes]

# ValueExpr in Effects
$output.score
learner.attempts + 1
max(learner.mastery[@sql.select], $output.score)
filter(g in course.groups where g != group)           // for group.rivals: Set<Group>

# ValueExpr in a TimerEvent
now() + 7d
```

---

## 5. Validation rules

Checked by the validator on hand-written models and on generated fragments, after the shorthands of §2 are expanded. Rules marked *(warning)* do not make a model invalid.

**Processes and flow**

- A process's `sequence` has at least one node.
- Every `Activity`, `UpdateStep` and `TimerEvent` has an id; a block may have one. Node ids are unique within their process.
- A `ParallelBlock` has at least two branches, and every branch at least one node.
- A `DecisionBlock` has at least one branch with `if`. At most one branch has no `if` (the `else`), and it is the last.
- A `RepeatBlock` has an `until`, a `maxIterations` of at least 1, and a `sequence` of at least one node.
- A `ChoiceBlock` has at least two options and a `by`. Every option has an `option` label and a `then` (which may be empty); the labels are distinct within the block. `by` has type `Set<Person>` or `Person`.
- A `ChoiceBlock` has `after` if and only if it has `default`, and `default` is the label of one of its options.
- A `TimerEvent` has exactly one of `after` and `at`.
- No cycles in `Activity.detailedIn` → `ProcessDefinition` references (no recursion).

**Activities and update steps**

- An `Activity` sets at most one of `detailedIn`, `adaptive` and `invokes`.
- A plain `Activity` (none of the three set) has a `type`, predefined or declared in `activityTypes`. It has performers or agents: written, or the default performers of a per-learner or per-group activity (§3.4). An activity outside any `forEach` writes at least one performer or agent.
- An `UpdateStep` has only its id, `forEach` and the keys that go with it, `effects`, and `onError`.
- An `Activity` with `invokes` has no performers and no `outputs` of its own: its outputs are the service's.
- An `Activity` with `detailedIn` has no `outputs` of its own: its outputs are the called process's.
- `with` appears only with `detailedIn` or `invokes`. Its keys are inputs of the called process or of the service; each value has the input's type; every input with no default and no optional type is given.
- A process used as an adaptive `fallback`, and a generated fragment, have no required inputs.
- In a `ProcessInterface`, input and output names are distinct.
- `forEach` has type `Set<Person>` or `Set<Group>`.
- Only nodes with `forEach` (activities, update steps and `forEach` blocks) have `as`, `inTurn`, `orderBy` and `doneWhen`, and `orderBy` only with `inTurn: true`. `orderBy` has a type with an order (`Int`, `Real`, `Duration`, `Timestamp`, `String`). A `CompletionCondition` sets at most one of `atLeast`, `fraction` and `deadline`.
- `as` is a name that is not a reserved word (§4.2) nor an attribute of the enclosing scopes' roots. In its scope, the root it renames (`learner` or `group`) is not used.
- The `do` activity of a `Handler` has no `forEach`.
- A `ForEachBlock`'s `forEach` has type `Set<Person>` or `Set<Group>`, and its `sequence` has at least one node.
- Inside a `forEach` block over people, no activity or block has a `forEach` over people; inside one over groups, none has a `forEach` over groups. So `learner` and `group` are each bound at most once.
- Declared activity type ids are unique, in capitals, and do not repeat a predefined type.
- *(warning)* A `forEach` block whose sequence is a single activity: write `forEach` on the activity.

**People and roles**

- Role ids are unique and in capitals. `TRAINER` and `LEARNER` are predefined and are not declared again.
- `performers` is a map from roles to bindings, a list of role names (each standing for `people(R)`), or a list of both; no role appears twice.
- Every role in `performers` and every key of `ProcessInterface.people` is a predefined or declared role.
- `performers` bindings resolve only to people.
- A person plays at most one role in a single activity instance.
- When an activity instance with `detailedIn` starts, its performers meet the `people` cardinalities of the called process, role by role. Otherwise its `onError` handler runs.

**State, outputs and effects**

- Attribute names are unique within their scope. A group attribute is not named `members`. An artifact type attribute is not named `authors`, `activity`, `createdAt` or `previous`. No learner attribute is named `groups`.
- Every artifact type id is in PascalCase and does not clash with a built-in type name.
- No attribute or output type is a set of sets (`Set<Set<T>>`).
- Only an output whose type is an artifact type, or a set of one, has `authors` and `fill`. The keys of `fill` are declared attributes of that type, or `previous` (not `authors`, `activity` or `createdAt`), and each value has the attribute's type (for `previous`, the output's artifact type).
- An expression in `fill` does not read the output it belongs to. `ensure` is a `Predicate` and may read every output of the activity.
- `storeIn` and `appendTo` appear only on the outputs of plain and adaptive activities. An output has at most one of each. `storeIn` follows the rules below for an effect with `value`, and `appendTo` those for an effect with `append`.
- An `Effect` has exactly one of `value` and `append`. With `append`, the target has a `Set` type.
- No `Effect` targets an external attribute, and no agent profile lists one in `writes`.
- An effect target `learner.*` appears only in per-learner activities and update steps (and their handlers' `do`); `group.*` only in per-group ones; `process.<name>` only for an output declared in the interface of the enclosing process (never for an input).
- In an activity with `forEach` whose instances run at the same time (no `inTurn: true`), or inside such a `forEach` block, an effect on `process.*` uses `append`.
- *(warning)* In the same activities, an effect sets (`value`) a `course.*` path: concurrent instances overwrite each other.
- *(warning)* Two effects of one activity, `storeIn` and `appendTo` included, write the same path.
- Every process output has a `default` or an optional type.
- In an activity with agents and no performers, every `Effect` target is covered by the `writes` of a declared agent profile.

**Handlers**

- A handler is a mapping, or one of the short forms `continue` and `retry`.
- An activity has non-empty `requires` if and only if it has `onUnmet`.
- An activity with `onTimeout` has `duration.max`.
- A `Handler` has at most one of `retry: true` and `resumeAt`. It may have neither, and no `do` (e.g. `onTimeout: continue`: stop and go on). `whenExhausted` is `fail`, `skip` or `proceed`; `proceed` only on `onUnmet`.
- A `Handler`'s `resumeAt`, if present, is a node of the same `ProcessDefinition` as its activity, at any depth: an activity, an update step, a timer or a block with an id. It is not inside a handler's `do`.
- A `Handler`'s `resumeAt` is not inside a branch of a `ParallelBlock` unless its activity is in that same branch (a jump may leave a parallel block, or restart it by naming the block, but not enter one of its branches).
- A `Handler`'s `resumeAt` is not inside a `RepeatBlock` unless its activity is in that same block.
- A `Handler`'s jump stays within the run of its activity: `resumeAt` is a node inside the innermost `forEach` block that contains the activity. For an activity with `forEach`, that block is the one the activity stands for, so its handlers retry (the instance starts again) or have no jump (the instance ends and counts as completed). A `resumeAt` outside a `forEach` block never names a node inside one.
- If an `onUnmet` handler's `do` is an adaptive `Activity` whose goals use `$missing`, then **every** prerequisite of the attached activity has `goal` set, so `goals($missing)` is never empty.

**Adaptation**

- A generated fragment satisfies every field of its `AdaptationSpec`'s `constraints`.
- A generated fragment's `people` cardinalities, role by role, are met by the performers of the adaptive activity instance that generates it. A fragment that breaks this rule is invalid, so generation is retried or `fallback` is used.
- A generated fragment, and the `fallback` process, declare in their interface every output of the adaptive activity, with the same type.

**Expressions**

- Every expression type-checks against the type expected by its slot (§4.6), and every root and variable is used only where it is available (§4.4).

---

## 6. Open decisions

Decisions 1–20 were closed by draft 4.5; the table keeps them as a record of what was decided and why, in draft-5 terms. Draft 5 added 21–24, from the [readability proposals](../v4/readability-proposals.md). New questions get new numbers.

| # | Question | Current position |
| --- | --- | --- |
| 1 | Who generates adaptive fragments (rules, LLM, hybrid), and how much freedom do they have? | Closed in draft 4.5: the language fixes the generator's contract (the `AdaptationSpec` constraints, mandatory validation, retry, then `fallback`, §3.10); how the generator works is up to its agent profile (`adaptive.generator`) |
| 2 | Granularity of the learner model | Closed in draft 4.5: mastery per competence plus the schema's attributes. Finer detail comes from the competence hierarchy (`parent`), not from a new mechanism |
| 3 | Cancellation semantics on jumps | Decided: a jump that leaves a `parallel` block cancels all its branches (no `SUSPEND`); a jump within one branch cancels nothing outside it (§3.9) |
| 4 | Primary concrete syntax (textual, graphical, both) | Closed in draft 4.5: the YAML text is normative (§2). A graphical notation is a view generated from it; lanes and layout are derived from the model (e.g. lanes from performer roles) |
| 5 | Deterministic rule for `peer()` | Closed in draft 3: `peer()` removed; pairs are groups |
| 6 | Effects on `learner.*` inside per-group activities | Closed in draft 3: not allowed; team results go in `group.*`, and an update step copies them to members |
| 7 | Mixed prerequisites (with and without `goal`) before an adaptive remediation | Closed in draft 4.5: forbidden statically (§5), since the validator can catch what a runtime fallback would hide |
| 8 | Engine | Closed in draft 4.5 as a language question: an architecture choice, described in the execution semantics (a dedicated engine with CPN semantics and late binding; CPN Tools for simulation and verification) |
| 9 | Custom roles with built-in meaning | Closed in draft 4.5: a role has none. To include several roles, use a set literal: `[people(TRAINER), people(FACILITATOR)]` |
| 10 | Authors of an artifact | Closed in draft 3: all performers of the producing instance, unless the output names its `authors` with a binding (§3.8) |
| 11 | Revisions of an artifact | Closed in draft 4.5: a revision is a new artifact whose built-in `previous` names the one it revises, set by the output with `fill: { previous: ... }` (§3.8) |
| 12 | Removing from a set | Closed in draft 4.5: only `append`. To take an item away, mark it with an attribute (e.g. `withdrawn: true`) and leave it out with `filter`; sets only grow, and the history stays visible |
| 13 | External attributes that change during the course | Closed in draft 4.5: read once, when the person joins. An attribute that changes is not external: it is state that an activity updates |
| 14 | A learner's group | Closed in draft 4.5: built-in navigation `h.groups`, the groups of `course.groups` that `h` is a member of, read-only (§4.4) |
| 15 | `learner` inside a process called per learner | Closed in draft 3: `learner` and `group` do not cross into a called process; the caller passes what is needed as process inputs, e.g. `with: { trainee: learner }` (§3.2) |
| 16 | Order of the turns when instances take turns (`inTurn`) | Closed in draft 4.5: optional `orderBy`, ascending, ties broken by id; without it, by id (§3.4) |
| 17 | Instances stopped by `doneWhen` | Closed in draft 4.5: at a `deadline` they are stopped as on a timeout and keep what was handed in; with `atLeast` or `fraction` they are cancelled (§3.4) |
| 18 | Repetition without a failure | Closed in draft 4.5: a `repeat` block, `{ repeat: { until, maxIterations }, sequence }`, checked after each iteration and always bounded; reaching the bound is not a failure (§3.6) |
| 19 | Block ids | Closed in draft 4.5: a block takes an optional `id`, needed only as a jump target, e.g. to take a decision or a choice again (§3.6) |
| 20 | Choices nobody makes | Closed in draft 4.5: a `choice` block may have `after` and `default`: the default option is taken if nobody has chosen by then (§3.6). Not adopted: an `if` per option (wrap the block in a `decision` instead), and letting `TRAINER`s choose for others |
| 21 | Models split across files | Open. A model is one file. Proposed: `imports` of shared catalogues (competences, roles, artifact types) and of processes, with one namespace for ids (readability proposal P7) |
| 22 | Name of the `decision` block | Closed in draft 5: kept. `branch` was proposed, to free the word from teachers' decisions modelled in examples (`decision-point`, `DecisionLog`), but it already names the parts of `parallel`, `decision` and `choice` blocks |
| 23 | Lowercase values | Closed in draft 5: only values that the notation alone uses are lowercase (resource types, `whenExhausted`, Bloom levels, handler short forms). Values that expressions read, such as modalities, stay constants in capitals, since `online-async` would read as a subtraction |
| 24 | Effects written as a map (`effects: { set: {...}, append: {...} }`) | Closed in draft 5: not adopted. `storeIn` and `appendTo` cover the common case, and a map would lose the order of the effects |

---

## Appendix A. Metamodel

The classes behind the YAML notation, for tool builders. Section 3 explains what they mean.

### A.1 Notation and mapping to a metamodel

- `T?` optional, `T[]` list, `Set<T>` set, `Map<K,V>` map
- `extends` inheritance, `abstract` non-instantiable
- References to other elements are by id. In the YAML notation a `Ref<T>` attribute holds the plain id (`detailedIn: teaching-segment`); `@` is used only inside expressions

- Classes with `extends` become metamodel classes with inheritance. Multiple inheritance is allowed.
- `abstract class` are abstract metamodel classes.
- Enumerations start with `E` and are declared next to the class that first uses them.
- Primitive types: `Bool`, `Int`, `Real`, `String`, `Duration`, `Timestamp`, `ID`, `URI`, and `DataType` (a type of §4.3 written as text, e.g. `Real?`, `Set<Activity>` or `Set<ToolCard>`; `T | null` in YAML is read as `T?`).
- A class with no attributes is written with an empty body: `class Predicate extends Expression {}`.
- `Ref<T>` attributes become metamodel references.
- `T`, `T?` and `T[]` attributes become metamodel attributes with multiplicity 1, 0..1, 0..\*, respectively.
- This holds when `T` is a primitive type (Bool, Int, Real, String, Duration, Timestamp, Enum). Otherwise they become containment references.
- `Set<T>` attributes become unordered containment references.
- `Map<K,V>` attributes become unordered containment of object of class `<K>To<V>MapEntry` with attributes `key: K` and `value: V`.

**Shorthands are not in the metamodel.** A reader expands them (§2) before building the model: a `performers` list into a map, the default performers into a map, an output's `storeIn` and `appendTo` into `Effect`s listed before the activity's own, `retry: true` into `resumeAt` naming the activity, and the handler words `continue` and `retry` into handlers. `as` is not a shorthand: it is kept, so that tools can show the name.

### A.2 Packages

| Package | Content |
| --- | --- |
| **Core** | `Element`, expressions, `StatePath`, `DurationSpec` |
| **Process** | model root, process definitions, interfaces |
| **Flow** | sequences, activities, activity types, update steps, timers, blocks, handlers |
| **Knowledge** | competences, learning goals, pedagogical strategies, state, prerequisites, effects |
| **Participation** | roles, agent profiles, completion |
| **Artifacts** | artifact types |
| **Resources & Services** | educational and physical resources, services |
| **Adaptation** | adaptive specs, constraints |

### A.3 Class hierarchy

```text
Element
├── Model                         (root)
├── ProcessDefinition
├── FlowNode
│   ├── Activity
│   ├── UpdateStep
│   ├── TimerEvent
│   └── Block
│       ├── ParallelBlock
│       ├── DecisionBlock
│       ├── ChoiceBlock
│       ├── ForEachBlock
│       └── RepeatBlock
├── ActivityType
├── Competence, LearningGoal, PedagogicalStrategy
├── Role
├── AgentProfile
├── ArtifactType
├── Resource
│   ├── EducationalResource
│   └── PhysicalResource
└── Service
```

### A.4 Core

```typescript
abstract class Element {
  id: ID
  name: String
  description: String?
}

abstract class Expression {               // written in the expression language (§4)
  body: String
}

class Predicate extends Expression {}     // → Bool
class ValueExpr extends Expression {}     // → a value of the type expected by the slot
class BindingExpr extends Expression {}   // → Set<Person>

class StatePath {                         // restricted sub-grammar, see §4.7
  path: String
}

class DurationSpec {                      // per activity instance
  expected: Duration?
  max: Duration?                          // stops the instance only with onTimeout (§3.9)
}
```

### A.5 Process

```typescript
class Model extends Element {               // root: everything shared
  roles: Role[]                             // in addition to the predefined TRAINER and LEARNER
  activityTypes: ActivityType[]             // in addition to the predefined types
  competences: Competence[]
  goals: LearningGoal[]
  strategies: PedagogicalStrategy[]
  artifactTypes: ArtifactType[]
  state: State
  agents: AgentProfile[]
  services: Service[]
  resources: Resource[]
  processes: ProcessDefinition[]
}

class ProcessDefinition extends Element {
  interface: ProcessInterface
  sequence: Sequence                      // the body: its nodes run in order
  origin: EProcessOrigin
}

enum EProcessOrigin { AUTHORED, GENERATED }

class ProcessInterface {
  people: Map<Ref<Role>, Cardinality>     // e.g. TRAINER 1..1, LEARNER 2..*; a role not listed: 0..*
  goals: Ref<LearningGoal>[]              // goals the process works towards
  strategies: Ref<PedagogicalStrategy>[]  // strategies the process implements to reach its goals
  inputs: AttributeDef[]                  // given by the calling activity's with; read as process.<name>
  outputs: AttributeDef[]                 // returned to the calling activity as $output
}

class Cardinality {
  min: Int
  max: Int?                               // null = unbounded
}
```

### A.6 Flow

#### Sequences and nodes

```typescript
class Sequence {                          // written as the plain list of its nodes
  nodes: FlowNode[]                       // run one after the other
}

abstract class FlowNode extends Element {}  // an activity, an update step, a timer or a block
```

#### Activities and update steps

```typescript
class ActivityType extends Element {}     // predefined: LECTURE, STUDY, EXERCISE, ASSESSMENT, DISCUSSION,
                                          // FEEDBACK, APPROVAL, GROUP_FORMATION; ids in capitals

class Activity extends FlowNode {
  type: Ref<ActivityType>?                // what is done; may be omitted with detailedIn or adaptive

  // How the content is defined: at most one of the three. None = a plain activity.
  detailedIn: Ref<ProcessDefinition>?     // R1: detailed in another process
  adaptive: AdaptationSpec?               // R2: generated at runtime
  invokes: Ref<Service>?                  // the process itself calls a service
  with: Map<String, ValueExpr>            // with detailedIn or invokes: keys = the process's or service's inputs; evaluated at start

  performers: Map<Ref<Role>, BindingExpr> // who plays each role; YAML also: a list of roles, or the default (§3.4)
  // forEach, as, inTurn, orderBy, doneWhen: shorthand for a ForEachBlock whose sequence is this activity alone (§3.4)
  forEach: ValueExpr?                     // Set<Person> or Set<Group>: one instance (run) per element; none = one instance
  as: String?                             // only with forEach: the element's name in place of learner / group
  inTurn: Bool                            // only with forEach; default false: instances run at the same time
  orderBy: ValueExpr?                     // only with inTurn: the order of the turns, ascending; none = by id
  doneWhen: CompletionCondition?          // only with forEach; none = all instances
  modality: EModality?
  duration: DurationSpec?
  requires: Prerequisite[]
  effects: Effect[]                       // YAML: an output's storeIn / appendTo are effects too (§3.7)
  goals: Ref<LearningGoal>[]              // goals the activity works towards (documentation for authors and generators)
  resources: Ref<Resource>[]              // material and tools used; physical resources are reserved
  agents: Ref<AgentProfile>[]             // agents the activity needs (§3.5)
  uses: ValueExpr?                        // artifacts the performers work on (§3.8)
  outputs: OutputDef[]                    // named results, read as $output.<name>
  onUnmet: Handler?                       // a prerequisite is false (§3.9)
  onTimeout: Handler?                     // duration.max reached; the instance completes with the outputs handed in
  onError: Handler?                       // service, expression or ensure error
}

class UpdateStep extends FlowNode {       // YAML: update: <id>; done by the engine, completes at once (§3.3)
  forEach: ValueExpr?
  as: String?
  inTurn: Bool
  orderBy: ValueExpr?
  doneWhen: CompletionCondition?
  effects: Effect[]
  onError: Handler?                       // an expression error
}

enum EModality  { IN_PERSON, ONLINE_SYNC, ONLINE_ASYNC }
```

#### Timers

```typescript
class TimerEvent extends FlowNode {       // wait, then continue
  after: Duration?                        // exactly one of after / at
  at: ValueExpr?                          // → Timestamp
}
```

#### Handlers

```typescript
class Handler {                           // YAML also: continue = {}, retry = { retry: true }
  do: Activity?                           // what to do first (e.g. remediation); none = nothing
  resumeAt: Ref<FlowNode>?                // the node where the flow resumes; none = after the activity, as if it had completed
                                          // YAML: retry: true = resumeAt the activity itself
  maxAttempts: Int                        // how often the handler may run for the activity within one run (§3.9); default 1
  whenExhausted: EExhausted               // what happens when maxAttempts is used up; default fail
}

enum EExhausted { fail, skip, proceed }  // proceed: onUnmet only
```

#### Blocks

```typescript
abstract class Block extends FlowNode {}  // id optional: needed only as a jump target (§3.6)

class ParallelBlock extends Block {       // YAML: parallel: [[...], [...]]
  branches: Sequence[]                    // ≥ 2; all run at once; the block ends when every branch has ended
}

class DecisionBlock extends Block {       // YAML: decision: [{ if: ..., then: [...] }, ..., { else: [...] }]
  branches: DecisionBranch[]              // the first whose `if` holds runs, in the order written
}

class DecisionBranch {
  if: Predicate?                          // none = the else branch: at most one, last
  then: Sequence                          // may be empty
}

class ChoiceBlock extends Block {         // YAML: { choice: [{ option: "...", then: [...] }, ...], by: ... }
  options: ChoiceOption[]                 // ≥ 2; offered in the order written; exactly one runs
  by: BindingExpr                         // Set<Person> or Person: who may choose; the first choice counts
  after: Duration?                        // with default: how long to wait for a choice; none = no limit
  default: String?                        // with after: the option taken when nobody has chosen
}

class ChoiceOption {
  option: String                          // the label shown to the people in by; distinct within the block
  then: Sequence                          // may be empty
}

class ForEachBlock extends Block {        // YAML: { forEach: ..., sequence: [...] }
  forEach: ValueExpr                      // Set<Person> or Set<Group>: one run of the sequence per element
  as: String?                             // the element's name in place of learner / group
  inTurn: Bool                            // default false: runs at the same time
  orderBy: ValueExpr?                     // only with inTurn: the order of the turns, ascending; none = by id
  doneWhen: CompletionCondition?          // none = all runs
  sequence: Sequence                      // run once per element, with learner or group bound
}

class RepeatBlock extends Block {         // YAML: { repeat: { until: ..., maxIterations: n }, sequence: [...] }
  until: Predicate                        // checked after each iteration; true = the block ends
  maxIterations: Int                      // ≥ 1; reached = the block ends (not a failure)
  sequence: Sequence                      // ≥ 1 node; run once per iteration
}
```

In the YAML notation a `parallel`, `decision` or `choice` block is written with its kind as key and its branches or options as value (`parallel: <branches>`, `decision: <branches>`, `choice: <options>`), and its optional `id` (and, for `choice`, its `by`, `after` and `default`) as sibling keys. A `ForEachBlock` is written with its attributes as keys (`forEach`, `as`, `inTurn`, `orderBy`, `doneWhen`, `sequence`, `id`); a node with `forEach` and no `activity` or `update` key is a `forEach` block. A `RepeatBlock` is written `repeat: { until, maxIterations }` next to its `sequence` (and `id`). The `DecisionBranch` without `if` is written `{ else: [...] }` rather than `{ then: [...] }`. A `DecisionBlock` with no `else` behaves as if it had `{ else: [] }`.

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

enum EBloomLevel { remember, understand, apply, analyze, evaluate, create }

class PedagogicalStrategy extends Element {}   // a named teaching approach; described in `description`

class State {                             // YAML: state
  learner: AttributeDef[]                 // one copy per learner
  group: AttributeDef[]                   // one copy per group
  course: AttributeDef[]                  // one copy shared by the whole course
}

class AttributeDef extends Element {
  type: DataType
  default: ValueExpr?
  external: Bool                          // set from outside the course by the runtime, read-only (§3.7); default false
}

class OutputDef extends AttributeDef {    // an activity output; YAML also: storeIn, appendTo (§3.7)
  authors: BindingExpr?                   // artifact outputs only; default: all performers of the instance
  fill: Map<String, ValueExpr>            // artifact outputs only: attributes set by the model, not by the performers
  ensure: Predicate?                      // checked at completion; false → onError (ENSURE_FAILED)
}

class Prerequisite {                      // YAML: an item of requires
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
  services: Ref<Service>[]                // services the agent may call
  reads: StatePath[]                      // state the agent may read
  writes: StatePath[]                     // state the agent may write (implies read); never external attributes
}

class CompletionCondition {               // YAML: doneWhen; at most one field; none = all instances
  atLeast: ValueExpr?                     // → Int
  fraction: ValueExpr?                    // → Real in [0, 1]
  deadline: ValueExpr?                    // → Duration since the activity or forEach block started; running instances stop as on a timeout
}
```

### A.9 Artifacts

```typescript
class ArtifactType extends Element {      // id in PascalCase, used as a type name
  attributes: AttributeDef[]              // set when an artifact is produced; never changed
}
```

Built-in attributes of every artifact (`authors`, `activity`, `createdAt`, `previous`) are listed in §3.8. Artifacts themselves are runtime records (see [Execution Semantics](lpmn-execution-semantics.md) §1.5).

### A.10 Resources & Services

```typescript
abstract class Resource extends Element {}

class EducationalResource extends Resource {
  type: EResourceType
  uri: URI
  goals: Ref<LearningGoal>[]              // the goals it covers
  difficulty: Real?
  modality: EModality?
  estimatedDuration: Duration?
}

enum EResourceType { document, slides, video, dataset, interactive, link, tool }

class PhysicalResource extends Resource {
  type: EPhysicalResourceType
  capacity: Int
}

enum EPhysicalResourceType { room, lab, device, other }

class Service extends Element {           // an external system called by agents or by invokes
  inputs: AttributeDef[]
  outputs: AttributeDef[]
}
```

### A.11 Adaptation

```typescript
class AdaptationSpec {
  goals: ValueExpr                        // → Set<LearningGoal>, e.g. [@G-select] or goals($missing)
  constraints: AdaptationConstraints?
  generator: Ref<AgentProfile>?           // none = the engine's default generator
  until: Predicate?                       // default: every goal in `goals` is reached
  maxIterations: Int                      // default 1
  fallback: Ref<ProcessDefinition>?       // none = the activity's onError runs
}

class AdaptationConstraints {             // every field is optional; empty list = no restriction
  maxActivities: Int?
  maxDuration: Duration?
  modalities: EModality[]                 // allowed modalities
  taskTypes: Ref<ActivityType>[]          // allowed activity types
  requiredTaskTypes: Ref<ActivityType>[]  // types that must appear at least once
  lastTaskType: Ref<ActivityType>?        // e.g. ASSESSMENT
  agents: Ref<AgentProfile>[]             // agents the fragment may declare
  resources: Ref<Resource>[]              // resources the fragment may use
  strategies: Ref<PedagogicalStrategy>[]  // strategies the fragment's interface may list
}
```

---

## Appendix B. Changes from draft 4

Draft 5 makes draft 4.5 easier to read and write. It changes the notation, the names and the documents, not what a model means: every draft-4.5 model has a draft-5 equivalent that runs the same way, and the execution semantics change only in names. The changes apply the [readability proposals](../v4/readability-proposals.md) P1–P6, P9, P10 and P11. P7 (multi-file models) is open decision 21; P8 (tooling) is left to the tools, except that [check_v5.py](tools/check_v5.py) checks the new notation and reports draft-4 keys. The changes from draft 3 to draft 4 are in [draft 4, Appendix B](../v4/learning-process-language-spec-v4.md#appendix-b-changes-from-draft-3).

| Step | Change | Proposal | Motivation |
| --- | --- | --- | --- |
| 1 | **Performer shorthands.** `performers` may be a list of roles (`[TRAINER, LEARNER]` = everyone in each), or mix roles and maps. A per-learner activity with neither performers nor agents is done by its learner, a per-group one by the group's members (§2, §3.4) | P1 | In the six scenarios, `{ TRAINER: "people(TRAINER)", LEARNER: "people(LEARNER)" }` was written about 35 times and `{ LEARNER: "learner" }` about 20 |
| 2 | **`storeIn` and `appendTo`** on an output: the two most common effects, written next to the output they store (§3.7) | P1 | Most effects stored an output unchanged; about 70 of them in the scenarios |
| 3 | **Binders with `where` and `for`**: `filter(x in S where p)`, `collect(e for x in S)`, `avg(e for x in S)`. **Expressions unquoted** unless YAML requires quotes; `T \| null` for optional types; `fraction` a number (§2, §4) | P2 | The binder's `:` forced quotes around every expression in YAML |
| 4 | **`as`** names the element of a `forEach` (§3.4) | P3 | `TRAINER: learner` needed a paragraph to explain; nested blocks bound two roots with fixed names |
| 5 | **Update steps are explicit**: `update: <id>` (§3.3). A plain activity always has a type and performers or agents | P4 | A forgotten `performers` silently turned a task for people into an engine step |
| 6 | **Handler jumps**: `resumeAt: <node>` instead of `then`; `retry: true` for the activity itself. **Short forms** `continue` and `retry` (§3.9) | P4, P5 | `then` was a list of nodes in branches and one node in handlers (SCN03); `onTimeout: {}` was cryptic |
| 7 | **Declared activity types**: `activityTypes`, like `roles` (§3.3) | P6 | SCN02 needed a type for one person checking material on their own |
| 8 | **Renames** (table below): one word per concept, named for what it does in a course; values that only the notation uses in lowercase (§3.12) | P4, P11 | Words with two meanings (`set`, `then`, `input`/`inputs`, `calls`/`invokes`, tool), several words for one concept (goals, person), vague or long keys |
| 9 | **Documentation**: a chooser of constructs (§3.0), core and *(advanced)* material marked, naming conventions (§3.12), a quick reference (Appendix C), English ids in every example | P9, P11 | The evaluation found prerequisites used where a decision was meant; edge cases came before most readers needed them |
| 10 | **Execution semantics**: a terminology bridge, a traced example, and the long rows of the construct table as prose ([semantics §3](lpmn-execution-semantics.md#3-changes-from-draft-4)) | P10 | The spec spoke of instances where the runtime model speaks of runs |

**Not adopted.** Renaming `decision` to `branch` (open decision 22), lowercase modalities (23), effects as a map (24), the alternative of P5 in which `duration.max` stops an instance by default (it would change the meaning of existing models), and the handler word `skip` (the same as `continue`).

**Migrating a draft-4 model.** Rename the keys as below, rewrite the binders, and write update steps with `update:`. The rest is optional: shorthands, unquoted expressions and `as` only make a model shorter. The six scenario models were migrated by a script, and pass [check_v5.py](tools/check_v5.py).

| Draft 4 | Draft 5 |
| --- | --- |
| `stateSchema: { learnerAttributes, groupAttributes, contextAttributes }` | `state: { learner, group, course }` |
| root `context` | root `course` |
| `provided: true` | `external: true` |
| `prerequisites` / `onPrerequisiteFailed` | `requires` / `onUnmet` |
| handler `then: <node>` | `resumeAt: <node>`; `retry: true` for the activity itself |
| `exhausted: FAIL / SKIP / PROCEED` | `whenExhausted: fail / skip / proceed` |
| `onTimeout: {}` | `onTimeout: continue` |
| `exclusive` block | `choice` block |
| `concurrency: SEQUENTIAL` / `PARALLEL` | `inTurn: true` / (default) |
| `completion` | `doneWhen` |
| `calls` / `input` | `detailedIn` / `with` |
| `tools` (model, agent profile), `Tool` | `services`, `Service` |
| output `set` | output `fill` |
| `adaptive.exitCondition` | `adaptive.until` |
| `contributes` (activity), `covers` (resource) | `goals` |
| `documentation` | `description` |
| type `Human` | type `Person` |
| a plain activity with no performers and no agents | `update: <id>` |
| `filter(x in S : p)`, `all`, `any`, `count` | `filter(x in S where p)`, … |
| `collect(x in S : e)`, `avg(x in S : e)` | `collect(e for x in S)`, `avg(e for x in S)` |
| `type: "T?"` | `type: T \| null` |
| resource types, physical resource types, Bloom levels in capitals | in lowercase |

---

## Appendix C. Quick reference

Every key of the notation, with its default and the section that explains it. *Expr* is an expression (§4); *id* a reference to an element.

**Model** (§3.1): `model`, `name`, `description`, `roles`, `activityTypes`, `competences`, `goals`, `strategies`, `artifactTypes`, `state` (`learner`, `group`, `course`), `agents`, `services`, `resources`, `process` or `processes`.

**Declarations**

| Element | Keys |
| --- | --- |
| role, activity type (§3.3, §3.4) | `id` (capitals), `name`, `description` |
| competence (§3.7) | `id`, `name`, `parent` |
| goal (§3.7) | `id`, `name`, `competence`, `targetLevel`, `bloomLevel` (`remember` … `create`) |
| strategy (§3.7) | `id`, `name`, `description` |
| artifact type (§3.8) | `id` (PascalCase), `description`, `attributes` |
| attribute (§3.7) | `name`, `type`, `default`, `external` (default `false`) |
| agent profile (§3.5) | `id`, `services`, `reads`, `writes` |
| service (§3.11) | `id`, `inputs`, `outputs` |
| educational resource (§3.11) | `id`, `type` (`document`, `slides`, `video`, `dataset`, `interactive`, `link`, `tool`), `uri`, `goals`, `difficulty`, `modality`, `estimatedDuration` |
| physical resource (§3.11) | `id`, `type` (`room`, `lab`, `device`, `other`), `capacity` |

**Process** (§3.2): `process`, `interface` (`people`, `goals`, `strategies`, `inputs`, `outputs`), `sequence`.

**Nodes**

| Node | Keys | See |
| --- | --- | --- |
| `activity: <id>` | `type`; at most one of `detailedIn`, `adaptive`, `invokes`, with `with`; `performers`; `agents`; `forEach`, `as`, `inTurn` (default `false`), `orderBy`, `doneWhen` (`atLeast`, `fraction` or `deadline`); `modality` (`IN_PERSON`, `ONLINE_SYNC`, `ONLINE_ASYNC`); `duration` (`expected`, `max`); `requires`; `uses`; `resources`; `goals`; `outputs`; `effects`; `onUnmet`, `onTimeout`, `onError` | §3.3, §3.4 |
| `update: <id>` | `forEach`, `as`, `inTurn`, `orderBy`, `doneWhen`; `effects`; `onError` | §3.3 |
| `timer: <id>` | `after` or `at` | §3.6 |
| `parallel` | a list of branches; `id` | §3.6 |
| `decision` | a list of `{ if, then }`, optionally `{ else }` last; `id` | §3.6 |
| `choice` | a list of `{ option, then }`; `by`; `after` with `default`; `id` | §3.6 |
| `forEach` block | `forEach`, `as`, `inTurn`, `orderBy`, `doneWhen`, `sequence`; `id` | §3.6 |
| `repeat` block | `repeat: { until, maxIterations }`, `sequence`; `id` | §3.6 |

**Inside an activity**

| Element | Keys | See |
| --- | --- | --- |
| output | `name`, `type`, `default`; `storeIn`, `appendTo`; `authors`, `fill` (artifact outputs); `ensure` | §3.7, §3.8, §3.9 |
| effect | `target`; `value` or `append` | §3.7 |
| prerequisite (item of `requires`) | `condition`, `goal` | §3.9 |
| handler | `do`; `retry: true` or `resumeAt`; `maxAttempts` (default 1); `whenExhausted` (`fail` default, `skip`, `proceed`); or a short form, `continue` or `retry` | §3.9 |
| `adaptive` | `goals`, `constraints`, `generator`, `until`, `maxIterations` (default 1), `fallback` | §3.10 |

**Expressions** (§4): roots `learner`, `group`, `course`, `process` and names given with `as`; variables `$output`, `$attempt`, `$missing`; references `@id`; binders `all`, `any`, `count`, `filter` (`x in S where p`), `collect`, `avg` (`e for x in S`); functions `people`, `reached`, `completed`, `goals`, `size`, `round`, `min`, `max`, `now`, `elapsed`.
