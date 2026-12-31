"""Read-only preflight. Print aggregate counts, never addresses or device names."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exit_benchmark as bench

try:
    current, nodes, targets, ip = bench.snapshot(with_ip=True)
except Exception as error:
    sys.exit(f"Cannot read Tailscale status ({type(error).__name__}). See README.md.")
print(f"Tailscale running. {len(nodes)} Mullvad exits listed, {len(targets)} selectable.")
print("Public IPv4 for comparing tests:", "available" if ip else "unknown")
if not targets:
    sys.exit("No selectable Mullvad exits. Check your add-on and device access.")
