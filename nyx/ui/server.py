"""The hologram window's backend: static files plus one WebSocket.

The socket is the hologram's only link to Nyx, so it is locked down:
it listens on 127.0.0.1 only, requires a random per-launch token, and
rejects any Origin other than its own page. Without that, any website open
in a browser could connect to localhost and send her commands.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import threading
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import FileResponse, PlainTextResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

STATIC = Path(__file__).parent / "static"


class Bus:
    """Thread-safe fan-out of events to every connected window.

    Level updates (mic and voice loudness) arrive hundreds of times a
    second; only the latest is kept and sent at most 30 times a second."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[asyncio.Queue] = set()
        self.level = 0.0
        self.history: list[dict] = []           # recent transcript, for windows that join late

    def emit(self, event: dict) -> None:
        if event.get("type") == "level":
            self.level = float(event.get("v", 0))
            return
        if event.get("type") == "transcript":
            self.history = (self.history + [event])[-12:]
        if self.loop is None:
            return
        for q in list(self.clients):
            self.loop.call_soon_threadsafe(q.put_nowait, event)


def create_app(bus: Bus, on_message, token: str, port: int, hello=None, avatar: Path | None = None):
    origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    async def index(request):
        if not secrets.compare_digest(request.query_params.get("t", ""), token):
            return PlainTextResponse("This window needs the link printed in the terminal.", status_code=403)
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    async def avatar_file(request):
        # optional: your own glTF figure, dropped in the data folder as avatar.glb
        if avatar is not None and avatar.is_file():
            return FileResponse(avatar, media_type="model/gltf-binary")
        return PlainTextResponse("not cached yet", status_code=404)

    async def ws(socket: WebSocket):
        if (socket.headers.get("origin") not in origins
                or not secrets.compare_digest(socket.query_params.get("t", ""), token)):
            await socket.close(code=4403)
            return
        await socket.accept()
        bus.loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()
        bus.clients.add(q)

        async def pump():
            last = -1.0
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=1 / 30)
                    await socket.send_text(json.dumps(ev))
                except asyncio.TimeoutError:
                    pass
                if abs(bus.level - last) > 0.01:
                    last = bus.level
                    await socket.send_text(json.dumps({"type": "level", "v": round(last, 3)}))

        try:
            await socket.send_text(json.dumps({"type": "hello", **(hello() if hello else {}),
                                               "history": bus.history}))
            sender = asyncio.create_task(pump())
            try:
                while True:
                    raw = await socket.receive_text()
                    try:
                        msg = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(msg, dict):
                        await asyncio.to_thread(on_message, msg)
            finally:
                sender.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            bus.clients.discard(q)

    app = Starlette(routes=[Route("/", index), Route("/avatar.glb", avatar_file), WebSocketRoute("/ws", ws),
                             Mount("/", StaticFiles(directory=STATIC), name="static")])
    return NoCache(app)


class NoCache:
    """Make the window re-check every file, so an update (or a removed
    model) shows up on the next launch instead of a stale cached copy."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_no_cache(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"cache-control"]
                message = {**message, "headers": headers + [(b"cache-control", b"no-cache")]}
            await send(message)
        return await self.app(scope, receive, send_no_cache)


class UIServer:
    def __init__(self, bus: Bus, on_message, port: int, hello=None, avatar: Path | None = None):
        self.port, self.token = port, secrets.token_urlsafe(18)
        self.app = create_app(bus, on_message, self.token, port, hello, avatar)
        self.server = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def start(self) -> None:
        import uvicorn
        cfg = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning",
                             ws_max_size=65536, lifespan="off")
        self.server = uvicorn.Server(cfg)
        threading.Thread(target=self.server.run, daemon=True, name="ui").start()

    def stop(self) -> None:
        if self.server:
            self.server.should_exit = True
