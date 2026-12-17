# LPMN Execution Semantics (draft 3)

Companion to the [LPMN Specification, draft 3](learning-process-language-spec-v3.md) ("spec" below). It describes how models execute: the runtime model of executing instances and the translation of every construct to Coloured Petri Nets. It is meant for engine and tool builders. Model authors do not need it.

**Status:** third working draft, Dec 2026. Draft 2 is [lpmn-execution-semantics.md](../v2/lpmn-execution-semantics.md). What changed is listed in [§3](#3-changes-from-draft-2).

---

## Contents

1. [Runtime model](#1-runtime-model)
2. [Mapping to Coloured Petri Nets](#2-mapping-to-coloured-petri-nets)
3. [Changes from draft 2](#3-changes-from-draft-2)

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
  parent: Ref<ActivityInstance>?          // children of an activity with forEach
  subject: Ref<Human>?                    // per-learner: the forEach element (learner)
  group: Ref<Group>?                      // per-group: the forEach element (group)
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

**Activities with `forEach`** have one **aggregate instance** (`parent = null`) that carries the `CompletionCondition`, plus one **child instance** per element of `forEach`. When the aggregate starts:

1. `forEach` is evaluated once. The set of children is fixed from then on: people or groups added later do not get an instance.
2. One child is created per element, with `subject` (a person) or `group` (a group) set to it, whether or not that element is among the child's performers.
3. Each child checks its prerequisites, resolves its performers and reserves its resources independently.

The aggregate completes when every child has completed, or when its `CompletionCondition` holds (`atLeast`, `fraction`, or `deadline` time since the aggregate started). Children still running at that moment are cancelled. A `forEach` that evaluates to the empty set completes the aggregate at once, unless `atLeast` is greater than zero.

**Sequential activities** (`concurrency: SEQUENTIAL`) create all children at once but start one at a time. The aggregate holds the turn: the engine gives it to one waiting child (by default the one with the lowest element id), and takes it back when that child ends, whether it completes, is cancelled, or ends through a handler (a handler's `do` runs within the turn). A child checks its prerequisites, resolves its performers and reserves its resources only when its turn starts. When the aggregate completes, the children still waiting are set to `SKIPPED`. The order of the turns is logged with `ACTIVITY_STARTED`.

An activity without `forEach` has a single instance with no `parent`, `subject` or `group`. A handler's `do` activity instance gets the `subject` or `group` of the instance it handles.

**Update steps** (an activity with only effects) complete as soon as they start: the engine applies their effects and creates no assignments.

**Outputs.** When an instance completes, `outputs` is filled from:

| Activity | `outputs` |
| --- | --- |
| plain | the values its performers or agents give for `activity.outputs` |
| `invokes` | the tool call's `output` |
| `calls` | the `outputs` of `childProcess` at the moment it completes |
| `adaptive` | the `outputs` of the last fragment instance, or of the `fallback` instance |

Then its effects are applied (§1.6). An aggregate has no outputs of its own: each child applies its own effects.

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
}
```

An artifact is created when an activity instance completes with an output whose type is an artifact type (or a set of one): one `Artifact` per produced value, before the instance's effects are applied, so that effects can store its reference. The attributes in the output's `set` are evaluated in the instance's scope, on the state before completion, and override what the performers entered. Artifacts are **immutable**: neither their attributes nor their content change after creation. Expressions see the built-in attributes `authors`, `activity` (from `producedIn.activity`) and `createdAt`, and the declared attributes. They never see `content`.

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
  rule: String                            // id of a validation rule ([spec](learning-process-language-spec-v3.md) §5)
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
  STATE_UPDATED, EVIDENCE_RECORDED,
  ARTIFACT_PRODUCED, GROUP_FORMED,
  PREREQUISITE_FAILED, REMEDIATION_STARTED, REENTRY,
  FRAGMENT_GENERATED, FRAGMENT_BOUND,
  TOOL_CALLED, GATEWAY_DECIDED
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
| `ActivityInstance` (id, epoch, subject, group, attempt) | colour of control tokens |
| `ProcessInstance` (id, epoch, people, outputs) | token in place `Scopes`, one per process instance |
| `LearnerModel` | token in place `LearnerModel`, one per learner; provided attributes never change |
| `Group` (id, members, attributes) | token in place `Groups`, one per group |
| `Context` | token in place `Context` |
| `Agent` | token in place `Agents` |
| available `PhysicalResource` | tokens in resource places |
| `Artifact` (id, type, the attributes that guards read) | token in place `Artifacts`, one per artifact, only if some guard reads an artifact attribute |
| artifact content, `Evidence`, `ToolCall`, `GeneratedFragment`, `RemediationRecord`, `LogEntry` | **not tokens**: records kept by the engine |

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
| control places (per flow node) | `ActivityInstance` subset: `(caseId, epoch, subject?, group?, attempt)` | one per active thread of control |
| `Scopes` | `(processInstanceId, epoch, people, outputs)` | one per process instance |
| `LearnerModel` | record derived from `StateSchema.learnerAttributes` + mastery | one per learner |
| `Groups` | `(groupId, members, record derived from StateSchema.groupAttributes)` | one per group |
| `Context` | record derived from `StateSchema.contextAttributes` | one per root process |
| `Artifacts` | `(artifactId, type, authors, decision-relevant attributes)` | one per artifact (if needed, §1.10) |
| `Agents` | `(agentId, profile, activeAssignments)` | one per agent |
| `Participants` | `(participantId, kind)` | one per human |
| resource places | `PhysicalResource` unit | `capacity` tokens |

**Do not put all state in a single token.** One token per learner, one per group, plus a separate context token lets different learners and groups progress concurrently. A single state token would serialise every transition that touches it.

Transitions that only read state use **test arcs** (input and output arc on the same place, putting the token back unchanged). Transitions that update state consume `s` and produce `f(s)` in the same atomic firing. `Artifacts` tokens are only ever produced and read (with test arcs), never updated.

### 2.3 Construct mapping

| Construct | CPN translation |
| --- | --- |
| Sequence flow | place between the two nodes |
| Plain `Activity` | `t_start` → place `running` → `t_complete`. Completion is an external event |
| Output `ensure` | guard of `t_complete`: every `ensure` holds. A second transition `t_ensure_failed`, with the negated guard, fires the `onError` handler (`ENSURE_FAILED`) and applies no effects |
| `Activity` with `invokes` | transition whose action calls the tool, stores its outputs and applies the activity's effects |
| `Activity` with `calls` | **substitution transition** + port/socket places (native CPN hierarchy); inputs passed through the entry port, outputs returned through the exit port (§2.9) |
| `Activity` with `adaptive` | substitution transition whose subpage is **bound at runtime** (§2.10) |
| Activity with `forEach` | fork evaluating `forEach` and producing one token per element, counting join evaluating the `CompletionCondition` (§2.5) |
| Activity without `forEach` | single token; the instance carries the set of its performers |
| Update step | one transition applying the effects |
| Role binding (any role) | guard on `t_start` reading `Participants` and the `Scopes` token |
| Declared agents (`agents`) | `t_start` takes one token per declared profile from `Agents` (or reads it with a test arc, §2.8) |
| `ParallelGateway` split | transition with several output places |
| `ParallelGateway` join | transition with several input places |
| `DecisionGateway` split | guarded transitions, in the order the flows are listed (§2.4) |
| `DecisionGateway` join | single merge place |
| `Prerequisite` check | two transitions with complementary guards |
| Remediation re-entry | transition to the target place + scope cancellation via epochs (§2.7) |
| `Effect` with `value` / `append` | `t_complete` consumes the target's token (`LearnerModel`, `Groups`, `Context` or `Scopes`) and produces it updated (§2.6) |
| Output of an artifact type | `t_complete` produces a token in `Artifacts` (if needed) and the engine creates the record |
| Output of type `Group` / `Set<Group>` | `t_complete` produces one token per new group in `Groups` |
| Provided attribute | part of the initial marking; no arc ever writes it |
| `uses` | not in the net: the engine shows the artifacts to the performers; guards that read artifact attributes use test arcs on `Artifacts` |
| `TOOL` resource used by people, tool calls by agents | not in the net: they change no state; agents' calls are kept as `ToolCall` records |
| `PhysicalResource` | resource place with `capacity` tokens; one is consumed when an instance starts and returned when it ends |
| `TimerEvent` | timed transition (timed CPN) |
| `onTimeout` | timed transition `t_timeout` on `running` (for `calls`, on the substitution transition: firing it increments the subpage's scope epoch, which cancels every token inside, and reads the `Scopes` token's outputs), enabled after `duration.max`; like `t_complete`, it applies the effects (those that read no missing output) and produces the artifacts, then puts the token in the handler's subnet instead of the output place |
| `onError` | transition from `running` fired by the error, then the handler |

### 2.4 Decision gateways

With a single input place `p_in` holding the token, one transition per branch. Number the conditioned flows 1…n in the order they are listed. Branch *i* fires only if its condition is true **and all preceding ones are false**; `t_default` belongs to the one flow without a condition:

```text
guard(t_i)       = c_i and not c_1 and ... and not c_(i-1)
guard(t_default) = not c_1 and ... and not c_n
```

The guards are mutually exclusive by construction, so exactly one transition is enabled in every marking. This gives a deterministic XOR.

**Exhaustiveness.** If no guard is true, the token stays in `p_in` forever (silent deadlock). The mandatory flow without a condition prevents this.

**Priorities (alternative).** CPN Tools supports transition priorities: a lower-priority `t_default` fires only if no higher-priority transition is enabled. This is convenient when negating a condition is awkward, but priorities change the semantics and weaken some classical analyses. Complementary guards are preferred when formal verification matters.

### 2.5 Activities with `forEach`

```text
p_in ──► t_fork ──► p_child (one token per element) ──► [child net] ──► p_done ──► t_join ──► p_out
           │                                                              ▲
           └──────────────► p_agg (aggregate: expected set, count) ───────┘
```

- `t_fork` reads the state its `forEach` needs (test arcs on `Scopes`, `LearnerModel`, `Groups`, `Context`), evaluates it, and produces one control token per element, with `subject` or `group` set, plus one aggregate token holding the set of elements and a completed count.
- The child net is the ordinary activity net (prerequisite check, `t_start`, `running`, `t_complete`). Its guards and effects use `subject` or `group` from the token to select the right `LearnerModel` or `Groups` token: `learner` and `group` are bindings of the arc variables, not separate places.
- `t_join` fires when every child is done, or when the aggregate's `CompletionCondition` holds. For `deadline`, it is a timed transition. When it fires, the children still running are cancelled by incrementing a sub-scope epoch, as in §2.7.

**Sequential activities.** `t_fork` also produces one token in a place `p_turn`, private to the aggregate. Every child's first transition (the prerequisite check) consumes it, and the child's final transitions (completion, cancellation, or the end of a handler) put it back. Only one child holds the turn at a time. The net does not fix the order, so verification covers every order of the turns; the engine picks one at runtime. `t_join` also removes the turn token, and the children still waiting are dropped by the sub-scope epoch.

Because `forEach` is evaluated only in `t_fork`, the number of children is fixed per firing, and the net stays bounded as long as the sets it ranges over are finite.

### 2.6 Effects and concurrency

All effects of an instance are applied by its `t_complete`, in one firing (§1.6): the transition consumes each target token (`LearnerModel` of `subject`, the `Groups` token of `group`, `Context`, or the `Scopes` token of the process) and produces it with the new values. Expressions are evaluated on the consumed tokens, so they see the state before the firing.

- **`value` (set)** produces `s[path := v]`. Two concurrent instances that set the same shared target (a `context.*` attribute, a process output) race: the result depends on which `t_complete` fires last. The interleavings are different markings, which enlarges the state space and makes the outcome nondeterministic. The validator warns about it, and forbids it for process outputs (spec §5). Children of a `SEQUENTIAL` activity never race: the turn token orders their `t_complete` firings.
- **`append`** produces `s[path := s.path ∪ v]`. Unions commute, so the final marking does not depend on the order in which concurrent instances fire. Verification tools can exploit this (partial-order reduction): ten learners appending to `context.board` do not multiply the state space by the orders in which they finish.


### 2.7 Remediation and jumps (epochs)

A handler's jump to its `then` node must not leave stale tokens in concurrent branches of the same scope. The **epoch technique** handles this:

- every control token carries the scope's `epoch`
- the re-entry transition increments the scope epoch (in the scope's `Scopes` token) and produces a token in the target place with the new epoch
- every transition in the scope has a guard `token.epoch == scope.epoch`
- tokens with an old epoch are removed by a generic garbage-collection transition

This avoids writing one removal transition per place. Validation rules ([spec](learning-process-language-spec-v3.md) §5) keep the target in the same process definition and outside parallel branches the jump does not start from, so a jump never needs tokens from branches it did not cancel. A jump does not reset the scope's outputs: what was written before the jump stays.

### 2.8 Agents

- agents are tokens in `Agents`, and an activity's declared profiles are matched by a guard on `t_start`
- an agent that can serve many learners in parallel is read with a test arc. An agent with a concurrency limit (engine configuration, not part of the model) is a resource place with that many tokens

### 2.9 Hierarchy, process inputs and outputs

An activity with `calls` is a substitution transition with an entry port and an exit port.

1. The calling activity's start transition evaluates its `input` in the calling instance's scope and puts `(callerToken, inputs)` in the entry port. The entry transition of the subpage creates the child's `Scopes` token: a new process instance id, epoch 0, `people` built from the calling instance's role assignments, `inputs` from the entry port (defaults for those not given), and `outputs` set to the interface defaults. It produces the start token of the subpage. Guards and expressions that read `process.<input>` use a test arc on that `Scopes` token.
2. Inside the subpage, effects on `process.*` update that `Scopes` token (§2.6).
3. The subpage's end transition consumes its `Scopes` token and puts `(callerToken, outputs)` in the exit port.
4. The calling activity's `t_complete` consumes the exit-port token, binds `$output` to `outputs`, and applies the calling activity's effects.

So inputs travel in the token that hands control to the subpage, and outputs flow back in the same token that hands control back: no shared place is needed, and two calls of the same process (e.g. one per learner in an activity with `forEach`) never mix their outputs.

### 2.10 Adaptive activities and late binding

An adaptive activity is a substitution transition with fixed port places (single entry, single exit). The exit port has the same colour as for `calls`: the caller token and the outputs record declared by the adaptive activity. At runtime the engine:

1. generates a fragment in the language
2. validates it ([spec](learning-process-language-spec-v3.md) §3.10), including that its interface declares the activity's outputs
3. compiles it to a CPN subpage
4. binds it to the substitution transition and lets the token in

The outer net never changes, and only the subpage content is decided at runtime. Because every fragment and the `fallback` process return the same outputs record, the effects of the adaptive activity compile once, ahead of time.

### 2.11 Tooling and verification

- **CPN Tools** does not support modifying the net at runtime. For real execution you need a **dedicated engine** implementing CPN semantics plus late binding of subpages. CPN Tools (or similar) is still useful to **simulate and verify** the static parts, replacing adaptive activities with stubs or sampled generations.
- **State-space size.** Every distinct value of the state multiplies the reachable markings. Unbounded counters, strings and reals make the space infinite. For verification, use small finite domains and abstract the data at the level that matters for decisions (e.g. "score above/below threshold" instead of the exact score).
- **Provided attributes** do not change during a run, but they are part of the initial marking. Verify over the combinations that matter for decisions (e.g. a group with and without a team leader), not over every possible enrolment.
- **Artifacts.** Only the attributes that guards read go into `Artifacts` tokens, abstracted like other data. Content never does. A model whose guards read no artifact attribute needs no `Artifacts` place at all; references in state can then be abstracted to "set / not set" (or a set size).
- **Properties to check**: soundness of each process definition and generated fragment, absence of deadlocks, liveness, boundedness.
- **Readability.** Keep control flow in arcs and places, and use colours for data only.

---

## 3. Changes from draft 2

| Spec change | Here |
| --- | --- |
| Process outputs | `ProcessInstance.outputs`, `ActivityInstance.outputs` filled from the called process or fragment (§1.2); `Scopes` place carrying outputs, exit port returning them (§2.2, §2.9, §2.10) |
| Custom roles | `ProcessInstance.people` replaces `trainers` / `learners`; `RoleAssignment.role` is a `Ref<Role>` (§1.2, §1.3) |
| `forEach` | children created from `forEach`, evaluated once at start; `subject` is the element whatever its role (§1.2); fork and join (§2.5) |
| Provided attributes | when and from where they are filled (§1.4); initial marking and verification (§2.3, §2.11) |
| Group attributes and relations | `Group.attributes` (§1.4), `Groups` place (§2.2) |
| Artifacts and `append` | `Artifact` record (§1.5); effect application order (§1.6); `Artifacts` place (§2.2); `append` commutes (§2.6); `ARTIFACT_PRODUCED`, `GROUP_FORMED` log actions (§1.9) |
| No execution mode (spec step 7) | children created only for activities with `forEach` (§1.2); `SHARED` / `PER_*` rows replaced in §2.3 |
| One name per thing, one people map (steps 8, 9) | `people(R)` reads `ProcessInstance.people` (§1.2) |
| Hand-offs are artifacts (step 10) | `Message` record, message places and `MESSAGE_SENT` removed (§1.8, §1.9, §2.2, §2.3) |
| Tools for people are resources (step 11) | `Activity.tools` row removed from §2.3 |
| Decisions in flow order (step 12) | guards numbered in flow order, default = flow without condition (§2.4) |
| No per-member effects in per-group activities; update steps (step 13) | §1.6 step 4 and the per-member paragraph of §2.6 removed; update steps (§1.2, §2.3) |
| Simpler completion (step 14) | aggregate completion and cancellation of unfinished children (§1.2, §2.5) |
| Concurrency of instances (step 19) | sequential activities: one turn per aggregate (§1.2), `p_turn` place (§2.5) |
| Clarifications (step 20) | artifact `authors` from the output's binding (§1.5); appending `null` adds nothing (§1.6); a handler's `do` applies its own effects (§1.6) |
| Timeout keeps outputs (step 21) | `t_timeout` completes the instance with the outputs handed in (§1.6, §2.3) |
| `collect` and set union (step 22) | expressions only; no change to the runtime model or to the net |
| Process inputs (step 23) | `ProcessInstance.inputs` (§1.2); the entry port carries the inputs (§2.9) |
| Shaping outputs (step 24) | `set` attributes of artifacts (§1.5); `ensure` as a guard of `t_complete` and a `t_ensure_failed` transition (§2.3) |
| Time limits over several activities (step 25) | `t_timeout` on a `calls` activity cancels the whole subpage (§1.6, §2.3) |
| Other | `ListValue` removed from `Value` (the language has only sets); `Context.groups` removed (groups live in state attributes); the scope's control record is now the `Scopes` token |
