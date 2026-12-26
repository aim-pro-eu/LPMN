"""A client for adapters: programs that connect a system to an LPMN engine (docs/lpmn-api.md).

    from lpmn_client import connect

    def grade(work):
        return {"mark": my_grader(work.uses[0]["content"])}

    connect("http://127.0.0.1:8731", token).serve(grade, "AGENT")

It needs only the standard library, so this file can be copied to where the adapter runs. It is not
normative: the messages and their rules are those of the API document, whose names it keeps.

A `Client` has all the behaviour. Below it is a connection with two operations, `submit(command)` and
`query(path, parameters)`, which either give an answer or raise `RequestError` or `Unavailable`.
"""
from __future__ import annotations

import copy
import http.client
import json
import logging
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
from urllib.parse import quote, urlencode, urlsplit

PAUSES = (0.5, 1, 2, 4, 8)                                                   # seconds between attempts; the last one is repeated
TIMEOUT = 30
BATCH = 100                                                                  # events asked for at once
NO_ANSWER = (502, 503, 504)                                                  # 502 and 504: from a server in front of the engine
SERVED = ("AGENT", "SERVICE", "GENERATE")
CORRECTABLE = ("INCOMPLETE", "INVALID_VALUE", "INVALID_FRAGMENT")
# what the keys of a work item are if they do not apply (§3); events stored by older engines lack some
EMPTY = {"member": None, "group": None, "dueAt": None, "performers": {}, "people": {}, "refs": [], "uses": [], "resources": [],
         "agents": [], "capabilities": {}, "completeBy": [], "contributeBy": [], "doneBy": [], "outputs": {}, "service": None,
         "input": None, "state": None}
log = logging.getLogger("lpmn.client")


# ---------------------------------------------------------------------------------------- answers

class Receipt(dict):
    """The answer to a command that was accepted, or held: then it is safe with the gateway, and its final
    receipt, which may be a refusal, comes later in the event `command.settled`."""

    @property
    def held(self) -> bool: return self["status"] == "HELD"


class Refused(Exception):
    """The engine refused the command, and nothing changed. What helps depends on `code` (docs/lpmn-api.md §4)."""

    def __init__(self, receipt: dict):
        self.receipt, self.code = receipt, receipt["code"]
        self.message, self.details = receipt.get("message", ""), receipt.get("details", {})
        super().__init__(f"{self.code}: {self.message}")

    @property
    def ended(self) -> bool:
        """The work or its course is over, so there is nothing left to do."""
        return self.code in ("CLOSED", "COURSE_ENDED")


class RequestError(Exception):
    """The request itself is wrong, such as its token or a parameter. Sending it again does not help."""

    def __init__(self, status: int, message: str, code: Optional[str] = None):
        super().__init__(f"{status}: {message}")
        self.status, self.code = status, code


class Unavailable(Exception):
    """There was no answer. A command may have arrived all the same: send it again with the same id, `command_id`."""

    def __init__(self, message: str, command_id: Optional[str] = None):
        super().__init__(message)
        self.command_id = command_id


class CannotDo(Exception):
    """Raised by a function that is served: the work cannot be done, and trying again would not help.
    Both texts are kept in the log of the course."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.message = code, message


# ---------------------------------------------------------------------------------------- connection

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The standard library would send the token on to the new address."""

    def redirect_request(self, *args): return None


