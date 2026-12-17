# LPMN draft 5 in Jjodel

- `lpmn-metamodel.jjscript`: the metamodel of [lpmn-metamodel.md](../../docs/lpmn-metamodel.md) as Jjodel M2 commands. Open an empty metamodel in Jjodel, then paste it into the JjScript console or a script card and run it.
- `lpmn-metamodel.jjel-rules`: the structural rules of §12 as JjEL validation rules. In the metamodel editor, open **Validation rules**, pick the context class, choose **New rule**, and paste in the name, body and message. Add one rule per block.

Both files pass Jjodel's own parsers (`jjcheck.mjs jjscript` and `jjcheck.mjs jjel-rules` of the Jjodie skill).

## Mapping

The metamodel is written to be Jjodel-compatible, so the script transcribes it one to one, with no renames. The mapping is in [metamodel §2.1](../../docs/lpmn-metamodel.md#21-jjodel-mapping):

- `T`, `T?`, `T[]` become multiplicities `[1..1]`, `[0..1]`, `[0..*]`; a class-typed attribute is a containment and `Ref<T>` a plain reference.
- `Bool`, `Int` and `Real` become `boolean`, `int` and `double`. `String`, `Duration`, `Timestamp`, `URI`, `DataType`, `Expression` and `StatePath` become `String`, holding the text as written in the notation.
- `Element.name` is the Jjodel instance name. In an M1 model every element is created with its LPMN name (`create instance of Activity "peerReview" in …`); names are unique in the model, as JjScript requires. Objects that are not elements (`Sequence`, `Branch`, `Effect`, `RoleBinding`, …) get the names Jjodel generates.
- `TRAINER` and `LEARNER` are created as `Role` instances in `Model.roles`, so that references to them have a target.

The YAML notation keeps a few short keys for attributes whose Jjodel names are longer (`type`, `default`, `with`, `parent`); they are listed in [notation §1.2](../../docs/lpmn-notation.md#12-keys-and-names).

## §12 rules not expressed in JjEL

JjEL has no recursion and no expression type checker. The following rules are therefore left to the LPMN validator (`src/tools/check_v5.py`):

- the full `calls` acyclicity check (only direct self-calls are checked here);
- `jumpTo` targets (same process, branch, repeat and forEach scoping);
- `member.*` and `group.*` targets only in per-member and per-group nodes, and the nesting of forEach blocks over people or groups;
- `ADD` only on set-typed targets;
- `PARALLEL` forEach blocks using `ADD` on `process.*`;
- that the paths in `AdaptationSpec.reads` exist and are available where the activity is (§12.7);
- every rule that needs expression types (§12.4 `Set<Human>` bindings, argument value types, §12.8);
- the runtime rules (§12.4, §12.7);
- the §12.5 warning about `SET` on `course.*` (Jjodel rules have no warning severity).
