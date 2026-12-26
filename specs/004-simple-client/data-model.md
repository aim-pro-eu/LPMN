# Data model: A simple programming interface

Nothing new is stored. These are the objects that a program handles; their members are in
[contracts/client.md](contracts/client.md) and [contracts/local-engine.md](contracts/local-engine.md).

```text
LocalEngine ──client()──► Client ──uses──► connection: HTTP, or a gateway in the program
                            │
      connect() ────────────┤
                            ├── work(), by_ref(), by_id() ──► Work ──► Receipt, or an error
                            └── follow() ──► Event ──► Work
```

| Entity | Is | Kept |
| --- | --- | --- |
| **Client** | an adapter's connection. Acts as one adapter | only the answers to served work that were held or got no answer. They may be lost: the work is then done again |
| **Connection** | `submit(command)` and `query(path, parameters)`; the path is a tuple of names | the address and token, or the gateway and adapter |
| **Work** | a work item with its commands, or only its name | the item as it was when read |
| **Ref** | a text that is the adapter's own name of a person or of work | – |
| **Receipt** | the answer to an accepted or held command | – |
| **Event** | an event of the feed | – |
| **Local engine** | a gateway, its store and its time | in memory, or in the file |
| **Default rules** | the text of deployment rules made by the gateway | with the model version, like other rules |

## Where a command can end

```text
command ──► ACCEPTED ──► Receipt
        ├─► HELD ─────► Receipt, held ──► later: event command.settled with the final receipt
        ├─► REFUSED ──► Refused
        ├─► 4xx ──────► RequestError
        └─► no answer, or 502–504 ──► the same command again … ──► Unavailable
```

## Work that is served

```text
open ──► function(work) ──► outputs ──► complete ──► accepted or ended: done
             ▲    │                         ├──────► held, or no answer: the same command again next time
             │    │                         └──────► wrong outputs ─┐
             │    └── exception ────────────────────────────────────┤
             └────────────── tries left ◄───────────────────────────┤
                                                                    └─ none left, or CannotDo ──► fail
```

## Rules

- `Work`, `Receipt` and `Event` keep the names and values of the API. Keys that an old stored item lacks have
  the empty value of [the amendment](contracts/api-amendment.md#c-one-shape-of-work-items-3).
- An id is made once for each command, before the first attempt.
- What a failure says about an unexpected exception is the name of its class.
- Default rules are recognised by their content, not by a mark in the store (research R9).
