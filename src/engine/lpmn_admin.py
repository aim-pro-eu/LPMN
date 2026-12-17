#!/usr/bin/env python3
"""What the operator does with a store while the engine is stopped.

    lpmn_admin.py save MODEL RULES --config ENGINE.yaml --store FILE.db      save a model, without HTTP
    lpmn_admin.py courses --store FILE.db                                    list the courses
    lpmn_admin.py delete-course NAME --store FILE.db --yes                   delete an ended course for ever
"""
from __future__ import annotations

import argparse
import contextlib
import pathlib
import sys
from datetime import datetime, timezone

from lpmn_config import ConfigError, DeploymentRules, EngineConfig
from lpmn_engine import check_model
from lpmn_engine.api import encode
from lpmn_store import Store, StoreError


def save(args) -> int:
    texts = [pathlib.Path(p).read_bytes().decode() for p in (args.model, args.rules, args.config)]     # line ends kept
    config = EngineConfig(texts[2])
    model, issues = check_model(texts[0])
    for i in issues:
        print(f"{i.severity.lower()}: {f'line {i.line}: ' if i.line else ''}{i} [{i.rule}]")
    if any(i.severity == "ERROR" for i in issues):
        return 1
    DeploymentRules(model, texts[1], config)
    store = Store(args.store)
    try:
        version, new = store.save_model(model.name, texts[0], texts[1], encode(datetime.now(timezone.utc)), None,
                                        [i.as_json() for i in issues])
    finally:
        store.close()
    print(f"saved {model.name} version {version}" if new else f"unchanged: {model.name} version {version}")
    return 0


def courses(args) -> int:
    with existing(args.store) as store:
        for c in store.courses():
            print(f"{c['name']}  {c['status']}  {c['model']} version {c['version']}")
    return 0


def delete_course(args) -> int:
    with existing(args.store) as store:
        c = store.course(args.name)
        if c and c["status"] != "RUNNING" and not args.yes:
            print(f"this would delete {args.name} ({c['status']}) with all its work, results, events and commands, for ever. Add --yes to do it")
            return 1
        store.delete_course(args.name, datetime.now(timezone.utc))
    print(f"deleted {args.name}. Copies in backups and in other systems are not affected")
    return 0


def existing(path: str):
    """A store that is there: a wrong path must not make a new one."""
    if not pathlib.Path(path).exists():
        raise StoreError(f"there is no store {path}")
    return contextlib.closing(Store(path))


def main(arguments=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = ap.add_subparsers(dest="command", required=True)
    s = commands.add_parser("save", help="save a model and its deployment rules")
    s.add_argument("model")
    s.add_argument("rules")
    s.add_argument("--config", required=True)
    s.add_argument("--store", required=True)
    s.set_defaults(do=save)
    c = commands.add_parser("courses", help="list the courses")
    c.add_argument("--store", required=True)
    c.set_defaults(do=courses)
    d = commands.add_parser("delete-course", help="delete an ended course with all its data")
    d.add_argument("name")
    d.add_argument("--store", required=True)
    d.add_argument("--yes", action="store_true", help="without it, only say what would be deleted")
    d.set_defaults(do=delete_course)
    args = ap.parse_args(arguments)
    try:
        return args.do(args)
    except ConfigError as e:
        print("\n".join(f"error: {e.args[0].split(':')[0]}: {p}" for p in e.problems), file=sys.stderr)
    except (OSError, UnicodeDecodeError, StoreError) as e:
        print(f"error: {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
