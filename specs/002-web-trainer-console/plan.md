# Implementation Plan: Web Trainer Console for LPMN Courses

**Branch**: `002-web-trainer-console` | **Date**: 2026-12-19 | **Spec**: [spec.md](./spec.md)

## Summary

Extend the existing trainer console (`src/engine/console/`) so that a demo runs entirely from the
browser: upload a model (with or without rules), start a course from it, run it, and watch a status
view with progress, mastery and variables.

Saving models and starting courses already exist in the API. The status view does not: the `course`
query has no progress, no process-run variables and no list of competences. The specification is
amended first (`docs/lpmn-api.md` §2), then the engine computes the new keys from the state it
already keeps, so the snapshot format does not change. Demo mode gives the page its token, so no login
is needed. Decisions: [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.13 or later for the engine and server; JavaScript (ES modules, no build
step) with HTML and CSS for the console

**Primary Dependencies**: PyYAML, already used. Nothing new on either side

**Storage**: the engine's SQLite store, unchanged; snapshot format stays 1 (R1). In the browser,
`localStorage` for names and `sessionStorage` for the token, as today

**Testing**: `unittest` for the amended query and the access route; the simulator for the six
examples; the quickstart's browser scenarios for the console (R10)

**Target Platform**: the engine on one macOS or Linux computer, listening on 127.0.0.1; a current
desktop browser

**Project Type**: an extension of an existing web service and its browser console

**Performance Goals**: status within 5 s of a change (SC-004) through the event feed and a 3 s query
(R7); from file to running course in under 3 min (SC-001)

**Constraints**: no change of behaviour of the engine; additive API change only; the console stays
free of model interpretation, apart from listing `- process:` names for the default rules (R5);
commands at most 1 MiB

**Scale/Scope**: one presenter, a few browser windows; models up to a few hundred activities;
courses of up to about 30 people

No item needs clarification.

## Constitution Check

*Checked before research and again after design: no violation.*

| Principle | Result | How |
| --- | --- | --- |
| I. Specification is the authority | Pass | The new keys of `course` are written into `lpmn-api.md` §2 first ([contracts/course-query.md](contracts/course-query.md)). Without that amendment the status view could not be built without an undocumented route, which is rejected (R1). `/console/access` is not an API operation: it serves the console, as the pages do, and adapters still use their tokens (R6). Behaviour of the engine is unchanged |
| II. Changes propagate | Pass | The amendment, `api.py`/`lpmn_gateway.py`, their tests and `src/engine/README.md` (console section, HTTP routes) change together. The metamodel is not touched, so examples and Jjodel files are unaffected; stated in the change description |
| III. Examples are references and tests | Pass | The six examples are uploaded and run from the console (SC-002) and by the simulator with the new query checked at the end. No example changes. The progress rules get small dedicated models |
| IV. Jjodel artefacts are generated | Pass | Not touched |
| V. Code quality | Pass | `app.js` (491 lines) is split into modules with one responsibility each (R8). No dependency. Progress code cites api §2 and runtime §4.10 |
| Technical constraints | Pass | Python with `uv`; JavaScript only in the browser interface, which the constitution allows. Demo notice and synthetic ids only |
| Quality gates | Pass | The three commands are unchanged |

**One point for the maintainer**: the amendment to `lpmn-api.md` is a change of the normative API
and should be approved as such before the engine part is merged.

## Project Structure

### Documentation (this feature)

```text
specs/002-web-trainer-console/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── course-query.md       # the amendment to api §2
│   ├── console-access.md     # demo access without login
│   └── console-views.md      # what each view shows, from which operation
├── checklists/requirements.md
└── tasks.md                  # by /speckit-tasks
```

### Source Code (repository root)

```text
docs/
└── lpmn-api.md                    # §2: competences, progress, runs in `course`

src/engine/
├── lpmn_engine/
│   ├── api.py                     # CourseApi.course: the new keys
│   └── progress.py                # new: progress entries and process runs from the live state
├── lpmn_gateway.py                # course(): passes them on (no change expected beyond tests)
├── lpmn_server.py                 # PAGES for the modules; link with token and adapter; GET /console/access in demo mode
├── README.md                      # console: upload, status, demo access
├── console/
│   ├── index.html                 # header with views and demo notice; <script type="module">
│   ├── style.css                  # status tables, highlight, drop zone
│   ├── app.js                     # the page and navigation
│   ├── gateway.js                 # token, calls, event loop
│   ├── dom.js                     # elements and form controls
│   ├── values.js                  # LPMN values, readable
│   ├── work.js                    # open work (today's console)
│   ├── models.js                  # upload, problems, versions, default rules
│   ├── courses.js                 # start, enrol, course list
│   └── status.js                  # progress, mastery, variables
└── tests/
    ├── test_progress.py           # new: the cases of contracts/course-query.md
    ├── test_server.py             # /console/access
    └── fixtures/progress/*.yaml   # small dedicated models
```

**Structure Decision**: everything stays in `src/engine/`, where the console and server already are.
The engine library gets one new module, `progress.py`, so that `api.py` keeps its single purpose of
translating commands and queries.

## Order of work

1. **Specification**: amend `docs/lpmn-api.md` §2 as in the contract.
2. **Engine**: `progress.py` and the new keys, with `test_progress.py`; the simulator checks the end
   state of every example.
3. **Server**: `/console/access` and the bare address in demo mode, with tests. The page list and
   the link with `adapter=` come with the console split in step 4.
4. **Console**: split `app.js` without changing behaviour; then *Models* (US1), *Courses* (US2),
   *Status* (US3), notice and access (US4).
5. **Documentation and validation**: README; the quickstart.

Steps 2–3 and the split in step 4 do not depend on each other once step 1 is written.

## Complexity Tracking

No violation to justify.
