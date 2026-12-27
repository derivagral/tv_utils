"""Command-line interface."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Annotated, Any

import typer

from .discovery import discover as discover_ssdp
from .discovery import unique_hosts
from .webos import collect_probe, connected_client, validate_button

app = typer.Typer(
    no_args_is_help=True,
    help="Local diagnostics and control for LG webOS TVs.",
)


def print_json(value: Any) -> None:
    typer.echo(json.dumps(value, indent=2, sort_keys=True, default=str))


def run(coroutine: Any) -> Any:
    try:
        return asyncio.run(coroutine)
    except KeyboardInterrupt:
        raise typer.Exit(130) from None
    except Exception as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command("discover")
def discover_command(
    timeout: float = typer.Option(3.0, min=0.25, max=30.0, help="Discovery window in seconds."),
) -> None:
    """Find likely LG/webOS devices on the current LAN."""
    records = discover_ssdp(timeout)
    print_json({"hosts": unique_hosts(records), "responses": records})


@app.command()
def pair(
    host: str = typer.Argument(..., help="TV IP address or resolvable hostname."),
    plain_ws: bool = typer.Option(False, help="Use plaintext WebSocket port 3000."),
) -> None:
    """Pair with a TV and persist its client key outside the repository."""

    async def operation() -> None:
        async with connected_client(host, plain_ws=plain_ws):
            typer.echo(f"paired with {host}")

    run(operation())


@app.command()
def probe(
    host: str = typer.Argument(..., help="TV IP address or resolvable hostname."),
    output: Annotated[Path | None, typer.Option(help="Optional JSON report path.")] = None,
    plain_ws: bool = typer.Option(False, help="Use plaintext WebSocket port 3000."),
) -> None:
    """Collect a read-only device, port, application, and input report."""

    async def operation() -> dict[str, Any]:
        async with connected_client(host, plain_ws=plain_ws, hello=True) as client:
            return await collect_probe(client, host)

    report = run(operation())
    rendered = json.dumps(report, indent=2, sort_keys=True, default=str) + "\n"
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
        typer.echo(str(output))
    else:
        typer.echo(rendered, nl=False)


@app.command()
def status(
    host: str = typer.Argument(...),
    plain_ws: bool = typer.Option(False, help="Use plaintext WebSocket port 3000."),
) -> None:
    """Show the current foreground app, volume, mute, and power state."""

    async def operation() -> dict[str, Any]:
        states = ["power", "current_app", "muted", "volume"]
        async with connected_client(host, plain_ws=plain_ws, states=states) as client:
            await asyncio.sleep(0.25)
            return {
                "host": host,
                "power": client.power_state,
                "current_app": client.current_appId,
                "muted": client.muted,
                "volume": client.volume,
            }

    print_json(run(operation()))


@app.command("apps")
def apps_command(
    host: str = typer.Argument(...),
    include_hidden: bool = typer.Option(False, help="Include hidden applications."),
    plain_ws: bool = typer.Option(False, help="Use plaintext WebSocket port 3000."),
) -> None:
    """List application IDs available for launch."""

    async def operation() -> Any:
        async with connected_client(host, plain_ws=plain_ws) as client:
            return await (client.get_apps_all() if include_hidden else client.get_apps())

    print_json(run(operation()))


@app.command()
def launch(
    host: str = typer.Argument(...),
    app_id: str = typer.Argument(..., help="Application ID returned by the apps command."),
    plain_ws: bool = typer.Option(False, help="Use plaintext WebSocket port 3000."),
) -> None:
    """Launch one installed application."""

    async def operation() -> Any:
        async with connected_client(host, plain_ws=plain_ws) as client:
            return await client.launch_app(app_id)

    print_json(run(operation()))


@app.command()
def key(
    host: str = typer.Argument(...),
    button: str = typer.Argument(..., help="Remote button, such as HOME, LEFT, ENTER, or PLAY."),
    plain_ws: bool = typer.Option(False, help="Use plaintext WebSocket port 3000."),
) -> None:
    """Send one validated remote-control button."""
    try:
        button = validate_button(button)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="BUTTON") from exc

    async def operation() -> None:
        async with connected_client(host, plain_ws=plain_ws) as client:
            await client.button(button)

    run(operation())


@app.command()
def text(
    host: str = typer.Argument(...),
    value: str = typer.Argument(..., help="Text to insert into the active webOS input field."),
    replace: bool = typer.Option(False, help="Replace existing input text where supported."),
    plain_ws: bool = typer.Option(False, help="Use plaintext WebSocket port 3000."),
) -> None:
    """Insert text into the currently focused webOS input field."""

    async def operation() -> None:
        async with connected_client(host, plain_ws=plain_ws) as client:
            await client.insert_text(value, replace=replace)

    run(operation())


@app.command()
def serve(
    bind: str = typer.Option("127.0.0.1", help="Laptop IPv4 address; loopback by default."),
    port: int = typer.Option(8765, min=1024, max=65535),
) -> None:
    """Start the browser remote (requires the web extra; see README)."""
    import os
    import secrets

    try:
        import uvicorn

        from .server import create_app, validate_bind
    except ImportError:
        typer.echo("Install the browser extra: python -m pip install -e '.[web]'", err=True)
        raise typer.Exit(1) from None

    try:
        validate_bind(bind)
        token = os.environ.get("TV_UTILS_WEB_TOKEN") or secrets.token_urlsafe(24)
        web_app = create_app(token, bind=bind, port=port)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Open http://{bind}:{port}")
    typer.echo(f"Controller access code: {token}")
    typer.echo("Keep this code private. TV pairing keys never go to the browser.")
    if bind != "127.0.0.1":
        typer.echo("LAN HTTP is unencrypted: trusted home LAN only. Do not port-forward.")
    uvicorn.run(web_app, host=bind, port=port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    app()
