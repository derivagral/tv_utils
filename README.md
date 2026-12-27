# tv_utils

Use your phone or laptop as a remote for an LG webOS TV. Navigate with the D-pad,
change the volume, open an app or type a search from your browser.

A small Python bridge runs on your laptop and talks to the TV over your home network.
The browser uses plain JavaScript. No cloud account, phone app or Node build is required.

![Browser remote showing the D-pad, playback controls, app launcher and text entry](docs/remote.png)

*The screenshot uses a simulated TV. To control a real TV, follow the steps below.*

## Quick start on macOS or Linux

Use Python 3.11 or newer. Connect the laptop and TV to the same trusted home network.
On models that expose the setting, enable **LG Connect Apps** or **Mobile TV On**.

Clone or download this repository, then open its directory in a terminal.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[web]'
tv-utils serve
```

For a phone, replace the last command with the one in the
[iPhone setup](#use-from-an-iphone-on-your-home-lan).

On the laptop, open **http://127.0.0.1:8765** and paste the **controller access code** printed in
the terminal. This code protects the bridge; it is not the TV pairing key or a
TV PIN. It is remembered only for the browser tab/session. A fresh code is made
on each server start unless you set `TV_UTILS_WEB_TOKEN` to a private random value
of at least 24 printable ASCII characters. Never commit that value.

1. Click **Find TVs**, or enter the TV's LAN IPv4 address manually.
2. Click **Connect / pair**. Keep the TV on and accept its pairing prompt if one
   appears. Existing CLI pairing is reused from the same external key store.
3. Use the D-pad, Home/Back, volume/mute, playback, app buttons, and text field.
4. If the connection drops or the TV restarts, open **Connection** and connect
   again. There is no automatic retry of commands: a delayed Enter must not fire
   on a different screen.

The service maintains one TV connection shared by your open controller pages.
Connecting another TV switches that shared target. Disconnect retains the saved
pairing; Lock page only removes the browser's access code. The app list excludes
hidden apps, LG system apps, and uninstalled stubs. Home still opens the TV launcher.

The API is deliberately narrow: `/api/status`, `/api/discover`, `/api/connect`,
`/api/disconnect`, `/api/key`, `/api/launch`, `/api/text`. All API requests require
Bearer authentication. Mutations use POST. Commands are serialized and inputs
validated; the browser cannot issue arbitrary SSAP, shell, or factory commands.
No remote assets, CDNs, analytics, or third-party scripts are loaded.

### Use from an iPhone on your home LAN

Replace the example address with **the laptop’s LAN address**.

```bash
tv-utils serve --bind 192.168.1.20
```

Open **http://192.168.1.20:8765** in Safari on the phone, enter the code, then
connect to your TV's separate IP in the form. Allow incoming access for the bridge
if macOS requests it. Keep both devices on your trusted home network; don't disable
the firewall globally. The laptop must remain awake with the process running.

**Security boundary:** LAN HTTP does not encrypt the access code or commands.
Use only a trusted private network, never public Wi-Fi, and never
port-forward it or the TV ports. Host/Origin checks and the access code protect
against unintended browser access; they do not replace TLS. Only loopback or a
specific RFC1918 bind address is accepted (not `0.0.0.0`). Private IPv4 TV targets
only; hostname/IPv6 support is deferred. One controller code grants control to
every person holding it: this is a household tool, not a multi-user auth system.

Safari's **Share → Add to Home Screen** provides the no-App-Store path (enable
**Open as Web App** if offered). The manifest requests a standalone window. This
release is an online web remote, not an offline PWA: no service worker, background
operation, or direct iPhone-to-TV connection. You may need to re-enter the controller
code when opening it from the Home Screen. For a longer-lived setup, add trusted
HTTPS or a private VPN with HTTPS support and move the Python bridge to an always-on
machine. A native iOS wrapper is optional later, not required for this interface.

Reference: [Apple: open a website as an iPhone web app](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/ios).

## Command line and diagnostics

The same install includes a CLI. For a CLI-only setup, run `python -m pip install -e .`
in the virtual environment and skip `tv-utils serve`. Discovery uses SSDP. The probe
checks ports 3000 and 3001 and reads device details, installed apps and inputs.
Keep probe reports private because they contain device identifiers.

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

### Control commands

```bash
tv-utils status 192.168.1.50
tv-utils apps 192.168.1.50
tv-utils launch 192.168.1.50 youtube.leanback.v4
tv-utils key 192.168.1.50 HOME
tv-utils key 192.168.1.50 PLAY
tv-utils text 192.168.1.50 "columbo"
```

The CLI and browser share a button allowlist for navigation, playback and volume.
Service-menu buttons are excluded. The CLI accepts a wider set of app IDs than the
browser, so only launch apps you recognize.

`apps` provides the installed IDs to pass to `launch`; IDs vary by firmware and
region. Text is delivered to the active webOS input field, so focus a search box
first.

Pairing keys use the OS application-data directory by default. On macOS that is
under `~/Library/Application Support/tv_utils/`; they are not stored in this
checkout. Set `TV_UTILS_DATA_DIR` to override that location.

## Troubleshooting

- **Controller unavailable:** check the laptop's address, that `serve` is still
  running, the bind address, VPN/local-network policy, and the laptop firewall.
- **401 / code rejected:** use the code from the currently running process.
- **TV request failed:** confirm the TV is on, LG Connect Apps is enabled, and
  approve its prompt. If needed, explicitly select legacy plaintext port 3000.
- **App list unavailable** — You can still use the remote buttons. Press Home to
  open the TV launcher or reconnect to retry loading the app list.
- **TV turned off:** this version has no Wake-on-LAN button; turn it on with the
  physical remote and reconnect.
- **Text has no effect:** focus an input field on the TV. An app's custom keyboard
  may not accept webOS text injection even when direction keys work.
- **Reports:** the CLI `probe` currently includes private IPs, UUIDs and MAC/device
  identifiers. Reports are Git-ignored by default but not redacted; inspect them
  before sharing. The browser uses a minimal status response instead of raw reports.

## Development

```bash
python -m pip install -e '.[web,dev]'
pytest
ruff check .
```

The web tests use a fake TV (no LAN access). They cover authentication, Host/Origin
checks, target validation, command allowlists, pairing cleanup and safe failures.
Static assets are included in built wheels.
