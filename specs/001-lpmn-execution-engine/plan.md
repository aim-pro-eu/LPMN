# Implementation Plan: LPMN Execution Engine

**Branch**: `001-lpmn-execution-engine` | **Date**: 2026-12-17 | **Spec**: [spec.md](./spec.md)

## Summary

Extend the prototype in `src/engine/` into an engine that stores numbered models, runs many courses from them, and survives restarts and its own updates. Parsing, expressions, execution, the gateway and the HTTP interface exist and are tested. The work is in what they lack:

1. **one complete validator**, with static types and a soundness check for fragments;
2. **saved state** in SQLite, instead of replaying every past command;
3. **models in the API**, with versions, and the deployment file split in two.

The specification is amended first. Decisions and measurements: [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.13 or later; JavaScript without dependencies for the existing console

**Primary Dependencies**: PyYAML, already used. Nothing new.

**Storage**: SQLite through the standard library, one file (R1)

**Testing**: `unittest` and the course simulator

**Target Platform**: one macOS or Linux computer; TLS by a web server in front

**Project Type**: library with a web service and command-line tools

**Performance Goals**: SC-005 to SC-008: checking an example within 2 s; 95% of results acknowledged within 1 s with 100 courses of 30 people; deadlines within 5 s; restart within 1 min

**Constraints**: no accepted command lost or applied twice; same inputs, same execution; the engine library stays free of clock, network and storage

**Scale/Scope**: about 100 running courses and 3,000 people; hundreds of commands per course

No item needs clarification.

## Constitution Check

*Checked before research and again after design: no violation.*

| Principle | Result | How |
| --- | --- | --- |
| I. Specification is the authority | Pass | Phase A amends `lpmn-api.md` and `lpmn-runtime.md` before any code uses the new features. `agents` limits, which the prototype reads without a basis in the API document, enter it too. Open questions stay listed in the README |
| II. Changes propagate | Pass, with one condition | Phase A and the code that implements it are merged together. Nothing in phase A changes the metamodel, so the Jjodel files are not affected |
| III. Examples are references and tests | Pass | The new type checker must accept all six. If one fails, the specification decides which is wrong, and no example is changed only to pass |
| IV. Jjodel artefacts are generated | Pass | Not touched |
| V. Code quality | Pass | Two partial validators become one. No new dependency. Each new module has one purpose |
| Technical constraints | Pass | Python and `uv`; synthetic data only. `.gitignore` does not cover stores and token files yet: phase D adds them, since they hold learners' work and secrets |
| Quality gates | Pass | The three commands keep their names and meaning |

## Project Structure

### Documentation (this feature)

```text
specs/001-lpmn-execution-engine/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api-amendment.md     # models, versions, agent identifier
│   ├── configuration.md     # engine configuration, deployment rules
│   ├── snapshot.md          # saved state of a course
│   └── commands.md          # command line
├── checklists/requirements.md
└── tasks.md                 # made by /speckit-tasks
```

### Source Code (repository root)

```text
src/engine/
├── lpmn_engine/             # pure library: no clock, network or storage
│   ├── expr.py              #   expressions: whole mastery map added
│   ├── model.py             #   reads YAML, keeps locations; rules move out
│   ├── types.py             # + type inference (R7)
│   ├── validate.py          # + every rule of metamodel §12 (R6)
│   ├── soundness.py         # + fragments (R8)
│   ├── state.py             #   agentId
│   ├── engine.py            #   declared fields per frame; no command journal
│   ├── snapshot.py          # + state to JSON and back (R2, R3)
│   └── api.py               #   commands, work items, events; no replay
├── lpmn_config.py           # + engine configuration and deployment rules (R9)
├── lpmn_store.py            # + SQLite, in place of FileStore (R1, R12)
├── lpmn_gateway.py          #   many models; state from the store
├── lpmn_server.py           #   /models
├── lpmn_admin.py            # + save, list, delete (R12)
├── simulate.py              #   restores after every command, on request
├── console/                 #   picks a model
└── tests/
    ├── fixtures/            # + broken models, snapshots of each format
    └── test_*.py            # + validate, types, soundness, snapshot, store, adaptive, load
src/tools/check_v5.py        #   command over validate.py
deployments/
├── engine.yaml              # + replaces the adapters of SCN01-console.yaml
└── SCN01-rules.yaml         # + replaces the rest of it
docs/lpmn-api.md, docs/lpmn-runtime.md    # amended first
```

`+` is new.

**Structure Decision**: keep the present layout. The pure library stays apart from the parts that touch disk, network and time, because the tests and the simulator depend on that.

## Phases

Each phase ends with the three gates passing.

| Phase | Delivers | Depends on | Stories | Requirements |
| --- | --- | --- | --- | --- |
| **A. Specification** | the amendments of [api-amendment.md](./contracts/api-amendment.md) and [configuration.md](./contracts/configuration.md) | approval | all | FR-001, FR-019, FR-025, FR-032 |
| **B. Validation** | `types.py`, `validate.py`, locations, `check_v5.py` on top | – | 1 | FR-003 to FR-009 |
| **C. Saved state** | `snapshot.py`, and the simulator's restore after every command | – | 3 | FR-012, FR-020, FR-030 |
| **D. Storage** | `lpmn_store.py`, gateway on it, deletion, `.gitignore` entries | C | 2, 3 | FR-011 to FR-015, FR-020 to FR-023, FR-030, FR-031 |
| **E. Models and HTTP** | versions, split configuration, `/models`, console | A, B, D | 1, 4 | FR-018, FR-019, FR-024 to FR-028 |
| **F. Agents and fragments** | soundness, fragment records, agent identifier | A, B, D | 5 | FR-016, FR-017, FR-032 |
| **G. Proof** | interruption, update, load and malformed-input tests; README and API document brought up to date | all | all | FR-029, SC-001 to SC-010 |

[tasks.md](./tasks.md) orders the work by user story. It brings two parts forward into its foundation, because checking and storing models needs them: the storage of model versions (from D and E) and the split configuration (from E).

B and C are independent and can start at once, before A is approved. C comes early because it carries the most risk: if state cannot be restored exactly, the rest of the design changes.

## Risks

| Risk | Sign | Response |
| --- | --- | --- |
| Part of the state is left out of the snapshot | the simulator's restored course differs | declared fields, checked by a test (R2) |
| The type checker refuses a reference example | gate 1 fails | decide from the specification and raise it (Principle III) |
| A stricter validator stops a running course after an update | a course does not restore | stored models are read but not validated again (R4) |
| Exploring a fragment takes too long | over 50,000 states | refuse it with that reason (R8) |
| The gateway keeps all past work in memory | slow with 100 courses | only running courses are loaded, and lookups are per course |

## Complexity Tracking

No violation to justify.
