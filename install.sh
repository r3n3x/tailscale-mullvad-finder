#!/bin/bash
set -eu
cd "$(dirname "$0")"
[ "$(uname -s)" = Darwin ] || { echo "macOS required." >&2; exit 1; }
command -v uv >/dev/null || { echo "Install uv first. See README.md." >&2; exit 1; }
if [ ! -e venv ]; then
    uv venv --managed-python --python 3.13 venv
fi
[ -f venv/pyvenv.cfg ] && [ -x venv/bin/python ] || { echo "Invalid venv. See README.md."; exit 1; }
venv/bin/python - <<'PY'
import sys
from pathlib import Path
if sys.version_info[:2] != (3, 13) or sys.prefix == sys.base_prefix:
    sys.exit("Use a dedicated uv Python 3.13 environment. See README.md.")
import tkinter as tk
for name in [f"tcl{tk.TclVersion}", f"tk{tk.TkVersion}"]:
    src = Path(sys.base_prefix) / "lib" / name
    dest = Path(sys.prefix) / "lib" / name
    if src.is_dir() and not dest.exists() and not dest.is_symlink():
        dest.symlink_to(src, target_is_directory=True)
PY
uv pip install --python venv/bin/python -r requirements.txt
venv/bin/python -B - <<'PY'
import tkinter, sv_ttk, tailscale_mode, desktop, finder_info
from pathlib import Path
if not Path("finder.html").is_file():
    raise SystemExit("Missing finder.html. Check the checkout.")
root = tkinter.Tk()
root.withdraw()
sv_ttk.set_theme("light")
root.update_idletasks()
print("Exit Finder", finder_info.VERSION, "WebKit, Tk", root.tk.call("info", "patchlevel"), "and app imports OK")
root.destroy()
PY
echo "Run ./start.command to open the app."
