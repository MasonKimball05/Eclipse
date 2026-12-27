#!/usr/bin/env bash
# Eclipse on Linux, from this folder (tried on Ubuntu 26.04; the web engine needs 22.04 or later).
#
#   ./run-linux.sh             run with your normal profile (the first time, it installs what Eclipse needs in .venv)
#   ./run-linux.sh --sandbox   let Eclipse keep web pages in Chromium's sandbox (once; asks for your password)
#   ./run-linux.sh --rule      print that rule, without adding it
#   ./run-linux.sh --app       put Eclipse among your desktop's apps (--no-app takes it out again)
#   ./run-linux.sh --fresh     run with a throwaway profile (wiped each launch)
#   ./run-linux.sh --tests     run the unit tests
#   ./run-linux.sh <url>       open a link (in the already-running browser, if there is one)
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
VENV="$HERE/.venv"
RULE=/etc/apparmor.d/eclipse-browser

# Ubuntu only lets named programs make the "user namespace" Chromium's sandbox is built on. This names Eclipse's own
# copy of Python and its web engine, by path, and nothing else: no other Python program gets it.
rule() {
  cat <<END
# Lets Eclipse (the browser in $HERE) keep web pages in Chromium's sandbox.
# Added by run-linux.sh --sandbox. It gives Eclipse nothing else, and restricts nothing.
abi <abi/4.0>,
include <tunables/global>

profile eclipse-browser "$VENV/{bin/python*,lib/python3*/site-packages/PyQt6/Qt6/libexec/QtWebEngineProcess}" flags=(unconfined) {
  userns,
}
END
}

ready() {
  # A copy of Python, not a link to the system's: the rule above goes by path, and a link's is /usr/bin/python3,
  # which would have been every Python program's
  if [[ ! -x "$VENV/bin/python" || -L "$VENV/bin/python" ]]; then
    rm -rf "$VENV"
    python3 -m venv --copies "$VENV" || { echo "Install Python's venv first: sudo apt install python3-venv" >&2; exit 1; }
  fi
  local hash; hash="$(sha1sum "$HERE/requirements.txt" | cut -d' ' -f1)"
  if [[ "$(cat "$VENV/.requirements-hash" 2>/dev/null || true)" != "$hash" ]]; then
    echo "Installing requirements…"
    "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"
    echo "$hash" > "$VENV/.requirements-hash"
  fi
}

case "${1:-}" in
  --rule) rule; exit 0 ;;
  --sandbox)
    if [[ ! -d /etc/apparmor.d ]]; then echo "This system doesn't use AppArmor, so there's no rule to add."; exit 0; fi
    ready
    rule | sudo tee "$RULE" >/dev/null
    sudo apparmor_parser -r "$RULE"
    if (cd "$HERE" && "$VENV/bin/python" -c "import sys; from browser import linux_system; sys.exit(not linux_system.sandbox_works())"); then
      echo "Done: Eclipse can keep web pages in their sandbox."
    else
      echo "The rule was added, but the sandbox still isn't allowed." >&2; exit 1
    fi
    exit 0 ;;
  --app|--no-app) ready; cd "$HERE"
    if [[ "$1" == --app ]]; then
      QT_QPA_PLATFORM=offscreen "$VENV/bin/python" -c "from browser import linux_system; linux_system.add_to_apps()"
      echo "Eclipse is among your apps. What opens your links hasn't changed: that's in Eclipse's Settings."
    else
      QT_QPA_PLATFORM=offscreen "$VENV/bin/python" -c "from browser import linux_system; linux_system.remove_from_apps()"
      echo "Eclipse isn't among your apps any more."
    fi
    exit 0 ;;
  --tests) ready; "$VENV/bin/python" -m pip install --quiet pytest; cd "$HERE"
    QT_QPA_PLATFORM=offscreen exec "$VENV/bin/python" -m pytest -q "${@:2}" ;;
  --fresh) export ECLIPSE_DATA_DIR="${TMPDIR:-/tmp}/eclipse-fresh-$UID"; rm -rf "$ECLIPSE_DATA_DIR"; shift ;;
esac
ready
exec "$VENV/bin/python" "$HERE/main.py" "$@"
