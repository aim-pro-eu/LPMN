# Learning Process Modeling Language — Specification (draft)

A BPMN-like language for modeling learning processes (courses, workshops, exercises, assessments), in person, online or blended. Coloured Petri Nets (CPN) are the backbone for execution and simulation.

**Status:** working draft, Dec 2026.

---

## Contents

1. [Overview and design principles](#1-overview-and-design-principles)
2. [Metamodel](#2-metamodel)
3. [Expression language](#3-expression-language)
4. [Runtime model](#4-runtime-model)
5. [Mapping to Coloured Petri Nets](#5-mapping-to-coloured-petri-nets)
6. [Complete example](#6-complete-example)
7. [Open decisions](#7-open-decisions)

---

## 1. Overview and design principles

### 1.1 Requirements

| # | Requirement | Main constructs |
| --- | --- | --- |
| R1 | **Hierarchy**: a task can be detailed in a linked diagram | `CompositeTask`, `ProcessInterface`, `RoleParameter` |
| R2 | **Real-time adaptation**: abstract tasks defined by goals, structural constraints and prerequisites, realised at runtime. A failed prerequisite triggers a remediation path that may rejoin the main flow at a different point | `AdaptiveTask`, `AdaptationSpec`, `Prerequisite`, `RemediationHandler`, `ReentryPolicy`, `Anchor` |
| R3 | **Roles and participants**: who does what and how they interact. TRAINER and LEARNER are interchangeable among people. AGENT is reserved for software agents, and a process may contain several agents that interact with each other | `PerformerAssignment`, `ExecutionMode`, `AgentProfile`, `InteractionTask`, `MessageFlow` |
| R4 | **Tools and resources**: educational resources linked to tasks, external tools declared in advance | `EducationalResource`, `PhysicalResource`, `Tool`, `ToolAccess`, `ServiceTask` |

### 1.2 Three levels

1. **Metamodel** (abstract syntax): the concepts and their relations (§2).
2. **Notation** (concrete syntax): textual (YAML-like) and/or graphical. It is not fixed by this document, and the examples use a textual form.
3. **Semantics**: every construct translates to CPN (§5). The runtime model (§4) describes executing instances.

### 1.3 Principles

- **Every construct has a CPN translation.** Constructs that cannot be compiled ahead of time (adaptive tasks) have a fixed CPN interface whose content is bound at runtime.
- **One contract for authors and generators.** Fragments generated at runtime are written in the same language and go through the same compiler and validator as hand-written diagrams.
- **Pure expressions.** Guards, prerequisites and bindings never change state. State changes only through declared `Effect`s.
- **Small marking.** Only what is needed to decide *what can happen next* becomes a CPN token. History and details are engine-side records.

### 1.4 Terminology

- **Remediation**: the recovery path taken when prerequisites fail.
- **Role**: a responsibility in a given activity. **Participant**: who someone is. A role is never an attribute of a participant.

---

## 2. Metamodel

### 2.1 Notation

- `T?` optional, `T[]` list, `Set<T>` set, `Map<K,V>` map
- `extends` inheritance, `abstract` non-instantiable
- References to other elements are by id

### 2.2 Class-to-Metamodel mapping and conventions

- Classes with `extends` become metamodel classes with inheritance. Multiple inheritance is allowed.
- `abstract class` are abstract metamodel classes.
- Enumerations starts with `E`.
- `Ref<T>` attributes become metamodel references.
- `T`, `T?` and `T[]` attributes become metamodel attributes with multiplicity 1, 0..1, 0..\*, respectively.
- If `T` is a primitive type (Bool, Int, Real, String, Duration, Timestamp, Enum). Otherwise they become containment references.
- `Set<T>` attributes become unordered containment references.
- `Map<K,V>` attributes become unordered containment of object of class `<K>To<V>MapEntry` with attributes `key: K` and `value: V`.

### 2.2 Packages

| Package | Content |
| --- | --- |
| **Core** | `Element`, expressions, `StatePath`, `DurationSpec` |
| **Process** | model root, process definitions, interfaces, lanes |
| **Flow** | activities, events, gateways, anchors, flows |
| **Knowledge** | competences, learning goals, state schema, prerequisites, effects |
| **Participation** | agent profiles, performer assignments, execution modes, support |
| **Resources & Tools** | educational and physical resources, tools |
| **Adaptation** | adaptive specs, constraints, generators, remediation, re-entry |

### 2.3 Class hierarchy

```text
Element
├── Model                         (root)
├── ProcessDefinition
├── FlowNode
│   ├── Activity
│   │   ├── Task
│   │   ├── ServiceTask
│   │   ├── CompositeTask
│   │   ├── AdaptiveTask
│   │   └── InteractionTask
│   ├── Event
│   │   ├── StartEvent
│   │   ├── EndEvent
│   │   ├── IntermediateEvent
│   │   └── BoundaryEvent
│   ├── Gateway
│   │   ├── DecisionGateway       (FIRST / LONGEST / ALL)
│   │   ├── ParallelGateway
│   │   ├── EventBasedGateway
│   │   └── JoinGateway
│   └── Anchor
├── Flow
│   ├── SequenceFlow
│   └── MessageFlow
├── Competence, LearningGoal
├── AgentProfile, Capability
├── Resource
│   ├── EducationalResource
│   └── PhysicalResource
└── Tool
```

### 2.4 Core

```typescript
abstract class Element {
  id: ID
  name: String
  documentation: String?
}

abstract class Expression { body: String }                    // written in the expression language (§3)
class Predicate extends Expression        // → Bool
class ValueExpr extends Expression        // → value
class BindingExpr extends Expression      // → Set<Participant>

class StatePath { path: String }                   // restricted sub-grammar, see §3.8

class DurationSpec {
  expected: Duration?
  max: Duration?
}

abstract class IMessage       // Just a type for MessageFlow.source/target, not a model element
```

### 2.5 Process

```typescript
class Model extends Element {               // root: everything shared
  competences: Competence[]
  goals: LearningGoal[]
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

class ProcessInterface {
  roleParameters: RoleParameter[]         // "I need 1 TRAINER and N LEARNERs"
  goals: LearningGoal[]                   // exposed goals
  prerequisites: Prerequisite[]           // exposed prerequisites
}

class RoleParameter extends Element {
  role: Role
  min: Int
  max: Int?                               // null = unbounded
}

class Lane extends Element, IMessage {
  role: Role
  binding: BindingExpr?
  nodes: FlowNode[]
}
```

Every process definition has a **single entry and a single exit**. This keeps fragments composable and easier to validate.

### 2.6 Flow

#### Activities

```typescript
abstract class FlowNode extends Element

abstract class Activity extends FlowNode, IMessage {
  performers: PerformerAssignment[]
  mode: EExecutionMode
  completion: CompletionCondition?        // required when mode is PER_PARTICIPANT or PER_GROUP
  modality: EModality?
  duration: DurationSpec?
  prerequisites: Prerequisite[]
  effects: Effect[]
  contributes: GoalContribution[]
  resources: ResourceUsage[]
  tools: ToolAccess[]
  support: SupportAssignment[]            // supporting agents (e.g. AI tutor)
  outputs: OutputSpec[]
  boundaryEvents: BoundaryEvent[]
}

class Task extends Activity { 
  taskType: ETaskType 
}

class ServiceTask extends Activity   {     // the process itself calls a tool
  invocation: ToolInvocation
}

class CompositeTask extends Activity {      // R1: hierarchy
  calledProcess: Ref<ProcessDefinition>
  roleBindings: RoleBinding[]
}

class AdaptiveTask extends Activity {      // R2: generated at runtime
  spec: AdaptationSpec
}

class InteractionTask extends Activity {   // interaction among agents
  pattern: EInteractionPattern
  coordinator: BindingExpr?               // required for DELEGATION
  maxTurns: Int
  timeout: Duration
  aggregation: EAggregation?               // for CONSENSUS
  onDisagreement: Activity?               // e.g. TRAINER approval
  fallback: Activity?
}

class OutputSpec extends Element {
  type: EOutputType
  target: StatePath?
}
```

`ASSESSMENT` and `TRAINER_FEEDBACK` tasks are where the system **measures** users and updates their learner models or the context models, so they are usually followed by a gateway.

#### Events

```typescript
abstract class Event extends FlowNode
class StartEvent extends Event
class EndEvent extends Event
class IntermediateEvent extends Event {
  trigger: EventTrigger
}

class BoundaryEvent extends Element {
  trigger: EventTrigger
  interrupting: Bool
  handler: RemediationHandler?            // only with PrerequisiteFailedTrigger
}

abstract class EventTrigger
class TimerTrigger extends EventTrigger              { after: Duration?, at: ValueExpr? }
class MessageTrigger extends EventTrigger            { messageType: String }
class SignalTrigger extends EventTrigger             { signal: String }
class ConditionTrigger extends EventTrigger          { condition: Predicate }
class ErrorTrigger extends EventTrigger              { code: String? }   // incl. EXPR_ERROR
class PrerequisiteFailedTrigger extends EventTrigger
```

Remediation is attached through a `BoundaryEvent`, so it is visible in the diagram.

#### Gateways, anchors, flows

```typescript
abstract class Gateway extends FlowNode

class DecisionGateway extends Gateway {
  selection: ESelectionMode                // FIRST, LONGEST, ALL
  defaultFlow: Ref<SequenceFlow>
}

class ParallelGateway extends Gateway     // AND-split
class EventBasedGateway extends Gateway

class JoinGateway extends Gateway {
  kind: EJoinKind                         // OR = with dead-path elimination
  matches: Ref<Gateway>?                  // corresponding split
}

class Anchor extends FlowNode             // named re-entry point

abstract class Flow extends Element
class SequenceFlow extends Flow {
  source: Ref<FlowNode>
  target: Ref<FlowNode>
  condition: Predicate?
  order: Int?                             // order for FIRST, tie-break for LONGEST
}

class MessageFlow extends Flow {
  source: MessageInterface
  target: MessageInterface
  messageType: String
}
```

### Gateway selection modes

| Mode | Behaviour |
| --- | --- |
| `FIRST` | take only the first outgoing flow (by `order`) whose condition is true |
| `LONGEST` | among the true conditions, take the one with the greatest **length**, meaning the number of atoms in its syntax tree (§3.10). Ties are broken by `order` |
| `ALL` | take every outgoing flow whose condition is true |
| default | `defaultFlow` is taken when no condition is true |

`LONGEST` is a `FIRST` over the flows sorted by decreasing length, because length is a static property.

### 2.7 Knowledge

```typescript
class Competence extends Element {
  parent: Ref<Competence>?                // hierarchical taxonomy
}

class LearningGoal extends Element {
  competence: Ref<Competence>
  targetLevel: Real                       // mastery threshold in [0, 1]
  bloomLevel: EBloomLevel?
}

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
  condition: Predicate
  evaluatedOn: EPrerequisiteScope
  goal: Ref<LearningGoal>?                // the goal that satisfies this prerequisite
}

class Effect {
  target: StatePath
  value: ValueExpr
}
```

#### Global state: `StateSchema`, `AttributeDef`, `StatePath`

- **StateSchema** declares *which variables exist*: per-learner variables and shared context variables. Mastery per competence is built in, and the schema covers everything else.
- **AttributeDef** is a single variable: name, type, initial value.
- **StatePath** is the *address* of a location in the state, used wherever the model reads or writes.

Why declare them explicitly:

1. **Static validation**: typos and type errors are caught at design time.
2. **CPN translation**: the colour sets of the `LearnerModel` and `Context` tokens are derived from the schema.
3. **Generator vocabulary**: adaptive generators (e.g. an LLM) know exactly what they may read and write.
4. **Permissions**: agent `StatePermission`s are checked against the schema.

```yaml
stateSchema:
  learnerAttributes:
    - { name: preferredModality, type: Modality,      default: ONLINE_ASYNC }
    - { name: attempts,          type: Int,           default: 0 }
    - { name: lastScore,         type: Real?,         default: null }
    - { name: completed,         type: Set<Activity>, default: {} }
  contextAttributes:
    - { name: remainingTime,     type: Duration }
    - { name: groups,            type: Set<Group>,    default: {} }
    - { name: labAvailable,      type: Bool,          default: true }
```

| StatePath | Meaning |
| --- | --- |
| `learner.mastery[@sql.select]` | current learner's mastery of `sql.select` |
| `learner.lastScore` | current learner's last score |
| `context.groups` | groups formed so far |

### 2.8 Participation

#### Roles and participants

- **Participant**: *who* someone is (human or software agent). This is a runtime concept, see §4.
- **Role**: `TRAINER`, `LEARNER`, `AGENT`, the *responsibility* in a given activity.
- **Assignment**: *who plays which role in this activity*, resolved at runtime through binding expressions.

Binding rules:

- **Humans** play `TRAINER` or `LEARNER`, and the two are interchangeable across activities (e.g. a learner acts as `TRAINER` in a peer review).
- **Software agents** play only `AGENT`. An AI tutor is an `AGENT`, not a `TRAINER`.
- In a single activity instance a participant has exactly one role.

```typescript
class AgentProfile extends Element {
  capabilities: Ref<Capability>[]         // Aggregation references, not containment
  tools: Ref<Tool>[]
  permissions: StatePermission[]
  maxConcurrency: Int?                    // null = unbounded
}

class Capability extends Element

class StatePermission {
  path: StatePath
  access: EAccessType
  scope: EAccessScope          // ASSISTED = the learners it is supporting
}

class PerformerAssignment {
  alias: String?                          // e.g. "reviewer"
  role: Role
  binding: BindingExpr
}

class RoleBinding {                        // for CompositeTask
  parameter: Ref<RoleParameter>
  binding: BindingExpr
}

class CompletionCondition {
  kind: EConditionKind
  value: ValueExpr?                       // AT_LEAST: Int, PERCENT: Real, DEADLINE: Duration
  condition: Predicate?                   // only for EXPRESSION (may use $instances)
}

class SupportAssignment {
  agent: BindingExpr                      // must resolve to agents
  activation: ESupportActivation
  tools: ToolAccess[]
}
```

#### Execution modes

| Mode | Semantics | Example |
| --- | --- | --- |
| `SINGLE` | one performer | trainer prepares material |
| `PER_PARTICIPANT` | one instance per participant | same exercise assigned to everyone |
| `PER_GROUP` | one instance per group | group project |
| `SHARED` | one instance with everyone | plenary discussion |

`PER_PARTICIPANT` and `PER_GROUP` require a `CompletionCondition`.

**Different people doing different tasks** is modeled with lanes per role, an AND-split whose branches have different bindings (possibly dynamic, e.g. one branch per group), `MessageFlow`s for hand-offs (learner submits, trainer reviews), and joins as synchronisation points. Group formation is an explicit task (`GROUP_FORMATION`), often performed by an agent, that writes `context.groups`.

#### How agents take part

1. **Performer**: the agent executes an activity (grading, group formation, generating an adaptive fragment).
2. **Support**: the agent is attached to a human task through `SupportAssignment` and helps on demand or proactively (e.g. an AI tutor during an exercise). It is not a performer.
3. **Interaction among agents**: `InteractionTask` with a predefined pattern:
   - `DELEGATION`: a coordinator assigns sub-tasks to other agents
   - `REVIEW`: one agent produces, another checks
   - `CONSENSUS`: several agents evaluate the same thing, and the results are aggregated (majority, mean, unanimity). Disagreement leads to `onDisagreement`

Constraints on agents:

- **Guaranteed termination**: every interaction declares `maxTurns` and `timeout`.
- **Human in the loop**: high-stakes decisions (final grades, progression) can be followed by an `APPROVAL` task for the `TRAINER`.
- **Traceability**: every state change made by an agent is logged with the agent's id.

### 2.9 Resources & Tools

```typescript
abstract class Resource extends Element

class EducationalResource extends Resource {
  type: EResourceType
  uri: URI
  covers: Ref<LearningGoal>[]
  difficulty: Real?
  modality: Modality?
  estimatedDuration: Duration?
}

class PhysicalResource extends Resource {
  type: EPhysicalResourceType
  capacity: Int
}

class ResourceUsage {
  resource: Ref<Resource>
  usage: EResourceUsage
  quantity: Int?                          // for physical resources
}

class Tool extends Element {
  inputSchema: Schema
  outputSchema: Schema
  allowedRoles: Role[]
  effects: Effect[]                       // declared effects on state
  invocation: EToolInvocation
  errors: String[]                        // possible error codes
}

class ToolAccess {                          // ad-hoc use during a task
  tool: Ref<Tool>
  roles: Role[]
  maxCalls: Int?
}

class ToolInvocation {                     // called by a ServiceTask
  tool: Ref<Tool>
  inputMapping: Map<String, ValueExpr>
  outputMapping: Map<String, StatePath>
}
```

### 2.10 Adaptation

```typescript
abstract class AdaptationSpec {
  constraints: StructuralConstraint[],
  resourcePool: Ref<Resource>[],
  generator: GeneratorSpec,
  exitCondition: Predicate,
  maxIterations: Int,
  fallback: Ref<ProcessDefinition>
}

class StaticAdaptationSpec extends AdaptationSpec { goals: Ref<LearningGoal>[] }
class ExpressionAdaptationSpec extends AdaptationSpec { goals: ValueExpr }  // e.g. goals($missing)

abstract class StructuralConstraint {}
class MaxActivities extends StructuralConstraint     { n: Int }
class MaxDuration extends StructuralConstraint       { d: Duration }
class AllowedModalities extends StructuralConstraint { values: EModality[] }
class AllowedTaskTypes extends StructuralConstraint  { values: ETaskType[] }
class RequiredTaskType extends StructuralConstraint  { type: ETaskType, position: ETaskPosition }
class AvailableAgents extends StructuralConstraint   { agents: Ref<AgentProfile>[] }

class GeneratorSpec {
  kind: EGeneratorKind
  agent: Ref<AgentProfile>?               // the generator may be an agent
  parameters: Map<String, ValueExpr>
}

class RemediationHandler {
  scope: ERemediationScope
  remediation: Activity                   // typically an AdaptiveTask with goals = goals($missing)
  reentry: ReentryPolicy
  concurrentBranchesPolicy: EBranchCancellation
  maxAttempts: Int
}

abstract class ReentryPolicy {}
class Retry extends ReentryPolicy                    // back to the failed activity
class Skip extends ReentryPolicy                     // continue after it
class ToAnchor extends ReentryPolicy       { anchor: Ref<Anchor> }
class NextFeasible extends ReentryPolicy   { searchFrom: Ref<FlowNode>? }
                                          // first node with prerequisites met
                                          // and goals not yet reached
```

#### Adaptive task lifecycle

**Activation → prerequisite check → generation → validation → binding → execution → exit check.** If the exit condition is false, generation runs again, up to `maxIterations`. If generation or validation fails, `fallback` is used.

Validation of a generated fragment checks:

- well-formedness (single entry/exit, no orphan nodes, all rules in §2.12)
- compliance with every `StructuralConstraint`, using only resources from `resourcePool`
- **soundness** (option to complete, proper completion), checkable by state-space exploration because fragments are small

#### Remediation

1. On activation, prerequisites are evaluated. If any fail, `PrerequisiteFailed` fires with the set `$missing`.
2. The handler runs the remediation: a static sub-process or an adaptive task with `goals($missing)`.
3. On completion, the re-entry policy decides where the flow resumes. This can be a point different from where it left.

Jumping forward is safe in practice because every activity checks its own prerequisites: if the jump skipped something needed, the next check triggers another remediation. `maxAttempts` prevents loops.

**Partial failure in groups** (`scope`): `INDIVIDUAL` (only those who failed do remediation and resynchronise later), `GROUP_WAIT` (everyone waits), `GROUP` (everyone does remediation).

### 2.11 Enumerations

```typescript
enum ERole                  { TRAINER, LEARNER, AGENT }
enum EExecutionMode         { SINGLE, PER_PARTICIPANT, PER_GROUP, SHARED }
enum EModality              { IN_PERSON, ONLINE_SYNC, ONLINE_ASYNC }
enum ETaskType              { LECTURE, STUDY, EXERCISE, ASSESSMENT, DISCUSSION, TRAINER_FEEDBACK, FEEDBACK, APPROVAL, GROUP_FORMATION }
enum ESelectionMode         { FIRST, LONGEST, ALL }
enum EInteractionPattern    { DELEGATION, REVIEW, CONSENSUS }
enum EAggregation           { MAJORITY, MEAN, UNANIMITY }
enum EBloomLevel            { REMEMBER, UNDERSTAND, APPLY, ANALYZE, EVALUATE, CREATE }
enum EResourceType          { DOCUMENT, SLIDES, VIDEO, DATASET, INTERACTIVE, LINK }
enum EProcessOrigin         { AUTHORED, GENERATED }
enum EOutputType            { ARTIFACT, EVIDENCE, MESSAGE }
enum EJoinKind              { AND, XOR, OR }
enum EPrerequisiteScope     { PARTICIPANT, GROUP, PROCESS }
enum EAccessType            { READ, WRITE }
enum EAccessScope           { SELF, ASSISTED, ALL }
enum EConditionKind         { ALL, AT_LEAST, PERCENT, DEADLINE, EXPRESSION }
enum ESupportActivation     { ON_DEMAND, PROACTIVE }
enum EPhysicalResourceType  { ROOM, LAB, DEVICE, OTHER }
enum EResourceUsage         { REQUIRED, RECOMMENDED, ON_DEMAND }
enum EToolInvocation        { SYNC, ASYNC }
enum ETaskPosition          { ANY, LAST, FIRST }
enum EGeneratorKind         { RULE_BASED, LLM, HYBRID }
enum ERemediationScope      { INDIVIDUAL, GROUP_WAIT, GROUP }
enum EBranchCancellation    { CANCEL, SUSPEND }
```

### 2.12 Well-formedness rules

Checked by the validator on hand-written diagrams and on generated fragments.

- Every `ProcessDefinition` has exactly one `StartEvent` and one `EndEvent`.
- A `PerformerAssignment` with `role = AGENT` resolves only to agents. With `TRAINER` or `LEARNER` it resolves only to humans.
- In a single `ActivityInstance` a participant has exactly one role.
- `PER_PARTICIPANT` and `PER_GROUP` require a `CompletionCondition`.
- A `DecisionGateway` with `FIRST` or `LONGEST` has a defined and distinct `order` on all outgoing flows.
- Every `JoinGateway` of kind `OR` has `matches` pointing to a `DecisionGateway` with `ALL`.
- A `ToAnchor` points to an `Anchor` in the same `ProcessDefinition`. If the anchor is inside a parallel block, `concurrentBranches` is mandatory.
- An `InteractionTask` has only `AGENT` performers, and `maxTurns` and `timeout` are mandatory.
- `Effect`s of an activity performed by an agent respect the `StatePermission`s of its profile.
- No cycles in `CompositeTask` → `ProcessDefinition` references (no recursion).
- A generated fragment satisfies every `StructuralConstraint` of its `AdaptationSpec` and uses only resources from its `resourcePool`.
- A `CompletionCondition` with `kind = EXPRESSION` has condition set and value null. With `AT_LEAST`, `PERCENT` or `DEADLINE` it has value set and condition null. With `ALL` both are null.
- `$instances` appears only in `CompletionCondition.condition`.
- If a `RemediationHandler`'s remediation is an `AdaptiveTask` whose goals use `$missing`, then **every** prerequisite of the attached activity has `goal` set, so `goals($missing)` is never empty.
- Every expression type-checks against the type expected by its slot (§3.7), and every variable is used only where it is available (§3.5).

---

## 3. Expression language

A small language, **pure** (no side effects) and **always terminating**. Expressions become CPN guards, they must be safe for an LLM to generate, and they must be statically type-checkable.

### 3.1 Grammar (W3C EBNF)

```ebnf
Expression      ::= Conditional

Conditional     ::= 'if' Expression 'then' Expression 'else' Expression
                  | Coalesce

Coalesce        ::= OrExpr ( '??' OrExpr )*
OrExpr          ::= AndExpr ( 'or' AndExpr )*
AndExpr         ::= NotExpr ( 'and' NotExpr )*
NotExpr         ::= 'not' NotExpr
                  | Comparison

/* non-associative: "a < b < c" is a syntax error */
Comparison      ::= Additive ( CompOp Additive )?
CompOp          ::= '==' | '!=' | '<' | '<=' | '>' | '>='
                  | 'in' | 'not' 'in' | 'subsetof'

Additive        ::= Multiplicative ( ( '+' | '-' ) Multiplicative )*
Multiplicative  ::= Unary ( ( '*' | '/' | '%' ) Unary )*
Unary           ::= '-' Unary
                  | Postfix
Postfix         ::= Primary ( '.' IDENT | '[' Expression ']' )*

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

Call            ::= IDENT '(' ( Arg ( ',' Arg )* )? ')'
Arg             ::= ( IDENT ':' )? Expression

BinderCall      ::= Binder '(' IDENT 'in' Expression ':' Expression ')'
Binder          ::= 'all' | 'any' | 'none' | 'count' | 'filter'
                  | 'sum' | 'avg' | 'min' | 'max'

Literal         ::= NUMBER | STRING | DURATION
                  | 'true' | 'false' | 'null'
                  | EnumLiteral | SetLiteral | ListLiteral
EnumLiteral     ::= TYPE_NAME '.' CONST_NAME
                  | CONST_NAME
SetLiteral      ::= '{' ( Expression ( ',' Expression )* )? '}'
ListLiteral     ::= '[' ( Expression ( ',' Expression )* )? ']'

/* ---- StatePath: writable locations only ---- */
StatePath       ::= ( 'learner' | 'context' ) ( '.' IDENT )* MasteryIndex?
MasteryIndex    ::= '.' 'mastery' '[' ElementRef ']'

/* ---- Lexical rules (whitespace ignored between tokens) ---- */
Digit           ::= [0-9]
NUMBER          ::= Digit+ ( '.' Digit+ )?
DURATION        ::= NUMBER DurationUnit          /* no whitespace: 45min, 1.5h */
DurationUnit    ::= 's' | 'min' | 'h' | 'd' | 'w'
STRING          ::= '"' ( [^"\] | Escape )* '"'
Escape          ::= '\' ( '"' | '\' | 'n' | 't' )
IDENT           ::= [a-z_] [A-Za-z0-9_]*          /* excluding reserved words */
TYPE_NAME       ::= [A-Z] [a-z] [A-Za-z0-9]*
CONST_NAME      ::= [A-Z] [A-Z0-9_]*
REF_NAME        ::= [A-Za-z0-9_] ( [A-Za-z0-9_.#x2D]* [A-Za-z0-9_] )?
                  | STRING
```

**Reserved words:** `if then else and or not in subsetof true false null learner context all any none count filter sum avg min max`

**Design choices to avoid ambiguity:**

- **`@` marks references to model elements** (competences, goals, activities, anchors, tools, agent profiles, capabilities, resources). Without it, `learner.mastery[sql.select]` would be ambiguous.
- **Binder names are reserved.** `min`/`max` exist only in binder form. Scalar minimum/maximum are `least(a, b)` / `greatest(a, b)`.
- After a comparison operand, `not` must be followed by `in` (2-token lookahead).
- `REF_NAME` is recognised only right after `@` (separate lexer mode).

### 3.2 Operator precedence (lowest to highest)

| Level | Operators |
| --- | --- |
| 1 | `if … then … else …` |
| 2 | `??` |
| 3 | `or` |
| 4 | `and` |
| 5 | `not` |
| 6 | `== != < <= > >= in not in subsetof` (non-associative) |
| 7 | `+ -` |
| 8 | `* / %` |
| 9 | unary `-` |
| 10 | `.` `[]` |

### 3.3 Types

```text
Bool, Int, Real, String, Duration, Timestamp
Enum            (EModality, ETaskType, ERole, EActivityState, ...)
Set<T>, List<T>, Record
Human, Agent, Participant, Group, ActivityInstance        // runtime instances (read-only)
Competence, LearningGoal, Activity, Anchor, Resource,
Tool, AgentProfile, Capability, Prerequisite             // model elements (via @)
T?                                                       // optional
```

Implicit promotions: `Int → Real`, `Human → Participant`, `Agent → Participant`, and `T → Set<T>` where a set is expected (a single participant in a `BindingExpr`).

| Operator | Types |
| --- | --- |
| `+ - * / %` | numeric; `Duration ± Duration`, `Timestamp ± Duration`, `Duration * Real` |
| `< <= > >=` | numeric, `Duration`, `Timestamp` |
| `== !=` | any two values of the same type |
| `in`, `not in` | `T` in `Set<T>` or `List<T>` |
| `subsetof` | `Set<T>`, `Set<T>` |
| `and or not` | `Bool` |
| `??` | `T?`, `T` → `T` |

### 3.4 Roots and navigation

- `learner` is the participant the current instance refers to (same as `$self`). On a `Human`, `.` accesses its learner model: `learner.attempts`, `learner.mastery[@sql.select]` (`Real`, 0.0 if never assessed), `learner.completed`.
- `context` gives the context attributes: `context.labAvailable`, `context.groups`.
- On a `Group`, `.members`. On a `Record`, its fields.
- On an `ActivityInstance` (read-only): `i.state`, `i.subject`, `i.group`, `i.attempt`, `i.outputs.<name>`. Engine-only fields such as `epoch` or `childProcess` are not accessible.

### 3.5 Predefined variables

| Variable | Type | Available in |
| --- | --- | --- |
| `$self` | `Human` | instances with a `subject` (children of `PER_PARTICIPANT`), prerequisites with `evaluatedOn = PARTICIPANT` |
| `$group` | `Group` | `PER_GROUP` instances |
| `$process.<param>` | `Set<Participant>` | everywhere; `<param>` is a `RoleParameter` name |
| `$process.learners` / `.trainers` / `.agents` | `Set<…>` | everywhere; union of parameters with that role |
| `$parent.<param>` | `Set<Participant>` | only in `RoleBinding`s of a `CompositeTask` |
| `$output.<name>` | type of the `OutputSpec` | only in `Effect`s and post-completion conditions |
| `$attempt` | `Int` | inside an activity |
| `$missing` | `Set<Prerequisite>` | inside a `RemediationHandler` |
| `$instances` | `Set<ActivityInstance>` | only in `CompletionCondition.condition`; the child instances of the aggregate instance |

### 3.6 Built-in functions

| Group | Functions |
| --- | --- |
| Knowledge | `mastery(c: Competence): Real` (shorthand for `learner.mastery[c]`), `confidence(c): Real?`, `reached(g: LearningGoal): Bool`, `completed(a: Activity): Bool`, `goals(p: Set<Prerequisite>): Set<LearningGoal>` (the non-null `p.goal` values) |
| Participants | `agent(capability: Capability): Set<Agent>`, `agentsOf(p: AgentProfile): Set<Agent>`, `peer(h: Human): Human?`, `groupOf(h: Human): Group?`, `members(g: Group): Set<Human>` |
| Sets | `size(s)`, `union(a, b)`, `intersect(a, b)`, `minus(a, b)`, `isEmpty(s)` |
| Numbers | `abs(x)`, `round(x)`, `floor(x)`, `ceil(x)`, `least(a, b)`, `greatest(a, b)` |
| Time | `now(): Timestamp`, `elapsed(a: Activity): Duration?` |
| Null | `isNull(x): Bool` |

**Binders** (bound variable, always over finite sets):

```text
all(x in S : pred)      any(x in S : pred)      none(x in S : pred)
count(x in S : pred)    filter(x in S : pred)
sum(x in S : expr)      avg(x in S : expr)      min(x in S : expr)    max(x in S : expr)
```

### 3.7 Semantic rules

1. **Purity.** No expression modifies state. Writes happen only through `Effect` (target path + value).
2. **Termination.** No user-defined functions, no recursion, binders only over finite sets.
3. **Determinism.** The only exception is `now()`. `peer()` follows a deterministic engine rule (e.g. rotation over sorted ids, or pairs formed by a `GROUP_FORMATION` task).
4. **Null.** Propagates through arithmetic (`null + 1 = null`). A comparison with `null` is `false`, except `== null` / `!= null`. A `Predicate` evaluating to `null` is treated as `false`. The validator warns when a `T?` is used without `??` or an explicit check.
5. **Short-circuit.** `and`/`or` evaluate left to right and stop as soon as the result is known.
6. **Runtime errors** (division by zero, `peer()` with no result in a binding): in a `Predicate` the result is `false` and the error is logged. In an `Effect` or `BindingExpr`, an `ErrorTrigger` with code `EXPR_ERROR` fires on the activity.
7. **Expected type per slot.** `Predicate` → `Bool`. `BindingExpr` → `Set<Participant>`, resolving to `Agent` for `AGENT` and `Human` for the other roles. `ValueExpr` → the type of the target path.

### 3.8 StatePath

A `StatePath` is a restricted expression that must denote a writable location (grammar in §3.1).

- Valid: `learner.lastScore`, `learner.mastery[@sql.select]`, `context.groups`
- Invalid: `learner.attempts + 1` (not a location), `$output.score` (not state)

In a `PER_GROUP` instance, an effect on `learner.*` applies to every member of the group.

### 3.9 Examples per slot

```yaml
# Predicate – individual prerequisite
"mastery(@sql.tables) >= 0.5 and learner.attempts < 3"

# Predicate – group prerequisite
"avg(m in members($group) : mastery(@sql.select)) >= 0.6"

# Predicate – DecisionGateway conditions
"learner.lastScore ?? 0 >= 0.8"
"learner.preferredModality == ONLINE_ASYNC and context.remainingTime > 30min"

# Predicate – AdaptiveTask exit condition
"all(g in {@G1, @G2} : reached(g))"

# BindingExpr
"$process.trainer"  // trainer(s) of the current process
"filter(l in $process.learners : mastery(@sql.select) < 0.5)" // All learners who have not mastered SQL SELECT
"agent(capability: @tutoring)"  // all agents with the tutoring capability
"peer($self)" // the peer of the current learner, if any

# ValueExpr in Effects
"$output.score"
"learner.attempts + 1"
"greatest(learner.mastery[@sql.select], $output.score)"

# ExpressionBasedCompletionCondition
"count(i in $instances : i.state == COMPLETED) >= 3 or elapsed(@esercizio) > 40min"
```

### 3.10 Condition length (for `LONGEST`)

The length of a condition is the **number of atoms** in its syntax tree: comparisons and calls to boolean functions. Example: `a > 1 and (b or completed(@x))` has length 3.

---

## 4. Runtime model

These classes describe **executing instances**. They are separate from the metamodel and correspond to CPN token colours or to engine-side records (§4.8).

### 4.1 Type conventions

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

### 4.2 Processes and activities

```typescript
enum ProcessState   { CREATED, RUNNING, SUSPENDED, COMPLETED, FAILED, CANCELLED }
enum ActivityState  { READY, RUNNING, SUSPENDED, COMPLETED, FAILED, CANCELLED, SKIPPED }

class ProcessInstance {
  id: ID
  definition: Ref<ProcessDefinition>
  state: ProcessState
  parent: Ref<ActivityInstance>?          // null = root; otherwise the Composite/AdaptiveTask
  roleBindings: Map<Ref<RoleParameter>, Set<Ref<Participant>>>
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
  childProcess: Ref<ProcessInstance>?     // for CompositeTask and AdaptiveTask
  outputs: Map<String, Value>             // keys = OutputSpec names
  startedAt: Timestamp?
  endedAt: Timestamp?
}

class RoleAssignment {
  participant: Ref<Participant>
  role: Role
  alias: String?
}
```

**Multi-instance activities** have one **aggregate instance** (`parent = null`) that carries the `CompletionCondition`, plus one **child instance** per participant or group (`parent` set, `subject` or `group` filled). The aggregate completes when the condition holds.

### 4.3 Participants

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
  activeAssignments: Int                  // ≤ profile.maxConcurrency
}
```

The role is **not** an attribute of the participant. It exists only in `RoleAssignment`, per activity instance.

### 4.4 State: learner model and context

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

### 4.5 Adaptation and remediation

```typescript
enum EFragmentStatus { GENERATED, VALID, INVALID, BOUND, DISCARDED }
enum ESeverity { ERROR, WARNING }
enum ERemediationState { RUNNING, COMPLETED, FAILED, ABANDONED }


class GeneratedFragment {
  id: ID
  adaptiveInstance: Ref<ActivityInstance>
  iteration: Int                          // ≥ 1, ≤ spec.maxIterations
  process: ProcessDefinition              // owned, origin = GENERATED
  generatedBy: Ref<Participant>?          // the generator agent, if any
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
  rule: String                            // e.g. "WF-07"
  severity: ESeverity
  element: ID?
  message: String
}

class RemediationRecord {
  id: ID
  failedActivity: Ref<ActivityInstance>
  missing: Ref<Prerequisite>[]
  handler: Ref<RemediationHandler>
  remediationInstance: Ref<ActivityInstance>
  attempt: Int                            // ≤ handler.maxAttempts
  resolvedTarget: Ref<FlowNode>?          // where the flow re-entered
  state: ERemediationState
  startedAt: Timestamp
  endedAt: Timestamp?
}
```

### 4.6 Interactions, messages, tools, resources

```typescript
enum EInteractionOutcome { AGREED, DISAGREED, COMPLETED, TIMEOUT, MAX_TURNS }
enum EToolCallStatus { PENDING, SUCCEEDED, FAILED }

class InteractionSession {
  id: ID
  activityInstance: Ref<ActivityInstance>   // the InteractionTask
  turns: Turn[]
  outcome: EInteractionOutcome?              // null while running
  result: Value?
}

class Turn {
  index: Int                              // ≤ maxTurns
  from: Ref<Agent>
  to: Ref<Agent>?                         // null = broadcast
  content: Value
  timestamp: Timestamp
}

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
  input: RecordValue                      // matches tool.inputSchema
  output: RecordValue?                    // matches tool.outputSchema
  status: EToolCallStatus
  errorCode: String?                      // one of tool.errors
  startedAt: Timestamp
  endedAt: Timestamp?
}

class ResourceAllocation {                 // PhysicalResource only
  resource: Ref<PhysicalResource>
  activityInstance: Ref<ActivityInstance>
  quantity: Int
  from: Timestamp
  to: Timestamp?
}
```

### 4.7 Log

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

### 4.8 Tokens vs records

| Class | In the CPN |
| --- | --- |
| `ActivityInstance` (id, epoch, subject, group, attempt) | colour of control tokens |
| `LearnerModel` | token in place `LearnerModel`, one per learner |
| `Context` | token in place `Context` |
| `Agent` | token in place `Agents` |
| `Message` | token in message-flow places |
| available `PhysicalResource` | tokens in resource places |
| `Evidence`, `ToolCall`, `GeneratedFragment`, `RemediationRecord`, `InteractionSession`, `LogEntry` | **not tokens**: records kept by the engine |

The marking holds only what decides *what can happen next*. This keeps the state space small for verification.

---

## 5. Mapping to Coloured Petri Nets

### 5.1 Background

- A transition is **enabled** when every input place holds enough tokens (AND semantics) and its guard is true. Firing is **atomic**: it consumes from all inputs and produces on all outputs in one step.
- An enabled transition *may* fire, but nothing forces it to. Guarantees that the process completes come from analysis (liveness, deadlock freedom), not from the firing rule.
- Tokens are created only by firing. Arrivals from the environment (e.g. human task completion) are modeled as transitions fired by external events.
- **Branching from a transition** (several output arcs) = all branches (AND). **Branching from a place** (several consuming transitions) = only one branch (choice).

### 5.2 Global places and colour sets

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

### 5.3 Construct mapping

| Construct | CPN translation |
| --- | --- |
| Sequence flow | place between the two nodes |
| Human `Task` | `t_start` → place `running` → `t_complete`. Completion is an external event. Timeouts use timed CPN |
| `ServiceTask` | transition whose action calls the tool and applies the output mapping |
| `CompositeTask` | **substitution transition** + port/socket places (native CPN hierarchy) |
| `AdaptiveTask` | substitution transition whose subpage is **bound at runtime** (§5.8) |
| `PER_PARTICIPANT` / `PER_GROUP` | fork producing one token per participant/group, counting join evaluating the `CompletionCondition` |
| `SHARED` | single token carrying the set of participants |
| Role binding | guard on `t_start` reading `Participants` / `Agents` |
| `ParallelGateway` | transition with several output places |
| `JoinGateway` AND | transition with several input places |
| `JoinGateway` XOR | single merge place |
| `JoinGateway` OR | dead-path elimination (§5.5) |
| `DecisionGateway` | guarded transitions (§5.4) |
| `MessageFlow` | place between the lanes |
| `Prerequisite` check | two transitions with complementary guards |
| Remediation re-entry | transition to the target place + scope cancellation via epochs (§5.6) |
| Ad-hoc tool call (`ToolAccess`) | self-loop on `running` that updates state |
| `SupportAssignment` | self-loop on `running`, enabled by the agent token |
| `InteractionTask` | subpage with message places between agent lanes and a turn counter in the token colour |
| `PhysicalResource` | resource place with `capacity` tokens, consumed at start and returned at completion |
| `TimerTrigger` / timeouts | timed CPN |

### 5.4 Decision gateways

With a single input place `p_in` holding the token, one transition per branch:

**FIRST.** Branch *i* fires only if its condition is true **and all preceding ones are false**:

```text
guard(t_i)       = c_i and not c_1 and ... and not c_(i-1)
guard(t_default) = not c_1 and ... and not c_n
```

The guards are mutually exclusive by construction, so exactly one transition is enabled in every marking. This gives a deterministic XOR.

**LONGEST.** Sort the conditions by decreasing length (§3.10), break ties by `order`, then apply the FIRST construction.

**ALL.** The set of active branches depends on data, so a fixed fork is not enough. There are two options:

1. **One transition per combination**: for each non-empty subset *S*, a transition with guard `(∧ c_i for i ∈ S) ∧ (∧ ¬c_j for j ∉ S)` producing tokens on the branches in *S*. Firing is atomic, but this needs 2ⁿ − 1 transitions, so it only suits small *n*.
2. **Chain dispatcher (linear)**: conditions are examined one at a time with two state families, `a_i` (no branch taken so far) and `b_i` (at least one taken):
   - `go_i`: `a_i` or `b_i`, guard `c_i` → `b_(i+1)` + branch *i*
   - `skip_i`: `a_i` → `a_(i+1)` (resp. `b_i` → `b_(i+1)`), guard `¬c_i`, also producing `skipped_i`
   - end: `a_(n+1)` → default branch, `b_(n+1)` → continue

   About 4n transitions. Firing is not atomic, but each branch starts as soon as it is activated and runs concurrently with the others.

**Exhaustiveness.** If no guard is true, the token stays in `p_in` forever (silent deadlock). The mandatory default flow prevents this.

**Priorities (alternative).** CPN Tools supports transition priorities: a lower-priority `t_default` fires only if no higher-priority transition is enabled. This is convenient when negating a condition is awkward, but priorities change the semantics and weaken some classical analyses. Complementary guards are preferred when formal verification matters.

### 5.5 OR-join and dead-path elimination

After an `ALL` split, a plain AND-join deadlocks, because it would wait for branches that never started. Instead:

- when the dispatcher skips branch *i*, it produces a token in `skipped_i`
- for each branch, two transitions lead to the same place `ok_i`: `end_i → ok_i` (branch executed) and `skipped_i → ok_i` (branch never started)
- the join waits for `ok_1 … ok_n`

The join therefore always receives exactly one signal per branch. After `FIRST`/`LONGEST` only one branch runs, so a merge place is enough.

### 5.6 Remediation and jumps (epochs)

A jump to an anchor must not leave stale tokens in concurrent branches of the same scope. The **epoch technique** handles this:

- every control token carries the scope's `epoch`
- the re-entry transition increments the scope epoch (in the scope's control record) and produces a token in the target place with the new epoch
- every transition in the scope has a guard `token.epoch == scope.epoch`
- tokens with an old epoch are removed by a generic garbage-collection transition (or, with `SUSPEND`, moved to a suspended place)

This avoids writing one removal transition per place. Static rule WF-7 restricts anchors to the same process definition.

### 5.7 Agents

- agents are tokens in `Agents`, and capability binding is a guard on `t_start`
- an agent that can serve many learners in parallel is read with a test arc. An agent with limited concurrency is a resource place with `maxConcurrency` tokens
- `InteractionTask` subpages carry a turn counter in the colour, with a guard `turn < maxTurns` on the loop and an exit transition when the limit or timeout is reached. This makes termination verifiable

### 5.8 Adaptive tasks and late binding

The adaptive task is a substitution transition with fixed port places (single entry, single exit). At runtime the engine:

1. generates a fragment in the language
2. validates it (§2.10)
3. compiles it to a CPN subpage
4. binds it to the substitution transition and lets the token in

The outer net never changes, and only the subpage content is decided at runtime.

### 5.9 Tooling and verification

- **CPN Tools** does not support modifying the net at runtime. For real execution you need a **dedicated engine** implementing CPN semantics plus late binding of subpages. CPN Tools (or similar) is still useful to **simulate and verify** the static parts, replacing adaptive tasks with stubs or sampled generations.
- **State-space size.** Every distinct value of the state multiplies the reachable markings. Unbounded counters, strings and reals make the space infinite. For verification, use small finite domains and abstract the data at the level that matters for decisions (e.g. "score above/below threshold" instead of the exact score).
- **Properties to check**: soundness of each process definition and generated fragment, absence of deadlocks, liveness, termination of agent interactions, boundedness.
- **Readability.** Keep control flow in arcs and places, and use colours for data only.

---

## 6. Complete example

Concrete syntax is illustrative. `onPrerequisiteFailed` is shorthand for a `BoundaryEvent` with a `PrerequisiteFailedTrigger`. Nodes are in sequence unless stated otherwise.

```yaml
model: sql-course
competences:
  - { id: sql.tables }
  - { id: sql.select }
goals:
  - { id: G-tables, competence: @sql.tables, targetLevel: 0.5 }
  - { id: G1,       competence: @sql.select, targetLevel: 0.7 }
agents:
  - id: tutor-sql
    capabilities: [@tutoring, @hinting]
    tools: [@sql-sandbox]
    permissions: [ { path: learner.mastery, access: READ, scope: ASSISTED } ]
  - id: valutatore
    capabilities: [@assessment-grading]
    permissions: [ { path: learner.mastery, access: WRITE, scope: ALL } ]

process: intro-sql
interface:
  roleParameters:
    - { name: trainer,  role: TRAINER, min: 1, max: 1 }
    - { name: learners, role: LEARNER, min: 2 }
nodes:
  - task: spiegazione
    type: LECTURE
    modality: IN_PERSON
    mode: SHARED
    performers: { TRAINER: "$process.trainer", LEARNER: "$process.learners" }
    resources: [ { resource: @slides-select, usage: REQUIRED } ]

  - adaptive: pratica
    goals: [@G1]
    constraints: [ MaxActivities(4), MaxDuration(60min), AllowedModalities([ONLINE_ASYNC]) ]
    generator: { kind: HYBRID, agent: @tutor-sql }
    exitCondition: "reached(@G1)"
    maxIterations: 2
    fallback: @pratica-standard
    prerequisites:
      - { condition: "mastery(@sql.tables) >= 0.5", goal: @G-tables }
    mode: PER_PARTICIPANT
    completion: { kind: PERCENT, value: "0.8" }
    performers: { LEARNER: "$process.learners" }
    support: [ { agent: "agent(capability: @tutoring)", activation: ON_DEMAND } ]
    tools: [ { tool: @sql-sandbox, roles: [LEARNER] } ]
    onPrerequisiteFailed:
      scope: INDIVIDUAL
      remediation: { adaptive: { goals: "goals($missing)" } }
      reentry: NextFeasible
      maxAttempts: 2

  - task: valutazione
    type: ASSESSMENT
    mode: PER_PARTICIPANT
    completion: { kind: ALL }
    performers: { AGENT: "agent(capability: @assessment-grading)" }
    effects:
      - { target: learner.lastScore, value: "$output.score" }
      - { target: "learner.mastery[@sql.select]",
          value: "greatest(learner.mastery[@sql.select], $output.score)" }

  - task: peer-review
    type: FEEDBACK
    mode: PER_PARTICIPANT
    completion: { kind: ALL }
    performers:
      LEARNER: "$self"
      reviewer: { role: TRAINER, binding: "peer($self)" }

  - anchor: pre-discussione

  - task: discussione-finale
    type: DISCUSSION
    modality: IN_PERSON
    mode: SHARED
    performers: { TRAINER: "$process.trainer", LEARNER: "$process.learners" }
```

---

## 7. Open decisions

| # | Question | Current position |
| --- | --- | --- |
| 1 | Who generates adaptive fragments (rules, LLM, hybrid), and how much freedom do they have? | Configurable per `GeneratorSpec`. Validation is mandatory regardless |
| 2 | Granularity of the learner model | Mastery per competence + schema attributes. Finer means more adaptivity but more states |
| 3 | Default cancellation semantics on jumps (`CANCEL` vs `SUSPEND`) | Explicit per handler, mandatory inside parallel blocks |
| 4 | Primary concrete syntax (textual, graphical, both) | Textual used in examples. Textual is easier to generate and version |
| 5 | Deterministic rule for `peer()` | To be defined by the engine (rotation, or pairs from `GROUP_FORMATION`) |
| 6 | Effects on `learner.*` inside `PER_GROUP` | Applied to every member. To be confirmed |
| 7 | Mixed prerequisites (with and without `goal`) before an adaptive remediation | Forbidden statically (WF-14). Alternative: runtime fallback |
| 8 | Engine | Dedicated engine with CPN semantics + late binding. CPN Tools for simulation/verification of static parts |
