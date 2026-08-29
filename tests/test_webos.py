from typing import Any, ClassVar

import pytest

from tv_utils import webos


class FakeClient:
    hello_info: ClassVar[dict[str, str]] = {"deviceUUID": "uuid:test"}

    async def get_system_info(self) -> dict[str, str]:
        return {"modelName": "TEST-TV"}

    async def get_software_info(self) -> dict[str, str]:
        return {"major_ver": "7", "minor_ver": "4"}

    async def get_apps_all(self) -> list[dict[str, str]]:
        return [{"id": "youtube.leanback.v4", "title": "YouTube"}]

    async def get_inputs(self) -> list[dict[str, str]]:
        return [{"id": "HDMI_1", "label": "Laptop"}]

    async def get_current_app(self) -> str:
        return "youtube.leanback.v4"


@pytest.mark.asyncio
async def test_collect_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_port(host: str, port: int, timeout: float = 1.0) -> bool:
        assert host == "192.168.1.50"
        return port == 3001

    monkeypatch.setattr(webos, "test_tcp_port", fake_port)
    result: dict[str, Any] = await webos.collect_probe(FakeClient(), "192.168.1.50")  # type: ignore[arg-type]

    assert result["ports"] == {"3000_plain_ws": False, "3001_secure_ws": True}
    assert result["current_app"] == "youtube.leanback.v4"
    assert result["software"]["major_ver"] == "7"
