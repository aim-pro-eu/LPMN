# LPMN YAML Notation (draft 5)

How LPMN models are written: the YAML text format, the shorthands and what they stand for, and a guide to choosing constructs.

**Status:** fifth working draft, Dec 2026. Part of the v5 specification:

| Document | Normative for |
| --- | --- |
| [LPMN Metamodel](lpmn-metamodel.md) | the concepts and the structure of a valid model |
| **LPMN YAML Notation** (this document) | how models are written |
| [LPMN Expression Language](lpmn-expressions.md) | expressions and effect lines |
| [LPMN Runtime and Execution Semantics](lpmn-runtime.md) | how models execute |

**Audience.** People who write models (course designers, trainers) and generators of adaptive fragments. Start with §2, a complete example; §3–§8 explain each construct; §10 tells you which construct to use when; §11 is a one-page reference. Conditions, bindings and effect lines are written in the [expression language](lpmn-expressions.md). The concepts are defined in the [metamodel](lpmn-metamodel.md); this document says how to write them and, informally, what they do.

---

## Contents

1. [Conventions](#1-conventions)
2. [A first example](#2-a-first-example)
3. [Model declarations](#3-model-declarations)
4. [Processes](#4-processes)
5. [Activities](#5-activities)
6. [Update steps and waits](#6-update-steps-and-waits)
7. [Blocks](#7-blocks)
8. [Handlers](#8-handlers)
9. [Shorthands](#9-shorthands)
10. [Modeling guide](#10-modeling-guide)
11. [Quick reference](#11-quick-reference)

---

## 1. Conventions

**Files.** A model is one YAML file, valid YAML 1.2. The text is the normative syntax; a graphical view, if any, is generated from it (lanes from performer roles, layout from the block structure).

**Keys are metamodel attributes.** Every key is the name of an attribute in the [metamodel](lpmn-metamodel.md); optional attributes are left out. The exceptions are the *kind keys*, which say what a node is and hold its id or its main attribute (§1.1), and the shorthands of §9.

**Ids and names.**

| Element | Style | Examples |
| --- | --- | --- |
| roles | capitals | `TRAINER`, `LEARNER`, `OBSERVER` |
| artifact types | PascalCase | `ToolCard`, `DecisionLog` |
| attributes, inputs, outputs | camelCase | `lastScore`, `toolCard` |
| everything else (processes, nodes, goals, agents, resources, services) | kebab-case, dots allowed for hierarchies | `peer-review`, `G-justify`, `sql.select` |
| enumeration literals | capitals | `IN_PERSON`, `SEQUENTIAL` |

**References.** Where a key expects a reference to an element, write its plain id: `calls: teaching-segment`, `goals: [G1, G2]`, `jumpTo: practice`. Inside expressions, references to model elements are marked with `@`: `learner.mastery[@sql.select]`.

**Expressions** ([expression language](lpmn-expressions.md)) are written as plain YAML scalars, without quotes, in block style:

```yaml
forEach: filter(l in people(LEARNER) where l.solution != null)
effects:
  - learner.mastery[@sql.select] = max(learner.mastery[@sql.select], $output.score)
```

Quote an expression only when YAML would read it otherwise:

- inside a flow collection (`{ ... }` or `[ ... ]`), when it contains `,`, `[`, `]`, `{` or `}`: `{ if: "learner.mastery[@D04] >= 0.4", goal: G2 }`;
- when it starts with `"` or `@`.

A YAML list where an expression is expected is a set literal (§9): `uses: [learner.decisionLog, learner.feedbackNotes]`.

**Types** are written as in the [metamodel](lpmn-metamodel.md#11-types): `Bool`, `Int`, `Real`, `String`, `Duration`, `Timestamp`, an enumeration (`EModality`), `Human`, `Group`, an artifact type, `Set<T>`. An optional type is written `T | null`: `type: Real | null`.

**Durations**: a number and a unit, no space: `30s`, `45min`, `1.5h`, `7d`, `2w`.

**Text.** `name` and `description` are free text. Inside a flow mapping, quote it; for long text use a block scalar (`description: >-`) in block style.

### 1.1 Kind keys

A node is a YAML mapping whose kind key says what it is:

| Node | Kind key and its value | Other keys |
| --- | --- | --- |
| activity | `activity: <id>` | §5 |
| update step | `update: <id>` | `effects`, and §9's `forEach` |
| wait | `wait: <id>` | `after` or `at` |
| `if` block | `if: <condition>` | `then`, `else`, `id` |
| parallel block | `parallel:` a map from branch label to sequence | `id` |
| choice block | `choice:` a map from option label to sequence | `by`, `timeout`, `default`, `id` |
| `forEach` block | `forEach: <expression>` | `sequence`, `concurrency`, `orderBy`, `completion`, `id` |
| repeat block | `repeat:` a sequence | `until`, `maxIterations`, `id` |

A sequence is a YAML list of nodes. A node with `forEach` and `activity` (or `update`) is the shorthand of §9.1, not a block.

At model level, `model: <id>` starts the file and every process starts with `process: <id>`.

---

## 2. A first example

An introductory SQL course: a lecture, personalised practice that produces a solution, automatic grading, a review in pairs, a recap lecture if the class scored low, and a final discussion of the solutions.

```yaml
model: sql-course
roles:
  - { id: OBSERVER, description: "Watches and takes notes; is not assessed" }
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
    - { name: priorSql,  type: Bool, provided: true }     # known at enrolment, read-only
    - { name: lastScore, type: Real | null }
    - { name: solution,  type: SqlSolution | null }
  course:
    - { name: gallery,   type: Set<SqlSolution>, default: [] }
    - { name: groups,    type: Set<Group>,       default: [] }   # review pairs
agents:
  - id: sql-tutor
    services: [sql-sandbox]
    reads: [learner.mastery]
    writes: [course.groups]
  - id: grader
    writes: [learner.mastery, learner.lastScore]
services:
  - id: sql-sandbox                                     # called by the tutor agent
    inputs:  [ { name: query,  type: String } ]
    outputs: [ { name: result, type: String } ]
resources:
  - { id: select-slides, type: SLIDES, uri: "https://example.org/sql/select.pdf", goals: [G-select] }
  - { id: web-sandbox,   type: TOOL,   uri: "https://example.org/sql/sandbox" }   # used by learners

processes:
  - process: intro-sql
    roles: { TRAINER: 1, LEARNER: 2..*, OBSERVER: 0..2 }
    goals: [G-select]
    strategies: [worked-examples, peer-learning]
    sequence:                                           # the nodes run in the order written
      - activity: lecture
        type: LECTURE
        modality: IN_PERSON
        performers: [TRAINER, LEARNER, OBSERVER]        # everyone in these roles
        resources: [select-slides]

      - activity: practice
        forEach: people(LEARNER)                        # one instance per learner
        completion: { fraction: 0.8 }
        goals: [G-select]
        adaptive:
          constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC],
                         strategies: [worked-examples] }
          generator: sql-tutor
          maxIterations: 2                              # until: by default, every goal reached
          fallback: standard-practice                   # a hand-written process, not shown
        requires:
          - if: learner.priorSql or learner.mastery[@sql.tables] >= 0.5
            goal: G-tables
        performers: { LEARNER: learner }
        agents: [sql-tutor]
        resources: [web-sandbox]
        outputs: [ { name: solution, type: SqlSolution } ]   # every fragment must return it
        effects:
          - learner.solution = $output.solution
          - course.gallery += $output.solution
        onUnmet:
          do: { activity: catch-up, goals: goals($unmet), adaptive: { generator: sql-tutor },
                performers: { LEARNER: learner } }
          jumpTo: practice                              # back to practice: prerequisites checked again
          maxAttempts: 2

      - activity: grading
        type: ASSESSMENT
        forEach: filter(l in people(LEARNER) where l.solution != null)   # only who has a solution
        agents: [grader]                                # no performers: the agent does it
        uses: learner.solution
        outputs: [ { name: score, type: Real } ]
        effects:
          - learner.lastScore = $output.score
          - learner.mastery[@sql.select] = max(learner.mastery[@sql.select], $output.score)

      - activity: form-pairs
        type: GROUP_FORMATION
        agents: [sql-tutor]
        outputs: [ { name: pairs, type: Set<Group> } ]
        effects:
          - course.groups = $output.pairs

      - activity: peer-review
        type: FEEDBACK
        forEach: course.groups                          # one instance per pair
        performers: { LEARNER: group.members }
        uses: filter(s in course.gallery where any(a in s.authors where a in group.members))

      - if: avg(l.lastScore for l in people(LEARNER)) < 0.6   # no else: if the class did well, nothing runs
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

| Element | Shows |
| --- | --- |
| `roles`, `lecture` | a custom role, and an activity with everyone together (§5.2) |
| `priorSql` | a provided, read-only attribute (§3.3) |
| `practice` | an adaptive activity run once per learner, with an AI tutor, a tool resource, a prerequisite with a remediation, and an artifact added to a shared collection (§5, §8, §9.1) |
| `grading` | an activity done by an agent alone, only for the learners who have a solution (§5.2) |
| `form-pairs`, `peer-review` | groups formed by an agent, and an activity run once per group on the group's artifacts (§5.5, §7.4) |
| the `if` | a condition on the class's scores, with no `else` (§7.1) |

---

## 3. Model declarations

A model declares once everything its processes share. Every key is optional except `model` and `processes`.

| Key | Content | Metamodel |
| --- | --- | --- |
| `model` | the model's id; `name` and `description` may follow | `Model` |
| `roles` | roles in addition to `TRAINER` and `LEARNER` | `Role` |
| `competences`, `goals`, `strategies` | what can be learned, target levels, teaching approaches | `Competence`, `Goal`, `Strategy` |
| `artifactTypes` | the kinds of artifact that activities produce | `ArtifactType` |
| `state` | the variables kept per learner, per group and for the course | `StateSchema` |
| `agents` | agent profiles | `AgentProfile` |
| `services` | external services | `Service` |
| `resources` | material, tools for people, rooms, labs | `Resource` |
| `processes` | a list of processes, each starting with `process: <id>` | `Process` |

### 3.1 Roles, competences, goals, strategies

```yaml
roles:
  - { id: OBSERVER,    description: "Watches and takes notes; is not assessed" }
  - { id: FACILITATOR, description: "Moderates a group's discussion" }
competences:
  - { id: D07,         name: "AI-Augmented Decision Making" }
  - { id: D07.justify, name: "Justify an instructional decision", parent: D07 }
goals:
  - { id: G-justify, competence: D07.justify, targetLevel: 0.7, bloomLevel: EVALUATE }
strategies:
  - { id: worked-examples, name: "Worked examples",
      description: "Learners study solved problems before solving their own" }
```

### 3.2 Artifact types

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
  - id: Checklist                           # no attributes the process needs to read
```

Every artifact also has `authors`, `activity`, `createdAt` and `previous` (§5.5).

### 3.3 State

```yaml
state:
  learner:                                  # one copy per learner (mastery is built in)
    - { name: isMentor,          type: Bool,           provided: true }   # known before the course
    - { name: preferredModality, type: EModality,      default: ONLINE_ASYNC }
    - { name: attempts,          type: Int,            default: 0 }
    - { name: lastScore,         type: Real | null }                       # default null
    - { name: toolCard,          type: ToolCard | null }
  group:                                    # one copy per group (members is built in)
    - { name: choice,            type: String | null }
    - { name: score,             type: Real,           default: 0 }
    - { name: challenger,        type: Group | null }  # a relation to another group
  course:                                   # one shared copy
    - { name: remainingTime,     type: Duration,       provided: true }
    - { name: groups,            type: Set<Group>,     default: [] }
    - { name: board,             type: Set<ToolCard>,  default: [] }
```

- An attribute has a `default`, or an optional type (default `null`), or is `provided`.
- `provided: true`: the runtime gives the value (enrolment data, the LMS) before the process runs; no effect or agent may write it. If the runtime has no value, the default is used.

### 3.4 Agents, services and resources

```yaml
agents:
  - id: sql-tutor
    services: [sql-sandbox]                 # services the agent may call
    reads: [learner.mastery]                # state it may read
  - id: grader
    writes: [learner.mastery, learner.lastScore]   # state it may write (implies read)
services:
  - id: lms-export
    inputs:  [ { name: score, type: Real } ]
    outputs: [ { name: receipt, type: String } ]
resources:
  - { id: select-slides, type: SLIDES, uri: "https://example.org/select.pdf", goals: [G-select],
      duration: 20min }
  - { id: web-sandbox, type: TOOL, uri: "https://example.org/sandbox" }
  - { id: lab-2, type: LAB, capacity: 20 }
```

Educational resource types: `DOCUMENT`, `SLIDES`, `VIDEO`, `DATASET`, `INTERACTIVE`, `LINK`, `TOOL`. Physical resource types: `ROOM`, `LAB`, `DEVICE`, `OTHER`; a physical resource has a `capacity` and no `uri`.

---

## 4. Processes

```yaml
processes:
  - process: teaching-segment
    name: "One trainee's teaching segment"
    roles:                                  # how many people each role needs
      TRAINER:  1
      LEARNER:  2..*
      OBSERVER: 0..1
    goals: [G-justify]                      # goals the process works towards
    strategies: [ai-assisted-microteaching] # strategies it implements
    inputs:                                 # passed by the calling activity, read as process.<name>
      - { name: trainee, type: Human }
      - { name: plan,    type: SegmentPlan | null }
    outputs:                                # written as process.<name>, returned as $output.<name>
      - { name: decision, type: String | null }
    sequence:
      - ...
```

- **Roles.** `n` means exactly *n*; `n..m` between *n* and *m*; `n..*` at least *n*. A role not listed may have any number of people. `people(R)` gives the people of the current process in role `R`.
- **Inputs** are read-only inside the process. An input that is neither optional nor has a default must be given by every activity that calls the process, in `with` (§5.6).
- **Outputs** are written by effects inside the process (`process.decision = $output.decision`); when the process ends they become the calling activity's `$output`. Every output is optional or has a default.
- A model always lists its processes under `processes`, even when there is one.

---

## 5. Activities

An activity starts with `activity: <id>`. Its keys, grouped:

| Group | Keys | § |
| --- | --- | --- |
| what | `type`, `name`, `description`, `goals`, `modality` | 5.1 |
| how its content is defined | `calls`, `adaptive`, `invokes`, `with` | 5.6, 5.7 |
| who | `performers`, `agents` | 5.2 |
| repetition (shorthand) | `forEach`, `concurrency`, `orderBy`, `completion` | 9.1 |
| when and how long | `requires`, `duration`, `timeout` | 5.3, 5.8 |
| material | `resources`, `uses` | 5.5 |
| results | `outputs`, `effects` | 5.4 |
| handlers | `onUnmet`, `onTimeout`, `onError` | 8 |

### 5.1 What is done

`type` is one of `LECTURE`, `STUDY`, `EXERCISE`, `ASSESSMENT`, `DISCUSSION`, `FEEDBACK`, `APPROVAL`, `GROUP_FORMATION`. It is required unless the activity `calls` a process or is `adaptive` (whose content may mix several types). `modality` is `IN_PERSON`, `ONLINE_SYNC` or `ONLINE_ASYNC`. `goals` lists the goals the activity works towards.

### 5.2 Who takes part

**Performers** map each role to the people who play it, as an expression of type `Set<Human>`:

```yaml
performers: [TRAINER, LEARNER]                       # everyone in these roles (§9.2)
performers: { LEARNER: learner }                     # the learner of this run
performers: { LEARNER: "filter(l in people(LEARNER) where l.mastery[@sql.select] < 0.5)" }   # quoted: [ ] inside { }
performers:
  FACILITATOR: filter(m in group.members where m.teamLeader)
  LEARNER:     filter(m in group.members where not m.teamLeader)
  OBSERVER:    people(TRAINER)
```

A person plays at most one role in an activity instance. The same person may take part in activities that run at the same time (in two branches of a `parallel` block); whether that is sensible is the model's decision.

**Agents** lists the agent profiles the activity needs. With performers, the agents assist them (an AI tutor during an exercise); without performers, the agents do the activity (grading, forming groups).

```yaml
- activity: grading
  type: ASSESSMENT
  forEach: people(LEARNER)
  agents: [grader]                                   # no performers: the grader does it
```

**For each learner or group.** `forEach` on an activity runs it once per element, with `learner` (or `group`) bound to the element **whatever role it plays**, even none. This is how a learner can act as a trainer and still be the one whose state changes:

```yaml
- activity: teach-segment
  calls: teaching-segment
  forEach: people(LEARNER)
  concurrency: SEQUENTIAL                            # one trainee at a time
  performers:
    TRAINER: learner                                 # the trainee teaches ...
    LEARNER: filter(p in people(LEARNER) where p != learner)   # ... the peers act as pupils
  with: { trainee: learner }
  effects:
    - learner.lastDecision = $output.decision        # learner = the trainee
```

`forEach` on an activity is a shorthand for a `forEach` block containing the activity (§9.1); everything about runs in §7.4 applies.

### 5.3 Time

```yaml
duration: 20min                     # expected time of an instance (planning)
timeout: 25min                      # the limit: the instance stops and completes with what was handed in
```

Reaching `timeout` stops the instance: it completes with the outputs handed in so far, its effects apply (except those that read a missing output), and the flow goes on. Add `onTimeout` only to do something more, or to resume elsewhere (§8). For `calls` and `adaptive`, `duration` and `timeout` cover the whole called process.

### 5.4 Outputs and effects

`outputs` are the named results that performers or agents hand in; `effects` say how they change the state. An effect is one line, `<state path> = <expression>` to set, or `<state path> += <expression>` to add one element, or a set of elements, to a set:

```yaml
outputs:
  - { name: score, type: Real }
  - { name: card,  type: ToolCard }
effects:
  - learner.lastScore = $output.score
  - learner.toolCard = $output.card
  - course.board += $output.card                     # add the card to the shared board
```

- Effects apply when the instance completes, together: every right-hand side is evaluated on the state before, then the targets are written in order.
- **Where effects may write.** `learner.*` only in per-learner nodes, `group.*` only in per-group nodes, `process.*` only to outputs of the enclosing process, `course.*` anywhere.
- **Concurrent writes.** Adding (`+=`) from concurrent runs never conflicts. Setting (`=`) the same `course.*` path from concurrent runs does (the validator warns); writing a `process.*` output from concurrent runs must use `+=`.
- An output may be optional (`type: Feedback | null`): performers may complete without handing it in. A `Set<T>` output not handed in is empty.
- `ensure` states what an output must satisfy, checked when the instance completes; if it fails, the instance ends through `onError`:

```yaml
outputs:
  - name: teams
    type: Set<Group>
    ensure: all(t in $output.teams where size(t.members) == 4 and t.challenger != null)
onError:
  jumpTo: form-teams                                 # form the teams again
  maxAttempts: 3
```

### 5.5 Artifacts, groups and material

**Producing artifacts.** An output whose type is an artifact type creates an artifact when the instance completes; an output of type `Set<T>` creates one per element. Its `authors` are the instance's performers, unless the output names them; attributes the model knows are set with `given`, and the performers fill in the rest:

```yaml
outputs:
  - { name: record, type: DefenceRecord, authors: group.members }   # not the observer
  - { name: point,  type: DecisionPoint, authors: people(TRAINER),
      given: { trainee: learner, session: course.session } }
```

**Revisions.** Artifacts never change. A revision is a new artifact whose `previous` names the one it revises; the state points to the latest:

```yaml
outputs:
  - { name: revised, type: Material, given: { previous: learner.material } }
effects:
  - learner.material = $output.revised
```

`learner.material.previous.previous` is two revisions back.

**Using artifacts.** `uses` gives the artifacts the performers work on (an artifact, or a set): the engine shows them to the performers and agents. It changes no state.

```yaml
uses: learner.decisionLog
uses: [learner.decisionLog, learner.feedbackNotes]          # a set literal (§9.5)
uses: collect(g.protocol for g in course.groups)
uses: filter(c in course.board where c.approved and not (learner in c.authors))
```

**Groups.** An output of type `Group` or `Set<Group>` creates groups, usually in a `GROUP_FORMATION` activity; whoever forms them may give values to their attributes. Store them in state and run activities per group:

```yaml
- activity: form-teams
  type: GROUP_FORMATION
  performers: [TRAINER]
  outputs: [ { name: teams, type: Set<Group> } ]       # each team formed with its challenger
  effects:
    - course.groups = $output.teams

- activity: defend-choice
  type: DISCUSSION
  forEach: course.groups                               # one instance per team
  performers:
    TRAINER:  group.members                            # the defending team
    LEARNER:  group.challenger.members                 # the team that challenges it
    OBSERVER: people(TRAINER)
```

**Resources.** `resources` lists the declared resources an activity uses. A physical resource is reserved, one unit per instance, while the instance runs.

### 5.6 Calling a process or a service

`calls: <process>` details the activity in another process. `with` gives the values of the process's inputs, evaluated in the calling instance (with its `learner` or `group`); the process's outputs come back as `$output`:

```yaml
- activity: teach-segment                            # in the calling process
  calls: teaching-segment
  forEach: people(LEARNER)
  performers: [TRAINER, LEARNER]
  with: { trainee: learner, plan: learner.segmentPlan }
  effects:
    - learner.lastDecision = $output.decision

- activity: open-segment                             # inside teaching-segment
  type: LECTURE
  performers: [TRAINER, LEARNER]
  uses: process.plan
```

The people of the called process are the calling instance's performers, role by role; they must meet the process's `roles`. `invokes: <service>` makes the engine call a service, with `with` for its inputs and its outputs as `$output`; such an activity has no performers:

```yaml
- activity: export-grades
  invokes: lms-export
  forEach: people(LEARNER)
  with: { score: learner.lastScore }
```

### 5.7 Adaptive activities

An adaptive activity is defined by its `goals` and the constraints on what may be generated; its content (a fragment) is generated at runtime in this language:

```yaml
- activity: practice
  goals: [G-select]                         # the fragment works towards these goals
  adaptive:
    constraints:
      maxActivities: 4
      maxDuration: 60min
      modalities: [ONLINE_ASYNC]
      types: [STUDY, EXERCISE, ASSESSMENT]  # allowed activity types
      requiredTypes: [EXERCISE]             # must appear at least once
      lastType: ASSESSMENT
      agents: [sql-tutor]
      resources: [web-sandbox]
      strategies: [worked-examples]
    generator: sql-tutor                    # the agent that generates fragments
    until: reached(@G-select)               # the default: every goal of the activity reached
    maxIterations: 2                        # how many fragments may be generated in turn
    fallback: standard-practice             # a hand-written process if generation fails
  performers: { LEARNER: learner }
  outputs: [ { name: solution, type: SqlSolution } ]
```

Every key of `adaptive` is optional; an empty constraint list means no restriction. Every fragment, and the fallback, must return the activity's outputs. A fragment's people are the activity instance's performers.

### 5.8 Prerequisites

`requires` lists conditions that must hold for an instance to start, each optionally linked to the goal that satisfies it. An activity with `requires` always has `onUnmet` (§8):

```yaml
requires:
  - if: learner.mastery[@D04.choices] >= 0.4
    goal: G-identify
  - learner.consentGiven                      # a condition with no goal (§9.6)
onUnmet:
  do: { activity: recap-choices, type: STUDY, performers: { LEARNER: learner } }
  jumpTo: write-own-prompt                    # try again after the recap
  maxAttempts: 2
  exhausted: PROCEED                          # after two recaps, the learner goes ahead anyway
```

---

## 6. Update steps and waits

An **update step** changes state with no people and no agents; it completes as soon as it runs:

```yaml
- update: next-session
  effects:
    - course.session = course.session + 1

- update: share-team-score                    # give each team member the team's result
  forEach: filter(l in people(LEARNER) where size(l.groups) > 0)
  effects:
    - learner.mastery[@D09.criteria] = max(learner.mastery[@D09.criteria], avg(g.score for g in learner.groups))
```

A **wait** pauses the flow for a duration (`after`) or until a time (`at`):

```yaml
- wait: one-week-later
  after: 7d
- wait: until-exam
  at: course.examDate
```

---

## 7. Blocks

Blocks nest: every sequence inside a block may contain any node, blocks included. There are no flows to draw: where a block ends, the flow continues.

### 7.1 `if`

```yaml
- if: avg(l.lastScore for l in people(LEARNER)) >= 0.8
  then:
    - activity: advanced
      type: EXERCISE
      performers: [LEARNER]
  else:
    - activity: recap
      type: LECTURE
      performers: [TRAINER, LEARNER]
```

- The condition is evaluated once, when the block is reached. `else` is optional; without it, nothing runs when the condition is false, and the flow goes on.
- More than two ways: put an `if` in the `else`. The first condition that holds wins.

```yaml
- if: learner.lastScore >= 0.8
  then: [ { activity: extension, type: EXERCISE, performers: { LEARNER: learner } } ]
  else:
    - if: learner.lastScore >= 0.5
      then: [ { activity: practice-more, type: EXERCISE, performers: { LEARNER: learner } } ]
      else: [ { activity: tutoring, type: FEEDBACK, performers: { TRAINER: people(TRAINER), LEARNER: learner } } ]
```

- Outside a `forEach` block an `if` has no `learner` or `group`: it is decided once for everyone, on `course` and `process`. To decide per learner or group, put it in a `forEach` block (§7.4).

### 7.2 `parallel`

Different things at the same time, usually by different people. Each branch has a label; the block ends when every branch has ended.

```yaml
- parallel:
    learners write their cases:
      - activity: draft-cases
        type: EXERCISE
        forEach: people(LEARNER)
        performers: { LEARNER: learner }
      - activity: refine-cases
        type: EXERCISE
        forEach: people(LEARNER)
        performers: { LEARNER: learner }
    trainer prepares the rubric:
      - activity: prepare-rubric
        type: STUDY
        performers: [TRAINER]
```

To run every branch whose condition holds, put an `if` in each branch.

### 7.3 `choice`

A person picks one branch while the process runs. The labels are the options shown to them, in the order written; `by` says who may choose (the first choice counts).

```yaml
- forEach: people(LEARNER)                  # each learner chooses their own path
  sequence:
    - choice:
        Study a worked example first:
          - activity: worked-example
            type: STUDY
            performers: { LEARNER: learner }
        Go straight to the exercise: []     # choosing it runs nothing
      by: learner
      timeout: 5min                         # if nobody has chosen by then ...
      default: Go straight to the exercise  # ... this option is taken
    - activity: exercise
      type: EXERCISE
      performers: { LEARNER: learner }
```

- Without `timeout`, the block waits until someone chooses. `timeout` and `default` go together.
- A choice changes no state; it is logged with who made it. Nodes that depend on it go in its branch.
- If choosing is work (weighing evidence, writing why) or an agent chooses, use an activity with an output and an `if` on it (§10).

### 7.4 `forEach`

The same steps for each person or group: the sequence runs once per element (a **run**), with `learner` or `group` bound to it in every node, conditions included.

```yaml
- forEach: people(LEARNER)                  # one run per lecturer
  sequence:
    - if: learner.toolCard == null          # only who has no card yet ...
      then:
        - activity: write-tool-card         # ... writes it first
          type: EXERCISE
          performers: { LEARNER: learner }
          outputs: [ { name: card, type: ToolCard } ]
          effects:
            - learner.toolCard = $output.card
            - course.board += $output.card
    - activity: gallery-walk                # then everyone walks, without waiting for the others
      type: DISCUSSION
      performers: { LEARNER: learner }
      uses: filter(c in course.board where not (learner in c.authors))
```

| Key | Meaning | Default |
| --- | --- | --- |
| `forEach` | the people (`Set<Human>`) or groups (`Set<Group>`), evaluated once when the block is reached | required |
| `concurrency` | `PARALLEL`: runs go together; `SEQUENTIAL`: one at a time, each starting when the previous one ends | `PARALLEL` |
| `orderBy` | with `SEQUENTIAL`, the order of the runs: an expression per element, ascending | by element id |
| `completion` | when the block may end before every run has: `{ atLeast: n }`, `{ fraction: x }` or `{ timeout: d }` | every run |

```yaml
- activity: present-prompt                  # forEach on an activity (§9.1)
  type: DISCUSSION
  forEach: people(LEARNER)
  concurrency: SEQUENTIAL
  orderBy: learner.lastScore                # weakest first, so they get the most feedback time
  performers: { LEARNER: learner, TRAINER: people(TRAINER) }
```

- **Completion.** A run counts as completed when it reaches the end of its sequence, however its activities ended. When `atLeast` or `fraction` is reached, the runs still going are cancelled. When the completion `timeout` is reached, the activities still running stop as on their own timeout and keep what was handed in. In both cases runs still waiting for their turn are skipped.
- **Nesting.** Inside a block over people there is no other `forEach` over people; inside one over groups, none over groups. A block over groups may contain one over `group.members`; then both `learner` and `group` are bound.
- `learner` and `group` do not cross into a process called from inside the block: pass what it needs in `with`.

### 7.5 `repeat`

Doing something again until it succeeds, without anything failing. The sequence runs once (an **iteration**); then `until` is checked; the block ends when it holds or after `maxIterations` iterations, which is not a failure.

```yaml
- forEach: course.groups                    # each team, in turn
  concurrency: SEQUENTIAL
  sequence:
    - repeat:
        - activity: defend-choice
          type: DISCUSSION
          performers: { LEARNER: group.members }
          outputs: [ { name: kept, type: Bool } ]
          effects:
            - group.choiceKept = $output.kept
        - if: not group.choiceKept
          then: [ { activity: revise-matrix, type: EXERCISE, performers: { LEARNER: group.members } } ]
      until: group.choiceKept
      maxIterations: 2
```

If what follows depends on success, follow the block with an `if` on the same condition.

### 7.6 Block ids

A block takes an `id` only when a handler jumps to it (§8):

```yaml
- id: choose-path
  choice:
    ...
```

A jump to a `choice` block offers the choice again; a jump to an `if` decides again; a jump to a `parallel`, `forEach` or `repeat` block starts it again.

---

## 8. Handlers

An activity has up to three handlers, one per situation:

| Handler | When | Without it |
| --- | --- | --- |
| `onUnmet` | a prerequisite in `requires` is false when an instance starts; `$unmet` holds the unmet prerequisites | not allowed: `requires` needs `onUnmet` |
| `onTimeout` | an instance reaches `timeout` (it has already stopped and completed with what was handed in) | the flow goes on after the activity |
| `onError` | a service call fails, an expression cannot be evaluated, or an output fails its `ensure` | the activity fails, and so does its process |

Each handler may have:

| Key | Meaning | Default |
| --- | --- | --- |
| `do` | an activity to run first, e.g. a remediation; it runs for the same `learner` or `group` and is written without `forEach` | nothing |
| `jumpTo` | the node where the flow resumes: the activity itself (try again), an earlier node or a later one | after the activity, as if it had completed |
| `maxAttempts` | how often the handler may run for the activity, per run (per learner or group in a `forEach`) | 1 |
| `exhausted` | what happens when the handler would run once more: `FAIL` (the activity and its process fail), `SKIP` (the instance ends and the flow goes on after the activity), `PROCEED` (only `onUnmet`: the instance starts anyway) | `FAIL` |

```yaml
onUnmet:
  do: { activity: catch-up, goals: goals($unmet), adaptive: { generator: sql-tutor },
        performers: { LEARNER: learner } }
  jumpTo: practice
  maxAttempts: 2
  exhausted: SKIP
```

**Jump rules.** `jumpTo` names an activity, update step, wait or block with an `id` in the same process. A jump:

- may leave a `parallel` block (all its branches are cancelled) or restart it by naming it, but never enters one of its branches from outside;
- may enter the branch of an `if` or `choice` block (the rest of the branch runs; nothing is decided again);
- stays within its run inside a `forEach` block: for an activity with `forEach`, `jumpTo` is the activity itself or left out;
- never enters a `repeat` block from outside; from inside, it stays in the iteration, leaves the block, or names the block to start it from the first iteration.

**What a handled instance keeps.** A timed-out instance keeps what was handed in (§5.3). An instance that ends through `onUnmet` or `onError` keeps nothing: no outputs, no effects, no artifacts. The `do` activity is an activity like any other and applies its own effects. Details in [runtime §3.6](lpmn-runtime.md#36-handlers-and-jumps).

`$attempt` is 1 when the activity first starts in a run and grows by one each time a handler brings the flow back to it.

---

## 9. Shorthands

Each shorthand has exactly one expansion into the metamodel. A formatter can always show a model fully expanded; both forms mean the same model.

| # | Shorthand | Stands for |
| --- | --- | --- |
| 9.1 | `forEach` (with `concurrency`, `orderBy`, `completion`) on an activity or update step | a `ForEachBlock` with those keys, whose sequence is the node alone without them |
| 9.2 | `performers: [R1, R2]` | `performers: { R1: people(R1), R2: people(R2) }` |
| 9.3 | role cardinality `n`, `n..m`, `n..*` | `{ min: n, max: n }`, `{ min: n, max: m }`, `{ min: n }` |
| 9.4 | type `T \| null` | `type: T, optional: true` |
| 9.5 | a YAML list in an expression slot: `[a, b]` | the set literal `[a, b]`; in `goals`, a list of goal ids `[G1, G2]` is `[@G1, @G2]` |
| 9.6 | a prerequisite written as a condition | `{ if: <condition> }` (no goal) |
| 9.7 | effect line `p = e` / `p += e` | `Effect { target: p, operator: SET / ADD, value: e }` |
| 9.8 | `if` without `else` | `else: []` |
| 9.9 | an optional attribute without `default` | `default: null` |

**9.1 in detail.**

```text
# written                                    # stands for
- activity: annotate                         - forEach: course.groups
  type: EXERCISE                               concurrency: SEQUENTIAL
  forEach: course.groups                       sequence:
  concurrency: SEQUENTIAL                        - activity: annotate
  performers: { LEARNER: group.members }           type: EXERCISE
  timeout: 25min                                   performers: { LEARNER: group.members }
                                                   timeout: 25min
```

Use the short form when the repeated part is a single activity or update step, and the block when it is several nodes. The activity's handlers act within the run, so its `jumpTo` is itself or left out. A block id cannot be given in the short form: a jump to the activity restarts that run's instance, not every run.

---

## 10. Modeling guide

### 10.1 Which construct

| You want to model | Use | Not |
| --- | --- | --- |
| everyone together (a lecture, a plenary) | one activity, `performers: [TRAINER, LEARNER]` | |
| each learner (or team) doing the same step on their own | `forEach` on the activity | one activity with everyone as performers, when results are per learner |
| each learner going through several steps, at their own pace | a `forEach` block | `forEach` on each activity (everyone would wait for the slowest at every step) |
| a step only some learners do | `forEach: filter(...)` on the activity, or an `if` inside a `forEach` block | a prerequisite whose handler skips the others |
| taking turns (one trainer, one trainee at a time) | `concurrency: SEQUENTIAL`, with `orderBy` if the order matters | a resource with `capacity: 1` |
| a branch decided by the state | `if` | a prerequisite used as a switch |
| a branch a person picks, as a click | `choice` | an activity with an output and an `if` |
| a decision that is work (weighing evidence, writing why) or made by an agent | an activity with an output, then an `if` on it | `choice` |
| different people doing different things at the same time | `parallel` | |
| handing work from one person to another | an artifact output stored in state, then `uses` | |
| teams | a `GROUP_FORMATION` activity storing `Set<Group>` in `course.groups`, then `forEach: course.groups` | |
| a team result for each member | the team activity writes `group.*`; an `update` per learner copies it | `learner.*` effects in a per-group activity (not allowed) |
| doing something again until it succeeds | `repeat` | a handler jump used as a loop |
| recovering when a learner is not ready | `requires` with `onUnmet`: `do` a remediation, `jumpTo` the activity itself | |
| a learner who should go ahead after a few remediations | `exhausted: PROCEED` | `exhausted: FAIL` (stops the whole course) |
| a rule an output must meet | `ensure`, with `onError` `jumpTo` the activity itself | a later check activity |
| a time limit on a step | `timeout` | |
| a time limit on several steps | move them into a process; `calls` it with a `timeout` | |
| a module detailed elsewhere | `calls` a process; pass `learner` and the data it needs in `with` | |
| personalised content generated at runtime | `adaptive` | |
| software learners use themselves (an AI assistant, a sandbox) | a `TOOL` resource | an agent profile |
| software the engine assigns, which reads or writes state (a grader, a tutor that groups learners) | an agent profile in `agents` | |
| a call to an external system (an LMS) | a service and an activity with `invokes` | |
| a high-stakes decision made by an agent | an `APPROVAL` activity for the `TRAINER` after it | |
| pauses between sessions | `wait` | |

### 10.2 Good practice

- **Keep the root process short.** One activity per session or module with `calls`; details in the called processes.
- **Declare the state you decide on, not everything.** An attribute belongs in `state` if a condition, a binding or a generator reads it. Content stays in artifacts.
- **Prefer `+=` to shared collections** (`course.board += $output.card`): concurrent runs never conflict.
- **Read `learner` as "the one this run is for".** In an activity where a learner teaches peers, `learner` is still the trainee whose state changes.
- **Name branches for what happens in them** (`trainer prepares the rubric`), and choice options for what the person sees.
- **Comment the intent, not the syntax.** A comment next to a `forEach`, `if` or handler saying why is worth more than one restating what.
- **Order the keys of an activity** as in §11: what, who, repetition, when, material, results, handlers.

---

## 11. Quick reference

```yaml
model: <id>                      name, description
roles:         [ { id: ROLE, name, description } ]
competences:   [ { id, name, parent } ]
goals:         [ { id, competence, targetLevel, bloomLevel } ]
strategies:    [ { id, name, description } ]
artifactTypes: [ { id: TypeName, attributes: [ <attribute> ] } ]
state:         { learner: [ <attribute> ], group: [ <attribute> ], course: [ <attribute> ] }
agents:        [ { id, services, reads, writes } ]
services:      [ { id, inputs: [ <attribute> ], outputs: [ <attribute> ] } ]
resources:     [ { id, type, uri, goals, difficulty, modality, duration } | { id, type, capacity } ]
processes:
  - process: <id>                name, description
    roles:      { ROLE: n | n..m | n..* }
    goals:      [ <goal id> ]
    strategies: [ <strategy id> ]
    inputs:     [ <attribute> ]
    outputs:    [ <attribute> ]
    sequence:   [ <node> ]

<attribute>: { name, type: <type> | <type> | null, default, provided, description }

<node>:
  - activity: <id>               name, description
    type: LECTURE | STUDY | EXERCISE | ASSESSMENT | DISCUSSION | FEEDBACK | APPROVAL | GROUP_FORMATION
    goals: [ <goal id> ] | <expression>
    modality: IN_PERSON | ONLINE_SYNC | ONLINE_ASYNC
    calls: <process id> | adaptive: { constraints, generator, until, maxIterations, fallback } | invokes: <service id>
    with: { <input>: <expression> }
    performers: [ ROLE ] | { ROLE: <people> }
    agents: [ <agent id> ]
    forEach: <people or groups>  concurrency, orderBy, completion     # shorthand, §9.1
    requires: [ <condition> | { if: <condition>, goal: <goal id> } ]
    duration: <duration>
    timeout: <duration>
    resources: [ <resource id> ]
    uses: <artifacts>
    outputs: [ { name, type, authors, given: { <attribute>: <expression> }, ensure } ]
    effects: [ <path> = <expression> | <path> += <expression> ]
    onUnmet | onTimeout | onError: { do: <activity>, jumpTo: <node id>, maxAttempts, exhausted: FAIL | SKIP | PROCEED }

  - update: <id>                 effects (and forEach, §9.1)
  - wait: <id>                   after: <duration> | at: <timestamp>
  - if: <condition>              then: [ <node> ], else: [ <node> ], id
  - parallel: { <label>: [ <node> ] }                                  id
  - choice:   { <label>: [ <node> ] }   by: <people>, timeout, default, id
  - forEach: <people or groups>  sequence: [ <node> ], concurrency: PARALLEL | SEQUENTIAL, orderBy,
                                 completion: { atLeast | fraction | timeout }, id
  - repeat: [ <node> ]           until: <condition>, maxIterations: n, id
```
