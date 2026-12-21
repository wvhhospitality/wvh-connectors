#!/bin/bash
# Gets a Mac ready for the WvH connectors, so nobody has to know which Python to use
# or which row to switch on.
#
#   bash ~/wvh-connectors/tools/mac_setup.sh check              is the right Python here?
#   bash ~/wvh-connectors/tools/mac_setup.sh install slack      build one connector (slack, mail, texts, whatsapp)
#   bash ~/wvh-connectors/tools/mac_setup.sh access             open Full Disk Access with the right file ready to add
#
# One Python only: 3.14 from python.org, by its full path. A plain `python3` can be Apple's,
# Homebrew's or an older one, and Full Disk Access given to the wrong one does nothing.
# It never asks for a password, never uses sudo, and deletes nothing.

set -u

PY="${WVH_PYTHON:-/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14}"  # override is for tests
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OPEN="${WVH_OPEN:-open}"      # override is for tests
COPY="${WVH_COPY:-pbcopy}"    # override is for tests
DOWNLOADS="https://www.python.org/downloads/macos/"

say() { printf '%s\n' "$*"; }

is_314() { [ "$("$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" = "3.14" ]; }

check() {
  if [ "$(uname)" != "Darwin" ]; then
    say "STOP: these connectors run on a Mac."
    return 1
  fi
  if [ ! -x "$PY" ] || ! is_314 "$PY"; then
    say "STOP: this Mac needs Python 3.14 from python.org."
    if command -v python3 >/dev/null 2>&1; then
      say "The python3 it has now is $(python3 --version 2>&1) at $(command -v python3). That one won't do, even if it says 3.14."
    fi
    say ""
    say "1. Open $DOWNLOADS"
    say "2. Under Stable Releases, find the newest Python 3.14 and click \"Download macOS installer\"."
    say "   Pick 3.14, even if a newer number is at the top of the page. Don't use Homebrew."
    say "3. Open the file, click through it, and type the Mac's password when it asks."
    say "4. In Applications, open the Python 3.14 folder and double-click \"Install Certificates.command\"."
    say "5. Run this again."
    return 1
  fi
  say "OK: $("$PY" --version 2>&1) from python.org"
  say "    $PY"
}

install() {
  local name="${1:-}" folder venv aside
  case "$name" in
    slack|mail|texts|whatsapp) ;;
    *) say "Say which one: slack, mail, texts or whatsapp."; return 2 ;;
  esac
  check || return 1
  folder="$ROOT/$name"
  venv="$folder/.venv"
  # An environment built on any other Python is moved aside, not deleted, and built again.
  if [ -e "$venv" ]; then
    if [ "$(readlink -f "$venv/bin/python" 2>/dev/null)" != "$(readlink -f "$PY")" ]; then
      aside="$venv-old-$(date +%Y%m%d-%H%M%S)"
      mv "$venv" "$aside" || { say "STOP: couldn't move the old environment aside."; return 1; }
      say "The $name connector was built on a different Python. Moved that aside to $aside."
    fi
  fi
  if [ ! -e "$venv" ]; then
    "$PY" -m venv "$venv" || { say "STOP: Python couldn't build the environment. The error is above."; return 1; }
  fi
  "$venv/bin/python" -m pip install -q --disable-pip-version-check -e "$folder" \
    || { say "STOP: the $name connector didn't install. The error is above."; return 1; }
  is_314 "$venv/bin/python" || { say "STOP: $venv isn't running Python 3.14."; return 1; }
  say "OK: $name is installed on $("$venv/bin/python" --version 2>&1)."
}

access() {
  local real
  check || return 1
  real="$(readlink -f "$PY" 2>/dev/null)"
  [ -n "$real" ] || real="$PY"
  printf '%s' "$real" | $COPY
  $OPEN "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
  say ""
  say "Full Disk Access is open, and the path is copied. Two switches go on:"
  say ""
  say "1. Click +. Press Command-Shift-G, then Command-V, then Return. Click Open."
  say "   The new row is named python3.14. Turn it on."
  say "   If python3.14 was already in the list, select it, click the minus button, and add it again."
  say "2. Turn on Claude. If it isn't listed, click + and choose Claude in Applications."
  say ""
  say "A row named \"Python\" is a different program. It doesn't count."
  say "If macOS offers Quit & Reopen, choose Later."
  say "The path, if it's needed again: $real"
}

case "${1:-}" in
  check) check ;;
  install) install "${2:-}" ;;
  access) access ;;
  *) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
