# Feature Specification: Artifacts in the course status

**Feature Branch**: `003-status-artifacts`
**Created**: 2026-12-21
**Status**: Draft
**Input**: User description: "Add in the status tab a section to visualize artifacts"

## Clarifications

### Session 2026-12-21

- Q: When a trainer looks at an artifact in the Status view, should the console show its content inside the page, or only offer a link that opens it? → A: Link only: `http`/`https` content opens in a new tab; anything else is shown as copyable text. No inline preview.
- Q: When an artifact has been revised, should the earlier versions still appear as their own entries in the main list, or only under the latest version's history? → A: One entry per piece of work, showing the latest version; earlier versions are listed under it as its history. Counts per type count pieces of work.
- Q: Should each artifact also show where it was used afterwards (which activities and people received it to work on)? → A: No. Only who produced it and how; uses are out of scope.

## User Scenarios & Testing *(mandatory)*

The trainer console (feature 002) has a *Status* view per course: progress, mastery, attributes,
course variables and running processes. What learners and agents produce during the course, the
*artifacts* (a ticked card, a first prompt, a decision log), appears there only as a bare identifier
such as "MovesCard#1". The trainer cannot see what an artifact is, who made it, when, or what it
contains. This feature adds an *Artifacts* section to the Status view.

### User Story 1 - See every artifact of a course (Priority: P1)

During or after a course, the trainer opens *Status* and sees an *Artifacts* section that lists
every piece of work produced so far (an artifact and its revisions), grouped by artifact type,
showing the latest version of each, with for each one: its identifier, who
made it, the activity that produced it, when, and its attributes.

**Why this priority**: it is the feature. Without it, the trainer has to guess what "MovesCard#1"
means, and cannot check the work behind the mastery values.

**Independent Test**: start SCN01, complete *Tick moves card* for two learners, open *Status*: the
section lists two *Moves card* artifacts with the learner who made each, the activity, the time and
the number of moves ticked.

**Acceptance Scenarios**:

1. **Given** a course where no artifact has been produced, **When** the trainer opens *Status*,
   **Then** the section says that there are no artifacts yet.
2. **Given** a course with artifacts of two types, **When** the trainer opens *Status*, **Then**
   they are listed under one heading per type, each heading with its count of pieces of work,
   newest first within a type.
3. **Given** an artifact made by a learner, **When** it is listed, **Then** the trainer sees its
   authors by the names kept in this browser (as elsewhere in the console), the activity by its
   title, the time in local time, and every attribute of its type with its value; an attribute
   without a value is shown as empty.
4. **Given** an artifact produced with the help of an agent, **When** it is listed, **Then** the
   agents are shown beside the authors.

---

### User Story 2 - Open an artifact's content (Priority: P1)

An artifact may come with its content: a link to a file or document held outside the engine. The
trainer opens it from the list.

**Why this priority**: the content is the actual work; attributes only summarise it.

**Independent Test**: complete *Tick moves card* with a link to a file; in the section, the artifact
offers to open that link, and opening it shows the file in a new browser tab.

**Acceptance Scenarios**:

1. **Given** an artifact whose content is a web link (`http` or `https`), **When** the trainer
   chooses to open it, **Then** it opens in a new tab and the console stays where it was.
2. **Given** an artifact whose content is not a web link (for example a storage reference such as
   `urn:store:8812`), **When** it is listed, **Then** the reference is shown as text that can be
   copied, and nothing is opened.
3. **Given** an artifact without content, **When** it is listed, **Then** it says "no content".

---

### User Story 3 - Follow revisions (Priority: P2)

Artifacts never change: a revised draft is a new artifact that names the one it revises. The trainer
sees the latest version of each piece of work and can look back at the earlier ones.

**Why this priority**: models that revise work (a second draft after feedback) would otherwise show
several unrelated-looking entries.

**Independent Test**: in a model where an activity revises an earlier artifact, produce a first
version and a revision; the section shows one entry with the revision, and its history shows the
first version.

**Acceptance Scenarios**:

1. **Given** an artifact that revises another, **When** the section is shown, **Then** there is
   one entry for the two, showing the revision, and the first version is listed under it as its
   history, not as an entry of its own.
2. **Given** a chain of three versions, **When** the trainer opens the history of the entry,
   **Then** all three are shown, newest first, each with its authors, time, attributes and content.

---

### User Story 4 - Find an artifact from where it is mentioned (Priority: P2)

Elsewhere in the Status view (the people table, course variables, running processes), an artifact
appears as its identifier. The trainer chooses it there and is taken to its entry in the section.
The trainer can also narrow the section to one person.

**Why this priority**: the trainer usually starts from a learner ("what did Anna hand in?").

**Independent Test**: in the people table, choose "MovesCard#1" in Anna's row: the view scrolls to
that artifact, which is briefly highlighted. Choose Anna in the section's person filter: only her
artifacts remain.

**Acceptance Scenarios**:

1. **Given** an artifact identifier shown in another part of the Status view, **When** the trainer
   chooses it, **Then** the view moves to that artifact's entry and marks it.
2. **Given** the person filter set to one person, **When** the list is shown, **Then** only the
   entries where that person authored at least one version remain, and the counts per type follow the filter.
3. **Given** the person filter, **When** new artifacts arrive, **Then** the filter stays as chosen.

### Edge Cases

