# LPMN Execution Semantics (draft 2)

Companion to the [LPMN Specification, draft 2](learning-process-language-spec-v2.md) ("spec" below). It describes how models execute: the runtime model of executing instances and the translation of every construct to Coloured Petri Nets. It is meant for engine and tool builders. Model authors do not need it.

**Status:** second working draft, Dec 2026. Content moved unchanged from §4–§5 of draft 1, except for section numbers and cross-references.

---

## Contents

1. [Runtime model](#1-runtime-model)
2. [Mapping to Coloured Petri Nets](#2-mapping-to-coloured-petri-nets)

---

## 1. Runtime model

These classes describe **executing instances**. They are separate from the metamodel and correspond to CPN token colours or to engine-side records (§1.8).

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
  | EnumValue(type: String, literal: String)
  | RefValue(id: ID)
  | ListValue(Value[]) | SetValue(Set<Value>)
  | RecordValue(Map<String, Value>)
```

`Value` holds user-defined attributes, whose types are known only from the `StateSchema`. The validator guarantees they match their `AttributeDef`.

### 1.2 Processes and activities

```typescript
enum ProcessState   { CREATED, RUNNING, SUSPENDED, COMPLETED, FAILED, CANCELLED }
enum ActivityState  { READY, RUNNING, SUSPENDED, COMPLETED, FAILED, CANCELLED, SKIPPED }

class ProcessInstance {
  id: ID
  definition: Ref<ProcessDefinition>
  state: ProcessState
  parent: Ref<ActivityInstance>?          // null = root; otherwise the activity with calls or adaptive
  trainers: Set<Ref<Human>>
  learners: Set<Ref<Human>>
  epoch: Int                              // incremented at every jump / scope cancellation
  context: Ref<Context>                   // shared with the root process
  startedAt: Timestamp?
  endedAt: Timestamp?
}

class ActivityInstance {
  id: ID
  activity: Ref<Activity>
  process: Ref<ProcessInstance>
  state: ActivityState
  epoch: Int                              // scope epoch at creation time
  attempt: Int                            // ≥ 1, grows with each retry after remediation
  parent: Ref<ActivityInstance>?          // children of PER_PARTICIPANT / PER_GROUP
  subject: Ref<Human>?                    // the learner this instance refers to ($self)
  group: Ref<Group>?                      // the group, for PER_GROUP
  assignments: RoleAssignment[]
  agents: Ref<Agent>[]                    // one per AgentProfile in activity.agents
  childProcess: Ref<ProcessInstance>?     // for activities with calls or adaptive
  outputs: Map<String, Value>             // keys = output names
  startedAt: Timestamp?
  endedAt: Timestamp?
}

class RoleAssignment {
  participant: Ref<Human>
  role: ERole
}
```

**Multi-instance activities** have one **aggregate instance** (`parent = null`) that carries the `CompletionCondition`, plus one **child instance** per participant or group (`parent` set, `subject` or `group` filled). The aggregate completes when the condition holds.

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

The role is **not** an attribute of the participant. It exists only in `RoleAssignment`, per activity instance. Agents have no role: the engine assigns one available agent per declared profile and lists it in `ActivityInstance.agents`.

### 1.4 State: learner model and context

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
  artifact: URI?
  timestamp: Timestamp
}

class Context {
  id: ID
  rootProcess: Ref<ProcessInstance>
  attributes: Map<String, Value>          // keys = contextAttributes in the StateSchema
  groups: Set<Ref<Group>>
  version: Int
}

class Group {
  id: ID
  label: String?
  members: Set<Ref<Human>>
  formedBy: Ref<ActivityInstance>         // the GROUP_FORMATION task
}
```

Mastery is **derived** from evidence: `MasteryValue` is the current value, and `Evidence` is the history that justifies it.

### 1.5 Adaptation and remediation

```typescript
enum EFragmentStatus { GENERATED, VALID, INVALID, BOUND, DISCARDED }
enum ESeverity { ERROR, WARNING }
enum ERemediationState { RUNNING, COMPLETED, FAILED, ABANDONED }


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
  rule: String                            // id of a well-formedness rule ([spec](learning-process-language-spec-v2.md) §5)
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
  resolvedTarget: Ref<FlowNode>?          // where the flow re-entered
  state: ERemediationState
  startedAt: Timestamp
  endedAt: Timestamp?
}
```

### 1.6 Messages, tools, resources

```typescript
enum EToolCallStatus { PENDING, SUCCEEDED, FAILED }

class Message {                             // instance of a MessageFlow
  id: ID
  flow: Ref<MessageFlow>
  from: Ref<Participant>
  to: Set<Ref<Participant>>
  payload: Value
  sentAt: Timestamp
  consumedAt: Timestamp?
}

class ToolCall {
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

### 1.7 Log

```typescript
enum ELogAction {
  PROCESS_STARTED, PROCESS_ENDED,
  ACTIVITY_STARTED, ACTIVITY_COMPLETED, ACTIVITY_FAILED, ACTIVITY_CANCELLED,
  STATE_UPDATED, EVIDENCE_RECORDED,
  PREREQUISITE_FAILED, REMEDIATION_STARTED, REENTRY,
  FRAGMENT_GENERATED, FRAGMENT_BOUND,
  TOOL_CALLED, MESSAGE_SENT, GATEWAY_DECIDED
}

class LogEntry {
  id: ID
  timestamp: Timestamp
  actor: Ref<Participant>?                // null = engine
  action: ELogAction
  target: ID
  path: StatePath?                        // STATE_UPDATED only
  oldValue: Value?                        // STATE_UPDATED only
  newValue: Value?                        // STATE_UPDATED only
  details: RecordValue?
}
```

### 1.8 Tokens vs records

| Class | In the CPN |
| --- | --- |
| `ActivityInstance` (id, epoch, subject, group, attempt) | colour of control tokens |
| `LearnerModel` | token in place `LearnerModel`, one per learner |
| `Context` | token in place `Context` |
| `Agent` | token in place `Agents` |
| `Message` | token in message-flow places |
| available `PhysicalResource` | tokens in resource places |
| `Evidence`, `ToolCall`, `GeneratedFragment`, `RemediationRecord`, `LogEntry` | **not tokens**: records kept by the engine |

The marking holds only what decides *what can happen next*. This keeps the state space small for verification.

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
| control places (per flow node) | `ActivityInstance` subset: `(caseId, epoch, subject?, group?, attempt)` | one per active thread of control |
| `LearnerModel` | record derived from `StateSchema.learnerAttributes` + mastery | one per learner |
| `Context` | record derived from `StateSchema.contextAttributes` | one per root process |
| `Agents` | `(agentId, profile, activeAssignments)` | one per agent |
| `Participants` | `(participantId, kind)` | one per human |
| message places | `Message` payload | one per message in transit |
| resource places | `PhysicalResource` unit | `capacity` tokens |

**Do not put all state in a single token.** One token per learner plus a separate context token lets different learners progress concurrently. A single state token would serialise every transition that touches it.

Transitions that only read state use **test arcs** (input and output arc on the same place, putting the token back unchanged). Transitions that update state consume `s` and produce `f(s)` in the same atomic firing.

### 2.3 Construct mapping

| Construct | CPN translation |
| --- | --- |
| Sequence flow | place between the two nodes |
| Plain `Activity` | `t_start` → place `running` → `t_complete`. Completion is an external event |
| `Activity` with `invokes` | transition whose action calls the tool, stores its outputs and applies the activity's effects |
| `Activity` with `calls` | **substitution transition** + port/socket places (native CPN hierarchy) |
| `Activity` with `adaptive` | substitution transition whose subpage is **bound at runtime** (§2.7) |
| `PER_PARTICIPANT` / `PER_GROUP` | fork producing one token per participant/group, counting join evaluating the `CompletionCondition` |
| `SHARED` | single token carrying the set of participants |
| Role binding | guard on `t_start` reading `Participants` |
| Declared agents (`agents`) | `t_start` takes one token per declared profile from `Agents` (or reads it with a test arc, §2.6) |
| `ParallelGateway` split | transition with several output places |
| `ParallelGateway` join | transition with several input places |
| `DecisionGateway` split | guarded transitions (§2.4) |
| `DecisionGateway` join | single merge place |
| `MessageFlow` | place between the lanes |
| `Prerequisite` check | two transitions with complementary guards |
| Remediation re-entry | transition to the target place + scope cancellation via epochs (§2.5) |
| Tool use during an activity (`tools`) | not in the net: it changes no state and is kept as a `ToolCall` record |
| `PhysicalResource` | resource place with `capacity` tokens; one is consumed when an instance starts and returned when it ends |
| `TimerEvent` | timed transition (timed CPN) |
| `onTimeout` | timed transition on `running`, enabled after `duration.max`; it cancels the activity and fires the handler |
| `onError` | transition from `running` fired by the error, then the handler |

### 2.4 Decision gateways

With a single input place `p_in` holding the token, one transition per branch. Branch *i* fires only if its condition is true **and all preceding ones are false**:

```text
guard(t_i)       = c_i and not c_1 and ... and not c_(i-1)
guard(t_default) = not c_1 and ... and not c_n
```

The guards are mutually exclusive by construction, so exactly one transition is enabled in every marking. This gives a deterministic XOR.

**Exhaustiveness.** If no guard is true, the token stays in `p_in` forever (silent deadlock). The mandatory default flow prevents this.

**Priorities (alternative).** CPN Tools supports transition priorities: a lower-priority `t_default` fires only if no higher-priority transition is enabled. This is convenient when negating a condition is awkward, but priorities change the semantics and weaken some classical analyses. Complementary guards are preferred when formal verification matters.

### 2.5 Remediation and jumps (epochs)

A handler's jump to its `then` node must not leave stale tokens in concurrent branches of the same scope. The **epoch technique** handles this:

- every control token carries the scope's `epoch`
- the re-entry transition increments the scope epoch (in the scope's control record) and produces a token in the target place with the new epoch
- every transition in the scope has a guard `token.epoch == scope.epoch`
- tokens with an old epoch are removed by a generic garbage-collection transition

This avoids writing one removal transition per place. Well-formedness rules ([spec](learning-process-language-spec-v2.md) §5) keep the target in the same process definition and outside parallel branches the jump does not start from, so a jump never needs tokens from branches it did not cancel.

### 2.6 Agents

- agents are tokens in `Agents`, and an activity's declared profiles are matched by a guard on `t_start`
- an agent that can serve many learners in parallel is read with a test arc. An agent with a concurrency limit (engine configuration, not part of the model) is a resource place with that many tokens

### 2.7 Adaptive activities and late binding

An adaptive activity is a substitution transition with fixed port places (single entry, single exit). At runtime the engine:

1. generates a fragment in the language
2. validates it ([spec](learning-process-language-spec-v2.md) §3.9)
3. compiles it to a CPN subpage
4. binds it to the substitution transition and lets the token in

The outer net never changes, and only the subpage content is decided at runtime.

### 2.8 Tooling and verification

- **CPN Tools** does not support modifying the net at runtime. For real execution you need a **dedicated engine** implementing CPN semantics plus late binding of subpages. CPN Tools (or similar) is still useful to **simulate and verify** the static parts, replacing adaptive activities with stubs or sampled generations.
- **State-space size.** Every distinct value of the state multiplies the reachable markings. Unbounded counters, strings and reals make the space infinite. For verification, use small finite domains and abstract the data at the level that matters for decisions (e.g. "score above/below threshold" instead of the exact score).
- **Properties to check**: soundness of each process definition and generated fragment, absence of deadlocks, liveness, boundedness.
- **Readability.** Keep control flow in arcs and places, and use colours for data only.
