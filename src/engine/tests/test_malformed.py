"""3,000 malformed models, fragments and messages over HTTP, from a fixed seed: all are refused, no course changes, and the
server goes on answering (SC-010)."""
import contextlib
import copy
import http.client
import io
import json
import random
import threading
import unittest

from support import FIXTURES, check_store
from test_adaptive import CONFIG as ADAPTERS
from test_adaptive import RULES, VALID
from lpmn_config import EngineConfig
from lpmn_engine.model import load_yaml
from lpmn_gateway import Gateway
from lpmn_server import Server
from lpmn_store import Store

TEXT = (FIXTURES / "adaptive.yaml").read_text()
CONFIG = EngineConfig("adapters: { console: { manages: true, observes: [facts, trace], authors: true }, tutor: {} }")
assert set(CONFIG.adapters) == set(ADAPTERS.adapters)
EACH = 1000
WRONG = [None, 7, -1.5, True, "", "zz 9", [], [[]], {}, {"zz": [1]}, ["a", {"b": None}], "\u0000", "é" * 300]
GOOD = {                                                                     # each would be accepted
    "work.complete": {"work": {"id": "followGuide#1"}, "actor": {"id": "L1"}, "data": {"outputs": {"guided": {"correct": True}}}},
    "work.contribute": {"work": {"id": "followGuide#1"}, "actor": {"id": "L1"}, "data": {"outputs": {"guided": {"correct": True}}}},
    "work.link": {"work": {"id": "followGuide#1"}, "data": {"ref": "r"}},
    "person.link": {"data": {"person": "L1", "ref": "r"}},
    "course.enrol": {"data": {"person": "L3", "roles": ["LEARNER"]}},
    "course.start": {"course": "other", "data": {"model": {"name": "adaptivePractice"}, "people": {"TRAINER": ["T"], "LEARNER": ["L1"]}}},
    "model.save": {"data": {"model": TEXT, "rules": RULES}},
}


def parts(value, path=()):
    """Every place in a document, with what is there."""
    yield path, value
    for k, v in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from parts(v, (*path, k))


def replaced(document, path, value):
    if not path:
        return value
    out = copy.deepcopy(document)
    here = out
    for k in path[:-1]:
        here = here[k]
    here[path[-1]] = value
    return out


def broken_document(document, rng):
    """One place of it made wrong, in a way that the notation never allows."""
    places = list(parts(document))
    if rng.random() < 0.5:                                                   # a key that does not exist
        path, value = rng.choice([p for p in places if isinstance(p[1], dict)])
        return replaced(document, path, {**value, "zz_unknown": rng.choice(WRONG)})
    path, _ = rng.choice([p for p in places if not isinstance(p[1], (dict, list))])
    return replaced(document, path, [{"zz_unknown": [[]]}])                  # no value is a list like this


def broken_text(text, rng):
    kind = rng.randrange(5)
    if kind == 0:
        return text[:rng.randrange(len(text))] + "\n}{["
    if kind == 1:
        return "".join(chr(rng.choice([rng.randrange(32, 127), rng.randrange(0x100, 0x2000)])) for _ in range(rng.randrange(1, 200)))
    if kind == 2:
        return "model: " + rng.choice("[{") * rng.randrange(1, 5000)
    if kind == 3:
        return "a: &a [x, x]\n" + "\n".join(f"{chr(98 + i)}: &{chr(98 + i)} [{', '.join(['*' + chr(97 + i)] * 9)}]" for i in range(9))
    at = rng.randrange(len(text))
    return text[:at] + rng.choice("\x00\x07\x1b") + text[at:]


def broken_command(rng):
    """The bytes of a message that can never be accepted."""
    type_ = rng.choice(list(GOOD))
    good = {"id": "x", "type": type_, "course": "c", **copy.deepcopy(GOOD[type_])}
    if type_ in ("person.link", "model.save"):
        del good["course"]
    kind = rng.randrange(6)
    if kind == 0:                                                            # no JSON
        text = json.dumps(good)
        return rng.choice([text[:rng.randrange(1, len(text))], text + "}", "", "\x00", "[" * 50000, "nul"]).encode()
    if kind == 1:
        return bytes(rng.randrange(128, 256) for _ in range(rng.randrange(1, 50)))
    if kind == 2:                                                            # JSON, but no command
        return json.dumps(rng.choice([w for w in WRONG])).encode()
    if kind == 3:
        key = rng.choice([k for k in good if k != "course" or type_ != "course.start"])
        return json.dumps({**good, key: rng.choice([None, 7, [], {}, {"zz": 1}, ""])}).encode()
    if kind == 4:
        return json.dumps({k: v for k, v in good.items() if k != rng.choice(["id", "type", "data"])} | {"zz_unknown": 1}).encode()
    return json.dumps(broken_document(good, rng)).encode()


