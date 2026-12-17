# Contract: command line

All commands run from the repository root with `uv run python`.

| Command | Purpose | Exit |
| --- | --- | --- |
| `src/tools/check_v5.py MODEL...` | check models; unchanged use and output, now with rule and line | 0 valid, 1 not, 2 wrong use |
| `src/engine/lpmn_server.py --config ENGINE.yaml --store FILE.db [--port N] [--demo]` | run the engine over HTTP | 0 stopped, 1 cannot start or storage failed |
| `src/engine/lpmn_admin.py save MODEL RULES --config ENGINE.yaml --store FILE.db` | save a model without HTTP, for a first setup | 0 saved or unchanged, 1 refused |
| `src/engine/lpmn_admin.py courses --store FILE.db` | list courses, status and model version | 0 |
| `src/engine/lpmn_admin.py delete-course NAME --store FILE.db --yes` | delete an ended course permanently | 0 deleted, 1 refused |
| `src/engine/simulate.py [SCENARIO] [--restore-every-command]` | simulated courses | 0 all complete, 1 not |

- `lpmn_admin.py` refuses to work on a store that a running engine has open.
- `save` records no adapter as the one who saved.
- `delete-course` without `--yes` only says what it would delete.
- The server no longer takes a model and deployment file as arguments: they are in the store.
