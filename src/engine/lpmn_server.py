#!/usr/bin/env python3
"""The gateway over HTTP, for adapters (docs/lpmn-api.md §9), and the trainer console.

    python3 src/engine/lpmn_server.py --config deployments/engine.yaml --store courses.db

The models and courses are in the store. A first model can be saved with lpmn_admin.py.

Each adapter has a token and sends it as `Authorization: Bearer ...`. The tokens are in a file that
is created on first use. The console is a page that works as the adapter named with `--console`.

It listens on this computer only, without TLS. To reach it from elsewhere, put a web
server with TLS in front of it.
"""
import argparse
import hmac
import json
import logging
import os
import pathlib
import secrets
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from lpmn_engine import Refused                                             # noqa: E402
from lpmn_engine.api import encode                                          # noqa: E402
from lpmn_engine.state import timestamp                                     # noqa: E402
from lpmn_config import ConfigError, EngineConfig                           # noqa: E402
from lpmn_gateway import CourseStopped, Gateway                             # noqa: E402
from lpmn_store import Store, StoreError                                    # noqa: E402

MODULES = ("app", "gateway", "dom", "values", "work", "courses", "models", "status", "artifacts")
PAGES = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
         **{f"/{m}.js": (f"{m}.js", "text/javascript") for m in MODULES}}
MAX_BODY = 1 << 20
log = logging.getLogger("lpmn")


class Clock:
    """The time of this computer. In a demo it can be moved ahead, and stays ahead after a restart."""

    def __init__(self, gateway: Gateway, demo: bool):
        self.gateway, self.demo, self.ahead = gateway, demo, timedelta(0)
        if demo and gateway.now:
            self.ahead = max(gateway.now - datetime.now(timezone.utc), timedelta(0))

    def now(self) -> str: return encode(datetime.now(timezone.utc) + self.ahead)

    def skip(self):
        """Go to the next moment at which something happens by itself."""
        if self.gateway.next_wakeup:
            self.ahead += max(timestamp(self.gateway.next_wakeup) - timestamp(self.now()), timedelta(0))
            self.gateway.tick(self.now())


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 1024                                                # after a restart everyone connects at once

    def __init__(self, gateway: Gateway, tokens: dict, port: int = 0, demo: bool = False, console: str = "trainer-console"):
        super().__init__(("127.0.0.1", port), Handler)
        self.gateway, self.tokens, self.clock, self.console = gateway, tokens, Clock(gateway, demo), console
        self._stop = threading.Event()

    def serve(self):
        threading.Thread(target=self._tick, daemon=True).start()
        try:
            self.serve_forever(poll_interval=0.2)
        finally:
            self._stop.set()
            self.server_close()

    def _tick(self):
        while not self._stop.wait(0.5):
            try:
                self.gateway.tick(self.clock.now())
            except Exception as e:
                report(e)
                return self.shutdown()                                       # whoever runs it starts it again


