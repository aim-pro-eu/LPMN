#!/usr/bin/env python3
"""Plays the six example scenarios, and an adaptive one, with synthetic people.

    python3 src/engine/simulate.py                 # every scenario, 50 random courses each
    python3 src/engine/simulate.py SCN04 --seed 3 --log    # one course, with its log
    python3 src/engine/simulate.py --restore-every-command # each course beside one restored after every command

People hand in random but well-typed work, sometimes late and sometimes not at all, so timeouts,
remediations and retries all occur. In the scenario ADAPTIVE (tests/fixtures/adaptive.yaml) a simulated generator
returns valid, invalid, unsound and no fragments, and a simulated grader sometimes cannot grade. Every course is played through the gateway
(lpmn_gateway.py). Afterwards a second course is given the same commands at the same times, and must
give the same events and receipts; the gateway is opened again on its store and compared.
"""
import argparse
import collections
import json
import pathlib
import random
import sys
from datetime import timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from lpmn_engine import CourseApi, load_model                         # noqa: E402
from lpmn_engine import model as M                                          # noqa: E402
from lpmn_engine.api import _artifact                                       # noqa: E402
from lpmn_engine.state import timestamp                                     # noqa: E402
import lpmn_gateway                                                         # noqa: E402
from lpmn_config import EngineConfig                                        # noqa: E402
from lpmn_gateway import Gateway                                            # noqa: E402
from lpmn_store import Store                                                # noqa: E402

EXAMPLES = pathlib.Path(__file__).resolve().parents[2] / "docs/examples"
SCENARIOS = {**{p.name[:5]: p for p in sorted(EXAMPLES.glob("SCN0*-lpmn.yaml"))},
             "ADAPTIVE": pathlib.Path(__file__).resolve().parent / "tests/fixtures/adaptive.yaml"}
START = "2027-01-11T09:00:00Z"
L = lambda n: [f"L{i + 1}" for i in range(n)]


class RecordedApi(CourseApi):
    """Keeps what each course was given and what it answered, also across a restart, to give it all to another."""
    restore_every_command = False
    calls = collections.defaultdict(list)                                    # course → name, arguments, receipt

    def __init__(self, *args, **config):
        super().__init__(*args, **config)
        self.config = config
        self.twin = CourseApi(*args, **config) if self.restore_every_command else None

    @classmethod
    def restore(cls, model, course, saved, **config):
        """After a restart of the gateway, the other copy goes on from the same state."""
        api = super().restore(model, course, saved, **config)
        if api.twin:
            api.twin = CourseApi.restore(model, course, saved, **config)
        return api

    def submit(self, command, at): return self.keep("submit", command, at)

    def tick(self, at): return self.keep("tick", at)

    def keep(self, name, *arguments):
        before = self.seq
        receipt = getattr(CourseApi, name)(self, *arguments)
        self.calls[self.course_id].append((name, arguments, receipt))
        if self.twin:                                                        # it was saved and restored after the last call
            assert getattr(self.twin, name)(*arguments) == receipt, "restored, it gives another answer"
            assert self.twin.events(after=before) == self.events(after=before), "restored, it gives other events"
            saved = json.loads(json.dumps(self.twin.save(), allow_nan=False))
            assert saved == json.loads(json.dumps(self.save())), "restored, it has another state"
            self.twin = CourseApi.restore(self.model, self.course_id, saved, **self.config)
            assert self.twin.save() == saved, "saving again gives another document"
            assert (self.twin.work(), self.twin.course()) == (self.work(), self.course()), "restored, it shows something else"
            seen["restored courses"] += 1
            seen["largest snapshot (bytes)"] = max(seen["largest snapshot (bytes)"], len(json.dumps(saved, separators=(",", ":"))))
        return receipt


lpmn_gateway.CourseApi = RecordedApi
seen = collections.Counter()


def cast(scenario, rng):
    """The people and their provided attributes. The trainer needs values too (README, finding 7)."""
    if scenario == "ADAPTIVE":
        return {"TRAINER": ["T"], "LEARNER": L(rng.randint(1, 6))}, {}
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


