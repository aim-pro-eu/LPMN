# Contract: how the console page gets its access in demo mode

This is part of the console that the engine serves, beside the pages. It is not an operation of the
LPMN Engine API: adapters still authenticate with their bearer token (api §9), and the console still
works as the adapter named by `--console`.

## `GET /console/access`

Only when the server runs with `--demo`.

```json
{ "adapter": "trainer-console", "token": "…", "demo": true }
```

| Condition | Answer |
| --- | --- |
| `--demo`, and `Host` is `127.0.0.1:<port>` or `localhost:<port>` | 200 with the body above |
| `--demo`, any other `Host` | 403 `{ "error": "..." }`: blocks DNS rebinding |
| no `--demo` | 404, as for any unknown path |

No `Access-Control-*` headers are sent, so a page of another site cannot read the answer. The headers
of every other answer apply (`Cache-Control: no-store`, the CSP).

## The page

1. A `#token=…&adapter=…` in the address wins, as today, and is removed from the address. The
   server now adds `adapter=` (the `--console` name) to the link it prints, because the default rules
   route work to that adapter (research R5).
2. Otherwise, the page asks `/console/access`. On 200 it keeps the token and the adapter name for
   the tab (`sessionStorage`), as today.
3. Otherwise, it shows how to start the server with `--demo`, or to use the printed link.

The server prints the bare address when `--demo` is set, and the `#token=…&adapter=…` link
otherwise.

## The demo notice (FR-017)

Every view shows, in the header: "Demo: no access control. Use only synthetic people and data." It is
not dismissable.

## Tests (`src/engine/tests/test_server.py`)

- With `--demo` and a local `Host`: 200, and the token works for `GET /courses`.
- With `--demo` and `Host: example.com`: 403.
- Without `--demo`: 404.
- The answer has no `Access-Control-Allow-Origin`.
- Without `--demo`, the printed link has `token=` and `adapter=` (task T006).
