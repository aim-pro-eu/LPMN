"""Interruptions at random points lose nothing and repeat nothing (SC-004). Slow: LPMN_SLOW_TESTS=1."""
import contextlib
import http.client
import json
import os
import pathlib
import random
import re
import signal
import subprocess
import sys
import time
import unittest

from support import EXAMPLES, ROOT, check_store, slow, store_path
import simulate
from lpmn_engine import load_model
from lpmn_gateway import Gateway
from lpmn_store import Store


class Interrupted(BaseException):
    """The program is gone: nobody handles this."""


class Failing:
    """Stands between the store and its database, and fails at a chosen point of a step."""

    def __init__(self, db):
        self.db, self.where, self.statements = db, None, 0

    def __getattr__(self, name): return getattr(self.db, name)

    def execute(self, query, *values):
        if self.where is None or query == "ROLLBACK":
            return self.db.execute(query, *values)
        if query == "COMMIT":
            if self.where == "before the commit":
                raise Interrupted
            result = self.db.execute(query)
            if self.where == "after the commit":                             # stored, but nobody heard of it
                raise Interrupted
            return result
        if self.where == "during the changes" and self.db.in_transaction:
            self.statements -= 1
            if self.statements <= 0:
                raise Interrupted
        return self.db.execute(query, *values)


class Recorded(Gateway):
    """Writes down every call of a simulated course."""
    calls: list = []

    def submit(self, adapter, command, at):
        self.calls.append(("submit", adapter, command, at))
        return super().submit(adapter, command, at)

    def tick(self, at):
        self.calls.append(("tick", at))
        return super().tick(at)


def contents(g, store):
    return ({c["name"]: (store.course(c["name"])["snapshot"], store.log(c["name"])) for c in store.courses()},
            {a: g.events(a, 0) for a in g.config.adapters})


@slow
class Simulated(unittest.TestCase):
    WANTED = 1000

    def test_failures_before_during_and_after_a_commit(self):
        rng, done, seed = random.Random(4), {}, 0
        while sum(done.values()) < self.WANTED:
            path = EXAMPLES[seed % len(EXAMPLES)]
            with self.subTest(path.name, seed=seed):
                self.one_course(path, seed, rng, done)
            seed += 1
        print(f"\n{sum(done.values())} interruptions in {seed} courses: {done}")
        self.assertEqual(len(done), 3)

    def one_course(self, path, seed, rng, done):
        Recorded.calls, original = [], simulate.Gateway
        simulate.Gateway = Recorded
        try:
            simulate.play(path.name[:5], path.read_text(), seed)
        finally:
            simulate.Gateway = original
        calls, results = Recorded.calls, []
        for interrupt in (False, True):
            store, text = Store(), path.read_text()
            model = load_model(text)
            store.save_model(model.name, text, simulate.rules(model, random.Random(seed)), simulate.START, None, [])
            g = Gateway(simulate.CONFIG, store)
            store.db = failing = Failing(store.db)
            answers = []
            for name, *arguments in calls:
                if interrupt and rng.random() < 0.15:
                    failing.where, failing.statements = rng.choice(["before the commit", "during the changes", "after the commit"]), rng.randint(1, 30)
                    with contextlib.suppress(Interrupted):
                        getattr(g, name)(*arguments)
                        failing.where = None                                 # nothing was written: no failure
                    if failing.where:
                        done[failing.where] = done.get(failing.where, 0) + 1
                        failing.where = None
                        check_store(self, store)
                        g = Gateway(simulate.CONFIG, store)
                answers.append(getattr(g, name)(*arguments))                  # the sender had no answer, and repeats
            results.append((answers, contents(g, store)))
            check_store(self, store)
            store.close()
        self.assertEqual(results[1], results[0])


@slow
class Killed(unittest.TestCase):
    """The real program, killed at random moments while an adapter sends commands."""
    KILLS, PEOPLE = 50, 400
    MODEL = """
model: queue
processes:
  - process: main
    roles: { LEARNER: "1..*" }
    sequence:
      - { forEach: people(LEARNER), activity: a, type: STUDY, performers: { LEARNER: member }, outputs: [ { name: v, type: Int } ] }
"""

    def setUp(self):
        self.path = store_path(self)
        folder = pathlib.Path(self.path).parent
        self.config = folder / "engine.yaml"
        self.config.write_text("adapters: { trainer-console: { manages: true, observes: [facts] } }")
        store = Store(self.path)
        store.save_model("queue", self.MODEL, "course: main\nroutes: [ { to: trainer-console } ]\ncompletion: { default: ANY }", "2027-01-01T00:00:00Z", None, [])
        store.close()
        self.server = None
        self.addCleanup(lambda: self.server and self.server.poll() is None and self.server.kill())

    def run_server(self):
        self.server = subprocess.Popen([sys.executable, str(ROOT / "src/engine/lpmn_server.py"), "--config", str(self.config), "--store", self.path, "--port", "0"],
                                       stdout=subprocess.PIPE, text=True)
        line = self.server.stdout.readline()
        self.port, self.token = re.search(r":(\d+)/#token=(\S+)", line).groups()

    def ask(self, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", int(self.port), timeout=10)
        try:
            c.request("POST" if body else "GET", path, body and json.dumps(body), {"Authorization": "Bearer " + self.token})
            return json.loads(c.getresponse().read())
        finally:
            c.close()

    def test_kills(self):
        rng = random.Random(1)
        self.run_server()
        learners = [f"L{i}" for i in range(self.PEOPLE)]
        receipt = self.ask("/commands", {"id": "start", "type": "course.start", "course": "c", "data": {"model": {"name": "queue"}, "people": {"LEARNER": learners}}})
        self.assertEqual(receipt["status"], "ACCEPTED", receipt)
        work = [(i["id"], i["member"]) for i in self.ask("/work")["items"]]
        accepted, kills, repeated = [], 0, 0
        for n, (id, person) in enumerate(work):
            command = {"id": f"done-{id}", "type": "work.complete", "course": "c", "work": {"id": id}, "actor": {"id": person}, "data": {"outputs": {"v": n}}}
            if kills < self.KILLS and n % (self.PEOPLE // self.KILLS) == 0:
                killer = subprocess.Popen([sys.executable, "-c", f"import os, time; time.sleep({rng.random() * 0.02}); os.kill({self.server.pid}, {signal.SIGKILL})"])
                while True:                                                   # go on until it dies, then repeat the last one
                    try:
                        self.assertEqual(self.ask("/commands", command)["status"], "ACCEPTED")
                        self.ask("/work?performer=" + person)
                    except (OSError, http.client.HTTPException):
                        break
                    repeated += 1
                killer.wait()
                self.server.wait()
                self.server.stdout.close()
                kills += 1
                self.run_server()
            self.assertEqual(self.ask("/commands", command)["status"], "ACCEPTED")
            accepted.append(id)
        self.assertEqual(kills, self.KILLS)
        closed = [e for e in self.ask("/events?after=0") if e["type"] == "work.closed"]
        self.assertEqual(sorted(e["data"]["work"] for e in closed), sorted(accepted))     # every one, and once
        self.assertEqual({e["cause"] for e in closed}, {f"trainer-console/done-{id}" for id in accepted})
        self.assertEqual(self.ask("/courses/c")["status"], "COMPLETED")
        self.server.terminate()
        self.server.wait()
        self.server.stdout.close()
        store = Store(self.path)
        check_store(self, store)
        store.close()
        print(f"\n{kills} kills; {repeated} answers before them")


if __name__ == "__main__":
    unittest.main()