def form_groups(eng, scenario, rng, attempt):
    wrong = attempt < 3 and rng.random() < 0.15                              # a mistake the `ensure` catches
    learners = [h.id for h in eng.root.people["LEARNER"]]
    if scenario == "SCN02":                                                  # one team leader each
        leaders = [p for p in learners if eng.humans[p].attributes["teamLeader"]]
        teams = [[p] for p in leaders]
        for i, p in enumerate(p for p in learners if p not in leaders):
            teams[i % len(teams)].append(p)
        if wrong:
            teams[0] = teams[0][1:] or [learners[-1]]
        return [{"members": t} for t in teams]
    if scenario == "SCN04":                                                  # every discipline in each team
        k = len(learners) // 4
        teams = [learners[i * 4:i * 4 + 4] for i in range(k)]
        out = [{"label": f"team {i}", "members": t, "challenger": f"team {(i + 1) % k}"} for i, t in enumerate(teams)]
        if wrong:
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


def generate(rng):
    """What the simulated generator returns: mostly a process that may run, but also one too long, one that would
    get stuck (the process it calls needs the same room), and nonsense."""
    kind = rng.choice(["valid"] * 5 + ["too long", "unsound", "nonsense"])
    seen[f"{kind} fragments"] += 1
    if kind == "nonsense":
        return {"process": "made", "sequence": [{"dance": True}]}
    work = {"type": "EXERCISE", "performers": ["LEARNER"], "resources": ["lab"]}
    solve = {"activity": "guided_", "calls": "guidedPractice", **work} if kind == "unsound" else {
        "activity": "solve", **work, "duration": "3h" if kind == "too long" else "30min",
        "outputs": [{"name": "mine", "type": "Solution"}], "effects": ["process.result = $output.mine"]}
    check = {"activity": "check", "type": "ASSESSMENT", "performers": {"LEARNER": "member"},
             "outputs": [{"name": "attained", "type": "Real"}], "effects": ["member.mastery[@prompting] = $output.attained"]}
    return {"process": "made", "outputs": [{"name": "result", "type": "Solution | null"}], "sequence": [
        solve, {"forEach": "people(LEARNER)", "sequence": [check]}]}


def answer_as_agent(item, rng):
    """The command of a simulated generator or grader: type and the rest."""
    who = {"agent": f"model-{rng.randint(1, 3)}"} if rng.random() < 0.7 else {}
    if item["kind"] == "AGENT":
        who["actor"] = {"id": item["agents"][0]}
    if rng.random() < 0.15:
        return "work.fail", {**who, "data": {"code": "OUT_OF_SERVICE"}}
    return "work.complete", {**who, "data": {"outputs": {"level": round(rng.random(), 2)} if item["kind"] == "AGENT" else {"process": generate(rng)}}}


CONFIG = EngineConfig("""
adapters:
  lms:     { grace: 2min }
  console: { manages: true }
  records: { observes: [facts, trace] }
""")


def rules(model, rng):
    """A random half of the activities is done in an LMS, the rest at the trainer's console."""
    names = sorted({a.name for p in model.processes.values() for a in M.activities(p.sequence) if not a.calls})
    routes = [{"activity": n, "to": "lms", "holdEarly": "1h"} for n in names if rng.random() < 0.5]
    return json.dumps({"course": next(iter(model.processes)), "routes": routes + [{"to": "console"}]})


