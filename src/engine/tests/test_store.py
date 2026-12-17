"""The store: model versions, and courses with all that belongs to them (data-model.md; FR-018, FR-020 to FR-023)."""
import os
import pathlib
import sqlite3
import stat
import unittest
import unittest.mock

from support import MINIMAL, check_store, store_path
from test_gateway import QUIZ, Case, t
import lpmn_store
from lpmn_gateway import Gateway
from lpmn_store import Store, StoreError, number

AT = "2027-01-11T09:00:00Z"
RULES = "course: main\nroutes: [ { to: console } ]\n"


class Models(unittest.TestCase):
    def setUp(self):
        self.path = store_path(self)
        self.store = self.open()

    def open(self, **options):
        store = Store(self.path, **options)
        self.addCleanup(store.close)
        return store

    def save(self, model=MINIMAL, rules=RULES, by="designer", name="minimal"):
        return self.store.save_model(name, model, rules, AT, by, [])

    def test_versions_are_numbered_without_gaps_for_each_name(self):
        self.assertEqual([self.save(), self.save(MINIMAL + "#2"), self.save(name="other"), self.save(MINIMAL + "#3")],
                         [(1, True), (2, True), (1, True), (3, True)])

    def test_identical_to_the_latest_is_no_new_version(self):
        self.save()
        self.assertEqual(self.save(by="someone"), (1, False))
        self.assertEqual(self.save(rules=RULES + "# changed"), (2, True))

    def test_an_older_text_can_be_saved_again(self):
        self.save(), self.save(MINIMAL + "#2")
        self.assertEqual(self.save(), (3, True))
        self.assertEqual(self.store.model("minimal", 1)["model"], self.store.model("minimal")["model"])

    def test_fetch_gives_the_exact_text(self):
        text = MINIMAL + "# àèì 学习 \r\n\t\n"
        self.save(text)
        found = self.store.model("minimal", 1)
        self.assertEqual((found["model"], found["rules"], found["version"], found["savedAt"], found["savedBy"], found["warnings"]),
                         (text, RULES, 1, AT, "designer", []))
        self.assertIsNone(self.store.model("minimal", 2))
        self.assertIsNone(self.store.model("nope"))

    def test_list(self):
        self.save(), self.save(MINIMAL + "#2", by=None), self.save(name="another")
        self.assertEqual([(m["name"], m["version"], m["savedBy"]) for m in self.store.models()],
                         [("another", 1, "designer"), ("minimal", 1, "designer"), ("minimal", 2, None)])

    def test_a_version_never_changes(self):
        self.save()
        for change in ("UPDATE model_version SET model = 'x'", "DELETE FROM model_version"):
            with self.subTest(change), self.assertRaisesRegex(sqlite3.Error, "never changes"):
                self.store.db.execute(change)

    def test_kept_after_reopening(self):
        self.save()
        self.store.close()
        self.store = self.open()
        self.assertEqual(self.store.model("minimal")["model"], MINIMAL)

    def test_a_changed_byte_is_noticed(self):
        self.save()
        self.store.close()
        data = pathlib.Path(self.path).read_bytes()
        self.assertIn(b"model: minimal", data)
        pathlib.Path(self.path).write_bytes(data.replace(b"performers: [LEARNER]", b"performers: [TRAINER]"))
        self.store = self.open()
        with self.assertRaisesRegex(StoreError, "minimal.*damaged"):
            self.store.model("minimal")


