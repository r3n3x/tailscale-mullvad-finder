"""Opt-in, serial Tailscale exit comparison for macOS."""
from contextlib import contextmanager
import fcntl
import ipaddress
import json
from pathlib import Path
import shutil
import subprocess
import time
from dataclasses import dataclass

CLI = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
FILE = "https://proof.ovh.net/files/10Mb.dat"
CHECK = "https://am.i.mullvad.net/json"
CURL = ["/usr/bin/curl", "-q", "--noproxy", "*", "-4", "-fsS"]
STORE = Path(__file__).resolve().parent / "venv"
JOURNAL = STORE / "pending-exit.json"
NONE = "No exit selected"


def run(args, timeout):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(p.stderr.strip()[:200] or f"{args[0]} failed")
    return p.stdout


@dataclass(frozen=True)
class Exit:
    name: str
    ip: str
    identity: str
    online: bool
    mullvad: bool


DIRECT = Exit(NONE, "", "", True, False)


def public_ipv4(data):
    # Tailscale's own advertised endpoints, independent of the selected exit peer.
    addresses = set()
    for endpoint in (data.get("Self") or {}).get("Addrs") or []:
        if endpoint.count(":") != 1:
            continue
        try:
            ip = ipaddress.IPv4Address(endpoint.split(":")[0])
        except ValueError:
            continue
        if ip.is_global and not ip.is_multicast:
            addresses.add(str(ip))
    return next(iter(addresses)) if len(addresses) == 1 else None


def snapshot(with_ip=False):
    data = json.loads(run([CLI, "status", "--json"], 6))
    if data.get("BackendState") != "Running":
        raise RuntimeError("Tailscale disconnected")
    nodes, targets = {}, {}
    active = data.get("ExitNodeStatus") or {}
    current = DIRECT
    for peer in (data.get("Peer") or {}).values():
        selected = peer.get("ExitNode") or (active.get("ID") and peer.get("ID") == active["ID"])
        if not (selected or peer.get("ExitNodeOption")):
            continue
        dns = peer.get("DNSName", "").lower().rstrip(".")
        mullvad = dns.endswith(".mullvad.ts.net")
        ip = next((x for x in peer.get("TailscaleIPs") or [] if ":" not in x), "")
        name = dns.split(".")[0] if mullvad else peer.get("HostName") or dns or ip
        node = Exit(name, ip, peer.get("ID"), bool(peer.get("Online")), mullvad)
        if selected:
            if current != DIRECT or (active and active.get("ID") != node.identity):
                raise RuntimeError("Exit selection is changing")
            current = node
            if active.get("Online") is False:
                current = Exit(name, ip, node.identity, False, mullvad)
        if mullvad and (selected or node.online):
            loc = peer.get("Location") or {}
            nodes[name] = (loc.get("Country") or "Unknown", loc.get("City") or "Unknown", loc.get("CountryCode") or "")
            if node.online and ip and peer.get("ExitNodeOption"):
                targets[name] = node
    if active and current == DIRECT:
        raise RuntimeError("Exit not resolved")
    result = current, nodes, targets
    return (*result, public_ipv4(data)) if with_ip else result


def disconnect(expected):
    """Clear only the confirmed Mullvad exit and verify Tailscale is still running."""
    with lock():
        if JOURNAL.exists():
            raise RuntimeError("A comparison needs recovery. Reopen Server Finder before switching.")
        current = snapshot()[0]
        if not current.mullvad or current != expected:
            raise RuntimeError("The active exit changed. Check the status and try again.")
        select("")
        wait_for(DIRECT, external=False)
        return f"Disconnected from {current.name}. Tailscale is connected with no exit selected."


def connect(name):
    """Persist a single explicit choice. Never accept an IP from the GUI."""
    with lock():
        if JOURNAL.exists():
            raise RuntimeError("A comparison needs recovery. Reopen Server Finder before switching.")
        current, _, targets = snapshot()
        target = targets.get(name)
        if not target:
            raise RuntimeError(f"{name} is unavailable. Refresh and select another exit.")
        if current != target:
            select(target.ip)
        wait_for(target, external=False)
        try:
            verify(target)
        except Exception:
            if snapshot()[0] != target:
                raise RuntimeError("Exit changed while checking. Review the current exit above.")
            return f"Tailscale selected {name}. Mullvad could not independently verify the public exit."
        return f"Connected to {name}   ·   Verified by Tailscale and Mullvad."


def original():
    current = snapshot()[0]
    prefs = json.loads(run([CLI, "debug", "prefs"], 6))
    if not current.online or (current != DIRECT and not current.ip):
        raise RuntimeError("Original exit is unavailable. No settings changed.")
    if (prefs.get("ExitNodeID") != current.identity or
            prefs.get("ExitNodeIP") not in ("", current.ip) or
            any(v for k, v in prefs.items() if "exitnode" in k.lower()
                and k not in {"ExitNodeID", "ExitNodeIP", "ExitNodeAllowLANAccess", "InternalExitNodePrior"})):
        raise RuntimeError("Choose a fixed exit or None in Tailscale before temporarily switching exits.")
    return current