class Malformed(unittest.TestCase):
    def setUp(self):
        self.store, self.n = Store(), 0
        self.gateway = Gateway(CONFIG, self.store)
        self.server = Server(self.gateway, {a: a for a in CONFIG.adapters})
        thread = threading.Thread(target=self.server.serve)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), thread.join(), self.store.close()))
        self.accepted("model.save", **GOOD["model.save"])
        self.accepted("course.start", **{**GOOD["course.start"], "course": "c", "data": {**GOOD["course.start"]["data"], "people": {"TRAINER": ["T"], "LEARNER": ["L1", "L2"]}}})
        self.accepted("work.fail", "tutor", course="c", work={"id": "practice#1/1"}, data={"code": "NO"})
        self.before = self.everything()

    def ask(self, adapter, body: bytes):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        c.request("POST", "/commands", body, {"Authorization": f"Bearer {adapter}"})
        r = c.getresponse()
        answer = r.status, json.loads(r.read())
        c.close()
        return answer

    def send(self, type_, adapter="console", **rest):
        self.n += 1
        return self.ask(adapter, json.dumps({"id": f"good-{self.n}", "type": type_, **rest}).encode())

    def accepted(self, type_, adapter="console", **rest):
        status, receipt = self.send(type_, adapter, **rest)
        self.assertEqual((status, receipt["status"]), (200, "ACCEPTED"), receipt)

    def everything(self):
        """What no malformed input may change. A course still notices the time at which a command came: that is its clock."""
        tables = ("log", "work_item", "link", "person_link", "model_version", "fragment")
        course = self.store.course("c")
        return {"status": course["status"], "snapshot": {k: v for k, v in course["snapshot"].items() if k != "now"},
                **{t: [tuple(r) for r in self.store.db.execute(f"SELECT * FROM {t}")] for t in tables}}

    def all_refused(self, what, make, code=None):
        rng = random.Random(what)
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertNoLogs("lpmn"):      # no bug was caught either
            for n in range(EACH):
                adapter, body = make(rng, n)
                status, answer = self.ask(adapter, body)
                if status != 400:
                    self.assertEqual((status, answer["status"]), (200, "REFUSED"), (n, body[:2000], answer))
                    self.assertTrue(code is None or answer["code"] == code, (n, body[:2000], answer))
        self.assertEqual(err.getvalue(), "")
        self.assertFalse(self.gateway.broken or self.gateway._stopped)

    def still_works(self):
        check_store(self, self.store)
        self.accepted("work.complete", course="c", **GOOD["work.complete"])

    def test_models(self):
        document = load_yaml(TEXT)

        def make(rng, n):
            text = broken_text(TEXT, rng) if n % 2 else json.dumps(broken_document(document, rng))
            return "console", json.dumps({"id": f"m{n}", "type": "model.save", "data": {"model": text, "rules": RULES}}).encode()
        self.all_refused("models", make, "INVALID_MODEL")
        self.assertEqual(self.everything(), self.before)
        self.still_works()

    def test_messages(self):
        def make(rng, n):
            body = broken_command(rng)
            return rng.choice(["console", "tutor"]), body.replace(b'"id": "x"', f'"id": "b{n}"'.encode())
        self.all_refused("messages", make)
        self.assertEqual(self.everything(), self.before)
        self.still_works()

    def test_fragments(self):
        """They are recorded (runtime §1.8), but nothing else of the course changes."""
        state = self.gateway.course("console", "c")["state"]
        work = self.gateway.work("console")["items"]

        def make(rng, n):
            process = rng.choice(WRONG[1:]) if n % 4 == 0 else broken_document(VALID, rng)
            return "tutor", json.dumps({"id": f"f{n}", "type": "work.complete", "course": "c", "work": {"id": "practice#2/1"},
                                        "data": {"outputs": {"process": process}}}).encode()
        self.all_refused("fragments", make, "INVALID_FRAGMENT")
        self.assertEqual((self.gateway.course("console", "c")["state"], self.gateway.work("console")["items"]), (state, work))
        self.assertEqual(len(self.store.fragments("c")), EACH)
        self.still_works()


if __name__ == "__main__":
    unittest.main()
