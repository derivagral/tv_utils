"""Small dependency-free SSDP discovery probe."""

from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Iterable

SSDP_ADDRESS = ("239.255.255.250", 1900)
SSDP_REQUEST = (\
    "M-SEARCH * HTTP/1.1\r\n"
    "HOST: 239.255.255.250:1900\r\n"
    'MAN: "ssdp:discover"\r\n'
    "MX: 2\r\n"
    "ST: ssdp:all\r\n\r\n"
).encode("ascii")


def parse_ssdp_response(payload: bytes, peer: tuple[str, int]) -> dict[str, str | int]:
    """Turn an SSDP response into a small normalized record."""
    text = payload.decode("utf-8", errors="replace")
    headers: dict[str, str] = {}
    for line in text.replace("\r\n", "\n").split("\n")[1:]:
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        headers[name.strip().lower()] = value.strip()

    return {
        "host": str(ipaddress.ip_address(peer[0])),
        "port": peer[1],
        "location": headers.get("location", ""),
        "server": headers.get("server", ""),
        "st": headers.get("st", ""),
        "usn": headers.get("usn", ""),
    }


def _looks_like_lg_webos(record: dict[str, str | int]) -> bool:
    haystack = " ".join(str(value).lower() for value in record.values())
    return any(marker in haystack for marker in ("webos", "lge", "lg electron"))


def discover(timeout: float = 3.0) -> list[dict[str, str | int]]:
    """Discover likely LG/webOS devices using one bounded SSDP request."""
    deadline = time.monotonic() + timeout
    records: dict[tuple[str, str], dict[str, str | int]] = {}

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.settimeout(min(0.25, timeout))
        sock.sendto(SSDP_REQUEST, SSDP_ADDRESS)

        while time.monotonic() < deadline:
            try:
                payload, peer = sock.recvfrom(64 * 1024)
            except TimeoutError:
                continue
            record = parse_ssdp_response(payload, peer)
            if _looks_like_lg_webos(record):
                key = (str(record["host"]), str(record["usn"] or record["location"]))
                records[key] = record

    return sorted(records.values(), key=lambda record: (str(record["host"]), str(record["usn"])))


def unique_hosts(records: Iterable[dict[str, str | int]]) -> list[str]:
    """Return sorted unique host addresses from discovery records."""
    return sorted({str(record["host"]) for record in records})