def play(scenario, text, seed):
    """Play one course through the gateway. The console works with ids. The LMS works with its own
    references, links work late or not before it is done, delivers some commands late and many twice.
    Returns the status, the log of the engine, the activities reached and impossible work."""
    rng, name = random.Random(seed), f"{scenario}-{seed}"
    model = load_model(text)
    store = Store()
    store.save_model(model.name, text, rules(model, rng), START, None, [])
    g = Gateway(CONFIG, store)
    people, data = cast(scenario, rng)
    number, clock = iter(range(1, 10**9)), [timestamp(START)]

    def send(adapter, type_, **rest):
        command = {"id": f"cmd-{next(number)}", "type": type_, **rest}
        receipt = g.submit(adapter, command, clock[0].isoformat())
        if rng.random() < 0.3:                                               # delivered twice
            assert g.submit(adapter, command, clock[0].isoformat()) == receipt
        return command["id"], receipt

    def expect(sent, *statuses):
        assert sent[1]["status"] in statuses, sent
        return sent

    def ref(item): return f"{item['activity']}/{item['member'] or item['group'] or item['id']}"   # reused by retries

    expect(send("console", "course.start", course=name, data={"model": {"name": model.name}, "people": people, "members": data}), "ACCEPTED")
    for p in {p for ps in people.values() for p in ps}:
        expect(send("lms", "person.link", data={"person": p, "ref": "user-" + p}), "ACCEPTED")
    api = g._live[name].api
    eng = api.engine
    never, blocked, sent, used = set(), collections.Counter(), {}, {}
    while eng.status == "RUNNING":
        clock[0] += timedelta(seconds=rng.choice([0, 0, 1]))
        g.tick(clock[0].isoformat())
        open_ = [(a, i) for a in ("lms", "console") for i in g.work(a)["items"]]
        assert all(i["kind"] in ("PERFORM", "AGENT", "GENERATE") for _, i in open_)      # no scenario uses anything else
        open_ = [(a, i) for a, i in open_ if i["id"] not in never]
        due = api.next_wakeup and timestamp(api.next_wakeup)
        if not open_ or (due and rng.random() < 0.03):
            if g.next_wakeup is None:
                return "STUCK", eng.history, set(), blocked
            clock[0] = max(clock[0], timestamp(g.next_wakeup))
            g.tick(clock[0].isoformat())
            continue
        adapter, item = rng.choice(open_)
        if item["kind"] != "PERFORM":
            type_, rest = answer_as_agent(item, rng)
            _, receipt = send(adapter, type_, course=name, work={"id": item["id"]}, **rest)
            assert receipt["status"] == "ACCEPTED" or receipt["code"] == "INVALID_FRAGMENT", receipt
            continue
        instance, outputs, late = eng.instance(item["id"]), {}, False
        if item["dueAt"] and rng.random() < 0.15:                            # only a timeout ends it
            never.add(item["id"])
        for o in eng.instances[item["id"]].node.outputs:
            if item["id"] in never and rng.random() < 0.6:
                continue
            value = (form_groups(eng, scenario, rng, item["attempt"]) if o.type.base == "Group"
                     else invent(eng, o.type, instance, rng, o.given))
            if value is None and not o.type.optional:
                blocked[f"{item['activity']}.{o.name}: no {o.type} can be made"] += 1
                never.add(item["id"])
                continue
            outputs[o.name] = value
        by = rng.choice(item["completeBy"])
        others = [p for ps in item["performers"].values() for p in ps if p not in item["completeBy"]]
        if others:                                                           # not the learner's own score
            _, refused = send(adapter, "work.complete", course=name, work={"id": item["id"]},
                              actor={"id": rng.choice(others)}, data={"outputs": outputs})
            assert refused.get("code") == "NOT_ALLOWED" or refused["status"] == "HELD", refused
        type_ = "work.contribute" if item["id"] in never else "work.complete"
        if type_ == "work.contribute" and not outputs:
            continue
        if adapter == "console":
            _, receipt = expect(send(adapter, type_, course=name, work={"id": item["id"]}, actor={"id": by},
                                     data={"outputs": outputs}), "ACCEPTED", "HELD")
            if receipt["status"] == "HELD":                                  # the course waits for a late system
                never.add(item["id"])
            continue
        my, first = ref(item), rng.random() < 0.5
        owner = used.get(my)
        if owner and owner != item["id"] and any(i["id"] == owner for i in g.work("lms")["items"]):
            my = f"{my}/{item['id']}"                                        # two rounds of one activity are open
        link = dict(course=name, work={"id": item["id"]}, data={"ref": my})
        if first:
            expect(send("lms", "work.link", **link), "ACCEPTED")
        if due and due == timestamp(item["dueAt"] or START) and rng.random() < 0.05:   # on time, but arrives late
            occurred, clock[0] = max(clock[0], due - timedelta(seconds=1)), max(clock[0], due + timedelta(seconds=90))
        else:
            occurred = clock[0]
        id, receipt = send("lms", type_, work={"ref": my}, actor={"ref": "user-" + by}, occurredAt=occurred.isoformat(),
                           data={"outputs": outputs})
        late = occurred < clock[0]
        if not first:
            assert receipt["status"] == "HELD", receipt                      # known only once it is linked
            expect(send("lms", "work.link", **link), "ACCEPTED")
            receipt = store.command("lms", id)["receipt"]
        if receipt["status"] == "HELD":
            never.add(item["id"])
            seen["held while a course waited"] += 1
        used[my] = item["id"]
        if receipt["status"] == "HELD":
            continue
        assert receipt["status"] == "ACCEPTED" or late and receipt["code"] == "STALE", (late, receipt)
        seen["reached through a link"] += 1
        seen["counted thanks to grace"] += late and receipt["status"] == "ACCEPTED"
        if rng.random() < 0.01 and eng.status == "RUNNING":                  # the gateway restarts
            g = Gateway(CONFIG, store)
            api = g._live[name].api
            eng = api.engine
            seen["restarts"] += 1
    check_gateway(g, store)
    again = check(model, name, store.log(name), api.config)
    store.close()
    return eng.status, again.history, {f.instance.activity for f in again.instances.values()}, blocked


