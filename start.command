#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
[ -x venv/bin/python ] || { echo "Run ./install.sh first."; exit 1; }
exec venv/bin/python -B tailscale_mode.py
