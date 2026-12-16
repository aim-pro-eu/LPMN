# LPMN engine prototype

Executes LPMN draft-5 models with the semantics of [lpmn-runtime.md](../lpmn-runtime.md) §3. It is a pure Python library with no clock, threads, network or database, so it can later sit beside alm's `LearningService`. It is not connected to alm.

It needs Python 3.9+ and PyYAML.

```bash
python3 v5/engine/simulate.py                       # the six scenarios, 50 random courses each
python3 v5/engine/simulate.py SCN04 --seed 3 --log  # one course, with its log
python3 -m unittest discover -s v5/engine/tests     # one test per runtime rule
```

## How it works

| File | Content |
| --- | --- |
| [expr.py](lpmn_engine/expr.py) | expression parser, name checks, evaluator |
| [model.py](lpmn_engine/model.py) | YAML loader; expands the shorthands; checks names, scopes and jumps |
| [state.py](lpmn_engine/state.py) | runtime records; checks the type of every value that enters |
| [engine.py](lpmn_engine/engine.py) | blocks, runs, activities, timeouts, handlers, jumps, effects |
| [simulate.py](simulate.py) | plays the example scenarios with synthetic people |

The host sends commands and reads what is pending:

```python
eng = Engine(load_model(text))
eng.start("main", {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}, members={...})
task = eng.tasks("L1")[0]
eng.hand_in(task.id, "prompt", {"task": "SOCIAL_POST", "fictionalDataOnly": True}, by="L1")
eng.done(task.id, by="L1")
eng.advance("7d")                       # timers fire in order
```

- **Commands:** `start`, `add_person`, `hand_in`, `done`, `choose`, `advance`, `service_succeeded`, `service_failed`, `provide_fragment`, `generation_failed`. A command is refused (`Refused`) or applied completely.
- **Persistence:** the same commands always give the same execution, so `eng.journal` (JSON) is the saved state and `Engine.replay` restores it.
- **Jumps:** running work is a tree of scopes, and a jump cancels one subtree. This has the effect of the epochs of runtime §4.10.

## Not covered

- Static type checking: a comparison of the wrong types is found only when it is evaluated. In a condition it counts as `false` and is logged as `EXPRESSION_ERROR`, so look for those.
- The full validation of metamodel §12: use [check_v5.py](../tools/check_v5.py) too.
- Soundness of generated fragments; constraint `strategies`.
- An agent's `reads` and `writes`, and state changes an agent makes outside effects.
- Reading or writing the whole `member.mastery` map.
- Pausing a course, and changing the model of a running one.

## What the prototype had to decide

The specification leaves these open or contradicts itself. Each needs a decision in the spec.

| # | Question | What the prototype does |
| --- | --- | --- |
| 1 | Is `not null` true? Expressions §6 covers `null` only as a whole condition | `null` counts as false inside `and`, `or` and `not`, so `not null` is true |
| 2 | `any`, `all`, `count`, `filter`, `collect` and `avg` over `null`; `size(null)` | `null` is the empty set for binders; `size(null)` is `null` |
| 3 | Does one performer or every performer say "done"? | one; `Engine(model, done="all")` asks everyone |
| 4 | Nobody is bound to an activity with performers. For a choice, an empty `by` fails | an error, `NO_PERFORMERS`, handled by `onError` |
| 5 | `forEach` gives no one and `atLeast` is above zero: the block can never complete | the process fails |
| 6 | `orderBy` gives `null`. Ties: by element *name* (notation §7.4) or *id* (runtime §3.3)? | `null` last; by id, with `L2` before `L10` |
| 7 | A `provided` attribute that is not optional and has no default is required of everyone, so a trainer needs a `priorSql`, `department` or `programme` | as specified: the person is refused |
| 8 | Runtime §3.9 logs expression errors, but `ELogAction` has no action for it | logs `EXPRESSION_ERROR` |
| 9 | `Evidence` needs `kind` and `producedBy`. Nothing in a model gives the kind, and an update step that writes mastery has no producer (SCN01, SCN02, SCN04, SCN06) | keeps neither |
| 10 | Who has "completed" an activity in `completed(@a)`, and in which process? | its performers and its `member`, anywhere in the course |
| 11 | Names are unique in the model, yet every fragment must return outputs with the same names | a fragment has its own names |
| 12 | How does a new group name another one formed with it, as `challenger` in SCN04? | by `label` |
| 13 | An effect of an update step cannot be evaluated; an update step has no `onError` | the process fails |

## What the simulation found in the examples

The synthetic people are late for 15% of the activities that have a time limit, and can cite only artifacts shown in `uses`. With 200 courses per scenario, every course now completes.

- **SCN05 and SCN06 could get stuck (fixed).** `createOwnWorksheet` (SCN05) and `testAiAnswers` (SCN06) may time out with nothing handed in. The next activity then had to return an artifact that required the missing one, and it has no time limit. Only 69 and 143 of 200 courses completed. `MakingOfRecord.material` and `TaskSorting.basedOn` are now optional.
- **SCN03 has an activity that can never run (open).** `planWithTutor` is for trainees without a plan, but `planFirstSegment` has no time limit, so everyone has one by then.

The simulator exits with status 1 if a course fails or gets stuck.
