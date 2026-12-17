# LPMN engine prototype

Executes LPMN draft-5 models with the semantics of [lpmn-runtime.md](../../docs/lpmn-runtime.md) §3. It is a pure Python library with no clock, threads, network or database, so it can later sit beside alm's `LearningService`. The engine side of the [LPMN Engine API](../../docs/lpmn-api.md) is implemented on top of it. The [gateway](lpmn_gateway.py) sits between it and the adapters. The only adapter so far is a trainer console. It is not connected to alm.

It runs in the project's virtual environment, managed with [uv](https://docs.astral.sh/uv/). [pyproject.toml](../../pyproject.toml) sets the Python version (3.13 or later) and the dependencies. From the repository root, `uv sync` creates the environment in `.venv`, and `uv run` runs a command in it:

```bash
uv run python src/engine/simulate.py                       # the six scenarios, 50 random courses each
uv run python src/engine/simulate.py SCN04 --seed 3 --log  # one course, with its log
uv run python -m unittest discover -s src/engine/tests     # the runtime rules, the API, the gateway and the server
```

## How it works

| File | Content |
| --- | --- |
| [expr.py](lpmn_engine/expr.py) | expression parser, name checks, evaluator |
| [model.py](lpmn_engine/model.py) | YAML loader; expands the shorthands; checks names, scopes and jumps |
| [state.py](lpmn_engine/state.py) | runtime records; checks the type of every value that enters |
| [engine.py](lpmn_engine/engine.py) | blocks, runs, activities, timeouts, handlers, jumps, effects |
| [api.py](lpmn_engine/api.py) | the API: JSON commands, receipts, work items, event feed |
| [lpmn_gateway.py](lpmn_gateway.py) | the gateway: references, early and late commands, routes, permissions, clock, storage |
| [lpmn_server.py](lpmn_server.py) | the gateway over HTTP, for adapters |
| [console/](console/app.js) | the trainer console, a web page without dependencies |
| [simulate.py](simulate.py) | plays the example scenarios through the gateway, with synthetic people and a simulated LMS |

A host uses it through the API. Everything that goes in or out is JSON:

```python
api = CourseApi(load_model(text), "c-2027-01", completion={"default": "TRAINER"})
api.submit({"id": "1", "type": "course.start", "data": {"process": "main", "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}}},
           at="2027-01-11T09:00:00Z")                 # → receipt
item = api.work(performer="L1")["items"][0]
api.submit({"id": "2", "type": "work.complete", "work": {"id": item["id"]}, "actor": {"id": "L1"},
            "data": {"outputs": {"prompt": {"task": "SOCIAL_POST", "fictionalDataOnly": True}}}},
           at="2027-01-11T10:00:00Z")
api.tick("2027-01-18T09:00:00Z")                      # time has passed; due timers fire in order
api.events(after=0)                                   # the numbered feed
```

- **Commands** are accepted completely or refused with a code. Sending one again returns the same receipt and does nothing.
- **Who may complete work** is the `completion` policy ([API §7](../../docs/lpmn-api.md#7-deployment-file)). By default it is the activity's `TRAINER`, if it has one, otherwise any performer.
- **Persistence:** the same commands always give the same execution, so `api.journal` (JSON) is the saved state, and `CourseApi.replay` restores the course, its receipts and its feed. Storing the journal is up to the host. If a call raises an exception instead of returning a receipt, that is a bug: discard the object and replay.
- **In Python**, `Engine` can also be used directly (`start`, `contribute`, `complete`, `choose`, `advance`, ...), which is what the API and the runtime tests do.
- **Jumps:** running work is a tree of scopes, and a jump cancels one subtree. This has the effect of the epochs of runtime §4.10.

### The gateway

Adapters do not call the engine but the gateway, which serves one model with its [deployment file](../../docs/lpmn-api.md#7-deployment-file) and any number of courses:

```python
from lpmn_gateway import FileStore, Gateway

g = Gateway(model_text, deployment_text, FileStore("courses.jsonl"))
g.submit("trainer-console", {"id": "1", "type": "course.start", "course": "c1",
                             "data": {"people": {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}}}, at="2027-01-11T09:00:00Z")
g.events("campus-lms")                                # what is new for this adapter
g.work("campus-lms")                                  # its open work
g.tick(g.next_wakeup)                                 # the host calls this when that time comes
```

- **The host** passes the time, and the name of the adapter after authenticating it.
- **The store** is one file with every call that had an effect, written before the call returns. Opening the gateway again on it restores everything. It contains learners' work, so only its owner can read it.
- **If a call raises an unexpected exception**, for example because the disk is full, the gateway stops answering. Open it again on its store; the adapter sends the command again.
- **The store belongs to one model and deployment file.** Changing either while courses run is not supported, and an engine whose behaviour has changed may replay an old store differently.

### The trainer console

```bash
uv run python src/engine/lpmn_server.py docs/examples/SCN01-lpmn.yaml deployments/SCN01-console.yaml --store scn01.jsonl --demo
```

It prints the address to open. The page starts courses, adds people, and shows the open work with a form for each. `--demo` adds a button that moves the clock to the next deadline.

- **It is for one trainer, at one computer.** The trainer records the work of everyone, and chooses for whom (*Recorded for*). Whoever has the address can do the same, so learners should not get it.
- **Names** typed in the console stay in that browser. The store has only ids, so use ids that do not identify anyone.
- **Tokens** are in `<store>.tokens.json`. Keep both files out of git.
- **It stops when the gateway does**, for example when the disk is full. Start it again with the same command.

## Not covered

- Static type checking: a comparison of the wrong types is found only when it is evaluated. In a condition it counts as `false` and is logged as `EXPRESSION_ERROR`, so look for those.
- The full validation of metamodel §12: use [check_v5.py](../tools/check_v5.py) too.
- Soundness of generated fragments; constraint `strategies`.
- Enforcing an agent's `writes`. `reads` is applied: an agent's work item shows only the state its profile may read.
- Reading or writing the whole `member.mastery` map.
- Pausing a course, and changing the model of a running one.

## What the prototype had to decide

The specification leaves these open or contradicts itself. Each needs a decision in the spec.

| # | Question | What the prototype does |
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

## What the simulation found in the examples

The synthetic people are late for 15% of the activities that have a time limit, and can cite only artifacts shown in `uses`. With 200 courses per scenario, every course now completes.

- **SCN05 and SCN06 could get stuck (fixed).** `createOwnWorksheet` (SCN05) and `testAiAnswers` (SCN06) may time out with nothing handed in. The next activity then had to return an artifact that required the missing one, and it has no time limit. Only 69 and 143 of 200 courses completed. `MakingOfRecord.material` and `TaskSorting.basedOn` are now optional.
- **SCN03 has an activity that can never run (open).** `planWithTutor` is for trainees without a plan, but `planFirstSegment` has no time limit, so everyone has one by then.

The simulator exits with status 1 if a course fails or gets stuck.
