# Research: Artifacts in the course status

All decisions build on feature 002 (`specs/002-web-trainer-console/`): the console is plain ES
modules served by `lpmn_server.py`, and the Status view reads `GET /courses/{course}` after every
event of the course and every 3 seconds.

## R1. Where the console gets artifacts

- **Decision**: the course query (`course(course)`, docs/lpmn-api.md §2 *The state of a course*)
  gains two keys: `artifactTypes` (the model's artifact types, in model order, with title and
  attribute names) and `artifacts` (every artifact the engine has recorded, in the order they were
  recorded, R3). Each artifact is written in the form the API already uses for `uses` and
  `artifact.produced`: `artifact`, `type`, `attributes`, `authors`, `agents`, `activity`,
  `createdAt`, `previous`, `content`, and `agentId` when given.
- **Rationale**: the engine already keeps every recorded artifact (`Engine.artifacts`, saved in the
  snapshot) and already has one JSON form for an artifact (`api._artifact`). Reporting it adds no
  new record and no new form, so nothing about how artifacts are recorded changes (spec,
  Assumptions). `artifactTypes` mirrors `competences` (added in 002): it lets the console show
  every attribute of a type, including those without a value, and hide the section for a model
  without artifact types (FR-001, FR-004).
- **Principle I**: this is an amendment to `docs/lpmn-api.md` §2, made first, in the same change
  set as the code (Principle II), and recorded in §10 *Decisions*.
- **Alternatives considered**:
  - A new query `GET /courses/{course}/artifacts`: a second request per refresh, and a second
    moment at which the view can be out of step with itself. Rejected.
  - Building the list from `artifact.produced` events: FR-011 forbids inferring artifacts from
    events, and a console opened late has missed them.
  - Adding `producedIn` (the activity instance) to the artifact form: the runtime record has it,
    but no requirement shows it. Left out (simplest design, Principle V); can be added later
    without breaking anyone.

## R2. Size of the answer

- **Decision**: send every artifact on every read of the course; no paging, no "since".
- **Rationale**: at the spec's upper case (200 artifacts) the answer grows by roughly 60–100 KB,
  served on 127.0.0.1 every 3 seconds. That is well inside the 5-second target (SC-003). The edge
  case "without loading the whole course again for each refresh" is read as: a refresh must not
  rebuild the section in a way that loses the trainer's place (SC-004). Keeping one request per
  refresh is what keeps the view consistent. The size is to be measured in quickstart 2.8.
- **Alternatives considered**: incremental reads (`?after=seq`): a cursor and a merge in the
  console for a demo-sized course. Rejected until a course needs it.

## R3. Order and identity

- **Decision**: the engine lists artifacts in the order it recorded them, which is the order of
  `Engine.artifacts`. The snapshot keeps that order (a JSON object), so a restore gives the same
  list. Within a type group, the console shows entries by the position of their latest version in
  that list, last first.
- **Rationale**: in a demo many artifacts share one `createdAt` (the clock moves only on a skip),
  so time alone does not order them; ids are numbered per type, so they do not order artifacts of
  different types. The recording order needs no sort and survives a restore.

## R4. Pieces of work (clarification 2)

- **Decision**: the console groups artifacts by following `previous` back to the first version. A
  piece of work is a first version and every artifact that reaches it. Its entry shows the newest
  version (R3 order). Its history lists all versions, newest first. If two artifacts revise the same
  one (two learners revising one draft), both belong to the same piece of work, and the newest
  is shown.
- **Rationale**: the spec defines a piece of work as "an artifact together with every artifact that
  revises it, directly or not". A branch fits this definition without a special case.
- **Alternatives considered**: grouping in the engine: it would be a new concept in the API that
  only this view needs. Rejected (Principle I: no new API concept without need).

## R5. Content: links only (clarification 1)

- **Decision**: content is parsed with `new URL(content)`. If that succeeds and the protocol is
  `http:` or `https:`, it is shown as a link with `target="_blank"` and
  `rel="noopener noreferrer"`. Otherwise (a `urn:`, `javascript:`, `data:`, `file:`, or text that is
  not a URL) it is shown as plain text in a `<code>` element that can be selected and copied.
  Without content: "no content".
- **Rationale**: FR-005 and SC-005. `noopener` gives the opened page no `window.opener` access to the
  console. The console's Content Security Policy is unchanged: it does not fetch content.
- **Alternatives considered**: an allow-list of hosts: content links point at whatever store the
  deployment uses, which the console cannot know.

## R6. Following an artifact id from elsewhere (FR-007)

- **Decision**: `values.show()` writes a string that is the id of a recorded artifact of the shown
  course as a button. Choosing it opens its type group and, for an earlier version, its entry's
  history; it then scrolls there and marks it for 3 seconds.
- **Rationale**: values arrive encoded (an artifact is its id, `api.encode`), so the set of ids in
  `artifacts` is what tells an artifact id from text. A text value exactly equal to an artifact id
  would also become a link: harmless, and ids look like `MovesCard#1`. The link is a hook
  (`onArtifact`, in `values.js`) so that `values.js` does not import `artifacts.js`, which imports it.
  Likewise `status.js` passes `{ cell, changedAt, redraw }` to the section, so the section does not
  import `status.js`.
- **Alternatives considered**: marking references in the API (`{"artifact": id}`): changes the
  encoding of every value in every query. Rejected.

## R7. Keeping the trainer's place (FR-008, FR-012, SC-004)

- **Decision**: as for the running processes in 002 (`openRuns`), the open type groups, the open
  histories and the person filter are kept in module variables, reset when another course is
  shown. The page's scroll position is kept by drawing the new content in place
  (`replaceChildren` of the same view), as today.
- **Defaults**: with more than 20 entries in all, groups start folded; with 20 or fewer, open.
  The trainer's choice then wins.

## R8. Highlighting new artifacts (FR-009)

- **Decision**: the section remembers which artifact ids it has shown for the course. An id that
  appears after the first drawing marks its entry (and its group heading's count) for 3 seconds,
  through the same `changedAt` map as other values.

## R9. Titles

- **Decision**: artifact types are shown by their title, or by their name in words. The activity
  that produced an artifact is shown by the title from `progress`. Activities of generated
  fragments are not in `progress` (002 decision), so they are shown by their name in words. Agents
  are shown by profile name in words.
- **Rationale**: it reuses what the course query gives. Adding activity titles to each artifact
  would duplicate the model in the answer.

## R10. Tests

- **Engine** (Principle III): a test module `test_artifacts.py` checks that `course()` lists every
  artifact of `Engine.artifacts` in R3 order, with the form of `_artifact`. It also checks that
  `artifactTypes` follows the model, and that a restore gives an equal list. It uses two small
  fixtures: one that always revises (a chain and a branch) and one with an agent. SCN04 and SCN05
  revise only on some runs, so they cannot be relied on for revisions (Principle III). `simulate.py` `check()` asserts that, at the end of
  every scenario, `artifacts` matches `Engine.artifacts` one for one (SC-002).
- **Console**: `test_server.py` keeps checking that no script uses `innerHTML` and similar calls.
  Behaviour is checked in the browser with the quickstart, as in 002: the project has no
  JavaScript test runner, and adding one is not justified by this feature.
