"""Single-TV, local browser bridge. No arbitrary SSAP or shell endpoint."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from bscpylgtv import PyLGTVCmdException, WebOsClient
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import key_store_path
from .discovery import discover
from .webos import validate_button

PRIVATE = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
STATIC = Path(__file__).parent / "static"


def private_ip(value: str) -> str:
    address = ipaddress.IPv4Address(value)
    if not any(address in net for net in PRIVATE):
        raise ValueError("Use the TV's private LAN IPv4 address (not a URL or hostname).")
    return str(address)


def validate_bind(value: str) -> None:
    if value != "127.0.0.1":
        private_ip(value)


class ConnectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: str
    plain_ws: bool = False

    @field_validator("host")
    @classmethod
    def check_host(cls, value: str) -> str:
        return private_ip(value)


class KeyBody(BaseModel):
    button: str

    @field_validator("button")
    @classmethod
    def check_button(cls, value: str) -> str:
        return validate_button(value)


class LaunchBody(BaseModel):
    app_id: str = Field(min_length=1, max_length=160)


class TextBody(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    replace: bool = False


def launchable_apps(apps):
    """Keep only visible installed apps with usable IDs, excluding system targets."""
    result = []
    for app in apps:
        if not isinstance(app, dict) or app.get("visible") is not True or app.get("type") == "stub":
            continue
        app_id = app.get("id")
        if not isinstance(app_id, str) or not app_id or app_id.startswith(("com.webos.", "com.palm.")):
            continue
        title = app.get("title")
        result.append({"id": app_id, "title": title if isinstance(title, str) and title else app_id})
    return sorted(result, key=lambda app: app["title"].casefold())


class Controller:
    def __init__(self):
        self.client = None
        self.host = None
        self.phase = "disconnected"
        self.apps = []
        self.apps_unavailable = False
        self.lock = asyncio.Lock()

    async def close(self):
        client, self.client = self.client, None
        self.phase = "disconnected"
        self.apps = []
        self.apps_unavailable = False
        if client:
            # Cancel a pending handshake too: upstream disconnect only handles
            # established connections. Never leave a pairing request orphaned.
            task = getattr(client, "connect_task", None)
            if task and not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await task
            with suppress(Exception):
                await asyncio.wait_for(client.disconnect(), 3)

    def snapshot(self):
        client = self.client
        connected = bool(client and client.is_connected() and self.phase == "connected")
        if self.phase == "connected" and not connected:
            self.phase = "disconnected"
        return {
            "phase": self.phase, "host": self.host, "connected": connected,
            "current_app": client.current_appId if connected else None,
            "volume": client.volume if connected else None,
            "muted": client.muted if connected else None,
            "apps": self.apps if connected else [],
            "apps_unavailable": connected and self.apps_unavailable,
        }

    async def connect(self, host, plain_ws):
        await self.close()
        self.host, self.phase = host, "connecting"
        try:
            self.client = await WebOsClient.create(
                host, key_file_path=str(key_store_path()), without_ssl=plain_ws,
                states=["current_app", "volume", "muted"],
                timeout_connect=3, connect_retry_attempts=2,
            )
            await asyncio.wait_for(self.client.connect(), 60)
            # Some TVs allow pairing but do not expose the app inventory.
            try:
                apps = await asyncio.wait_for(self.client.get_apps_all(), 8)
            except (OSError, PyLGTVCmdException):
                apps = None
            if not self.client.is_connected():
                raise ConnectionError("TV disconnected during setup.")
            self.apps_unavailable = not isinstance(apps, list)
            if not self.apps_unavailable:
                self.apps = launchable_apps(apps)
            self.phase = "connected"
        except BaseException:
            await self.close()
            raise
        return self.snapshot()


def create_app(token: str, *, bind="127.0.0.1", port=8765, controller=None):
    validate_bind(bind)
    if len(token) < 24 or not token.isascii() or not token.isprintable():
        raise ValueError("TV_UTILS_WEB_TOKEN must be at least 24 printable ASCII characters.")
    remote = controller or Controller()
    hosts = {f"{bind}:{port}"}
    if bind == "127.0.0.1":
        hosts.add(f"localhost:{port}")

    @asynccontextmanager
    async def lifespan(app):
        yield
        await remote.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if host not in hosts or (origin and origin != f"http://{host}"):
            return JSONResponse({"detail": "Host or origin not allowed."}, status_code=403)
        if request.url.path.startswith("/api/"):
            supplied = request.headers.get("authorization", "")
            if not hmac.compare_digest(supplied.encode(), f"Bearer {token}".encode()):
                return JSONResponse({"detail": "Enter the controller access code from the laptop."}, status_code=401)
            if request.method == "POST":
                size = 0
                parts = []
                async for part in request.stream():
                    size += len(part)
                    if size > 8192:
                        return JSONResponse({"detail": "Request too large."}, status_code=413)
                    parts.append(part)
                request._body = b"".join(parts)
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
        })
        return response

    async def exclusive(operation, *, needs_connection=False):
        if remote.lock.locked():
            raise HTTPException(409, "Another TV operation is running. Please wait.")
        async with remote.lock:
            if needs_connection and not remote.snapshot()["connected"]:
                raise HTTPException(409, "TV disconnected. Reconnect before sending commands.")
            try:
                return await operation()
            except HTTPException:
                raise
            except Exception as exc:
                # Don't leak upstream payloads, device IDs, or pairing keys.
                raise HTTPException(502, "TV request failed. Check the TV is on, LG Connect Apps is enabled, and approve any pairing prompt. If needed, try legacy port 3000.") from exc

    @app.get("/api/status")
    async def status():
        return remote.snapshot()

    @app.post("/api/discover")
    async def discover_devices():
        async def operation():
            records = await asyncio.to_thread(discover, 3)
            return {"hosts": sorted({str(r["host"]) for r in records})}
        return await exclusive(operation)

    @app.post("/api/connect")
    async def connect(body: ConnectBody):
        return await exclusive(lambda: remote.connect(body.host, body.plain_ws))

    @app.post("/api/disconnect")
    async def disconnect():
        async def operation():
            await remote.close()
            return remote.snapshot()
        return await exclusive(operation)

    @app.post("/api/key")
    async def key(body: KeyBody):
        async def operation():
            await asyncio.wait_for(remote.client.button(body.button), 5)
            return {"ok": True}
        return await exclusive(operation, needs_connection=True)

    @app.post("/api/launch")
    async def launch(body: LaunchBody):
        async def operation():
            if body.app_id not in {a["id"] for a in remote.apps}:
                raise HTTPException(400, "Choose a visible app from the app list.")
            await asyncio.wait_for(remote.client.launch_app(body.app_id), 5)
            return {"ok": True}
        return await exclusive(operation, needs_connection=True)

    @app.post("/api/text")
    async def insert_text(body: TextBody):
        async def operation():
            await asyncio.wait_for(remote.client.insert_text(body.text, replace=body.replace), 5)
            return {"ok": True}
        return await exclusive(operation, needs_connection=True)

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/assets/{name}")
    async def asset(name: str):
        if name not in {"controller.css", "controller.js", "manifest.webmanifest"}:
            raise HTTPException(404)
        return FileResponse(STATIC / name)

    return app
