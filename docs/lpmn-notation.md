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

**Keys are metamodel attributes.** Every key is the name of an attribute in the [metamodel](lpmn-metamodel.md); optional attributes are left out. The exceptions are the *kind keys*, which say what a node is and hold its name or its main attribute (§1.1), the few keys of §1.2 that keep a short name where the metamodel needs a longer one, and the shorthands of §9.

**Names.** Every element has a name: its identity, used to refer to it, and its instance name in [Jjodel](lpmn-metamodel.md#21-jjodel-mapping). A name is an identifier (letters, digits and `_`, not starting with a digit) and is **unique in the whole model**: no two elements share a name, whatever their kind, so an activity output cannot have the name of a state attribute, and two activities cannot have an output with the same name. Free text goes in `title`.

| Element | Style | Examples |
| --- | --- | --- |
| roles | capitals | `TRAINER`, `LEARNER`, `OBSERVER` |
| artifact types | PascalCase | `ToolCard`, `DecisionLog` |
| attributes, inputs, outputs | camelCase | `lastScore`, `toolCard` |
| everything else (processes, nodes, goals, agents, resources, services) | camelCase; `_` after a code and between the levels of a hierarchy | `peerReview`, `G_justify`, `sql_select` |
| enumeration literals | capitals | `IN_PERSON`, `SEQUENTIAL` |

**References.** Where a key expects a reference to an element, write its name: `calls: teachingSegment`, `goals: [G1, G2]`, `jumpTo: practice`. Inside expressions, references to model elements are marked with `@`: `member.mastery[@sql_select]`.

**Expressions** ([expression language](lpmn-expressions.md)) are written as plain YAML scalars, without quotes, in block style:

```yaml
forEach: filter(l in people(LEARNER) where l.solution != null)
effects:
  - member.mastery[@sql_select] = max(member.mastery[@sql_select], $output.score)
```

Quote an expression only when YAML would read it otherwise:

- inside a flow collection (`{ ... }` or `[ ... ]`), when it contains `,`, `[`, `]`, `{` or `}`: `{ if: "member.mastery[@D04] >= 0.4", goal: G2 }`;
- when it starts with `"` or `@`.

A YAML list where an expression is expected is a set literal (§9): `uses: [member.decisionLog, member.feedbackNotes]`.

**Types** are written as in the [metamodel](lpmn-metamodel.md#11-types): `Bool`, `Int`, `Real`, `String`, `Duration`, `Timestamp`, an enumeration (`EModality`), `Human`, `Group`, an artifact type, `Set<T>`. An optional type is written `T | null`: `type: Real | null`.

**Durations**: a number and a unit, no space: `30s`, `45min`, `1.5h`, `7d`, `2w`.

**Text.** `title` and `description` are free text. Inside a flow mapping, quote it; for long text use a block scalar (`description: >-`) in block style.

### 1.1 Kind keys

A node is a YAML mapping whose kind key says what it is:

| Node | Kind key and its value | Other keys |
| --- | --- | --- |
| activity | `activity: <name>` | §5 |
| update step | `update: <name>` | `effects`, and §9's `forEach` |
| wait | `wait: <name>` | `after` or `at` |
| `if` block | `if: <condition>` | `then`, `else`, `name` |
| parallel block | `parallel:` a map from branch label to sequence | `name` |
| choice block | `choice:` a map from option label to sequence | `by`, `timeout`, `default`, `name` |
| `forEach` block | `forEach: <expression>` | `sequence`, `concurrency`, `orderBy`, `completion`, `name` |
| repeat block | `repeat:` a sequence | `until`, `maxIterations`, `name` |

A sequence is a YAML list of nodes. A node with `forEach` and `activity` (or `update`) is the shorthand of §9.1, not a block.

At model level, `model: <name>` starts the file and every process starts with `process: <name>`. Every node and model element may also have `title` and `description`.

### 1.2 Keys and names

A few keys are shorter than the metamodel attribute they write, because the attribute name is reserved in Jjodel (`type`, `with`, `default`, `parent`):

| Key | On | Writes |
| --- | --- | --- |
| `type` | an activity | `Activity.activityType` |
| `type` | an attribute or output | `NamedField.dataType` |
| `type` | a resource | `EducationalResource.resourceType`, `PhysicalResource.resourceType` |
| `default` | an attribute or output | `NamedField.defaultValue` |
| `default` | a choice block | `ChoiceBlock.defaultBranch` |
| `parent` | a competence | `Competence.parentCompetence` |
| `with` | an activity | `Activity.arguments` |

Maps in the notation are lists of objects in the metamodel: `roles: { ROLE: n..m }` on a process is a list of `RoleCardinality`, `performers: { ROLE: <people> }` a list of `RoleBinding`, and `with: { <input>: <value> }` and `given: { <attribute>: <value> }` lists of `AttributeValue`, each naming the attribute it gives a value to. `TRAINER` and `LEARNER` are never declared: every model has them.

---

## 2. A first example

An introductory SQL course: a lecture, personalised practice that produces a solution, automatic grading, a review in pairs, a recap lecture if the class scored low, and a final discussion of the solutions.

```yaml
model: sqlCourse
roles:
  - { name: OBSERVER, description: "Watches and takes notes; is not assessed" }
competences:
  - { name: sql_tables }
  - { name: sql_select }
goals:
  - { name: G_tables, competence: sql_tables, targetLevel: 0.5 }
  - { name: G_select, competence: sql_select, targetLevel: 0.7 }
strategies:
  - { name: workedExamples, title: "Worked examples" }
  - { name: peerLearning,   title: "Peer learning" }
artifactTypes:
  - name: SqlSolution
    attributes:
      - { name: exercise,    type: String }
      - { name: passesTests, type: Bool }
state:
  member:
    - { name: priorSql,  type: Bool, provided: true }     # known at enrolment, read-only
    - { name: lastScore, type: Real | null }
    - { name: solution,  type: SqlSolution | null }
  course:
    - { name: gallery,   type: Set<SqlSolution>, default: [] }
    - { name: groups,    type: Set<Group>,       default: [] }   # review pairs
agents:
  - name: sqlTutor
    capabilities: [ai-tutor, fragment-generator]
  - name: grader
    capabilities: [grader]
services:
  - name: sqlSandbox                                     # called by the tutor agent
    inputs:  [ { name: query,  type: String } ]
    outputs: [ { name: result, type: String } ]
resources:
  - { name: selectSlides, type: SLIDES, uri: "https://example.org/sql/select.pdf" }
  - { name: webSandbox,   type: TOOL,   uri: "https://example.org/sql/sandbox" }   # used by members

processes:
  - process: introSql
    roles: { TRAINER: 1, LEARNER: 2..*, OBSERVER: 0..2 }
    goals: [G_select]
    strategies: [workedExamples, peerLearning]
    sequence:                                           # the nodes run in the order written
      - activity: lecture
        type: LECTURE
        modality: IN_PERSON
        performers: [TRAINER, LEARNER, OBSERVER]        # everyone in these roles
        resources: [selectSlides]

      - activity: practice
        forEach: people(LEARNER)                        # one instance per learner
        completion: { fraction: 0.8 }
        goals: [G_select]
        adaptive:
          constraints: { maxActivities: 4, maxDuration: 60min, modalities: [ONLINE_ASYNC],
                         strategies: [workedExamples] }
          generator: sqlTutor
          maxIterations: 2                              # until: by default, every goal reached
        requires:
          - if: member.priorSql or member.mastery[@sql_tables] >= 0.5
            goal: G_tables
        performers: { LEARNER: member }
        agents: [sqlTutor]
        resources: [webSandbox]
        outputs: [ { name: submittedSolution, type: SqlSolution } ]   # every fragment must return it
        effects:
          - member.solution = $output.submittedSolution
          - course.gallery += $output.submittedSolution
        onUnmet:
          do: { activity: catchUp, goals: goals($unmet), adaptive: { generator: sqlTutor },
                performers: { LEARNER: member } }
          jumpTo: practice                              # back to practice: prerequisites checked again
          maxAttempts: 2

      - activity: grading
        type: ASSESSMENT
        forEach: filter(l in people(LEARNER) where l.solution != null)   # only who has a solution
        agents: [grader]                                # no performers: the agent does it
        uses: member.solution
        outputs: [ { name: score, type: Real } ]
        effects:
          - member.lastScore = $output.score
          - member.mastery[@sql_select] = max(member.mastery[@sql_select], $output.score)

      - activity: formPairs
        type: GROUP_FORMATION
        agents: [sqlTutor]
        outputs: [ { name: pairs, type: Set<Group> } ]
        effects:
          - course.groups = $output.pairs

      - activity: peerReview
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

      - activity: finalDiscussion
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
| `formPairs`, `peerReview` | groups formed by an agent, and an activity run once per group on the group's artifacts (§5.5, §7.4) |
| the `if` | a condition on the class's scores, with no `else` (§7.1) |

---

## 3. Model declarations

A model declares once everything its processes share. Every key is optional except `model` and `processes`.

| Key | Content | Metamodel |
| --- | --- | --- |
| `model` | the model's name; `title` and `description` may follow | `Model` |
| `roles` | roles in addition to `TRAINER` and `LEARNER` | `Role` |
| `competences`, `goals`, `strategies` | what can be learned, target levels, teaching approaches | `Competence`, `Goal`, `Strategy` |
| `artifactTypes` | the kinds of artifact that activities produce | `ArtifactType` |
| `state` | the variables kept per member, per group and for the course | `StateSchema` |
| `agents` | agent profiles | `AgentProfile` |
| `services` | external services | `Service` |
| `resources` | material, tools for people, rooms, labs | `Resource` |
| `processes` | a list of processes, each starting with `process: <name>` | `Process` |

### 3.1 Roles, competences, goals, strategies

```yaml
roles:
  - { name: OBSERVER,    description: "Watches and takes notes; is not assessed" }
  - { name: FACILITATOR, description: "Moderates a group's discussion" }
competences:
  - { name: D07,         title: "AI-Augmented Decision Making" }
  - { name: D07_justify, title: "Justify an instructional decision", parent: D07 }
goals:
  - { name: G_justify, competence: D07_justify, targetLevel: 0.7, bloomLevel: EVALUATE }
strategies:
  - { name: workedExamples, title: "Worked examples",
      description: "Learners study solved problems before solving their own" }
```

### 3.2 Artifact types

```yaml
artifactTypes:
  - name: ToolCard
    description: "One lecturer's experience with an AI tool"
    attributes:
      - { name: tool,     type: String }
      - { name: approved, type: Bool }      # allowed by the institutional guidance
  - name: DecisionLog
    attributes:
      - { name: decision, type: String }    # ACCEPT / ADAPT / REJECT
  - name: Checklist                           # no attributes the process needs to read
```

Every artifact also has `authors`, `activity`, `createdAt` and `previous` (§5.5).

### 3.3 State

```yaml
state:
  member:                                  # one copy per member (mastery is built in)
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
  - name: sqlTutor
    capabilities: [ai-tutor]               # what it can do: labels in kebab-case
  - name: grader
    capabilities: [grader]
services:
  - name: lmsExport
    inputs:  [ { name: score, type: Real } ]
    outputs: [ { name: receipt, type: String } ]
resources:
  - { name: selectSlides, type: SLIDES, uri: "https://example.org/select.pdf", duration: 20min }
  - { name: webSandbox, type: TOOL, uri: "https://example.org/sandbox" }
  - { name: lab_2, type: LAB, capacity: 20 }
```

Educational resource types: `DOCUMENT`, `SLIDES`, `VIDEO`, `DATASET`, `INTERACTIVE`, `LINK`, `TOOL`. Physical resource types: `ROOM`, `LAB`, `DEVICE`, `OTHER`; a physical resource has a `capacity` and no `uri`.

---

## 4. Processes

```yaml
processes:
  - process: teachingSegment
    title: "One trainee's teaching segment"
    roles:                                  # how many people each role needs
      TRAINER:  1
      LEARNER:  2..*
      OBSERVER: 0..1
    goals: [G_justify]                      # goals the process works towards
    strategies: [aiAssistedMicroteaching] # strategies it implements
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

An activity starts with `activity: <name>`. Its keys, grouped:

| Group | Keys | § |
| --- | --- | --- |
| what | `type`, `title`, `description`, `goals`, `modality` | 5.1 |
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
performers: { LEARNER: member }                     # the member of this run
performers: { LEARNER: "filter(l in people(LEARNER) where l.mastery[@sql_select] < 0.5)" }   # quoted: [ ] inside { }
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

**For each member or group.** `forEach` on an activity runs it once per element, with `member` (or `group`) bound to the element **whatever role it plays**, even none. This is how a member can act as a trainer and still be the one whose state changes:

```yaml
- activity: teachSegment
  calls: teachingSegment
  forEach: people(LEARNER)
  concurrency: SEQUENTIAL                            # one trainee at a time
  performers:
    TRAINER: member                                 # the trainee teaches ...
    LEARNER: filter(p in people(LEARNER) where p != member)   # ... the peers act as pupils
  with: { trainee: member }
  effects:
    - member.lastDecision = $output.decision        # member = the trainee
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
  - member.lastScore = $output.score
  - member.toolCard = $output.card
  - course.board += $output.card                     # add the card to the shared board
```

- Effects apply when the instance completes, together: every right-hand side is evaluated on the state before, then the targets are written in order.
- **Where effects may write.** `member.*` only in per-member nodes, `group.*` only in per-group nodes, `process.*` only to outputs of the enclosing process, `course.*` anywhere.
- **Concurrent writes.** Adding (`+=`) from concurrent runs never conflicts. Setting (`=`) the same `course.*` path from concurrent runs does (the validator warns); writing a `process.*` output from concurrent runs must use `+=`.
- An output may be optional (`type: Feedback | null`): performers may complete without handing it in. A `Set<T>` output not handed in is empty.
- `ensure` states what an output must satisfy, checked when the instance completes; if it fails, the instance ends through `onError`:

```yaml
outputs:
  - name: teams
    type: Set<Group>
    ensure: all(t in $output.teams where size(t.members) == 4 and t.challenger != null)
onError:
  jumpTo: formTeams                                 # form the teams again
  maxAttempts: 3
```

### 5.5 Artifacts, groups and material

**Producing artifacts.** An output whose type is an artifact type creates an artifact when the instance completes; an output of type `Set<T>` creates one per element. Its `authors` are the instance's performers, unless the output names them; attributes the model knows are set with `given`, and the performers fill in the rest:

```yaml
outputs:
  - { name: record, type: DefenceRecord, authors: group.members }   # not the observer
  - { name: point,  type: DecisionPoint, authors: people(TRAINER),
      given: { trainee: member, session: course.session } }
```

**Revisions.** Artifacts never change. A revision is a new artifact whose `previous` names the one it revises; the state points to the latest:

```yaml
outputs:
  - { name: revised, type: Material, previous: member.material }
effects:
  - member.material = $output.revised
```

`member.material.previous.previous` is two revisions back.

**Using artifacts.** `uses` gives the artifacts the performers work on (an artifact, or a set): the engine shows them to the performers and agents. It changes no state.

```yaml
uses: member.decisionLog
uses: [member.decisionLog, member.feedbackNotes]          # a set literal (§9.5)
uses: collect(g.protocol for g in course.groups)
uses: filter(c in course.board where c.approved and not (member in c.authors))
```

**Groups.** An output of type `Group` or `Set<Group>` creates groups, usually in a `GROUP_FORMATION` activity; whoever forms them may give values to their attributes. Store them in state and run activities per group:

```yaml
- activity: formTeams
  type: GROUP_FORMATION
  performers: [TRAINER]
  outputs: [ { name: teams, type: Set<Group> } ]       # each team formed with its challenger
  effects:
    - course.groups = $output.teams

- activity: defendChoice
  type: DISCUSSION
  forEach: course.groups                               # one instance per team
  performers:
    TRAINER:  group.members                            # the defending team
    LEARNER:  group.challenger.members                 # the team that challenges it
    OBSERVER: people(TRAINER)
```

**Resources.** `resources` lists the declared resources an activity uses. A physical resource is reserved, one unit per instance, while the instance runs.

### 5.6 Calling a process or a service

`calls: <process>` details the activity in another process. `with` gives the values of the process's inputs, evaluated in the calling instance (with its `member` or `group`); the process's outputs come back as `$output`:

```yaml
- activity: teachSegment                            # in the calling process
  calls: teachingSegment
  forEach: people(LEARNER)
  performers: [TRAINER, LEARNER]
  with: { trainee: member, plan: member.segmentPlan }
  effects:
    - member.lastDecision = $output.decision

- activity: openSegment                             # inside teachingSegment
  type: LECTURE
  performers: [TRAINER, LEARNER]
  uses: process.plan
```

The people of the called process are the calling instance's performers, role by role; they must meet the process's `roles`. `invokes: <service>` makes the engine call a service, with `with` for its inputs and its outputs as `$output`; such an activity has no performers:

```yaml
- activity: exportGrades
  invokes: lmsExport
  forEach: people(LEARNER)
  with: { score: member.lastScore }
```

### 5.7 Adaptive activities

An adaptive activity is defined by its `goals` and the constraints on what may be generated; its content (a fragment) is generated at runtime in this language:

```yaml
- activity: practice
  goals: [G_select]                         # the fragment works towards these goals
  adaptive:
    constraints:
      maxActivities: 4
      maxDuration: 60min
      modalities: [ONLINE_ASYNC]
      types: [STUDY, EXERCISE, ASSESSMENT]  # allowed activity types
      requiredTypes: [EXERCISE]             # must appear at least once
      lastType: ASSESSMENT
      agents: [sqlTutor]
      resources: [webSandbox]
      strategies: [workedExamples]
    generator: sqlTutor                    # the agent that generates fragments
    reads: ["member.mastery[@sql_select]", member.lastScore]   # the state passed to the generator; quoted: [ ] inside [ ]
    until: reached(@G_select)               # the default: every goal of the activity reached
    maxIterations: 2                        # how many fragments may be generated in turn
    fallback: standardPractice             # a hand-written process if generation fails
  performers: { LEARNER: member }          # no outputs: they are standardPractice's
```

Every key of `adaptive` is optional; an empty constraint list means no restriction. Without `reads`, the generator receives every variable visible to the activity (`member.*` and `group.*` of its run, `course.*`, `process.*`); list the paths to pass only what it needs, in particular when it is an external system. `reads`, if written, has at least one path. The outputs are the activity's or, with a `fallback`, the fallback process's (the activity then has none, as names are unique in the model); every fragment must return them. A fragment's people are the activity instance's performers.

### 5.8 Prerequisites

`requires` lists conditions that must hold for an instance to start, each optionally linked to the goal that satisfies it. An activity with `requires` always has `onUnmet` (§8):

```yaml
requires:
  - if: member.mastery[@D04_choices] >= 0.4
    goal: G_identify
  - member.consentGiven                      # a condition with no goal (§9.6)
onUnmet:
  do: { activity: recapChoices, type: STUDY, performers: { LEARNER: member } }
  jumpTo: writeOwnPrompt                    # try again after the recap
  maxAttempts: 2
  exhausted: PROCEED                          # after two recaps, the learner goes ahead anyway
```

---

## 6. Update steps and waits

An **update step** changes state with no people and no agents; it completes as soon as it runs:

```yaml
- update: nextSession
  effects:
    - course.session = course.session + 1

- update: shareTeamScore                    # give each team member the team's result
  forEach: filter(l in people(LEARNER) where size(l.groups) > 0)
  effects:
    - member.mastery[@D09_criteria] = max(member.mastery[@D09_criteria], avg(g.score for g in member.groups))
```

A **wait** pauses the flow for a duration (`after`) or until a time (`at`):

```yaml
- wait: oneWeekLater
  after: 7d
- wait: untilExam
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
- if: member.lastScore >= 0.8
  then: [ { activity: extension, type: EXERCISE, performers: { LEARNER: member } } ]
  else:
    - if: member.lastScore >= 0.5
      then: [ { activity: practiceMore, type: EXERCISE, performers: { LEARNER: member } } ]
      else: [ { activity: tutoring, type: FEEDBACK, performers: { TRAINER: people(TRAINER), LEARNER: member } } ]
```

- Outside a `forEach` block an `if` has no `member` or `group`: it is decided once for everyone, on `course` and `process`. To decide per member or group, put it in a `forEach` block (§7.4).

### 7.2 `parallel`

Different things at the same time, usually by different people. Each branch has a label; the block ends when every branch has ended.

```yaml
- parallel:
    learners write their cases:
      - activity: draftCases
        type: EXERCISE
        forEach: people(LEARNER)
        performers: { LEARNER: member }
      - activity: refineCases
        type: EXERCISE
        forEach: people(LEARNER)
        performers: { LEARNER: member }
    trainer prepares the rubric:
      - activity: prepareRubric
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
          - activity: workedExample
            type: STUDY
            performers: { LEARNER: member }
        Go straight to the exercise: []     # choosing it runs nothing
      by: member
      timeout: 5min                         # if nobody has chosen by then ...
      default: Go straight to the exercise  # ... this option is taken
    - activity: exercise
      type: EXERCISE
      performers: { LEARNER: member }
```

- Without `timeout`, the block waits until someone chooses. `timeout` and `default` go together.
- A choice changes no state; it is logged with who made it. Nodes that depend on it go in its branch.
- If choosing is work (weighing evidence, writing why) or an agent chooses, use an activity with an output and an `if` on it (§10).

### 7.4 `forEach`

The same steps for each person or group: the sequence runs once per element (a **run**), with `member` or `group` bound to it in every node, conditions included.

```yaml
- forEach: people(LEARNER)                  # one run per lecturer
  sequence:
    - if: member.toolCard == null          # only who has no card yet ...
      then:
        - activity: writeToolCard         # ... writes it first
          type: EXERCISE
          performers: { LEARNER: member }
          outputs: [ { name: card, type: ToolCard } ]
          effects:
            - member.toolCard = $output.card
            - course.board += $output.card
    - activity: galleryWalk                # then everyone walks, without waiting for the others
      type: DISCUSSION
      performers: { LEARNER: member }
      uses: filter(c in course.board where not (member in c.authors))
```

| Key | Meaning | Default |
| --- | --- | --- |
| `forEach` | the people (`Set<Human>`) or groups (`Set<Group>`), evaluated once when the block is reached | required |
| `concurrency` | `PARALLEL`: runs go together; `SEQUENTIAL`: one at a time, each starting when the previous one ends | `PARALLEL` |
| `orderBy` | with `SEQUENTIAL`, the order of the runs: an expression per element, ascending | by element name |
| `completion` | when the block may end before every run has: `{ atLeast: n }`, `{ fraction: x }` or `{ timeout: d }` | every run |

```yaml
- activity: presentPrompt                  # forEach on an activity (§9.1)
  type: DISCUSSION
  forEach: people(LEARNER)
  concurrency: SEQUENTIAL
  orderBy: member.lastScore                # weakest first, so they get the most feedback time
  performers: { LEARNER: member, TRAINER: people(TRAINER) }
```

- **Completion.** A run counts as completed when it reaches the end of its sequence, however its activities ended. When `atLeast` or `fraction` is reached, the runs still going are cancelled. When the completion `timeout` is reached, the activities still running stop as on their own timeout and keep what was handed in. In both cases runs still waiting for their turn are skipped.
- **Nesting.** Inside a block over people there is no other `forEach` over people; inside one over groups, none over groups. A block over groups may contain one over `group.members`; then both `member` and `group` are bound.
- `member` and `group` do not cross into a process called from inside the block: pass what it needs in `with`.

### 7.5 `repeat`

Doing something again until it succeeds, without anything failing. The sequence runs once (an **iteration**); then `until` is checked; the block ends when it holds or after `maxIterations` iterations, which is not a failure.

```yaml
- forEach: course.groups                    # each team, in turn
  concurrency: SEQUENTIAL
  sequence:
    - repeat:
        - activity: defendChoice
          type: DISCUSSION
          performers: { LEARNER: group.members }
          outputs: [ { name: kept, type: Bool } ]
          effects:
            - group.choiceKept = $output.kept
        - if: not group.choiceKept
          then: [ { activity: reviseMatrix, type: EXERCISE, performers: { LEARNER: group.members } } ]
      until: group.choiceKept
      maxIterations: 2
```

If what follows depends on success, follow the block with an `if` on the same condition.

### 7.6 Block names

A block is written with a `name` only when a handler jumps to it (§8); otherwise a tool gives it a generated name (in Jjodel, the instance name Jjodel picks):

```yaml
- name: choosePath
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
| `onError` | a service call fails, the agents doing the activity fail, an expression cannot be evaluated, or an output fails its `ensure` | the activity fails, and so does its process |

Each handler may have:

| Key | Meaning | Default |
| --- | --- | --- |
| `do` | an activity to run first, e.g. a remediation; it runs for the same `member` or `group` and is written without `forEach` | nothing |
| `jumpTo` | the node where the flow resumes: the activity itself (try again), an earlier node or a later one | after the activity, as if it had completed |
| `maxAttempts` | how often the handler may run for the activity, per run (per member or group in a `forEach`) | 1 |
| `exhausted` | what happens when the handler would run once more: `FAIL` (the activity and its process fail), `SKIP` (the instance ends and the flow goes on after the activity), `PROCEED` (only `onUnmet`: the instance starts anyway) | `FAIL` |

```yaml
onUnmet:
  do: { activity: catchUp, goals: goals($unmet), adaptive: { generator: sqlTutor },
        performers: { LEARNER: member } }
  jumpTo: practice
  maxAttempts: 2
  exhausted: SKIP
```

**Jump rules.** `jumpTo` names an activity, update step, wait or named block in the same process. A jump:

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
| 9.5 | a YAML list in an expression slot: `[a, b]` | the set literal `[a, b]`; in `goals`, a list of goal names `[G1, G2]` is `[@G1, @G2]` |
| 9.6 | a prerequisite written as a condition | `{ if: <condition> }` (no goal) |
| 9.7 | effect line `p = e` / `p += e` | `Effect { target: p, operator: SET / ADD, value: e }` |
| 9.8 | an optional attribute without `default` | `default: null` |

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

Use the short form when the repeated part is a single activity or update step, and the block when it is several nodes. The activity's handlers act within the run, so its `jumpTo` is itself or left out. A block name cannot be given in the short form: a jump to the activity restarts that run's instance, not every run.

---

## 10. Modeling guide

### 10.1 Which construct

| You want to model | Use | Not |
| --- | --- | --- |
| everyone together (a lecture, a plenary) | one activity, `performers: [TRAINER, LEARNER]` | |
| each member (or team) doing the same step on their own | `forEach` on the activity | one activity with everyone as performers, when results are per member |
| each member going through several steps, at their own pace | a `forEach` block | `forEach` on each activity (everyone would wait for the slowest at every step) |
| a step only some members do | `forEach: filter(...)` on the activity, or an `if` inside a `forEach` block | a prerequisite whose handler skips the others |
| taking turns (one trainer, one trainee at a time) | `concurrency: SEQUENTIAL`, with `orderBy` if the order matters | a resource with `capacity: 1` |
| a branch decided by the state | `if` | a prerequisite used as a switch |
| a branch a person picks, as a click | `choice` | an activity with an output and an `if` |
| a decision that is work (weighing evidence, writing why) or made by an agent | an activity with an output, then an `if` on it | `choice` |
| different people doing different things at the same time | `parallel` | |
| handing work from one person to another | an artifact output stored in state, then `uses` | |
| teams | a `GROUP_FORMATION` activity storing `Set<Group>` in `course.groups`, then `forEach: course.groups` | |
| a team result for each member | the team activity writes `group.*`; an `update` per member copies it | `member.*` effects in a per-group activity (not allowed) |
| doing something again until it succeeds | `repeat` | a handler jump used as a loop |
| recovering when a member is not ready | `requires` with `onUnmet`: `do` a remediation, `jumpTo` the activity itself | |
| a member who should go ahead after a few remediations | `exhausted: PROCEED` | `exhausted: FAIL` (stops the whole course) |
| a rule an output must meet | `ensure`, with `onError` `jumpTo` the activity itself | a later check activity |
| a time limit on a step | `timeout` | |
| a time limit on several steps | move them into a process; `calls` it with a `timeout` | |
| a module detailed elsewhere | `calls` a process; pass `member` and the data it needs in `with` | |
| personalised content generated at runtime | `adaptive` | |
| software members use themselves (an AI assistant, a sandbox) | a `TOOL` resource | an agent profile |
| software the engine assigns, which reads state or hands in outputs (a grader, a tutor that groups members) | an agent profile in `agents` | |
| a call to an external system (an LMS) | a service and an activity with `invokes` | |
| a high-stakes decision made by an agent | an `APPROVAL` activity for the `TRAINER` after it | |
| pauses between sessions | `wait` | |

### 10.2 Good practice

- **Keep the root process short.** One activity per session or module with `calls`; details in the called processes.
- **Declare the state you decide on, not everything.** An attribute belongs in `state` if a condition, a binding or a generator reads it. Content stays in artifacts.
- **Prefer `+=` to shared collections** (`course.board += $output.card`): concurrent runs never conflict.
- **Read `member` as "the one this run is for".** In an activity where a member teaches peers, `member` is still the trainee whose state changes.
- **Name branches for what happens in them** (`trainer prepares the rubric`), and choice options for what the person sees.
- **Comment the intent, not the syntax.** A comment next to a `forEach`, `if` or handler saying why is worth more than one restating what.
- **Order the keys of an activity** as in §11: what, who, repetition, when, material, results, handlers.

---

## 11. Quick reference

```yaml
model: <name>                    title, description
roles:         [ { name: ROLE, title, description } ]
competences:   [ { name, title, parent } ]
goals:         [ { name, competence, targetLevel, bloomLevel } ]
strategies:    [ { name, title, description } ]
artifactTypes: [ { name: TypeName, attributes: [ <attribute> ] } ]
state:         { member: [ <attribute> ], group: [ <attribute> ], course: [ <attribute> ] }
agents:        [ { name, capabilities } ]
services:      [ { name, inputs: [ <attribute> ], outputs: [ <attribute> ] } ]
resources:     [ { name, type, uri, modality, duration } | { name, type, capacity } ]
processes:
  - process: <name>              title, description
    roles:      { ROLE: n | n..m | n..* }
    goals:      [ <goal> ]
    strategies: [ <strategy> ]
    inputs:     [ <attribute> ]
    outputs:    [ <attribute> ]
    sequence:   [ <node> ]

<attribute>: { name, type: <type> | <type> | null, default, provided, description }

<node>:
  - activity: <name>             title, description
    type: LECTURE | STUDY | EXERCISE | ASSESSMENT | DISCUSSION | FEEDBACK | APPROVAL | GROUP_FORMATION
    goals: [ <goal> ] | <expression>
    modality: IN_PERSON | ONLINE_SYNC | ONLINE_ASYNC
    calls: <process> | adaptive: { constraints, generator, reads, until, maxIterations, fallback } | invokes: <service>
    with: { <input>: <expression> }
    performers: [ ROLE ] | { ROLE: <people> }
    agents: [ <agent> ]
    forEach: <people or groups>  concurrency, orderBy, completion     # shorthand, §9.1
    requires: [ <condition> | { if: <condition>, goal: <goal> } ]
    duration: <duration>
    timeout: <duration>
    resources: [ <resource> ]
    uses: <artifacts>
    outputs: [ { name, type, authors, given: { <attribute>: <expression> }, previous, ensure } ]
    effects: [ <path> = <expression> | <path> += <expression> ]
    onUnmet | onTimeout | onError: { do: <activity>, jumpTo: <node>, maxAttempts, exhausted: FAIL | SKIP | PROCEED }

  - update: <name>               effects (and forEach, §9.1)
  - wait: <name>                 after: <duration> | at: <timestamp>
  - if: <condition>              then: [ <node> ], else: [ <node> ], name
  - parallel: { <label>: [ <node> ] }                                  name
  - choice:   { <label>: [ <node> ] }   by: <people>, timeout, default, name
  - forEach: <people or groups>  sequence: [ <node> ], concurrency: PARALLEL | SEQUENTIAL, orderBy,
                                 completion: { atLeast | fraction | timeout }, name
  - repeat: [ <node> ]           until: <condition>, maxIterations: n, name
```
