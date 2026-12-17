# Quickstart: checking that the engine works

**Plan**: [plan.md](./plan.md) | **Contracts**: [contracts/](./contracts/)

Run the commands from the repository root. Use only synthetic people. What was measured is under [Results](#results).

## Setup

```bash
uv sync
mkdir -p /tmp/lpmn && export S=/tmp/lpmn/courses.db C=/tmp/lpmn/engine.yaml
cp deployments/engine.yaml $C && echo '  lms: {}' >> $C        # a second adapter, for step 3
```

## 1. The gates (SC-001, SC-002, SC-003)

```bash
uv run python src/tools/check_v5.py docs/examples/*.yaml
uv run python -m unittest discover -s src/engine/tests
uv run python src/engine/simulate.py
uv run python src/engine/simulate.py --restore-every-command
```

**Expect**: six `OK`, no failed test, and `COMPLETED: 50` for each of the seven scenarios in both runs: SCN01 to SCN06, and ADAPTIVE with generated fragments.

## 2. A wrong model (User Story 1)

In a copy of SCN01, misspell a key, compare a number with a text in a condition, and route a jump to a node that does not exist. Run `check_v5.py` on it.

**Expect**: exit 1 and all three problems at once, each with rule, element and line.

## 3. A course over HTTP (User Stories 2 and 4)

```bash
uv run python src/engine/lpmn_admin.py save docs/examples/SCN01-lpmn.yaml deployments/SCN01-rules.yaml --config $C --store $S
uv run python src/engine/lpmn_server.py --config $C --store $S --demo
```

Open the printed address, start a course and complete some work.

**Expect**: work appears, and completing it opens the next. `GET /work` answers with the open items. With the token of `lms`, the list is empty; without a token the answer is 401. The tokens are in `$S.tokens.json`:

```bash
curl -i -H "Authorization: Bearer TOKEN" http://127.0.0.1:8731/work
```

## 4. Restart (User Story 3)

Kill the server with `kill -9` in the middle of the course and start it again.

**Expect**: the same open work, state and events. Anything answered with `ACCEPTED` is there.

## 5. Versions (FR-018)

With the server stopped, save the same files again, then with a changed title.

**Expect**: first `unchanged: ... version 1`, then `saved ... version 2`. The running course stays on version 1, and a new one uses version 2.

## 6. Agents and fragments (User Story 5)

```bash
uv run python -m unittest discover -s src/engine/tests -p 'test_a[dg]*.py' -v
```

**Expect**: valid, invalid, unsound and missing fragments are handled, and evidence shows profile and agent identifier.

## 7. Deleting (FR-031)

SCN01 takes many steps to finish, so save a small model, start a course `short` of it in the console, and complete its one activity:

```bash
cat > /tmp/lpmn/tiny.yaml <<'END'
model: tiny
processes:
  - process: main
    roles: { LEARNER: "1..*" }
    sequence:
      - { activity: read, type: STUDY, performers: [LEARNER] }
END
printf 'course: main\nroutes: [ { to: trainer-console } ]\n' > /tmp/lpmn/tiny-rules.yaml
uv run python src/engine/lpmn_admin.py save /tmp/lpmn/tiny.yaml /tmp/lpmn/tiny-rules.yaml --config $C --store $S
```

Save it while the server is stopped. After the course has ended, stop the server again, then:

```bash
uv run python src/engine/lpmn_admin.py courses --store $S
uv run python src/engine/lpmn_admin.py delete-course short --store $S --yes
```

**Expect**: refused for the running course of step 3. The ended one is gone, and the models and other courses remain.

## 8. Load and interruptions (SC-004 to SC-008)

```bash
LPMN_SLOW_TESTS=1 uv run python -m unittest discover -s src/engine/tests -p 'test_load.py' -v          # about 6 minutes
LPMN_SLOW_TESTS=1 uv run python -m unittest discover -s src/engine/tests -p 'test_interrupt.py' -v     # about 1 minute
```

**Expect**: the measured times are printed and within the targets of the [spec](./spec.md#measurable-outcomes).

## Results

Measured on 2026-12-17 on a laptop (Apple M2, 8 cores, 24 GB, macOS, Python 3.13.15), with the code not yet committed. Every target is met.

| Criterion | Result |
| --- | --- |
| SC-001 | six examples accepted without errors or warnings; 300 of 300 courses completed, and 50 of 50 of the scenario ADAPTIVE. `planWithTutor` of SCN03 is never reached, which is a known property of the example (engine README) |
| SC-002 | one broken model or more for each rule, each reported for that rule (`test_validate.py`) |
| SC-003 | every section of runtime §3 and every refusal code is named by a test; no expected gaps are left (`test_coverage.py`) |
| SC-004 | 1,025 simulated failures and 50 real kills: nothing lost, nothing repeated. 34,039 restores in 350 simulated courses, each equal to a course never interrupted. Running courses went on in an engine with a changed rule, their history unchanged |
| SC-005 | 0.1 s for each example |
| SC-006 | 11,707 results from 100 courses of 30 learners, 39 a second: median 0.03 s, 95% within 0.08 s, longest 0.21 s |
| SC-007 | 293 timeouts, seen by the adapter at most 0.26 s after their time |
| SC-008 | after a kill, the server answered in 0.2 s, and all 100 courses had accepted a new result in 1.1 s |
| SC-009 | a simulated LMS that uses only HTTP (`test_lms.py`) |
| SC-010 | 1,000 malformed models, 1,000 fragments and 1,000 messages: all refused, no change except the record of refused fragments, and the server went on answering |

Snapshots were 39 KB in the load test and at most 75 KB in the simulated courses. The load test used short texts, as large content is meant to be referenced by URI.

## Clean up

```bash
rm -r /tmp/lpmn
```
