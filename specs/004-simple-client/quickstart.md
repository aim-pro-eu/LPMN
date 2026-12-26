# Quickstart: A simple programming interface

Validation guide. Run everything from the repository root, after `uv sync`.

## 1. Gates

```bash
uv run python src/tools/check_v5.py docs/examples/*.yaml
```

```bash
uv run python -m unittest discover -s src/engine/tests
```

```bash
uv run python src/engine/simulate.py
```

```bash
LPMN_SLOW_TESTS=1 uv run python -m unittest discover -s src/engine/tests
```

The last one repeats the second with interruptions and load, and takes about 8 minutes.

## 2. By the tests

| # | Criterion | Test | Expected |
| --- | --- | --- | --- |
| 2.1 | SC-001 | `test_docs.py` | the grader of the guide has at most 15 lines of code, and grades |
| 2.2 | SC-002 | `test_docs.py` | the first program of the library guide has at most 20 lines, and ends its course |
| 2.3 | SC-003 | `test_client.py` | 100 courses with lost answers, repeated commands and restarted adapters: each submission counts once |
| 2.4 | SC-004 | `test_local.py` | six scenarios, with the same ids and times: equal receipts, events and state, locally and over HTTP |
| 2.5 | SC-005 | `git diff` of the existing tests | only expected values changed, and the helpers of research R13 |
| 2.6 | SC-006 | `test_docs.py` | all examples pass; a broken copy is reported with document and line |
| 2.7 | FR-002 | `test_client.py` | the client, copied alone into an empty folder, can be imported by `python -I` |

## 3. By hand: a new adapter

In a fresh copy of the repository, follow the adapters guide from its beginning: set up the essay course,
start the server, run the grader.

| # | Steps | Expected |
| --- | --- | --- |
| 3.1 | Run the LMS and the grader of the guide; submit an essay | it is graded; the course ends |
| 3.2 | Stop the server while the grader runs; start it again | the grader goes on by itself |
| 3.3 | Make the function raise an error that contains the text `secret` | *Grade by hand* opens for the trainer. `secret` is in no event and not in the store |

## 4. In the console

Start the server with `--demo` as in the [engine README](../../src/engine/README.md#running-it), with SCN02 saved.

| # | Steps | Expected |
| --- | --- | --- |
| 4.1 | Start a course without learners | the message is at *Learner*; what was typed stays |
| 4.2 | Leave out two attributes of two people | both messages are shown, each at the table of attributes |
| 4.3 | Add a person who takes part already | the message is at the person's field |
| 4.4 | Save a model without rules, as before | saved with the default rules of the console |
| 4.5 | Look at open work of each kind that the scenarios have | shown as before |

## Results

Measured on 2026-12-23 on a laptop (Apple M2, 8 cores, 24 GB, macOS, Python 3.13.15), with the code not yet
committed. Every criterion is met.

| Criterion | Result |
| --- | --- |
| Gates (§1) | six examples accepted; 459 tests pass, the 3 slow ones included; 50 of 50 courses completed in each of the seven simulated scenarios. With `--restore-every-command`, SCN04 and SCN05 give 10,973 restored courses, each equal to one never interrupted |
| Load | 11,682 results from 100 courses of 30 learners, 41 a second: median 0.02 s, 95% within 0.07 s, as before the change |
| SC-001 | the grader has 7 lines of code |
| SC-002 | the first local program has 15 lines of code, and ends a course with a deadline |
| SC-003 | 100 courses with lost, repeated and unanswered requests: each submission counted once |
| SC-004 | the six scenarios and ADAPTIVE: equal receipts, events and state locally and over HTTP |
| SC-005 | the older tests send the same messages. Changed expectations: `model.save` without rules is no longer an error (b), stored events get the new keys as empty (c), and one more rules example is in the API document |
| SC-006 | examples broken on purpose in each of the three guides were reported with document and line. For a program that runs as a process, it is the line where the program begins, with what it printed |
| SC-007 | §4 in a browser: 4.1 to 4.5 as expected |
| §3 | from a copy of the working files, with the commands of the guide: 3.1 to 3.3 as expected. After the server was killed, all three adapters went on by themselves. The text `secret` was in no event, in no store file and not in the grader's own output |

**Found on the way.** The slow tests with a real server (`test_interrupt.py`, `Killed`, and `test_load.py`) had not worked
since commit 85c1ba2: they read the token from the printed link, to which that commit added the adapter's name.
They are corrected here. Slow tests are skipped by default, so nothing had shown it.