- **Many artifacts** (12 learners, several activities, revisions: 200 or more): types start
  folded when there are more than 20 entries in all, with their counts visible; a refresh does
  not lose the trainer's place (scroll position, open groups, filter).
- **An artifact being produced while the section is open**: it appears within the same delay as
  other status changes (5 seconds) and is highlighted like any other change.
- **A new artifact that is not yet part of the course** (handed in but the work not yet completed):
  it is not listed; only artifacts the engine has recorded are.
- **An artifact whose type has many attributes, or long values**: long values are folded, as
  elsewhere in the console.
- **An artifact attribute that refers to another artifact, a person or a group**: shown the way the
  console shows such values elsewhere, and an artifact reference can be followed (User Story 4).
- **Content that is a link to a dangerous scheme** (`javascript:`, `data:`, `file:`): never opened,
  shown as text.
- **A course without any artifact type in its model**: the section is not shown.
- **A course that has ended or failed**: its artifacts stay listed.
- **The console may not read the state of courses** (it was not given that permission): the
  section says so, like the rest of the Status view.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The Status view MUST include an *Artifacts* section for the selected course, after
  the course variables, whenever the course's model declares at least one artifact type.
- **FR-002**: The section MUST show every artifact the engine has recorded for the course, as an
  entry or in an entry's history, and nothing else.
- **FR-003**: The section MUST show one entry per piece of work: an artifact together with every
  artifact that revises it, directly or not. The entry shows the latest version. Entries MUST be
  grouped by type, each group headed by the type's title (or name) and its count of entries;
  within a group, the entry whose latest version is newest comes first.
- **FR-004**: Each artifact MUST show its identifier, authors, agents (if any), the activity that
  produced it (by title), the time it was produced, its content (User Story 2), and every attribute
  of its type with its value.
- **FR-005**: Content that is an `http` or `https` link MUST open in a new tab, without giving
  the opened page any access to the console; any other content MUST be shown as plain text and
  never opened. The console MUST NOT fetch or display content inside its own page.
- **FR-006**: Earlier versions MUST NOT appear as entries of their own; each entry MUST offer its
  history, listing every version, newest first, each with the details of FR-004.
- **FR-007**: An artifact identifier shown anywhere in the Status view MUST lead to that artifact:
  its entry, or, for an earlier version, its entry with the history open at that version. What it
  leads to is then marked for 3 seconds.
- **FR-008**: The section MUST offer a filter by person (any person of the course) that keeps only
  entries where that person authored at least one version; the choice MUST survive refreshes while the same course is shown.
- **FR-009**: The section MUST follow the course like the rest of the Status view: a newly
  recorded artifact appears within 5 seconds and is highlighted for 3 seconds.
- **FR-010**: Values MUST be shown as the console shows them elsewhere: people by the names kept in
  this browser, times in local time, durations in days, hours and minutes.
- **FR-011**: The information shown MUST be what the engine reports for the course; the console
  MUST NOT infer artifacts from events or from other views.
- **FR-012**: With more than 20 entries in all, groups MUST start folded with their counts
  visible; the trainer's choice of what is open MUST survive refreshes.

### Key Entities

- **Artifact**: something produced during an activity of the course. Has an identifier, a type, the
  activity that produced it, its authors (people) and the agents that
  helped, the time it was produced, the values of its type's attributes, optional content (a
  reference to a file or document held outside the engine), and optionally the earlier artifact it
  revises. It never changes after it is recorded.
- **Artifact type**: declared by the model; has a name, an optional title, and attributes. Groups
  the list.
- **Piece of work**: an artifact with all the artifacts that revise it, directly or not; shown as
  one entry, by its latest version, with the others as its history.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a running SCN01 course, a trainer who has not used the section finds what a
  given learner handed in for a given activity, and opens its content, in under 30 seconds.
- **SC-002**: For every artifact of a course, the identifier, type, authors, activity, time,
  attributes, content and place in its history shown agree with what the engine records (checked for all
  artifacts of every example scenario run to its end).
- **SC-003**: A newly produced artifact appears in an open Status view within 5 seconds, in 10 out
  of 10 attempts.
- **SC-004**: With 200 artifacts, the Status view still refreshes without the trainer losing their
  place: scroll position, open groups and the person filter stay as they were.
- **SC-005**: No content other than an `http`/`https` link can be opened from the section
  (checked with `javascript:`, `data:` and `file:` contents).

## Assumptions

- **The engine must report artifacts.** Today the course state shows artifacts only as
  identifiers. Following the project's rule that the specification changes first, the engine's
  description of a course's state is amended to list its artifacts with the fields above; this is
  part of the feature, and nothing about how artifacts are recorded changes.
- **Content is a reference, not a file.** The engine holds a link or reference, not the file
  itself. The console does not fetch, preview or store content; opening a link is left to the
  browser.
- **Only the trainer console** gets this section; other adapters are unaffected.
- **Agents** are shown by the names of their agent profiles, as the engine records them.
- **Same audience as feature 002**: one trainer, a demo with synthetic data, no access control
  beyond what the console already has.
- **Out of scope**: where an artifact was used afterwards (the engine does not record it; a
  separate change); editing, deleting or exporting artifacts; previewing content inline; searching
  inside content; artifacts of generated fragments are included like any other (they are artifacts
  of the course), but fragments themselves are not shown.
