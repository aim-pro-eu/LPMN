"""A simulated LMS that knows only docs/lpmn-api.md and uses only HTTP (SC-009), and the acceptance
scenarios of User Story 4. The trainer's side is simulated in the same way. Section numbers are those of the API document."""
import http.client
import json
import random
import threading
import unittest

from support import ROOT, check_store, store_path
from lpmn_config import EngineConfig
from lpmn_gateway import Gateway
from lpmn_server import Server
from lpmn_store import Store

CONFIG = EngineConfig("""
adapters:
  designer:   { authors: true }
  campus-lms: {}
  trainer:    { manages: true, observes: [facts] }
""")
RULES = """
course: firstBusinessPromptWorkshop
routes:
  - { activity: tickMovesCard, to: campus-lms }
  - { activity: annotateTranscript, to: campus-lms }
  - { activity: writeOwnPrompt, to: campus-lms }
  - { to: trainer }
completion:
  default: TRAINER
  activities: { annotateTranscript: { completeBy: ANY } }
"""


class Client:
    """An adapter. It keeps its token and its place in the feed, and nothing about LPMN."""

    def __init__(self, port, token, rng):
        self.port, self.token, self.rng, self.sent, self.after = port, token, rng, 0, None
        self.receipts = {}                                                   # the latest answer to each command

    def ask(self, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET" if body is None else "POST", path, body and json.dumps(body), {"Authorization": f"Bearer {self.token}"})
        r = c.getresponse()
        status, data = r.status, json.loads(r.read())
        c.close()
        return status, data

    def send(self, type_, **rest):
        self.sent += 1
        command = {"id": f"evt-{self.sent}", "type": type_, **rest}
        for _ in range(self.rng.choice([1, 1, 2, 3])):                       # delivered at least once (§9)
            status, receipt = self.ask("/commands", command)
            assert status == 200, receipt
            self.receipts[command["id"]] = receipt
        return command["id"]

    def news(self):
        """Follow the feed. Without a place, start from the open work and its position (§2)."""
        if self.after is None:
            found = self.ask("/work")[1]
            self.after = found["seq"]
            return [{"type": "work.opened", "data": {"work": i}} for i in found["items"]]
        events = self.ask(f"/events?after={self.after}")[1]
        assert [e["seq"] for e in events] == sorted(e["seq"] for e in events)
        for e in events:
            self.after = e["seq"]
            if e["type"] == "command.settled":
                self.receipts[e["data"]["receipt"]["command"]] = e["data"]["receipt"]
        return events

    def value(self, schema, item):
        """Something that fits the JSON Schema of an output (§3)."""
        kind = schema["type"] if isinstance(schema["type"], str) else next(k for k in schema["type"] if k != "null")
        if schema.get("x-lpmn-type"):
            fitting = [p for ps in item["performers"].values() for p in ps] if schema["x-lpmn-type"] == "Human" else [
                u["artifact"] for u in item["uses"] if u["type"] == schema["x-lpmn-type"]]
            return self.rng.choice(fitting)
        if "enum" in schema:
            return self.rng.choice([v for v in schema["enum"] if v is not None])
        if kind == "object":
            return {k: self.value(s, item) for k, s in schema["properties"].items() if k in schema.get("required", [])}
        return {"boolean": True, "integer": 3, "number": 0.8, "string": "text", "array": []}[kind]


class Lms(Client):
    """Makes an assignment for each work item. Learners submit to it, sometimes before it is linked."""

    def __init__(self, *args):
        super().__init__(*args)
        self.assignments, self.late = {}, []                                 # what the LMS has, by its own name

    def step(self):
        for event in self.news():
            if event["type"] == "work.opened":
                item = event["data"]["work"]
                if item["refs"] or any(a["work"] == item["id"] for a in self.assignments.values()):
                    continue                                                 # it exists already (§9)
                ref = f"assignment-{item['activity']}/{item['member'] or item['group']}/{len(self.assignments)}"
                self.assignments[ref] = {"work": item["id"], "course": item["course"], "item": item}
                self.late += [("link", ref), ("submit", ref)]
        self.rng.shuffle(self.late)                                          # in any order
        now, self.late = self.late[:3], self.late[3:]
        for what, ref in now:
            a = self.assignments[ref]
            if what == "link":
                self.send("work.link", course=a["course"], work={"id": a["work"]}, data={"ref": ref})
            else:
                item = a["item"]
                outputs = {k: self.value(o["schema"], item) for k, o in item["accepts"].items() if o["required"]}
                a["command"] = self.send("work.complete", work={"ref": ref}, actor={"ref": "user-" + item["completeBy"][0]}, data={"outputs": outputs})
        if self.rng.random() < 0.2:
            self.after = None                                                # it lost its place


class Trainer(Client):
    def step(self):
        for item in self.ask("/work")[1]["items"]:
            outputs = {k: self.value(o["schema"], item) for k, o in item["accepts"].items() if o["required"]}
            if item["activity"] == "formPairs":
                people = item["performers"]["LEARNER"]
                outputs = {"pairs": [{"members": people[i:i + 2]} for i in range(0, len(people), 2)]}
            self.send("work.complete", course=item["course"], work={"id": item["id"]}, actor={"id": item["completeBy"][0]}, data={"outputs": outputs})


class Http(unittest.TestCase):
    def setUp(self):
        self.store = Store(store_path(self))
        self.gateway = Gateway(CONFIG, self.store)
        self.server = Server(self.gateway, {a: f"token-of-{a}" for a in CONFIG.adapters})
        thread = threading.Thread(target=self.server.serve)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), thread.join(), self.store.close()))

    def client(self, name, kind=Client, seed=0, token=None):
        return kind(self.server.server_port, token or f"token-of-{name}", random.Random(seed))

    def prepare(self, learners=4, course="c"):
        designer, trainer = self.client("designer"), self.client("trainer", Trainer)
        model = (ROOT / "docs/examples/SCN01-lpmn.yaml").read_text()
        saved = designer.receipts[designer.send("model.save", data={"model": model, "rules": RULES})]
        self.assertEqual(saved["status"], "ACCEPTED", saved)
        needs = trainer.ask(f"/models/{saved['model']['name']}")[1]["start"]
        self.assertEqual(needs["roles"]["LEARNER"], {"min": 2, "max": 12})
        started = trainer.receipts[trainer.send("course.start", course=course, data={"model": {"name": saved["model"]["name"]}, "people": {
            "TRAINER": ["T"], "PEER_OWNER": ["P"], "LEARNER": [f"L{i}" for i in range(1, learners + 1)]}})]
        self.assertEqual(started["status"], "ACCEPTED", started)
        return trainer

    def course(self, trainer): return trainer.ask("/courses/c")[1]


