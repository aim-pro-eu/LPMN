# Contract: the course query, amended

Amends docs/lpmn-api.md §2 *The state of a course* (feature 002). The amendment is written in that
document first, and recorded in §10 *Decisions*. The other keys are unchanged.

`course(course)` also gives:

- `artifactTypes`: the artifact types of the course's model version, in model order, so a view can
  show an attribute that has no value yet.
- `artifacts`: every artifact recorded in the course, in the order recorded (also after a
  restore), in the same form as in `uses`.

Example (excerpt):

```json
{
  "artifactTypes": [
    { "name": "MovesCard", "title": "Moves card", "attributes": ["movesTicked"] },
    { "name": "BusinessPrompt", "title": null, "attributes": ["task", "fictionalDataOnly"] }
  ],
  "artifacts": [
    { "artifact": "MovesCard#1", "type": "MovesCard", "attributes": { "movesTicked": 3 },
      "authors": ["L1"], "agents": [], "activity": "tickMovesCard",
      "createdAt": "2027-01-12T18:03:11Z", "previous": null, "content": "https://example.org/card-1" },
    { "artifact": "BusinessPrompt#2", "type": "BusinessPrompt", "attributes": { "task": "SOCIAL_POST" },
      "authors": ["L2"], "agents": [], "activity": "revisePrompt",
      "createdAt": "2027-01-12T18:20:00Z", "previous": "BusinessPrompt#1", "content": "urn:store:9001" }
  ]
}
```

| Key | Meaning |
| --- | --- |
| `artifactTypes[]` | `name`; `title` (null if the model gives none); `attributes`: the declared attribute names |
| `artifacts[]` | the runtime record (runtime §1.7) without `producedIn`. `agentId` only when given. A model with no artifact types gives two empty lists |

Tests: `src/engine/tests/test_artifacts.py`, and the end-of-scenario check of `simulate.py`.
