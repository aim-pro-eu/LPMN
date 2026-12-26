"""An LPMN engine inside a Python program, without a server, for tests, simulations and experiments.

    from lpmn_local import LocalEngine

    with LocalEngine(start="2027-01-11T09:00:00Z") as engine:
        me = engine.client()
        me.save_model(open("course.yaml").read())
        me.start("c-1", "sqlCourse", {"TRAINER": ["T"], "LEARNER": ["L1"]})
        engine.advance("2d")

It is a gateway with its store and its time. The client is the one of lpmn_client.py, so the same program
can later work with a server: only the line that makes the client changes.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple, Union

from lpmn_client import Client, RequestError, Unavailable
from lpmn_config import EngineConfig
from lpmn_engine import Refused
from lpmn_engine.api import encode
from lpmn_engine.expr import DURATION_RE, EvalError, parse_duration
from lpmn_engine.state import timestamp
from lpmn_gateway import MAX_COMMAND, CourseStopped, Gateway
from lpmn_store import Store, StoreError

ALONE = "adapters: { local: { authors: true, manages: true, observes: [facts, trace] } }"


class LocalEngine:
    """An engine for one program, which answers one operation at a time.

    `path` is the file that keeps models and courses, which a server can use later; without it they are in
    memory and lost at the end. `config` is the text of an engine configuration (docs/lpmn-api.md §7); without
    it there is one adapter, `local`, that may do everything. With `start` time stands still and moves only by
    `advance`; without it, it is the time of this computer. Time never goes back: if the file was used at a
    later time, that one counts.
    """

    def __init__(self, path: Union[str, os.PathLike, None] = None, config: Optional[str] = None,
                 start: Union[str, datetime, None] = None):
        engine_config = EngineConfig(ALONE if config is None else config)
        self._at = None if start is None else _moment(start)                 # if time stands still
        store = Store(None if path is None else os.fspath(path))
        try:
            self._gateway = Gateway(engine_config, store)
        except BaseException:
            store.close()
            raise
        self._closed, self._ahead = False, timedelta(0)                      # ahead of this computer
        if self._gateway.now:
            self._ahead = max(self._gateway.now - datetime.now(timezone.utc), timedelta(0))

    @property
    def now(self) -> datetime:
        """The time, in UTC."""
        t = self._at or datetime.now(timezone.utc) + self._ahead
        return max(t, self._gateway.now or t)

    def client(self, adapter: Optional[str] = None) -> Client:
        """A client that acts as this adapter. Its name may be left out if there is only one."""
        names = list(self._gateway.config.adapters)
        if adapter is None and len(names) == 1:
            adapter = names[0]
        if adapter not in names:
            raise ValueError(("say which adapter" if adapter is None else f"there is no adapter {adapter!r}") + f": {', '.join(names)}")
        return Client(_GatewayConnection(self, adapter))

    def advance(self, to: Union[str, timedelta, datetime, None] = None) -> datetime:
        """Move time by a duration, such as "2d", or to a moment, or without `to` to the next moment at which
        something happens by itself, if there is one. All that is due by then takes effect. Returns the time."""
        now = self._catch_up()
        target = self._target(to, now)
        if target < now:
            raise ValueError(f"time does not go back: it is {encode(now)}")
        if self._at is None:
            self._ahead += target - now
        else:
            self._at = target
        return self._catch_up(keep=True)

    def _target(self, to: Union[str, timedelta, datetime, None], now: datetime) -> datetime:
        if to is None:
            return timestamp(self._gateway.next_wakeup or now)
        try:
            if isinstance(to, str) and DURATION_RE.fullmatch(to.strip()):
                to = parse_duration(to)
            return now + to if isinstance(to, timedelta) else _moment(to)
        except OverflowError as e:
            raise ValueError("this is too far ahead") from e

    def _catch_up(self, keep: bool = False) -> datetime:
        """All that is due by now takes effect. Returns the time, which is stored in any case with `keep`."""
        now = self.now
        self._open_gateway().tick(encode(now), keep)
        return now

    def _open_gateway(self) -> Gateway:
        if self._closed:
            raise ValueError("this engine is closed")
        return self._gateway

    def close(self):
        self._closed = True
        self._gateway.close()

    def __enter__(self) -> "LocalEngine": return self

    def __exit__(self, *error): self.close()


class _GatewayConnection:
    """What `HttpConnection` is for a server: the same answers, which went through JSON, and the same errors."""

    def __init__(self, engine: LocalEngine, adapter: str):
        self._engine, self._adapter = engine, adapter

    def submit(self, command: dict) -> dict:
        body = json.dumps(command, allow_nan=False)
        if len(body) > MAX_COMMAND:
            raise RequestError(413, f"send at most {MAX_COMMAND} bytes")
        return self._ask(lambda gateway, at: gateway.submit(self._adapter, json.loads(body), at), command["id"])

    def query(self, path: Tuple[str, ...], parameters: Dict[str, Any]) -> Any:
        given = {k: str(v) for k, v in parameters.items() if v not in (None, "")}      # empty ones have no effect over HTTP either
        return self._ask(lambda gateway, at: gateway.query(self._adapter, path, given))

    def _ask(self, operation, command_id: Optional[str] = None) -> Any:
        """The errors are those of the statuses in lpmn_server.py."""
        gateway = self._engine._open_gateway()
        try:
            return json.loads(json.dumps(operation(gateway, encode(self._engine._catch_up()))))
        except Refused as e:                                                 # only queries raise it; a command has a receipt
            raise RequestError(403 if e.code == "NOT_ALLOWED" else 404, str(e), e.code) from None
        except ValueError as e:
            raise RequestError(400, str(e)) from None
        except Exception as e:
            what = e if isinstance(e, (CourseStopped, StoreError)) else type(e).__name__    # others may have a participant's data
            raise Unavailable(f"the engine has a problem: {what}", command_id) from e


def _moment(value: Union[str, datetime]) -> datetime:
    """Text without a time zone is in UTC, as everywhere in the engine."""
    if isinstance(value, datetime) and value.tzinfo is None:
        raise ValueError("a datetime needs a time zone")
    try:
        return timestamp(value).astimezone(timezone.utc)
    except EvalError as e:
        raise ValueError(str(e)) from e
