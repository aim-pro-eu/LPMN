# Feature Specification: Web Trainer Console for LPMN Courses

**Feature Branch**: `002-web-trainer-console`

**Created**: 2026-12-19

**Status**: Draft (revised after analysis, 2026-12-20)

**Input**: User description: "Create a web trainer console (js+css+html) for executing LPMN files. Features: upload of LPMN files; creation of courses from uploaded LPMN files; no authentication is needed (it will be just a demo); course status visualization (mastery values + progress + variables values)"

## Context

The engine already has a trainer console that starts courses from stored models and lets a trainer
answer open work. A model can be stored only by the operator, from the command line. This feature
makes the console a self-contained demo: a person opens it in a browser, uploads an LPMN model,
starts a course from it, runs the course, and sees how the course and every learner stand.

## Clarifications

### Session 2026-12-19

- Q: Should the new features be added to the existing trainer console, or be a separate new console? → A: Extend the existing console; answering work, adding people and the demo clock stay as they are.
- Q: What should the console do when a model is uploaded without a deployment rules file? → A: The rules file is optional; without it the console uses default rules (presenter picks the root process, all work goes to the console, the trainer completes it).
- Q: Which variable values should the status view show? → A: Course-level variables at the top; variables of each running process run grouped under that run, collapsed by default; people's provided attributes in the learner table.
- Q: How should the status view show a course's progress? → A: Activities in model order, each completed, open or not yet reached, with counts where an activity runs more than once, plus an overall percentage.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Upload an LPMN model (Priority: P1)

A demo presenter opens the console and uploads an LPMN model file (for example one of the reference
examples) from their computer. The console checks it and either confirms that it is stored, with its
name and version, or lists every problem in it, each with the rule it breaks and where it is in the
file.

**Why this priority**: nothing else can happen without a stored model, and today storing one needs
the command line. This alone already lets a model author check a model from the browser.

**Independent Test**: upload a reference example and an invalid model; the first is listed among the
stored models with version 1, the second is refused with its problems listed.

**Acceptance Scenarios**:

1. **Given** no stored models, **When** the presenter uploads a valid model file, **Then** the console
   reports it as stored, with its name and version 1, and it appears in the list of models.
2. **Given** a stored model, **When** the presenter uploads a changed version of the same model,
   **Then** it is stored as the next version and the earlier version is still listed.
3. **Given** a stored model, **When** the presenter uploads exactly the same files again, **Then** the
   console says that nothing changed and no new version is created.
4. **Given** a file that breaks rules of the language or is not readable, **When** it is uploaded,
   **Then** nothing is stored and every problem is shown with its rule, the element concerned, and its
   line and column when known.
5. **Given** a model uploaded without deployment rules, **When** it is stored, **Then** the console
   uses the default deployment rules described in FR-004 and says so.
6. **Given** a model uploaded with its own deployment rules file, **When** the rules are wrong,
   **Then** nothing is stored and every problem with the rules is shown.

---

### User Story 2 - Create a course from an uploaded model (Priority: P1)

The presenter picks a stored model (and a version, if not the latest), gives the course a name, and
says who takes part in each role. The console asks for exactly what this model needs to start:
the people of each role, their provided attributes, and the inputs of the course. The course starts,
and its open work appears so the presenter can run it.

**Why this priority**: creating and running a course is the purpose of the console; with Story 1 it
forms the smallest complete demo.

**Independent Test**: after uploading a reference example, start a course with one trainer and two
learners; the course appears as running and its first work items are shown.

**Acceptance Scenarios**:

1. **Given** a stored model, **When** the presenter chooses it, **Then** the console shows a form with
   one field per role, provided attribute and course input that the model requires, and marks which
   are required.
2. **Given** a filled form with a course name not used before, **When** the presenter starts the
   course, **Then** it appears in the list of courses as running, with the model name and version.
3. **Given** a course name already used (even by a deleted course), **When** the presenter tries to
   start a course with it, **Then** the course is refused and the reason is shown.
4. **Given** a started course, **When** the presenter answers its open work, **Then** the course moves
   on as the model says, as in the existing console.
5. **Given** a running course, **When** the presenter adds a person to it, **Then** that person takes
   part from then on.

---

### User Story 3 - See the status of a course (Priority: P2)

While a course runs, the presenter opens its status view. It shows how far the course has got, the
mastery of every learner in every competence, and the current values of the course's variables. The
view stays current as work is completed and time passes, so the audience sees the effect of each
step.

**Why this priority**: it makes visible what the engine does with each answer, which is the point of
a demo, but a course can be run without it.

