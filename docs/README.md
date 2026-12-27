# LPMN

LPMN (Learning Process Modeling Notation) models learning processes (courses, workshops, exercises, assessments), in person, online or blended, with Coloured Petri Nets as the basis for execution and simulation.

## Documents

| Document | What it defines | Read it if you |
| --- | --- | --- |
| [lpmn-metamodel.md](lpmn-metamodel.md) | the concepts, the classes of the abstract syntax, the types and the validation rules | want to know what the language means, or build tools |
| [lpmn-notation.md](lpmn-notation.md) | the YAML notation, the shorthands and what they stand for, a modeling guide and a quick reference | write models |
| [lpmn-expressions.md](lpmn-expressions.md) | the expression language: grammar, types, roots and variables, functions and binders, null rules, state paths and effect lines | write conditions, bindings and effects, or build a parser or type checker |
| [lpmn-runtime.md](lpmn-runtime.md) | the runtime model, the execution semantics of every construct, the mapping to Coloured Petri Nets | build engines, simulators or verifiers |
| [lpmn-api.md](lpmn-api.md) | the APIs and interfaces of an engine: work items, commands, events, the gateway, the engine configuration and the deployment rules | build an engine, or want to connect an engine to an LMS, an agent or alm |
| [lpmn-adapters.md](lpmn-adapters.md) | how to write an adapter with the Python client: an AI grader, an LMS and a records system; and the messages, for other languages. Not normative | want to connect a system to an engine |
| [lpmn-engine-library.md](lpmn-engine-library.md) | how to run courses inside a Python program, without a server: the local engine, `CourseApi` for programs with their own storage, and reading models. Not normative | want to run or test courses from Python |
| [lpmn-engine-internals.md](lpmn-engine-internals.md) | the modules inside the Python engine: `Engine`, its records, expressions and types. Not normative | want to change the engine |
| [examples/](examples/) | the six Rennes scenarios (SCN01–SCN06) in the v5 notation | want complete models |

**First read for authors:** notation §2 (an example), §10 (which construct to use), §11 (quick reference); then the expression language §1 (at a glance).