"""What several test files need."""
import os
import pathlib
import sys
import tempfile
import threading
import unittest

TESTS = pathlib.Path(__file__).resolve().parent
ROOT = TESTS.parents[2]
FIXTURES = TESTS / "fixtures"
EXAMPLES = sorted((ROOT / "docs/examples").glob("*.yaml"))
sys.path[:0] = [str(TESTS.parent), str(ROOT / "src/tools")]

slow = unittest.skipUnless(os.environ.get("LPMN_SLOW_TESTS") == "1", "slow: set LPMN_SLOW_TESTS=1")

MINIMAL = """
model: minimal
processes:
  - process: main
    sequence:
      - { activity: study, type: STUDY, performers: [LEARNER] }
"""


def check_store(test: unittest.TestCase, store):
    """Rules 1 to 4 of data-model.md, which hold after every transaction; and every running fragment is stored."""
    rows = lambda query, *values: store.db.execute(query, values).fetchall()
    for c in store.courses():
        name, saved = c["name"], store.course(c["name"])["snapshot"]
        numbers = [r["number"] for r in rows("SELECT number FROM log WHERE course = ? ORDER BY number", name)]
        test.assertEqual(numbers, list(range(1, saved["seq"] + 1)), "the log and the state are of different moments")
        running = {f["fields"]["work"] for f in saved["frames"] if f["id"] in saved["work"]}
        items = {r["id"]: r["closed_reason"] for r in rows("SELECT id, closed_reason FROM work_item WHERE course = ?", name)}
        test.assertEqual({i for i, reason in items.items() if reason is None}, running)
        bound = {f"{f['instance']}/{f['iteration']}": f["process"] for f in store.fragments(name) if f["status"] == "BOUND"}
        test.assertLessEqual(saved["fragments"].items(), bound.items())
        events = store.log(name)
        opened = [e["data"]["work"]["id"] for e in events if e["type"] == "work.opened"]
        closed = [e["data"]["work"] for e in events if e["type"] == "work.closed"]
        test.assertEqual((sorted(opened), sorted(closed)), (sorted(items), sorted(i for i, reason in items.items() if reason)))
    for r in rows("SELECT f.last_seq, max(e.seq) AS highest, f.confirmed FROM feed f LEFT JOIN feed_entry e USING (adapter) GROUP BY adapter"):
        test.assertTrue((r["highest"] or 0) <= r["last_seq"] >= r["confirmed"])


def store_path(test: unittest.TestCase) -> str:
    """Where a test can keep a store; removed when the test ends."""
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    return folder.name + "/courses.db"


class FixedClock:
    """A server's time that only the test moves."""
    demo = False

    def __init__(self, at: str): self.at = at

    def now(self) -> str: return self.at


def serving(test: unittest.TestCase, gateway, clock=None) -> str:
    """Serve the gateway until the test ends, with the token `token-of-<adapter>` for each adapter; the address."""
    from lpmn_server import Server                                           # not every user of this file needs it
    server = Server(gateway, {a: f"token-of-{a}" for a in gateway.config.adapters})
    server.clock = clock or server.clock
    thread = threading.Thread(target=server.serve)
    thread.start()
    test.addCleanup(thread.join)
    test.addCleanup(server.shutdown)
    return f"http://127.0.0.1:{server.server_port}"