def check_gateway(g, store):
    g.tick("2099-01-01T00:00:00Z")
    again = Gateway(CONFIG, store)
    for a in g.config.adapters:
        feed = g.events(a, 0)
        assert again.events(a, 0) == feed, "another feed after a restart"
        assert [e["seq"] for e in feed] == list(range(1, len(feed) + 1)), "a gap in an adapter's feed"
        opened = [e["data"]["work"]["id"] for e in feed if e["type"] == "work.opened"]
        assert sorted(opened) == sorted(e["data"]["work"] for e in feed if e["type"] == "work.closed"), a
        settled = [e["data"]["receipt"]["command"] for e in feed if e["type"] == "command.settled"]
        assert len(settled) == len(set(settled)), "settled twice"
    assert not store.expiring() and not any(store.queued(c["name"]) for c in store.courses()), "held for ever"


def check(model, name, feed, config):
    """What must hold after any course. `feed` is its log as stored. Returns the engine of a second course that was
    given the same commands at the same times."""
    for e in feed:
        e["data"].pop("model", None) if e["type"] == "course.started" else None    # added by the gateway
    opened = [e["data"]["work"]["id"] for e in feed if e["type"] == "work.opened"]
    closed = [e["data"]["work"] for e in feed if e["type"] == "work.closed"]
    assert len(opened) == len(set(opened)) and sorted(opened) == sorted(closed), "work not closed exactly once"
    assert feed[-1]["type"] == "course.ended", "the course goes on after its end"
    calls = RecordedApi.calls.pop(name)
    again = CourseApi(model, name, **config)
    for what, arguments, receipt in calls:                                   # FR-012
        assert getattr(again, what)(*json.loads(json.dumps(arguments))) == receipt, "another answer to the same command"
    assert [{k: v for k, v in e.items() if k != "seq"} for e in again.events()] == feed, "other events after the same commands"
    assert not again.work()["items"], "work left open"
    left = [(p["activity"], p["status"]) for p in again.course()["progress"] if p["status"] not in ("COMPLETED", "SKIPPED")]
    assert not left, f"the course has ended, but its progress says otherwise (api §2): {left}"
    made = again.course()["artifacts"]
    assert made == [_artifact(x) for x in again.engine.artifacts.values()], "the artifacts reported are not those recorded (api §2)"
    for what, arguments, _ in calls:                                         # everything is delivered again
        if what == "submit":
            again.submit(*arguments)
    assert again.seq == len(feed), "a repeated command had an effect"
    return again.engine


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", nargs="?")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--runs", type=int, default=50)
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--restore-every-command", action="store_true")
    args = ap.parse_args()
    RecordedApi.restore_every_command = args.restore_every_command
    bad = 0
    for scenario, path in SCENARIOS.items():
        if args.scenario and args.scenario != scenario:
            continue
        text = path.read_text()
        model = load_model(text)
        seeds = [args.seed] if args.seed is not None else range(args.runs)
        ends, reached, errors, blocked, events = (collections.Counter() for _ in range(5))
        nodes = {a.name for p in model.processes.values() for a in M.activities(p.sequence)}
        for seed in seeds:
            status, history, activities, missing = play(scenario, text, seed)
            ends[status] += 1
            blocked += missing
            events.update(e.action for e in history)
            reached.update(activities)
            errors.update(e.details["detail"] for e in history if e.action == "EXPRESSION_ERROR")
            if args.log:
                print(*history, sep="\n")
        bad += sum(n for s, n in ends.items() if s != "COMPLETED")
        print(f"{scenario}: {dict(ends)}  activities reached {len(reached.keys() & nodes)}/{len(nodes)}  "
              f"timed out {events['ACTIVITY_TIMED_OUT']}, remediations {events['REMEDIATION_STARTED']}, "
              f"jumps {events['JUMP']}, exhausted {events['HANDLER_EXHAUSTED']}")
        for what, table in (("never reached", nodes - reached.keys()), ("errors", errors), ("impossible", blocked)):
            if table:
                print(f"    {what}: {dict(table) if isinstance(table, dict) else sorted(table)}")
    print("gateway:", ", ".join(f"{n} {what}" for what, n in seen.items()))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
