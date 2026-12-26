"""The examples of the guides run as they are printed, and give the values that the guides show (spec 004, FR-021).

A block whose first line is a comment with a file name is that file, for the blocks and programs after it. The other
Python blocks of a document are one program. `# →` has the value of the expression before it. An `http` block is a
request and the parts of its answer that matter.
"""
import ast
import contextlib
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import warnings

from support import ROOT, TESTS, serving
from lpmn_client import connect
from lpmn_config import EngineConfig
from lpmn_gateway import Gateway
from lpmn_store import Store

DOCS = ROOT / "docs"
BLOCK = re.compile(r"^```(\w+)\n(.*?)^```$", re.S | re.M)
FILE_NAME = re.compile(r"# (\w+\.(?:py|yaml))$")
VALUE = re.compile(r"\s*# → (.*)")


class Block:
    def __init__(self, document: str, language: str, code: str, line: int):
        self.document, self.language, self.code, self.line = document, language, code, line       # of its first line
        named = FILE_NAME.match(code.split("\n", 1)[0])
        self.file = named and named[1]


def blocks(path: pathlib.Path):
    text = path.read_text()
    return [Block(path.name, m[1], m[2], text.count("\n", 0, m.start()) + 2) for m in BLOCK.finditer(text)]


def write_files(found, folder: str):
    for b in found:
        if b.file:
            (pathlib.Path(folder) / b.file).write_text(b.code)


def run(block: Block, names: dict):
    """Run the block, and compare the values it shows. An error names the document and the line."""
    lines, shown = block.code.split("\n"), 0
    for statement in ast.parse(block.code).body:
        where, end = f"{block.document}, line {block.line + statement.lineno - 1}", statement.end_lineno
        ast.increment_lineno(statement, block.line - 1)
        after = lines[end - 1].encode()[statement.end_col_offset:].decode()
        value = VALUE.match(after) or VALUE.match(lines[end] if end < len(lines) else "")
        try:
            if isinstance(statement, ast.Expr):
                found = eval(compile(ast.Expression(statement.value), block.document, "eval"), names)
            else:
                exec(compile(ast.Module([statement], []), block.document, "exec"), names)
        except Exception as e:
            raise AssertionError(f"{where}: {type(e).__name__}: {e}") from e
        if value and isinstance(statement, ast.Expr):
            shown += 1
            if repr(found) != value[1]:
                raise AssertionError(f"{where}: `{ast.unparse(statement)}` is {found!r}, not {value[1]}")
    if shown != block.code.count("# → "):
        raise AssertionError(f"{block.document}, block at line {block.line}: a value is shown that belongs to no expression")


def run_document(path: pathlib.Path):
    """All Python blocks of a document, in a folder with its files."""
    found, names, modules = blocks(path), {"__name__": "guide"}, set(sys.modules)
    with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder), contextlib.redirect_stdout(None), \
            warnings.catch_warnings(action="ignore", category=ResourceWarning):     # `open(...).read()` is clear enough in a guide
        write_files(found, folder)
        sys.path.insert(0, folder)
        try:
            for b in found:
                if b.language == "python" and not b.file:
                    run(b, names)
        finally:
            sys.path.remove(folder)
            for b in found:
                if b.file and b.file[:-3] not in modules:
                    sys.modules.pop(b.file[:-3], None)


class Reported(unittest.TestCase):
    """What is wrong in a guide is found (SC-006)."""

    def check(self, code, *expected):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / "guide.md"
            path.write_text("# A guide\n\nText.\n\n" + code)
            if not expected:
                return run_document(path)
            with self.assertRaises(AssertionError) as e:
                run_document(path)
            for part in expected:
                self.assertIn(part, str(e.exception))

    def test_right(self):
        self.check("```python\n# helper.py\ndef two(): return 2\n```\n```yaml\n# data.yaml\na: 1\n```\n"
                   "```python\nfrom helper import two\ntwo()    # → 2\n[two(),\n two()]\n# → [2, 2]\nlen(open('data.yaml').readlines())  # → 2\n```\n")

    def test_a_wrong_value(self):
        self.check("```python\nx = 1\nx + 1          # → 3\n```\n", "guide.md, line 7", "`x + 1` is 2, not 3")

    def test_an_error(self):
        self.check("```python\nx = 1\n```\n\n```python\n\nx.nothing()\n```\n", "guide.md, line 11", "AttributeError")

    def test_a_value_of_nothing(self):
        self.check("```python\nx = 1          # → 1\n```\n", "guide.md, block at line 6", "belongs to no expression")


def code_lines(code: str) -> int:
    """Without comments and blank lines."""
    return sum(bool(line.strip()) and not line.strip().startswith("#") for line in code.split("\n"))


class Guides(unittest.TestCase):
    def test_library(self): run_document(DOCS / "lpmn-engine-library.md")

    def test_internals(self): run_document(DOCS / "lpmn-engine-internals.md")

    def test_adapters(self): run_document(DOCS / "lpmn-adapters.md")

    def test_the_first_local_program_is_short(self):
        """SC-002."""
        first = next(b for b in blocks(DOCS / "lpmn-engine-library.md") if b.language == "python")
        self.assertIn("LocalEngine(", first.code)
        self.assertIn("'COMPLETED'", first.code)
        self.assertLessEqual(code_lines(first.code), 20)

    def test_the_grader_is_short(self):
        """SC-001."""
        grader = next(b for b in blocks(DOCS / "lpmn-adapters.md") if b.file == "grader.py")
        self.assertLessEqual(code_lines(grader.code), 15)


