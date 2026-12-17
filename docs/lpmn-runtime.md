# LPMN Runtime and Execution Semantics (draft 5)

How LPMN models execute: the runtime model of executing instances, the behaviour of every construct, and the translation to Coloured Petri Nets (CPN). For engine and tool builders; model authors find an informal account in the [notation](lpmn-notation.md).

**Status:** fifth working draft, Dec 2026. Part of the v5 specification:

| Document | Normative for |
| --- | --- |
| [LPMN Metamodel](lpmn-metamodel.md) | the concepts and the structure of a valid model |
| [LPMN YAML Notation](lpmn-notation.md) | how models are written |
| [LPMN Expression Language](lpmn-expressions.md) | expressions and effect lines |
| **LPMN Runtime and Execution Semantics** (this document) | how models execute |

Class names of the metamodel (`Activity`, `ForEachBlock`, `Handler`, ...) refer to the [metamodel](lpmn-metamodel.md). Models are assumed valid ([metamodel §12](lpmn-metamodel.md#12-validation-rules)) and fully expanded: every shorthand of the [notation](lpmn-notation.md#9-shorthands) is replaced by what it stands for, so an activity never has `forEach` of its own.

---

## Contents

1. [Runtime model](#1-runtime-model)
2. [Tokens and records](#2-tokens-and-records)
3. [Execution semantics](#3-execution-semantics)
4. [Mapping to Coloured Petri Nets](#4-mapping-to-coloured-petri-nets)

---

## 1. Runtime model

These classes describe **executing instances**. They are separate from the metamodel and correspond to CPN token colours or to records kept by the engine (§2).

### 1.1 Type conventions

```text
ID          = UUID
Timestamp   = instant (ISO 8601)
Duration    = duration (ISO 8601, e.g. PT45M)
Ref<X>      = reference by id to an X (definition or instance), not owned
X[]         = ordered list,  Set<X> = set,  Map<K,V> = map
X?          = optional

Value =                           // dynamic value, typed by the StateSchema, process and artifact attributes
    Null | Bool | Int | Real | String | Duration | Timestamp
  | EnumValue(type: String, literal: String)       // also role constants
  | RefValue(id: ID)                               // Human, Group, Artifact, model element
  | SetValue(Set<Value>)
  | RecordValue(Map<String, Value>)
```

### 1.2 Process and activity instances

```typescript
enum ProcessState  { CREATED, RUNNING, COMPLETED, FAILED, CANCELLED }
enum ActivityState { READY, RUNNING, COMPLETED, FAILED, CANCELLED, SKIPPED }

class ProcessInstance {
  id: ID
  process: Ref<Process>
  state: ProcessState
  parent: Ref<ActivityInstance>?          // null = root; otherwise the activity with calls or adaptive
  people: Map<Ref<Role>, Set<Ref<Human>>>
  inputs: Map<String, Value>              // keys = process.inputs; given by the caller, else defaults; never written
  outputs: Map<String, Value>             // keys = process.outputs; initialised to their defaults
  epochs: Map<ID, Int>                    // one per scope (§3.6.4)
  course: Ref<CourseState>                // shared with the root process instance
  startedAt: Timestamp?
  endedAt: Timestamp?
}

class ActivityInstance {
  id: ID
  activity: Ref<Activity>                 // also used for UpdateStep instances
  process: Ref<ProcessInstance>
  state: ActivityState
  epochs: Map<ID, Int>                    // the epochs of its enclosing scopes when it was created
  attempt: Int                            // $attempt: ≥ 1, counted per activity within its run
  run: Ref<RunInstance>?                  // the innermost run it belongs to
  subject: Ref<Human>?                    // member: the element of the enclosing run over people
  group: Ref<Group>?                      // group: the element of the enclosing run over groups
  assignments: RoleAssignment[]
  agents: Ref<Agent>[]                    // one per profile in activity.agents
  childProcess: Ref<ProcessInstance>?     // calls or adaptive
  uses: Set<Ref<Artifact>>                // activity.uses, evaluated at start
  outputs: Map<String, Value>             // handed in so far; then the final $output
  startedAt: Timestamp?
  endedAt: Timestamp?
}

class RoleAssignment {
  participant: Ref<Human>
  role: Ref<Role>
}
```

### 1.3 Runs

```typescript
enum RunState { WAITING, RUNNING, COMPLETED, CANCELLED, SKIPPED }

class RunInstance {
  id: ID
  block: Ref<ForEachBlock>
  process: Ref<ProcessInstance>
  parent: Ref<RunInstance>?               // null = the aggregate run of the block; otherwise its aggregate
  state: RunState
  subject: Ref<Human>?                    // child run over people: the element
  group: Ref<Group>?                      // child run over groups: the element
  startedAt: Timestamp?
  endedAt: Timestamp?
}
```

Every repetition over people or groups is a `ForEachBlock` (an activity written with `forEach` is one, after expansion). Reaching the block creates an **aggregate run** and one **child run** per element (§3.3).

### 1.4 Choices

```typescript
enum ChoiceState { OPEN, MADE, WITHDRAWN }

class ChoiceInstance {
  id: ID
  block: Ref<ChoiceBlock>
  process: Ref<ProcessInstance>
  run: Ref<RunInstance>?                  // the innermost run, as for an ActivityInstance
  epochs: Map<ID, Int>
  choosers: Set<Ref<Human>>               // block.by, evaluated once when the block is reached
  state: ChoiceState
  branch: Int?                            // index of the chosen branch, once MADE
  chosenBy: Ref<Human>?                   // null = taken by the engine at the timeout
  offeredAt: Timestamp
  chosenAt: Timestamp?
}
```

### 1.5 Participants

```typescript
enum EAgentStatus { AVAILABLE, BUSY, UNAVAILABLE }

abstract class Participant {
  id: ID
  displayName: String
}

class Human extends Participant {
  externalId: String?                     // id in the external system (LMS, SSO)
}

class Agent extends Participant {
  profile: Ref<AgentProfile>
  status: EAgentStatus
  activeAssignments: Int                  // ≤ the engine's limit for the profile, if any
}
```

The role is **not** an attribute of a participant. It exists only in `RoleAssignment` (per activity instance) and in `ProcessInstance.people` (per process instance). Agents have no role: the engine assigns one available agent per profile listed in the activity.

### 1.6 State

```typescript
enum EEvidenceKind { SCORE, OBSERVATION, SELF_ASSESSMENT, PEER_ASSESSMENT, AGENT_ASSESSMENT }

class MemberState {
  member: Ref<Human>
  mastery: Map<Ref<Competence>, MasteryValue>
  attributes: Map<String, Value>          // keys = state.member
  version: Int
}

class MasteryValue {
  value: Real                             // [0, 1]
  confidence: Real?                       // [0, 1]
  updatedAt: Timestamp
  updatedBy: Ref<Participant>?            // null = engine
}

class Evidence {                          // the history that justifies a mastery value
  id: ID
  member: Ref<Human>
  competence: Ref<Competence>
  value: Real
  kind: EEvidenceKind
  source: Ref<ActivityInstance>
  producedBy: Ref<Participant>
  agentId: String?                        // the external system's identifier of the agent, if it gave one
  artifact: Ref<Artifact>?
  timestamp: Timestamp
}

class Group {
  id: ID
  label: String?
  members: Set<Ref<Human>>
  attributes: Map<String, Value>          // keys = state.group
  formedBy: Ref<ActivityInstance>
  version: Int
}

class CourseState {
  id: ID
  rootProcess: Ref<ProcessInstance>
  attributes: Map<String, Value>          // keys = state.course
  version: Int
}
```

### 1.7 Artifacts

```typescript
class Artifact {
  id: ID
  type: Ref<ArtifactType>
  attributes: Map<String, Value>          // the output's given values, the rest from the performers; fixed
  authors: Set<Ref<Human>>                // the output's authors, else the performers of producedIn
  agents: Ref<Agent>[]                    // the agents of producedIn
  agentId: String?                        // as in Evidence
  producedIn: Ref<ActivityInstance>
  content: URI?                           // the content held by the engine (text, file, card)
  createdAt: Timestamp
  previous: Ref<Artifact>?                // the output's previous; null otherwise
}
```

### 1.8 Adaptation and remediation

```typescript
enum EFragmentStatus   { GENERATED, VALID, INVALID, BOUND, DISCARDED }
enum ESeverity         { ERROR, WARNING }
enum ERemediationState { RUNNING, COMPLETED, FAILED, ABANDONED }   // ABANDONED: the handler was exhausted

class GeneratedFragment {
  id: ID
  adaptiveInstance: Ref<ActivityInstance>
  iteration: Int                          // 1 .. adaptive.maxIterations
  process: Process                        // owned: the generated process
  generatedBy: Ref<Agent>?                // null = the engine's default generator
  agentId: String?                        // as in Evidence
  inputSnapshot: RecordValue              // the state the generator saw, for reproducibility
  validation: ValidationReport
  status: EFragmentStatus
  createdAt: Timestamp
}

class ValidationReport {
  valid: Bool
  issues: ValidationIssue[]
}

class ValidationIssue {
  rule: String                            // a rule of metamodel §12, or a constraint
  severity: ESeverity
  element: ID?
  message: String
  line: Int?                              // the place in the model's file; null for a fragment sent as data
  column: Int?
}

class RemediationRecord {
  id: ID
  unmetActivity: Ref<ActivityInstance>
  unmet: Ref<Prerequisite>[]
  remediationInstance: Ref<ActivityInstance>?   // the handler's do, if any
  attempt: Int                            // ≤ onUnmet.maxAttempts
  resumedAt: Ref<FlowNode>?               // where the flow resumed; null = after the activity
  state: ERemediationState
  startedAt: Timestamp
  endedAt: Timestamp?
}
```

The `inputSnapshot` of a fragment includes the attributes (not the content) of the artifacts the generating instance `uses`.

### 1.9 Services and resources

```typescript
enum EServiceCallStatus { PENDING, SUCCEEDED, FAILED }

class ServiceCall {                       // a call by an agent or by an invokes activity
  id: ID
  service: Ref<Service>
  caller: Ref<Participant>?               // null = the engine (invokes)
  activityInstance: Ref<ActivityInstance>
  input: RecordValue                      // matches service.inputs
  output: RecordValue?                    // matches service.outputs
  status: EServiceCallStatus
  errorCode: String?
  startedAt: Timestamp
  endedAt: Timestamp?
}

class ResourceAllocation {                // PhysicalResource only
  resource: Ref<PhysicalResource>
  activityInstance: Ref<ActivityInstance> // one unit per instance
  from: Timestamp
  to: Timestamp?
}
```

### 1.10 Log

```typescript
enum ELogAction {
  PROCESS_STARTED, PROCESS_ENDED,
  ACTIVITY_STARTED, ACTIVITY_COMPLETED, ACTIVITY_TIMED_OUT, ACTIVITY_FAILED, ACTIVITY_CANCELLED,
  RUN_STARTED, RUN_ENDED,
  STATE_UPDATED, EVIDENCE_RECORDED, ARTIFACT_PRODUCED, GROUP_FORMED,
  PREREQUISITE_UNMET, REMEDIATION_STARTED, JUMP, HANDLER_EXHAUSTED,
  FRAGMENT_GENERATED, FRAGMENT_BOUND,
  SERVICE_CALLED,
  IF_DECIDED,                                       // details = { branch: THEN | ELSE }
  CHOICE_OFFERED, CHOICE_MADE, CHOICE_WITHDRAWN,    // details = { choice, branch }; actor of CHOICE_MADE = chosenBy
  ITERATION_STARTED, ITERATION_ENDED                // details = { block, iteration, until }
}

class LogEntry {
  id: ID
  timestamp: Timestamp
  actor: Ref<Participant>?                // null = engine
  agentId: String?                        // as in Evidence
  action: ELogAction
  target: ID
  path: StatePath?                        // STATE_UPDATED only
  oldValue: Value?                        // STATE_UPDATED only
  newValue: Value?                        // STATE_UPDATED only
  details: RecordValue?                   // e.g. { operator: ADD, added: ... }
}
```

The state changes of an activity done by agents without performers are logged with the agent as actor. The values of provided attributes are logged once, with `STATE_UPDATED` and no actor, when they are filled.

---

## 2. Tokens and records

The CPN marking holds only what decides *what can happen next*; everything else is a record kept by the engine. This keeps the state space small for verification.

| Runtime class | In the CPN |
| --- | --- |
| `ActivityInstance` (id, epochs, subject, group, attempt, handler counters) | colour of control tokens |
| `ProcessInstance` (id, epochs, people, inputs, outputs) | token in place `Scopes`, one per process instance |
| `MemberState` | token in place `Members`, one per member; provided attributes never change |
| `Group` (id, members, attributes) | token in place `Groups`, one per group |
| `CourseState` | token in place `Course` |
| `Agent` | token in place `Agents` |
| available `PhysicalResource` units | tokens in resource places |
| `Artifact` (id, type, the attributes that guards read) | token in place `Artifacts`, only if some guard reads an artifact attribute |
| artifact content, `Evidence`, `ServiceCall`, `GeneratedFragment`, `RemediationRecord`, `ChoiceInstance` (beyond the choice id and choosers in the control token), `LogEntry` | records kept by the engine, not tokens |

State refers to artifacts and groups by id; their tokens hold the attributes.

---

## 3. Execution semantics

### 3.1 Processes

**Starting the root process.** The runtime gives its people, role by role, and its inputs. The course state is created: provided course attributes are filled from the runtime's data, the others get their defaults. Each person added gets a member state: provided member attributes are filled from the runtime's data (enrolment, LMS, HR), the others get their defaults.

| Provided attribute | Filled when | If the runtime has no value |
| --- | --- | --- |
| member | the person is added to the root process instance | `default`, else `null` if optional, else the person cannot be added |
| course | the root process instance starts | `default`, else `null` if optional, else the process cannot start |

**Starting a called process.** An activity instance with `calls` (or `adaptive`, for its fragments and fallback) creates a child `ProcessInstance`. Its `people[R]` is the set of the instance's participants assigned role `R`; if they do not meet `process.roles`, the activity instance ends through `onError`. Its `inputs` are the activity's `with` values, evaluated when the instance starts in its scope (its `subject` or `group`), defaults for the others. Its `outputs` start at their defaults.

`people(R)` reads `people[R]` of the current process instance, empty if the role is absent. `member` and `group` never cross into a called process.

**Running and ending.** A process instance runs its sequence (§3.2). When the sequence ends, the instance is `COMPLETED` and, if it was called, its `outputs` become the calling instance's `$output`. A process instance fails when an activity in it fails (an error with no handler, an exhausted handler with `FAIL`, an empty `by`); a failure propagates to the calling activity, which ends through its `onError`.

### 3.2 Sequences and blocks

#### 3.2.1 Sequence

A sequence runs its nodes in order: each node starts when the previous one has ended. An empty sequence ends at once.

#### 3.2.2 `IfBlock`

When the block is reached, its condition is evaluated once, on the state at that moment, with the `subject` or `group` of the enclosing run if any. If it is `true`, `then` runs; otherwise (`false` or `null`) `else` runs. The block ends when that sequence ends. The decision is logged with `IF_DECIDED`.

#### 3.2.3 `ParallelBlock`

When the block is reached, every branch starts. The block ends when every branch has ended. A person may be a performer in several branches at once; the engine does not check whether that is possible in practice.

#### 3.2.4 `ChoiceBlock`

When the block is reached, the engine evaluates `by` (with the run's `subject` or `group`) and creates a `ChoiceInstance` (`CHOICE_OFFERED`), which the people in `choosers` see as a pending choice with the branch labels, in order. Nothing in the block starts until one of them chooses.

- The first person to choose sets `branch` and `chosenBy`; the choice is `MADE` (`CHOICE_MADE`) and that branch runs. Later attempts are refused. The block ends when the branch ends.
- If `choosers` is empty, the process instance fails.
- With `timeout`, a choice still `OPEN` that long after `offeredAt` is made by the engine with the `default` branch; `chosenBy` is `null`.
- A choice still `OPEN` when its scope is cancelled (a jump, a `completion`, a timeout of the called process) becomes `WITHDRAWN`.
- A jump to the block creates a new `ChoiceInstance`; a jump into one of its branches creates none.

A choice changes no state.

#### 3.2.5 `RepeatBlock`

The iteration count starts at 1 and the sequence runs. When it ends, `until` is evaluated (with the run's `subject` or `group`). If it holds, or the count equals `maxIterations`, the block ends; otherwise the count grows by one, the sequence starts again, and `ITERATION_STARTED` is logged. Each iteration's activities are new instances, and the attempt counters of handlers inside the block start again. A jump that names the block restarts it at iteration 1.

#### 3.2.6 `Wait`

The flow waits until `after` has passed since the node was reached, or until the time `at` (evaluated when it is reached), then continues.

### 3.3 `ForEachBlock`: runs

When the block is reached:

1. An **aggregate run** is created. `forEach` is evaluated once; the set of child runs is fixed from then on (people or groups added later get no run).
2. One **child run** is created per element, with `subject` (a person) or `group` (a group) set to it.
3. Each child run executes the block's sequence on its own. Every activity instance and choice created inside it has `run` set to it and gets its `subject` or `group`, whether or not that element is among the performers. Conditions, bindings and effects inside the run evaluate with that element as `member` or `group`. A block over `group.members` inside a block over groups binds both.

A child run is `COMPLETED` when it reaches the end of its sequence, however its activities ended: normally, on timeout, or through a handler without `jumpTo` (including an exhausted handler with `SKIP`). A run that is cancelled, skipped or still retrying has not completed.

**Concurrency.** With `PARALLEL`, every child run starts at once. With `SEQUENTIAL`, the runs are created at once but start one at a time: the aggregate holds a **turn**, gives it to one `WAITING` run, and takes it back when that run ends (completed, cancelled, or ended through a handler; a handler's `do` runs within the turn). The order is that of `orderBy`, evaluated once per element when the aggregate is created, ascending, ties broken by element id; without `orderBy`, by element id. A run's activities check their prerequisites, resolve their performers and reserve their resources only once its turn has started, so each run sees the effects of the runs before it. Runs are logged with `RUN_STARTED` and `RUN_ENDED`, which also record the order of the turns.

**Completion.** The aggregate completes, and the block ends, when every child run has completed, or earlier when its `completion` holds:

| `completion` | Holds when | Child runs still going | Runs still waiting |
| --- | --- | --- | --- |
| none | (every run has completed) | — | — |
| `atLeast: n` | `n` runs have completed | `CANCELLED`, with every activity instance, choice and called process inside them; nothing they had handed in is kept | `SKIPPED` |
| `fraction: x` | the fraction `x` of the runs has completed | as `atLeast` | `SKIPPED` |
| `timeout: d` | `d` has passed since the aggregate was created | **stopped**: each activity instance running in them completes as on a timeout (§3.5), without its `onTimeout` handler; the run then ends as `COMPLETED` without running the rest of its sequence | `SKIPPED` |

A `forEach` that evaluates to the empty set completes the aggregate at once, unless `atLeast` is greater than zero.

### 3.4 Activities

#### 3.4.1 Lifecycle of an instance

1. **Created** when the flow reaches the activity: one instance, in the innermost run if any, with `attempt` = 1 the first time in this run.
2. **Prerequisites.** Each condition in `requires` is evaluated. If any is false, `PREREQUISITE_UNMET` is logged and `onUnmet` runs with `$unmet` = the unmet prerequisites (§3.6). Otherwise:
3. **Binding.** The performers are resolved, role by role; a person bound to two roles is an error (`onError`). One available agent per listed profile is assigned (the instance waits if none is available). One unit of each physical resource is reserved (the instance waits if none is free). `uses` is evaluated. The instance is `RUNNING` (`ACTIVITY_STARTED`); for `calls` and `adaptive` the child process starts (§3.1, §3.8); for `invokes` the service is called.
4. **Running.** Performers and agents hand in outputs one by one; handing in an output again replaces it. The engine may check an output's `ensure` when it is handed in, so that performers can correct it at once.
5. **Completion.** A plain activity completes when its performers (or, with no performers, its agents) say it is done; the engine accepts "done" only once every output that is not optional has been handed in. An `invokes` activity completes when the service call succeeds; a `calls` or `adaptive` activity when its child process completes (§3.8). Then, in one atomic step:
   1. every `ensure` is checked; if one fails, the instance ends through `onError` with error code `ENSURE_FAILED`, and nothing below happens;
   2. `$output` is fixed: the outputs handed in (plain), the service's outputs (`invokes`), or the child process's `outputs` (`calls`, `adaptive`); a missing optional output is `null`, a missing `Set<T>` output empty;
   3. artifacts and groups are created for the outputs of artifact and group types (§3.4.3);
   4. the effects are applied (§3.7);
   5. the instance is `COMPLETED` (`ACTIVITY_COMPLETED`); its resources and agents are released, and the flow goes on after the activity.

**Update steps** complete as soon as they start: the engine applies their effects (§3.7) and creates no assignments.

#### 3.4.2 Agents

At runtime the engine assigns one available agent of each listed profile to each instance; how many instances an agent can serve at once is engine configuration. Which agent serves a profile is decided by the engine or by the external system that runs the agents, which receives the profile's name and `capabilities` with the work. An agent changes no state itself: it hands in outputs, and the instance's effects change the state when it completes (§3.7). The state it sees is that of the instances it is assigned to: the member state of their `subject`, the state of their `group`, and the course state; never the state of other members or groups. What a fragment generator sees is in §3.8. The state changes of an activity without performers, and every artifact an agent helps produce, record the agent.

If the agents doing an activity without performers cannot do it, the instance ends through `onError` with error code `AGENT_FAILED`. Trying again before reporting a failure is up to the engine and the agent.

#### 3.4.3 Artifacts and groups

An output of an artifact type `T` creates one `Artifact` when the instance completes; an output of type `Set<T>` creates one per element. The attributes in `given` are evaluated in the instance's scope, on the state before completion, and override what the performers entered. `authors` is the output's `authors` binding, else every performer of the instance; an artifact from an `invokes` or agent-only activity has no authors. Artifacts are created before the effects are applied, so that effects can store their references (`ARTIFACT_PRODUCED`). They are immutable and kept for the whole life of the root process instance, whether or not some state still refers to them.

An output of type `Group` or `Set<Group>` creates one `Group` per value, with the members and attribute values given by whoever formed it; attributes left out get their defaults (`GROUP_FORMED`). A group is never deleted. `h.groups` is the set of groups in `course.groups` that have `h` as a member.

### 3.5 Timeouts

An activity instance with `timeout` that is still `RUNNING` that long after it started **stops**:

- It completes with the outputs handed in so far; the others are `null` in `$output` (empty for `Set<T>`). An output not handed in is not checked by `ensure`.
- Its effects apply, except those whose value reads an output that was not handed in: these are skipped, so a timeout never erases a value stored earlier.
- Artifacts are created for the outputs handed in.
- For `calls` and `adaptive`, the child process instance is cancelled wherever it is, and its `outputs` as they are at that moment become `$output`; they all count as handed in. So the `timeout` of such an activity bounds every node of the called process together.
- The instance is `COMPLETED`, logged with `ACTIVITY_TIMED_OUT`.

Then, if the activity has `onTimeout`, the handler runs (§3.6); otherwise the flow goes on after the activity. A completion `timeout` of a `ForEachBlock` stops the instances in the same way but never runs their `onTimeout` (§3.3).

### 3.6 Handlers and jumps

#### 3.6.1 Running a handler

A handler acts on one instance. When its situation occurs (unmet prerequisites, a timeout, an error):

1. **Attempts.** The engine counts how many times the handler has already run for this activity within the current run (or, outside any run, within the process instance; inside a `RepeatBlock`, within the iteration). If the count has reached `maxAttempts`, the handler is **exhausted** (§3.6.2). Otherwise the count grows by one.
2. **`do`.** If present, the `do` activity runs as a new activity instance in the same run, with the same `subject` or `group`. It is an activity like any other: it applies its own effects and produces its own artifacts. (For `onUnmet`, a `RemediationRecord` is kept, and `REMEDIATION_STARTED` logged.)
3. **Resume.** Without `jumpTo`, the flow goes on after the activity, as if it had completed. With `jumpTo`, the flow jumps to that node (§3.6.4); `JUMP` is logged. A jump to the activity itself creates a new instance with `attempt` one higher.

The handled instance ends as:

| Handler | Instance state | What it keeps |
| --- | --- | --- |
| `onUnmet` | `SKIPPED` | nothing: it never started |
| `onTimeout` | `COMPLETED` | what was handed in (§3.5) |
| `onError` | `FAILED` | nothing: no `$output`, no effects, no artifacts; a `calls` activity's process outputs are not returned |

An instance that ends through `onUnmet` or `onError` and continues without `jumpTo` still counts as ended for its run, which goes on.

**Errors without a handler.** An error in an activity with no `onError` fails the activity (`ACTIVITY_FAILED`) and its process instance. A timeout with no `onTimeout` is not an error: the flow goes on (§3.5).

#### 3.6.2 Exhaustion

When the handler is exhausted it does not run; `HANDLER_EXHAUSTED` is logged, and its `exhausted` value decides:

| `exhausted` | Effect |
| --- | --- |
| `FAIL` | the activity fails: every run of its enclosing `ForEachBlock`'s aggregate is cancelled, and the process instance fails |
| `SKIP` | the instance ends as if the handler had neither `do` nor `jumpTo`, keeping what that ending keeps (table above), and the flow (or the run) goes on after the activity |
| `PROCEED` | (`onUnmet` only) the instance continues to step 3 of §3.4.1 as if its prerequisites held; the unmet check stays in the log and the remediation record is `ABANDONED` |

#### 3.6.3 Remediation

`onUnmet` is the remediation mechanism:

1. When an instance starts, its prerequisites are checked: for its `member` or `group` if it is in a run, otherwise once.
2. If any fail, `do` runs the remediation for that instance: a hand-written process (`calls`) or an adaptive activity whose `goals` are `goals($unmet)`.
3. The flow resumes at `jumpTo`, typically the activity itself, which checks its prerequisites again; or after the activity.

Only the instance whose prerequisites failed does the remediation; other runs go on. Jumping forward is safe because every activity checks its own prerequisites: if the jump skipped something needed, the next check starts another remediation. `maxAttempts` prevents endless loops.

#### 3.6.4 Jumps and scopes

A jump must cancel the work it leaves and nothing else.

**Scopes.** The scopes of a process are: its body; every branch of every `ParallelBlock`; every `ForEachBlock` (one scope for its aggregate, one per child run); every `RepeatBlock`. They nest like the blocks.

**The scope of a jump** from activity `a` to node `t` is the innermost scope that contains both. The validation rules guarantee that it contains every `ParallelBlock` the jump leaves (`t` is never inside a branch that does not contain `a`), that a jump stays within its run, and that it never enters a `RepeatBlock` from outside.

- A jump **cancels** everything running in its scope: activity instances (`CANCELLED`), called processes, choices (`WITHDRAWN`), nested runs. Activities and branches outside the scope keep running.
- A jump that leaves a `ParallelBlock` cancels all its branches. A jump to the `ParallelBlock` itself cancels its branches and starts them again.
- A jump into a branch of an `IfBlock` or `ChoiceBlock` runs the rest of that branch and then goes on after the block, without deciding or choosing again.
- A jump to a `RepeatBlock` restarts it at iteration 1; a jump to a `ForEachBlock` (from inside an enclosing scope) creates a new aggregate.
- A jump does not undo state: effects applied and process outputs written before it stay, and appended elements are not removed.

### 3.7 Effects and concurrency

When an instance completes (or an update step runs), in one atomic step:

1. the value of **every** effect is evaluated on the state as it was before the step;
2. the targets are written in the order the effects are listed: `SET` replaces the target's value; `ADD` adds the value (one element, or every element of a set) to the target set, `null` adding nothing.

`member.*` targets write the member state of the instance's `subject`; `group.*` targets the attributes of its `group`; `course.*` the course state; `process.<name>` the `outputs` of the process instance the activity belongs to. Each write is logged with `STATE_UPDATED`.

**Concurrency.** Effects of concurrent instances are applied in the order the instances complete. `ADD` effects commute: ten learners adding their cards to `course.board` give the same board in any order. `SET` effects on the same shared target race, and the last one wins; the validator warns about them (and forbids them on process outputs). Runs of a `SEQUENTIAL` block never race.

### 3.8 Adaptive activities

An instance of an adaptive activity goes through:

1. **Prerequisites and binding**, as for any activity (§3.4.1).
2. **Generation.** The generator (the profile in `adaptive.generator`, or the engine's default) receives the goals (the activity's `goals`, evaluated in the instance's scope), the constraints, the performers by role, the outputs to return, and a snapshot of the state: the paths in `adaptive.reads` or, without it, every variable visible to the activity (the member state of its `subject`, the state of its `group`, the course state, and the inputs and outputs of its process). It returns a process: the fragment (`FRAGMENT_GENERATED`).
3. **Validation.** The fragment is checked against every rule of [metamodel §12](lpmn-metamodel.md#12-validation-rules) and every constraint; its role cardinalities against the instance's performers; its outputs against the activity's outputs; and its **soundness** (it can always complete, and completes properly), by state-space exploration of its CPN, which is feasible because fragments are small. A fragment that ends by failing also completes: what follows is the handlers' business. The exploration may be simplified in two ways, and the engine says which it uses: conditions and choices may be taken as free, so that every branch is explored; and a `forEach` may be explored with at most two runs. An invalid fragment is `DISCARDED`, and generation may be retried within the same iteration.
4. **Execution.** The valid fragment is compiled to a CPN subpage, bound to the activity (`FRAGMENT_BOUND`), and run as a child process instance with the instance's performers as its people.
5. **Stop check.** When the fragment ends, `until` is evaluated. Its default is `all(g in <the activity's goals> where reached(g))`, which reads `member`; so an adaptive activity outside a run over people states its own `until` ([metamodel §12.8](lpmn-metamodel.md#128-expressions)). If it holds, the activity completes with the fragment's outputs. If not, and fewer than `maxIterations` fragments have run, a new fragment is generated (step 2).

If generation or validation fails, or `until` is still false after the last iteration, the `fallback` process runs as the child process, and the activity completes with its outputs. Without a `fallback`, the activity's `onError` runs.

### 3.9 Expression errors

An expression that cannot be evaluated (division by zero, a `forEach`, performer binding or `by` that is `null`, a value of the wrong type from a service) is a runtime error:

- in a condition (`if`, `requires`, `until`, `ensure`), the result is `false` and the error is logged;
- in an effect, a binding (`performers`, `by`, `authors`), a `forEach`, `with`, `given` or `previous`, the activity's `onError` runs with error code `EXPR_ERROR`; outside an activity (an `if`, a `forEach` block, a choice's `by`), the process instance fails.

---

## 4. Mapping to Coloured Petri Nets

### 4.1 Background

- A transition is **enabled** when every input place holds enough tokens and its guard is true. Firing is **atomic**: it consumes from all inputs and produces on all outputs in one step.
- An enabled transition *may* fire. Guarantees that the process completes come from analysis (liveness, deadlock freedom), not from the firing rule.
- Tokens are created only by firing. Events from the environment (a person completing a task, a choice) are transitions fired by the engine.
- Several output arcs from a transition = all branches (AND). Several transitions consuming from one place = only one fires (choice).

### 4.2 Global places and colour sets

| Place | Colour | Tokens |
| --- | --- | --- |
| control places (per node, §4.4) | `(caseId, epochs, subject?, group?, attempt, handled)` | one per active thread of control |
| `Scopes` | `(processInstanceId, epochs, people, inputs, outputs)` | one per process instance |
| `Members` | record derived from `state.member` + mastery | one per member |
| `Groups` | `(groupId, members, record derived from state.group)` | one per group |
| `Course` | record derived from `state.course` | one per root process |
| `Artifacts` | `(artifactId, type, authors, decision-relevant attributes)` | one per artifact (if needed, §2) |
| `Agents` | `(agentId, profile, activeAssignments)` | one per agent |
| `Participants` | `(participantId, kind)` | one per human |
| `Choices` | `(choiceId, branch, personId)` | one per choice made by a person, produced by the engine (§4.4) |
| resource places | `PhysicalResource` unit | `capacity` tokens |

**Do not put all state in one token.** One token per member, one per group and one for the course let different members and groups progress concurrently; a single state token would serialise every transition that touches it.

Transitions that only read state use **test arcs** (an input and an output arc on the same place, returning the token unchanged). Transitions that update state consume `s` and produce `f(s)` in the same firing. `Artifacts` tokens are produced and read, never updated.

### 4.3 Construct mapping

| Construct | CPN translation |
| --- | --- |
| Sequence and blocks | composed from one-entry, one-exit nets (§4.4) |
| `Activity` (performers and/or agents) | `t_start` → place `running` → `t_complete`. Completion is an external event, with a guard that every required output has been handed in |
| `Output.ensure` | guard of `t_complete`: every `ensure` holds. A twin `t_ensure_failed`, with the negated guard, enters the `onError` handler (`ENSURE_FAILED`) and applies no effects |
| `Activity` with `invokes` | a transition whose action calls the service, stores its outputs and applies the effects; a failed call enters `onError` |
| `Activity` with `calls` | **substitution transition** with port places (native CPN hierarchy); inputs through the entry port, outputs through the exit port (§4.7) |
| `Activity` with `adaptive` | substitution transition whose subpage is **bound at runtime** (§4.8) |
| `UpdateStep` | one transition applying the effects |
| `Wait` | timed transition between its entry and exit places |
| `ForEachBlock` | fork producing one token per element, counting join evaluating the completion, around the net of the sequence (§4.5) |
| Role binding | guard on `t_start` reading `Participants` and the `Scopes` token |
| Agents | `t_start` takes one token per listed profile from `Agents`, or reads it with a test arc (§4.9) |
| `Prerequisite` check | two transitions with complementary guards: on to `t_start`, or into the `onUnmet` handler |
| `Effect` | `t_complete` consumes the target's token (`Members`, `Groups`, `Course` or `Scopes`) and produces it updated (§4.6) |
| artifact-type output | `t_complete` produces a token in `Artifacts` (if needed); the engine creates the record |
| `Group` / `Set<Group>` output | `t_complete` produces one token per new group in `Groups` |
| provided attribute | part of the initial marking; no arc writes it |
| `uses`, `TOOL` resources, agents' service calls | not in the net: they change no state. Guards that read artifact attributes use test arcs on `Artifacts` |
| `PhysicalResource` | resource place with `capacity` tokens; `t_start` consumes one, `t_complete` (or the cancellation) returns it |
| `timeout` | timed transition `t_timeout` on `running`, enabled `timeout` after `t_start`. Like `t_complete`, it applies the effects that read no missing output and produces the artifacts, then puts the token in the `onTimeout` handler's subnet, or in the activity's exit place if there is no handler. For `calls`/`adaptive`, it fires on the substitution transition: it increments the epoch of the subpage's body scope, which cancels every token inside, and reads the `Scopes` token's outputs |
| `onError` | transition from `running` (or `t_start`) fired by the error, into the handler's subnet |
| handler without `jumpTo` | its subnet (after its `do`, if any) ends in the activity's exit place |
| handler with `jumpTo` | transition to the target's entry place, cancelling the jump's scope via epochs (§4.10) |
| handler attempts and `exhausted` | the control token carries, per handler, how many times it ran in this run (`handled[h]`). The handler's first transition has guard `handled[h] < maxAttempts` and increments it; a twin with the negated guard goes to a failure place (`FAIL`, which cancels the aggregate scope and fails the process), to the activity's exit place (`SKIP`), or to `t_start` (`PROCEED`). A retry arc to the activity produces the token with `attempt + 1` |

### 4.4 Sequences and blocks

The translation is **compositional**. Every node becomes a net with one entry place and one exit place, and every block is built from the nets of its sequences:

| Construct | Net |
| --- | --- |
| activity, update step, wait | its own net (§4.3), from `p_entry` to `p_exit` |
| sequence `[n1, ..., nk]` | the nets chained: the exit place of `n(i)` is the entry place of `n(i+1)`. An empty sequence is one place, both entry and exit |
| `IfBlock` | `t_then` (guard: the condition) from `p_entry` to the entry of `then`; `t_else` (guard: `not` the condition, `null` counting as false) to the entry of `else`. Both sequences exit into `p_exit` |
| `ParallelBlock` | `t_split` consumes from `p_entry` and produces a token in every branch's entry place; `t_join` consumes one from every branch's exit place and produces into `p_exit`. Each branch is a scope (§4.10) |
| `ChoiceBlock` | `t_offer` from `p_entry` to `p_open`, evaluating `by`; one `t_choose_k` per branch from `p_open` to the branch's entry place, each also consuming a matching token from `Choices`. Every branch exits into `p_exit` |
| `ChoiceBlock` with `timeout` | also a timed transition `t_default` from `p_open`, enabled `timeout` after the token arrived, to the default branch |
| `ForEachBlock` | `t_fork` from `p_entry` to the sequence's entry, one token per element; `t_join` from its exit to `p_exit` (§4.5) |
| `RepeatBlock` | `t_enter` from `p_entry` to the sequence's entry (iteration 1); at the sequence's exit, `t_again` (guard: `not until and n < maxIterations`) back to its entry with `n + 1`, and `t_done` (guard: `until or n == maxIterations`) to `p_exit` |
| process | the net of its sequence; the subpage's entry and exit transitions (§4.7) produce into its first place and consume from its last |

```text
if:         p_entry ──► t_then ──► [then] ──┐
                   └──► t_else ──► [else] ──┴──► p_exit

parallel:   p_entry ──► t_split ──► [branch 1] ──► t_join ──► p_exit
                            └─────► [branch 2] ──────┘

choice:     p_entry ──► t_offer ──► p_open ──► t_choose_1 ──► [branch 1] ──┐
                                        └────► t_choose_2 ──► [branch 2] ──┴──► p_exit
                                  Choices ──┘ (one token, consumed by the t_choose_k it matches)

repeat:     p_entry ──► t_enter ──► [sequence] ──► p_end ──► t_done ──► p_exit
                              ▲                        │
                              └─────── t_again ◄───────┘   (n + 1)
```

**`IfBlock`.** The guards are complementary, so exactly one transition is enabled whenever `p_entry` holds a token: a deterministic XOR that never blocks. A many-way decision is nested `IfBlock`s, whose guards compose to "the first condition that holds". Guards read state with test arcs and fire once, so the decision is taken on the state at that moment. The firing is logged with `IF_DECIDED`.

**`ChoiceBlock`.** This is the *deferred choice* of the workflow patterns: the branches compete for the token in `p_open`, and the environment decides which transition fires. `t_offer` creates the `ChoiceInstance` and puts in `p_open` a control token carrying its id and `choosers`. When a person chooses, the engine produces `(choiceId, k, personId)` in `Choices`; only `t_choose_k` can consume it, with the guard `personId ∈ choosers` and the epoch guard (§4.10). Its firing consumes the token in `p_open`, so the other branches are disabled at once and a second choice finds nothing to match; the engine discards such tokens. For **verification**, leave out `Choices`: every `t_choose_k` is then enabled as soon as `p_open` is marked, and the state space contains every option. A choice nobody makes is a marking that waits in `p_open`, like an activity whose performers never finish; `t_default` removes it.

**`RepeatBlock`.** `t_again` and `t_done` have complementary guards, so exactly one fires at the end of each iteration. Because `n` is bounded by `maxIterations`, the loop adds at most that many copies of the sequence's markings to the state space. `t_again` increments the epoch of the block's scope, so nothing left over from one iteration acts in the next.

**Priorities (alternative).** CPN Tools supports transition priorities (a low-priority `t_else` fires only if nothing else is enabled). They are convenient when negating a guard is awkward, but they weaken some classical analyses; complementary guards are preferred for verification.

**Soundness by construction.** Without handlers, the net of a process is a block-structured workflow net: from one token in its first place it always reaches exactly one token in its last place, provided every activity eventually completes or is handled. Handlers' jumps are the only arcs that leave the structure; epochs keep them clean (§4.10).

### 4.5 `ForEachBlock`

```text
p_in ──► t_fork ──► p_run (one token per element) ──► [sequence net] ──► p_done ──► t_join ──► p_out
           │                                                                  ▲
           └──────────────► p_agg (aggregate: expected set, completed count) ─┘
```

- `t_fork` reads the state `forEach` needs (test arcs), evaluates it, and produces one control token per element, with `subject` or `group` set, plus one aggregate token with the set of elements and a completed count.
- The sequence net is the net of the block's sequence. Every transition inside it uses `subject` or `group` from the token to select the right `Members` or `Groups` token: `member` and `group` are bindings of arc variables, not separate places. The runs of one block share the net and are told apart by their tokens' colour.
- `t_join` fires when every run is done, or when the aggregate's completion holds. For `atLeast` and `fraction`, the runs still going are cancelled by incrementing the aggregate's scope epoch (§4.10). For a completion `timeout`, a timed transition `t_deadline` fires first: for every run with a token in a `running` place it fires that activity's timeout completion (its `t_timeout`, without the handler's subnet); then `t_join` cancels what is left by the epoch.

**Sequential runs.** `t_fork` also produces one token in a place `p_turn`, private to the aggregate. The first transition of the sequence net consumes it; the run's final transitions put it back (the end of the sequence, its cancellation, or the end of a handler). Only one run holds the turn at a time. The net does not fix the order, so verification covers every order; the engine picks one at runtime by `orderBy`. `t_join` also removes the turn token, and runs still waiting are dropped by the epoch.

Because `forEach` is evaluated only in `t_fork`, the number of runs is fixed per firing, and the net stays bounded as long as the sets it ranges over are finite.

### 4.6 Effects and concurrency

All effects of an instance are applied by its `t_complete` (or `t_timeout`), in one firing: the transition consumes each target token and produces it with the new values. Expressions are evaluated on the consumed tokens, so they see the state before the firing.

- **`SET`** produces `s[path := v]`. Two concurrent instances that set the same shared target race: the interleavings are different markings, which enlarges the state space and makes the outcome nondeterministic. The turn token orders the `t_complete` firings of `SEQUENTIAL` runs, so they never race.
- **`ADD`** produces `s[path := s.path ∪ v]`. Unions commute, so the final marking does not depend on the order in which concurrent instances fire, and verification tools can exploit it (partial-order reduction).

### 4.7 Hierarchy: `calls`, inputs and outputs

1. The calling activity's `t_start` evaluates `with` in the calling instance's scope and puts `(callerToken, inputs)` in the entry port. The subpage's entry transition creates the child's `Scopes` token (a new process instance id, every epoch 0, `people` from the calling instance's role assignments, `inputs` from the port plus defaults, `outputs` at their defaults) and the start token of the subpage. Expressions that read `process.<input>` use a test arc on that `Scopes` token.
2. Inside the subpage, effects on `process.*` update that `Scopes` token.
3. The subpage's end transition consumes its `Scopes` token and puts `(callerToken, outputs)` in the exit port.
4. The calling activity's `t_complete` consumes the exit-port token, binds `$output` to `outputs`, and applies the calling activity's effects.

Inputs travel in the token that hands control to the subpage, and outputs in the token that hands it back: no shared place is needed, and two calls of the same process (one per member) never mix their outputs.

### 4.8 Adaptive activities and late binding

An adaptive activity is a substitution transition with fixed port places. The exit port has the same colour as for `calls`: the caller token and the outputs record declared by the activity (or, with a `fallback`, by the fallback process). At runtime the engine generates a fragment, validates it (§3.8), compiles it to a CPN subpage, binds it to the substitution transition and lets the token in. The outer net never changes. Because every fragment and the fallback return the same outputs record, the effects of the adaptive activity compile once, ahead of time.

### 4.9 Agents

Agents are tokens in `Agents`; an activity's profiles are matched by a guard on `t_start`. An agent that can serve many instances at once is read with a test arc; an agent with a concurrency limit (engine configuration) is a resource place with that many tokens.

### 4.10 Jumps and epochs

A jump must not leave stale tokens in the scopes it leaves, and must not disturb those it does not. Each scope of §3.6.4 has an **epoch**, kept in the process instance's `Scopes` token; a run's epochs are keyed by the run. Every control token carries the epochs of the scopes enclosing its place, read when the token was produced.

- The jump transition increments the epoch of the jump's scope and produces a token in the entry place of the target with the new epochs.
- Every transition has a guard: for every scope `k` enclosing it, `token.epochs[k] == scope.epochs[k]`.
- So every token inside the jump's scope, in any nested block, becomes stale at once, while tokens outside it keep running. Stale tokens are removed by a generic garbage-collection transition; a stale token in a choice's `p_open` withdraws its `ChoiceInstance`.
- A jump to a `ParallelBlock` has the block's enclosing scope as its scope, so all the block's branches are cancelled before `t_split` fires again. A jump into an `IfBlock` or `ChoiceBlock` branch needs no special case: the target's entry place is an ordinary place, and the branch's exit is the block's exit.

This avoids writing one removal transition per place. A jump does not reset any state token.

### 4.11 Tooling and verification

- **CPN Tools** does not support changing a net while it runs. Execution needs a **dedicated engine** implementing CPN semantics plus late binding of subpages. CPN Tools (or similar) remains useful to **simulate and verify** the static parts, replacing adaptive activities with stubs or sampled fragments.
- **State-space size.** Every distinct value of the state multiplies the reachable markings. For verification, use small finite domains and abstract data at the level that matters for decisions (a score above or below a threshold, not the exact score).
- **Provided attributes** do not change during a run but are part of the initial marking. Verify over the combinations that matter (a group with and without a team leader), not over every enrolment.
- **Artifacts.** Only attributes that guards read go into `Artifacts` tokens. A model whose guards read no artifact attribute needs no `Artifacts` place; references in state can be abstracted to "set / not set" or a set size.
- **Properties to check**: soundness of each process and generated fragment, absence of deadlocks, liveness, boundedness. Control-flow soundness holds by construction for the block structure (§4.4); state-space exploration is needed for what blocks do not decide: guards that may never hold (prerequisites, `ensure`), resources and agents that may run out, handler jumps and `maxAttempts`, and the termination of adaptive activities.
- **Readability.** Keep control flow in arcs and places, and use colours for data only.