class Courses(unittest.TestCase):
    """State, log, feeds and receipt are stored together or not at all (FR-021)."""

    def setUp(self):
        self.case = Case()
        self.path = store_path(self)
        self.case.open(QUIZ, store=Store(self.path))
        self.addCleanup(lambda: self.case.store.close())
        self.store = self.case.store

    def contents(self):
        tables = [r[0] for r in self.store.db.execute("SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
        return {table: [tuple(r) for r in self.store.db.execute(f'SELECT * FROM "{table}"')] for table in tables}

    def test_the_rules_of_the_data_model_hold_after_every_command(self):
        check_store(self, self.store)
        self.case.hand_in("q", "09:00:01", id="early"), check_store(self, self.store)
        self.case.link("a#1", "q", "09:00:02"), check_store(self, self.store)
        self.case.g.tick(t("10:00:00")), check_store(self, self.store)
        self.case.send("console", "work.complete", "10:01:00", course="c", work={"id": "z#1"}, actor={"id": "T"}), check_store(self, self.store)
        self.case.g.tick(t("12:00:00")), check_store(self, self.store)
        self.assertEqual(self.store.course("c")["status"], "COMPLETED")

    def test_whatever_write_fails_nothing_is_stored(self):
        self.case.link("a#1", "q", "09:00:01")
        before = self.contents()
        for table in ("log", "feed_entry", "work_item", "course", "command"):
            for change in ("INSERT", "UPDATE"):
                self.store.db.execute(f"CREATE TEMP TRIGGER broken BEFORE {change} ON {table} BEGIN SELECT RAISE(ABORT, 'no'); END")
                try:
                    self.case.hand_in("q", "09:00:02", id="x")
                    failed = False
                except StoreError:
                    failed = True
                self.store.db.execute("DROP TRIGGER broken")
                if failed:
                    self.assertEqual(self.contents(), before, (table, change))
                    self.case.g = Gateway(self.case.config, self.store)
                else:                                                        # this kind of write was not needed
                    self.assertIn((table, change), {("work_item", "INSERT"), ("command", "UPDATE"), ("log", "UPDATE"), ("feed_entry", "UPDATE")})
                    self.fail_again()
                    before = self.contents()

    def fail_again(self):
        """The command was accepted: start from a fresh store."""
        self.store.close()
        os.remove(self.path)
        self.case.open(QUIZ, store=Store(self.path))
        self.store = self.case.store
        self.case.link("a#1", "q", "09:00:01")

    def test_a_full_disk_is_an_error_and_not_a_receipt(self):
        pages = self.store.db.execute("PRAGMA page_count").fetchone()[0]
        self.store.db.execute(f"PRAGMA max_page_count = {pages}")
        with self.assertRaisesRegex(StoreError, "full"):
            for n in range(200):
                self.case.start(f"course{n}", "09:00:01")
        self.store.db.execute("PRAGMA max_page_count = 1000000")
        check_store(self, self.store)
        self.case.g = Gateway(self.case.config, self.store)
        self.case.ok(self.case.start("last", "09:00:02"))

    def damage(self, old, new):
        self.store.close()
        file = pathlib.Path(self.path)
        data = file.read_bytes()
        self.assertIn(old, data)
        file.write_bytes(data.replace(old, new))
        return file.read_bytes()

    def test_a_changed_byte_in_a_snapshot_is_noticed(self):
        after = self.damage(b'"status":"RUNNING","now"', b'"status":"RUNNIMG","now"')
        self.store = self.case.store = Store(self.path)
        with self.assertRaisesRegex(StoreError, "course c .*damaged"):
            Gateway(self.case.config, self.store)
        self.store.close()
        self.assertEqual(pathlib.Path(self.path).read_bytes(), after)

    def test_a_broken_file_is_noticed(self):
        self.store.close()
        file = pathlib.Path(self.path)
        data = bytearray(file.read_bytes())
        data[4096:8192] = os.urandom(4096)
        file.write_bytes(data)
        with self.assertRaisesRegex(StoreError, "damaged"):
            Store(self.path)
        self.assertEqual(file.read_bytes(), bytes(data))


class Opening(unittest.TestCase):
    def test_an_older_schema_is_converted(self):
        path = store_path(self)
        Store(path).close()
        db = sqlite3.connect(path)
        db.executescript("ALTER TABLE meta RENAME COLUMN now TO time; UPDATE meta SET schema = 0, time = 5;")
        db.close()
        with unittest.mock.patch.dict(lpmn_store.CONVERSIONS, {0: "ALTER TABLE meta RENAME COLUMN time TO now;"}):
            store = Store(path)
        self.assertEqual((store.db.execute("SELECT schema FROM meta").fetchone()[0], number(store.now)), (1, 5))
        store.close()

    def test_only_the_owner_can_read_it(self):
        path = store_path(self)
        old = os.umask(0)
        try:
            store = Store(path)
            store.save_model("m", "a", "b", AT, None, [])
            for name in os.listdir(os.path.dirname(path)):
                self.assertEqual(stat.S_IMODE(os.stat(os.path.join(os.path.dirname(path), name)).st_mode), 0o600, name)
            store.close()
        finally:
            os.umask(old)

    def test_a_second_opener_is_refused(self):
        path = store_path(self)
        first = Store(path)
        with self.assertRaisesRegex(StoreError, "in use"):
            Store(path)
        first.close()
        Store(path).close()

    def test_an_unknown_schema_is_refused_and_the_file_unchanged(self):
        path = store_path(self)
        Store(path).close()
        db = sqlite3.connect(path)
        db.execute("UPDATE meta SET schema = 999")
        db.commit()
        db.close()
        before = pathlib.Path(path).read_bytes()
        with self.assertRaisesRegex(StoreError, "999"):
            Store(path)
        self.assertEqual(pathlib.Path(path).read_bytes(), before)

    def test_a_file_of_something_else_is_refused_and_unchanged(self):
        for content, why in ((b"holiday photos" * 100, "not a store"), (b'{"gateway":1,"model":"x"}\n', "prototype")):
            with self.subTest(why):
                path = pathlib.Path(store_path(self))
                path.write_bytes(content)
                with self.assertRaisesRegex(StoreError, why):
                    Store(str(path))
                self.assertEqual(path.read_bytes(), content)

    def test_a_database_of_another_program_is_refused(self):
        path = store_path(self)
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE photos (name)")
        db.commit()
        db.close()
        with self.assertRaisesRegex(StoreError, "not a store"):
            Store(path)

    def test_in_memory_for_tests(self):
        store = Store()
        self.assertEqual(store.save_model("m", "a", "b", AT, None, []), (1, True))
        store.close()


if __name__ == "__main__":
    unittest.main()
