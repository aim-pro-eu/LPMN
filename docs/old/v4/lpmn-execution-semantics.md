# LPMN Execution Semantics (draft 4)

Companion to the [LPMN Specification, draft 4](learning-process-language-spec-v4.md) ("spec" below). It describes how models execute: the runtime model of executing instances and the translation of every construct to Coloured Petri Nets. It is meant for engine and tool builders. Model authors do not need it.

**Status:** fourth working draft (4.1: `forEach` blocks; 4.2: `forEach` on an activity is a one-activity block; 4.3: clarifications and `exhausted`; 4.4: `exclusive` blocks; 4.5: open decisions settled, `repeat` blocks), Dec 2026. Draft 3 is [lpmn-execution-semantics.md](../v3/lpmn-execution-semantics.md). What changed is listed in [§3](#3-changes-from-draft-3).

---

## Contents

1. [Runtime model](#1-runtime-model)
2. [Mapping to Coloured Petri Nets](#2-mapping-to-coloured-petri-nets)
3. [Changes from draft 3](#3-changes-from-draft-3)

---

## 1. Runtime model

These classes describe **executing instances**. They are separate from the metamodel and correspond to CPN token colours or to engine-side records (§1.10).

### 1.1 Type conventions

```text
ID          = UUID
Timestamp   = instant (ISO 8601)
Duration    = duration (ISO 8601, e.g. PT45M)
Ref<X>      = reference by id to an X (definition or instance), not owned
X[]         = ordered list,  Set<X> = set,  Map<K,V> = map
X?          = optional

Value =                           // dynamic value, typed according to the StateSchema
    Null | Bool | Int | Real | String | Duration | Timestamp
  | EnumValue(type: String, literal: String)       // also role constants
  | RefValue(id: ID)                               // Human, Group, Artifact, model element
  | SetValue(Set<Value>)
  | RecordValue(Map<String, Value>)
```

`Value` holds user-defined attributes, whose types are known only from the `StateSchema`, the process interfaces and the artifact types. The validator guarantees they match their `AttributeDef`.

### 1.2 Processes and activities

```typescript
enum ProcessState   { CREATED, RUNNING, SUSPENDED, COMPLETED, FAILED, CANCELLED }
enum ActivityState  { READY, RUNNING, SUSPENDED, COMPLETED, FAILED, CANCELLED, SKIPPED }

class ProcessInstance {
  id: ID
  definition: Ref<ProcessDefinition>
  state: ProcessState
  parent: Ref<ActivityInstance>?          // null = root; otherwise the activity with calls or adaptive
  people: Map<Ref<Role>, Set<Ref<Human>>> // TRAINER, LEARNER and custom roles
  inputs: Map<String, Value>              // keys = interface.inputs; the caller's input, else the defaults; never written
  outputs: Map<String, Value>             // keys = interface.outputs; initialised to their defaults
  epochs: Map<ID, Int>                    // one per scope of the definition (§2.7); a jump increments its scope's
  context: Ref<Context>                   // shared with the root process
  startedAt: Timestamp?
  endedAt: Timestamp?
}

class ActivityInstance {
  id: ID
  activity: Ref<Activity>
  process: Ref<ProcessInstance>
  state: ActivityState
  epochs: Map<ID, Int>                    // the epochs of its enclosing scopes at creation time
  attempt: Int                            // = $attempt: ≥ 1, counted per activity within its run (spec §3.9)
  run: Ref<RunInstance>?                  // the innermost run it belongs to (forEach block, or the activity's own forEach)
  subject: Ref<Human>?                    // per-learner: the element of the enclosing run over people (learner)
  group: Ref<Group>?                      // per-group: the element of the enclosing run over groups (group)
  assignments: RoleAssignment[]
  agents: Ref<Agent>[]                    // one per AgentProfile in activity.agents
  childProcess: Ref<ProcessInstance>?     // for activities with calls or adaptive
  uses: Set<Ref<Artifact>>                // the value of activity.uses, evaluated at start
  outputs: Map<String, Value>             // keys = output names (own, called process's, or tool's)
  startedAt: Timestamp?
  endedAt: Timestamp?
}

class RoleAssignment {
  participant: Ref<Human>
  role: Ref<Role>
}
```

**People of a process.** The root process instance gets its `people` when it is started. A process instance run by an activity (`calls`, `adaptive`, or the `fallback` of an adaptive activity) gets, for each role, the participants of the activity instance's `assignments` with that role. `people(R)` reads `people[R]`, empty if the role is absent.

**Runs.** Every repetition over a set of people or groups is a `forEach` block. An activity with `forEach` is executed as the block it stands for: a `forEach` block whose sequence is that activity alone, with the activity's `forEach`, `concurrency` and `completion` (spec §3.4). There is one mechanism, **runs**:

```typescript
enum RunState { WAITING, RUNNING, COMPLETED, CANCELLED, SKIPPED }

class RunInstance {
  id: ID
  block: Ref<FlowNode>                    // the ForEachBlock, or the Activity whose forEach implies one
  process: Ref<ProcessInstance>
  parent: Ref<RunInstance>?               // null = the aggregate run; otherwise the aggregate it belongs to
  state: RunState
  subject: Ref<Human>?                    // per-learner: the element
  group: Ref<Group>?                      // per-group: the element
  startedAt: Timestamp?
  endedAt: Timestamp?
}
```

When the block is reached, an **aggregate run** (`parent = null`) is created. It carries the `CompletionCondition`:

1. `forEach` is evaluated once. The set of child runs is fixed from then on: people or groups added later do not get a run.
2. One **child run** is created per element, with `subject` (a person) or `group` (a group) set to it.
3. Each child run executes the block's sequence on its own. Every activity instance created inside it has `run` set to it and gets its `subject` or `group`, whether or not that element is among the instance's performers. An activity inside a per-group block with `forEach: "group.members"` gets both. Decisions and timers inside the run evaluate with the same `subject` or `group`. Each activity instance checks its prerequisites, resolves its performers and reserves its resources independently.

So an activity with `forEach` has one activity instance per child run, and the aggregate run plays the role that draft 4.1 gave to the aggregate activity instance.

A child run is `COMPLETED` when it reaches the end of its sequence, however its activity instances ended: normally, on timeout, or through a handler without `then` (spec §3.4, "what counts as completed"). `atLeast` and `fraction` count `COMPLETED` child runs; cancelled and skipped runs never count.

The aggregate run completes when every child run has completed, or when its `CompletionCondition` holds (`atLeast`, `fraction`, or `deadline` time since the aggregate started). What happens to the child runs still running depends on the condition. With `atLeast` or `fraction` they are `CANCELLED`, with every activity instance and called process inside them. With `deadline` they are stopped: each activity instance running in them completes as on a timeout (§1.6: outputs handed in so far, effects that read no missing output, artifacts produced; the activity's `onTimeout` does not run, and a called process is cancelled after its outputs are read), and the run ends as `COMPLETED` without running the rest of its sequence. A `forEach` that evaluates to the empty set completes the aggregate at once, unless `atLeast` is greater than zero.

**Sequential runs** (`concurrency: SEQUENTIAL`) are all created at once but start one at a time. The aggregate holds the turn: the engine gives it to one waiting run, in the order of `orderBy` (evaluated once per element when the aggregate is created, ascending, ties by element id), or by element id without it, and takes it back when that run ends, whether it completes, is cancelled, or ends through a handler (a handler's `do` runs within the turn). A run's activities check their prerequisites, resolve their performers and reserve their resources only once its turn has started. When the aggregate completes, the runs still waiting are set to `SKIPPED`. Runs are logged with `RUN_STARTED` and `RUN_ENDED`, which also give the order of the turns.

An activity outside any run has a single instance with no `run`, `subject` or `group`. A handler's `do` activity instance belongs to the run of the instance it handles, and gets its `subject` or `group`.

**Choices.** When the flow reaches an `exclusive` block, the engine evaluates `by` (with the run's `subject` or `group`, if any) and creates a `ChoiceInstance`, which the people in `by` see as a pending choice with the block's options:

```typescript
enum ChoiceState { OPEN, MADE, WITHDRAWN }

class ChoiceInstance {
  id: ID
  block: Ref<ExclusiveBlock>
  process: Ref<ProcessInstance>
  run: Ref<RunInstance>?                  // the innermost run, as for an ActivityInstance
  epochs: Map<ID, Int>                    // the epochs of its enclosing scopes at creation time
  choosers: Set<Ref<Human>>               // the value of by, evaluated once, when the block is reached
  state: ChoiceState
  option: Int?                            // index of the chosen branch, once MADE
  chosenBy: Ref<Human>?
  offeredAt: Timestamp
  chosenAt: Timestamp?
}
```

The first person in `choosers` to choose sets `option` and `chosenBy`; the choice is `MADE`, it is logged with `CHOICE_MADE`, and the chosen branch starts. Later attempts to choose are refused. A choice still `OPEN` when its scope is cancelled (a jump, `completion`, a timeout of the called process) becomes `WITHDRAWN`. If `choosers` is empty, the process instance fails. A jump to the block creates a new `ChoiceInstance`; a jump into one of its branches creates none. If the block has `after`, a choice still `OPEN` that long after `offeredAt` is `MADE` by the engine with the `default` option: `chosenBy` is `null`, and `CHOICE_MADE` is logged with no actor.

**Iterations.** A `repeat` block keeps an iteration count in the control token, starting at 1. At the end of each iteration the engine evaluates `until` (with the run's `subject` or `group`, if any). If it holds, or the count has reached `maxIterations`, the flow goes on after the block; otherwise the count is incremented, the sequence starts again, and `ITERATION_STARTED` is logged. Each iteration's activities are new `ActivityInstance`s, and the attempt counters of the iteration's handlers start again from zero. A jump that names the block restarts it at iteration 1.

**Update steps** (an activity with only effects) complete as soon as they start: the engine applies their effects and creates no assignments.

**Ending through a handler.** An activity instance that ends through `onPrerequisiteFailed` is set to `SKIPPED`, one that ends through `onError` to `FAILED`; a timed-out instance is `COMPLETED` (§1.6). If the handler's `then` names the activity itself, the flow comes back to it as a new `ActivityInstance` with `attempt` one higher. Attempts are counted per activity and per run: the counter is the run's (or, outside any run, the process instance's), so another learner's retries never use up this learner's attempts.

**Exhaustion.** Before running a handler, the engine compares the number of times it has already run for the activity in this run with `maxAttempts`. If the limit is reached, the handler is exhausted and is not run, and the event is logged with `HANDLER_EXHAUSTED`. With `exhausted: FAIL` the activity fails: its aggregate run and every other run of it are cancelled, and the process instance fails. With `exhausted: SKIP` the instance ends as described above, without `do`, and the flow goes on after the activity. With `exhausted: PROCEED` (prerequisites only) the instance starts as if its prerequisites held; the failed check stays in the log.

**Required outputs.** The performers' "done" is accepted only once every output whose type is not optional has been handed in. Missing optional outputs are `null`, and missing `Set<T>` outputs are empty. Only a timeout completes an instance with required outputs missing (§1.6).

**Outputs.** When an instance completes, `outputs` is filled from:

| Activity | `outputs` |
| --- | --- |
| plain | the values its performers or agents give for `activity.outputs` |
| `invokes` | the tool call's `output` |
| `calls` | the `outputs` of `childProcess` at the moment it completes |
| `adaptive` | the `outputs` of the last fragment instance, or of the `fallback` instance |

Then its effects are applied (§1.6). Runs have no outputs of their own: each activity instance in a run applies its own effects.

### 1.3 Participants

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
  activeAssignments: Int                  // ≤ the engine's concurrency limit for the profile, if any
}
```

The role is **not** an attribute of the participant. It exists only in `RoleAssignment`, per activity instance, and in `ProcessInstance.people`, per process instance. Custom roles are handled exactly like `TRAINER` and `LEARNER`: the engine gives them no behaviour beyond binding. Agents have no role: the engine assigns one available agent per declared profile and lists it in `ActivityInstance.agents`.

### 1.4 State: learner model, groups and context

```typescript
enum EEvidenceKind { SCORE, OBSERVATION, SELF_ASSESSMENT, PEER_ASSESSMENT, AGENT_ASSESSMENT }

class LearnerModel {
  learner: Ref<Human>
  mastery: Map<Ref<Competence>, MasteryValue>
  attributes: Map<String, Value>          // keys = learnerAttributes in the StateSchema
  version: Int
}

class MasteryValue {
  value: Real                             // [0, 1]
  confidence: Real?                       // [0, 1]
  updatedAt: Timestamp
  updatedBy: Ref<Participant>?            // null = engine
}

class Evidence {
  id: ID
  learner: Ref<Human>
  competence: Ref<Competence>
  value: Real                             // [0, 1]
  kind: EEvidenceKind
  source: Ref<ActivityInstance>
  producedBy: Ref<Participant>
  artifact: Ref<Artifact>?                // the artifact the evidence is about, if any
  timestamp: Timestamp
}

class Group {
  id: ID
  label: String?
  members: Set<Ref<Human>>
  attributes: Map<String, Value>          // keys = groupAttributes in the StateSchema
  formedBy: Ref<ActivityInstance>         // the activity whose output created it
  version: Int
}

class Context {
  id: ID
  rootProcess: Ref<ProcessInstance>
  attributes: Map<String, Value>          // keys = contextAttributes in the StateSchema
  version: Int
}
```

Mastery is **derived** from evidence: `MasteryValue` is the current value, and `Evidence` is the history that justifies it.

**Groups** are created when an activity instance completes with an output of type `Group` or `Set<Group>`. Each new `Group` gets the members and the attribute values given by the performers or agents that formed it; attributes they leave out get their `default`. Groups are referenced from state (`context.groups`, `group.challenger`) by id. A `Group` record is never deleted, even if no attribute refers to it any more.

**Provided attributes** (`AttributeDef.provided`, spec §3.7) are filled from the runtime's participant and course data (LMS, SSO, HR, enrolment):

| Scope | Filled when | If the runtime has no value |
| --- | --- | --- |
| learner | the person is added to the root process instance | `default`, else `null` if the type is optional, else the person cannot be added |
| context | the root process instance is started | `default`, else `null` if the type is optional, else the process cannot start |

After that, no effect and no agent may change them. Groups have no provided attributes, since the runtime does not create groups.

### 1.5 Artifacts

```typescript
class Artifact {
  id: ID
  type: Ref<ArtifactType>
  attributes: Map<String, Value>          // keys = type.attributes; the output's `set` values, the rest from the performers; fixed at creation
  authors: Set<Ref<Human>>                // the output's authors binding, else the performers of producedIn; empty for invokes
  agents: Ref<Agent>[]                    // the agents of producedIn
  producedIn: Ref<ActivityInstance>
  content: URI?                           // the engine-held content (text, file, card)
  createdAt: Timestamp
  previous: Ref<Artifact>?                // the artifact it revises: the output's set.previous; null otherwise
}
```

An artifact is created when an activity instance completes with an output whose type is an artifact type (or a set of one): one `Artifact` per produced value, before the instance's effects are applied, so that effects can store its reference. The attributes in the output's `set` are evaluated in the instance's scope, on the state before completion, and override what the performers entered. Artifacts are **immutable**: neither their attributes nor their content change after creation. Expressions see the built-in attributes `authors`, `activity` (from `producedIn.activity`), `createdAt` and `previous`, and the declared attributes. They never see `content`.

Artifacts are kept for the whole life of the root process instance, whether or not some state still refers to them, so the log and the evidence can always point to them.

### 1.6 Applying effects

When an activity instance completes normally (not through a handler), the engine, in one atomic step:

1. creates the artifacts and groups of its outputs (§1.4, §1.5);
2. evaluates the `value` or `append` expression of **every** effect on the state as it was before the step;
3. writes the targets in the order the effects are listed:
   - `value`: the target is replaced;
   - `append`: the evaluated element, or set of elements, is added to the target set; `null` adds nothing.

`learner.*` targets write the learner model of `subject`, and `group.*` targets the attributes of `group`.

`process.<name>` targets write `ProcessInstance.outputs` of the process the activity belongs to. Each write is logged as `STATE_UPDATED`.

An activity instance that ends through `onPrerequisiteFailed` or `onError` applies no effects and creates no artifacts. An instance that times out (`onTimeout`) completes: `outputs` holds what the performers handed in so far (each output can be handed in, and replaced, while the instance runs), the effects that read no missing output are applied as above, artifacts are created for the outputs present, and its status is `COMPLETED` with an `ACTIVITY_TIMED_OUT` log entry. A timed-out `calls` (or `adaptive`) instance cancels its process instance, whatever node it is at, and copies that instance's `outputs` as they are: `duration.max` of such an activity bounds the whole called process. The handler's `do` activity instance is a separate instance, which applies its own effects when it completes. Any other cancelled process instance keeps the outputs written so far, but they reach no one, since the calling activity does not complete.

### 1.7 Adaptation and remediation

```typescript
enum EFragmentStatus { GENERATED, VALID, INVALID, BOUND, DISCARDED }
enum ESeverity { ERROR, WARNING }
enum ERemediationState { RUNNING, COMPLETED, FAILED, ABANDONED }   // ABANDONED: the handler was exhausted


class GeneratedFragment {
  id: ID
  adaptiveInstance: Ref<ActivityInstance>
  iteration: Int                          // ≥ 1, ≤ spec.maxIterations
  process: ProcessDefinition              // owned, origin = GENERATED
  generatedBy: Ref<Agent>?                // the generator agent; null = engine default generator
  inputSnapshot: RecordValue              // the state the generator saw (reproducibility)
  validation: ValidationReport
  status: EFragmentStatus
  createdAt: Timestamp
}

class ValidationReport {
  valid: Bool
  issues: ValidationIssue[]
}

class ValidationIssue {
  rule: String                            // id of a validation rule ([spec](learning-process-language-spec-v4.md) §5)
  severity: ESeverity
  element: ID?
  message: String
}

class RemediationRecord {
  id: ID
  failedActivity: Ref<ActivityInstance>
  missing: Ref<Prerequisite>[]
  remediationInstance: Ref<ActivityInstance>
  attempt: Int                            // ≤ onPrerequisiteFailed.maxAttempts
  resolvedTarget: Ref<FlowNode>?          // where the flow re-entered; null = after the activity (no then)
  state: ERemediationState
  startedAt: Timestamp
  endedAt: Timestamp?
}
```

The `inputSnapshot` of a fragment includes the attributes (not the content) of the artifacts the generating instance `uses`.

### 1.8 Tools and resources

```typescript
enum EToolCallStatus { PENDING, SUCCEEDED, FAILED }

class ToolCall {                            // a call by an agent or by invokes
  id: ID
  tool: Ref<Tool>
  caller: Ref<Participant>
  activityInstance: Ref<ActivityInstance>
  input: RecordValue                      // matches tool.inputs
  output: RecordValue?                    // matches tool.outputs
  status: EToolCallStatus
  errorCode: String?                      // engine-defined
  startedAt: Timestamp
  endedAt: Timestamp?
}

class ResourceAllocation {                 // PhysicalResource only
  resource: Ref<PhysicalResource>
  activityInstance: Ref<ActivityInstance>   // one unit per instance
  from: Timestamp
  to: Timestamp?
}
```

### 1.9 Log

```typescript
enum ELogAction {
  PROCESS_STARTED, PROCESS_ENDED,
  ACTIVITY_STARTED, ACTIVITY_COMPLETED, ACTIVITY_TIMED_OUT, ACTIVITY_FAILED, ACTIVITY_CANCELLED,
  RUN_STARTED, RUN_ENDED,
  STATE_UPDATED, EVIDENCE_RECORDED,
  ARTIFACT_PRODUCED, GROUP_FORMED,
  PREREQUISITE_FAILED, REMEDIATION_STARTED, REENTRY, HANDLER_EXHAUSTED,
  FRAGMENT_GENERATED, FRAGMENT_BOUND,
  TOOL_CALLED, DECISION_TAKEN,               // DECISION_TAKEN: details = { branch: index, or ELSE, or NONE }
  CHOICE_OFFERED, CHOICE_MADE, CHOICE_WITHDRAWN, // details = { choice: ChoiceInstance id, option: index }; actor of CHOICE_MADE = chosenBy (null = default)
  ITERATION_STARTED, ITERATION_ENDED       // details = { block, iteration, until: true/false }
}

class LogEntry {
  id: ID
  timestamp: Timestamp
  actor: Ref<Participant>?                // null = engine
  action: ELogAction
  target: ID
  path: StatePath?                        // STATE_UPDATED only; any root, including process.*
  oldValue: Value?                        // STATE_UPDATED only
  newValue: Value?                        // STATE_UPDATED only
  details: RecordValue?                   // e.g. { op: APPEND, added: ... }
}
```

The values of provided attributes are logged once, with `STATE_UPDATED` and `actor = null`, when they are filled.

### 1.10 Tokens vs records

| Class | In the CPN |
| --- | --- |
| `ActivityInstance` (id, epochs, subject, group, attempt) | colour of control tokens |
| `ProcessInstance` (id, epochs, people, outputs) | token in place `Scopes`, one per process instance |
| `LearnerModel` | token in place `LearnerModel`, one per learner; provided attributes never change |
| `Group` (id, members, attributes) | token in place `Groups`, one per group |
| `Context` | token in place `Context` |
| `Agent` | token in place `Agents` |
| available `PhysicalResource` | tokens in resource places |
| `Artifact` (id, type, the attributes that guards read) | token in place `Artifacts`, one per artifact, only if some guard reads an artifact attribute |
| artifact content, `Evidence`, `ToolCall`, `GeneratedFragment`, `RemediationRecord`, `ChoiceInstance` (beyond the `choiceId` and `choosers` in the control token), `LogEntry` | **not tokens**: records kept by the engine |

The marking holds only what decides *what can happen next*. This keeps the state space small for verification. State refers to artifacts and groups by id; their tokens hold the attributes.

---

## 2. Mapping to Coloured Petri Nets

### 2.1 Background

- A transition is **enabled** when every input place holds enough tokens (AND semantics) and its guard is true. Firing is **atomic**: it consumes from all inputs and produces on all outputs in one step.
- An enabled transition *may* fire, but nothing forces it to. Guarantees that the process completes come from analysis (liveness, deadlock freedom), not from the firing rule.
- Tokens are created only by firing. Arrivals from the environment (e.g. human task completion) are modeled as transitions fired by external events.
- **Branching from a transition** (several output arcs) = all branches (AND). **Branching from a place** (several consuming transitions) = only one branch (choice).

### 2.2 Global places and colour sets

| Place | Colour | Tokens |
| --- | --- | --- |
| control places (per node, §2.4) | `ActivityInstance` subset: `(caseId, epochs, subject?, group?, attempt)` | one per active thread of control |
| `Scopes` | `(processInstanceId, epochs, people, outputs)` | one per process instance |
| `LearnerModel` | record derived from `StateSchema.learnerAttributes` + mastery | one per learner |
| `Groups` | `(groupId, members, record derived from StateSchema.groupAttributes)` | one per group |
| `Context` | record derived from `StateSchema.contextAttributes` | one per root process |
| `Artifacts` | `(artifactId, type, authors, decision-relevant attributes)` | one per artifact (if needed, §1.10) |
| `Agents` | `(agentId, profile, activeAssignments)` | one per agent |
| `Participants` | `(participantId, kind)` | one per human |
| `Choices` | `(choiceId, option, personId)` | one per choice made by a person, produced by the environment (§2.4) |
| resource places | `PhysicalResource` unit | `capacity` tokens |

**Do not put all state in a single token.** One token per learner, one per group, plus a separate context token lets different learners and groups progress concurrently. A single state token would serialise every transition that touches it.

Transitions that only read state use **test arcs** (input and output arc on the same place, putting the token back unchanged). Transitions that update state consume `s` and produce `f(s)` in the same atomic firing. `Artifacts` tokens are only ever produced and read (with test arcs), never updated.

### 2.3 Construct mapping

| Construct | CPN translation |
| --- | --- |
| Sequence, `parallel`, `decision` and `exclusive` blocks | composed from one-entry, one-exit nets (§2.4) |
| Plain `Activity` | `t_start` → place `running` → `t_complete`. Completion is an external event, with a guard that every required output has been handed in |
| Output `ensure` | guard of `t_complete`: every `ensure` holds. A second transition `t_ensure_failed`, with the negated guard, fires the `onError` handler (`ENSURE_FAILED`) and applies no effects |
| `Activity` with `invokes` | transition whose action calls the tool, stores its outputs and applies the activity's effects |
| `Activity` with `calls` | **substitution transition** + port/socket places (native CPN hierarchy); inputs passed through the entry port, outputs returned through the exit port (§2.9) |
| `Activity` with `adaptive` | substitution transition whose subpage is **bound at runtime** (§2.10) |
| `repeat` block | `t_enter` from `p_entry` to the sequence's entry place (iteration 1); at the sequence's exit, `t_again` (guard: `not until and n < maxIterations`) back to its entry with `n + 1`, and `t_done` (guard: `until or n == maxIterations`) to `p_exit` (§2.4) |
| `exclusive` with `after` | also a timed transition `t_default` from `p_open`, enabled `after` the token arrived, to the default option's branch |
| `forEach` block | fork evaluating `forEach` and producing one token per element, counting join evaluating the `CompletionCondition`, around the net of the block's sequence (§2.4, §2.5) |
| Activity with `forEach` | the `forEach` block it stands for, with the activity as its sequence (§2.5) |
| Activity without `forEach` | single token; the instance carries the set of its performers |
| Update step | one transition applying the effects |
| Role binding (any role) | guard on `t_start` reading `Participants` and the `Scopes` token |
| Declared agents (`agents`) | `t_start` takes one token per declared profile from `Agents` (or reads it with a test arc, §2.8) |
| `Prerequisite` check | two transitions with complementary guards |
| Handler `then` naming a node (jump) | transition to the target's entry place + cancellation of the jump's scope via epochs (§2.7) |
| Handler without `then` | the handler's subnet (after its `do`, if any) ends in the activity's exit place, so the flow goes on after the activity |
| `Effect` with `value` / `append` | `t_complete` consumes the target's token (`LearnerModel`, `Groups`, `Context` or `Scopes`) and produces it updated (§2.6) |
| Output of an artifact type | `t_complete` produces a token in `Artifacts` (if needed) and the engine creates the record |
| Output of type `Group` / `Set<Group>` | `t_complete` produces one token per new group in `Groups` |
| Provided attribute | part of the initial marking; no arc ever writes it |
| `uses` | not in the net: the engine shows the artifacts to the performers; guards that read artifact attributes use test arcs on `Artifacts` |
| `TOOL` resource used by people, tool calls by agents | not in the net: they change no state; agents' calls are kept as `ToolCall` records |
| `PhysicalResource` | resource place with `capacity` tokens; one is consumed when an instance starts and returned when it ends |
| `TimerEvent` | timed transition (timed CPN) between its entry and exit places |
| `onTimeout` | timed transition `t_timeout` on `running` (for `calls`, on the substitution transition: firing it increments the epoch of the subpage's body scope, which cancels every token inside, and reads the `Scopes` token's outputs), enabled after `duration.max`; like `t_complete`, it applies the effects (those that read no missing output) and produces the artifacts, then puts the token in the handler's subnet instead of the output place |
| `onError` | transition from `running` fired by the error, then the handler |
| Handler attempts and `exhausted` | the control token carries, for each handler of the activity, how many times it has run in this run (`handled[h]`), next to `attempt`. The handler's first transition has the guard `handled[h] < maxAttempts` and increments `handled[h]`; a twin transition with the negated guard goes to a failure place (`FAIL`, which cancels the activity's aggregate scope), to the activity's exit place (`SKIP`), or on to `t_start` (`PROCEED`). A retry arc back to the activity produces the token with `attempt + 1`. The counters live in the control token, so each run counts its own attempts |
| Empty handler (no `do`, no `then`) | the handler's subnet is a single transition to the activity's exit place |

### 2.4 Sequences and blocks

The translation is **compositional**. Every node becomes a net with one entry place and one exit place, and every block is built from the nets of its branches:

| Construct | Net |
| --- | --- |
| node (activity, timer) | its own net (§2.3), from `p_entry` to `p_exit` |
| sequence `[n1, ..., nk]` | the nets of `n1` … `nk` chained: the exit place of `n(i)` is the entry place of `n(i+1)`. An empty sequence is a single place, both entry and exit |
| `parallel: [b1, ..., bk]` | `t_split` consumes from `p_entry` and produces one token in the entry place of every branch; `t_join` consumes one token from the exit place of every branch and produces one in `p_exit`. Each branch is a scope with its own epoch (§2.7) |
| `decision: [...]` | one guarded transition per branch from `p_entry` to the branch's entry place (below). Every branch's exit place is the block's `p_exit`, so no join transition is needed |
| `exclusive: [...]` | `t_offer` from `p_entry` to a place `p_open`, evaluating `by`; one transition `t_choose_k` per option from `p_open` to the branch's entry place, each also consuming a matching token from `Choices` (below). Every branch's exit place is the block's `p_exit` |
| `forEach` block | `t_fork` from `p_entry` to the entry place of the sequence's net, one token per element with `subject` or `group` set; `t_join` from its exit place to `p_exit` (§2.5). Each run is a scope (§2.7) |
| process | the net of its `sequence`; the subpage's entry and exit transitions (§2.9) produce into its first place and consume from its last |

```text
parallel:   p_entry ──► t_split ──► [branch 1] ──► t_join ──► p_exit
                            └─────► [branch 2] ──────┘

decision:   p_entry ──► t_1    ──► [branch 1] ──┐
                   ├──► t_2    ──► [branch 2] ──┼──► p_exit
                   └──► t_else ──► [else]     ──┘

repeat:     p_entry ──► t_enter ──► [sequence] ──► p_end ──► t_done ──► p_exit
                              ▲                        │
                              └─────── t_again ◄───────┘   (n + 1)

exclusive:  p_entry ──► t_offer ──► p_open ──► t_choose_1 ──► [option 1] ──┐
                                        └────► t_choose_2 ──► [option 2] ──┴──► p_exit
                                  Choices ──┘ (one token, consumed by the t_choose_k it matches)
```

**Decisions.** Number the branches with `if` 1…n in the order written. Branch *i* fires only if its condition is true **and all preceding ones are false**; `t_else` belongs to the `else` branch, or, if there is none, goes straight from `p_entry` to `p_exit`:

```text
guard(t_i)    = c_i and not c_1 and ... and not c_(i-1)
guard(t_else) = not c_1 and ... and not c_n
```

The guards are mutually exclusive and together exhaustive by construction, so exactly one transition is enabled whenever `p_entry` holds a token. This gives a deterministic XOR that never deadlocks: the missing `else` behaves as `{ else: [] }`. Each guard reads state with test arcs; it fires once, so the decision is taken on the state at that moment. The firing is logged with `DECISION_TAKEN`.

**Exclusive blocks.** This is the *deferred choice* of workflow patterns: the branches compete for the token in `p_open`, and the environment, not a guard on the state, decides which transition fires. `t_offer` creates the `ChoiceInstance` and puts in `p_open` a control token carrying its `choiceId` and the set of `choosers`. When a person chooses, the engine produces `(choiceId, k, personId)` in `Choices`. Only `t_choose_k` can consume it, with the guard `personId ∈ choosers` and the epoch guard (§2.7); its firing consumes the token in `p_open`, so the other options are disabled at once and a second choice finds nothing to match. The firing is logged with `CHOICE_MADE`. Tokens in `Choices` that match no open choice are discarded by the engine.

For **verification**, leave out the `Choices` place: every `t_choose_k` is then enabled as soon as `p_open` is marked, so the state space contains every option. An exclusive block is sound like a decision, provided someone eventually chooses: a choice nobody makes is a marking that waits forever in `p_open`, like an activity whose performers never finish. With `after`, `t_default` removes that marking, so the block always ends.

**Repeat blocks.** `t_again` and `t_done` have complementary guards on `until` and the count `n`, like a decision's guards, so exactly one fires at the end of each iteration. Because `n` is bounded by `maxIterations`, the loop adds at most `maxIterations` copies of the sequence's markings to the state space, and the block always ends if its sequence does. `t_again` increments the epoch of the block's scope (§2.7), so nothing left over from one iteration (e.g. a stale handler token) acts in the next.

**Priorities (alternative).** CPN Tools supports transition priorities: a lower-priority `t_else` fires only if no higher-priority transition is enabled. This is convenient when negating a condition is awkward, but priorities change the semantics and weaken some classical analyses. Complementary guards are preferred when formal verification matters.

**Soundness by construction.** Without handlers, the net of a process is a block-structured workflow net: from one token in its first place it always reaches exactly one token in its last place, provided every activity net does (that is, every activity eventually completes or is handled). Handlers' jumps are the only arcs that leave the structure; the epoch technique (§2.7) keeps them clean.

### 2.5 `forEach` blocks (and activities with `forEach`)

An activity with `forEach` is translated as the block it stands for (§1.2): a `forEach` block whose sequence is that activity. There is one construction:

```text
p_in ──► t_fork ──► p_run (one token per element) ──► [sequence net] ──► p_done ──► t_join ──► p_out
           │                                                                  ▲
           └──────────────► p_agg (aggregate: expected set, count) ───────────┘
```

- `t_fork` reads the state its `forEach` needs (test arcs on `Scopes`, `LearnerModel`, `Groups`, `Context`), evaluates it, and produces one control token per element, with `subject` or `group` set, plus one aggregate token holding the set of elements and a completed count.
- The sequence net is the net of the block's sequence (§2.4). For an activity with `forEach`, that is the ordinary activity net (prerequisite check, `t_start`, `running`, `t_complete`). Every transition inside it, decision guards included, uses `subject` or `group` from the token to select the right `LearnerModel` or `Groups` token: `learner` and `group` are bindings of the arc variables, not separate places. The runs of one block share the net and are told apart by their tokens' colour.
- `t_join` fires when every run is done, or when the aggregate's `CompletionCondition` holds. For `atLeast` and `fraction`, when it fires, the runs still going are cancelled by incrementing the aggregate's scope epoch, as in §2.7. For `deadline`, a timed transition `t_deadline` fires first: for every run with a token in a `running` place it fires that activity's timeout completion (the `t_timeout` of §2.3, without the handler's subnet), and then `t_join` cancels what is left by the epoch.

**Sequential runs.** `t_fork` also produces one token in a place `p_turn`, private to the aggregate. The first transition of the sequence net consumes it (for a single activity, its prerequisite check). The run's final transitions put it back: the end of the sequence, its cancellation, or the end of a handler. Only one run holds the turn at a time. The net does not fix the order, so verification covers every order of the turns; the engine picks one at runtime. `t_join` also removes the turn token, and the runs still waiting are dropped by the aggregate's scope epoch.

Because `forEach` is evaluated only in `t_fork`, the number of runs is fixed per firing, and the net stays bounded as long as the sets it ranges over are finite.

### 2.6 Effects and concurrency

All effects of an instance are applied by its `t_complete`, in one firing (§1.6): the transition consumes each target token (`LearnerModel` of `subject`, the `Groups` token of `group`, `Context`, or the `Scopes` token of the process) and produces it with the new values. Expressions are evaluated on the consumed tokens, so they see the state before the firing.

- **`value` (set)** produces `s[path := v]`. Two concurrent instances that set the same shared target (a `context.*` attribute, a process output) race: the result depends on which `t_complete` fires last. The interleavings are different markings, which enlarges the state space and makes the outcome nondeterministic. The validator warns about it, and forbids it for process outputs (spec §5). The runs of a `SEQUENTIAL` block (or activity) never race: the turn token orders their `t_complete` firings.
- **`append`** produces `s[path := s.path ∪ v]`. Unions commute, so the final marking does not depend on the order in which concurrent instances fire. Verification tools can exploit this (partial-order reduction): ten learners appending to `context.board` do not multiply the state space by the orders in which they finish.


### 2.7 Remediation and jumps (epochs)

A handler's jump to its `then` node must not leave stale tokens in the branches it leaves, and must not disturb the branches it does not leave. Blocks give every jump a well-defined **scope**, and the **epoch technique** cancels exactly that scope.

**Scopes.** The scopes of a process definition are its body (the `sequence`), every branch of every `parallel` block, and every `forEach` block (including the one an activity with `forEach` stands for), as one scope for the aggregate and one per run, and every `repeat` block. A run's epochs are keyed by the run, so a jump inside one run (validation keeps it inside its block, spec §5) cancels only that run's tokens. They nest like the blocks. Each scope has an epoch, kept in the process instance's `Scopes` token (`epochs`); every control token carries the epochs of the scopes that enclose its place, read when the token was produced.

**The scope of a jump** from activity `a` to node `t` is the innermost scope that contains both `a` and `t`: the innermost `parallel` branch containing both, or else the process body. The validation rules (spec §5) guarantee that it contains every `parallel` block the jump leaves: `t` is never inside a branch that does not also contain `a`.

- the jump transition increments the epoch of its scope, and produces a token in the entry place of `t` with the new epochs
- every transition has a guard: for every scope `k` enclosing it, `token.epochs[k] == scope.epochs[k]`
- so every token inside the jump's scope, in any branch of any block nested in it, becomes stale at once, while tokens outside the scope (other branches of an enclosing `parallel` block) keep running
- tokens with an old epoch are removed by a generic garbage-collection transition

A jump whose target is the `parallel` block itself has that block's enclosing scope as its scope, so all the block's branches are cancelled before `t_split` fires again. A jump into a `decision` or `exclusive` branch needs no special case: the target's entry place is an ordinary place, and the branch's exit place is the block's exit. A jump that cancels a scope with a token in an `exclusive` block's `p_open` withdraws its `ChoiceInstance` (`CHOICE_WITHDRAWN`); the stale token is collected like any other.

This avoids writing one removal transition per place. A jump does not reset the process's outputs: what was written before the jump stays.

### 2.8 Agents

- agents are tokens in `Agents`, and an activity's declared profiles are matched by a guard on `t_start`
- an agent that can serve many learners in parallel is read with a test arc. An agent with a concurrency limit (engine configuration, not part of the model) is a resource place with that many tokens

### 2.9 Hierarchy, process inputs and outputs

An activity with `calls` is a substitution transition with an entry port and an exit port.

1. The calling activity's start transition evaluates its `input` in the calling instance's scope and puts `(callerToken, inputs)` in the entry port. The entry transition of the subpage creates the child's `Scopes` token: a new process instance id, every scope epoch 0, `people` built from the calling instance's role assignments, `inputs` from the entry port (defaults for those not given), and `outputs` set to the interface defaults. It produces the start token of the subpage. Guards and expressions that read `process.<input>` use a test arc on that `Scopes` token.
2. Inside the subpage, effects on `process.*` update that `Scopes` token (§2.6).
3. The subpage's end transition consumes its `Scopes` token and puts `(callerToken, outputs)` in the exit port.
4. The calling activity's `t_complete` consumes the exit-port token, binds `$output` to `outputs`, and applies the calling activity's effects.

So inputs travel in the token that hands control to the subpage, and outputs flow back in the same token that hands control back: no shared place is needed, and two calls of the same process (e.g. one per learner in an activity with `forEach`) never mix their outputs.

### 2.10 Adaptive activities and late binding

An adaptive activity is a substitution transition with fixed port places (single entry, single exit). The exit port has the same colour as for `calls`: the caller token and the outputs record declared by the adaptive activity. At runtime the engine:

1. generates a fragment in the language
2. validates it ([spec](learning-process-language-spec-v4.md) §3.10), including that its interface declares the activity's outputs
3. compiles it to a CPN subpage
4. binds it to the substitution transition and lets the token in

The outer net never changes, and only the subpage content is decided at runtime. Because every fragment and the `fallback` process return the same outputs record, the effects of the adaptive activity compile once, ahead of time.

### 2.11 Tooling and verification

- **CPN Tools** does not support modifying the net at runtime. For real execution you need a **dedicated engine** implementing CPN semantics plus late binding of subpages. CPN Tools (or similar) is still useful to **simulate and verify** the static parts, replacing adaptive activities with stubs or sampled generations.
- **State-space size.** Every distinct value of the state multiplies the reachable markings. Unbounded counters, strings and reals make the space infinite. For verification, use small finite domains and abstract the data at the level that matters for decisions (e.g. "score above/below threshold" instead of the exact score).
- **Provided attributes** do not change during a run, but they are part of the initial marking. Verify over the combinations that matter for decisions (e.g. a group with and without a team leader), not over every possible enrolment.
- **Artifacts.** Only the attributes that guards read go into `Artifacts` tokens, abstracted like other data. Content never does. A model whose guards read no artifact attribute needs no `Artifacts` place at all; references in state can then be abstracted to "set / not set" (or a set size).
- **Properties to check**: soundness of each process definition and generated fragment, absence of deadlocks, liveness, boundedness. Control-flow soundness holds by construction for the block structure (§2.4), so state-space exploration is needed for what blocks do not decide: guards that may never hold (prerequisites, `ensure`), resources and agents that may run out, handlers' jumps and `maxAttempts`, and the termination of adaptive activities.
- **Readability.** Keep control flow in arcs and places, and use colours for data only.

---

## 3. Changes from draft 3

The changes from draft 2 to draft 3 are in [draft 3, §3](../v3/lpmn-execution-semantics.md#3-changes-from-draft-2).

| Spec change | Here |
| --- | --- |
| Structured blocks (spec Appendix B, step 1) | compositional translation of sequences, `parallel` and `decision` blocks with one entry and one exit place each; soundness of the control flow by construction (§2.4, §2.11). Rows for sequence flows and gateway splits and joins removed from §2.3 |
| Optional `else` (step 2) | `t_else` goes straight to the exit place when there is no `else`; the guards are exhaustive by construction (§2.4) |
| Optional `then` (step 3) | a handler without `then` ends in the activity's exit place (§2.3); `RemediationRecord.resolvedTarget` is `null` then (§1.7) |
| Jumps and blocks (step 4) | **epochs per scope** instead of one per process: the process body, every `parallel` branch and every `forEach` aggregate; a jump increments the epoch of the innermost scope containing its activity and its target (§1.2, §2.2, §2.7). In draft 3 a jump within one parallel branch also made the sibling branches' tokens stale |
| `forEach` blocks (step 6, draft 4.1) | `RunInstance`, `ActivityInstance.run`, `RUN_STARTED`/`RUN_ENDED` (§1.2, §1.9); fork and join around the sequence's net (§2.3, §2.4, §2.5); one scope per run (§2.7) |
| `forEach` on an activity is a one-activity block (step 7, draft 4.2) | one mechanism, runs: the aggregate and child `ActivityInstance`s and `ActivityInstance.parent` are gone; an activity with `forEach` has one aggregate run and one activity instance per child run (§1.2); one fork and join construction (§2.3, §2.5) and one kind of scope (§2.7) |
| Clarifications and `exhausted` (step 8, draft 4.3) | runs count as completed when they reach their end (§1.2); handled instances' states, attempts per run, `HANDLER_EXHAUSTED`, required outputs (§1.2, §1.9); guards for attempts and `exhausted`, empty handlers, the required-output guard on `t_complete` (§2.3) |
| `exclusive` blocks (step 9, draft 4.4) | `ChoiceInstance`, `CHOICE_OFFERED`/`CHOICE_MADE`/`CHOICE_WITHDRAWN` (§1.2, §1.9); the `Choices` place and the deferred-choice net (§2.2, §2.3, §2.4); withdrawal on a jump (§2.7) |
| Open decisions settled (step 10, draft 4.5) | `Artifact.previous` (§1.5); `orderBy` gives the order of sequential turns (§1.2); at a `deadline`, running runs stop as on a timeout instead of being cancelled (§1.2, §2.5); `repeat` blocks: iteration count in the control token, `ITERATION_STARTED`/`ITERATION_ENDED`, `t_again`/`t_done`, one scope per block (§1.2, §1.9, §2.3, §2.4, §2.7); the choice timeout `t_default` (§1.2, §2.3, §2.4) |
| Other | `GATEWAY_DECIDED` renamed `DECISION_TAKEN`, with the branch taken (§1.9) |
