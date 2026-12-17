"""The gateway over HTTP. Run: python3 -m unittest discover -s src/engine/tests"""
import contextlib
import http.client
import io
import json
import pathlib
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from lpmn_gateway import FileStore, Gateway                                 # noqa: E402
from lpmn_server import Server, load_tokens                                 # noqa: E402

ROOT = HERE.parents[3]
MODEL = (ROOT / "docs/examples/SCN01-lpmn.yaml").read_text()
DEPLOYMENT = (ROOT / "deployments/SCN01-console.yaml").read_text() + "\n"
DEPLOYMENT = DEPLOYMENT.replace("routes:", "  other: {}\nroutes:")
PEOPLE = {"TRAINER": ["T"], "PEER_OWNER": ["P"], "LEARNER": ["L1", "L2"]}


class Http(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = self.dir.name + "/store.jsonl"
        self.run_server()
        self.addCleanup(lambda: self.stop())

    def run_server(self, demo=True):
        self.gateway = Gateway(MODEL, DEPLOYMENT, FileStore(self.path))
        self.tokens = load_tokens(self.path + ".tokens", self.gateway.deployment.adapters)
        self.server = Server(self.gateway, self.tokens, demo=demo)
        self.thread = threading.Thread(target=self.server.serve)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.thread.join()
        self.gateway.close()

    def ask(self, path, body=None, who="trainer-console", raw=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        data = raw if raw is not None else None if body is None else json.dumps(body)
        token = {"Authorization": "Bearer " + self.tokens.get(who, "wrong")} if who else {}
        c.request("GET" if data is None else "POST", path, data, {**token, **(headers or {})})
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out[0], json.loads(out[1]) if r.getheader("Content-Type").startswith("application/json") else out[1]

    def start(self):
        status, receipt = self.ask("/commands", {"id": "1", "type": "course.start", "course": "a/b c", "data": {"people": PEOPLE}})
        self.assertEqual((status, receipt["status"]), (200, "ACCEPTED"), receipt)

    def test_a_course(self):
        about = self.ask("/model")[1]
        self.assertEqual((about["roles"]["LEARNER"], about["members"]), ({"min": 2, "max": 12}, {}))
        self.start()
        self.assertEqual([c["course"] for c in self.ask("/courses")[1]], ["a/b c"])
        self.assertEqual(self.ask("/courses/a%2Fb%20c")[1]["people"], PEOPLE)
        work = self.ask("/work?activity=tickMovesCard&performer=L2")[1]["items"]
        self.assertEqual([i["member"] for i in work], ["L2"])
        done = {"id": "2", "type": "work.complete", "course": "a/b c", "work": {"id": work[0]["id"]}, "actor": {"id": "L2"},
                "data": {"outputs": {"card": {"movesTicked": 3}}}}
        self.assertEqual(self.ask("/commands", done)[1], self.ask("/commands", done)[1])
        closed = [e for e in self.ask("/events?after=0")[1] if e["type"] == "work.closed"]
        self.assertEqual([e["cause"] for e in closed], ["trainer-console/2"])
        self.assertEqual(len(self.ask("/events?after=0&limit=2")[1]), 2)

    def test_who_may(self):
        self.start()
        for who in (None, "nobody"):
            for path in ("/work", "/events", "/model", "/clock", "/nothing"):
                self.assertEqual(self.ask(path, who=who)[0], 401, path)
            self.assertEqual(self.ask("/commands", {"id": "x"}, who=who)[0], 401)
        for path in ("/model", "/courses", "/courses/a%2Fb%20c"):
            self.assertEqual(self.ask(path, who="other")[0], 403, path)
        self.assertEqual(self.ask("/clock/skip", {}, who="other")[0], 403)
        self.assertEqual(self.ask("/work", who="other")[1]["items"], [])
        self.assertEqual(pathlib.Path(self.path + ".tokens").stat().st_mode & 0o777, 0o600)

    def test_bad_requests(self):
        for path in ("/events?after=x", "/events?after=99", "/events?after=-1"):
            self.assertEqual(self.ask(path)[0], 400, path)
        self.assertEqual(self.ask("/courses/none")[0], 404)
        self.assertEqual(self.ask("/nothing")[0], 404)
        self.assertEqual(self.ask("/commands", raw="{")[0], 400)
        self.assertEqual(self.ask("/commands", raw=b"\xff")[0], 400)
        self.assertEqual(self.ask("/commands", raw="[]")[1]["code"], "INVALID_COMMAND")
        self.assertEqual(self.ask("/commands", raw="", headers={"Content-Length": str(1 << 30)})[0], 413)
        self.assertEqual(self.ask("/work")[0], 200)

    def test_the_page(self):
        for path in ("/", "/app.js", "/style.css"):
            self.assertEqual(self.ask(path, who=None)[0], 200)
        for path in ("/../lpmn_server.py", "/console/app.js", "/%2e%2e/README.md"):
            self.assertEqual(self.ask(path, who=None)[0], 401, path)
        page = (ROOT / "src/engine/console/app.js").read_text()
        for unsafe in ("innerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(unsafe, page)

    def test_restart(self):
        self.start()
        before, tokens = self.ask("/events?after=0")[1], self.tokens
        self.stop()
        self.run_server(demo=False)
        self.assertEqual((self.ask("/events?after=0")[1], self.tokens), (before, tokens))
        self.assertEqual(self.ask("/clock/skip", {})[0], 404)

    def test_it_stops_when_the_store_fails(self):
        def full(entry): raise OSError("disk full")
        self.gateway._store.append = full
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.ask("/commands", {"id": "1", "type": "nope"})[0], 503)
            self.thread.join(5)
        self.assertFalse(self.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
