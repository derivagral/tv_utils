# tv_utils

Local-first diagnostics and control for LG webOS TVs. The initial goal is to
learn what each TV exposes over the LAN before installing a webOS app or trying
root-only tooling.

The MVP can:

- discover likely webOS TVs using SSDP;
- test the usual secure and plaintext webOS control ports;
- pair with a TV and keep its client key outside the repository;
- collect a sanitized model/firmware/capability report;
- inspect apps, inputs, foreground app, volume, and mute state;
- launch an installed app;
- send a validated remote-control button or text.

It deliberately excludes calibration, service-menu, reboot, firmware, and root
operations.

## Install on macOS or Linux

Python 3.11 or newer is required.

```bash
git clone https://github.com/derivagral/tv_utils.git
cd tv_utils
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
```

Make sure the laptop and TV are on the same LAN. On models that expose the
setting, enable **LG Connect Apps** or **Mobile TV On**.

## First run

```bash
# Discovery is convenient but not required.
tv-utils discover

# The TV should show a pairing prompt. Use its IP from the TV or router.
tv-utils pair 192.168.1.50

# Read-only inventory written to stdout.
tv-utils probe 192.168.1.50

# Save the report if desired.
tv-utils probe 192.168.1.50 --output reports/living-room.json
```

Newer TVs normally use secure WebSocket port 3001. If an older TV only exposes
port 3000, add `--plain-ws` to commands that connect.

## Control commands

```bash
tv-utils status 192.168.1.50
tv-utils apps 192.168.1.50
tv-utils launch 192.168.1.50 youtube.leanback.v4
tv-utils key 192.168.1.50 HOME
tv-utils key 192.168.1.50 PLAY
tv-utils text 192.168.1.50 "columbo"
```

`apps` provides the installed IDs to pass to `launch`; IDs vary by firmware and
region. Text is delivered to the active webOS input field, so focus a search box
first.

Pairing keys use the OS application-data directory by default. On macOS that is
under `~/Library/Application Support/tv_utils/`; they are not stored in this
checkout. Set `TV_UTILS_DATA_DIR` to override that location.

## Development

```bash
pytest
ruff check .
```

The next layer should be a loopback-only local HTTP service and phone-friendly
remote. A webOS dashboard can be added later, but it cannot remain foregrounded
while Netflix or YouTube is running.

