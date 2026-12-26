# Implementation Plan: A simple programming interface

**Branch**: `004-simple-client` | **Date**: 2026-12-23 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/004-simple-client/spec.md`

## Summary

Add one Python client for adapters, and a local engine that lets a program run courses without a
server. The client uses either through the same two operations, so a program can change from one to the
other. The gateway and its rules stay as they are.

Five additive amendments to `docs/lpmn-api.md` are written first. The guides are then built around the
client, and their examples become tests.

## Technical Context

**Language/Version**: Python (version per `pyproject.toml`); ES modules for the console, as in 002.

**Primary Dependencies**: none new. The client uses only the standard library.

**Storage**: none new. The local engine uses `lpmn_store.Store`, in memory or with a file. No change of
its schema.

**Testing**: `unittest`: new `test_client.py`, `test_local.py` and `test_docs.py`; additions to
`test_api.py`, `test_gateway.py`, `test_models_api.py` and `test_server.py`. Console scenarios in
quickstart.md.

**Target Platform**: as the engine: macOS and Linux (the store uses `fcntl`). The client alone runs
wherever Python does.

**Project Type**: a library beside an existing engine and web service.

**Performance Goals**: none beyond today's. The new tests together take under one minute.

**Constraints**:
- Commands that are valid today keep their effect; stored data does not change (FR-017).
- An adapter's error message never reaches the engine unless its author chose it (FR-009).
- `lpmn_engine` still has no clock, network or files.

**Scale/Scope**: about 250 lines for the client, 80 for the local engine, 60 changed in engine and
gateway, 20 in the console; two guides rewritten, one document added.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
| --- | --- | --- |
| I. Specification is the authority | The amendments are written in `docs/lpmn-api.md` before the code ([contract](./contracts/api-amendment.md)). `limit` and `performer`, which the code had without the document, are now in it. The client is not normative, and the document says so | PASS |
| II. Changes propagate | One change set for the API document, engine, gateway, console, tests, guides and README. The language, the examples and Jjodel are not affected | PASS |
| III. Examples are tests | The six scenarios are played locally and through a server and compared (SC-004). No example model changes | PASS |
| IV. Jjodel generated | Not touched | N/A |
| V. Readability | Two modules with one responsibility each. The abstraction *connection* has two users from the start (R2). Work keeps the names of the API (R5) | PASS |
| Technical constraints | Synthetic people only; no stores or tokens committed | PASS |

Checked again after the design: no change. No deviations.

## Project Structure

### Documentation (this feature)

```text
specs/004-simple-client/
├── plan.md                  # this file
├── research.md              # decisions R1–R13
├── data-model.md            # Client, Work, Receipt, Event, errors, Local engine
├── quickstart.md            # gates and scenarios
├── contracts/
│   ├── api-amendment.md     # the changes to docs/lpmn-api.md
│   ├── client.md            # lpmn_client
│   └── local-engine.md      # lpmn_local
└── checklists/requirements.md
```

### Source code (repository root)

```text
docs/
├── lpmn-api.md                  # §2, §3, §4, §8, §9, §11: amendments a to e
├── lpmn-adapters.md             # rewritten around the client; the messages in a section of their own
├── lpmn-engine-library.md       # local engine first, then CourseApi and models
├── lpmn-engine-internals.md     # new: Engine, records, expressions, types, other modules
└── README.md                    # lists the new document
src/engine/
├── lpmn_client.py               # new
├── lpmn_local.py                # new
├── lpmn_engine/
│   ├── api.py                   # a: actor; c: one shape of work items
│   └── engine.py                # d: all problems of start and add_person
├── lpmn_gateway.py              # b: default rules
├── console/courses.js           # places refusals by details.problems
├── README.md                    # new modules
└── tests/
    ├── test_client.py           # new: errors, sending again, serving, following; 100 courses with faults
    ├── test_local.py            # new: time, file, permissions; six scenarios, local and HTTP
    ├── test_docs.py             # new: the examples of the guides
    └── test_*.py                # amendments; helpers replaced as in R13
```

**Structure Decision**: the layout of 001. Both modules are beside the gateway, outside the package
`lpmn_engine` (R1).

## Phases

- **Phase 0** (research.md): done. No open questions.
- **Phase 1** (design): data-model.md, contracts/, quickstart.md: done.
- **Phase 2** (`/speckit-tasks`): suggested order. Each step leaves the gates passing.
  1. Amendments b and e, document first: the local engine needs default rules, following needs `limit`.
  2. The client over HTTP: commands and errors, then `serve` (US1), then references and `follow` (US2).
  3. The local engine (US3), and the comparison of the scenarios.
  4. Amendments a, c and d, document first, then the console (US4).
  5. The test of the guides on the documents of today, then the documents (US5).
  6. The HTTP helpers of the tests (R13), README, quickstart.

Each amendment is one commit with its code and tests (Principle II), so the document is amended in two
steps and not all at once.

## Risks

| Risk | Answer |
| --- | --- |
| An adapter that only saves models gets all the work of a model saved without rules, and cannot do it | accepted (spec, Clarifications). The receipt has the rules, and the guide warns |
| A test compares a whole work item or refusal, and fails because of new keys | such tests change only in what they expect (SC-005) |
| The local engine and the server drift apart | both are below one client (R2), and the scenarios are compared in every test run |

## Complexity Tracking

None.
