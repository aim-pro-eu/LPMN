# LPMN engine

Executes LPMN draft-5 models with the semantics of [lpmn-runtime.md](../../docs/lpmn-runtime.md), and implements the [LPMN Engine API](../../docs/lpmn-api.md) with its gateway and HTTP binding. It runs as one program on one computer, and keeps models and courses in one SQLite file. The only adapter so far is a trainer console. It is not connected to alm or to a real LMS.

It runs in the project's virtual environment, managed with [uv](https://docs.astral.sh/uv/). [pyproject.toml](../../pyproject.toml) sets the Python version (3.13 or later) and the dependencies; the engine itself needs only PyYAML. From the repository root, `uv sync` creates the environment in `.venv`.

## Running it

```bash
export C=deployments/engine.yaml S=courses.db
uv run python src/tools/check_v5.py docs/examples/SCN01-lpmn.yaml          # every problem of a model, with rule and line
uv run python src/engine/lpmn_admin.py save docs/examples/SCN01-lpmn.yaml deployments/SCN01-rules.yaml --config $C --store $S
uv run python src/engine/lpmn_server.py --config $C --store $S --demo      # prints the address of the trainer console
```

| File | Whose | What it says |
| --- | --- | --- |
| [engine.yaml](../../deployments/engine.yaml) | the operator's | which adapters exist, and what each may do ([API §7](../../docs/lpmn-api.md#7-engine-configuration)) |
| [SCN01-rules.yaml](../../deployments/SCN01-rules.yaml) | the author's, saved with each model version | which process is the course, who gets which work, who may complete it |
| `courses.db` | the engine's | models, courses, events, commands. It holds learners' work: only its owner can read it |
| `courses.db.tokens.json` | the engine's | one token per adapter, made at the first start |

The last two must stay out of git. `--demo` adds a button that moves the clock to the next deadline, and lets the console open from the bare address (below). Without it, the server prints a link that carries the console's token.

A model can also be uploaded in the console instead of with `lpmn_admin.py save`.

With the server stopped, the operator can also list the courses, and delete one that has ended:

```bash
uv run python src/engine/lpmn_admin.py courses --store $S
uv run python src/engine/lpmn_admin.py delete-course NAME --store $S --yes
```

### What to expect

- **Restarts.** A command answered with a receipt is on disk. Start the program again with the same command, and every course goes on where it was.
- **Model versions** never change. A running course keeps its version, and a new one gets the latest.
- **A new version of the engine** reads the saved state of a course, not its past commands. So it goes on with old courses even if a rule now behaves differently, and their history stays as it was.
- **If an unexpected error occurs in one course**, that course stops and the others go on. If the store cannot be written, for example because the disk is full, the program stops. Start it again; the adapters send again what was not answered.
- **Stores of the prototype** (`.jsonl`) cannot be read.

### The trainer console

- **It is for one trainer, at one computer.** The trainer records the work of everyone, and chooses for whom (*Recorded for*). Whoever has the address can do the same, so learners should not get it.
- **Names** typed in the console stay in that browser. The store has only ids, so use ids that do not identify anyone.
- **Three views.** *Models*: upload a model, with its deployment rules or without; the engine's problems are shown as `check_v5.py` prints them, and each stored version can start a course. *Courses*: the courses and their open work. *Status*: progress, mastery per competence, attributes, course variables, artifacts and running processes, read again every 3 seconds. Artifacts are grouped by type, one entry per piece of work with its earlier versions as its history; content is opened only when it is an `http`/`https` link, anything else is shown as text.
- **Default rules.** A model uploaded without rules is saved with `course: <the chosen process>` and one route, to the console's adapter. So all work comes to the console, and the trainer completes it ([API §8](../../docs/lpmn-api.md#8-deployment-rules)).
- **`--demo` gives the console's token to any page of this computer** that asks `GET /console/access`: so anyone, or any program, on this computer can act as the console. It is refused for another `Host` (against DNS rebinding) and sends no CORS header, so other sites cannot read it. The route belongs to the console, not to the API. Every view says it is a demo; use only synthetic people and data.

## Checking it

```bash
uv run python -m unittest discover -s src/engine/tests                        # everything except the slow tests
LPMN_SLOW_TESTS=1 uv run python -m unittest discover -s src/engine/tests      # with interruptions and load, about 8 minutes
uv run python src/engine/simulate.py                                          # seven scenarios, 50 random courses each
uv run python src/engine/simulate.py SCN04 --seed 3 --log                     # one course, with its log
uv run python src/engine/simulate.py --restore-every-command                  # each course beside one that is never interrupted
```