def report(problem: Exception):
    """Without its message, unless it comes from the store: others may have a participant's data."""
    where = problem.__traceback__
    while where.tb_next:
        where = where.tb_next
    log.error("%s in %s, line %s", problem if isinstance(problem, StoreError) else type(problem).__name__,
              where.tb_frame.f_code.co_filename, where.tb_lineno)


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"
    timeout = 30

    def do_GET(self): self._answer(self._get)

    def do_POST(self): self._answer(self._post)

    def log_message(self, *args): pass                                       # requests may name people

    def _answer(self, handle):
        try:
            url = urlsplit(self.path)
            status, kind, body = handle(url.path, {k: v[-1] for k, v in parse_qs(url.query).items()})
        except Problem as e:
            status, kind, body = e.status, "application/json", {"error": str(e)}
        except Refused as e:
            status, kind, body = 403 if e.code == "NOT_ALLOWED" else 404, "application/json", {"error": str(e), "code": e.code}
        except CourseStopped as e:
            status, kind, body = 503, "application/json", {"error": str(e)}
        except ValueError as e:
            status, kind, body = 400, "application/json", {"error": str(e)}
        except Exception as e:
            report(e)
            status, kind, body = 503, "application/json", {"error": "the engine has a problem; send the command again later"}
            if self.server.gateway.broken:
                threading.Thread(target=self.server.shutdown, daemon=True).start()
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", str(len(data))),
                            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                            ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                            ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                                                        "connect-src 'self'; base-uri 'none'; form-action 'none'")):
            self.send_header(name, value)
        if status >= 400:                                                    # its body may not have been read
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _adapter(self) -> str:
        given = self.headers.get("Authorization", "")
        for adapter, token in self.server.tokens.items():
            if hmac.compare_digest(given.encode("latin-1", "replace"), f"Bearer {token}".encode()):
                return adapter
        raise Problem(401, "unknown token")

    def _get(self, path, q):
        if path in PAGES:
            name, kind = PAGES[path]
            return 200, kind, (pathlib.Path(__file__).resolve().parent / "console" / name).read_bytes()
        if path == "/console/access" and self.server.clock.demo:
            return 200, "application/json", self._access()
        g, a, out = self.server.gateway, self._adapter(), None
        def number(k):
            if k in q and not (q[k].isdecimal() and len(q[k]) <= 18):
                raise Problem(400, f"`{k}` is not a number")
            return int(q[k]) if k in q else None

        if path == "/events":
            out = g.events(a, number("after"), number("limit"))
        elif path == "/work":
            out = g.work(a, **{k: q[k] for k in ("course", "kind", "activity", "performer") if k in q})
        elif path == "/courses":
            out = g.courses(a)
        elif path.startswith("/courses/"):
            out = g.course(a, unquote(path[len("/courses/"):]))
        elif path == "/models":
            out = g.models(a)
        elif path.startswith("/models/"):
            out = g.model(a, unquote(path[len("/models/"):]), number("version"))
        elif path == "/clock":
            out = {"now": self.server.clock.now(), "demo": self.server.clock.demo, "nextWakeup": g.next_wakeup}
        else:
            raise Problem(404, "no such page")
        return 200, "application/json", out

    def _access(self) -> dict:
        """The console's token for a page of this server, in a demo only (specs/002-web-trainer-console/
        contracts/console-access.md). No CORS header is sent, and the Host check stops DNS rebinding."""
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            raise Problem(403, "the console's access is given only to a page of this computer")
        return {"adapter": self.server.console, "token": self.server.tokens[self.server.console], "demo": True}

    def _post(self, path, q):
        g, a = self.server.gateway, self._adapter()
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            raise Problem(413 if length.isdigit() else 411, f"send at most {MAX_BODY} bytes, with a Content-Length")
        body = self.rfile.read(int(length))
        if path == "/commands":
            try:
                command = json.loads(body)
            except (ValueError, RecursionError) as e:
                raise Problem(400, "the body is not JSON") from e
            return 200, "application/json", g.submit(a, command, self.server.clock.now())
        if path == "/clock/skip" and self.server.clock.demo:
            g.courses(a)                                                     # refuses adapters that manage nothing
            self.server.clock.skip()
            return 200, "application/json", {"now": self.server.clock.now()}
        raise Problem(404, "no such page")


def console_link(port: int, adapter: str, token: str, demo: bool = False) -> str:
    """The address of the console. In a demo the page asks for its access; otherwise the link carries
    the token, and the adapter's name, since the default rules route work to it."""
    return f"http://127.0.0.1:{port}/" + ("" if demo else "#" + urlencode({"token": token, "adapter": adapter}))


def load_tokens(path: str, adapters) -> dict:
    """Read the tokens; make the missing ones. Only the owner can read the file."""
    p = pathlib.Path(path)
    tokens = json.loads(p.read_text()) if p.exists() else {}
    missing = [a for a in adapters if a not in tokens]
    if missing:
        tokens.update({a: secrets.token_urlsafe(24) for a in missing})
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(tokens, f, indent=2)
    return {a: tokens[a] for a in adapters}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="the engine configuration: which adapters exist")
    ap.add_argument("--store", required=True, help="the file that keeps models and courses")
    ap.add_argument("--tokens", help="the file with the tokens (default: the store's name + .tokens.json)")
    ap.add_argument("--port", type=int, default=8731)
    ap.add_argument("--console", default="trainer-console", help="the adapter the console works as")
    ap.add_argument("--demo", action="store_true", help="let the console move the clock ahead")
    args = ap.parse_args()
    logging.basicConfig(format="%(asctime)s %(message)s")
    try:
        config = EngineConfig(pathlib.Path(args.config).read_text())
        if args.console not in config.adapters:
            sys.exit(f"the engine configuration has no adapter {args.console}; use --console")
        gateway = Gateway(config, Store(args.store))
        tokens = load_tokens(args.tokens or args.store + ".tokens.json", config.adapters)
        server = Server(gateway, tokens, args.port, args.demo, args.console)
        gateway.tick(server.clock.now())                                     # the deadlines that passed meanwhile
    except (ConfigError, StoreError, ValueError, OSError) as e:
        sys.exit(str(e))
    print(f"Trainer console: {console_link(server.server_port, args.console, tokens[args.console], args.demo)}", flush=True)
    try:
        server.serve()
    except KeyboardInterrupt:
        pass
    failed = gateway.broken
    gateway.close()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
