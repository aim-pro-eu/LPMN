"""The store of the engine: one SQLite file (specs/001-lpmn-execution-engine/data-model.md).

Only one program at a time may have it open. What a call or a `transaction` wrote is on the disk when
it returns, completely; if it fails, nothing is. Times are whole microseconds since 1970, so that they
can be compared; the times of models, which are only shown, are text.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Tuple

SCHEMA = 1                                    # to be increased with each change of the tables
CONVERSIONS: Dict[int, str] = {}              # schema → the SQL that makes the next one of it
TABLES = """
CREATE TABLE meta (schema INTEGER NOT NULL, now INTEGER) STRICT;
CREATE TABLE model_version (
    name TEXT NOT NULL, version INTEGER NOT NULL, model TEXT NOT NULL, rules TEXT NOT NULL,
    saved_at TEXT NOT NULL, saved_by TEXT, warnings TEXT NOT NULL, checksum TEXT NOT NULL,
    PRIMARY KEY (name, version)) STRICT;
CREATE TRIGGER model_version_update BEFORE UPDATE ON model_version BEGIN SELECT RAISE(ABORT, 'a model version never changes'); END;
CREATE TRIGGER model_version_delete BEFORE DELETE ON model_version BEGIN SELECT RAISE(ABORT, 'a model version never changes'); END;
CREATE TABLE course (
    number INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, model TEXT NOT NULL, version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'COMPLETED', 'FAILED')), now INTEGER NOT NULL, next_wakeup INTEGER,
    wake INTEGER, snapshot TEXT NOT NULL, format INTEGER NOT NULL, checksum TEXT NOT NULL,
    FOREIGN KEY (model, version) REFERENCES model_version) STRICT;
CREATE INDEX course_wake ON course (wake) WHERE wake IS NOT NULL;
CREATE TABLE log (
    course TEXT NOT NULL REFERENCES course (name), number INTEGER NOT NULL, time INTEGER NOT NULL, type TEXT NOT NULL,
    cause TEXT, body TEXT NOT NULL, PRIMARY KEY (course, number)) STRICT;
CREATE TABLE feed (adapter TEXT PRIMARY KEY, last_seq INTEGER NOT NULL, confirmed INTEGER NOT NULL) STRICT;
CREATE TABLE feed_entry (
    adapter TEXT NOT NULL REFERENCES feed, seq INTEGER NOT NULL, course TEXT, number INTEGER, body TEXT,
    PRIMARY KEY (adapter, seq), FOREIGN KEY (course, number) REFERENCES log,
    CHECK ((number IS NULL) <> (body IS NULL))) STRICT;
CREATE INDEX feed_entry_course ON feed_entry (course, number);
CREATE TABLE work_item (
    number INTEGER PRIMARY KEY AUTOINCREMENT, course TEXT NOT NULL REFERENCES course (name), id TEXT NOT NULL,
    activity TEXT NOT NULL, member TEXT, "group" TEXT, kind TEXT NOT NULL, adapter TEXT NOT NULL, hold INTEGER NOT NULL,
    opened_at INTEGER NOT NULL, due_at INTEGER,
    closed_reason TEXT CHECK (closed_reason IN ('COMPLETED', 'TIMED_OUT', 'FAILED', 'CANCELLED')), UNIQUE (course, id)) STRICT;
CREATE TABLE link (
    number INTEGER PRIMARY KEY AUTOINCREMENT, adapter TEXT NOT NULL, ref TEXT NOT NULL, course TEXT NOT NULL, work TEXT NOT NULL,
    moved INTEGER NOT NULL, UNIQUE (adapter, ref), FOREIGN KEY (course, work) REFERENCES work_item (course, id)) STRICT;