def select(ip):
    if ip and ipaddress.ip_address(ip) not in ipaddress.ip_network("100.64.0.0/10"):
        raise ValueError("Invalid Tailscale address")
    run([CLI, "set", "--exit-node=" + ip], 12)


def verify(node):
    current, _, _, ip = snapshot(with_ip=True)
    if current != node:
        raise RuntimeError("Tailscale exit changed or unavailable")
    if node.mullvad:
        info = json.loads(run(CURL + ["--max-time", "5", CHECK], 7))
        if not info.get("mullvad_exit_ip") or info.get("mullvad_exit_ip_hostname") != node.name:
            raise RuntimeError("Mullvad could not confirm " + node.name)

    return ip


def wait_for(node, cancel=None, external=True):
    deadline = time.monotonic() + 18
    while True:
        if cancel and cancel.is_set():
            raise InterruptedError("Stopped")
        try:
            if external:
                return verify(node)
            elif snapshot()[0] != node:
                raise RuntimeError("Waiting for " + node.name)
            return
        except Exception:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def transfer(cancel):
    args = CURL + ["--max-time", "35", "-o", "/dev/null", "-w",
                   "%{size_download} %{speed_download}", FILE]
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
        while p.poll() is None:
            if cancel.wait(.15):
                p.kill()
                raise InterruptedError("Stopped")
        output, error = p.communicate()
        if p.returncode:
            raise RuntimeError(error.strip()[:160] or "Download failed")
    size, speed = output.split()
    if int(size) != 10485760 or float(speed) <= 0:
        raise RuntimeError("Incomplete OVH download")
    return float(speed) * 8 / 1e6


def lock():
    handle = (STORE / "exit-test.lock").open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise RuntimeError("Another window is using the exit controls.")
    return handle


def restore(saved):
    for attempt in range(2):
        try:
            select(saved.ip)
            wait_for(saved, external=False)
            JOURNAL.unlink(missing_ok=True)
            return
        except Exception as exc:
            if attempt:
                raise RuntimeError(f"Could not confirm restoration of {saved.name}. "
                                   f"Check Tailscale now. {exc}") from exc


def recover(saved):
    with lock():
        if json.loads(JOURNAL.read_text()) != vars(saved):
            raise RuntimeError("Recovery record changed. Check Tailscale.")
        restore(saved)


@contextmanager
def direct_ping(cancel, progress):
    """Temporarily clear a fixed Mullvad exit, keeping Tailscale running."""
    with lock():
        if JOURNAL.exists():
            raise RuntimeError("Previous restoration pending. Reopen the app for recovery.")
        saved = snapshot()[0]
        if saved == DIRECT or cancel.is_set():
            yield None
            return
        if not saved.mullvad:
            raise RuntimeError("Only Mullvad exits can be paused. Your current exit was left unchanged.")
        if original() != saved or snapshot()[0] != saved:
            raise RuntimeError("Exit changed before testing. Try again.")
        if cancel.is_set():
            yield None
            return
        with JOURNAL.open("x") as f:
            json.dump(vars(saved), f)
        try:
            progress("Pausing Mullvad exit   ·   " + saved.name)
            select("")
            wait_for(DIRECT, external=False)
            yield saved
        finally:
            progress("Restoring Mullvad exit   ·   " + saved.name)
            restore(saved)


def compare(names, cancel, progress, record=None):
    with lock():
        if JOURNAL.exists():
            raise RuntimeError("Previous restoration pending. Reopen the app for recovery.")
        saved = original()
        current, _, targets = snapshot()
        if current != saved or any(n not in targets for n in names):
            raise RuntimeError("Selection changed or exit unavailable. Refresh and retry.")
        results, errors = {}, {}
        changed = False
        try:
            for i, name in enumerate(names, 1):
                if cancel.is_set():
                    break
                node = targets[name]
                prefix = f"{i}/{len(names)}   {name}"
                try:
                    progress(prefix + "   ·   Switching and verifying…")
                    if snapshot()[0] != node:
                        if not changed:
                            with JOURNAL.open("x") as f:
                                json.dump(vars(saved), f)
                            changed = True
                        select(node.ip)
                    before = wait_for(node, cancel)
                    if cancel.is_set():
                        break
                    progress(prefix + "   ·   Downloading 10 MiB from OVH…")
                    rate = transfer(cancel)
                    when = time.time()
                    after = verify(node)
                    if record:
                        record(name, rate, when, before if before == after else None)
                    results[name] = rate
                except InterruptedError:
                    break
                except Exception as exc:
                    errors[name] = str(exc)
        finally:
            if changed:
                progress("Restoring original selection   ·   " + saved.name)
                restore(saved)
        return saved, results, errors
