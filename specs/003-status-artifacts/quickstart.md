# Quickstart: Artifacts in the course status

Validation guide. Prerequisites and server start as in
`specs/002-web-trainer-console/quickstart.md` §1–2 (demo mode, a fresh store).

## 1. Gates

```bash
uv run python src/tools/check_v5.py docs/examples/*.yaml
uv run python -m unittest discover -s src/engine/tests
uv run python src/engine/simulate.py
```

All three succeed. The simulator also checks that each scenario's `artifacts` match the engine's
records at its end (SC-002).

## 2. Scenarios in the browser

| # | Steps | Expected |
| --- | --- | --- |
| 2.1 | Start SCN01; open *Status* before doing anything | *Artifacts* says "No artifacts yet." |
| 2.2 | Complete *Tick moves card* for L1 with content `https://example.org/card-1`, and for L2 with `urn:store:1` | Within 5 s, *Moves card (2)*. L1's entry links to the URL (opens a new tab); L2's shows the text. Both marked for 3 s |
| 2.3 | In the people table, choose `MovesCard#1` in Anna's row | The view moves to that entry and marks it |
| 2.4 | Choose Marco in the person filter; wait for two refreshes | Only Marco's entries; counts follow; the filter is still Marco |
| 2.5 | Start the `src/engine/tests/fixtures/artifacts/revisions.yaml` fixture and complete its work in order | One entry for the piece of work, showing the revision; its *History* lists both versions, newest first. The first version has no entry of its own |
| 2.6 | In the `revisions.yaml` course, choose the first version's id in the people table (the fixture stores each version in a member variable) | The entry opens with its history at that version, marked |
| 2.7 | Complete work with content `javascript:alert(1)`, `data:text/html,x` and `file:///etc/hosts` | Each shown as text; nothing can be opened (SC-005) |
| 2.8 | Drive a course to about 200 artifacts (SCN02 with 12 learners, or several courses' worth with the 002 driver script); scroll halfway, open two groups, choose a person; wait for five refreshes | Groups started folded with counts; the scroll position, open groups and filter are unchanged; note the size of `GET /courses/{id}` (SC-004, research R2) |
| 2.9 | Start a model without artifact types | No *Artifacts* section |
| 2.10 | Time a new user finding "what Anna handed in for *Tick moves card*" and opening it | Under 30 s (SC-001) |
| 2.11 | Start the `src/engine/tests/fixtures/artifacts/agent.yaml` fixture; complete its work as the agent, with an `agent` id | The entry shows the authors "with *agent name*" (US1 scenario 4) |

## 3. Against the engine

```bash
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8731/courses/demo-1 | python3 -m json.tool
```

Every artifact in `artifacts` is in the section, as an entry or in a history, with the same
authors, activity, time, attributes, content and place in its history.

## Results (2026-12-21, T026)

Run in the built-in browser of the Claude desktop app, on a fresh store, with the server in `--demo`
mode. Models were saved and courses started through the API, and work was completed by a second
client (a script) while the page was open, so the times below are those of a live refresh.

| # | Result |
| --- | --- |
| 2.1 | pass: "No artifacts yet." |
| 2.2 | pass: each new artifact appeared within 0.01–0.9 s, marked; the `https` content is a link with `target="_blank"` and `rel="noopener noreferrer"`; `urn:store:1` is text |
| 2.3 | pass: `MovesCard#1` in Anna's row scrolled its entry into view and marked it |
| 2.4 | pass: with Marco chosen, two entries and the counts per type followed; still Marco after two refreshes |
| 2.5 | pass: `revisions.yaml` gives one *Draft* entry showing `Draft#5`; its history lists all five versions, newest first |
| 2.6 | pass: `Draft#1` in the people table opened the history at that version, scrolled to it and marked it |
| 2.7 | pass: `javascript:`, `data:` (66) and `file:` (67) contents are text; no link but `https` |
| 2.8 | pass, with a scratch model of 100 rounds of two artifacts: at 60 entries the groups started folded with counts. With one group open, the filter set and the page scrolled halfway, 70 more rounds left the scroll position (1672 px), the open groups and the filter unchanged. At 200 artifacts the course answer is 44 KB and takes 10 ms locally |
| 2.9 | pass: no *Artifacts* section for a model without artifact types |
| 2.10 | not run: it needs a person who has not seen the section, with a stopwatch |
| 2.11 | pass: "Anna (L1) with Reviewer"; the agent-only artifact reads "with Reviewer" |
| §3 | pass: after SCN01 ran to its end, the five artifacts of `GET /courses/{id}` are all in the section, and nothing else |

Found and fixed during the run: groups were folded again on every refresh until the trainer touched
them, so a course watched from its start folded everything once it passed 20 entries. Each group's
state is now decided once, when it first appears (FR-012, SC-004).
