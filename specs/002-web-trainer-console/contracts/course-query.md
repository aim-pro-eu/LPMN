# Contract: the `course` query, amended

An amendment to `docs/lpmn-api.md` §2 (Queries). It is made in the specification before any code uses
it (constitution Principle I), and the engine, its tests and `src/engine/README.md` follow in the same
change set (Principle II). It is additive: the keys that exist keep their meaning, and an adapter that
does not know the new keys can ignore them. Access is unchanged: the query needs `observes: [facts]`.

## Text to add to api §2

*(Not copied: everything below this note, down to* Not part of the amendment, *is the text T024 adds
to `docs/lpmn-api.md` §2, as one subsection* The state of a course*. It is normative once added.)*

`course(course)` also gives, for dashboards and the trainer console:

- `competences`: the competences of the course's model version, in model order, so a mastery not
  yet written shows as missing rather than unknown.
- `progress`: every activity of the root process and of the processes it calls, in the order of the
  text, with how many of its instances have started and ended, and whether more can start.
  Activities of generated fragments are not listed; their adaptive activity is.
- `runs`: the process instances that are running, other than the root, with their inputs and the
  outputs written so far.

`progress` describes the course as it is. A jump back (runtime §4.10) can make an activity that was
`COMPLETED` `OPEN` again.

Example of an answer:

```json
{
  "seq": 41, "course": "c-2027-01", "model": "sqlCourse", "version": 3,
  "status": "RUNNING", "error": null, "now": "2027-01-12T18:03:11Z", "nextWakeup": "...",
  "people": { "TRAINER": ["T"], "LEARNER": ["L1", "L2"] },
  "outputs": {},
  "state": { "course": {}, "members": { "L1": { "mastery": { "sql_select": 0.4 } } }, "groups": {} },

  "competences": [ { "name": "sql_select", "title": "Writing SELECT queries" } ],

  "progress": [
    { "activity": "lecture",  "title": "Lecture", "process": "introSql", "depth": 0,
      "status": "COMPLETED", "runs": { "started": 1, "open": 0, "completed": 1, "timedOut": 0, "failed": 0, "cancelled": 0 } },
    { "activity": "practice", "title": "Practice", "process": "introSql", "depth": 0,
      "status": "OPEN",      "runs": { "started": 2, "open": 1, "completed": 1, "timedOut": 0, "failed": 0, "cancelled": 0 } },
    { "activity": "solve",    "title": "Solve",    "process": "exercise", "depth": 1,
      "status": "OPEN",      "runs": { "started": 1, "open": 1, "completed": 0, "timedOut": 0, "failed": 0, "cancelled": 0 } },
    { "activity": "remedial", "title": "Remedial", "process": "introSql", "depth": 0,
      "status": "SKIPPED",   "runs": { "started": 0, "open": 0, "completed": 0, "timedOut": 0, "failed": 0, "cancelled": 0 } }
  ],

  "runs": [
    { "process": "exercise", "calledBy": "practice#2", "member": { "human": "L2" }, "group": null,
      "inputs": { "dataset": "urn:store:12" }, "outputs": { "score": null } }
  ]
}
```

| Key | Meaning |
| --- | --- |
| `competences[]` | `name`, `title` (null if the model gives none) |
| `progress[].process`, `depth` | the process the activity belongs to; 0 for the root process, +1 for each `calls`. A process called by several activities is listed once, under its first caller in text order; its counts include the instances of every call |
| `progress[].status` | `NOT_REACHED`: none started, one can still start. `OPEN`: one started, and one is open or more can start. `COMPLETED`: one started, none open, none can start. `SKIPPED`: none started and none can start |
| `progress[].runs` | instance counts. `started` = `open` + the four reasons of `work.closed` (§6). An instance waiting for an agent is `open` |
| `runs[]` | `calledBy` is the instance id of the calling activity; values are written as in the other queries |


**Can still start.** An activity *can still start* while the course is running and a live part of it
can still reach the activity:

| Live part | Reaches |
| --- | --- |
| a sequence at position *i* | the nodes at positions ≥ *i*, and what they contain (runtime §3.2) |
| an `if` | the branch its condition chose (runtime §3.2) |
| a choice not yet made / made | every branch / the branch chosen (runtime §1.4, runtime §3.2) |
| a parallel block | its branches that have not ended (runtime §3.2) |
| a `forEach` | its body, while runs are running or still to start (runtime §3.3) |
| a `repeat` | its body, until the block ends |
| an activity with `calls` or `adaptive` that is running | the process it runs (runtime §4.7) |

A node before a sequence's position is not reachable: a jump (runtime §3.6) can make it reachable again only
once the jump happens, and then its status changes (runtime §4.10). In an ended course nothing can start.

## Not part of the amendment

### Errors

Unchanged: `NOT_ALLOWED` without `observes: [facts]`, `NOT_STARTED` for an unknown course.

### Tests (in `src/engine/tests/`)

- A sequence: statuses move `NOT_REACHED` → `OPEN` → `COMPLETED`.
- An `if` and a choice: the branch not taken is `SKIPPED` once decided, and not before.
- A `forEach` over three learners: `started` 3, `OPEN` until the last ends.
- `calls`: the called process's activities have `depth` 1; `runs` lists the running call with its
  inputs, and drops it when it ends.
- A jump back: a `COMPLETED` activity becomes `OPEN`.
- One case per row of *Can still start*, including a parallel block and a `repeat`.
- A process called by two activities: listed once, with the counts of both calls.
- An ended course: no `NOT_REACHED` and no `OPEN` remain.
- `competences` lists every competence, including those nobody has a value for.
- All six examples, run by the simulator: at the end, every listed activity is `COMPLETED` or `SKIPPED`.