class HttpConnection:
    """The transport binding of docs/lpmn-api.md §9."""

    def __init__(self, url: str, token: str, attempts: int = 6):
        if urlsplit(url).scheme not in ("http", "https"):
            raise ValueError(f"{url!r} is not an address that begins with http:// or https://")
        if not token or not token.isascii() or not token.isprintable():
            raise ValueError("the token is empty, or has characters such as the end of a line")
        if attempts < 1:
            raise ValueError("there is at least 1 attempt")
        self._url, self._attempts = url.rstrip("/"), attempts
        self._headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        self._opener = urllib.request.build_opener(_NoRedirect)

    def submit(self, command: dict) -> dict:
        """The receipt. The same bytes are sent each time, so the command counts once."""
        return self._ask("/commands", json.dumps(command, allow_nan=False).encode(), command["id"])

    def query(self, path: Tuple[str, ...], parameters: Dict[str, Any]) -> Any:
        given = {k: v for k, v in parameters.items() if v is not None}
        return self._ask("/" + "/".join(quote(p, safe="") for p in path) + ("?" + urlencode(given) if given else ""))

    def _ask(self, path: str, body: Optional[bytes] = None, command_id: Optional[str] = None) -> Any:
        for n in range(self._attempts):
            if n:
                time.sleep(PAUSES[min(n, len(PAUSES)) - 1])
            try:
                with self._opener.open(urllib.request.Request(self._url + path, body, self._headers), timeout=TIMEOUT) as answer:
                    status, text = answer.status, answer.read()
            except urllib.error.HTTPError as e:
                with e:
                    if e.code not in NO_ANSWER:
                        raise _request_error(e) from None
                    problem = f"status {e.code}"
            except (OSError, http.client.HTTPException) as e:
                problem = str(e) or type(e).__name__
            else:
                try:
                    return json.loads(text)
                except ValueError:
                    raise RequestError(status, "the answer is not JSON, so this is not the address of an engine") from None
        raise Unavailable(f"no answer from {self._url} after {self._attempts} attempts: {problem}", command_id)


def _request_error(e: urllib.error.HTTPError) -> RequestError:
    try:
        said = json.loads(e.read())
        return RequestError(e.code, said["error"], said.get("code"))
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError):
        return RequestError(e.code, str(e.reason))


# ---------------------------------------------------------------------------------------- names

class Ref(str):
    """The adapter's own name of a person, such as an account id, where an LPMN id could stand (§5)."""


def _name(value: str) -> dict: return {"ref" if isinstance(value, Ref) else "id": str(value)}


def _moment(value: Union[str, datetime, None]) -> Optional[str]:
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is None:
        raise ValueError("occurred_at needs a time zone")
    return value.isoformat()


def _given(**parts) -> dict:
    """The parts that were given a value."""
    return {k: v for k, v in parts.items() if v is not None}


# ---------------------------------------------------------------------------------------- work

class Work:
    """A work item with the ways to answer it. The keys of the item (§3) are attributes, such as `work.uses`.

    `by` is who did it: an LPMN id, or a `Ref`. Work of one agent profile, services and generators need none.
    `id` is the id of the event in the other system, and `occurred_at` when it happened there.
    """

    def __init__(self, client: Optional["Client"], item: Optional[dict], course: Optional[str] = None, name: Optional[dict] = None):
        """Without an item, only the name of the work is known: a reference, or a course and an id."""
        self._client, self.item = client, item
        self._target = {"course": item.get("course"), "work": {"id": item.get("id")}} if item is not None else _given(course=course, work=name)
        self.refusal: Optional[Refused] = None                               # why outputs were refused, while serving

    def __getattr__(self, key: str) -> Any:
        """Only for what is not found otherwise."""
        item, target = self.__dict__.get("item"), self.__dict__.get("_target", {})
        if item is None:
            known = {**target.get("work", {}), **_given(course=target.get("course"))}
        else:
            known = item if key in item else copy.deepcopy(EMPTY)
        if key not in known:
            raise AttributeError(f"this work has no {key!r}" + (": only its name is known" if item is None else ""))
        return known[key]

    def __repr__(self) -> str: return f"Work({self._target})"

    def complete(self, outputs: Optional[dict] = None, by: Optional[str] = None, agent: Optional[str] = None,
                 id: Optional[str] = None, occurred_at: Union[str, datetime, None] = None) -> Receipt:
        """Hand in the outputs that are left, and say that it is done."""
        return self._client.send("work.complete", id, **self._answer(_given(outputs=outputs), by, agent, occurred_at))

    def contribute(self, outputs: dict, by: Optional[str] = None, agent: Optional[str] = None,
                   id: Optional[str] = None, occurred_at: Union[str, datetime, None] = None) -> Receipt:
        """Hand in some outputs. The work stays open."""
        return self._client.send("work.contribute", id, **self._answer({"outputs": outputs}, by, agent, occurred_at))

    def fail(self, code: str, message: str = "", by: Optional[str] = None, agent: Optional[str] = None,
             id: Optional[str] = None, occurred_at: Union[str, datetime, None] = None) -> Receipt:
        """It cannot be done. The `onError` of the activity runs at once."""
        return self._client.send("work.fail", id, **self._answer({"code": code, "message": message}, by, agent, occurred_at))

    def link(self, ref: str, id: Optional[str] = None) -> Receipt:
        """Name this work `ref` from now on, for this adapter (§5)."""
        return self._client.send("work.link", id, **self._target, data={"ref": ref})

    def _answer(self, data: dict, by: Optional[str], agent: Optional[str], occurred_at=None) -> dict:
        return _given(**self._target, actor=None if by is None else _name(by), agent=agent, occurredAt=_moment(occurred_at), data=data)


