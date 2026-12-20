# Quickstart: validating the web trainer console

Proves the feature end to end. Contracts: [course-query.md](contracts/course-query.md),
[console-access.md](contracts/console-access.md), [console-views.md](contracts/console-views.md).

## Prerequisites

```bash
uv sync
```

A fresh store, so nothing is stored yet:

```bash
export C=deployments/engine.yaml S=/tmp/lpmn-demo.db
rm -f $S $S.tokens.json
```

## 1. The quality gates still pass

```bash
uv run python src/tools/check_v5.py docs/examples/*.yaml
uv run python -m unittest discover -s src/engine/tests
uv run python src/engine/simulate.py
```

Expected: all succeed. The tests include those listed in the two contracts.

Baseline on `main` before this feature (2026-12-20, T002): all three pass; 338 tests (3 skipped),
every simulator scenario completes.

## 2. Start the demo

```bash
uv run python src/engine/lpmn_server.py --config $C --store $S --demo
```

Expected: it prints `Trainer console: http://127.0.0.1:8731/` with no token.

## 3. Scenarios in the browser

| # | Do | Expect | Covers |
| --- | --- | --- | --- |
| 3.1 | Open the bare address in a new private window | models and courses appear (both empty), no login; the demo notice is in the header | US4, FR-016, FR-017 |
| 3.2 | *Models* → upload `docs/examples/SCN01-lpmn.yaml` alone | "Saved as … version 1" with the default rules; listed | US1.1, US1.5, FR-004 |
| 3.3 | Upload it again | "Nothing changed: same as version 1" | US1.3 |
| 3.4 | Upload SCN01 with `deployments/SCN01-rules.yaml` | version 2 (different rules); version 1 still listed | US1.2, FR-002, FR-006 |
| 3.5 | Upload `src/engine/tests/fixtures/invalid/12.1-unique.yaml` | refused; the table lists the same rules and lines as `uv run python src/tools/check_v5.py` on that file (every fixture is compared by `test_models_api.py`) | US1.4, FR-005, SC-003 |
| 3.6 | Upload an empty file, then a binary file | refused before sending, with the reason | edge cases |
| 3.7 | Upload SCN03 (several processes) without rules | asked for the root process, first preselected | edge cases, R5 |
| 3.8 | *Start a course* on SCN01: name `demo-1`, trainer `T`, learners `L1`, `L2`, required attributes | course running; first work items shown | US2.1, US2.2 |
| 3.9 | Start another course named `demo-1` | refused; the reason is shown | US2.3 |
| 3.10 | *Status* of `demo-1` | summary, progress rows, mastery table with every competence (empty cells), course variables | US3.1–3.3, FR-012–FR-014 |
| 3.11 | In a second window, complete a work item that changes mastery | in the first window, within 5 s, the value and the activity's progress change and are highlighted; repeat for 10 steps, each within 5 s | US3.4, FR-015, SC-004 |
| 3.12 | Skip to deadlines until the course ends | status *Completed*, 100%, every row completed or skipped | US3.5, FR-012b |
| 3.13 | Repeat 3.8–3.12 for SCN02 to SCN06 | each ends | SC-002 |
| 3.14 | While running, stop the server, then start it again | the console says it is offline, keeps the open form, and resumes | edge cases |
| 3.15 | A person who has not seen the console, timed with a stopwatch, goes from SCN01 on disk to a running course | under 3 minutes, without help or the command line | SC-001 |

## 4. Agreement with the engine (SC-005)

For any course, the values shown agree with:

```bash
TOKEN=$(python3 -c "import json;print(json.load(open('$S.tokens.json'))['trainer-console'])")
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8731/courses/demo-1
```

## 5. Without demo mode

Start the server without `--demo`. Expected: the printed link has `#token=…&adapter=…`, the bare address asks
for it, and `GET /console/access` is 404.

## Results (2026-12-20, T048)

Run in the built-in browser of the Claude desktop app, on a fresh store, with the server in `--demo`
mode unless noted. A cleared `sessionStorage` stood in for a new private window.

| # | Result |
| --- | --- |
| 3.1 | pass: both lists empty, no login, the notice in the header; the page got its access from `/console/access` |
| 3.2 | pass: "Saved as scn01FirstBusinessPrompt, version 1", with the default-rules note |
| 3.3 | pass: "Nothing changed: the same as … version 1" |
| 3.4 | pass: version 2 with `SCN01-rules.yaml`; version 1 still under *Versions* |
| 3.5 | pass: one problem, `16:11`, rule 12.1, element `a`, as `check_v5.py` reports; `test_models_api.py` compares every invalid fixture |
| 3.6 | pass: "empty.yaml is empty."; "binary.yaml is not a text file (it is not UTF-8)." Nothing sent |
| 3.7 | pass: SCN03 offers its six processes, the first preselected |
| 3.8 | pass: `demo-1` running, the first work items listed with names |
| 3.9 | pass: "demo-1 has already started", beside the name field; the form kept |
| 3.10 | pass: summary, ten progress rows, every competence a column (empty until written), course variables |
| 3.11 | pass: a second client (a script calling the API) completed the course in 12 steps, 4 s apart; the status view changed after each within 0.5–1.2 s (at most 1207 ms), with highlighted values, mastery included |
| 3.12 | pass: *Completed*, 100%, eight rows completed and two skipped |
| 3.13 | not run in the console. The simulator runs all six examples through the gateway, 50 courses each, and now checks that every progress row ends completed or skipped: all pass |
| 3.14 | pass: the start form was open while the server stopped; the notice appeared, submitting said there is no connection and kept the form; after the restart the notice went away and the same form started `demo-2` |
| 3.15 | not run: it needs a person who has not seen the console, with a stopwatch |
| §4 | pass: mastery (0.80 for two competences, empty for the parent), statuses and skipped rows agree with `GET /courses/demo-1` |
| §5 | pass: the printed link has `token=` and `adapter=`; the bare address says to use it or `--demo`; `/console/access` is 401 without a token and 404 with one, as any unknown path |