class Example(Http):
    def test_an_lms_that_knows_only_the_document_completes_its_part(self):
        for seed in range(5):
            with self.subTest(seed=seed):
                self.doCleanups(), self.setUp()
                trainer, lms = self.prepare(), self.client("campus-lms", Lms, seed)
                for i in range(1, 5):
                    lms.send("person.link", data={"person": f"L{i}", "ref": f"user-L{i}"})
                for _ in range(200):
                    lms.step(), trainer.step()
                    if self.course(trainer)["status"] != "RUNNING":
                        break
                self.assertEqual(self.course(trainer)["status"], "COMPLETED")
                lms.after = 0
                events = lms.news()
                opened = [e["data"]["work"]["id"] for e in events if e["type"] == "work.opened"]
                self.assertEqual(sorted(opened), sorted(a["work"] for a in lms.assignments.values()))      # no event missed, none doubled
                self.assertEqual({lms.receipts[a["command"]]["status"] for a in lms.assignments.values()}, {"ACCEPTED"})
                self.assertEqual({e["data"]["reason"] for e in events if e["type"] == "work.closed"}, {"COMPLETED"})
                self.assertTrue(any(e["type"] == "command.settled" for e in events))
                check_store(self, self.store)


class Acceptance(Http):
    """The six acceptance scenarios of User Story 4."""

    def setUp(self):
        super().setUp()
        self.trainer, self.lms = self.prepare(2), self.client("campus-lms")

    def submission(self, ref, id="x"):
        return {"id": id, "type": "work.complete", "work": {"ref": ref}, "actor": {"id": "L1"}, "data": {"outputs": {"card": {"movesTicked": 3}}}}

    def link(self, ref): return self.lms.receipts[self.lms.send("work.link", course="c", work={"id": "tickMovesCard#1"}, data={"ref": ref})]

    def test_1_work_goes_to_its_adapter_only(self):
        mine, theirs = self.lms.ask("/work")[1]["items"], self.trainer.ask("/work")[1]["items"]
        self.assertEqual([i["id"] for i in mine], ["tickMovesCard#1", "tickMovesCard#2"])
        self.assertEqual([i["activity"] for i in theirs], ["adviserLiveDemo"])
        self.assertEqual([e["data"]["work"]["id"] for e in self.lms.ask("/events?after=0")[1]], [i["id"] for i in mine])
        self.assertEqual(self.client("designer").ask("/work")[1]["items"], [])

    def test_2_held_until_linked(self):
        receipt = self.lms.ask("/commands", self.submission("a-1"))[1]
        self.assertEqual((receipt["status"], "until" in receipt), ("HELD", True))
        self.assertEqual(self.link("a-1")["status"], "ACCEPTED")
        self.assertEqual(self.lms.ask("/events?after=0")[1][-1]["data"]["receipt"]["status"], "ACCEPTED")

    def test_3_the_same_command_again(self):
        self.link("a-1")
        first = self.lms.ask("/commands", self.submission("a-1"))[1]
        before = self.lms.ask("/events?after=0")[1]
        self.assertEqual((self.lms.ask("/commands", self.submission("a-1"))[1], first["status"]), (first, "ACCEPTED"))
        self.assertEqual(self.lms.ask("/events?after=0")[1], before)

    def test_4_not_allowed_to_start(self):
        receipt = self.lms.receipts[self.lms.send("course.start", course="d", data={"model": {"name": "scn01FirstBusinessPrompt"}, "people": {}})]
        self.assertEqual((receipt["status"], receipt["code"]), ("REFUSED", "NOT_ALLOWED"))

    def test_5_no_token_no_information(self):
        stranger = self.client("stranger", token="guess")
        answers = [stranger.ask(path) for path in ("/work", "/events", "/courses", "/courses/c", "/courses/none", "/models", "/anything")]
        answers.append(stranger.ask("/commands", {"id": "x", "type": "work.complete", "course": "c"}))
        self.assertEqual({(status, json.dumps(body)) for status, body in answers}, {(401, json.dumps(answers[0][1]))})       # all the same

    def test_6_a_lost_place(self):
        self.lms.after = None
        known = {e["data"]["work"]["id"] for e in self.lms.news()}
        for client, id, actor, outputs in ((self.lms, "tickMovesCard#1", "L1", {"card": {"movesTicked": 1}}), (self.trainer, "adviserLiveDemo#1", "T", {"transcript": {"versions": 2, "includesWorseningChange": True}})):
            receipt = client.receipts[client.send("work.complete", course="c", work={"id": id}, actor={"id": actor}, data={"outputs": outputs})]
            self.assertEqual(receipt["status"], "ACCEPTED", receipt)
        self.assertEqual([(e["type"], e["data"]["work"]) for e in self.lms.news()], [("work.closed", "tickMovesCard#1")])
        self.assertEqual(len(known), 2)


if __name__ == "__main__":
    unittest.main()