class Adapters(unittest.TestCase):
    """The adapters guide against a server."""
    ADDRESS = "http://127.0.0.1:8731"                                        # the one in the guide

    def setUp(self):
        self.found = blocks(DOCS / "lpmn-adapters.md")
        text = {b.file: b.code for b in self.found if b.file}
        self.gateway = Gateway(EngineConfig(text["engine.yaml"]), Store())
        self.addCleanup(self.gateway.close)
        self.address = serving(self, self.gateway)
        self.console = self.client("trainer-console")
        self.console.save_model(text["essay.yaml"], text["rules.yaml"])

    def client(self, adapter): return connect(self.address, f"token-of-{adapter}")

    def test_its_programs_play_a_course(self):
        with tempfile.TemporaryDirectory() as folder:
            write_files(self.found, folder)
            for path in pathlib.Path(folder).glob("*.py"):
                path.write_text(path.read_text().replace(self.ADDRESS, self.address))
            tokens = {a: f"token-of-{a}" for a in self.gateway.config.adapters}
            (pathlib.Path(folder) / "courses.db.tokens.json").write_text(json.dumps(tokens))

            def program(*args, adapter=""):
                environment = {**os.environ, "PYTHONPATH": str(TESTS.parent), "LPMN_TOKEN": tokens.get(adapter, "")}
                return subprocess.Popen([sys.executable, *args], cwd=folder, env=environment, text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            running = {}
            try:                                                             # in the order of the guide
                self.assertIn("ACCEPTED", program("start_course.py", "essays-1").communicate(timeout=30)[0])
                running["grader.py"] = program("grader.py", adapter="essay-grader")
                running["run_lms.py"] = program("run_lms.py", adapter="campus-lms")
                running["records.py"] = program("records.py", adapter="records")
                self.wait(lambda: self.console.course("essays-1")["status"] == "COMPLETED", running)
                facts = self.client("records")
                self.wait(lambda: not facts.events(limit=1), running)        # the program has confirmed them all
            finally:
                for p in running.values():
                    p.kill()
                    p.wait()
                    p.stdout.close()
            members = self.console.course("essays-1")["state"]["members"]
            self.assertEqual((members["L1"]["score"], members["L2"]["score"]), (0.8, 0.8))
            with contextlib.closing(sqlite3.connect(folder + "/records.db")) as db:
                kept = [r[0] for r in db.execute("SELECT type FROM fact ORDER BY seq")]
            self.assertEqual((kept[0], kept[-1], kept.count("artifact.produced")), ("course.started", "course.ended", 2))

    def wait(self, reached, programs, seconds=60):
        end = time.monotonic() + seconds
        while not reached():
            if time.monotonic() > end or any(p.poll() is not None for p in programs.values()):
                self.fail("the course does not go on" + "".join(self.report(*p) for p in programs.items()))
            time.sleep(0.1)

    def report(self, name, process) -> str:
        """Where the program is in the guide, and what it has printed."""
        block = next(b for b in self.found if b.file == name)
        process.kill()
        return f"\n{block.document}, line {block.line}, {name}: {process.communicate()[0] or 'printed nothing'}"

    def test_the_messages(self):
        """§7: each request gets the answer that is printed, which may leave out keys."""
        self.console.start("essays-1", "essayCourse", {"TRAINER": ["T"], "LEARNER": ["L1"]})
        lms = self.client("campus-lms")
        lms.work()[0].complete({"text": {"words": 90, "content": "urn:store:9001"}}, by="L1")
        messages = [b for b in self.found if b.language == "http"]
        self.assertEqual(len(messages), 5)
        for b in messages:
            request, answer = b.code.split("\n\n", 1)
            line, _, body = request.partition("\n")
            method, path = line.split()
            status, _, expected = answer.partition("\n")
            r = urllib.request.Request(self.address + path, body.encode() or None, {
                "Authorization": "Bearer token-of-essay-grader", "Content-Type": "application/json"}, method=method)
            with self.subTest(document=b.document, line=b.line), urllib.request.urlopen(r) as got:
                self.assertEqual(got.status, int(status))
                self.check_parts(json.load(got), json.loads(expected))

    def check_parts(self, found, expected, where="the answer"):
        if isinstance(expected, dict):
            self.assertIsInstance(found, dict, where)
            for key, value in expected.items():
                self.assertIn(key, found, where)
                self.check_parts(found[key], value, f"{where}.{key}")
        elif isinstance(expected, list):
            self.assertEqual(len(found), len(expected), where)
            for n, (f, e) in enumerate(zip(found, expected)):
                self.check_parts(f, e, f"{where}[{n}]")
        else:
            self.assertEqual(found, expected, where)


if __name__ == "__main__":
    unittest.main()
