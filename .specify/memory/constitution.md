# LPMN Constitution

LPMN (Learning Process Modeling Notation) is a domain-specific language for orchestrating learning
activities, together with its execution engine and a set of AI Literacy training examples.

## Core Principles

### I. The Specification Is the Authority (NON-NEGOTIABLE)

Five documents form the specification. The first four define the language, the last one how its
engine is connected to other systems. Each is normative for its own area:

| Document | Normative for |
| --- | --- |
| `docs/lpmn-metamodel.md` | the concepts, the types and the structure of a valid model |
| `docs/lpmn-notation.md` | how models are written in YAML, and what each shorthand stands for |
| `docs/lpmn-expressions.md` | expressions and effect lines |
| `docs/lpmn-runtime.md` | how models execute |
| `docs/lpmn-api.md` | the APIs and interfaces for implementing the engine and integrating it with other systems |

- Every implementation (engine, gateway, adapters, validators, tools, generators) MUST adhere to
  these documents.
- Code MUST NOT add, drop or reinterpret a feature of the language or of the API. A new feature
  enters the specification first.
- When code and specification disagree, the code is wrong until the specification is amended.
- When the specification is silent or contradicts itself, the choice made in code MUST be recorded
  as an open question in the component's README, and raised for a decision in the specification.
- A part of the specification that a component does not implement MUST be listed in its README.

**Rationale**: the language has several implementations. They agree only if they all follow one
source, and a gap settled silently in code becomes an undocumented dialect.

### II. Specification Changes Propagate

- When a specification document changes, all code that implements the changed part MUST be adapted
  in the same change set: engine, gateway, adapters, validators, tools and their tests.
- The same change set MUST update the affected examples and Jjodel artefacts, and any other
  specification document that describes the changed concept.
- A change with no effect on the implementation, such as a wording fix, MUST say so in its
  description.
- If the adaptation cannot be completed in one change set, the remaining work MUST be listed in the
  README of each component left behind.

**Rationale**: a specification ahead of its code misleads model authors, and code ahead of its
specification breaks Principle I.

### III. Examples Are References and Tests

- The models in `docs/examples/` are the reference examples of the language and the shared test
  data of every implementation.
- Every example MUST be valid against the current specification and MUST run to completion in the
  engine's simulator.
- Examples illustrate the specification and do not extend it. When they conflict, the
  specification prevails and the example MUST be corrected.
- An example MUST NOT be changed only to make a failing implementation pass.
- Every change in language behaviour MUST have an automated test. Rules that the examples do not
  exercise MUST be tested with small, dedicated models.

**Rationale**: complete, realistic models reveal problems that isolated tests miss, while focused
tests show which rule was broken.

### IV. Jjodel Artefacts Are Generated

- `jjodel/` holds the metamodel and the examples in the form imported into Jjodel, the DSL
  workbench. They are derived from `docs/` and are never a source of language decisions.
- They MUST be generated with the Jjodie skill, and MUST NOT be edited by hand. To change one,
  change its source in `docs/` and regenerate it.
- The metamodel script MUST follow the mapping in `docs/lpmn-metamodel.md` §2.1, with no renames.
- Generated files MUST pass the Jjodie skill's checks before they are committed.
- Validation rules that JjEL cannot express MUST be listed in `jjodel/metamodel/README.md`.

**Rationale**: hand edits are lost at the next generation and let the workbench drift from the
specification.

### V. Code Quality and Readability

- Code MUST be written to be read: one clear responsibility per module and function, descriptive
  names, and no dead or commented-out code.
- Names in code MUST use the specification's terms for LPMN concepts. One concept has one name.
- Code that implements a non-obvious rule MUST cite the document and section it implements, for
  example `runtime §3.6`.
- Comments MUST explain why, not restate what the code does.
- The simplest design that satisfies the specification MUST be preferred. An added abstraction or
  dependency MUST be justified by a present need.
- Errors MUST be explicit and name the model element and the rule involved. They MUST NOT be
  silently swallowed.

**Rationale**: a reader should be able to go from a rule in the specification to its code, and
back, without a guide.

## Technical Constraints

- **Language and dependencies.** Code is written in Python, except for browser interfaces such as the
  trainer console. `pyproject.toml` is authoritative for the supported Python version and the
  dependencies, which are managed with `uv`.
- **Archived documents.** `docs/old/` is an archive of earlier drafts and plans. It is not
  normative and MUST NOT be used to justify behaviour.
- **Privacy.** Real data MUST NOT be committed. Examples, tests and simulations use synthetic
  people and synthetic data.

## Development Workflow and Quality Gates

Work that affects the specification proceeds in this order: specification, examples, implementation
and tests, Jjodel artefacts.

Before a change is merged, these commands MUST succeed from the repository root:

```bash
uv run python src/tools/check_v5.py docs/examples/*.yaml      # the examples are valid
uv run python -m unittest discover -s src/engine/tests       # the tests pass
uv run python src/engine/simulate.py                         # every scenario completes
```

If a command is renamed or replaced, this section MUST be updated in the same change set.

Every review MUST also confirm that:

- the behaviour matches the specification sections concerned (Principle I);
- a specification change has reached the code, examples and Jjodel artefacts (Principle II);
- changed Jjodel files were regenerated, not edited (Principle IV);
- the code meets Principle V.

## Governance

- **Authority.** This constitution prevails over other development practices in the repository. On
  the meaning of the language and the API, the specification documents prevail.
- **Amendments.** An amendment is a change to this file that states its reason and its effect on
  existing work. It MUST be approved by the project maintainer. If existing code
  no longer complies, the amendment MUST include a plan to adapt it.
- **Versioning.** The constitution uses semantic versioning: MAJOR for removing or redefining a
  principle incompatibly, MINOR for a new principle or section or materially expanded guidance,
  PATCH for clarifications. It is versioned independently of the language drafts.
- **Compliance.** Every implementation plan and every review MUST check compliance with the
  principles. A deviation MUST be justified in writing in the plan or the change description,
  with the simpler compliant alternative and why it was rejected. Principle I admits no deviation.

**Version**: 1.0.0 | **Ratified**: 2026-12-17 | **Last Amended**: 2026-12-17
