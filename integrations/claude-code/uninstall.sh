#!/usr/bin/env bash
# Take this clone's wiring out of Claude Code and Codex and put back what the installer moved aside.
# The installer is scripts/install/; this path is the published way to it.
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/install/run.sh" uninstall "$@"
