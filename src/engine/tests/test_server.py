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
import unittest.mock
from urllib.parse import parse_qs, urlsplit

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parent)]
from lpmn_config import EngineConfig                                        # noqa: E402
from lpmn_gateway import Gateway                                            # noqa: E402
from lpmn_server import MODULES, Server, console_link, load_tokens         # noqa: E402
from lpmn_store import Store                                                # noqa: E402

ROOT = HERE.parents[3]
MODEL = (ROOT / "docs/examples/SCN01-lpmn.yaml").read_text()
RULES = (ROOT / "deployments/SCN01-rules.yaml").read_text()
CONFIG = EngineConfig((ROOT / "deployments/engine.yaml").read_text() + "\n  other: {}\n")
NAME = "scn01FirstBusinessPrompt"
PEOPLE = {"TRAINER": ["T"], "PEER_OWNER": ["P"], "LEARNER": ["L1", "L2"]}


class Http(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = self.dir.name + "/store.db"
        store = Store(self.path)
        store.save_model(NAME, MODEL, RULES, "2027-01-01T00:00:00Z", None, [])
        store.close()
        self.run_server()
        self.addCleanup(lambda: self.stop())

    def run_server(self, demo=True):
        self.gateway = Gateway(CONFIG, Store(self.path))
        self.tokens = load_tokens(self.path + ".tokens", CONFIG.adapters)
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
        status, receipt = self.ask("/commands", {"id": "1", "type": "course.start", "course": "a/b c", "data": {"model": {"name": NAME}, "people": PEOPLE}})
        self.assertEqual((status, receipt["status"]), (200, "ACCEPTED"), receipt)

    def test_a_course(self):
        self.assertEqual([(m["name"], m["version"]) for m in self.ask("/models")[1]], [(NAME, 1)])
        found = self.ask(f"/models/{NAME}?version=1")[1]
        self.assertEqual((found["model"], found["rules"], found), (MODEL, RULES, self.ask(f"/models/{NAME}")[1]))
        about = found["start"]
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
        self.assertEqual([self.ask("/work?performer=" + p)[1]["items"] == [] for p in ("L1", "nobody")], [False, True])
        first = self.ask("/events?limit=1")[1][0]["seq"]
        self.assertEqual(self.ask(f"/events?after={first}&limit=0"), (200, []))
        self.assertGreater(self.ask("/events?limit=1")[1][0]["seq"], first)

    def test_who_may(self):
        self.start()
        for who in (None, "nobody"):
            for path in ("/work", "/events", "/models", "/clock", "/nothing"):
                self.assertEqual(self.ask(path, who=who)[0], 401, path)
            self.assertEqual(self.ask("/commands", {"id": "x"}, who=who)[0], 401)
        for path in ("/models", "/models/" + NAME, "/courses", "/courses/a%2Fb%20c"):
            self.assertEqual(self.ask(path, who="other")[0], 403, path)
        self.assertEqual(self.ask("/clock/skip", {}, who="other")[0], 403)
        self.assertEqual(self.ask("/work", who="other")[1]["items"], [])
        self.assertEqual(pathlib.Path(self.path + ".tokens").stat().st_mode & 0o777, 0o600)

    def test_bad_requests(self):
        for path in ("/events?after=x", "/events?after=99", "/events?after=-1", "/events?after=" + "9" * 40, "/events?limit=" + "9" * 40, f"/models/{NAME}?version=x"):
            self.assertEqual(self.ask(path)[0], 400, path)
        for path in ("/courses/none", "/models/none", f"/models/{NAME}?version=2", "/model"):
            self.assertEqual(self.ask(path)[0], 404, path)
        self.assertEqual(self.ask("/nothing")[0], 404)
        self.assertEqual(self.ask("/commands", raw="{")[0], 400)
        self.assertEqual(self.ask("/commands", raw=b"\xff")[0], 400)
        self.assertEqual(self.ask("/commands", raw="[]")[1]["code"], "INVALID_COMMAND")
        self.assertEqual(self.ask("/commands", raw="", headers={"Content-Length": str(1 << 30)})[0], 413)
        self.assertEqual(self.ask("/work")[0], 200)

    def test_the_page(self):
        for path in ("/", "/style.css", *(f"/{m}.js" for m in MODULES)):
            self.assertEqual(self.ask(path, who=None)[0], 200, path)
        for path in ("/../lpmn_server.py", "/console/app.js", "/%2e%2e/README.md"):
            self.assertEqual(self.ask(path, who=None)[0], 401, path)
        scripts = sorted((ROOT / "src/engine/console").glob("*.js"))
        self.assertEqual({s.stem for s in scripts}, set(MODULES))             # every module is served
        for script in scripts:
            for unsafe in ("innerHTML", "insertAdjacentHTML", "document.write", "eval("):
                self.assertNotIn(unsafe, script.read_text(), script.name)

    def access(self, host):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        c.request("GET", "/console/access", headers={"Host": host.format(port=self.server.server_port)})
        r = c.getresponse()
        out = r.status, dict(r.getheaders()), json.loads(r.read())
        c.close()
        return out

    def test_access_in_a_demo(self):
        """contracts/console-access.md: the page of this computer gets the console's token, and it works."""
        for host in ("127.0.0.1:{port}", "localhost:{port}"):
            status, headers, body = self.access(host)
            self.assertEqual((status, body), (200, {"adapter": "trainer-console", "token": self.tokens["trainer-console"], "demo": True}))
            self.assertFalse([h for h in headers if h.lower().startswith("access-control-")])   # no other site may read it
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        c.request("GET", "/courses", headers={"Authorization": "Bearer " + body["token"]})
        self.assertEqual(c.getresponse().status, 200)
        c.close()

    def test_access_from_another_host(self):
        for host in ("example.com", "example.com:{port}", "127.0.0.1:1"):
            self.assertEqual(self.access(host)[0], 403, host)

    def test_no_access_without_demo(self):
        self.stop()
        self.run_server(demo=False)
        self.assertEqual(self.access("127.0.0.1:{port}")[0], 401)               # an unknown path, without a token
        self.assertEqual(self.ask("/console/access")[0], 404)                  # an unknown path, with one

    def test_the_printed_link(self):
        """contracts/console-access.md: the link names the adapter, which the default rules route to."""
        link = urlsplit(console_link(8731, "trainer-console", "abc-_1"))
        self.assertEqual((link.netloc, parse_qs(link.fragment)), ("127.0.0.1:8731", {"token": ["abc-_1"], "adapter": ["trainer-console"]}))
        self.assertEqual(console_link(8731, "trainer-console", "abc-_1", demo=True), "http://127.0.0.1:8731/")   # it asks

    def test_restart(self):
        self.start()
        before, tokens = self.ask("/events?after=0")[1], self.tokens
        self.stop()
        self.run_server(demo=False)
        self.assertEqual((self.ask("/events?after=0")[1], self.tokens), (before, tokens))
        self.assertEqual(self.ask("/clock/skip", {})[0], 404)

    def test_many_connect_at_once(self):
        """As after a restart: 100 connect while the server is busy, and all are answered (SC-008)."""
        server = Server(self.gateway, self.tokens)                           # it accepts nothing yet
        waiting = [http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10) for _ in range(100)]
        for c in waiting:
            self.addCleanup(c.close)
            c.connect()
        thread = threading.Thread(target=server.serve)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), thread.join()))
        for c in waiting:
            c.request("GET", "/clock", headers={"Authorization": "Bearer " + self.tokens["trainer-console"]})
            self.assertEqual(c.getresponse().status, 200)

    def test_every_status(self):
        """The table of docs/lpmn-api.md §9."""
        self.start()
        for status, path, options in ((200, "/commands", dict(body={"id": "r", "type": "nope"})),
                                      (400, "/commands", dict(raw="not JSON")), (400, "/commands", dict(raw="[" * 100000)), (400, "/events?limit=-1", {}),
                                      (401, "/work", dict(who=None)), (403, "/courses", dict(who="other")),
                                      (404, "/nothing", {}), (404, "/courses/none", {}), (404, "/models/none", {}), (404, "/commands/x", dict(body={})),
                                      (411, "/commands", dict(raw="", headers={"Content-Length": "x"})), (413, "/commands", dict(raw="", headers={"Content-Length": str((1 << 20) + 1)}))):
            found, answer = self.ask(path, **options)
            self.assertEqual(found, status, (path, answer))
            if status >= 400:
                self.assertTrue(answer["error"])

    def test_no_output_tells_tokens_or_people(self):
        """FR-028, also when the engine has a bug that has a participant's data in its message."""
        self.start()
        secret = "answer-of-L1"
        def bug(*args): raise RuntimeError(secret)
        with unittest.mock.patch("lpmn_engine.CourseApi.submit", bug), self.assertLogs("lpmn") as logs, contextlib.redirect_stderr(io.StringIO()) as err:
            status, answer = self.ask("/commands", {"id": "2", "type": "course.enrol", "course": "a/b c", "data": {"person": secret, "roles": []}})
            self.ask("/work?performer=" + secret, who="nobody")
        self.assertEqual(status, 503)
        self.assertIn("RuntimeError", logs.output[0])
        for text in (str(answer), str(logs.output), err.getvalue()):
            for private in (secret, *self.tokens.values()):
                self.assertNotIn(private, text)
        self.assertEqual(self.ask("/work")[0], 200)                           # only that command failed

    def test_a_stopped_course(self):
        self.start()
        self.gateway._stopped.add("a/b c")
        status, answer = self.ask("/courses/a%2Fb%20c")
        self.assertEqual((status, "stopped" in answer["error"]), (503, True))

    def test_it_stops_when_the_store_fails(self):
        self.gateway._store.db.execute("CREATE TEMP TRIGGER full BEFORE INSERT ON command BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        with self.assertLogs("lpmn"):
            self.assertEqual(self.ask("/commands", {"id": "1", "type": "nope"})[0], 503)
            self.thread.join(5)
        self.assertFalse(self.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
