import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from bscpylgtv import PyLGTVCmdException

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from tv_utils.server import Controller, create_app

TOKEN = "test-controller-token-1234567890"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def remote():
    r = Controller()
    r.client = AsyncMock()
    r.client.is_connected = lambda: True
    r.client.current_appId = "netflix"
    r.client.volume = 12
    r.client.muted = False
    r.client.connect_task = None
    r.apps = [{"id": "netflix", "title": "Netflix"}]
    r.phase = "connected"
    r.host = "192.168.1.50"
    return r


@pytest.fixture
def client(remote):
    with TestClient(create_app(TOKEN, controller=remote), base_url="http://127.0.0.1:8765") as c:
        yield c


def test_auth_host_origin_and_assets(client):
    assert client.get("/").status_code == 200
    for path in ("controller.css", "controller.js", "manifest.webmanifest"):
        assert client.get(f"/assets/{path}").status_code == 200
    assert client.get("/api/status").status_code == 401
    assert client.post("/api/key", json={"button": "HOME"}).status_code == 401
    assert client.get("/api/status", headers=AUTH).status_code == 200
    assert client.get("/", headers={"Host": "evil.example:8765"}).status_code == 403
    assert client.post("/api/key", headers={**AUTH, "Origin": "http://evil.example"}, json={"button": "HOME"}).status_code == 403
    assert client.get("/assets/pairing.sqlite").status_code == 404
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]


def test_commands_and_allowlists(client, remote):
    assert client.post("/api/key", headers=AUTH, json={"button": "left"}).status_code == 200
    remote.client.button.assert_awaited_once_with("LEFT")
    for key in ("IN_START", "EZ_ADJUST", "UNKNOWN"):
        assert client.post("/api/key", headers=AUTH, json={"button": key}).status_code == 422
    remote.client.button.assert_awaited_once_with("LEFT")
    assert client.post("/api/launch", headers=AUTH, json={"app_id": "netflix"}).status_code == 200
    assert client.post("/api/launch", headers=AUTH, json={"app_id": "com.webos.app.factorywin"}).status_code == 400
    assert client.post("/api/text", headers=AUTH, json={"text": "hello", "replace": True}).status_code == 200
    remote.client.insert_text.assert_awaited_once_with("hello", replace=True)
    assert client.post("/api/text", headers=AUTH, json={"text": "x" * 501}).status_code == 422
    assert client.post("/api/text", headers=AUTH, content=b"x" * 9000).status_code == 413


def test_discovery_returns_unique_hosts_only(client):
    records = [{"host": "192.168.1.50", "usn": "private-id"}] * 2
    with patch("tv_utils.server.discover", return_value=records):
        result = client.post("/api/discover", headers=AUTH, json={})
    assert result.json() == {"hosts": ["192.168.1.50"]}


def test_busy_rejects_command_without_sending(client, remote):
    with patch.object(remote.lock, "locked", return_value=True):
        assert client.post("/api/key", headers=AUTH, json={"button": "HOME"}).status_code == 409
    remote.client.button.assert_not_awaited()


@pytest.mark.parametrize("host", ["127.0.0.1", "169.254.169.254", "8.8.8.8", "evil.example", "http://192.168.1.1/", "::1"])
def test_only_private_tv_addresses(client, host):
    assert client.post("/api/connect", headers=AUTH, json={"host": host}).status_code == 422


def test_disconnected_commands_and_errors(client, remote):
    remote.phase = "disconnected"
    assert client.post("/api/key", headers=AUTH, json={"button": "HOME"}).status_code == 409
    remote.phase = "connected"
    remote.client.button.side_effect = OSError("secret-client-key")
    result = client.post("/api/key", headers=AUTH, json={"button": "HOME"})
    assert result.status_code == 502
    assert "secret-client-key" not in result.text


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setenv("TV_UTILS_DATA_DIR", str(tmp_path))
    fake = AsyncMock()
    fake.is_connected = lambda: True
    fake.current_appId, fake.volume, fake.muted = "netflix", 10, False
    fake.connect_task = None
    return fake