**Independent Test**: start a course, complete one activity that changes a learner's mastery, and
check that the status view shows the new value and the activity as completed without a manual
reload.

**Acceptance Scenarios**:

1. **Given** a running course, **When** the presenter opens its status, **Then** the console shows the
   course status (running or ended), the model and version, the course clock, and which activities
   are completed, open, or not yet reached.
2. **Given** a course with learners, **When** the status is shown, **Then** a table gives each
   learner's mastery value for each competence of the model, with an empty cell where no value exists
   yet.
3. **Given** a course whose model declares variables, **When** the status is shown, **Then** each
   variable is listed with its current value in a readable form (numbers, texts, times, durations,
   sets, and references to people, groups and artifacts by their id).
4. **Given** the status view is open, **When** a work item is completed or a deadline passes,
   **Then** the progress, mastery and variable values update within 5 seconds, and changed values
   are highlighted.
5. **Given** an ended course, **When** its status is opened, **Then** its final values are shown and
   it is clearly marked as ended.

---

### User Story 4 - Use the console without signing in (Priority: P3)

Anyone who opens the console's address can use it at once: there is no login screen and no account.
The console tells the user, visibly, that it is a demo and that only synthetic people and data may be
entered.

**Why this priority**: it is a constraint on the whole console rather than a feature of its own, and
the console already works without accounts.

**Independent Test**: with the engine in demo mode, open the console in a fresh browser; the list of models and courses appears
without any login step, and the demo notice is visible.

**Acceptance Scenarios**:

1. **Given** a fresh browser and the engine in demo mode, **When** the console's address is opened, **Then** the models and courses
   are shown with no login step.
2. **Given** any page of the console, **When** it is shown, **Then** a notice says that it is a demo
   without access control and that real personal data must not be entered.

---

### Edge Cases

- The uploaded file is empty, not text, too large, or not YAML: it is refused with a message that says
  why, and nothing is stored.
- The file is a valid model with several processes and no deployment rules: the presenter must choose
  which process is the course before it can be stored with the default rules.
- A stored model version can no longer be read by the current engine: it is listed but marked as not
  startable, with the reason.
- A required role is left empty, an attribute value has the wrong type, or the same person id is given
  twice: the course is refused and each problem is shown as FR-009 says.
- The engine stops or cannot be reached: the console says that it is offline, keeps what the presenter
  typed, and resumes when the engine is back.
- A course has many learners or competences: the mastery table stays readable (scrolls, keeps the
  headers in view).
- A variable holds a large set or a nested value: it is shown collapsed with its size, and can be
  expanded.
- Two browser windows use the console at the same time: each sees the changes the other makes within 5
  seconds.

## Requirements *(mandatory)*

### Functional Requirements

**Models**

- **FR-001**: Users MUST be able to upload an LPMN model file from their computer, by choosing it or
  dropping it on the console.
- **FR-002**: Users MUST be able to upload a deployment rules file together with the model, optionally.
- **FR-003**: The system MUST store an uploaded model only if the engine accepts it, as a new version
  under the model's name, and MUST report the name, the version and any warnings.
- **FR-004**: When no deployment rules are uploaded, the system MUST store the model with default
  rules: the process the presenter chooses is the course (chosen automatically when the model has
  only one), all work is routed to the console, and the trainer completes work, which is the engine's
  own default. The default rules are not editable in the console; to use other rules, the presenter
  uploads a rules file.
- **FR-005**: When a model or its rules are refused, the system MUST show every problem the engine
  reports, with its rule, element, severity, and line and column when known.
- **FR-006**: The system MUST list the stored models with their title, latest version and when it was
  saved, and MUST let the user see the earlier versions of each.

**Courses**

- **FR-007**: Users MUST be able to start a course from a stored model, choosing the version
  (default: the latest) and a course name.
- **FR-008**: The system MUST ask for exactly what the chosen model version needs to start: people per
  role, their provided attributes, and the course inputs, and MUST mark the required ones.
- **FR-009**: The system MUST show the engine's reason when a course cannot be started: next to a
  role, attribute or input when the reason names it, otherwise above the form.
- **FR-010**: The system MUST list all courses with their model, version and status, and let the user
  switch between them.
- **FR-011**: Users MUST be able to run a started course from the console: answer its open work and
  add people, as the existing trainer console already allows.

**Course status**

- **FR-012**: The system MUST show, for the selected course: its status, model and version, the course
  clock, and its progress: the activities in the order of the model, each marked completed, open, not
  yet reached or skipped (shown greyed out and left out of the percentage).
