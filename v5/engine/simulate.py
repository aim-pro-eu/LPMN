#!/usr/bin/env python3
"""Plays the six example scenarios with synthetic people.

    python3 v5/engine/simulate.py                 # every scenario, 50 random courses each
    python3 v5/engine/simulate.py SCN04 --seed 3 --log    # one course, with its log

People hand in random but well-typed work, sometimes late and sometimes not at all, so timeouts,
remediations and retries all occur. After every course the journal is replayed and compared.
"""
import argparse
import collections
import json
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from lpmn_engine import Engine, Refused, load_model                         # noqa: E402
from lpmn_engine import model as M                                          # noqa: E402

EXAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples"
L = lambda n: [f"L{i + 1}" for i in range(n)]


def cast(scenario, rng):
    """The people and their provided attributes. The trainer needs values too (README, finding 7)."""
    if scenario == "SCN01":
        return {"TRAINER": ["T"], "PEER_OWNER": ["P"], "LEARNER": L(rng.randint(2, 12))}, {}
    if scenario == "SCN02":
        n = rng.randint(6, 18)
        data = {p: {"department": rng.choice(["CUSTOMER_SERVICE", "PROPERTY"]), "teamLeader": i < n // 5 + 1}
                for i, p in enumerate(L(n))}
        data["L4"]["dataProtectionLead"] = rng.random() < 0.5
        return {"TRAINER": ["T"], "LEARNER": L(n)}, {"T": {"department": "NONE"}, **data}
    if scenario == "SCN03":
        return {"TRAINER": ["T"], "LEARNER": L(rng.randint(3, 8))}, {"L1": {"careerChanger": True, "aiExperience": "SOME"}}
    if scenario == "SCN04":
        n = rng.choice([8, 12, 16])
        return ({"TRAINER": ["T"], "LEARNER": L(n)},
                {"T": {"discipline": "NONE"}, **{p: {"discipline": f"D{i % 4}"} for i, p in enumerate(L(n))}})
    if scenario == "SCN05":
        n, kinds = rng.choice([6, 9, 12]), ["HOSPITALITY", "CARE", "CONSTRUCTION"]
        return ({"TRAINER": ["T"], "LEARNER": L(n)},
                {"T": {"programme": "NONE"}, **{p: {"programme": kinds[i % 3]} for i, p in enumerate(L(n))}})
    n = rng.randint(4, 12)
    return ({"TRAINER": ["T"], "LEARNER": L(n)},
            {"T": {"isMentor": False}, **{p: {"isMentor": i % 2 == 0} for i, p in enumerate(L(n))}})


def form_groups(eng, scenario, rng):
    learners = [h.id for h in eng.root.people["LEARNER"]]
    if scenario == "SCN02":                                                  # one team leader each
        leaders = [p for p in learners if eng.humans[p].attributes["teamLeader"]]
        teams = [[p] for p in leaders]
        for i, p in enumerate(p for p in learners if p not in leaders):
            teams[i % len(teams)].append(p)
        if rng.random() < 0.15:                                              # a mistake the `ensure` catches
            teams[0] = teams[0][1:] or [learners[-1]]
        return [{"members": t} for t in teams]
    if scenario == "SCN04":                                                  # every discipline in each team
        k = len(learners) // 4
        teams = [learners[i * 4:i * 4 + 4] for i in range(k)]
        out = [{"label": f"team {i}", "members": t, "challenger": f"team {(i + 1) % k}"} for i, t in enumerate(teams)]
        if rng.random() < 0.15:
            out[0].pop("challenger")
        return out
    size = 3 if scenario == "SCN05" else 2
    if scenario == "SCN06" and rng.random() < 0.3:                           # some pairs of the same role
        rng.shuffle(learners)
    teams = [learners[i:i + size] for i in range(0, len(learners), size)]
    if len(teams) > 1 and len(teams[-1]) == 1:
        last = teams.pop()
        teams[-1] = teams[-1] + last
    return [{"members": t} for t in teams]


def invent(eng, t: M.Type, instance, rng, given=()):
    """A random well-typed value; None when the model asks for an artifact that does not exist."""
    if t.is_set:
        one = M.Type(t.base)
        return [v for v in (invent(eng, one, instance, rng) for _ in range(rng.randint(0, 3))) if v is not None]
    simple = {"Bool": lambda: rng.random() < 0.6, "Int": lambda: rng.randint(0, 5),
              "Real": lambda: round(rng.random(), 2), "String": lambda: rng.choice(["ACCEPT", "ADAPT", "REJECT", "NO_AI"])}
    if t.base in simple:
        return simple[t.base]()
    out = {}
    for k, f in eng.model.artifact_types[t.base].items():
        if k in given:
            continue
        if f.type.base in eng.model.artifact_types:
            seen = [a for a in instance.uses if a.type == f.type.base]       # people cite what they are shown
            if f.type.is_set:
                out[k] = [a.id for a in seen[:2]]
            elif seen:
                out[k] = rng.choice(seen).id
            elif not f.type.optional:
                return None
        else:
            out[k] = invent(eng, f.type, instance, rng)
    return out


def play(scenario, model, seed, check_replay=True):
    rng = random.Random(seed)
    eng = Engine(model)
    people, data = cast(scenario, rng)
    root = next(iter(model.processes))
    eng.start(root, people, members=data)
    never, blocked = set(), collections.Counter()
    while eng.status == "RUNNING":
        open_ = [i for i in eng.open_instances("PEOPLE") if i.id not in never]
        for i in eng.open_instances():
            assert i.waiting_for in ("PEOPLE", "PROCESS"), i.waiting_for     # no scenario uses anything else
        if not open_ or (eng.next_timer() and rng.random() < 0.03):
            due = eng.next_timer()
            if due is None:
                return eng, "STUCK", blocked
            eng.advance(due.isoformat())
            continue
        i = rng.choice(open_)
        node, by = eng.instances[i.id].node, rng.choice(list(i.people)).id
        bounded = node.timeout or (eng.instances[i.id].parent and has_deadline(eng.instances[i.id]))
        if bounded and rng.random() < 0.15:                                  # late: only a timeout ends it
            never.add(i.id)
        for o in node.outputs:
            if i.id in never and rng.random() < 0.6:
                continue
            value = (form_groups(eng, scenario, rng) if o.type.base == "Group"
                     else invent(eng, o.type, i, rng, o.given))
            if value is None and not o.type.optional:
                blocked[f"{node.name}.{o.name}: no {o.type} can be made"] += 1
                never.add(i.id)
                continue
            eng.hand_in(i.id, o.name, value, by)
        if i.id not in never:
            eng.done(i.id, by)
    if check_replay:
        again = Engine.replay(model, json.loads(json.dumps(eng.journal)))
        assert [str(e) for e in again.history] == [str(e) for e in eng.history], "the replay differs"
    assert not eng.open_instances() and not eng.open_choices(), "work left open"
    return eng, eng.status, blocked


def has_deadline(frame):
    while frame:
        if isinstance(frame.node, M.ForEach) and frame.node.timeout:
            return True
        frame = frame.parent
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", nargs="?")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--runs", type=int, default=50)
    ap.add_argument("--log", action="store_true")
    args = ap.parse_args()
    bad = 0
    for path in sorted(EXAMPLES.glob("SCN0*-lpmn.yaml")):
        scenario = path.name[:5]
        if args.scenario and args.scenario != scenario:
            continue
        model = load_model(path.read_text())
        seeds = [args.seed] if args.seed is not None else range(args.runs)
        ends, seen, errors, blocked, events = (collections.Counter() for _ in range(5))
        nodes = {a.name for p in model.processes.values() for a in M.activities(p.sequence)}
        for seed in seeds:
            eng, status, missing = play(scenario, model, seed)
            ends[status] += 1
            blocked += missing
            events.update(e.action for e in eng.history)
            seen.update({f.instance.activity for f in eng.instances.values()})
            errors.update(e.details["detail"] for e in eng.history if e.action == "EXPRESSION_ERROR")
            if eng.root.error:
                errors[f"{eng.root.error}"] += 1
            if args.log:
                print(*eng.history, sep="\n")
        bad += sum(n for s, n in ends.items() if s != "COMPLETED")
        print(f"{scenario}: {dict(ends)}  activities reached {len(seen.keys() & nodes)}/{len(nodes)}  "
              f"timed out {events['ACTIVITY_TIMED_OUT']}, remediations {events['REMEDIATION_STARTED']}, "
              f"jumps {events['JUMP']}, exhausted {events['HANDLER_EXHAUSTED']}")
        for what, table in (("never reached", nodes - seen.keys()), ("errors", errors), ("impossible", blocked)):
            if table:
                print(f"    {what}: {dict(table) if isinstance(table, dict) else sorted(table)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
