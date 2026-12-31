# Working on Tailscale Mullvad Finder

## Installation
Read README.md first. Use an existing checkout when available. Inspect install.sh and install-app.sh before running them. Work in a graphical macOS session with a dedicated uv-managed Python 3.13 environment. Never overwrite an existing app or remove an environment containing unresolved recovery data. Sign-in, purchases, network changes and live route tests are separate from installation. Use scripts/check_connection.py for an aggregate, read-only check.

## Maintenance
This checkout is the source for the launcher. The entry point is tailscale_mode.py. Keep traffic changes opt-in. Preserve recovery, measurement compatibility and the upstream credit. Do not import upstream artwork or code without checking rights and notices.

For each requested change, check the branch, remote, git status and existing edits first. Update tests and README when behavior changes. Run:

```bash
venv/bin/python -B -m unittest discover -s tests -v
git diff --check
```

Prefer simulated connections. Do not change a user's route to test code without explicit authorization. Keep IP addresses, raw Tailscale status, device identifiers, results, credentials, recovery files, logs and personal paths out of Git, public messages and screenshots.

For authorized maintainer releases, stage only reviewed files by name, check the staged diff and file list, commit and push to the intended repository. Confirm the remote commit matches the local commit. Use a branch and pull request if the default branch is protected. Do not force push. A clone alone does not grant permission to publish. Installation-only sessions should not commit or push.
