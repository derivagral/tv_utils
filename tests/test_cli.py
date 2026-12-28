from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest
from typer.testing import CliRunner

from tv_utils.cli import app


@pytest.mark.parametrize("button", ["IN_START", "ez_adjust", "UNKNOWN"])
def test_rejects_unsupported_key_before_connecting(button):
    with patch("tv_utils.cli.connected_client") as connect:
        result = CliRunner().invoke(app, ["key", "192.168.1.50", button])
    assert result.exit_code == 2
    assert "Unsupported button" in result.output
    connect.assert_not_called()


def test_key_normalized_before_sending():
    tv = AsyncMock()

    @asynccontextmanager
    async def connect(host, *, plain_ws):
        yield tv

    with patch("tv_utils.cli.connected_client", connect):
        result = CliRunner().invoke(app, ["key", "192.168.1.50", "left"])
    assert result.exit_code == 0
    tv.button.assert_awaited_once_with("LEFT")
