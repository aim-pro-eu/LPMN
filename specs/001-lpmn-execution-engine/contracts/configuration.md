# Contract: configuration

**Approved by the user on 2026-12-17.**

## Engine configuration

One YAML file, read at start. Only the operator can change it. There is no API for it.

```yaml
adapters:
  course-designer: { authors: true }                        # may save models
  trainer-console: { manages: true, observes: [facts] }     # may start courses and enrol people
  campus-lms:      { grace: 2min }
  tutor-service:   {}
```

| Key | Default | Meaning |
| --- | --- | --- |
| `authors` | `false` | may save, list and fetch models |
| `manages` | `false` | may start courses and enrol people; may list and fetch models |
| `observes` | none | `facts`, `trace` |
| `grace` | none | API §7 |

Tokens stay in their own file, one per adapter, readable only by the owner. They are never in this file or in the database.

## Deployment rules

Saved with each model version.

```yaml
course: introSql                                # the root process
routes:                                         # the first match wins
  - { activity: practice, to: tutor-service, holdEarly: 7d }
  - { to: trainer-console }
completion:
  default: TRAINER
agents: { grader: 5 }                           # at most 5 activities at once; default: no limit
```

Checked when saved:

- `course` is a process of the model;
- every `to` is a configured adapter, and every `activity`, `kind` and `service` exists;
- all work has a route, including what a fragment could add;
- `completion` fits the activities and their roles;
- `agents` names profiles of the model, with limits of at least 1.

`adapters` is an unknown key here and is refused, so a model cannot grant permissions.

## At start

The engine refuses to start, and says why, if the configuration is invalid or a running course routes work to an adapter that is missing. A stored model with such a route does not stop the start: a new course from it is refused with `INVALID_RULES`.
