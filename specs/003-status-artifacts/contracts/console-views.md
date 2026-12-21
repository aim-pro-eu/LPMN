# Contract: the Artifacts section of the Status view

Extends `specs/002-web-trainer-console/contracts/console-views.md` *Status*. Placed after *Course
variables* and before *Running processes*. Shown only when `artifactTypes` is not empty (FR-001).

## Layout

```text
Artifacts                                   Person: [ everyone ▾ ]
▸ Moves card (2)
▾ Business prompt (1)
    BusinessPrompt#2 · Marco (L2) · Revise prompt · Mon 12 Jan 19:20
      Task          Social post
      Fictional...  –
      Content       urn:store:9001          (text, copyable)
      ▸ History (2 versions)
          BusinessPrompt#2 · Marco (L2) · ...  (as above)
          BusinessPrompt#1 · Marco (L2) · ...
```

- One group per artifact type that has at least one entry under the current filter: a `<details>`
  whose summary is the type's title (or name in words) and its count of entries (FR-003). A type
  with no entries is not listed. With no entries at all: "No artifacts yet." (or "None by this
  person." under a filter).
- One entry per piece of work, showing its latest version (FR-003, data-model *Piece of work*):
  - the id;
  - authors, as `person()`, and agents after them ("with *Agent name*");
  - the activity's title (R9) and the time;
  - a table of every attribute of the type, with `show()` (empty: "–");
  - the content (R5).
- An entry with more than one version has a *History* `<details>` listing every version, newest
  first, each with the same details (FR-006).
- Entries and versions carry `id="artifact-<id>"` (escaped), so FR-007 can reach them.

## Behaviour

| Event | Result |
| --- | --- |
| The trainer opens or closes a group or a history | kept through refreshes until another course is shown |
| The trainer chooses a person in the filter | only entries with a version by that person; counts follow; kept through refreshes |
| The trainer chooses an artifact id elsewhere in the Status view | its group (and history) opens, the view scrolls to it, and it is marked for 3 s; the filter is cleared if it hid it |
| A new artifact is recorded | within 5 s its entry is shown and marked for 3 s |
| Content `http:`/`https:` | a link that opens a new tab, `rel="noopener noreferrer"` |
| Any other content | plain text, never a link |
| More than 20 entries in all, first drawing | groups start folded |
