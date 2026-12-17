# Contract: course snapshot, format 1

Internal to the engine, but a contract with **later versions** of it: whatever is released must remain readable (FR-030). It is JSON.

```json
{
  "format": 1, "seq": 41,
  "status": "RUNNING",
  "now": "2027-01-12T18:03:11Z",
  "ids": { "practice": 2 },
  "course": { "gallery": { "set": [{ "artifact": "SqlSolution#1" }] } },
  "humans": { "L1": { "attributes": {}, "mastery": { "sql_select": 0.4 } } },
  "groups": {}, "artifacts": {},
  "completions": [["L1", "lecture"]],
  "closed": { "lecture#1": "COMPLETED" },
  "pools": { "lab_2": 19 }, "waiting": [7], "work": [5], "new": [],
  "timers": [{ "at": "2027-01-12T19:00:00Z", "frame": 5, "action": "time_out" }],
  "fragments": { "practice#1/1": { "process": "p1" } },
  "frames": [
    { "id": 1, "parent": null, "kind": "process", "node": ["introSql"], "fields": {} },
    { "id": 2, "parent": 1, "kind": "sequence", "node": ["introSql"], "fields": { "index": 1 } },
    { "id": 3, "parent": 2, "kind": "forEach", "node": ["introSql", 1], "fields": {} }
  ]
}
```

(Shortened: `fields` is complete in a real one.)

## Values

| Value | Written as |
| --- | --- |
| null, true, number, text | itself |
| duration | `{ "duration": [days, seconds, microseconds] }`, exact and possibly negative |
| time | `{ "time": "2027-01-12T19:00:00Z" }` |
| person, group, artifact | `{ "human": id }`, `{ "group": id }`, `{ "artifact": id }` |
| group or artifact handed in, before its activity completes | `{ "new": n }`, a position in `new`, because such groups can refer to each other |
| attribute of a new group that takes its default | `{ "default": true }` |
| unmet prerequisite | `{ "prerequisite": [position, goal] }` |
| model element | `{ "element": name }` |
| set | `{ "set": [...] }`, in order |

Text is never confused with the others, because those are always objects.

## Frames

- Parents come before children, and children are in order.
- `node` is a path in the model version, or starts with `{ "fragment": id }`. Each step is a position in a sequence, a branch label, `seq` for the sequence of a `forEach` or `repeat`, or the handler whose `do` is meant.
- `work` lists the frames with an open work item, in the order in which they opened.
- What a frame inherits (process, member, group, counters) is saved only where it is first set.
- Timers are in the order in which they fire, ties included.
- `action` is one of `time_out`, `take_default`, `finish`.

## Rules

1. A snapshot is taken only when the engine has nothing left to do without a new command or time.
2. Restoring and saving again gives the same document.
3. A course restored and one never interrupted give the same events for the same later commands.
4. An unknown format, kind, action or field is an error that names it. Nothing is skipped or guessed.
5. A change to the format increases `format`, and adds a converter and a stored example to the tests.
