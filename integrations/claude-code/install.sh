#!/usr/bin/env bash
# Wire this clone into Claude Code and Codex: `bash integrations/claude-code/install.sh --help`.
# The installer is scripts/install/; this path is the published way to it.
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/install/run.sh" "$@"
