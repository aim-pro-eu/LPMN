# Contract: `lpmn_local`

One module, `src/engine/lpmn_local.py`, over the existing `Gateway` and `Store`.

```text
LocalEngine(path=None, config=None, start=None)
```

| Parameter | Meaning | If left out |
| --- | --- | --- |
| `path` | the file that keeps models and courses. The same file can later be used by a server | in memory, lost at the end |
| `config` | the text of an engine configuration ([API §7](../../../docs/lpmn-api.md#7-engine-configuration)) | one adapter, `local`, with `authors`, `manages` and `observes: [facts, trace]` |
| `start` | the time at the beginning, as ISO 8601 text or `datetime`. Time then moves only by `advance` | the time of this computer |

| Member | Does |
| --- | --- |
| `client(adapter=None)` | a `Client` ([client.md](client.md)) that acts as this adapter. The name may be left out if there is only one; otherwise `ValueError` |
| `now` | the time, a `datetime` in UTC |
| `advance(to=None)` | moves time by a duration (`"2d"`, a `timedelta`), or to a moment (text, `datetime`), or without `to` to the next moment at which something happens by itself. Returns `now` |
| `close()`, `with` | closes the file |

## Rules

- Before every operation, all that is due by `now` takes effect.
- Time never goes back. `advance` to an earlier moment raises `ValueError` and changes nothing. If the file was
  used at a later time than `start`, that later time counts.
- `advance()` when nothing is due changes nothing.
- With a file, `advance` stores the time even if nothing happened, so a program that moves one day in each run
  reaches a deadline of three days. Without `start`, what was ahead stays ahead, and time goes on from there.
- Text without a time zone is in UTC. A `datetime` without one is a `ValueError`, since it could be local time.
- After `close`, every operation raises `ValueError`.
- Without `path`, `close` loses everything.
- A wrong configuration raises `ConfigError`, a file that is in use or damaged `StoreError`, as in the server.
- The errors of the client are the same as over HTTP. `status` of a `RequestError` is the number that the server
  would give. There is no token and no length to declare, so it is never 401 or 411.
- An engine is used by one program, and answers one operation at a time.

## Example

```python
from lpmn_local import LocalEngine

with LocalEngine(start="2027-01-11T09:00:00Z") as engine:
    me = engine.client()
    me.save_model(open("course.yaml").read())
    me.start("c-1", "sqlCourse", {"TRAINER": ["T"], "LEARNER": ["L1"]})
    for work in me.work(course="c-1"):
        work.complete(by=work.completeBy[0])
    engine.advance("2d")
    print(me.course("c-1")["status"])
```
