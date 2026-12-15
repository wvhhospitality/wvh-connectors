"""Can the connector open Messages and Contacts the way Claude starts it?

macOS decides by the "responsible" program. Run from Terminal or from Claude Code's
shell, Python borrows that program's Full Disk Access, so a check made there can say
ok while the connector Claude starts is refused. Claude starts the connector through
its `disclaimer` helper, which makes Python answer for itself.

`look_as_claude` does the same thing: it starts this Python once more, disclaimed, and
asks that copy what it can open. It needs nothing from Claude.app.

Which program is started first matters: macOS holds that one responsible, even after it
hands over to Python.app. The connector's entry script names the virtual environment's
python3.X, and so does `sys.executable` here, so the copy is started through that same
link and stands under the same identity as the real connector (`config.python_program`).
Starting Python.app's own binary instead would test a different identity. `look` is the plain
check inside whatever process calls it.

Only "ok", "blocked", "missing" and a count of cards come back. No message is read.
"""

from __future__ import annotations

import ctypes
import json
import os
import select
import signal
import sys
import time

from .config import contacts_root, messages_db, python_program
from .db import NoAccess, access

AS_CLAUDE = "as Claude runs it"
SHELL_ONLY = "from this shell only"


def look() -> dict:
    """What this very process can open."""
    from .contacts import read_cards

    path = messages_db()
    result = {"messages": access(path.parent, path), "contacts": "ok", "cards": 0}
    try:
        result["cards"] = len(read_cards(contacts_root()))
    except NoAccess:
        result["contacts"] = "blocked"
    return result


def answers_for_itself() -> bool | None:
    """True when macOS holds this process responsible for itself. None when it can't be told."""
    try:
        ask = ctypes.CDLL(None).responsibility_get_pid_responsible_for_pid
    except (OSError, AttributeError):
        return None
    ask.argtypes, ask.restype = [ctypes.c_int], ctypes.c_int
    return ask(os.getpid()) == os.getpid()


def _spawn_disclaimed(argv: list[str], stdout_fd: int) -> int | None:
    """Start argv as a program that answers for itself, its output going to stdout_fd. The pid, or None."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        disclaim = libc.responsibility_spawnattrs_setdisclaim
        spawn = libc.posix_spawn
    except (OSError, AttributeError):
        return None
    disclaim.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libc.posix_spawn_file_actions_adddup2.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    spawn.argtypes = [
        ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(ctypes.c_char_p),
    ]
    args = [os.fsencode(a) for a in argv]
    env = [os.fsencode(f"{k}={v}") for k, v in os.environ.items()]
    c_args = (ctypes.c_char_p * (len(args) + 1))(*args, None)
    c_env = (ctypes.c_char_p * (len(env) + 1))(*env, None)
    attrs, actions, pid = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_int(0)
    if libc.posix_spawnattr_init(ctypes.byref(attrs)) != 0:
        return None
    if libc.posix_spawn_file_actions_init(ctypes.byref(actions)) != 0:
        libc.posix_spawnattr_destroy(ctypes.byref(attrs))
        return None
    try:
        started = (
            disclaim(ctypes.byref(attrs), 1) == 0
            and libc.posix_spawn_file_actions_adddup2(ctypes.byref(actions), stdout_fd, 1) == 0
            and spawn(ctypes.byref(pid), args[0], ctypes.byref(actions), ctypes.byref(attrs), c_args, c_env) == 0
        )
    finally:
        libc.posix_spawn_file_actions_destroy(ctypes.byref(actions))
        libc.posix_spawnattr_destroy(ctypes.byref(attrs))
    return pid.value if started else None


def look_as_claude(timeout: float = 30.0) -> dict | None:
    """The same check, made by a copy of this Python that answers for itself.

    None when that can't be done here (not a Mac, or macOS wouldn't start it that way),
    so the caller can fall back to `look` and say so.
    """
    if sys.platform != "darwin":
        return None
    read_end, write_end = os.pipe()
    try:
        pid = _spawn_disclaimed([sys.executable, "-m", __name__], write_end)
    finally:
        os.close(write_end)
    if pid is None:
        os.close(read_end)
        return None
    chunks, deadline = [], time.monotonic() + timeout
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([read_end], [], [], left)[0]:
                os.kill(pid, signal.SIGKILL)
                break
            chunk = os.read(read_end, 4096)
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(read_end)
        os.waitpid(pid, 0)
    try:
        result = json.loads(b"".join(chunks).decode().strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    if not isinstance(result, dict) or result.get("self") is False:
        return None  # it ran, but still under someone else's permission: not the real test
    if result.get("program") != str(python_program()):
        return None  # a different Python answered, so a different identity was tested
    if result.get("messages") not in ("ok", "blocked", "missing") or result.get("contacts") not in ("ok", "blocked"):
        return None
    return result


def main() -> int:
    result = look()
    result["self"] = answers_for_itself()
    result["program"] = str(python_program())
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
