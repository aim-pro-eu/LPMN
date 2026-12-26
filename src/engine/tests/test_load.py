"""100 courses of 30 learners at once, on this computer (SC-006, SC-007, SC-008). Slow: LPMN_SLOW_TESTS=1.

The real program, with its store on disk, is used over HTTP as an adapter would use it. Each learner does the four
activities one after the other, and hands each in after a random time. A result that has to wait for its turn counts from
the moment at which the learner sent it. Some learners never hand in `practise`, which then reaches its timeout.
"""
import concurrent.futures
import http.client
import json
import os
import pathlib
import platform
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
import unittest
from datetime import datetime

from support import ROOT, check_store, slow, store_path
from lpmn_store import Store

COURSES, LEARNERS = 100, 30
THINKING = 5, 75                                                             # seconds: far less than people take
LIMIT = 80                                                                   # of `practise`
MISSING = 0.1                                                                # of those who do `practise` hand nothing in
MODEL = f"""
model: load
state:
  course: [ {{ name: handedIn, type: Set<String>, default: [] }} ]
  member: [ {{ name: scores, type: Set<Real>, default: [] }} ]
processes:
  - process: main
    roles: {{ TRAINER: "1", LEARNER: "1..*" }}
    sequence:
      - forEach: people(LEARNER)
        sequence:
          - {{ activity: read, type: STUDY, performers: {{ LEARNER: member }}, outputs: [ {{ name: note, type: String }} ] }}
          - {{ activity: draft, type: EXERCISE, performers: {{ LEARNER: member }}, outputs: [ {{ name: text, type: String }} ],
              effects: [ course.handedIn += $output.text ] }}
          - {{ activity: practise, type: EXERCISE, performers: {{ LEARNER: member }}, timeout: {LIMIT}s,
              outputs: [ {{ name: score, type: Real }} ], effects: [ member.scores += $output.score ] }}
          - {{ activity: reflect, type: FEEDBACK, performers: {{ LEARNER: member }}, outputs: [ {{ name: thoughts, type: String }} ] }}
      - {{ activity: close, type: DISCUSSION, performers: [TRAINER] }}
"""
OUTPUT = {"read": ("note", "n" * 300), "draft": ("text", "t" * 1000), "practise": ("score", 0.7), "reflect": ("thoughts", "r" * 300)}
RULES = "course: main\nroutes: [ { to: trainer-console } ]\ncompletion: { default: ANY }"


def computer() -> str:
    chip = platform.processor()
    if sys.platform == "darwin":
        chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    return f"{chip}, {os.cpu_count()} cores, {memory:.0f} GB, {platform.system()} {platform.release()}, Python {platform.python_version()}"


def spread(values) -> str:
    cuts = statistics.quantiles(values, n=100, method="inclusive")
    return f"median {cuts[49]:.3f} s, 95% within {cuts[94]:.3f} s, longest {max(values):.3f} s"