The measured results are in the [quickstart](../../specs/001-lpmn-execution-engine/quickstart.md#results).

## How it works

| File | Content |
| --- | --- |
| [expr.py](lpmn_engine/expr.py) | expression parser, name checks, evaluator |
| [types.py](lpmn_engine/types.py) | the types of expressions, checked before anything runs |
| [model.py](lpmn_engine/model.py) | YAML loader; expands the shorthands |
| [validate.py](lpmn_engine/validate.py) | the rules of metamodel §12, for models and fragments; [check_v5.py](../tools/check_v5.py) prints them |
| [soundness.py](lpmn_engine/soundness.py) | whether a generated fragment can always end |
| [state.py](lpmn_engine/state.py) | runtime records; checks the type of every value that enters |
| [engine.py](lpmn_engine/engine.py) | blocks, runs, activities, timeouts, handlers, jumps, effects |
| [snapshot.py](lpmn_engine/snapshot.py) | the live state of a course as JSON, and back |
| [api.py](lpmn_engine/api.py) | one course through JSON: commands, receipts, work items, events |
| [progress.py](lpmn_engine/progress.py) | `progress` and `runs` of the `course` query: what has run and what can still start ([API §2](../../docs/lpmn-api.md), *The state of a course*) |
| [lpmn_config.py](lpmn_config.py) | the engine configuration and the deployment rules |
| [lpmn_gateway.py](lpmn_gateway.py) | many courses and adapters: references, early and late commands, routes, permissions, clock |
| [lpmn_store.py](lpmn_store.py) | the SQLite file |
| [lpmn_client.py](lpmn_client.py) | the client for adapters in Python: commands, work, events, sending again, serving work with a function. Standard library only, so it can be copied alone |
| [lpmn_local.py](lpmn_local.py) | the local engine: a gateway with its store and time inside a program, used through the same client |
| [lpmn_server.py](lpmn_server.py), [lpmn_admin.py](lpmn_admin.py) | HTTP, and the operator's commands |
| [console/](console/app.js) | the trainer console, a web page without dependencies, in ES modules: `app.js` the page and its views, `gateway.js` access, calls and the event feed, `dom.js` elements and form controls, `values.js` values as the API writes them, `work.js` open work, `courses.js` starting courses and adding people, `models.js` upload and versions, `status.js` the status of a course, `artifacts.js` its artifacts |
| [simulate.py](simulate.py) | plays the scenarios through the gateway, with synthetic people, agents and LMS |

The same engine runs inside a Python program, without a server, configuration or tokens:

```python
from lpmn_local import LocalEngine

with LocalEngine(start="2027-01-11T09:00:00Z") as engine:             # in memory; with a path, in a file
    me = engine.client()
    me.save_model(open("course.yaml").read())
    me.start("c-1", "sqlCourse", {"TRAINER": ["T"], "LEARNER": ["L1"]})
    me.work(activity="lecture")[0].complete(by="T")
    engine.advance("7d")                                              # due timers fire in order
```

How to use it is in the [library guide](../../docs/lpmn-engine-library.md), which also describes `CourseApi`, for programs that store courses themselves. The package `lpmn_engine` has no clock, threads, network or database; its modules are described in [the inside of the engine](../../docs/lpmn-engine-internals.md). To connect another system to a server, read the [adapters guide](../../docs/lpmn-adapters.md).

- **Commands** are accepted completely or refused with a code.
- **Each command is one transaction** of the gateway: the state of the course, its events, the work items and the receipt are written together, or not at all.
- **Jumps:** running work is a tree of scopes, and a jump cancels one subtree. This has the effect of the epochs of runtime §4.10.
- **Progress** is computed when the `course` query is asked, and nothing is added to the state for it. Instance ids are `activity#n` and their counter is saved, so `started` is known. An instance that ended is in `closed` with how it ended, also when it had no work item of its own (`calls`, `adaptive`, or it failed first); one skipped by `onUnmet` never ran and is not counted. Courses saved before this was kept do not count such instances. If a generated fragment uses the name of an activity of the model, its instances are counted with that activity.
- **Artifacts** in the `course` query are the engine's own records, in the order recorded, in the form of `uses`; `artifactTypes` gives each type's title and attributes. Nothing is added to the state for them. `producedIn` is not reported ([API §2](../../docs/lpmn-api.md), *The state of a course*).

## Not covered

- **Records that exist only as log entries.** The engine has no list of them to ask for:

  | Record | Log entries |
  | --- | --- |
  | `Evidence` (runtime §1.6) | `EVIDENCE_RECORDED` |
  | `ServiceCall` (§1.9) | `SERVICE_CALLED`, and the end of its work item |
  | `RemediationRecord` (§1.8) | `PREREQUISITE_UNMET`, `REMEDIATION_STARTED`, `JUMP`, `HANDLER_EXHAUSTED` |

- **Soundness has limits** (runtime §3.8). Conditions are not evaluated, so a fragment is refused if it could get stuck on a path that its conditions would never take. A `forEach` is tried with at most two runs, so a deadlock that needs three is not found. A fragment with more than 50,000 states is refused, because it could not be decided. Only fragments are checked: for an author's model, the simulator can show that it gets stuck, but not that it never does.
- **The Coloured Petri Net** of runtime §4 is not built. The engine is meant to behave like it, which is tested rule by rule and not proved.
- **Stored fragments** are kept for audit. No command or page shows them.
- Pausing or cancelling a course, changing the model or the rules of a running one, and erasing one person from a course. The API does not define them.
- **The client** is only for Python, and for one thread at a time. Neither it nor the engine is an installable package.
- TLS, accounts for several trainers, and more than one server. Put a web server with TLS in front of it.

## What the engine had to decide

The specification leaves these open or contradicts itself. Each needs a decision in the spec.

| # | Question | What the engine does |
| --- | --- | --- |
| 1 | Is `not null` true? Expressions §6 covers `null` only as a whole condition | `null` counts as false inside `and`, `or` and `not`, so `not null` is true |
| 2 | `any`, `all`, `count`, `filter`, `collect` and `avg` over `null`; `size(null)` | `null` is the empty set for binders; `size(null)` is `null` |
| 3 | Does one performer or every performer say "done"? | *Decided: this is engine policy, not part of LPMN.* See `completion` above |
| 4 | Nobody is bound to an activity with performers. For a choice, an empty `by` fails | an error, `NO_PERFORMERS`, handled by `onError` |
| 5 | `forEach` gives no one and `atLeast` is above zero: the block can never complete | the process fails |
| 6 | `orderBy` gives `null`. Ties: by element *name* (notation §7.4) or *id* (runtime §3.3)? | `null` last; by id, with `L2` before `L10` |
| 7 | A `provided` attribute that is not optional and has no default is required of everyone, so a trainer needs a `priorSql`, `department` or `programme` | as specified: the person is refused |
| 8 | Runtime §3.9 logs expression errors, but `ELogAction` has no action for it | logs `EXPRESSION_ERROR` |
| 9 | `Evidence` needs `kind` and `producedBy`. Nothing in a model gives the kind, and an update step that writes mastery has no producer (SCN01, SCN02, SCN04, SCN06) | keeps neither |
| 10 | Who has "completed" an activity in `completed(@a)`, and in which process? | its performers and its `member`, anywhere in the course |
| 11 | *(Not a gap: metamodel §10 says a fragment is a model of its own)* | a fragment has its own names |
| 12 | How does a new group name another one formed with it, as `challenger` in SCN04? | by `label` |
| 13 | An effect of an update step cannot be evaluated; an update step has no `onError` | the process fails |
| 14 | A value that may be `null` in a slot that takes none, such as `performers: { LEARNER: member.partner }` with an optional `partner` | not reported when the model is checked; at runtime an `EXPR_ERROR`, if it is `null` then. Only a literal `null` is refused |
| 15 | `member.mastery` as a whole: its type has no name, and no text says what writing it means | it can only be copied from another person (`member.mastery = h.mastery`). Writing replaces the whole map, and evidence is recorded for each competence that changed |
| 16 | In which order do branches and runs that start together take their first step? | in the order of the text, or of the turns |
| 17 | A refused fragment: runtime §3.8 logs `FRAGMENT_GENERATED` before the validation, and API §4 says that a refused command changes nothing in the course | the event is logged and the attempt is counted. Nothing else changes |
| 18 | The state for the generator (runtime §3.8) can change while it works | the state at the moment when the work item opened is shown, stored with each fragment, and shown again after a refusal |
| 19 | `work.contribute` and `work.complete` for the same work name different agents | the last one named is recorded |
| 20 | `course.start` names an id twice under one role, or under two roles (API §4 says nothing) | accepted: twice under one role is one person; under two roles the person has both. Raised for `docs/lpmn-api.md` |

## What the simulation found in the examples

The synthetic people are late for 15% of the activities that have a time limit, and can cite only artifacts shown in `uses`. Every course now completes.

- **SCN05 and SCN06 could get stuck (fixed).** `createOwnWorksheet` (SCN05) and `testAiAnswers` (SCN06) may time out with nothing handed in. The next activity then had to return an artifact that required the missing one, and it has no time limit. Only 69 and 143 of 200 courses completed. `MakingOfRecord.material` and `TaskSorting.basedOn` are now optional.
- **SCN03 has an activity that can never run (open).** `planWithTutor` is for trainees without a plan, but `planFirstSegment` has no time limit, so everyone has one by then.

The simulator exits with status 1 if a course fails or gets stuck.
