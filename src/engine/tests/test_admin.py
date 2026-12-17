"""The operator's command src/engine/lpmn_admin.py (contracts/commands.md)."""
import contextlib
import io
import os
import pathlib
import unittest

from support import FIXTURES, MINIMAL, check_store, store_path
from test_gateway import QUIZ, Case, t
from lpmn_admin import main
from lpmn_gateway import Gateway
from lpmn_store import Store

CONFIG = "adapters: { console: { manages: true } }\n"
RULES = "course: main\nroutes: [ { to: console } ]\n"


class Save(unittest.TestCase):
    def setUp(self):
        self.store = store_path(self)
        self.folder = pathlib.Path(self.store).parent
        self.config = self.file("engine.yaml", CONFIG)

    def file(self, name, text):
        (self.folder / name).write_text(text)
        return str(self.folder / name)

    def save(self, model=MINIMAL, rules=RULES):
        return self.run_("save", self.file("model.yaml", model), self.file("rules.yaml", rules), "--config", self.config)

    def run_(self, *arguments):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            status = main([*arguments, "--store", self.store])
        return status, out.getvalue()

    def test_saved_unchanged_and_changed(self):
        self.assertEqual(self.save(), (0, "saved minimal version 1\n"))
        self.assertEqual(self.save(), (0, "unchanged: minimal version 1\n"))
        self.assertEqual(self.save(MINIMAL + "# note"), (0, "saved minimal version 2\n"))
        store = Store(self.store)
        self.addCleanup(store.close)
        self.assertEqual(store.model("minimal")["savedBy"], None)

    def test_every_problem_of_both_files_is_printed_and_nothing_saved(self):
        model = MINIMAL.replace("type: STUDY", "colour: red").replace("model: minimal", "model: minimal\nshape: round")
        status, out = self.save(model, RULES + "adapters: { x: {} }\n")
        self.assertEqual(status, 1)
        for part in ("line 3: ", "unknown key `shape`", "unknown key `colour`", "has a `type`", "[12.3]"):
            self.assertIn(part, out)
        status, out = self.save(rules="course: nope\nadapters: { x: {} }\n")
        self.assertEqual(status, 1)
        for part in ("unknown key adapters", "'nope' is not a process", "no route for PERFORM study"):
            self.assertIn(part, out)
        self.assertFalse(os.path.exists(self.store))

    def test_warnings_are_printed_and_kept(self):
        status, out = self.save((FIXTURES / "invalid/12.6-agents-alone.yaml").read_text())
        self.assertEqual(status, 0)
        self.assertIn("warning", out)
        store = Store(self.store)
        self.addCleanup(store.close)
        self.assertEqual([w["rule"] for w in store.model("sample")["warnings"]], ["12.6"])

    def test_a_store_in_use_and_missing_files(self):
        running = Store(self.store)
        self.addCleanup(running.close)
        status, out = self.save()
        self.assertEqual(status, 1)
        self.assertIn("in use", out)
        self.assertEqual(self.run_("save", "/nowhere", "/nowhere", "--config", self.config)[0], 1)


