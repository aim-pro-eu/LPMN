# Contract: the console's views

What each view shows, and which operations of the API it uses. Nothing here adds to the API; the
only new data comes from the amended `course` query ([course-query.md](course-query.md)).

The header is shared: course selector, course status, clock, *Skip to the next deadline* (demo),
the demo notice, and the links to the three views.

## Models

| Shows | From |
| --- | --- |
| stored models: title, name, latest version, saved at | `GET /models` |
| a model's versions; a version this engine cannot read is marked "cannot be started" with the reason | `GET /models/{name}` (`versions`; `start` is null) |
| upload: model file (required), rules file (optional), root process (only without rules, only with more than one process) | — |
| result: "Saved as *name* version *n*", or "Nothing changed: same as version *n*", with warnings | `model.save` receipt (`model.new`, `model.version`, `warnings`) |
| problems: a table of rule, severity, element, line:column, message | `model.save` receipt `details.problems` (`INVALID_MODEL`, `INVALID_RULES`) |
| "Start a course" on a model | opens the start dialog of *Courses* |

Without a rules file the console sends the default rules of research R5, and says "Saved with the
default rules: everything at this console, the trainer completes."

Refused before sending: an empty file, a file that is not UTF-8 text, a command over 1 MiB.

## Courses

| Shows | From |
| --- | --- |
| courses: name, model and version, status | `GET /courses` |
| start dialog: version (default latest), course name, people per role with min/max, provided attributes of members and of the course, process inputs; required ones marked | `GET /models/{name}?version=` (`start`) |
| refusal next to its field when the receipt names one, otherwise above the form | `course.start` receipt |
| open work, answering it, adding a person | as the current console (`GET /work`, `work.*`, `course.enrol`) |

## Status

For the course chosen in the header. Refreshed after every event of that course, and at least every
3 seconds while shown (research R7). A value that changed since the last refresh is highlighted for
3 seconds.

| Part | Shows | From `GET /courses/{course}` |
| --- | --- | --- |
| summary | status (running, completed, failed with `error`), model and version, clock, next deadline, overall percentage | `status`, `error`, `version`, `now`, `nextWakeup`, `progress` |
| progress | one row per activity, indented by `depth`: title, status, and "*n* of *m* done" where `started` > 1, with timed-out/failed counts; `SKIPPED` rows greyed out | `progress` |
| learners | one row per member, one column per competence (value and bar, empty if none), then the provided and declared member attributes | `competences`, `state.members`, `people` |
| course variables | name and value | `state.course`, `outputs` |
| process runs | one collapsed group per run: process, called by, member or group; inside, inputs and outputs | `runs` |

Overall percentage: `COMPLETED` rows over all rows minus `SKIPPED` rows, rounded down; 100% when the
course `status` is `COMPLETED`. A failed course keeps its percentage and shows *Failed*.

Values come as the API encodes them (`encode` in `src/engine/lpmn_engine/api.py`) and are shown: a
person, group or artifact by its id (a person also by the name kept in this browser, if any); a time in local time; a duration in
days, hours and minutes; a set as its size, expanded on demand.
