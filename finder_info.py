"""Read-only version checks and local lookups against the DB-IP country dataset."""
import datetime
import gzip
import ipaddress
import json
from pathlib import Path
import re
import socket
import subprocess
import tempfile

from regions import REGION

VERSION = Path(__file__).with_name("VERSION").read_text().strip()
REPO = "r3n3x/tailscale-mullvad-finder"
API = "https://api.github.com/repos/" + REPO
LINKS = {
    "project": "https://github.com/" + REPO,
    "releases": "https://github.com/" + REPO + "/releases",
    "profile": "https://x.com/rene05x",
    "upstream": "https://github.com/Lichiel/Mullvad-Server-Finder",
    "dbip": "https://db-ip.com/db/download/ip-to-country-lite",
    "license": "https://creativecommons.org/licenses/by/4.0/",
}
CACHE = Path.home() / "Library/Caches/io.github.r3n3x.tailscale-mullvad-finder"
CURL = ["/usr/bin/curl", "-q", "-sS", "--connect-timeout", "4", "--max-time", "12",
        "--proto", "=https", "--user-agent", "Tailscale-Mullvad-Finder/" + VERSION]


def github(path):
    reply = subprocess.check_output(CURL + ["-w", "\n%{http_code}", API + path], timeout=14)
    body, code = reply.rsplit(b"\n", 1)
    if code == b"404" and path == "/releases/latest":
        return None
    if code != b"200":
        raise RuntimeError("GitHub check unavailable")
    return json.loads(body)


def latest():
    release = github("/releases/latest")
    if release is None:
        sha = github("/commits/main")["sha"]
        if not re.fullmatch("[a-f0-9]{40}", sha):
            raise ValueError("Invalid revision")
        return {"latest": "No stable release", "status": "Public main · " + sha[:7]}
    tag = release["tag_name"]
    stable = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    if not stable or release.get("prerelease") or release.get("draft"):
        raise ValueError("Unrecognized stable release")
    installed = tuple(map(int, VERSION.split("-")[0].split(".")))
    available = tuple(map(int, stable.groups()))
    if installed < available or (installed == available and "-" in VERSION):
        status = "Update available"
    elif installed == available:
        status = "Up to date"
    else:
        status = "Local build ahead of release"
    return {"latest": tag, "status": status}


def lookup(path, ip):
    # DB-IP Lite CSV is sorted by the beginning of each range, IPv4 first.
    target = ipaddress.IPv4Address(ip).packed
    with gzip.open(path, "rb") as stream:
        for line in stream:
            start, end, country = line.strip().decode("ascii").split(",")
            if ":" in start or socket.inet_pton(socket.AF_INET, start) > target:
                break
            if target <= socket.inet_pton(socket.AF_INET, end):
                return REGION.get(country)
    return None


def recommend(ip):
    if not ip or not ipaddress.IPv4Address(ip).is_global:
        return None
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    now = datetime.date.today().replace(day=1)
    for date in (now, now - datetime.timedelta(days=1)):
        name = f"dbip-country-lite-{date:%Y-%m}.csv.gz"
        path = CACHE / name
        try:
            if not path.exists():
                with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as f:
                    tmp = Path(f.name)
                try:
                    subprocess.run(CURL + ["-f", "--max-filesize", "16000000", "-o", str(tmp),
                                   "https://download.db-ip.com/free/" + name],
                                   check=True, timeout=15, capture_output=True)
                    with gzip.open(tmp) as data:
                        if not data.readline().startswith(b"0.0.0.0,"):
                            raise ValueError("Invalid country file")
                        while data.read(262144):
                            pass
                    tmp.replace(path)
                finally:
                    tmp.unlink(missing_ok=True)
            result = lookup(path, ip)
            for old in CACHE.glob("dbip-country-lite-????-??.csv.gz"):
                if old.name < name:
                    old.unlink(missing_ok=True)
            return result
        except (OSError, EOFError, ValueError, subprocess.SubprocessError):
            continue
    return None
