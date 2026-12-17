# LPMN Metamodel (draft 5)

The abstract syntax of LPMN, the Learning Process Modeling Notation: the concepts of the language, the classes that represent them, and the rules a valid model satisfies.

**Status:** fifth working draft, Dec 2026. Part of the v5 specification:

| Document | Normative for |
| --- | --- |
| **LPMN Metamodel** (this document) | the concepts and the structure of a valid model |
| [LPMN YAML Notation](lpmn-notation.md) | how models are written: YAML keys, shorthands, modeling guide |
| [LPMN Expression Language](lpmn-expressions.md) | expressions and effect lines |
| [LPMN Runtime and Execution Semantics](lpmn-runtime.md) | how models execute: runtime model, behaviour of every construct, CPN mapping |

What changed from draft 4 is listed in the [README](README.md#changes-from-draft-4).

---

## Contents

1. [Overview](#1-overview)
2. [Conventions](#2-conventions)
3. [Core](#3-core)
4. [Model and processes](#4-model-and-processes)
5. [Flow](#5-flow)
6. [Knowledge and state](#6-knowledge-and-state)
7. [Participation](#7-participation)
8. [Artifacts](#8-artifacts)
9. [Resources and services](#9-resources-and-services)
10. [Adaptation](#10-adaptation)
11. [Types](#11-types)
12. [Validation rules](#12-validation-rules)

---

## 1. Overview

LPMN models learning processes (courses, workshops, exercises, assessments), in person, online or blended. Its semantics is given by Coloured Petri Nets (CPN), which are used for execution and simulation.

### 1.1 Requirements

| # | Requirement | Main concepts |
| --- | --- | --- |
| R1 | **Hierarchy**: an activity can be detailed in another process, which receives data from it and returns results to it | `Activity.calls`, `Process.inputs` and `outputs` (§4, §5.2) |
| R2 | **Real-time adaptation**: abstract activities defined by goals and constraints, realised at runtime. A failed prerequisite triggers a remediation path that may rejoin the main flow at a different point | `AdaptationSpec` (§10), `Prerequisite` and `Handler` (§5.5, §6.4) |
| R3 | **Roles and participants**: who does what. `TRAINER`, `LEARNER` and model-defined roles are interchangeable among people. Software agents are not roles: an activity declares which agents it needs | `Role`, `Activity.performers`, `ForEachBlock` (§5.4, §7), `AgentProfile` (§7) |
| R4 | **Tools, resources and artifacts**: material and tools used by activities, external services, and the artifacts that members produce | `Resource`, `Service` (§9), `ArtifactType` (§8) |

### 1.2 Principles

- **Every construct has a CPN translation.** Constructs that cannot be compiled ahead of time (adaptive activities) have a fixed CPN interface whose content is bound at runtime.
- **One contract for authors and generators.** Fragments generated at runtime are models of this same metamodel and go through the same validation as hand-written ones.
- **Structured control flow.** A process is a sequence of nodes; blocks nest inside it, and every block has one entry and one exit. There are no flows and no gateways. Only handlers jump.
- **Pure expressions.** Conditions and bindings never change state. State changes only through effects.
- **Small marking.** Only what decides *what can happen next* becomes a CPN token. History, details and the content of artifacts are records kept by the engine.
- **One way to say each thing.** One concept per class and one name per concept. Shorthands exist only in the notation, and each has exactly one expansion into this metamodel.
- **Jjodel-first.** The metamodel is implemented in [Jjodel](https://www.jjodel.io) as it is written here: every class, attribute and multiplicity has a direct JjScript translation, every name is a legal Jjodel name, and an element's name is its Jjodel instance name (§2.1). The Jjodel artefacts are in [jjodel/](../jjodel/).

### 1.3 Concepts at a glance

```text
Model ── declares ──► Role, Competence, Goal, Strategy, ArtifactType, StateSchema,
  │                   AgentProfile, Service, Resource
  └── processes ──► Process ── sequence ──► FlowNode*
                                              ├── Activity     a learning step done by people and/or agents,
                                              │                or detailed in a process (calls), generated
                                              │                at runtime (adaptive), or a service call (invokes)
                                              ├── UpdateStep   the engine changes state
                                              ├── Wait         wait for a duration or until a time
                                              └── Block        IfBlock, ParallelBlock, ChoiceBlock,
                                                               ForEachBlock, RepeatBlock (contain sequences)
```

### 1.4 Terminology

- **Role**: a responsibility in a given activity (`TRAINER`, `LEARNER` or a role the model declares). **Participant**: who someone is, a person or a software agent. A role is never an attribute of a participant.
- **Instance**: one execution of an activity.
- **Run**: one execution of the sequence of a `ForEachBlock`, for one element of its `forEach`.
- **Iteration**: one execution of the sequence of a `RepeatBlock`.
- **Per-member / per-group node**: a node inside a `ForEachBlock` whose `forEach` ranges over people / over groups. Inside it, `member` / `group` is the element of the run.
- **Block**: an `IfBlock`, `ParallelBlock`, `ChoiceBlock`, `ForEachBlock` or `RepeatBlock`. A **branch** is one of the labelled sequences of a `ParallelBlock` or `ChoiceBlock`.
- **Course state**: the state shared by everyone in one execution of the root process, read and written as `course.*`.
- **Artifact**: something produced during an activity (a draft, a tool card, a decision log), recorded with its producers and referenced from state.
- **Remediation**: the recovery path taken when prerequisites are unmet.
- **Fragment**: a process generated at runtime by an adaptive activity.
- **Jump**: a handler resuming the flow at a node other than the one after its activity.

---

## 2. Conventions

Class listings use a TypeScript-like syntax:

- `T` required (1..1), `T?` optional (0..1), `T[]` list (0..\*). A comment `≥ 1` or `≥ 2` raises the lower bound.
- `abstract class` cannot be instantiated; `extends` is inheritance.
- `Ref<T>` is a reference to an element of type `T`, not owned; the notation writes the element's name. Any other class-typed attribute is a containment.
- Primitive types: `Bool`, `Int`, `Real`, `String`, `Duration`, `Timestamp`, `URI`, `DataType` (a type of §11, e.g. `Real`, `Set<ToolCard>`), `Expression` (a text in the [expression language](lpmn-expressions.md)) and `StatePath` (a text naming a writable location, §6.5).
- Enumerations start with `E` and are listed with the class that first uses them.
- `= v` after an attribute gives its default.

**Names.** In the YAML notation each attribute is written under its own name (`Activity.jumpTo` is the key `jumpTo`). The few exceptions, and the shorthands, are listed in the [notation](lpmn-notation.md#12-keys-and-names).

### 2.1 Jjodel mapping

The classes of this document are a Jjodel metamodel as written; [jjodel/metamodel/lpmn-metamodel.jjscript](../jjodel/metamodel/lpmn-metamodel.jjscript) is its JjScript transcription and [jjodel/metamodel/lpmn-metamodel.jjel-rules](../jjodel/metamodel/lpmn-metamodel.jjel-rules) holds the rules of §12 that JjEL can check.

| Here | Jjodel |
| --- | --- |
| `class`, `abstract class`, `extends`, `enum` | `create class`, `create abstract class`, `extends`, `create enum` + `create literal` |
| attribute of a primitive or enumeration type `T`, `T?`, `T[]` | `create attribute … type …` with `[1..1]`, `[0..1]`, `[0..*]` |
| class-typed attribute `T`, `T?`, `T[]` | `create containment … type …` with the same multiplicities |
| `Ref<T>`, `Ref<T>?`, `Ref<T>[]` | `create reference … type …` with the same multiplicities |
| `Bool`, `Int`, `Real` | `boolean`, `int`, `double` |
| `String`, `Duration`, `Timestamp`, `URI`, `DataType`, `Expression`, `StatePath` | `String`, holding the text as written in the notation |
| `= v` | the feature's `default` |
| `Element.name` | the instance name |

The names follow from it:

- **An element's name is its Jjodel instance name.** It is an identifier, unique in the whole model (§12.1). Elements have no other id; references hold the element itself, and the notation and expressions write its name.
- **No feature uses a name Jjodel reserves**: a JjScript reserved word (`type`, `with`, `default`, …), or a built-in property of a Jjodel instance (`id`, `parent`, `instanceOf`; `name` only as `Element.name`). Hence `activityType`, `dataType`, `resourceType`, `defaultValue`, `defaultBranch`, `parentCompetence` and `Activity.arguments`.
- **No class or enumeration is named after a Jjodel primitive type** (`String`, `Date`, `Expression`, …): that is why `Expression` and `StatePath` are primitive types here, not classes.
- `if`, `then`, `else` and `do` are JjEL keywords but valid feature names: JjEL reads them after a dot (`self.if`).
- There are no maps: a value per key is a list of objects with a reference or a name and a value (`RoleCardinality`, `RoleBinding`, `AttributeValue`).
- `TRAINER` and `LEARNER` are `Role` elements of every model (§7), so that references to them have a target.

---

## 3. Core

```typescript
abstract class Element {
  name: String                            // the element's identity and Jjodel instance name: an identifier, unique in the model (§12.1)
  title: String?                          // human-readable label
  description: String?                    // free text for readers, reviewers and generators
}
```

**Names.** Every element is identified by its name alone: `teachingSegment`, `sql_select`, `PEER_REVIEWER`, `lastScore`. A name is unique in the whole model, whatever the kind of element, so a reference, an `@` in an expression and a Jjodel instance all use the same name.

**Expressions** are values of the primitive type `Expression`: texts in the expression language, pure, terminating and statically typed. Every attribute of type `Expression` states, in its comment, the type its value must have (§11); the validator checks it. The grammar, functions and null rules are in the [expression language](lpmn-expressions.md).

**State paths** are values of the primitive type `StatePath`, e.g. `member.lastScore`, `member.mastery[@sql_select]`, `course.board`. They name a location in the state that an effect writes, or that an adaptive activity passes to its generator: a root (`member`, `group`, `course`, `process`), one attribute, and for `mastery` an optional competence.

---

## 4. Model and processes

```typescript
class Model extends Element {             // root: one file; declares once what its processes share
  roles: Role[]                           // TRAINER, LEARNER and the declared roles
  competences: Competence[]
  goals: Goal[]
  strategies: Strategy[]
  artifactTypes: ArtifactType[]
  state: StateSchema
  agents: AgentProfile[]
  services: Service[]
  resources: Resource[]
  processes: Process[]                    // ≥ 1
}

class Process extends Element {
  roles: RoleCardinality[]                // how many people each role needs; a role not listed: 0..*
  goals: Ref<Goal>[]                      // goals the process works towards
  strategies: Ref<Strategy>[]             // strategies it implements to reach them
  inputs: Attribute[]                     // data received from the calling activity; read as process.<name>
  outputs: Attribute[]                    // results returned to the calling activity as $output.<name>
  sequence: Sequence                      // the body
}

class RoleCardinality {
  role: Ref<Role>                         // distinct within the process
  min: Int = 0
  max: Int?                               // none = unbounded
}
```

**Model.** Everything a model's processes share is declared once at model level. A model has one or more processes; which one is the root is chosen when the model is started.

**Process.** A process is a sequence of nodes with a signature:

- **People by role.** The people of a process are grouped by role. `roles` says how many each role needs. For the root process the people are given when it is started; for a process run by an activity (`calls`, `adaptive`) they are that activity instance's performers, role by role.
- **Goals and strategies** say what the process teaches and how. They do not change how it runs; they inform authors, reviewers and generators, and constrain generated fragments (§10).
- **Inputs** are named, typed data the process receives from the activity that calls it, read-only inside the process. A called process does not see the caller's `member` or `group`: what it needs is passed as an input.
- **Outputs** are named, typed results that effects inside the process write as `process.<name>`. When the process ends they become the calling activity's `$output.<name>`. An output never written keeps its default.
- **Single entry and exit.** A process starts with the first node of its sequence and ends after the last. There are no start or end events.

---

## 5. Flow

### 5.1 Sequences and nodes

```typescript
class Sequence {
  nodes: FlowNode[]                       // run one after the other, in order
}

abstract class FlowNode extends Element {}  // the notation names a block only if it is a jump target (notation §7.6)
```

A **sequence** runs its nodes in order. A node is an activity, an update step, a wait, or a block that contains further sequences, so blocks nest to any depth.

### 5.2 Activities

```typescript
class Activity extends FlowNode {
  activityType: EActivityType?            // what is done; optional with calls or adaptive

  // How the content is defined: at most one of the three. None = done by its performers and/or agents.
  calls: Ref<Process>?                    // R1: detailed in another process
  adaptive: AdaptationSpec?               // R2: generated at runtime (§10)
  invokes: Ref<Service>?                  // the engine calls a service (§9)
  arguments: AttributeValue[]             // with calls or invokes: one value per input of the process or service

  performers: RoleBinding[]               // per role, the people who play it
  agents: Ref<AgentProfile>[]             // the agents the activity needs
  modality: EModality?
  duration: Duration?                     // expected duration of an instance (planning)
  timeout: Duration?                      // the limit: reached, the instance stops (runtime §3.5)
  goals: Expression?                      // → Set<Goal>: goals the activity works towards; for adaptive, the fragment's
  requires: Prerequisite[]                // what must hold for an instance to start
  uses: Expression?                       // → an artifact type, or a set: the artifacts the performers work on
  resources: Ref<Resource>[]              // material, tools and places used
  outputs: Output[]                       // named results, read as $output.<name>
  effects: Effect[]                       // how the results change the state
  onUnmet: Handler?                       // a prerequisite is false when an instance starts
  onTimeout: Handler?                     // an instance reached its timeout
  onError: Handler?                       // a service, agent or expression error, or a failed ensure
}

class RoleBinding {
  role: Ref<Role>                         // distinct within the activity
  people: Expression                      // → Set<Human>
}

class AttributeValue {                    // a value for a named attribute
  attribute: Ref<Attribute>               // an input (Activity.arguments) or an artifact type attribute (Output.given)
  value: Expression                       // → the attribute's type
}

enum EActivityType { LECTURE, STUDY, EXERCISE, ASSESSMENT, DISCUSSION, FEEDBACK, APPROVAL, GROUP_FORMATION }
enum EModality     { IN_PERSON, ONLINE_SYNC, ONLINE_ASYNC }
```

An **activity** is a learning step. Whether it is a module of a course or a single exercise is the modeler's choice of detail: an activity can be refined into a process (`calls`) or generated (`adaptive`).

| Content | `$output` comes from | Example |
| --- | --- | --- |
| done by performers and/or agents | the activity's `outputs` | lecture, exercise, grading |
| `calls: <process>` | the called process's outputs | a workshop session detailed in its own process |
| `adaptive: { ... }` | the activity's `outputs`, or with `fallback` the fallback process's, returned by the fragment | personalised practice |
| `invokes: <service>` | the service's outputs | export grades to the LMS |

- **Type.** `activityType` says what kind of learning step it is. `ASSESSMENT` and `FEEDBACK` are where members are measured and their state updated; `APPROVAL` is a human check of a decision made by an agent; `GROUP_FORMATION` creates groups.
- **People and agents.** `performers` binds each role to people. `agents` lists the agent profiles whose agents the activity needs: with performers, the agents assist them; without, the agents do the activity.
- **Time.** `duration` is the expected time; `timeout` is a limit that stops the instance. For `calls` and `adaptive` both cover the whole called process or fragment.
- **Goals.** For a plain activity, `goals` documents what it works towards. For an adaptive activity, they are the goals the fragment must work towards and, by default, its stop condition.
- **Prerequisites, outputs, effects, handlers**: §6.4, §6.3, §6.5, §5.5.

### 5.3 Update steps and waits

```typescript
class UpdateStep extends FlowNode {       // the engine changes state; no people, no agents
  effects: Effect[]                       // ≥ 1
}

class Wait extends FlowNode {             // the flow waits, then continues
  after: Duration?                        // exactly one of after / at
  at: Expression?                         // → Timestamp
}
```

An **update step** computes or copies state, e.g. counting sessions, or giving each member of a team the team's result. It completes as soon as it starts. A **wait** pauses the flow: a week between two sessions, or until a date.

### 5.4 Blocks

```typescript
abstract class Block extends FlowNode {}

class IfBlock extends Block {
  if: Expression                          // → Bool, evaluated once when the block is reached
  then: Sequence                          // runs if the condition holds
  else: Sequence?                         // runs otherwise; may be empty
}

class ParallelBlock extends Block {
  branches: Branch[]                      // ≥ 2; all start together; the block ends when all have ended
}

class ChoiceBlock extends Block {
  branches: Branch[]                      // ≥ 2; the options, offered in order; exactly one runs
  by: Expression                          // → Set<Human>: who may choose; the first choice counts
  timeout: Duration?                      // with defaultBranch: how long to wait for a choice
  defaultBranch: String?                  // with timeout: the label of the branch taken if nobody chooses
}

class Branch {
  label: String                           // distinct within its block; in a choice, the option shown to people
  sequence: Sequence                      // may be empty in a ChoiceBlock
}

class ForEachBlock extends Block {
  forEach: Expression                     // → Set<Human> or Set<Group>: one run of the sequence per element
  concurrency: EConcurrency = PARALLEL
  orderBy: Expression?                    // only with SEQUENTIAL: ascending order of the runs; none = by name
  completion: CompletionCondition?        // none = every run
  sequence: Sequence                      // ≥ 1 node; member or group is the element of the run
}

enum EConcurrency { PARALLEL, SEQUENTIAL }

class CompletionCondition {               // exactly one attribute
  atLeast: Expression?                    // → Int: this many runs have completed
  fraction: Expression?                   // → Real in [0, 1]: this fraction of the runs has completed
  timeout: Duration?                      // this long since the block started
}

class RepeatBlock extends Block {
  sequence: Sequence                      // ≥ 1 node; one execution = one iteration
  until: Expression                       // → Bool, checked after each iteration; true = the block ends
  maxIterations: Int                      // ≥ 1; reached = the block ends (not a failure)
}
```

Five blocks, one per way of composing sequences:

| Block | Concept | Which sequences run |
| --- | --- | --- |
| `IfBlock` | a condition on the state, decided by the engine | `then` or `else` |
| `ParallelBlock` | different things done at the same time, typically by different people | every branch |
| `ChoiceBlock` | a choice made by a person while the process runs (deferred choice) | the one branch chosen |
| `ForEachBlock` | the same steps for each person or group | the sequence once per element (a run), together or in turn |
| `RepeatBlock` | doing something again until it succeeds, without anything failing | the sequence, until `until` holds, at most `maxIterations` times |

- **`IfBlock`.** A two-way decision. A many-way decision is an `IfBlock` in the `else` of another: the first condition that holds wins. A decision never blocks: an empty `else` runs nothing.
- **`ChoiceBlock`.** Only people choose, and a choice is only a choice: it has no output, no effect and no duration. When choosing is work (weighing evidence, writing a justification) or an agent chooses, the model uses an activity with an output and an `IfBlock` on it.
- **`ForEachBlock`.** The only way to repeat over people or groups. Inside it, `member` (over people) or `group` (over groups) is the element of the run, for every node, conditions included, whatever role the element plays in an activity. `concurrency` says whether runs go together or in turn; `completion` lets the block end before every run has.
- **`RepeatBlock`.** A loop that is always bounded; each iteration starts its sequence afresh.

### 5.5 Handlers

```typescript
class Handler {
  do: Activity?                           // what to do first (e.g. a remediation); none = nothing
  jumpTo: Ref<FlowNode>?                  // where the flow resumes; none = after the activity
  maxAttempts: Int = 1                    // how often the handler may run for the activity within one run
  exhausted: EExhausted = FAIL            // what happens when the handler would run once more
}

enum EExhausted { FAIL, SKIP, PROCEED }   // PROCEED: onUnmet only
```

A **handler** says what happens when an activity instance cannot go on normally: a prerequisite is unmet (`onUnmet`), it reaches its timeout (`onTimeout`), or an error occurs (`onError`). It acts on one instance. It may run an activity (`do`, e.g. a remediation) and then resume the flow at a node (`jumpTo`): the activity itself (a retry), an earlier node or a later one. Without `jumpTo`, the flow continues after the activity, as if it had completed.

`maxAttempts` bounds how often the handler runs for the activity within one run. Once it is used up, the handler is **exhausted**: the activity fails (`FAIL`), the instance is skipped and the flow goes on (`SKIP`), or, for `onUnmet`, the instance starts anyway (`PROCEED`).

The precise behaviour (what a handled instance keeps, which tokens a jump cancels) is in [runtime §3.6](lpmn-runtime.md#36-handlers-and-jumps).

---

## 6. Knowledge and state

### 6.1 Competences, goals and strategies

```typescript
class Competence extends Element {
  parentCompetence: Ref<Competence>?      // hierarchical taxonomy
}

class Goal extends Element {
  competence: Ref<Competence>
  targetLevel: Real                       // mastery threshold in [0, 1]
  bloomLevel: EBloomLevel?
}

enum EBloomLevel { REMEMBER, UNDERSTAND, APPLY, ANALYZE, EVALUATE, CREATE }

class Strategy extends Element {}         // a named teaching approach, explained in description
```

A **competence** is something that can be learned. Every member has a **mastery** level in [0, 1] per competence, built into the member state. A **goal** is a target mastery level for one competence; a goal is *reached* by a member whose mastery is at least the target. A **strategy** is a teaching approach (worked examples, peer learning, flipped classroom) that a process implements.

### 6.2 State schema and attributes

```typescript
class StateSchema {
  member: Attribute[]                    // one copy per member, in addition to the built-in mastery
  group: Attribute[]                      // one copy per group, in addition to the built-in members
  course: Attribute[]                     // one copy shared by everyone in the root process instance
}

abstract class NamedField extends Element { // a named, typed value
  dataType: DataType
  optional: Bool = false                  // may be null
  defaultValue: Expression?               // initial value; for optional attributes, null if none
}

class Attribute extends NamedField {      // state, artifact attribute, process or service input or output
  provided: Bool = false                  // state only: given by the runtime before the process runs, read-only
}
```

The **state** is declared explicitly, in three scopes, so that the validator catches typos and type errors, the CPN translation gets its token types, and generators and agents know what each attribute means.

- **Member state**: one copy per person, holding `mastery` plus the declared attributes. Read and written as `member.<name>` inside a per-member node, and as `h.<name>` on any person `h`.
- **Group state**: one copy per group, holding `members` plus the declared attributes. A group attribute of type `Group` or `Set<Group>` is a **relation between groups** (which team challenges which).
- **Course state**: one shared copy, read and written as `course.<name>`.

A **provided** attribute holds a fact known before the process runs and not the process's to change (a member's programme, whether they are a mentor, the time available for the course). The runtime gives its value; no effect and no agent may write it.

### 6.3 Outputs

```typescript
class Output extends NamedField {         // an activity output
  authors: Expression?                    // artifact outputs only: → Set<Human>; none = every performer
  given: AttributeValue[]                 // artifact outputs only: attribute values set by the model
  previous: Expression?                   // artifact outputs only: → the output's artifact type: the artifact it revises
  ensure: Expression?                     // → Bool over $output: checked when the instance completes
}
```

An **output** is a named result of an activity instance, handed in by its performers or agents and read in effects as `$output.<name>`. An output whose type is an artifact type creates an artifact (§8); one of type `Group` or `Set<Group>` creates groups. `ensure` states a condition the output must meet; if it fails, the instance ends through `onError`.

### 6.4 Prerequisites

```typescript
class Prerequisite {
  if: Expression                          // → Bool, checked when an instance starts
  goal: Ref<Goal>?                        // the goal that, once reached, satisfies it
}
```

A **prerequisite** is a condition for an instance to start, optionally linked to the goal a remediation should work towards. An activity with prerequisites has an `onUnmet` handler, which receives the unmet prerequisites as `$unmet`.

### 6.5 Effects

```typescript
class Effect {
  target: StatePath
  operator: EEffectOperator
  value: Expression                       // SET: → the target's type; ADD: → its element type or the set type
}

enum EEffectOperator { SET, ADD }         // notation: target = value, target += value
```

An **effect** is the only way to change state. `SET` replaces the target's value; `ADD` adds one element, or every element of a set, to a target of a set type. The effects of an activity instance are applied together when it completes; those of an update step when it runs.

---

## 7. Participation

```typescript
class Role extends Element {}             // TRAINER and LEARNER are predefined; names in capitals

class AgentProfile extends Element {
  capabilities: String[]                  // what the agent can do: labels in kebab-case, e.g. "ai-tutor", "grader", "fragment-generator"
}
```

`TRAINER` and `LEARNER` are part of every model: the notation never declares them, and a tool adds them to `Model.roles` (in Jjodel, two `Role` instances with these names).

A **role** is the responsibility a person has in one activity. Roles have no built-in behaviour: they say who is bound to an activity and passed to a called process. They are interchangeable among people: a member can be the `TRAINER` of a peer review. A person plays at most one role in an activity instance.

An **agent profile** describes a kind of software agent (an AI tutor, a grader, a fragment generator). An activity lists the profiles it needs; at runtime the engine assigns one agent of each. An agent never changes state directly: it hands in outputs, and the activity's effects change the state. `capabilities` says what the agent can do: labels for authors and generators, sent with the work so that the engine or the external system that runs the agents can choose the right one. They grant and limit nothing; the state an agent sees is that of the work it is assigned to ([runtime §3.4.2](lpmn-runtime.md#342-agents)). How agents interact with people is up to the agents and the engine.

---

## 8. Artifacts

```typescript
class ArtifactType extends Element {      // name in PascalCase, used as a type name
  attributes: Attribute[]                 // set when an artifact is produced; never changed
}
```

An **artifact** is something produced during an activity: a case, a draft, a tool card, a decision log. Artifacts are how work is handed from one person to another: one activity produces an artifact and stores it in state, the next `uses` it.

- An **artifact type** declares the attributes the process needs to decide what happens next. The content itself (a text, a file) is held by the engine and invisible to expressions.
- Every artifact also has the built-in attributes `authors` (`Set<Human>`), `activity` (`Activity`, the one that produced it), `createdAt` (`Timestamp`) and `previous` (the artifact it revises, of the same type, optional; set by `Output.previous`).
- Artifacts are **immutable**. A revision is a new artifact whose `previous` is the one it revises.

---

## 9. Resources and services

```typescript
abstract class Resource extends Element {}

class EducationalResource extends Resource {
  resourceType: EResourceType
  uri: URI
  modality: EModality?
  duration: Duration?                     // expected time to use it
}

enum EResourceType { DOCUMENT, SLIDES, VIDEO, DATASET, INTERACTIVE, LINK, TOOL }

class PhysicalResource extends Resource {
  resourceType: EPhysicalResourceType
  capacity: Int                           // how many activity instances it holds at once
}

enum EPhysicalResourceType { ROOM, LAB, DEVICE, OTHER }

class Service extends Element {           // an external service called by agents or by Activity.invokes
  inputs: Attribute[]
  outputs: Attribute[]
}
```

A **resource** is prepared before the course and used by activities. An **educational resource** is material or software for people; a `TOOL` resource is software the performers use themselves (a SQL sandbox, an AI assistant), which changes no state. A **physical resource** (a room, a lab) has a capacity and is reserved while an instance runs.

A **service** is an external system with named inputs and outputs (an LMS, a code sandbox called by an agent). It is called either by an agent or by an activity with `invokes`, whose effects can store the service's outputs. Services never change state themselves.

---

## 10. Adaptation

```typescript
class AdaptationSpec {
  constraints: AdaptationConstraints?
  generator: Ref<AgentProfile>?           // none = the engine's default generator
  reads: StatePath[]                      // the state passed to the generator; none = all the activity sees
  until: Expression?                      // → Bool; none = every goal of the activity is reached
  maxIterations: Int = 1                  // how many fragments may be generated in turn
  fallback: Ref<Process>?                 // a hand-written process used if generation fails; none = onError
}

class AdaptationConstraints {             // every attribute optional; an empty list = no restriction
  maxActivities: Int?
  maxDuration: Duration?
  modalities: EModality[]                 // allowed modalities
  types: EActivityType[]                  // allowed activity types
  requiredTypes: EActivityType[]          // types that must appear at least once
  lastType: EActivityType?                // type of the last activity, e.g. ASSESSMENT
  agents: Ref<AgentProfile>[]             // agents the fragment may use
  resources: Ref<Resource>[]              // resources the fragment may use
  strategies: Ref<Strategy>[]             // strategies the fragment may implement
}
```

An **adaptive activity** is defined by its goals (`Activity.goals`) and constraints; its content, a **fragment**, is a process generated at runtime by the agent named in `generator`, whatever technique it uses. `reads` limits the state passed to the generator to the paths listed; without it, the generator receives every variable visible to the activity: of its `member` and `group`, of the course and of the enclosing process. The fragment is validated against the rules of §12 and the constraints before it runs. Fragments are generated in turn until `until` holds or `maxIterations` is reached; if generation fails, `fallback` runs. The adaptive activity's outputs are declared on the activity or, when it has a `fallback`, by the fallback process; every fragment returns them. A fragment is a model of its own, so its names are unique within it.

---

## 11. Types

Types appear in attribute declarations (`NamedField.dataType`) and are inferred for expressions.

```text
Bool, Int, Real, String, Duration, Timestamp
Enumeration literals                        ONLINE_ASYNC, ASSESSMENT, ...
Role                                        TRAINER, LEARNER and declared roles
Set<T>                                      T is never a set: sets do not nest
Human, Group                                runtime records, read-only
Artifact, and every declared artifact type  runtime records, read-only
Competence, Goal, Strategy, Activity,       model elements, referenced with @ in expressions
FlowNode, Resource, Service,
AgentProfile, Prerequisite
```

- **Optional.** An attribute with `optional` set may be `null`. In the notation it is written `T | null`.
- **Promotions.** `Int → Real`; `T → Set<T>` where a set is expected (one person where people are expected, one element added to a set); every artifact type → `Artifact`.
- **Built-in navigation.** A `Human` has its member state (`mastery`, the `member` attributes) and `groups` (the groups of `course.groups` it is a member of). A `Group` has `members` and the `group` attributes. An artifact has the built-in attributes of §8 and those of its type.

Operators and functions are in the [expression language](lpmn-expressions.md#3-types-and-operators).

---

## 12. Validation rules

A model is valid if it satisfies every rule below. The validator applies them to hand-written models and to generated fragments. Rules marked *(warning)* do not make a model invalid.

### 12.1 Names

- Every element has a name that is an identifier (`[A-Za-z_][A-Za-z0-9_]*`). Names are unique in the whole model, across every kind of element: processes, nodes, roles, attributes and outputs included. Branch labels are unique within their block.
- Role names are in capitals. `TRAINER` and `LEARNER` are predefined and are not declared again.
- Artifact type names are in PascalCase and do not clash with a built-in type name.
- No group attribute is named `members`; no member attribute is named `mastery` or `groups`; no artifact type attribute is named `authors`, `activity`, `createdAt` or `previous`.
- No type is a set of sets.
- The `capabilities` of an agent profile are in kebab-case: lowercase letters and digits, in words joined by `-`.

### 12.2 Processes and flow

- A model has at least one process. A process's sequence has at least one node.
- A `ParallelBlock` has at least two branches, each with at least one node.
- A `ChoiceBlock` has at least two branches and a `by` of type `Set<Human>`. It has `timeout` if and only if it has `defaultBranch`, and `defaultBranch` is the label of one of its branches.
- A `ForEachBlock`'s `forEach` has type `Set<Human>` or `Set<Group>`; its sequence has at least one node. `orderBy` appears only with `concurrency: SEQUENTIAL` and has an ordered type (`Int`, `Real`, `Duration`, `Timestamp`, `String`). A `CompletionCondition` has exactly one attribute.
- Inside a `ForEachBlock` over people, no `ForEachBlock` ranges over people; inside one over groups, none ranges over groups. So `member` and `group` are each bound at most once. (A block over `group.members` inside a block over groups binds both.)
- A `RepeatBlock` has `maxIterations` ≥ 1 and a sequence of at least one node.
- A `Wait` has exactly one of `after` and `at`.
- No cycle of `Activity.calls` references (no recursion).

### 12.3 Activities

- An `Activity` has at most one of `calls`, `adaptive` and `invokes`.
- An `Activity` with none of the three has an `activityType` and at least one performer or agent.
- An `Activity` with `invokes` has no performers and no `outputs`: its outputs are the service's.
- An `Activity` with `calls` has no `outputs`: its outputs are the called process's.
- An `Activity` with `adaptive` has `goals`. With `adaptive` and a `fallback`, it has no `outputs`: its outputs are the fallback process's.
- `arguments` appear only with `calls` or `invokes`. Each names a distinct input of the process or service, and its value has the input's type; every input that is neither optional nor has a default value is given.
- A process used as a `fallback` has no required inputs, and neither has a generated fragment.
- An `Activity` with `onTimeout` has `timeout`.

### 12.4 People and roles

- The roles of `Activity.performers` are distinct, and so are those of `Process.roles`. Every performer binding has type `Set<Human>`.
- A person plays at most one role in one activity instance (checked at runtime).
- When an activity instance with `calls` starts, its performers meet the role cardinalities of the called process (checked at runtime; otherwise `onError`).

### 12.5 Outputs, effects and state

- Only an `Output` whose type is an artifact type, or a set of one, has `authors`, `given` and `previous`. Each `given` names a distinct attribute of that type; `previous` has the output's artifact type.
- An expression in `given` or `previous` does not read its own output. `ensure` may read every output of the activity.
- An `Effect` with `ADD` has a target of a set type.
- No `Effect` targets a provided attribute.
- An effect target `member.*` appears only in per-member nodes (and in the `do` of their handlers); `group.*` only in per-group nodes; `process.<name>` only for an output of the enclosing process. A `course.*` target is allowed anywhere.
- Inside a `ForEachBlock` with `PARALLEL` concurrency, an effect on `process.*` uses `ADD`.
- *(warning)* Inside a `ForEachBlock` with `PARALLEL` concurrency, an effect `SET`s a `course.*` path: concurrent runs overwrite each other.
- Every process output is optional or has a default value.

### 12.6 Handlers

- An activity has `requires` if and only if it has `onUnmet`.
- `exhausted: PROCEED` appears only on `onUnmet`.
- A handler's `jumpTo` names a node of the same process as its activity (at any depth), not inside a handler's `do`, and:
  - not inside a branch of a `ParallelBlock` unless the activity is in that same branch (a jump may leave a parallel block, or restart it by naming it, but not enter a branch);
  - not inside a `RepeatBlock` unless the activity is in that same block;
  - inside the innermost `ForEachBlock` containing the activity, if any (a jump stays within its run). A jump never enters a `ForEachBlock` from outside.
- If an `onUnmet` handler's `do` is an adaptive activity whose `goals` read `$unmet`, every prerequisite of the activity has a `goal`, so `goals($unmet)` is never empty.
- *(warning)* An activity with agents and no performers, and none of `calls`, `adaptive` and `invokes`, has `onError`: otherwise one failure of an agent fails the process, for everyone in it.

### 12.7 Adaptation

- Each path in `AdaptationSpec.reads` names `mastery`, a declared state attribute, or an input or output of the enclosing process; provided attributes are allowed. `member.*` appears only in per-member nodes and `group.*` only in per-group nodes (and in the `do` of their handlers).
- A generated fragment satisfies every constraint of its `AdaptationSpec`.
- A fragment's role cardinalities are met by the performers of the adaptive activity instance that generates it.
- A generated fragment declares every output of the adaptive activity (with a `fallback`, of the fallback process), with the same name and type.

### 12.8 Expressions

- Every expression type-checks against the type stated for its attribute, and every root and variable is used only where it is available ([expression language §4](lpmn-expressions.md#4-roots-navigation-and-variables)).