class Courses(Case):
    """Deleting an ended course (FR-031)."""

    def setUp(self):
        self.path = store_path(self)
        self.open(QUIZ, 1, store=Store(self.path), hold="1min")
        self.addCleanup(lambda: self.store.close())

    def run_(self, *arguments, closed=True):
        if closed:
            self.store.close()
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            status = main([*arguments, "--store", self.path])
        if closed:
            self.store = Store(self.path)
            self.g = Gateway(self.config, self.store)
        return status, out.getvalue()

    def start_with(self, course, at, learner):
        self.ok(self.send("console", "course.start", at, course=course, data={
            "model": {"name": "testModel"}, "people": {"TRAINER": ["T"], "LEARNER": [learner]}}))

    def test_list_and_refusals(self):
        self.assertEqual(self.run_("courses"), (0, "c  RUNNING  testModel version 1\n"))
        for name, why in (("c", "still running"), ("other", "no course")):
            status, out = self.run_("delete-course", name, "--yes")
            self.assertEqual(status, 1)
            self.assertIn(why, out)
        status, out = self.run_("courses", closed=False)                      # the engine has the store open
        self.assertEqual(status, 1)
        self.assertIn("in use", out)
        with contextlib.redirect_stderr(io.StringIO()) as out:
            self.assertEqual(main(["courses", "--store", self.path + "x"]), 1)
        self.assertFalse(os.path.exists(self.path + "x"))

    def test_nothing_is_left(self):
        person = lambda ref, p: self.ok(self.send("lms", "person.link", "09:00:01", data={"person": p, "ref": ref}))
        person("secret-of-L1", "L1"), person("secret-of-L7", "L7"), person("secret-of-T", "T")
        self.start_with("gone", "09:00:02", "L7")
        self.ok(self.send("lms", "work.link", "09:00:03", course="gone", work={"id": "a#1"}, data={"ref": "secret-quiz"}))
        self.ok(self.send("lms", "work.complete", "09:01:00", work={"ref": "secret-quiz"}, actor={"ref": "secret-of-L7"}, data={"outputs": {"v": 314159}}))
        self.ok(self.send("console", "work.complete", "09:02:00", course="gone", work={"id": "z#1"}, actor={"id": "T"}))
        self.g.tick(t("11:00:00"))
        self.assertEqual(self.store.course("gone")["status"], "COMPLETED")
        kept = {a: [e for e in self.g.events(a, 0) if e["course"] != "gone"] for a in self.config.adapters}
        last = {a: self.store.position(a) for a in self.config.adapters}
        status, out = self.run_("delete-course", "gone")
        self.assertEqual((status, "Add --yes" in out, self.store.has_course("gone")), (1, True, True))
        self.assertEqual(self.run_("delete-course", "gone", "--yes")[0], 0)
        for table in ("course", "log", "feed_entry", "work_item", "link", "command", "fragment"):
            column = "name" if table == "course" else "course"
            self.assertEqual(self.store.db.execute(f"SELECT count(*) FROM {table} WHERE {column} = 'gone'").fetchone()[0], 0, table)
        self.store.close()
        for name in os.listdir(os.path.dirname(self.path)):
            data = (pathlib.Path(self.path).parent / name).read_bytes()
            for text in (b"secret-of-L7", b"L7", b"secret-quiz", b"314159"):
                self.assertNotIn(text, data, name)
        self.store = Store(self.path)
        self.g = Gateway(self.config, self.store)
        self.assertEqual((self.store.person("lms", "secret-of-L1"), self.store.person("lms", "secret-of-T")), ("L1", "T"))   # in course c
        self.assertEqual({a: self.g.events(a, 0) for a in self.config.adapters}, kept)
        self.assertEqual({a: self.store.position(a) for a in self.config.adapters}, last)
        self.ok(self.start("gone", "11:00:01"), "REFUSED", "ALREADY_STARTED")
        self.ok(self.send("lms", "work.link", "11:00:02", course="gone", work={"id": "a#1"}, data={"ref": "q"}), "REFUSED", "NOT_STARTED")
        self.ok(self.start("next", "11:00:03"))
        self.assertGreater(self.g.events("lms", 0)[-1]["seq"], last["lms"][0])
        check_store(self, self.store)

    def test_commands_of_no_course_are_erased(self):
        sent = [("lms", "p", "person.link", dict(data={"person": "Zoe", "ref": "ref-of-zoe"})),
                ("console", "s", "course.start", dict(course="course-of-zoe", data={"model": {"name": "testModel"}, "people": {"BOSS": ["Zoe"]}})),
                ("lms", "n", "work.complete", dict(work={"ref": "never-zoe"}, actor={"id": "Zoe"}))]
        for adapter, id, type_, rest in sent:
            self.send(adapter, type_, "09:00:01", id, **rest)
        self.g.tick(t("09:30:00"))
        self.store.db.execute("DELETE FROM person_link")                      # the link itself is meant to stay
        last = self.store.position("lms")[0]
        self.assertIn("never-zoe", str(self.g.events("lms", 0)))
        self.g.events("lms", last)                                            # confirmed
        self.assertEqual(self.g.events("lms", last - 1)[0]["data"]["receipt"], {"command": "n", "status": "REFUSED", "code": "NOT_OPEN"})
        for adapter, id, type_, rest in sent:
            receipt = self.send(adapter, type_, "09:31:00", id, **rest)
            self.assertLessEqual(set(receipt), {"command", "status", "code"})
            self.ok(self.send(adapter, type_, "09:31:00", id, data={}), "REFUSED", "ID_REUSED")
        self.store.close()
        self.assertNotIn(b"zoe", pathlib.Path(self.path).read_bytes().lower())
        self.store = Store(self.path)
        self.g = Gateway(self.config, self.store)


if __name__ == "__main__":
    unittest.main()
