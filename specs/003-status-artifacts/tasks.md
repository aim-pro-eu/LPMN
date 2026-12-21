---

description: "Task list for the artifacts section of the Status view"
---

# Tasks: Artifacts in the course status

**Input**: Design documents from `specs/003-status-artifacts/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: included for the engine and the server, because the constitution requires an automated
test for every change of behaviour (Principle III). The console has no automated tests (research
R10); it is validated with the quickstart's browser scenarios.

**Organization**: tasks are grouped by user story, so each story can be built and checked on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: the user story of spec.md the task belongs to (US1–US4)
- Paths are from the repository root. Field citations such as `data-model.md` `Artifact.previous`
  point to the canonical rule; a task states a constraint only where it narrows that rule.

---

## Phase 1: Setup

**Purpose**: the new console module is served and placed, with no visible change yet.

- [X] T001 Create `src/engine/console/artifacts.js` exporting `artifactsPart(c, view)` (returns `""` for now; `view` is `{ cell, changedAt, redraw }` given by `status.js`, so `artifacts.js` does not import `status.js`) and `forgetArtifacts()` (resets the section state of `data-model.md` *Section state*), with a header comment citing api §2 *The state of a course* and contracts/console-views.md
- [X] T002 Add `"artifacts"` to `MODULES` in `src/engine/lpmn_server.py`, and to the served-module and no-`innerHTML` checks of `test_the_page` in `src/engine/tests/test_server.py`
- [X] T003 In `src/engine/console/status.js`, call `artifactsPart(c, { cell, changedAt, redraw })` between `variables(c)` and `processRuns(c)` in `draw()`, and call `forgetArtifacts()` where `lastShown`/`openRuns` are cleared for a new course

**Checkpoint**: `uv run python -m unittest src/engine/tests/test_server.py` passes; the Status view looks as before.

---

## Phase 2: Foundational (the engine reports artifacts)

**Purpose**: the course query gives `artifactTypes` and `artifacts` (research R1, R3). Every user story needs it.

**⚠️ CRITICAL**: no console story can be checked before this phase is done.

### Specification first (Principle I)

- [X] T004 Amend `docs/lpmn-api.md` §2 *The state of a course*. Add `artifactTypes` and `artifacts` to the bullet list, the example and the key table, as in contracts/course-query.md, defining `data-model.md` `Artifact` (runtime §1.7 without `producedIn`) and `Artifact type`. Add a §10 *Decisions* row dated 2026-12-21: why the artifacts go in the course query and not a separate query (research R1)

### Tests (write first; they fail until T008–T009)

- [X] T005 [P] Create the fixture `src/engine/tests/fixtures/artifacts/agent.yaml`: a minimal valid model with one artifact type that has a `title` and two attributes, one optional. One activity has performers and an agent, and produces that artifact. Check it with `uv run python src/tools/check_v5.py`
- [X] T005b [P] Create the fixture `src/engine/tests/fixtures/artifacts/revisions.yaml`: a minimal valid model in which one learner produces a `Draft`, then revises it twice in sequence (`previous:` the last version), and two learners each revise the same first `Draft` in parallel. No conditions, so every run records the chain and the branch. Each version is also stored in a member variable, so its id shows in the people table (quickstart 2.6). Check it with `check_v5.py`
- [X] T006 Create `src/engine/tests/test_artifacts.py`:
  - (a) a model without artifact types gives `artifactTypes == []` and `artifacts == []`;
  - (b) for `agent.yaml`, `artifactTypes` is in model order, with `title` and the attribute names (`data-model.md` `Artifact type.attributes`);
  - (c) after work is completed with content, `artifacts` has one entry per item of `Engine.artifacts`, in the form of `api._artifact`, with `agents` and `agentId` when the command gave one (`data-model.md` `Artifact.agents`, `Artifact.agentId`);
  - (d) for `revisions.yaml`, run to its end: every `previous` names an earlier artifact of the same type (`data-model.md` `Artifact.previous`); there is a chain of three versions, and two artifacts with the same `previous`;
  - (e) on SCN01 (four artifact types; between two skips, several are recorded at one clock time), the order is that of `Engine.artifacts`, including several artifacts recorded at one time and of different types (`data-model.md` `Artifact` *Order*, research R3);
  - (f) after `save`/`restore`, the course query gives an equal `artifacts` list, in the same order

### Engine

- [X] T007 Add `Model.artifact_type_titles: Dict[str, Optional[str]]` in `src/engine/lpmn_engine/model.py`, filled from the raw artifact types' `title` exactly as `competence_titles` is
- [X] T008 In `CourseApi.course()` (`src/engine/lpmn_engine/api.py`), add `artifactTypes` (from `model.artifact_types` and `artifact_type_titles`) and `artifacts` (`[_artifact(a) for a in ...]`, in the order of `Engine.artifacts`, R3), citing api §2. Run T006 until it passes
- [X] T009 In `check()` of `src/engine/simulate.py`, assert at the end of every scenario that the ids in `course()["artifacts"]` equal the keys of `Engine.artifacts`, and each entry equals `_artifact` of the record (SC-002)
- [X] T010 [P] Update `src/engine/README.md`: the course query bullet (artifacts and artifact types), and the console bullet (the *Artifacts* section, content opened only as a web link)

**Checkpoint**: the three gates pass. `curl /courses/<id>` shows `artifactTypes` and `artifacts`.

---

## Phase 3: User Story 1 – See every artifact of a course (P1) 🎯 MVP

**Goal**: the section lists every piece of work by type, with its latest version's details.

**Independent Test**: spec US1. Run quickstart 2.1 and 2.2 (ignoring how the content is shown), and 2.9.

- [X] T011 [US1] In `src/engine/console/artifacts.js`, build the pieces of work from `c.artifacts` (`data-model.md` `Piece of work.first`, `.versions`, `.latest`, `.type`; research R4). Treat a `previous` not in the list as a first version
- [X] T012 [US1] Draw the section in `artifactsPart(c, view)` (contracts/console-views.md *Layout*):
  - only from `c.artifacts`, never from events (FR-002, FR-011);
  - nothing when `c.artifactTypes` is empty (FR-001);
  - "No artifacts yet." when there are no artifacts;
  - one `<details>` per type with entries, its summary showing the title or name in words, and the count of entries (FR-003);
  - entries ordered by their latest version, newest first (R3)
- [X] T013 [US1] Draw an entry for its latest version (FR-004, FR-010):
  - id, authors via `person()`, agents ("with …") via `words()`;
  - the activity's title from `c.progress`, else its name in words (R9);
  - `time(createdAt)`;
  - a `pairs` table with every attribute of `artifactTypes[].attributes`, through `show()`; missing or `null` shows as "–" (`data-model.md` `Artifact.attributes`);
  - `id="artifact-<id>"` on the entry
- [X] T014 [US1] Mark new entries (FR-009, research R8). Add ids to `seenArtifacts` after the first drawing for the course. Mark an entry whose latest version is new, through `cell()`/`changedAt` from the `view` argument. Keep the mark for 3 s; the entry appears within one refresh, under 5 s (SC-003)
- [X] T015 [US1] Fold groups when there are more than 20 entries in all, at the first drawing (FR-012). Keep the trainer's choices in `openTypes` across refreshes, via `ontoggle` as `openRuns` does, so a refresh keeps the trainer's place (SC-004)
- [X] T016 [P] [US1] Styles for the section in `src/engine/console/style.css`: groups, entries, attribute tables; reuse `.changed`, `.soft` and `table.pairs`

**Checkpoint**: US1 works with any content shown as raw text.

---

## Phase 4: User Story 2 – Open an artifact's content (P1)

**Goal**: web links open in a new tab; any other content is plain text (clarification 1).

**Independent Test**: quickstart 2.2 and 2.7.

- [X] T017 [US2] Add `content(value)` to `src/engine/console/artifacts.js` (FR-005, research R5, `data-model.md` `Artifact.content`). Parse with `new URL()` inside `try`. For `http:`/`https:`, return `<a href target="_blank" rel="noopener noreferrer">` with the URL as text. For anything else, return `<code>` with the text. For `null`, return "no content". Use it in the entry of T013
- [X] T018 [P] [US2] Style the content line in `src/engine/console/style.css`: long URLs wrap; `code` can be selected

**Checkpoint**: SC-005 holds for `javascript:`, `data:` and `file:` contents.

---

## Phase 5: User Story 3 – Follow revisions (P2)

**Goal**: earlier versions appear only in their entry's history (clarification 2).

**Independent Test**: quickstart 2.5.

- [X] T019 [US3] In `src/engine/console/artifacts.js`, give an entry with more than one version a *History (n versions)* `<details>` listing every version, newest first, each with the details of T013 and T017. Give each version `id="artifact-<id>"`. Keep open histories in `openHistories` (FR-006, `data-model.md` `Piece of work.versions`)
- [X] T020 [P] [US3] Style the history in `src/engine/console/style.css`: versions indented and separated

**Checkpoint**: with the `revisions.yaml` fixture, each piece of work has one entry, and its first version is only in the history.

---

## Phase 6: User Story 4 – Find an artifact from where it is mentioned (P2)

**Goal**: artifact ids elsewhere lead to their entry; a person filter.

**Independent Test**: quickstart 2.3, 2.4 and 2.6.

- [X] T021 [US4] In `src/engine/console/values.js`, `show()` returns a button for a string equal to an artifact id in `state.facts.artifacts` (research R6). In arrays, if any item is shown as an element, render the list as a `span` of items separated by ", " (inside the fold when there are 6 or more), instead of joining text or using JSON. Choosing the button calls the function registered with `onArtifact(fn)`, a new export of `values.js`; `artifacts.js` registers `reveal` when loaded. `values.js` does not import `artifacts.js` (research R6)
- [X] T022 [US4] Add `reveal(id)` to `src/engine/console/artifacts.js` (FR-007):
  1. clear the filter if it hides the entry;
  2. open the entry's group, and its history when the id is an earlier version;
  3. call `view.redraw()` and wait for it;
  4. `scrollIntoView` the element `artifact-<id>`;
  5. mark it for 3 s
- [X] T023 [US4] Add the person filter to the section heading (FR-008): a `<select>` with "everyone" and every person of `c.people` via `person()`. It keeps entries whose `data-model.md` `Piece of work.people` contains the person; counts follow. The choice is kept in `filter` and reset with `forgetArtifacts()`
- [X] T024 [P] [US4] Style the artifact-id buttons (look like links) and the filter in `src/engine/console/style.css`

**Checkpoint**: all four stories work together.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T025 Run the gates (`check_v5.py`, `unittest`, `simulate.py`) and `simulate.py --restore-every-command` on SCN04 and SCN05
- [X] T026 Run the quickstart in the browser (scenarios 2.1–2.11, §3). Record the results at the end of `specs/003-status-artifacts/quickstart.md`, noting 2.10 if no new user is available
- [X] T027 Review against Principle V: one responsibility per function in `artifacts.js`, sections cited, no dead code, and no `innerHTML` (T002 checks)

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: T004 first (Principle I), then T005, T005b and T006, then T007 → T008 → T009. T010 any time after T004.
- **US1 (Phase 3)**: needs Phases 1 and 2.
- **US2, US3**: need T013 (the entry), and are independent of each other.
- **US4**: needs T013. T022 also uses T019 (histories) to reach earlier versions; without US3 it reaches latest versions only.
- **Polish**: after all stories.

### Within each story

- Tasks in `artifacts.js` run in order (one file). Style tasks [P] can run beside them.

### Parallel opportunities

- T005 and T005b beside T004; T010 beside T007–T009.
- Phase 1 (console) beside Phase 2 (engine): different files.
- T016, T018, T020, T024 (one file, `style.css`) beside the `artifacts.js` tasks, but not with each other.

---

## Parallel Example: Phase 1 with Phase 2

```text
Engine:  T004 → T005/T005b/T006 → T007 → T008 → T009
Console: T001 → T002 → T003
```

---

## Implementation Strategy

### MVP first

Phases 1–3: the section lists every artifact with its details. Stop and check with quickstart 2.1,
2.2 and 2.9.

### Incremental delivery

1. Engine and API amendment (Phase 2): useful to any dashboard even without the console.
2. US1, then US2 (both P1).
3. US3, then US4 (P2).

### Commits

One commit per phase, as in 002:
- Phase 2: the API amendment with its engine change and tests (Principle II).
- Each console phase separately.

## Notes

- `docs/lpmn-api.md` changes before the code (Principle I). Examples and Jjodel files are not touched.
- No real data: fixtures and browser runs use synthetic people.
