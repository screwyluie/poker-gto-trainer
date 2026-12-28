"""Poker GTO Trainer web server.

    uvicorn web.server:app --host 0.0.0.0 --port 8000

Who is playing comes from the reverse proxy. Nginx Proxy Manager checks the
login (an access list with one user per friend), and the app reads the name
from that login. Two ways to pass it:

  TRUST_PROXY_AUTH=1  NPM access list with "Pass Auth to Host" on: the app
                      takes the user name from the Basic login the proxy has
                      already checked. Only safe when the container can be
                      reached through the proxy alone (no published ports).
  PROXY_SECRET=...    the proxy sends X-Remote-User plus this shared secret
                      in X-Proxy-Secret.

Opening the page sets a signed session cookie; the WebSocket uses that cookie
(some browsers don't send proxy logins on WebSocket connections).

Environment:
  TRUST_PROXY_AUTH  see above
  PROXY_SECRET      see above
  SESSION_KEY       key for signing session cookies (required outside DEV)
  DATA_DIR         where tables are saved (default ./data/web)
  TEXAS_SOLVER_DIR TexasSolver install with build/console_solver (live solving)
  LIVE_SOLVES      live solves allowed at once (default 1)
  SOLVER_THREADS   threads per live solve (default: all cores but one)
  DEV=1            local testing: no proxy needed, pick a user with ?user=name
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import pickle
import re
import time
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from web.core.table import BLIND_SPEEDS, PokerTable, Settings

log = logging.getLogger("poker.web")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

DEV = os.environ.get("DEV") == "1"
PROXY_SECRET = os.environ.get("PROXY_SECRET", "")
TRUST_PROXY_AUTH = os.environ.get("TRUST_PROXY_AUTH") == "1"
SESSION_KEY = (os.environ.get("SESSION_KEY") or PROXY_SECRET or ("dev-only-key" if DEV else "")).encode()
DATA_DIR = Path(os.environ.get("DATA_DIR", "data/web"))
STATIC_DIR = Path(__file__).parent / "static"
COOKIE = "pt_session"
COOKIE_DAYS = 30
SAVE_VERSION = 1

if not DEV and not (PROXY_SECRET or TRUST_PROXY_AUTH):
    raise SystemExit("Set TRUST_PROXY_AUTH=1 or PROXY_SECRET (or DEV=1 for local testing)")
if not DEV and len(SESSION_KEY) < 16:
    raise SystemExit("SESSION_KEY must be set to a long random string")

app = FastAPI(title="Poker GTO Trainer", docs_url=None, redoc_url=None, openapi_url=None)


# ---- identity --------------------------------------------------------------

_NAME_OK = re.compile(r"^[A-Za-z0-9_.@ -]{1,32}$")


def _sign(user: str, expires: int) -> str:
    msg = f"{user}|{expires}".encode()
    sig = hmac.new(SESSION_KEY, msg, hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{user}|{expires}|{sig}".encode()).decode()


def _unsign(token: str | None) -> str | None:
    if not token:
        return None
    try:
        user, expires, sig = base64.urlsafe_b64decode(token.encode()).decode().rsplit("|", 2)
        good = hmac.new(SESSION_KEY, f"{user}|{expires}".encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(sig, good) and int(expires) > time.time():
            return user
    except Exception:
        pass
    return None


def _proxy_user(headers, query) -> str | None:
    """The logged-in user, if this request came through the proxy (or DEV)."""
    user = None
    if DEV and query.get("user"):
        user = query.get("user")
    elif PROXY_SECRET and hmac.compare_digest(headers.get("x-proxy-secret", ""), PROXY_SECRET):
        user = headers.get("x-remote-user", "")
    elif TRUST_PROXY_AUTH:
        auth = headers.get("authorization", "")
        if auth.lower().startswith("basic "):
            try:
                user = base64.b64decode(auth[6:].strip()).decode("utf-8", "replace").split(":", 1)[0]
            except Exception:
                user = None
    user = (user or "").strip()
    return user if _NAME_OK.match(user) else None


def _display_name(user: str) -> str:
    return user.split("@")[0][:16] or "Player"


# ---- tables ----------------------------------------------------------------

class Hub:
    """Phase 1: one table per person. Phase 2 adds shared tables to the same map."""

    def __init__(self):
        self.tables: dict[str, PokerTable] = {}
        self.sockets: dict[str, set[WebSocket]] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        (DATA_DIR / "tables").mkdir(parents=True, exist_ok=True)

    def _path(self, table_id: str) -> Path:
        safe = hashlib.sha1(table_id.encode()).hexdigest()[:16]
        return DATA_DIR / "tables" / f"{safe}.pkl"

    def table_for(self, user: str) -> PokerTable:
        tid = f"solo:{user}"
        table = self.tables.get(tid)
        if table is None:
            table = self._load(tid) or PokerTable(tid)
            table.attach(self.loop, self.send, live_solver_factory=_live_solver_factory)
            table.on_hand_end = self.save
            self.tables[tid] = table
        return table

    def _load(self, tid: str) -> PokerTable | None:
        path = self._path(tid)
        if not path.exists():
            return None
        try:
            with open(path, "rb") as f:
                data = pickle.load(f)
            if data.get("version") != SAVE_VERSION:
                return None
            return data["table"]
        except Exception:
            log.exception("couldn't load %s; starting fresh", tid)
            return None

    def save(self, table: PokerTable):
        path = self._path(table.id)
        tmp = path.with_suffix(".tmp")
        try:
            with open(tmp, "wb") as f:
                pickle.dump({"version": SAVE_VERSION, "table": table}, f)
            os.replace(tmp, path)
        except Exception:
            log.exception("couldn't save %s", table.id)

    def save_all(self):
        for t in self.tables.values():
            self.save(t)

    def send(self, user: str, msg: dict):
        data = json.dumps(msg, default=_jsonable)
        for ws in list(self.sockets.get(user, ())):
            asyncio.ensure_future(_safe_send(ws, data))


def _jsonable(o):
    if isinstance(o, (set, tuple)):
        return list(o)
    return str(o)


async def _safe_send(ws: WebSocket, data: str):
    try:
        await ws.send_text(data)
    except Exception:
        pass


def _live_solver_factory(on_ready):
    from config.settings import load_settings
    from solver.live_solver import LiveSolver
    solver_dir = os.environ.get("TEXAS_SOLVER_DIR") or load_settings().get("texas_solver_dir", "~/TexasSolver")
    live = LiveSolver(solver_dir, on_ready=on_ready)
    return live if live.available() else None


hub = Hub()


@app.on_event("startup")
async def _startup():
    hub.loop = asyncio.get_running_loop()

    async def autosave():
        while True:
            await asyncio.sleep(60)
            hub.save_all()
    hub.loop.create_task(autosave())


@app.on_event("shutdown")
async def _shutdown():
    hub.save_all()


# ---- HTTP --------------------------------------------------------------------

@app.get("/healthz")
async def healthz():
    return {"ok": True}


SOURCE_LINKS = [
    {"name": "This server's source (AGPL-3.0)", "url": os.environ.get("SOURCE_URL", "")},
    {"name": "Poker GTO Trainer, original project (MIT)", "url": "https://github.com/haowenzheng-art/poker-gto-trainer"},
    {"name": "TexasSolver (AGPL-3.0)", "url": "https://github.com/bupticybee/TexasSolver"},
]


@app.get("/api/about")
async def about():
    """Source links shown in the page footer (license requirement)."""
    return {"sources": [s for s in SOURCE_LINKS if s["url"]]}


@app.get("/")
async def index(request: Request):
    user = _proxy_user(request.headers, request.query_params)
    if not user:
        return HTMLResponse("<h1>Not signed in</h1><p>Open this site through the proxy login.</p>",
                            status_code=401)
    page = STATIC_DIR / "index.html"
    if page.exists():
        # Always re-check the page, and point it at the current app.js/app.css by
        # content hash, so a browser never mixes a new page with an old script.
        resp = HTMLResponse(_versioned_page(page), headers={"Cache-Control": "no-cache"})
    else:
        resp = HTMLResponse("<p>UI not built yet.</p>")
    expires = int(time.time()) + COOKIE_DAYS * 86400
    resp.set_cookie(COOKIE, _sign(user, expires), max_age=COOKIE_DAYS * 86400,
                    httponly=True, secure=not DEV, samesite="strict", path="/")
    return resp


_page_cache: dict = {}


def _versioned_page(page) -> str:
    """index.html with ?v=<hash> on its own static files (cached until a file changes)."""
    files = [page] + [STATIC_DIR / n for n in ("app.js", "app.css")]
    key = tuple((f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.exists())
    if _page_cache.get("key") != key:
        html = page.read_text(encoding="utf-8")
        for name in ("app.js", "app.css"):
            f = STATIC_DIR / name
            if f.exists():
                v = hashlib.sha1(f.read_bytes()).hexdigest()[:10]
                html = html.replace(f'"/static/{name}"', f'"/static/{name}?v={v}"')
        _page_cache.update(key=key, html=html)
    return _page_cache["html"]


@app.get("/api/me")
async def me(request: Request):
    user = _unsign(request.cookies.get(COOKIE)) or _proxy_user(request.headers, request.query_params)
    if not user:
        return JSONResponse({"error": "not signed in"}, status_code=401)
    return {"user": user, "name": _display_name(user)}


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---- WebSocket ---------------------------------------------------------------

@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    user = _unsign(ws.cookies.get(COOKIE)) or _proxy_user(ws.headers, ws.query_params)
    if not user:
        await ws.close(code=4401)
        return
    await ws.accept()
    hub.sockets.setdefault(user, set()).add(ws)
    table = hub.table_for(user)
    table.connect(user)
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            await _handle(user, table, ws, msg)
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("socket error for %s", user)
    finally:
        socks = hub.sockets.get(user, set())
        socks.discard(ws)
        if not socks:
            table.disconnect(user)
            hub.save(table)


async def _handle(user: str, table: PokerTable, ws: WebSocket, msg: dict):
    t = msg.get("t")
    err = None
    if t == "new_game":
        n = int(msg.get("players", table.settings.num_players))
        stack = int(msg.get("stack_bb", table.settings.stack_bb))
        speed = str(msg.get("blind_speed", "fixed"))
        if n not in (6, 9) or stack not in (20, 40, 60, 100, 150, 200, 250) or speed not in BLIND_SPEEDS:
            err = "Unsupported table settings"
        else:
            table.new_game([(user, _display_name(user))],
                           Settings(num_players=n, stack_bb=stack, rebuy=bool(msg.get("rebuy", False)),
                                    blind_speed=speed))
            table.next_hand()
            hub.save(table)
    elif t == "next_hand":
        if not table.next_hand():
            err = "Can't deal a new hand right now"
    elif t == "act":
        err = table.act(user, str(msg.get("type", "")), msg.get("amount"))
    elif t == "run_out":
        table.run_it_out()
    elif t == "rebuy":
        table.set_rebuy(bool(msg.get("on")))
    elif t == "hole_cam":
        if not table.set_hole_cam(user, bool(msg.get("on"))):
            err = "Hole cam is off at tables with other people"
    elif t == "ping":
        await _safe_send(ws, json.dumps({"t": "pong"}))
    else:
        err = "Unknown request"
    if err:
        await _safe_send(ws, json.dumps({"t": "error", "message": err}))
