# Data model: Artifacts in the course status

Nothing new is stored. The engine reports what it already records (`Engine.artifacts`, runtime
§1.7); the console derives the rest when it draws.

## Artifact (reported by the engine)

The runtime record of docs/lpmn-runtime.md §1.7, in the JSON form the API already uses for `uses`
and `artifact.produced` (`api._artifact`). Values are encoded as in every query (`api.encode`).

| Field | JSON | Notes |
| --- | --- | --- |
| `artifact` | string | the id, `Type#n`; unique in the course |
| `type` | string | the artifact type's name; one of `artifactTypes[].name` |
| `attributes` | object | the type's attributes as recorded; one without a value may be missing or `null`, and both show as empty; fixed once recorded |
| `authors` | string[] | people ids |
| `agents` | string[] | agent profile names; empty when no agent took part |
| `agentId` | string | only when the external system gave one |
| `activity` | string | name of the activity that produced it |
| `createdAt` | string | ISO 8601, `Z` |
| `previous` | string \| null | id of the artifact it revises, of the same type (metamodel §8) |
| `content` | string \| null | a URI held outside the engine; not fetched by the console |

**Order**: as recorded (`Engine.artifacts`), kept through a restore (research R3).

## Artifact type (reported by the engine)

| Field | JSON | Notes |
| --- | --- | --- |
| `name` | string | as in the model |
| `title` | string \| null | null if the model gives none |
| `attributes` | string[] | the declared attributes, in model order |

**Order**: model order. Source: `Model.artifact_types`, plus a new `Model.artifact_type_titles`
filled like `competence_titles` (002).

## Piece of work (derived in the console)

| Field | Derived from |
| --- | --- |
| `first` | the artifact reached by following `previous` until it is null |
| `versions` | every artifact whose chain reaches `first`, newest first (R3 order, reversed) |
| `latest` | `versions[0]` |
| `type` | `first.type` |
| `people` | the union of `authors` of all versions; the person filter matches on it (FR-008) |

Rules:

- Every artifact belongs to exactly one piece of work (a chain ends, because `previous` always names
  an earlier artifact).
- A `previous` that names an id not in `artifacts` cannot happen. If it does, the artifact starts its
  own piece of work and the console does not fail.

## Section state (console, per shown course)

| Name | Kept | Reset |
| --- | --- | --- |
| `seenArtifacts` | ids drawn so far, to mark new ones (R8) | when another course is shown |
| `openTypes` | type groups the trainer opened or closed (FR-012) | same |
| `openHistories` | entries whose history is open | same |
| `filter` | the person id chosen, or none (FR-008) | same |
