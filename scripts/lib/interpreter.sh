#!/usr/bin/env bash
# Which Python the engine's shell scripts run: python3, python, py -3 — the first that works.
#
#   bash scripts/lib/interpreter.sh script.py ARGS…   runs it (stdin, arguments and exit code pass through)
#   . scripts/lib/interpreter.sh                      sets MINDER_PY; then: $MINDER_PY script.py ARGS…
#
# A name on PATH proves nothing: the Windows Store alias answers to `python3`, prints an
# advertisement or nothing, and may exit 0. A candidate counts when it exits 0 and prints
# exactly the probe's line, which only Python 3.9 or newer does. With none, exit 127.
#
# MINDER_PY is one of the three literals below, so it is expanded unquoted: `py -3` is two
# words. It is exported, and a child script does not probe again. The hooks in
# .claude/settings.json and scripts/scheduler/ call `python3` themselves: they run in the
# cloud, where it exists and no other launcher is proven.

minder_python_answers() {
  # minder_python_answers <launcher…>
  local said
  said="$("$@" -c 'import sys; sys.version_info >= (3, 9) and print("minder-python")' \
    2>/dev/null </dev/null)" || return 1
  [ "${said%$'\r'}" = "minder-python" ]
}

minder_python_resolve() {
  case "${MINDER_PY:-}" in
    python3 | python | "py -3") ;;
    *)
      if minder_python_answers python3; then
        MINDER_PY="python3"
      elif minder_python_answers python; then
        MINDER_PY="python"
      elif minder_python_answers py -3; then
        MINDER_PY="py -3"
      else
        MINDER_PY=""
        printf '%s\n' "error: no Python 3.9 or newer found (tried: python3, python, py -3)" \
          "  Install it from https://www.python.org/downloads/ and run the same command again." >&2
        return 127
      fi
      ;;
  esac
  export MINDER_PY
  export PYTHONIOENCODING=utf-8
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  minder_python_resolve || exit 127
  # shellcheck disable=SC2086
  exec $MINDER_PY "$@"
fi
minder_python_resolve || return 127
