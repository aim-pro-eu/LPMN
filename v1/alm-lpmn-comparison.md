# ALM and LPMN: analysis, comparison and integration proposal

**Status:** working draft, 5 Dec 2026.
**Sources:** `aim-pro-eu/AIM-PRO-AILiteracy` at commit `7384f35` (1 Dec 2026), mainly
`docs/resources/metamodello-agnostico-apprendimento.json` (ALM 1.0.0, the normative contract),
`docs/architecture/alm-model.md`, `docs/architecture/system-overview.md`,
`docs/architecture/agentic-network-decisions.md`, `docs/aimpro/alm-convergence-proposal.md`,
`learning/` (`rules.py`, `assessment.py`, `planning.py`, `decisions.py`, `learner.py`),
`agent_system/orchestrator.py`, and the AIM-PRO jjodel megamodel export of 4 Nov 2026.
On the LPMN side: [learning-process-language-spec.md](learning-process-language-spec.md).

---

## Contents

1. [ALM in brief](#1-alm-in-brief)
2. [ALM metamodel](#2-alm-metamodel)
3. [ALM execution model](#3-alm-execution-model)
4. [Comparison with LPMN](#4-comparison-with-lpmn)
5. [Conflicts to resolve](#5-conflicts-to-resolve)
6. [Integration options](#6-integration-options)
7. [Recommended integration: LPMN as ALM's process layer](#7-recommended-integration-lpmn-as-alms-process-layer)
8. [Roadmap](#8-roadmap)
9. [Changes required to each specification](#9-changes-required-to-each-specification)
10. [Open questions](#10-open-questions)

---

## 1. ALM in brief

ALM (**Agnostic Learning Metamodel**) is the reference model of the AIM-PRO AI-Literacy prototype.
The system uses AI agents to design learning paths and deliver them, with humans in control.
Its guiding rule is **"agents propose, people decide, ALM records."**

- **Two modes.** `PREPARATION` builds a course from an AIM-PRO scenario. The order is sources, then a
  Curator syllabus, then Evaluator assessments and rubrics, then Teacher explanations and Trainer
  practice, then a frozen release. `LEARNING` is an activated delivery: learners practise, submit
  attempts and talk to agents (Teacher, Trainer, Socratic coach), and an assessor reviews draft evaluations.
- **Normative artifact.** A single declarative JSON contract (ALM 1.0.0) with 29 entity types and
  8 value types. It also has closed vocabularies, a worker taxonomy, operating policies, a 10-stage
  request workflow and 21 normative rules (R01–R21). An Ecore view (`alm.ecore`) exists, and an
  identical `alm` package appears in the AIM-PRO jjodel export. Nothing instantiates that package yet.
- **Implementation.** Python with Pydantic records, a versioned entity store (SQLite/PostgreSQL),
  FastAPI Authoring and Learner APIs, Keycloak, and a job worker running CrewAI agents. Retrieval goes
  through MCP over a WP3 corpus. There are studio and learner web apps.

In one sentence: **ALM governs *what is true, who may change it, and on what evidence*. It does not
govern *what happens next* in a learning path.** LPMN is the opposite: it specifies control flow and
its execution semantics, and it is thin on governance, provenance and assessment.

---

## 2. ALM metamodel

### 2.1 Three layers

| Layer | Content | Mutable at runtime? |
| --- | --- | --- |
| `fixed_contract` | types, cardinalities, categories, invariants, rules | never (R01) |
| `domain_configuration` | versioned definitions: topics, outcomes, paths, activities, strategies, resources, rubrics, rules, policies, agent specializations | only through a proposal and an authorized human decision |
| `execution_state` | contexts, participants, occurrences, evidence, evaluations, proposals, decisions, task plans, state changes | only through authorized application control |

All entities have `id`, `version` and `provenance` (origin, sources, responsible party, rationale).
References are **exact** `EntityRef(type, id, version)`. A reference never means "latest".

### 2.2 Domain configuration (16 types)

| Group | Types | Notes |
| --- | --- | --- |
| Knowledge | `DomainModel`, `Topic` (parent/related hierarchy), `LearningOutcome` (statement, **textual** `targetLevel`, `achievementRule`, `verificationRule`), `OutcomeGroup` (required and optional) | Outcomes are observable results. Topics are subjects. |
| Prerequisites | `Prerequisite` (`dependent`, `requiredTarget`, `kind` ∈ MANDATORY / RECOMMENDED / CO_REQUISITE / RECOMMENDED_SEQUENCE, `satisfactionRule`) | Pedagogical relation, distinct from worker-task dependencies |
| Path | `LearningDesign` (outcomes, `root`, strategies, assessment specs) → `ProcessNode` (`PHASE` with ordered `children` and `composition` ∈ SEQUENTIAL / INDEPENDENT, or `UNIT` with `activities`; `completionRule`) | **A tree**, not a graph. No gateways, loops or events. |
| Activity | `ActivityDefinition` (instruction, `intent` ∈ EXPLAIN / PRACTICE / CURATE / ASSESS / SOCRATIC_GUIDANCE, `format` ∈ EXPOSITION / GUIDED_DIALOGUE / CHOICE / … / CRITERIA_BASED_PRODUCT, outcomes, resource requirements, expected evidence, assessment spec, strategies) | Reusable. Execution is recorded separately. |
| Pedagogy | `Strategy` (name, family, rationale) | Strategies are model data, e.g. the AIM-PRO iSQD families |
| Resources | `ResourceRequirement`, `Resource` (content or locator, topics, outcomes, `derivedFrom`, usage conditions) | Approval for a context lives in `ResourceBinding` (execution state). |
| Assessment | `AssessmentSpecification` (activities, outcomes, allowed evidence, answer key, rubric, decision rule), `Rubric` → `RubricCriterion` → `RubricLevel` | Weights, scores and aggregation exist only if configured explicitly |
| Rules | `RuleDefinition` (purpose, inputs, **textual** condition, outcome, `unknownBehavior`, `approvalRequirement`) | "Declarative criterion … no embedded code" |
| Governance | `PolicySet` (source scopes, approval conditions, permissions, operating limits), `AgentSpecialization` (registry name, category, role, topics, competence scope, skills, `CapabilityGrant`s) | |

### 2.3 Execution state (13 types)

| Group | Types |
| --- | --- |
| Delivery | `ExecutionContext` (mode, status DRAFT/ACTIVE/PAUSED/CLOSED, pinned models and design, participants, policy, bindings, occurrences, learning states), `Participant` (humans only, with contextual `HumanRole`s: LEARNER, CONTENT_RESPONSIBLE, ASSESSOR, OBSERVER, ADMINISTRATOR), `ResourceBinding` |
| Learner record | `ActivityOccurrence` (learner, activity, process node, `attemptKey`, status NOT_STARTED/IN_PROGRESS/COMPLETED/SKIPPED, evidence), `LearningEvidence` (kind, content, outcomes), `Evaluation` (FORMATIVE/FORMAL, criterion judgments, `assistedBy` agent, `humanDecision`), `LearningState` (per learner × outcome: **progress** NOT_OBSERVED/IN_PROGRESS/ACQUIRED, **verification** UNVERIFIED/PENDING_CONFIRMATION/VERIFIED) |
| Governance | `ChangeProposal` (targets, candidate definitions, base version, payload key), `HumanDecision` (APPROVE/REJECT/REQUEST_REVISION on an exact payload), `StateChange` (base version → new version, cause, authorization basis) |
| Agents | `TaskPlan` (the Lead's plan), `WorkerTask` (step: specialization, intent, brief, expected output, `dependsOn`), `TaskResult` (PENDING/SUCCEEDED/FAILED/SKIPPED, proposals, citations, coverage) |

### 2.4 Agent model

- **Closed worker taxonomy:** 4 categories (TEACHER_TRAINER, CURATOR, EVALUATOR, SOCRATIC) and
  5 roles (TEACHER→EXPLAIN, TRAINER→PRACTICE, CURATOR→CURATE, EVALUATOR→ASSESS,
  SOCRATIC→SOCRATIC_GUIDANCE). Each role has fixed output kinds. Only the Curator and the Evaluator may emit
  `CHANGE_PROPOSAL`.
- **Architectural components that are not agents:** Lead (plans, reviews, synthesizes; no tools),
  Orchestrator (application control), TaskTool, registry, validators.
- **No agent-to-agent communication.** Delegation is off, each step creates a fresh worker with no
  memory, and context passes only through the Orchestrator. Retrieval is done *by the host* before
  the worker runs. Authoring agents run with no tools at all.
- **Five contract layers** are checked by code: configuration, task, output type, content checks
  (codes such as R07/R09/R16/R18) and the Lead's semantic verdict. Authoring drafts get at most 3 attempts.

---

## 3. ALM execution model

ALM has **two execution models**, plus a lifecycle for content.

### 3.1 Request cycle (agent orchestration)

Each learner or author request runs one finite cycle:

```text
U request → C load versioned snapshot → V validate structure/readiness
  → P plan (Lead proposes a DAG; code authorizes, orders topologically)
  → [R retrieve → A run worker → check + Lead review]*   (sequential, per step)
  → S checks + synthesis → O response (ANSWER/PROPOSAL/CLARIFICATION/PARTIAL/FAILURE)
  → H human decision (only if required) → D state update
```

- Implemented as a fresh CrewAI `Flow` per request. The plan is a DAG executed **sequentially** in stable
  topological order (ARC_ORDER). "INDEPENDENT" composition never implies concurrency.
- A failed step causes its dependants to be SKIPPED. There are no automatic retries or replanning, and no open loops.
- For one explicit activity, the plan is derived deterministically without the Lead (D39).
- **Adaptation** is defined as "a reasoned choice of the next task or a new plan after available
  observations." The contract states explicitly that it does **not** introduce "loops or executable
  guards into the existing PlanStep."

### 3.2 Content and delivery lifecycle (governance)

```text
proposal (AWAITING_DECISION) → HumanDecision (APPROVE | REJECT | REQUEST_REVISION→DRAFT)
  → separate application (APPLIED, or STALE if the base version changed)
release → delivery import → bindings/policy → activation → learner interactions
  → submissions (ActivityOccurrence + LearningEvidence) → proposed Evaluation → human review → LearningState
```

Approval and application are separate events. Every write goes through `LearningService` with an
expected base version (optimistic concurrency). History is never rewritten, and a delivery stays pinned to its release.

### 3.3 Learner path: no engine

This is the most relevant finding for LPMN:

- No component computes "which activity is enabled next". The learner app shows the `ProcessNode`
  tree, the learner chooses an activity, and `submit_attempt` records an IN_PROGRESS occurrence.
- `MANDATORY` prerequisites are checked as **readiness** (BLOCKING finding). RECOMMENDED ones
  produce warnings. A failure blocks the task and "propose[s] prerequisite review or diagnosis".
  No remediation path or re-entry exists.
- `RuleDefinition` conditions are text. At runtime the engine binds *named Python handlers* to rule
  refs (`RuleBindings = dict[EntityRef, Callable]`). Only `all_true`, `all_completed` and
  `answer_key_match` exist. Rule evaluation is **three-valued**: SATISFIED, NOT_SATISFIED or UNKNOWN, and
  any missing input, unbound rule or exception gives UNKNOWN.
- `derive_activity_status` and `derive_learning_state` compute node completion and outcome state
  from occurrences and evaluations. ACQUIRED needs both `achievementRule` and `decisionRule`.
  VERIFIED also needs FORMAL mode, `verificationRule` and a valid human approval.

---

## 4. Comparison with LPMN

### 4.1 Overall stance

| Dimension | ALM | LPMN |
| --- | --- | --- |
| Primary concern | Governance, provenance, evidence, human authority over AI output | Control flow, coordination of people and agents, adaptation, formal semantics |
| Formal semantics | Prose rules R01–R21 plus code checks. The workflow "does not implement an engine". | Every construct translates to Coloured Petri Nets, with soundness verified by state-space exploration |
| Lifecycle coverage | PREPARATION (authoring) and LEARNING (delivery) | Delivery only. Authoring is out of scope. |
| Status | Implemented, tested, with real authoring runs (SCN01) | Specification draft |
| Representation | Normative JSON, with Ecore and jjodel views | Class notation that maps to Ecore (§2.2), with YAML-like concrete syntax |

### 4.2 Concept-by-concept

| Concept | ALM | LPMN | Assessment |
| --- | --- | --- | --- |
| Competence / topic | `Topic` (hierarchy + related) | `Competence` (hierarchy) | Equivalent. ALM `Topic` ≈ LPMN `Competence`, and both map to AIM-PRO `Competency`. |
| Goal | `LearningOutcome` (statement, **text** targetLevel, achievement/verification rules), `OutcomeGroup` | `LearningGoal` (competence, **Real** targetLevel, Bloom) | Similar. ALM is qualitative and rule-based, LPMN is numeric. ALM has no Bloom level, and LPMN has no outcome groups. |
| Path structure | Tree: PHASE (SEQUENTIAL / INDEPENDENT) → UNIT → activities | Graph: tasks, events, gateways (FIRST/LONGEST/ALL), joins (AND/XOR/OR), anchors, loops, message flows, boundary events | ALM's tree is a **strict subset** of LPMN's block-structured processes |
| Hierarchy | ProcessNode recursion | `CompositeTask` → `ProcessDefinition` with `RoleParameter` interface | LPMN is richer (parametric roles, single entry and exit) |
| Activity | `ActivityDefinition` (intent, interaction format, evidence, assessment spec, strategies) | `Activity` subclasses with `ETaskType`, mode, modality, duration, effects, outputs, tools | Overlapping but on different axes. ALM describes *what the learner does pedagogically*, LPMN *how it executes*. |
| Activity typing | `Intent` (5) × `InteractionFormat` (8) | `ETaskType` (9) | Mapping is partial, see §7.3 |
| Prerequisite | dependent, requiredTarget (outcome), **kind** (4), satisfactionRule (text) | condition (typed predicate), `evaluatedOn` (participant/group/process), goal | Complementary. ALM has kinds, LPMN has scope and executable conditions. |
| Rules / conditions | `RuleDefinition` text plus bound handlers, three-valued | Typed, pure, terminating expression language. A null predicate counts as false. | LPMN can provide the formal body ALM lacks, but the logic is two-valued (see §5.2) |
| Learner model | `LearningState` per outcome: progress × verification, derived from evaluations and rules | `mastery[c]: Real` plus schema attributes, written directly by `Effect`s | **Conflict**, see §5.1 |
| Evidence | `LearningEvidence` (7 kinds), linked to occurrence, attempt and outcomes | runtime `Evidence` record (value, kind, source) | ALM is richer and normative |
| Assessment | `AssessmentSpecification`, `Rubric`/criteria/levels, `Evaluation` FORMATIVE/FORMAL, `CriterionJudgment` | `ASSESSMENT` task type + `OutputSpec` + effects | **LPMN gap**: no rubrics or evaluation modes |
| Human roles | LEARNER, CONTENT_RESPONSIBLE, ASSESSOR, OBSERVER, ADMINISTRATOR (contextual) | TRAINER, LEARNER (interchangeable per activity) | Different granularity, and a name clash on TRAINER (§5.3) |
| Agents | `AgentSpecialization`: closed category and role, topics, CapabilityGrant. Lead and Orchestrator are architectural. | `AgentProfile`: open capabilities, tools, state permissions, concurrency. Role AGENT. | ALM is closed and least-privilege, LPMN is open and capability-based |
| Agent interaction | None directly. Lead plans, Orchestrator mediates, sequential DAG. | `InteractionTask` DELEGATION / REVIEW / CONSENSUS with maxTurns and timeout | ALM's worker→Lead review (≤3 attempts) is an instance of LPMN REVIEW |
| Agent support during a human task | Learner requests are served on demand by the request cycle | `SupportAssignment` ON_DEMAND / PROACTIVE | Equivalent for ON_DEMAND. ALM has no PROACTIVE equivalent. |
| Adaptation | Lead re-plans per request. No generated process structures and no executable guards. | `AdaptiveTask`: generated fragments in the same language, validated, compiled and late-bound | **Conceptual tension**, see §5.4 |
| Remediation | Block the task and propose diagnosis or review | `RemediationHandler` + `ReentryPolicy` (Retry/Skip/ToAnchor/NextFeasible), epochs | **ALM gap** |
| Groups / social modes | Not modeled. Occurrences are per learner. | SINGLE / PER_PARTICIPANT / PER_GROUP / SHARED, groups, completion conditions | **ALM gap** |
| Resources | `ResourceRequirement`, `Resource` with provenance, `ResourceBinding` approval per context, `Citation` | `EducationalResource` (uri, covers, difficulty), `PhysicalResource` (capacity), `ResourceUsage` | ALM is stronger on provenance and approval, LPMN on physical capacity and usage |
| Tools | Only read-only `search_documents`, executed by the host | `Tool` with I/O schemas, effects, sync/async; `ToolAccess`, `ServiceTask` | LPMN is richer. ALM is deliberately minimal. |
| Strategy | `Strategy` (families such as iSQD) | none | **LPMN gap** |
| Time / modality | `estimatedDuration` (text), `schedule` (text) | `DurationSpec`, timers, `EModality` | **ALM gap** |
| Versioning | Every entity versioned; exact refs; releases; staleness | ids only; `origin` AUTHORED/GENERATED | **LPMN gap** |
| Human approval | `ChangeProposal` → `HumanDecision` → `StateChange`, the backbone of the system | `APPROVAL` task type (optional) | **LPMN gap** |
| Runtime records | ExecutionContext, ActivityOccurrence, Evidence, Evaluation, TaskPlan/Result, StateChange | ProcessInstance, ActivityInstance, LearnerModel, Evidence, GeneratedFragment, RemediationRecord, ToolCall, LogEntry | Large overlap with different authority. See §7.5. |

### 4.3 What each one does better

**ALM is stronger on**

- governance: proposal, decision and application, exact payload review, stale detection
- versioning and provenance of every entity
- assessment: rubrics, evidence kinds, formative vs formal, the distinction between acquisition and verification
- least-privilege agent architecture and output contracts
- separation between epistemic facts. Task success, activity completion, acquisition and verification are four different facts.
- an implemented runtime

**LPMN is stronger on**

- control flow expressiveness: gateways, loops, events, anchors, messages
- formal execution semantics and verifiability (CPN, soundness, deadlock freedom)
- an executable, typed expression language
- remediation and re-entry
- adaptive generation of process structure
- collective modes (groups, shared, per participant) and completion conditions
- time, modality and physical resources
- inter-agent interaction patterns with guaranteed termination

---

## 5. Conflicts to resolve

These are real incompatibilities. Integration must decide each one explicitly.

### 5.1 Who may change learner knowledge state

LPMN lets activities write `learner.mastery[...]` through `Effect`s. The §6 example gives agent
`valutatore` `WRITE` on `learner.mastery` with scope `ALL`. ALM forbids exactly this:

- no agent may "mark a competency acquired, verified or completed" (§6.6 of the system overview, ARC_NO_WRITE)
- ACQUIRED requires approved rules and an Evaluation over admissible evidence (R12)
- VERIFIED also requires FORMAL mode and human confirmation (R13)

**Resolution.** Split LPMN state into two kinds:

- **Operational state** (`attempts`, `preferredModality`, `context.groups`, `remainingTime`, …).
  Engine-owned and writable by `Effect`s as today. In ALM terms these are "automatic records" allowed by policy.
- **Epistemic state** (mastery, progress, verification). Read-only in expressions. It changes only
  through ALM `Evaluation` → rules → (optional) `HumanDecision` → `StateChange`. An agent `ASSESSMENT`
  task produces an *Evaluation proposal*, not an effect on mastery.

### 5.2 Two-valued vs three-valued logic

LPMN treats a null predicate as false. ALM requires UNKNOWN ≠ SATISFIED. It also requires that UNKNOWN on a
prerequisite leads to *diagnosis* rather than blocking or remediation (R05: "do not block a diagnosis
that does not depend on the outcome not yet acquired").

**Resolution.** Keep two-valued guards inside the CPN. Give prerequisite and rule evaluation three
outcomes, which compile to three complementary transitions: `satisfied`, `not_satisfied` → remediation,
`unknown` → a diagnosis path (a new boundary trigger, e.g. `PrerequisiteUnknownTrigger`, defaulting to
an ASSESSMENT/diagnostic task). Use Kleene semantics for `and`/`or`/`not` over `unknown`.

### 5.3 Role vocabulary clash

In LPMN, `TRAINER` is a **human** role. In ALM, `TRAINER` is an **agent worker role** (guided practice), and
the human roles are CONTENT_RESPONSIBLE, ASSESSOR, and so on. The same word means opposite things.

**Resolution.** Rename LPMN's human role. Suggested: `INSTRUCTOR`, or reuse ALM's `HumanRole` set, extended
with `INSTRUCTOR` for delivery. Map LPMN `AGENT` + `AgentProfile` to ALM `AgentSpecialization`, where
capability-based binding resolves over `(category, role, topics, CapabilityGrant)`.

### 5.4 Real-time generation vs human authority

LPMN's `AdaptiveTask` generates process fragments at runtime. In ALM, *any* change to
`domain_configuration` needs a proposal and a human decision. The contract also states that adaptation
does not introduce loops or executable guards into PlanStep.

**Resolution: pre-authorized envelope.**

- The `AdaptationSpec` is domain configuration and is approved by the content responsible like any other
  definition: its goals, constraints, `resourcePool`, generator and fallback.
- A generated fragment is **execution state** scoped to one learner or group in one context. It is not a new
  `LearningDesign` version. It is valid only if it stays inside the approved envelope: LPMN validation plus
  ALM R06/R07/R08, and a `resourcePool` limited to approved `ResourceBinding`s of the LEARNING context.
- ALM's `humanAuthority.ordinaryInteraction` already allows exercises and formative feedback "under
  already authorized policies without an additional human decision on every turn". The envelope is that
  authorized policy, recorded as `RuleDefinition.approvalRequirement` / `PolicySet.approvalConditions`.
- Guards stay in the **process layer** (LPMN), not in ALM's `TaskPlan`/PlanStep, so the ALM contract
  statement is respected as written. This interpretation needs the owner's confirmation (§10).

### 5.5 Concurrency

ALM requires sequential, stable topological execution of agent steps (ARC_ORDER). LPMN allows
concurrent branches. These are compatible: CPN uses interleaving semantics, so the engine can fire
one transition at a time. The constraint applies to *agent steps inside one request*, not to the
progress of different learners.

### 5.6 Mastery representation

LPMN uses `Real ∈ [0,1]` with a numeric `targetLevel`. ALM uses categorical progress and verification,
with a textual targetLevel and rules. Options:

1. Expose ALM state in LPMN expressions through new built-ins (`progress(@o)`, `acquired(@o)`,
   `verified(@o)`), and define `mastery(c)` as a *derived* value computed by an approved
   `RuleDefinition` over evaluations. This is recommended.
2. Add a numeric mastery to ALM `LearningState`. This needs a WP2 learner-model decision (Q8 / topic 5 in the
   decision register), and ALM currently refuses to move on it before that.

---

## 6. Integration options

| Option | Idea | Pros | Cons |
| --- | --- | --- | --- |
| **A. LPMN as ALM's process layer** (recommended) | LPMN `ProcessDefinition` becomes the formal body of ALM `LearningDesign`. LPMN expressions become the formal body of ALM `RuleDefinition`. A CPN engine sits beside ALM's Orchestrator. ALM stays the authority for state, governance and agents. | Fills ALM's biggest gaps (sequencing, remediation, groups, verification) without touching its governance. Reuses an implemented runtime. Fits the AIM-PRO convergence K2 (definitions as jjodel instances). | Needs an ALM contract change (1.1), the conflict resolutions in §5, and a new engine component |
| **B. ALM inside LPMN** | LPMN absorbs ALM's concepts: proposals, decisions, versioning, rubrics, evaluations, strategies | One self-contained language | Duplicates an implemented, tested system. Large spec growth. Loses AIM-PRO alignment. |
| **C. Loose coupling** | Independent systems, with an exporter from ALM `LearningDesign` to LPMN for simulation and verification only | Cheap. No ALM change. | No runtime benefit. Two sources of truth for paths. |
| **D. LPMN models ALM's own processes** (complementary) | Use LPMN to describe ALM's PREPARATION pipeline (Curator → Lead review → APPROVAL → apply → Evaluator → …) and the request cycle U→…→D | Verifies ALM's governance workflows (no deadlock, approval always before apply). A good LPMN case study. | Does not by itself improve learner delivery |

**Recommendation:** A, with C as its first deliverable (§8 phase 1) and D as an LPMN validation case study.

---

## 7. Recommended integration: LPMN as ALM's process layer

### 7.1 Architecture

```text
Learner app / Studio
   → Learner API / Authoring API
       → LearningService (authority, unchanged) ── ALM store (versioned entities)
            ├── Process Engine (NEW): CPN semantics + late binding
            │      marking = projection of ALM execution state (small, §4.8 of LPMN)
            │      human task completion  ← submit_attempt / decisions (external events)
            │      agent task start       → Orchestrator request (existing U→…→D cycle)
            │      guard evaluation       → LPMN expression evaluator over ALM snapshot
            └── Orchestrator + Lead + workers (unchanged contracts)
```

- **Transitions that change state** call `LearningService` with the expected base version.
  `commit_change(expected_version=…)` gives the atomic consume-and-produce of a CPN firing.
- **Agent tasks** in LPMN become ALM `LearningRequest`s. The Lead/Orchestrator cycle implements
  `t_start → running → t_complete`, and `TaskResult` SUCCEEDED/FAILED fires the completion or `ErrorTrigger`.
  Every existing contract (output types, R07/R09/R16/R18, Socratic constraint) still applies.
- **Human tasks** complete on ALM events: submitted evidence, an applied evaluation, or a HumanDecision.
  An LPMN `APPROVAL` task *is* an ALM `HumanDecision` on a `ChangeProposal`.
- **What the learner may do next** is the set of enabled transitions for that learner's tokens. This
  replaces free navigation of the tree, or constrains it when the policy says so.

### 7.2 Definition-level mapping (domain configuration)

| LPMN | ALM | How |
| --- | --- | --- |
| `Model` | `DomainModel` (+ `PolicySet`, `AgentSpecialization`s) | LPMN `Model` content is split across ALM definitions |
| `ProcessDefinition` | `LearningDesign` | Add `LearningDesign.process: ProcessDefinition?`, or make ProcessDefinition a new domain-configuration entity referenced by LearningDesign. Versioned and released like every definition. |
| `ProcessNode` tree (existing data) | → LPMN | Lossless compilation: PHASE SEQUENTIAL becomes a sequence of `CompositeTask`s. PHASE INDEPENDENT becomes `ParallelGateway` + AND join, or an ad-hoc set with a completion condition. UNIT becomes a `ProcessDefinition` whose tasks reference its `ActivityDefinition`s. `completionRule` becomes a `CompletionCondition`/join. |
| `Task` | `ActivityDefinition` | Add `Task.activity: Ref<ActivityDefinition>` and drop the duplicated fields. LPMN keeps only execution aspects (mode, performers, duration, modality, boundary events). `contributes` is derived from `ActivityDefinition.outcomes`. |
| `Competence` / `LearningGoal` | `Topic` / `LearningOutcome` | Reuse ALM. Add optional `bloomLevel` to `LearningOutcome`, and keep `targetLevel` text unless §5.6 option 2 is chosen. |
| `Prerequisite` | `Prerequisite` | Union: ALM `kind` + `requiredTarget` + LPMN `evaluatedOn`. The formal condition goes in `satisfactionRule.formal`. LPMN WF-14 ("every prerequisite has a goal") holds by construction, because ALM's `requiredTarget` is mandatory. |
| `Predicate` / `ValueExpr` | `RuleDefinition.condition` | Add `RuleDefinition.formal: Expression?`. The text stays authoritative for humans, and `unknownBehavior` / `approvalRequirement` stay. A generic `lpmn_expression` handler joins `all_true` / `all_completed` / `answer_key_match` in `RuleBindings`. |
| `AgentProfile` + `Capability` | `AgentSpecialization` + `CapabilityGrant` | Binding expressions such as `agent(capability: …)` resolve over specialization role, category and topics. `StatePermission` WRITE on epistemic paths is invalid (§5.1). |
| `EducationalResource` | `Resource` (+ `ResourceRequirement`) | Reuse ALM. `ResourceUsage.REQUIRED` maps to `ResourceRequirement.mandatory`. |
| `PhysicalResource` | none | New ALM type (delivery logistics), or kept LPMN-only in the engine |
| `Tool`, `ServiceTask`, `ToolAccess` | `CapabilityGrant` (`search_documents` only) | Keep in LPMN, but ALM least privilege applies: a tool needs a grant in profile ∩ policy (R14/R15) |
| `AdaptationSpec` | none | New domain-configuration entity. It is the approved envelope of §5.4. |
| `RemediationHandler`, `ReentryPolicy`, `Anchor` | none | New, LPMN-only. They fill ALM's "propose diagnosis" gap. |
| — | `Strategy`, `AssessmentSpecification`, `Rubric` | Stay in ALM and are referenced from tasks through `ActivityDefinition` |

### 7.3 Activity typing crosswalk

| LPMN `ETaskType` | ALM `Intent` | ALM `InteractionFormat` (typical) | Performer |
| --- | --- | --- | --- |
| LECTURE | EXPLAIN | EXPOSITION | human instructor, or Teacher agent |
| STUDY | EXPLAIN / CURATE | EXPOSITION | learner (+ Curator support material) |
| EXERCISE | PRACTICE | SHORT_STRUCTURED, CASE_ANALYSIS, … | learner (+ Trainer / Socratic support) |
| ASSESSMENT | ASSESS | CHOICE, MATCHING, …, CRITERIA_BASED_PRODUCT | learner. The Evaluator agent drafts the Evaluation, and an assessor decides. |
| DISCUSSION | — (add SOCRATIC_GUIDANCE for agent-led) | GUIDED_DIALOGUE | shared |
| TRAINER_FEEDBACK / FEEDBACK | PRACTICE (formative) | — | Evaluation FORMATIVE |
| APPROVAL | — | — | `HumanDecision` |
| GROUP_FORMATION | — | — | operational, no ALM intent |

The axes are orthogonal: ALM `Intent` gives the pedagogical purpose, and LPMN `ETaskType` gives the execution form.
Keep both: `ETaskType` on the LPMN task, and `intent`/`format` on the referenced ActivityDefinition.

### 7.4 Agents and interaction patterns

| LPMN | ALM realization |
| --- | --- |
| Agent performer of a task | One Orchestrator request with a direct plan (D39) or a Lead plan |
| `SupportAssignment` ON_DEMAND | Learner question → request cycle restricted to the task's outcomes and bound resources (exists today) |
| `SupportAssignment` PROACTIVE | Engine-triggered request on an event (e.g. a timer, or N failed attempts). New, but uses the same cycle. |
| `InteractionTask` REVIEW | Worker → checks → Lead review, `maxTurns` = ATTEMPTS (3). Exists today. |
| `InteractionTask` DELEGATION | Lead `TaskPlan` (coordinator = Lead). Agents never message each other: `MessageFlow` between agent lanes becomes Orchestrator-mediated transfer of admissible content (ARC_WORKER) |
| `InteractionTask` CONSENSUS | New: several Evaluator steps in one plan, plus an aggregation step by application code. Disagreement goes to `onDisagreement` = assessor `HumanDecision`. |

### 7.5 Runtime mapping (who is authoritative)

The rule: **ALM records are authoritative. The CPN marking is a derived projection** that can be rebuilt from them.

| LPMN runtime | ALM | Note |
| --- | --- | --- |
| `ProcessInstance` (root) | `ExecutionContext` (LEARNING) | Nested process instances are engine-side, linked to the context |
| `ActivityInstance` | `ActivityOccurrence` | `attempt` ↔ `attemptKey`, `subject` ↔ `learner`. `epoch`, aggregate/child and `group` stay engine-side. ALM needs a `group` field if PER_GROUP is adopted. |
| `ActivityState` | `ActivityStatus` | Extend ALM with FAILED/CANCELLED/SUSPENDED or map them to SKIPPED with a cause |
| `LearnerModel` | `LearningState`s + engine-owned operational attributes | §5.1 |
| `Evidence` | `LearningEvidence` + `Evaluation` | Use ALM |
| `GeneratedFragment` | `ChangeProposal` (candidates = generated ProcessDefinition) auto-decided under envelope policy, or a new execution entity | Validation report ↔ `Finding`s |
| `RemediationRecord`, `ToolCall`, `InteractionSession` | engine records + `TaskPlan`/`TaskResult` | |
| `LogEntry` | `StateChange` + event log | ALM's StateChange already has cause, base and new versions |
| `Context` token | ALM context attributes (engine-owned operational part) | |

### 7.6 Example: §6 of the LPMN spec on ALM

- `spiegazione`: a SHARED LECTURE referencing an ActivityDefinition with intent EXPLAIN. Slides are a bound Resource.
- `pratica`: an AdaptiveTask whose approved envelope is goals {G1}, ≤4 activities, ≤60 min,
  ONLINE_ASYNC, and a resourcePool limited to bound resources. The generator is the Lead (planning prompt) or a
  rule-based generator. The prerequisite `mastery(@sql.tables) >= 0.5` becomes
  `acquired(@G-tables)`, ALM `Prerequisite{kind: MANDATORY, requiredTarget: G-tables}`. NOT_SATISFIED leads
  to remediation, and UNKNOWN leads to a diagnostic ASSESS task.
- `valutazione`: learner submissions plus an `EVALUATOR` agent drafting an `Evaluation`. Its
  effects on `learner.mastery` are **replaced** by: an Evaluation proposal → decision rule →
  `LearningState` ACQUIRED (an assessor decision if the policy requires one). `learner.lastScore` stays an
  operational effect.
- `peer-review`: the reviewer binding `peer($self)` with the human role renamed (§5.3). The output is
  `LearningEvidence{kind: PEER_REVIEW}`.

---

## 8. Roadmap

| Phase | Deliverable | Changes ALM runtime? | Value |
| --- | --- | --- | --- |
| 0. Alignment | Decisions on §5.1–5.6 and §10. Role rename in LPMN. Three-valued rule semantics in LPMN §3. | No | Removes blocking conflicts |
| 1. Compiler + verification | `LearningDesign` (ProcessNode tree) → LPMN → CPN. Soundness check of SCN01 and LPO-AI designs. | No (read-only, option C) | First evidence that LPMN adds value to existing ALM data |
| 2. Formal rules | `RuleDefinition.formal` with the LPMN expression language. Generic handler in `learning/rules.py`. Type checking against an ALM-derived schema. | Contract 1.1 (additive field) | Replaces hand-coded handlers. Makes R05/R06/R12 rules checkable. |
| 3. Static process engine | `LearningDesign.process`. CPN engine for gateways, prerequisites (three outcomes), static remediation and re-entry. Learner app shows enabled activities. | Yes, new component | Sequencing and remediation, ALM's largest gap |
| 4. Adaptive tasks | `AdaptationSpec` envelope. Lead or rule-based fragment generation. Validation and late binding. | Yes | Real-time adaptation under governance |
| 5. Collective modes | PER_GROUP / SHARED, groups, CONSENSUS, PROACTIVE support, physical resources | Yes | Classroom and blended delivery |
| ∥ AIM-PRO | `lpmn` jjodel metamodel referencing `alm` (ProcessDefinition, AdaptationSpec, …), aligned with `Scenario.Phase`/`PhaseGroup.isParallel` | n/a | Fits the convergence proposal K2: definitions as jjodel instances |

---

## 9. Changes required to each specification

### 9.1 LPMN

1. Rename the human `TRAINER` role (e.g. `INSTRUCTOR`), or adopt ALM `HumanRole`s (§5.3).
2. Classify state paths as **operational** (writable by `Effect`) or **epistemic** (read-only, changed
   only through evaluations and decisions). Fix the §6 example: `valutatore` loses WRITE on mastery (§5.1).
3. Three-valued prerequisite and rule evaluation, plus `PrerequisiteUnknownTrigger` / diagnosis path (§5.2).
4. Add `Task.activity: Ref<ActivityDefinition>`, and reuse ALM `Topic`/`LearningOutcome`/`Resource`
   instead of redefining them when LPMN is used with ALM (a profile, or an import of the `alm` package).
5. Add `Prerequisite.kind` (MANDATORY / RECOMMENDED / CO_REQUISITE / RECOMMENDED_SEQUENCE). RECOMMENDED
   produces a warning event, not a block.
6. Add `APPROVAL` semantics = an ALM `HumanDecision` on an exact payload, with approval and application kept separate.
7. Add exact versioned references (`EntityRef` with version) for released definitions.
8. Add built-ins `progress(o)`, `acquired(o)`, `verified(o)`, `evidence(a)`, and define `mastery(c)` as derived.
9. AdaptiveTask: state that the `AdaptationSpec` is the approved envelope and that fragments are execution state.
   `resourcePool` ⊆ approved bindings.

### 9.2 ALM (contract 1.1 proposal, additive)

1. `RuleDefinition.formal: Expression?` (LPMN expression language). Text, `unknownBehavior` and
   `approvalRequirement` are unchanged.
2. `LearningDesign.process: Ref<ProcessDefinition>?`, plus new domain-configuration types
   `ProcessDefinition` (LPMN), `AdaptationSpec`, `RemediationHandler`.
3. `ActivityOccurrence.group?` and extended `ActivityStatus` (or causes on SKIPPED), if collective modes are adopted.
4. `Prerequisite.scope` (PARTICIPANT / GROUP / PROCESS).
5. Optional `LearningOutcome.bloomLevel`, and `ActivityDefinition.modality` / structured duration.
6. Clarify in `pedagogicalComposition` that executable guards live in the process layer, never in PlanStep.

---

## 10. Open questions

| # | Question | Decides |
| --- | --- | --- |
| 1 | Does the ALM statement "adaptation … does not introduce loops or executable guards into PlanStep" allow executable guards in a separate, formally verified process layer? | ALM owner |
| 2 | Is the pre-authorized envelope (§5.4) an acceptable form of human authority for runtime-generated fragments, and which `approvalRequirement` should apply per fragment type? | ALM owner, content responsibles |
| 3 | Numeric mastery vs categorical progress (§5.6): who defines the learner model? This is linked to WP2 / decision-register topic 5. | WP2 / WP4 |
| 4 | Should the learner app constrain navigation to enabled activities, or only recommend them? Should this be policy per context? | Pedagogical owners |
| 5 | Is `ProcessDefinition` an ALM entity type (contract change) or an external `lpmn` package referencing `alm`? | ALM and AIM-PRO metamodel owners |
| 6 | Engine technology: a CPN engine alongside CrewAI Flow, or reuse CrewAI Flow / LangGraph (issue #15) as the execution substrate for the compiled net? | Repository owner |