CREATE INDEX link_work ON link (course, work);
CREATE TABLE person_link (adapter TEXT NOT NULL, ref TEXT NOT NULL, person TEXT NOT NULL, PRIMARY KEY (adapter, ref)) STRICT;
CREATE INDEX person_link_person ON person_link (person);
CREATE TABLE command (
    number INTEGER PRIMARY KEY AUTOINCREMENT, adapter TEXT NOT NULL, id TEXT NOT NULL, content TEXT, fingerprint TEXT NOT NULL,
    arrived_at INTEGER NOT NULL, applied_at INTEGER NOT NULL, occurred_at INTEGER NOT NULL,
    course TEXT REFERENCES course (name), work TEXT,
    state TEXT NOT NULL CHECK (state IN ('WAITING_FOR_LINK', 'QUEUED', 'FINAL')),
    expiry INTEGER, expiry_code TEXT, expiry_message TEXT, receipt TEXT NOT NULL, UNIQUE (adapter, id)) STRICT;
CREATE INDEX command_course ON command (course);
CREATE INDEX command_held ON command (state, expiry) WHERE state <> 'FINAL';
CREATE TABLE fragment (
    course TEXT NOT NULL REFERENCES course (name), instance TEXT NOT NULL, iteration INTEGER NOT NULL, attempt INTEGER NOT NULL,
    process TEXT NOT NULL, input TEXT NOT NULL, validation TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('DISCARDED', 'BOUND')),
    generator TEXT, agent_id TEXT, created_at TEXT NOT NULL, PRIMARY KEY (course, instance, iteration, attempt)) STRICT;
