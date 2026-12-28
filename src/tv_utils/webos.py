"""Conservative wrapper around bscpylgtv."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from bscpylgtv import WebOsClient

from .config import key_store_path

REMOTE_KEYS = frozenset({
    "UP", "DOWN", "LEFT", "RIGHT", "ENTER", "BACK", "HOME",
    "PLAY", "PAUSE", "STOP", "REWIND", "FASTFORWARD", "VOLUMEUP", "VOLUMEDOWN", "MUTE",
})


def validate_button(value: str) -> str:
    button = value.upper()
    if button not in REMOTE_KEYS:
        raise ValueError("Unsupported button. Choose from " + ", ".join(sorted(REMOTE_KEYS)))
    return button


@asynccontextmanager
async def connected_client(
    host: str,
    *,
    plain_ws: bool = False,
    states: list[str] | None = None,
    hello: bool = False,
) -> AsyncIterator[WebOsClient]:
    """Connect using an external key store and always close the socket."""
    client = await WebOsClient.create(
        host,
        key_file_path=str(key_store_path()),
        without_ssl=plain_ws,
        states=states or [],
        get_hello_info=hello,
        ping_interval=None,
    )
    try:
        await client.connect()
        yield client
    finally:
        await client.disconnect()


async def test_tcp_port(host: str, port: int, timeout: float = 1.0) -> bool:
    """Test one TCP port without attempting protocol registration."""
    try:
        _reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, TimeoutError):
        return False
    writer.close()
    await writer.wait_closed()
    return True


async def collect_probe(client: WebOsClient, host: str) -> dict[str, Any]:
    """Collect read-only device and application information."""
    system_info, software_info, apps, inputs, current_app = await asyncio.gather(
        client.get_system_info(),
        client.get_software_info(),
        client.get_apps_all(),
        client.get_inputs(),
        client.get_current_app(),
    )
    ports = await asyncio.gather(test_tcp_port(host, 3000), test_tcp_port(host, 3001))

    return {
        "host": host,
        "ports": {"3000_plain_ws": ports[0], "3001_secure_ws": ports[1]},
        "system": system_info,
        "software": software_info,
        "hello": client.hello_info,
        "current_app": current_app,
        "apps": apps,
        "inputs": inputs,
    }