@slow
class Load(unittest.TestCase):
    def setUp(self):
        self.path, self.server = store_path(self), None
        self.config = pathlib.Path(self.path).parent / "engine.yaml"
        self.config.write_text("adapters: { trainer-console: { manages: true, observes: [facts] } }")
        store = Store(self.path)
        store.save_model("load", MODEL, RULES, "2026-01-01T00:00:00Z", None, [])
        store.close()
        self.addCleanup(self.stop)

    def run_server(self):
        self.server = subprocess.Popen([sys.executable, str(ROOT / "src/engine/lpmn_server.py"), "--config", str(self.config),
                                        "--store", self.path, "--port", "0"], stdout=subprocess.PIPE, text=True)
        self.port, self.token = re.search(r":(\d+)/#token=([^&\s]+)", self.server.stdout.readline()).groups()
        self.here, self.connections = threading.local(), []                  # one for each thread

    def stop(self):
        """At once, as when the power fails."""
        if self.server:
            self.server.kill()
            self.server.wait()
            self.server.stdout.close()
            for c in self.connections:
                c.close()
            self.server = None

    def ask(self, path, body=None):
        c = getattr(self.here, "connection", None)
        if not c:
            c = self.here.connection = http.client.HTTPConnection("127.0.0.1", int(self.port), timeout=60)
            self.connections.append(c)
        for last in (False, True):
            try:
                c.request("POST" if body else "GET", path, body and json.dumps(body), {"Authorization": "Bearer " + self.token})
                return json.loads(c.getresponse().read())
            except (ConnectionError, http.client.HTTPException):             # it was idle, and the server closed it
                c.close()
                if last:
                    raise

    def complete(self, item, sent):
        """Returns how long the learner waited."""
        output, value = OUTPUT.get(item["activity"], (None, None))
        if isinstance(value, str):
            value = f"{item['member']}: {value}"                             # no two texts are equal
        receipt = self.ask("/commands", {
            "id": f"{item['course']}/{item['id']}", "type": "work.complete", "course": item["course"], "work": {"id": item["id"]},
            "actor": {"id": item["member"] or "T"}, "data": {"outputs": {output: value} if output else {}}})
        self.assertEqual(receipt["status"], "ACCEPTED", receipt)
        return time.time() - sent

    def test_courses_at_once(self):
        rng, waits, late, closing, pending = random.Random(6), [], [], [], []
        self.run_server()
        for n in range(COURSES):
            receipt = self.ask("/commands", {"id": f"start-{n}", "type": "course.start", "course": f"c{n}", "data": {
                "model": {"name": "load"}, "people": {"TRAINER": ["T"], "LEARNER": [f"c{n}-L{i}" for i in range(LEARNERS)]}}})
            self.assertEqual(receipt["status"], "ACCEPTED", receipt)
        began, position, due, silent = time.time(), 0, {}, set()
        checked = 0
        with concurrent.futures.ThreadPoolExecutor(200) as people:
            def send_at(moment, item):
                timer = threading.Timer(max(0, moment - time.time()), lambda: pending.append(people.submit(self.complete, item, moment)))
                timer.daemon = True
                timer.start()

            while len(closing) < COURSES:
                self.assertLess(time.time() - began, 1200, "the courses take too long")
                for p in pending[checked:]:                                  # one that failed would never be handed in
                    if not p.done():
                        break
                    p.result()
                    checked += 1
                events = self.ask(f"/events?after={position}&limit=500")
                seen = time.time()
                for e in events:
                    position, data = e["seq"], e["data"]
                    if e["type"] == "work.opened":
                        item = data["work"]
                        if item["activity"] == "close":
                            closing.append(item)
                            continue
                        if item["dueAt"]:
                            due[item["course"], item["id"]] = datetime.fromisoformat(item["dueAt"]).timestamp()
                        if item["activity"] == "practise" and rng.random() < MISSING:
                            silent.add((item["course"], item["id"]))
                        else:
                            send_at(seen + rng.uniform(*THINKING), item)
                    elif e["type"] == "work.closed":
                        if data["reason"] == "TIMED_OUT":
                            late.append(seen - due[e["course"], data["work"]])
                            self.assertIn((e["course"], data["work"]), silent)
                if len(events) < 500:
                    time.sleep(0.1)
            took = time.time() - began
            waits = [p.result() for p in pending]
        self.assertEqual(len(late), len(silent))
        self.assertEqual(len(waits) + len(late), COURSES * LEARNERS * 4)

        db = sqlite3.connect(self.path)
        sizes = [len(s.encode()) for s, in db.execute("SELECT snapshot FROM course")]
        db.close()
        self.stop()                                                          # with all courses running
        stopped = time.time()
        self.run_server()
        answering = time.time() - stopped
        with concurrent.futures.ThreadPoolExecutor(COURSES) as people:
            back = max(people.map(lambda item: self.complete(item, stopped), closing))
        self.assertEqual({c["status"] for c in self.ask("/courses")}, {"COMPLETED"})

        print(f"\n{computer()}\n{COURSES} courses of {LEARNERS} learners, {len(waits)} results in {took:.0f} s "
              f"({len(waits) / took:.0f} a second)\n"
              f"results acknowledged (SC-006): {spread(waits)}\n"
              f"{len(late)} timeouts, seen by the adapter after (SC-007): {spread(late)}\n"
              f"after a restart (SC-008): answering in {answering:.1f} s, every course goes on in {back:.1f} s\n"
              f"snapshots at the end: {min(sizes) / 1024:.0f} to {max(sizes) / 1024:.0f} KB; "
              f"store {os.path.getsize(self.path) / 2 ** 20:.0f} MB")
        self.assertLess(statistics.quantiles(waits, n=20, method="inclusive")[-1], 1)
        self.assertLess(max(late), 5)
        self.assertLess(back, 60)
        self.stop()
        store = Store(self.path)
        self.addCleanup(store.close)
        check_store(self, store)


if __name__ == "__main__":
    unittest.main()
