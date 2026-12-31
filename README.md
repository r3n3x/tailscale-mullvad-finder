![Tailscale × Mullvad — Which exit is faster? Exit Finder for macOS](docs/exit-finder-social.jpg)

# Tailscale Mullvad Exit Node Finder (Ping-Test and Speed-Test) for macOS

Find, test and select the Mullvad exit nodes available to this Mac through Tailscale. Filter by region or country, compare download speeds, and see which results came from your current connection. The Mullvad VPN desktop client is **not required**.

This project began as a Tailscale adaptation of **[Mullvad Server Finder by Lichiel Cruz](https://github.com/Lichiel/Mullvad-Server-Finder)**. This distribution contains the separately implemented Tailscale interface and tools. See [Origins and credits](#origins-and-credits). This is an independent project, unaffiliated with Mullvad or Tailscale.

**[Version 1.1.0](https://github.com/r3n3x/tailscale-mullvad-finder/releases/tag/v1.1.0)** · [Install](#install-and-launch) · [Update an existing installation](#update-troubleshoot-or-remove)

Upgrading from the original Tk interface? Quit the app and run the update steps below, including `./install.sh`. The new interface needs PyObjC. Your saved measurements stay in place.

## Screenshots

Exit Finder follows the macOS appearance automatically. Both screenshots use sample data with the connection IP hidden.

### Light mode

![Light mode showing the recommended region, an active Stockholm exit, ping times and download speeds](docs/screenshots/light.png)

### Dark mode

![Dark mode with three exit nodes selected for a speed comparison](docs/screenshots/dark.png)

## Before installing

- A Mac with a graphical desktop. Tested on Apple silicon with Python 3.13, AppKit, WebKit and Tk 9. Intel Macs are unverified. Windows and Linux are unsupported.
- [Tailscale for macOS](https://tailscale.com/download/mac), signed in and connected. Your tailnet needs the [Mullvad exit nodes add-on](https://tailscale.com/docs/features/exit-nodes/mullvad-exit-nodes) and this device must have access. You can start with or without an exit selected.
- Git and the Apple Command Line Tools. If missing, run `xcode-select --install` and finish the macOS prompt.
- [uv](https://docs.astral.sh/uv/getting-started/installation/). With Homebrew already installed, run `brew install uv`. The installer uses uv-managed Python 3.13 and a project-local environment. You do not need global `python` or `pip` commands.

## Install and launch

In Terminal, choose a permanent location for the checkout. The launcher reads files from it on every start.

```bash
mkdir -p "$HOME/Developer"
cd "$HOME/Developer"
git clone https://github.com/r3n3x/tailscale-mullvad-finder.git
cd tailscale-mullvad-finder
./install.sh
venv/bin/python -B scripts/check_connection.py
./start.command
```

The installer may download Python and installs the PyObjC WebKit bindings and the classic Tk theme from PyPI. It links the bundled Tcl/Tk libraries inside `venv` if needed, then checks imports and opens a hidden Tk window. The connection check reports counts without printing your addresses. Neither step changes routes. Opening the GUI reads Tailscale status and requests Mullvad's public directory.

**Optional Dock launcher** — From the checkout, run the following once.

```bash
./install-app.sh
open "$HOME/Applications/Tailscale Mullvad Finder.app"
```

Right-click its Dock icon and choose **Options → Keep in Dock**. This builds a locally signed launcher in your user Applications folder. Keep the checkout and its Python environment in place. You can also double-click `start.command` in Finder. Only use one running instance during tests.

### Ask an AI agent to install it

> Read README.md and AGENTS.md in https://github.com/r3n3x/tailscale-mullvad-finder. Check for an existing checkout before cloning. Follow the macOS install steps, verify WebKit and Tk, run the offline tests and the read-only Tailscale check, and set up the optional user Applications launcher. Report the checkout path and whether exits are available. Leave VPN routing unchanged, keep personal data private, and let me handle sign-in or any paid account changes.

## Desktop interface

The local WebKit view follows the macOS appearance while the window is open. It uses the bundled HTML and does not start a web server. **Favorites** are saved locally in macOS preferences. **Tested** shows exits with measurements. The eye beside Connection IPv4 reveals the masked address. The details button on each row shows saved IPs, replies, exit during ping and test dates, including values hidden at narrow widths.

Choose a region in the sidebar or press Command-F to search. Select rows to change **Ping visible** to **Ping selected**. Clear the selection to test the filtered list again. **Recent downloads** shows the last three manual tests. The classic interface is available with `FINDER_CLASSIC=1 ./start.command`.

### Help & About

Click **Help & About** for usage notes, refresh timing, credits and versions. Created by [René F. Bernard](https://x.com/rene05x). The installed code version comes from `VERSION`. The panel checks the public GitHub API for the latest stable release and caches a successful response for one hour. Use the refresh icon there for a new check. If no release exists, the panel identifies the public main commit. It never installs updates automatically.

The region marked **Recommended** opens by default. The app looks up the unique public IPv4 in Tailscale’s local endpoint data against a local copy of [DB-IP IP to Country Lite](https://db-ip.com/db/download/ip-to-country-lite), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The compressed country file downloads over HTTPS into `~/Library/Caches/io.github.r3n3x.tailscale-mullvad-finder/` and refreshes monthly. The lookup does not submit the address to an external service. A missing or ambiguous address, unavailable data or a region with no exits prompts manual selection. Tailscale’s endpoint can reflect a shared network or another VPN, so this is an estimate. Manual region choices take priority for the session.

## Choose an exit

1. Check the status line for the selected exit and the connection IPv4. **Refresh** reads Tailscale and matches exits to [Mullvad's public WireGuard directory](https://api.mullvad.net/www/relays/all/). The open app detects changes to Tailscale's exit list and rebuilds region filters. An unrecognized location appears under **Other / unknown**.
2. Filter by region and country, or search for a city or hostname. **Ping visible** tests the filtered rows. **Ping selected** tests a selection made with Command or Shift. Double-click copies a hostname.
3. Sort **Ping** for a shortlist. Three ICMP probes target the public relay address through your current route. No reply can mean ICMP is filtered. A low ping alone does not establish download speed.
4. **Test current download** measures the active route, regardless of the highlighted row. **Compare selected** tries selected exits one at a time, checks the exit hostname with [Mullvad](https://am.i.mullvad.net/json), downloads [10 MiB from OVH](https://proof.ovh.net/files/10Mb.dat) per completed test, then tries to restore the initial selection. Results describe one path to one test host. They vary with time and load.
5. **Connect** makes one exit the persistent selection. **Disconnect exit** clears the active Mullvad exit while keeping Tailscale running.

### Routing and recovery

**Changing exits affects internet traffic for the entire Mac.** Connections can be interrupted. **Pause exit during ping** temporarily uses the normal internet route for all apps, which may expose your regular public IP. Leave this option off if that is unacceptable. Plain pings can be skewed by the active exit. The download comparison does not require manually disconnecting first.

Use a fixed exit or no exit for temporary tests. Avoid manually changing routes during a run. **Stop** or a normal quit requests restoration for temporary tests. A crash, loss of Tailscale access or force quit can prevent restoration. Check Tailscale immediately. Reopen the same checkout for the saved recovery prompt or select your intended exit manually. Resolve pending recovery before moving the checkout or rebuilding the environment.

## Results and privacy

- **Last speed test** uses local time. Click ⓘ on a row for the addresses and times of its ping and speed results. The most recent successful speed can remain visible after a failed retest. Check its timestamp.
- **Same IP**, **Different IP** and **Unknown** compare each result with the unique public IPv4 reported by Tailscale for this Mac's own endpoints. This is a connection hint, not proof of network identity. Dynamic IP changes, shared networks and other VPNs can affect it. Missing, ambiguous or inconsistent measurements are marked unknown. Only matching results receive a table rank.
- Local SQLite storage at `~/Library/Application Support/Mullvad Server Finder/results.sqlite3` holds the latest measurements per server and the last three manual downloads. **It includes public IP addresses, exit names and timestamps.** Other local installations using this path share these results. Do not post the database, raw status JSON or unredacted screenshots in issues.
- The ignored `venv/` folder holds the public relay cache (up to seven days), lock and pending recovery file. The app uses the local Tailscale CLI, Mullvad, tested relays, OVH, DB-IP for the country table and GitHub for version checks. The connection check and download use IPv4 and bypass HTTP proxy settings. There is no GitHub upload of results.

## Update, troubleshoot or remove

Quit the app after any temporary test finishes. From the checkout run:

```bash
git status --short
git pull --ff-only
./install.sh
venv/bin/python -B -m unittest discover -s tests -v
```

If you have local edits, review them before pulling. Reopen the app to load new Python code. Rebuild the optional launcher only if you move the checkout or the launcher instructions change. Move the previous .app aside first.

| Symptom | What to do |
| --- | --- |
| Missing `WebKit`, `AppKit` or `objc` | Run `./install.sh` in the checkout used by the launcher, then reopen the app. |
| Missing `_tkinter` or `init.tcl` | Confirm uv is installed. With the app closed and recovery resolved, rename an incompatible `venv` to an unused backup name, then rerun `./install.sh`. |
| No selectable exits | Check Tailscale sign-in, device access and the add-on. Run `venv/bin/python -B scripts/check_connection.py` again. The CLI can be on PATH or inside /Applications/Tailscale.app. |
| DNS timeout or missing ping addresses | Click Refresh after connectivity returns. Cached addresses may work. The Tailscale list can still load without the directory. |
| Verification or download failed | Check Tailscale's current exit and access to Mullvad and OVH. A failed verification is not a speed measurement. |
| Launcher cannot open | Run `./start.command` in Terminal for diagnostics. Check folder permissions and whether the checkout moved. |
| Troubles after a crash | Check the actual exit in Tailscale first. Keep `venv/pending-exit.json` until the recovery is resolved. |

To uninstall, quit after checking the desired exit, remove the optional launcher and remove the checkout if it has no work you need. The results database remains unless you separately remove the application support folder. Do that only if no other installation needs the data.

## Origins and credits

Thank you to **Lichiel Cruz ([@Lichiel](https://github.com/Lichiel))**, author of [Mullvad Server Finder](https://github.com/Lichiel/Mullvad-Server-Finder/tree/5b803f247d91cf6edcd41046368a275470c83bee). Work started in a checkout of that project. Its idea of filtering, testing and choosing Mullvad servers inspired this version. The Tailscale edition uses its own GUI, discovery, tests, routing and storage. It runs independently of the original project.

The [upstream README](https://github.com/Lichiel/Mullvad-Server-Finder/blob/5b803f247d91cf6edcd41046368a275470c83bee/readme.md#license) declares MIT and references a LICENSE file absent from that revision. This repository does not redistribute the original Python files, icon or screenshots. Its licensing statement applies only to this distribution.

The installer obtains [sv-ttk by rdbende](https://github.com/rdbende/Sun-Valley-ttk-theme) separately. Python, Tcl/Tk, Tailscale, uv and other external software remain under their own terms.

Maintainers and installation agents should read [AGENTS.md](AGENTS.md). See [RELEASING.md](RELEASING.md) for the versioning and release process.

## License

Tailscale Mullvad Finder is licensed under the [MIT License](LICENSE). Copyright © 2026 r3n3x.