CREATE TABLE deleted_course (name TEXT PRIMARY KEY, deleted_at INTEGER NOT NULL) STRICT;
"""
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MICRO = timedelta(microseconds=1)


class StoreError(RuntimeError):
    """The store cannot be used."""


def number(t) -> Optional[int]:
    """A time or a duration as it is stored."""
    return None if t is None else (t - EPOCH if isinstance(t, datetime) else t) // MICRO


def moment(n: Optional[int]) -> Optional[datetime]: return None if n is None else EPOCH + n * MICRO


class Store:
    def __init__(self, path: Optional[str] = None):
        """Open or create the store at `path`. Without a path it is in memory and lost at the end."""
        self.path, self._lock = path, None
        if path:
            self._take(path)
        try:
            self.db = sqlite3.connect(path or ":memory:", isolation_level=None, check_same_thread=False)
            self._open()
        except sqlite3.DatabaseError as e:
            self.close()
            raise StoreError(f"{path} is not a store of this engine, or is damaged: {e}") from e
        except BaseException:
            self.close()
            raise

    def _take(self, path: str):
        """Lock the store, by a file beside it: SQLite's own locks would end with each transaction."""
        self._lock = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self._lock)
            self._lock = None
            raise StoreError(f"{path} is in use by another program") from None
        os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))                   # it holds learners' work
        with open(path, "rb") as f:
            start = f.read(16)
        if start and start != b"SQLite format 3\0":
            os.close(self._lock)
            self._lock = None
            what = "made by the prototype, whose stores cannot be converted" if start.startswith(b'{"gateway"') else "not a store"
            raise StoreError(f"{path} is {what}; the file is unchanged")

    def _open(self):
        self.db.row_factory = sqlite3.Row
        tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
        if tables and "meta" not in tables:
            raise StoreError(f"{self.path} is not a store of this engine; the file is unchanged")
        steps = []
        if tables:
            damage = [r[0] for r in self.db.execute("PRAGMA integrity_check")]
            if damage != ["ok"]:
                raise StoreError(f"{self.path} is damaged: {damage[0]}; the file is unchanged")
            schema = self.db.execute("SELECT schema FROM meta").fetchone()[0]
            while schema in CONVERSIONS:
                steps.append(CONVERSIONS[schema])
                schema += 1
            if schema != SCHEMA:
                raise StoreError(f"{self.path} has schema {schema}, and this engine knows {SCHEMA}; the file is unchanged")
        else:
            steps = [TABLES, "INSERT INTO meta VALUES (0, NULL);"]
        for setting in ("journal_mode = WAL", "synchronous = FULL", "fullfsync = ON", "secure_delete = ON", "foreign_keys = ON"):
            self.db.execute("PRAGMA " + setting)
        if steps:
            self.db.executescript(f"BEGIN; {' '.join(steps)} UPDATE meta SET schema = {SCHEMA}; COMMIT;")

    def close(self):
        if getattr(self, "db", None):
            self.db.close()
        if self._lock is not None:
            os.close(self._lock)
            self._lock = None

    @contextlib.contextmanager
    def transaction(self):
        """All that is written inside is stored together, or not at all."""
        try:
            self.db.execute("BEGIN IMMEDIATE")
            yield
            self.db.execute("COMMIT")
        except BaseException as e:
            if self.db.in_transaction:                                           # a failed COMMIT may have ended it
                self.db.execute("ROLLBACK")
            if isinstance(e, sqlite3.Error):
                raise StoreError(f"the store cannot be written: {e}") from e
            raise

    @property
    def now(self) -> Optional[datetime]: return moment(self._one("SELECT now FROM meta")["now"])

    @now.setter
    def now(self, t: datetime): self.db.execute("UPDATE meta SET now = ?", (number(t),))

    def _one(self, query: str, *values) -> Optional[sqlite3.Row]: return self.db.execute(query, values).fetchone()

    def _insert(self, table: str, row: dict, instead: str = ""):
        """`instead`: the columns by which a row that is there already is recognised, and replaced."""
        names = ", ".join(f'"{k}"' for k in row)
        change = f" ON CONFLICT ({instead}) DO UPDATE SET " + ", ".join(f'"{k}" = excluded."{k}"' for k in row) if instead else ""
        self.db.execute(f"INSERT INTO {table} ({names}) VALUES ({', '.join('?' * len(row))}){change}", tuple(row.values()))

    # -- models

    def save_model(self, name: str, model: str, rules: str, at: str, by: Optional[str], warnings: List[dict]) -> Tuple[int, bool]:
        """The version of these texts, and whether it is new: the same as the latest is no new version."""
        latest = self.model(name)
        if latest and (latest["model"], latest["rules"]) == (model, rules):
            return latest["version"], False
        version = latest["version"] + 1 if latest else 1
        self.db.execute("INSERT INTO model_version VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (name, version, model, rules, at, by, json.dumps(warnings), _checksum(model, rules)))
        return version, True

    def models(self) -> List[dict]:
        """Every version of every model, without the texts."""
        return [{"name": r["name"], "version": r["version"], "savedAt": r["saved_at"], "savedBy": r["saved_by"]}
                for r in self.db.execute("SELECT name, version, saved_at, saved_by FROM model_version ORDER BY name, version")]

    def model(self, name: str, version: Optional[int] = None) -> Optional[dict]:
        """One version, or the latest."""
        r = self.db.execute("SELECT * FROM model_version WHERE name = ? AND version = coalesce(?, "
                            "(SELECT max(version) FROM model_version WHERE name = ?))", (name, version, name)).fetchone()
        if r is None:
            return None
        if r["checksum"] != _checksum(r["model"], r["rules"]):
            raise StoreError(f"version {r['version']} of the model {name} is damaged")
        return {"name": name, "version": r["version"], "model": r["model"], "rules": r["rules"], "savedAt": r["saved_at"],
                "savedBy": r["saved_by"], "warnings": json.loads(r["warnings"])}

    # -- courses

    def save_course(self, name: str, model: str, version: int, status: str, now: datetime, next_wakeup: Optional[datetime],
                    wake: Optional[datetime], snapshot: dict):
        """`wake` is when the gateway must wake the course: its next deadline, after the grace for it."""
        text = json.dumps(snapshot, separators=(",", ":"), allow_nan=False)
        self._insert("course", {"name": name, "model": model, "version": version, "status": status, "now": number(now),
                                "next_wakeup": number(next_wakeup), "wake": number(wake), "snapshot": text,
                                "format": snapshot["format"], "checksum": _checksum(name, model, str(version), status, text)}, "name")

    def course(self, name: str) -> Optional[dict]:
        """A course with its state."""
        r = self._one("SELECT * FROM course WHERE name = ?", name)
        if r is None:
            return None
        if r["checksum"] != _checksum(r["name"], r["model"], str(r["version"]), r["status"], r["snapshot"]):
            raise StoreError(f"the course {name} is damaged")
        return {**dict(r), "now": moment(r["now"]), "snapshot": json.loads(r["snapshot"])}

    def courses(self, status: Optional[str] = None) -> List[dict]:
        """Name, model, version, status and time of each, in the order in which they started."""
        return [{**dict(r), "now": moment(r["now"])} for r in self.db.execute(
            "SELECT name, model, version, status, now FROM course WHERE ? IS NULL OR status = ? ORDER BY number", (status, status))]

    def has_course(self, name: str) -> bool: return bool(self._one("SELECT 1 FROM course WHERE name = ?", name))

    def is_taken(self, name: str) -> bool:
        """Whether there is, or was, a course with this name."""
        return bool(self._one("SELECT 1 FROM course WHERE name = ? UNION SELECT 1 FROM deleted_course WHERE name = ?", name, name))

    def wakes(self) -> Iterable[Tuple[datetime, str]]:
        """When each course must be woken, the first one first."""
        return [(moment(r["wake"]), r["name"]) for r in self.db.execute(
            "SELECT wake, name FROM course WHERE wake IS NOT NULL ORDER BY wake, number")]

    def set_wake(self, name: str, wake: Optional[datetime]):
        self.db.execute("UPDATE course SET wake = ? WHERE name = ?", (number(wake), name))

    def delete_course(self, name: str, at: datetime):
        """Remove an ended course with all its data, and the links to people who are in no other course.
        Only the name is kept, so that it is never used again."""
        c = self.course(name)
        if not c:
            raise StoreError(f"there is no course {name}")
        if c["status"] == "RUNNING":
            raise StoreError(f"the course {name} is still running")
        with self.transaction():
            for table in ("feed_entry", "link", "command", "work_item", "log", "fragment"):
                self.db.execute(f"DELETE FROM {table} WHERE course = ?", (name,))
            self.db.execute("DELETE FROM course WHERE name = ?", (name,))
            self.db.execute("DELETE FROM person_link WHERE person IN (SELECT value FROM json_each(?)) AND person NOT IN "
                            "(SELECT key FROM course, json_each(snapshot, '$.humans'))", (json.dumps(list(c["snapshot"]["humans"])),))
            self._insert("deleted_course", {"name": name, "deleted_at": number(at)})
        self.db.execute("VACUUM")                                                # nothing is left in free space
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    # -- generated fragments

    def add_fragment(self, course: str, f: dict):
        """A generated process with the state its generator was given and its validation report, refused or not."""
        self._insert("fragment", {"course": course, **{k: f[k] for k in ("instance", "iteration", "attempt", "status", "generator")},
                                  **{k: json.dumps(f[k], separators=(",", ":")) for k in ("process", "input", "validation")},
                                  "agent_id": f["agentId"], "created_at": f["createdAt"]})

    def fragments(self, course: str) -> List[dict]:
        """In the order in which they came."""
        return [{"instance": r["instance"], "iteration": r["iteration"], "attempt": r["attempt"],
                 **{k: json.loads(r[k]) for k in ("process", "input", "validation")}, "status": r["status"], "generator": r["generator"],
                 "agentId": r["agent_id"], "createdAt": r["created_at"]}
                for r in self.db.execute("SELECT * FROM fragment WHERE course = ? ORDER BY rowid", (course,))]

    # -- log and feeds

    def add_log(self, course: str, n: int, time: datetime, type_: str, cause: Optional[str], body: dict):
        self._insert("log", {"course": course, "number": n, "time": number(time), "type": type_, "cause": cause,
                             "body": json.dumps(body, separators=(",", ":"))})

    def log(self, course: str) -> List[dict]:
        return [json.loads(r["body"]) for r in self.db.execute("SELECT body FROM log WHERE course = ? ORDER BY number", (course,))]

    def add_to_feed(self, adapter: str, course: Optional[str], n: Optional[int] = None, body: Optional[dict] = None):
        """Entry `n` of the log of the course, or a message of its own."""
        self.db.execute("INSERT INTO feed VALUES (?, 1, 0) ON CONFLICT DO UPDATE SET last_seq = last_seq + 1", (adapter,))
        self._insert("feed_entry", {"adapter": adapter, "seq": self.position(adapter)[0], "course": course, "number": n,
                                    "body": None if body is None else json.dumps(body, separators=(",", ":"))})

    def position(self, adapter: str) -> Tuple[int, int]:
        """The number of the last entry of a feed, and of the last that is confirmed."""
        r = self._one("SELECT last_seq, confirmed FROM feed WHERE adapter = ?", adapter)
        return (r["last_seq"], r["confirmed"]) if r else (0, 0)

    def feed(self, adapter: str, after: int, limit: Optional[int] = None) -> List[dict]:
        return [{"seq": r["seq"], **json.loads(r["body"])} for r in self.db.execute(
            "SELECT f.seq, coalesce(f.body, l.body) AS body FROM feed_entry f LEFT JOIN log l USING (course, number) "
            "WHERE adapter = ? AND seq > ? ORDER BY seq LIMIT ?", (adapter, after, -1 if limit is None else limit))]

    def confirm(self, adapter: str, seq: int):
        """What the adapter has seen of commands of no course is reduced, as their receipts are."""
        for r in self.db.execute("SELECT seq, body FROM feed_entry WHERE adapter = ? AND seq > ? AND seq <= ? AND course IS NULL",
                                 (adapter, self.position(adapter)[1], seq)).fetchall():
            body = json.loads(r["body"])
            body["data"]["receipt"] = reduced(body["data"]["receipt"])
            self.db.execute("UPDATE feed_entry SET body = ? WHERE adapter = ? AND seq = ?", (json.dumps(body), adapter, r["seq"]))
        self.db.execute("UPDATE feed SET confirmed = ? WHERE adapter = ?", (seq, adapter))

    # -- work items and links

    def open_work(self, item: dict): self._insert("work_item", {**item, **{k: number(item[k]) for k in ("hold", "opened_at", "due_at")}})

    def close_work(self, course: str, id: str, reason: str):
        self.db.execute("UPDATE work_item SET closed_reason = ? WHERE course = ? AND id = ?", (reason, course, id))

    def work(self, course: str, id: str) -> Optional[dict]: return self._work("course = ? AND id = ?", course, id)

    def successor(self, old: dict, occurred: datetime) -> bool:
        """Whether a newer attempt at this work is open that has no link yet."""
        return bool(self._one(
            'SELECT 1 FROM work_item w WHERE course = ? AND activity = ? AND member IS ? AND "group" IS ? AND adapter = ? AND number > ? '
            "AND closed_reason IS NULL AND opened_at <= ? AND NOT EXISTS (SELECT 1 FROM link WHERE course = w.course AND work = w.id)",
            old["course"], old["activity"], old["member"], old["group"], old["adapter"], old["number"], number(occurred)))

    def due(self, course: str, at: datetime) -> List[str]:
        """The adapters with open work that ends at this time."""
        return [r["adapter"] for r in self.db.execute(
            "SELECT DISTINCT adapter FROM work_item WHERE course = ? AND due_at = ? AND closed_reason IS NULL", (course, number(at)))]

    def _work(self, condition: str, *values) -> Optional[dict]:
        r = self._one(f"SELECT * FROM work_item WHERE {condition}", *values)
        return r and {**dict(r), "hold": r["hold"] * MICRO, "opened_at": moment(r["opened_at"]), "due_at": moment(r["due_at"])}

    def link(self, adapter: str, ref: str) -> Optional[sqlite3.Row]:
        return self._one("SELECT course, work, moved FROM link WHERE adapter = ? AND ref = ?", adapter, ref)

    def refs(self, course: str, work: str) -> List[str]:
        return [r["ref"] for r in self.db.execute("SELECT ref FROM link WHERE course = ? AND work = ? ORDER BY number", (course, work))]

    def set_link(self, adapter: str, ref: str, course: str, work: str):
        moved = self.db.execute("DELETE FROM link WHERE adapter = ? AND ref = ?", (adapter, ref)).rowcount
        self._insert("link", {"adapter": adapter, "ref": ref, "course": course, "work": work, "moved": moved})

    def person(self, adapter: str, ref: str) -> Optional[str]:
        r = self._one("SELECT person FROM person_link WHERE adapter = ? AND ref = ?", adapter, ref)
        return r and r["person"]

    def people_refs(self, adapter: str, people: Iterable[str]) -> Dict[str, str]:
        people = list(people)
        return {r["person"]: r["ref"] for r in self.db.execute(
            f"SELECT person, ref FROM person_link WHERE adapter = ? AND person IN ({', '.join('?' * len(people))}) ORDER BY rowid",
            (adapter, *people))}

    def link_person(self, adapter: str, ref: str, person: str):
        self._insert("person_link", {"adapter": adapter, "ref": ref, "person": person})

    # -- commands

    def save_command(self, row: dict):
        times = {k: number(row[k]) for k in ("arrived_at", "applied_at", "occurred_at", "expiry")}
        self._insert("command", {**row, **times, "receipt": json.dumps(row["receipt"]),
                                 "content": None if row["content"] is None else json.dumps(row["content"])}, "adapter, id")

    def command(self, adapter: str, id: str) -> Optional[dict]: return next(iter(self._commands("adapter = ? AND id = ?", adapter, id)), None)

    def waiting(self, adapter: str) -> List[dict]:
        """The commands that wait for a link, in order of arrival."""
        return self._commands("state = 'WAITING_FOR_LINK' AND adapter = ? ORDER BY number", adapter)

    def expiring(self) -> Optional[dict]:
        """The command that waits for a link and expires first."""
        return next(iter(self._commands("state = 'WAITING_FOR_LINK' ORDER BY expiry, number LIMIT 1")), None)

    def queued(self, course: str) -> List[dict]:
        return self._commands("state = 'QUEUED' AND course = ? ORDER BY applied_at, number", course)

    def _commands(self, condition: str, *values) -> List[dict]:
        return [{**{k: r[k] for k in r.keys() if k != "number"}, "content": r["content"] and json.loads(r["content"]),
                 "receipt": json.loads(r["receipt"]), **{k: moment(r[k]) for k in ("arrived_at", "applied_at", "occurred_at", "expiry")}}
                for r in self.db.execute(f"SELECT * FROM command WHERE {condition}", values)]


def reduced(receipt: dict) -> dict:
    """What is kept of the receipt of a command that belongs to no course."""
    return {k: receipt[k] for k in ("command", "status", "code") if k in receipt}


def fingerprint(content: dict) -> str:
    """The same for the same content, whatever the order of its keys."""
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _checksum(*texts: str) -> str:
    """SHA-256 of the texts, each with its length so that nothing can move from one to the next."""
    h = hashlib.sha256()
    for t in texts:
        data = t.encode()
        h.update(f"{len(data)}:".encode() + data)
    return h.hexdigest()