def test_connect_reuses_store_and_filters_apps(client, fake, tmp_path):
    fake.get_apps_all.return_value = [
        None, {"visible": True}, {"visible": True, "id": 42},
        {"id": "netflix", "title": "Netflix", "visible": True, "type": "native"},
        {"id": "com.webos.app.factorywin", "visible": True},
        {"id": "hidden", "visible": False}, {"id": "stub", "visible": True, "type": "stub"},
    ]
    with patch("tv_utils.server.WebOsClient.create", new=AsyncMock(return_value=fake)) as factory:
        result = client.post("/api/connect", headers=AUTH, json={"host": "192.168.1.50"})
        assert result.status_code == 200
        assert result.json()["apps"] == [{"id": "netflix", "title": "Netflix"}]
        assert factory.call_args.kwargs["key_file_path"] == str(tmp_path / "pairing.sqlite")
        assert factory.call_args.kwargs["without_ssl"] is False
    assert client.post("/api/disconnect", headers=AUTH, json={}).json()["phase"] == "disconnected"


@pytest.mark.parametrize("failure", [TimeoutError(), PyLGTVCmdException("private details"), None])
def test_app_list_failure_keeps_keys_usable_but_clears_previous_apps(client, fake, failure):
    fake.get_apps_all.side_effect = [failure, []]
    with patch("tv_utils.server.WebOsClient.create", return_value=fake):
        result = client.post("/api/connect", headers=AUTH, json={"host": "192.168.1.51"})
        assert result.status_code == 200
        assert result.json()["connected"]
        assert result.json()["apps_unavailable"]
        assert result.json()["apps"] == []
        assert "private details" not in result.text
        fake.disconnect.assert_not_awaited()
        assert client.post("/api/key", headers=AUTH, json={"button": "HOME"}).status_code == 200
        fake.button.assert_awaited_once_with("HOME")
        launch = client.post("/api/launch", headers=AUTH, json={"app_id": "netflix"})
        assert launch.status_code == 400
        fake.launch_app.assert_not_awaited()

        retry = client.post("/api/connect", headers=AUTH, json={"host": "192.168.1.51"})
        assert retry.json()["apps"] == []
        assert not retry.json()["apps_unavailable"]


def test_disconnect_during_app_lookup_fails_connection(client, fake):
    fake.get_apps_all.side_effect = OSError()
    fake.is_connected = lambda: False
    with patch("tv_utils.server.WebOsClient.create", return_value=fake):
        result = client.post("/api/connect", headers=AUTH, json={"host": "192.168.1.51"})
    assert result.status_code == 502
    assert not client.get("/api/status", headers=AUTH).json()["connected"]
    fake.disconnect.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_connection_cleanup():
    r = Controller()
    fake = AsyncMock()
    fake.connect.side_effect = TimeoutError()
    fake.connect_task = None
    with (
        patch("tv_utils.server.WebOsClient.create", return_value=fake),
        pytest.raises(TimeoutError),
    ):
        await r.connect("192.168.1.50", False)
    assert r.client is None
    assert r.phase == "disconnected"
    fake.disconnect.assert_awaited_once()


@pytest.mark.asyncio
async def test_pending_handshake_cancelled():
    r = Controller()
    fake = AsyncMock()
    task = asyncio.create_task(asyncio.sleep(3600))
    fake.connect_task = task
    r.client = fake
    await r.close()
    assert task.cancelled()


def test_bind_and_token():
    with pytest.raises(ValueError):
        create_app("short")
    with pytest.raises(ValueError):
        create_app(TOKEN, bind="0.0.0.0")
    with TestClient(create_app(TOKEN, bind="192.168.1.20"), base_url="http://192.168.1.20:8765") as c:
        assert c.get("/api/status", headers=AUTH).status_code == 200
