#!/usr/bin/env python3
"""Checks LPMN draft-5 models against every rule of docs/lpmn-metamodel.md §12.

Usage: python3 check_v5.py FILE.yaml [FILE.yaml ...]

The rules are in src/engine/lpmn_engine/validate.py. This command prints the problems with their rule
and line, and tells users of draft 4 what replaces an old key.
Exit status 1 if any file has an error. Warnings do not fail.
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "engine"))
from lpmn_engine import check_model                                         # noqa: E402

# draft-4 key → draft-5 replacement
V4_KEYS = {
    "documentation": "description",
    "stateSchema": "state: { member, group, course }",
    "learner": "member",
    "learnerAttributes": "state.member",
    "groupAttributes": "state.group",
    "contextAttributes": "state.course",
    "interface": "the keys directly under the process (people -> roles)",
    "tools": "services (of the model; agent profiles have none)",
    "input": "with",
    "prerequisites": "requires",
    "onPrerequisiteFailed": "onUnmet",
    "contributes": "goals",
    "estimatedDuration": "duration",
    "exitCondition": "until",
    "taskTypes": "types",
    "requiredTaskTypes": "requiredTypes",
    "lastTaskType": "lastType",
    "decision": "if / then / else",
    "exclusive": "choice",
    "timer": "wait",
    "deadline": "completion.timeout",
    "condition": "if",
    "set": "given",
    "id": "name (an element's name is its identifier; free text goes in `title`)",
}


def hint(message: str) -> str:
    m = re.match(r"unknown key `(\w+)`", message)
    return f" (draft 4: use {V4_KEYS[m[1]]})" if m and m[1] in V4_KEYS else ""


def describe(issue) -> str:
    where = f"line {issue.line}: " if issue.line else ""
    return f"{where}{issue}{hint(issue.message)} [{issue.rule}]"


def main(paths) -> int:
    bad = False
    for path in paths:
        try:
            _, issues = check_model(pathlib.Path(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as e:
            print(f"FAIL  {path}  ({e})")
            bad = True
            continue
        errors = [i for i in issues if i.severity == "ERROR"]
        warnings = [i for i in issues if i.severity == "WARNING"]
        print(f"{'FAIL' if errors else 'OK'}  {path}  ({len(errors)} errors, {len(warnings)} warnings)")
        for i in errors:
            print("   error:", describe(i))
        for i in warnings:
            print("   warn: ", describe(i))
        bad |= bool(errors)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) if len(sys.argv) > 1 else (print(__doc__) or 2))