- **FR-012a**: Where an activity runs more than once (per learner, per group, or repeated), the system
  MUST show how many of its runs have completed out of those started (for example "open: 2 of 5
  done"); the activity counts as completed only when every started run has ended and no more can
  start.
- **FR-012b**: The system MUST show an overall percentage: completed activities over the activities
  of the model, where an activity in a branch that was not taken, or skipped by a jump, is removed
  from the total once that is known. A course that completed shows 100%; a course that failed keeps
  the percentage it had reached and is marked as failed.
- **FR-013**: The system MUST show the mastery value of each learner for each competence of the model,
  and leave the cell empty where the learner has no value.
- **FR-014**: The system MUST show the current value of each course-level variable, written in a
  readable form for every kind of value LPMN has.
- **FR-014a**: The system MUST show the variables of each running process run, grouped under that
  run and collapsed by default, and MUST show each learner's provided attributes in the learner
  table beside their mastery.
- **FR-015**: The status view MUST update by itself within 5 seconds of a change in the course, and
  MUST highlight the values that changed since they were last shown.

**Access**

- **FR-016**: The console MUST be usable without signing in when the engine runs in demo mode.
- **FR-017**: The console MUST show, on every page, that it is a demo without access control and that
  only synthetic people and data may be entered.
- **FR-018**: The console MUST run in a current desktop web browser without installing anything, and
  MUST be served by the engine itself, as the existing console is.

### Key Entities *(include if feature involves data)*

- **Model**: an LPMN model stored under its name; has numbered versions, each the model text and its
  deployment rules exactly as uploaded. Never changed or deleted.
- **Deployment rules**: per model version, say which process is the course, where work goes, and who
  may complete it. Uploaded by the user or defaulted by the console.
- **Course**: one run of one model version, under a name used only once; has a status, a clock, people
  by role, and variables.
- **Person**: a participant of a course, known only by an opaque id, with a role, provided attributes
  and a mastery value per competence.
- **Progress**: for each activity of a course, in model order, whether it is completed, open, not yet
  reached or skipped, with the count of completed runs where it runs more than once; and an overall
  percentage.
- **Variable**: a named value declared in the model, with its current value; it belongs either to the
  course or to one run of a process.
- **Process run**: one execution of a process within a course (for example one per group or per
  `forEach` turn), with its own variables.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A first-time user can go from an LPMN file on their computer to a running course in under
  3 minutes, without the command line and without help.
- **SC-002**: All six reference examples (SCN01–SCN06) can be uploaded, started and run to the end from
  the console alone.
- **SC-003**: For every refused model in the engine's test fixtures, the console shows the same
  problems the command-line checker prints.
- **SC-004**: After a step of a course, the status view shows its effect on progress, mastery and
  variables within 5 seconds.
- **SC-005**: The mastery and variable values shown agree with the engine's own state of the course in
  100% of checked cases.
- **SC-006**: A demo audience can tell, from the status view alone, which learners have reached which
  competence level and how far the course has got.

## Assumptions

- **This extends the existing trainer console** (decided, see Clarifications), rather than replacing
  it or adding a second one: answering work, adding people and moving the clock in demo mode stay as
  they are, and model upload, course creation and the status view are added to it.
- **One user at one computer** runs the demo. Whoever reaches the address can do anything the console
  can do; this is accepted because it is a demo. The console runs on a trusted machine or network.
  Outside demo mode the console is opened with the link the engine prints, as today.
- **One additive API change.** Storing models, starting courses and adding people use the engine API
  as it is (`model.save`, `course.start`, `course.enrol`, and the `models`, `model` and `courses`
  queries, `docs/lpmn-api.md` §2, §4). The `course` query gains `competences`, `progress` and `runs`,
  added to `docs/lpmn-api.md` §2 before any code uses them (constitution, Principle I). The engine's
  behaviour does not change.
- **The console's place in the engine configuration** allows it to save models, manage courses and
  observe facts, as `deployments/engine.yaml` already does for `trainer-console`.
- **Default deployment rules** are a convenience of the console. They are stored as an ordinary rules
  text with the model version, so the version shows exactly what was used.
- **Mastery** values are numbers between 0 and 1, as in the language; they are shown as numbers and as
  a simple bar.
- **Names** typed for people stay in the browser, as in the existing console; only ids reach the
  engine.
- **Out of scope**: accounts, roles of console users, deleting models or courses from the browser,
  editing a model in the browser, pausing or cancelling a course (not defined by the API), mobile
  layouts, and exporting the status.
