"""The one way this package opens a WhatsApp file: read-only, twice over, and only two files.

WhatsApp keeps its encryption keys in the same folder (Axolotl.sqlite and others). This
connector never opens them: open_readonly refuses any file that isn't on ALLOWED_FILES,
whatever path it is handed. The chat file holds the chats; the contacts file is read only
to find the number behind a private id (see numbers.py). Nothing here ever writes to WhatsApp's files.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ALLOWED_FILES = frozenset({"ChatStorage.sqlite", "ContactsV2.sqlite"})


class NoAccess(Exception):
    """macOS refused to let this process read the chat file. The message is safe to show."""


class Refused(Exception):
    """A file this connector must never open (keys, or anything not the chat file)."""


def full_disk_access_fix() -> str:
    from .config import python_program

    return (
        "macOS hasn't given this connector permission to read WhatsApp's chat file. Open System Settings, then "
        "Privacy & Security, then Full Disk Access. Click +, press Command-Shift-G, paste "
        f"{python_program()} , press Return, click Open, and turn on the new row, named "
        f"{python_program().name}. A row named Python (Python.app) does not cover it. If a "
        f"{python_program().name} row is already on, it is stale: remove it with the minus button and add it again. "
        "Turn on Claude too. Then quit Claude completely (Command-Q) and open it again."
    )


def open_readonly(path: Path) -> sqlite3.Connection:
    """Open the chat file so neither SQLite nor this code can change it.

    mode=ro keeps WhatsApp's write-ahead log readable, so the newest messages show up.
    query_only is the second lock.
    """
    path = Path(path)
    if path.name not in ALLOWED_FILES:
        raise Refused(f"This connector only opens WhatsApp's chat and contacts files, never {path.name}.")
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
    except (sqlite3.OperationalError, sqlite3.DatabaseError, PermissionError) as exc:
        raise NoAccess(str(exc)) from exc
    return conn


def access(database: Path) -> str:
    """'ok', 'blocked' (Full Disk Access is missing), or 'missing' (WhatsApp isn't set up here)."""
    try:
        os.listdir(database.parent)
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "blocked"
    try:
        if not database.exists():
            return "missing"
    except PermissionError:
        return "blocked"
    try:
        open_readonly(database).close()
    except NoAccess:
        return "blocked"
    return "ok"
