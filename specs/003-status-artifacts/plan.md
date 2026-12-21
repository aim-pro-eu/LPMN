# Implementation Plan: Artifacts in the course status

**Branch**: `003-status-artifacts` | **Date**: 2026-12-21 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/003-status-artifacts/spec.md`

## Summary

Add an *Artifacts* section to the trainer console's Status view (feature 002). It shows every
artifact of the course: one entry per piece of work (latest version, earlier versions as its
history), grouped by type, with authors, agents, activity, time, attributes and content. Content
opens only when it is a web link. A person filter is available, and artifact ids elsewhere in the
view lead to their entries.

The engine already records every artifact and already has a JSON form for one. The change on the
engine side is to report them in the course query, together with the model's artifact types. This
is an amendment to `docs/lpmn-api.md` §2, written first. Everything else is a new console module.

## Technical Context

**Language/Version**: Python (version per `pyproject.toml`) for the engine; plain ES modules,
HTML and CSS for the console, as in 002.

**Primary Dependencies**: none new. Engine: standard library and the existing `lpmn_engine`.
Console: no libraries, no build step.

**Storage**: none new. Artifacts are already in the engine's snapshot (`snapshot.py`, `ARTIFACT`).
The console keeps only view state in memory (data-model.md *Section state*).

**Testing**: `unittest` (`src/engine/tests/test_artifacts.py`, new), `simulate.py` end-of-scenario
check, `test_server.py` script checks; browser scenarios in quickstart.md.

**Target Platform**: the trainer console in a current desktop browser, served by `lpmn_server.py`
on 127.0.0.1.

**Project Type**: an extension of an existing web console and its engine API.

**Performance Goals**: a new artifact visible within 5 s (SC-003). With 200 artifacts, a refresh
every 3 s keeps the trainer's place (SC-004).

**Constraints**:
- CSP stays `script-src 'self'; style-src 'self'`.
- No `innerHTML` (checked by `test_server.py`).
- Only `http:`/`https:` content is ever a link (FR-005).
- No inference from events (FR-011).

**Scale/Scope**: up to 12 learners and about 200 artifacts per course; one new console module, about
150 lines; about 20 lines in the engine.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
| --- | --- | --- |
| I. Specification is the authority | The course query gains `artifactTypes` and `artifacts`. Written first in `docs/lpmn-api.md` §2 (*The state of a course*), with a §10 decision row. The artifact form is the runtime record (runtime §1.7) as already sent in `uses`. The console's grouping into pieces of work is presentation only, not an API concept (R4) | PASS |
| II. Changes propagate | One change set: API doc, `model.py` (`artifact_type_titles`), `api.py`, tests, `simulate.py`, console, `src/engine/README.md`. No change to the language, the examples or Jjodel. The API change is additive, so no other adapter is affected | PASS |
| III. Examples are tests | Every example is checked by the simulator at its end (SC-002). SCN04/SCN05 revise only on some runs, so a small fixture that always revises (a chain and a branch) tests revisions, and another with an agent covers `agents`/`agentId`. No example is changed | PASS |
| IV. Jjodel generated | Not touched | N/A |
| V. Readability | A new console module `artifacts.js` with one responsibility (the section). `values.show()` gains artifact links. Code cites api §2 and runtime §1.7. No new dependency, no JS test runner (R10) | PASS |
| Technical constraints | Synthetic data only, no stores or tokens committed | PASS |

No deviations; *Complexity Tracking* is empty.

## Project Structure

### Documentation (this feature)

```text
specs/003-status-artifacts/
├── plan.md              # this file
├── research.md          # decisions R1–R10
├── data-model.md        # Artifact, Artifact type, Piece of work, section state
├── quickstart.md        # gates, browser scenarios, check against the engine
├── contracts/
│   ├── course-query.md  # the amendment to api §2
│   └── console-views.md # the Artifacts section
└── checklists/requirements.md
```

### Source code (repository root)

```text
docs/lpmn-api.md                       # §2 The state of a course: artifactTypes, artifacts; §10 decision
src/engine/
├── lpmn_engine/
│   ├── model.py                       # Model.artifact_type_titles
│   └── api.py                         # course(): artifactTypes, artifacts (R1, R3)
├── simulate.py                        # check(): artifacts match Engine.artifacts (SC-002)
├── tests/
│   ├── test_artifacts.py              # new
│   ├── fixtures/artifacts/agent.yaml  # new: an artifact made with an agent
│   ├── fixtures/artifacts/revisions.yaml # new: a chain of versions and a branch
│   └── test_server.py                 # serves artifacts.js; no innerHTML
├── lpmn_server.py                     # MODULES += "artifacts"
├── README.md                          # console bullet, module list
└── console/
    ├── artifacts.js                   # new: the section (contracts/console-views.md)
    ├── status.js                      # places the section; resets its state per course
    ├── values.js                      # show(): artifact ids as links (R6)
    └── style.css                      # entries, history, filter, content
```

**Structure Decision**: the layout of 002. The section is its own module, because `status.js`
already holds five parts and the section has its own state (filter, open groups and histories,
seen ids). `status.js` calls it as it calls the other parts.

## Phases

- **Phase 0** (research.md): done. No open questions left.
- **Phase 1** (design): data-model.md, contracts/, quickstart.md: done.
- **Phase 2** (`/speckit-tasks`): suggested order:
  1. API doc amendment.
  2. Engine tests, then the engine change.
  3. The `simulate.py` check.
  4. Console: the section (US1), content (US2), history (US3), links and filter (US4).
  5. Quickstart in the browser.

## Complexity Tracking

None.