class WorkList(List[Work]):
    """Open work, and the position `seq` in the adapter's feed at which this was so."""

    def __init__(self, work, seq: int):
        super().__init__(work)
        self.seq = seq


class Event(dict):
    """An event of the feed (§6)."""

    def __init__(self, client: "Client", event: dict):
        super().__init__(event)
        self._client = client

    @property
    def work(self) -> Optional[Work]:
        """The work of `work.opened`, with its item, and of `work.updated` and `work.closed`, by its id."""
        if self["type"] == "work.opened":
            return Work(self._client, self["data"]["work"])
        if self["type"] in ("work.updated", "work.closed"):
            return self._client.by_id(self["course"], self["data"]["work"])
        return None

    @property
    def receipt(self) -> Optional[Receipt]:
        """The final receipt of a command that was held."""
        return Receipt(self["data"]["receipt"]) if self["type"] == "command.settled" else None


Handler = Union[Callable[[Event], Any], Dict[str, Callable[[Event], Any]]]


# ---------------------------------------------------------------------------------------- client

class _Answer:
    """An answer to served work that is on its way: held, or perhaps lost."""

    def __init__(self, work: Work, tries: int, command: dict):
        self.work, self.tries, self.command = work, tries, command


class Client:
    """One adapter. A method that sends a command returns its `Receipt`, or raises `Refused`, `RequestError` or
    `Unavailable`; it takes as `id` that of the event in the other system, and otherwise makes a new one.

    It is for one thread at a time. A program can have several.
    """

    def __init__(self, connection):
        self._connection = connection
        self._on_the_way: Dict[Tuple[str, str], _Answer] = {}                # by course and work

    # -- commands (docs/lpmn-api.md §4)

    def send(self, type: str, id: Optional[str] = None, **parts) -> Receipt:
        """Any command, with its parts as the API has them."""
        return self._submit(_command(type, id, **parts))

    def _submit(self, command: dict) -> Receipt:
        receipt = self._connection.submit(command)
        if receipt["status"] == "REFUSED":
            raise Refused(receipt)
        return Receipt(receipt)

    def save_model(self, model: str, rules: Optional[str] = None, id: Optional[str] = None) -> Receipt:
        """Save the YAML text of a model. Without rules, all its work comes to this adapter (§8, Default rules)."""
        return self.send("model.save", id, data=_given(model=model, rules=rules))

    def start(self, course: str, model: str, people: Dict[str, List[str]], version: Optional[int] = None,
              members: Optional[dict] = None, attributes: Optional[dict] = None, inputs: Optional[dict] = None,
              id: Optional[str] = None) -> Receipt:
        """Start a course. `people` are ids by role; `members` and `attributes` the provided attributes of
        each person and of the course."""
        return self.send("course.start", id, course=course, data=_given(
            model=_given(name=model, version=version), people=people, members=members, course=attributes, inputs=inputs))

    def enrol(self, course: str, person: str, roles: List[str], attributes: Optional[dict] = None, id: Optional[str] = None) -> Receipt:
        return self.send("course.enrol", id, course=course, data=_given(person=person, roles=roles, attributes=attributes))

    def link_person(self, person: str, ref: str, id: Optional[str] = None) -> Receipt:
        """Name this person `ref` from now on, for this adapter (§5)."""
        return self.send("person.link", id, data={"person": person, "ref": ref})

    # -- queries (docs/lpmn-api.md §2)

    def work(self, course: Optional[str] = None, kind: Optional[str] = None, activity: Optional[str] = None,
             performer: Optional[str] = None) -> WorkList:
        """The open work of this adapter."""
        found = self._ask("work", course=course, kind=kind, activity=activity, performer=performer)
        return WorkList((Work(self, item) for item in found["items"]), found["seq"])

    def by_ref(self, ref: str) -> Work:
        """The work that is linked to `ref`, or will be. This asks nothing."""
        return Work(self, None, name={"ref": str(ref)})

    def by_id(self, course: str, id: str) -> Work:
        return Work(self, None, course, {"id": id})

    def course(self, course: str) -> dict: return self._ask("courses", course)

    def courses(self) -> List[dict]: return self._ask("courses")

    def models(self) -> List[dict]: return self._ask("models")

    def model(self, name: str, version: Optional[int] = None) -> dict: return self._ask("models", name, version=version)

    def events(self, after: Optional[int] = None, limit: Optional[int] = None) -> List[dict]:
        """The adapter's feed. Asking for what is after N confirms everything up to N (§9)."""
        return self._ask("events", after=after, limit=limit)

    def _ask(self, *path: str, **parameters) -> Any: return self._connection.query(path, parameters)

    # -- following events (docs/lpmn-api.md §6, §9)

    def follow(self, handler: Handler, every: float = 2):
        """Pass on all events as they come, for ever: see `follow_once`. It goes on when the engine cannot be
        reached, and ends with an error of the function."""
        while True:
            try:
                self.follow_once(handler)
            except Unavailable as e:
                log.warning("%s", e)
            time.sleep(every)

    def follow_once(self, handler: Handler) -> int:
        """Pass on the events that have not been confirmed, and return how many there were.

        `handler` is a function for all events, or a dictionary with a function for each type that matters. An
        event is confirmed when its function has returned. If it raises an error, the event comes again the next
        time, and those before it do not. After a lost answer events can come twice.
        """
        count, events = 0, self.events(limit=BATCH)
        while events:
            done = None
            try:
                for event in events:
                    handle = handler if callable(handler) else handler.get(event["type"])
                    if handle:
                        handle(Event(self, event))
                    done = event["seq"]
            except BaseException:
                if done is not None:
                    self._confirm(done)
                raise
            count += len(events)
            events = self.events(after=done, limit=BATCH)                    # this confirms them
        return count

    def _confirm(self, seq: int):
        """If there is no answer, the events come again, which is allowed; the error that led here matters more."""
        try:
            self.events(after=seq, limit=0)
        except Unavailable as e:
            log.warning("%s", e)

    # -- work that a function does

    def serve(self, function: Callable[[Work], Optional[dict]], kind: str, activity: Optional[str] = None,
              agent: Optional[str] = None, tries: int = 3, pause: float = 1, every: float = 2):
        """Do all work of a kind as it opens, for ever: see `serve_once`. It goes on when the engine cannot be reached."""
        while True:
            try:
                self.serve_once(function, kind, activity, agent, tries, pause)
            except Unavailable as e:
                log.warning("%s", e)
            time.sleep(every)

    def serve_once(self, function: Callable[[Work], Optional[dict]], kind: str, activity: Optional[str] = None,
                   agent: Optional[str] = None, tries: int = 3, pause: float = 1) -> int:
        """Do the work of a kind that is open now, and return how much of it was settled.

        `function(work)` returns the outputs. If it raises an error or its outputs are refused, it is called
        again, `tries` times in all; `work.refusal` then has the last refusal. After that, or at once if it
        raises `CannotDo`, the engine is told that the work failed. `agent` is the identifier of the agent
        that does the work.
        """
        if kind not in SERVED:
            raise ValueError(f"a function can do {', '.join(SERVED)}, not {kind}: who answers for people must name them")
        if agent is not None and kind == "SERVICE":
            raise ValueError("a service is no agent")
        if tries < 1:
            raise ValueError("there is at least 1 try")
        work = self.work(kind=kind, activity=activity)
        still_open = {(w.course, w.id) for w in work}
        self._on_the_way = {key: a for key, a in self._on_the_way.items()
                            if key in still_open or a.work.kind != kind or activity not in (None, a.work.activity)}
        return sum(self._do(w, function, agent, tries, pause) for w in work)

    def _do(self, work: Work, function: Callable, agent: Optional[str], tries: int, pause: float) -> bool:
        """Answer one work item; whether that is settled. An answer that is on its way is sent again as it was, which
        has no further effect and tells what became of it."""
        key = work.course, work.id
        answer = self._on_the_way.get(key)
        n = answer.tries if answer else 0
        while True:
            if not answer:
                n += 1
                command = self._try(work, function, agent, n == tries)
                answer = command and _Answer(work, n, command)
            if answer:
                work = answer.work
                settled, refusal = self._deliver(key, answer)
                if not refusal:
                    return settled
                work.refusal, answer = refusal, None
                if n >= tries:
                    answer = _Answer(work, n, _failure(work, agent, refusal.code, "the outputs were refused"))
                    continue
            time.sleep(pause * 2 ** (n - 1))

    def _deliver(self, key: Tuple[str, str], answer: _Answer) -> Tuple[bool, Optional[Refused]]:
        """Send an answer: whether the work is settled, and a refusal if other outputs could help. While it is held,
        or if there is no answer to it, it stays on its way."""
        self._on_the_way[key] = answer
        try:
            held = self._submit(answer.command).held
        except Refused as e:
            del self._on_the_way[key]
            if e.ended:
                return True, None
            if e.code not in CORRECTABLE or answer.command["type"] == "work.fail":
                raise
            return False, e
        if not held:
            del self._on_the_way[key]
        return not held, None

    def _try(self, work: Work, function: Callable, agent: Optional[str], last: bool) -> Optional[dict]:
        """Call the function once; the command that follows from it, or None if it is to be called again."""
        try:
            outputs = function(work)
            if not isinstance(outputs, (dict, type(None))):
                raise TypeError("the outputs are not a dictionary")
            json.dumps(outputs, allow_nan=False, ensure_ascii=False).encode()
        except CannotDo as e:
            return _failure(work, agent, e.code, e.message)
        except Exception as e:                                               # its message may have a learner's text
            name, where = type(e).__name__, e.__traceback__
            while where.tb_next:
                where = where.tb_next
            log.warning("%r: %s in %s, line %s", work, name, where.tb_frame.f_code.co_filename, where.tb_lineno)
            return _failure(work, agent, "ADAPTER_ERROR", name) if last else None
        return _command("work.complete", **work._answer(_given(outputs=outputs), _served_by(work), agent))


def _failure(work: Work, agent: Optional[str], code: str, message: str) -> dict:
    return _command("work.fail", **work._answer({"code": code, "message": message}, _served_by(work), agent))


def _served_by(work: Work) -> Optional[str]:
    """The agent profile, for work that has one: any of those that may complete it."""
    return work.completeBy[0] if work.kind == "AGENT" else None


def _command(type: str, id: Optional[str] = None, **parts) -> dict:
    return {"id": uuid.uuid4().hex if id is None else id, "type": type, **_given(**parts)}


def connect(url: str, token: str, attempts: int = 6) -> Client:
    """A client for the engine at `url`. Its token tells which adapter it is. After a lost answer it sends the
    same again, with growing pauses, at most `attempts` times in all."""
    return Client(HttpConnection(url, token, attempts))
