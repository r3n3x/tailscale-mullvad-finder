#!/bin/bash
# Optional per-user launcher. No administrator rights or Dock changes.
set -eu
cd "$(dirname "$0")"
[ -x venv/bin/python ] || { echo "Run ./install.sh first."; exit 1; }
dest="${FINDER_APPLICATIONS_DIR:-$HOME/Applications}"
mkdir -p "$dest"
app="$dest/Tailscale Mullvad Finder.app"
if [ -e "$app" ] || [ -L "$app" ]; then
    echo "Already present: $app. Move it aside to rebuild."
    exit 1
fi
stage="$(mktemp -d)/Tailscale Mullvad Finder.app"
mkdir -p "$stage/Contents/MacOS"
venv/bin/python - "$stage" <<'PY'
import plistlib, sys
from pathlib import Path
base = Path.cwd()
version = (base / "VERSION").read_text().strip().split("-")[0]
lib = Path(sys.base_prefix) / "lib/libpython3.13.dylib"
if not lib.exists():
    sys.exit("Use the uv-managed Python from install.sh")
info = dict(CFBundleName="Tailscale Mullvad Finder", CFBundlePackageType="APPL",
            CFBundleExecutable="FinderLauncher", CFBundleVersion=version, CFBundleShortVersionString=version,
            CFBundleIdentifier="io.github.r3n3x.tailscale-mullvad-finder",
            FinderSourcePath=str(base), NSHighResolutionCapable=True,
            NSDocumentsFolderUsageDescription="Load the local Finder source and virtual environment.")
(Path(sys.argv[1]) / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
PY
xcrun clang -fobjc-arc -framework Cocoa scripts/launcher.m -o "$stage/Contents/MacOS/FinderLauncher"
codesign --force --sign - "$stage"
codesign --verify --strict "$stage"
mv -n "$stage" "$app"
echo "Open $app and choose Options > Keep in Dock."
