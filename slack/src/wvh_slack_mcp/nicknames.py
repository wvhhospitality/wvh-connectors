"""Nicknames the owner uses for people, shared by every WvH connector on this Mac.

    ~/Library/Application Support/wvh-connectors/nicknames.yaml

    nicknames:
      Danny: Dana Northwind
    accounts:
      Danny:
        slack:
          T0123ABCD: U0123ABCD

Slack, mail and texts all read this one file, so a nickname confirmed in one is known
to all three. A connector writes to it only after the owner says yes to a preview that
used a new nickname. It holds names, never an address, a number or a login, and a
nickname never grants anything by itself: every message is still previewed.

`accounts` pins a nickname to the person's own account in one place: for Slack, their
user id in one workspace (keyed by the workspace's team id). A name can differ between
Contacts and a Slack profile ("Dana Northwind" here, "Dana" there) or change later;
the id does not, so a connector that has one checks it before the name.
"""

from __future__ import annotations

import fcntl
import os
import re
import tempfile
from pathlib import Path

import yaml

HEADER = "# Nicknames you use for people. Written when you confirm one; you can edit it.\n"

# Words that point at whoever is in view ("send it to her"). They are never anyone's
# nickname: saved as one, "her" would mean the same person forever.
PRONOUNS = frozenset("her him them they she he it me myself you us we everyone everybody".split())


def path() -> Path:
    explicit = os.environ.get("WVH_NICKNAMES")
    if explicit:
        return Path(explicit).expanduser()
    home = Path(os.environ.get("HOME") or Path.home())
    return home / "Library" / "Application Support" / "wvh-connectors" / "nicknames.yaml"


def _clean(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip())


def load() -> dict[str, str]:
    """{nickname (lowercase): full name}. A missing or unreadable file is simply no nicknames."""
    try:
        data = yaml.safe_load(path().read_text()) or {}
    except (OSError, yaml.YAMLError):
        return {}
    table = data.get("nicknames") if isinstance(data, dict) else None
    if not isinstance(table, dict):
        return {}
    return {_clean(str(k)).lower(): _clean(str(v)) for k, v in table.items()
            if _clean(str(k)) and _clean(str(v)) and _clean(str(k)).lower() not in PRONOUNS}


def is_pronoun(word: str) -> bool:
    """True for "her", "him", "them" and the like: words that point, never names."""
    return _clean(word).lower() in PRONOUNS


def pronoun_note(word: str) -> str:
    """Why a pronoun is never saved as a nickname, said plainly."""
    return (f"'{_clean(word)}' is a pronoun: it means whoever is in view at the time, never one person, "
            "so it is never saved as a nickname.")


def lookup(nickname: str) -> str | None:
    return load().get(_clean(nickname).lower())


def nicknames_for(full_name: str) -> list[str]:
    want = _clean(full_name).lower()
    return [nick for nick, name in load().items() if name.lower() == want]


def accounts(service: str, place: str) -> dict[str, str]:
    """{nickname (lowercase): account id} pinned for one service in one place,
    e.g. accounts("slack", team_id). Empty when nothing is pinned or the file is unreadable."""
    try:
        data = yaml.safe_load(path().read_text()) or {}
    except (OSError, yaml.YAMLError):
        return {}
    table = data.get("accounts") if isinstance(data, dict) else None
    if not isinstance(table, dict):
        return {}
    pinned: dict[str, str] = {}
    for nick, services in table.items():
        nick = _clean(str(nick)).lower()
        places = services.get(service) if isinstance(services, dict) else None
        ident = _clean(str(places.get(place) or "")) if isinstance(places, dict) else ""
        if nick and ident and nick not in PRONOUNS:
            pinned[nick] = ident
    return pinned


def account(nickname: str, service: str, place: str) -> str | None:
    """The account id a nickname is pinned to in one place, or None."""
    return accounts(service, place).get(_clean(nickname).lower())


def _edit(change) -> str:
    """Read, change and atomically rewrite the file under the lock. `change(data)` returns
    (status, write?). A file that can't be read is never overwritten."""
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with (target.parent / ".nicknames.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = (yaml.safe_load(target.read_text()) or {}) if target.exists() else {}
        except yaml.YAMLError:
            return "conflict"
        if not isinstance(data, dict):
            data = {}
        status, write = change(data)
        if write:
            fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".nicknames.")
            with os.fdopen(fd, "w") as f:
                f.write(HEADER)
                yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)
            os.chmod(tmp, 0o600)
            os.replace(tmp, target)
    return status


def remember(nickname: str, full_name: str) -> str:
    """Save one nickname. Returns 'saved', 'known', 'pronoun' (never saved: see pronoun_note),
    or 'conflict' (it already means someone else, or isn't a name)."""
    nickname, full_name = _clean(nickname), _clean(full_name)
    if not nickname or not full_name or "@" in nickname + full_name or re.search(r"\d{3}", nickname + full_name):
        return "conflict"  # names only: never an address or a number
    if is_pronoun(nickname):
        return "pronoun"  # "her" is whoever is in view, never one person

    def change(data: dict) -> tuple[str, bool]:
        table = data.get("nicknames") if isinstance(data.get("nicknames"), dict) else {}
        for key, value in table.items():
            if _clean(str(key)).lower() == nickname.lower():
                return ("known" if _clean(str(value)).lower() == full_name.lower() else "conflict"), False
        table[nickname] = full_name
        data["nicknames"] = table
        return "saved", True

    return _edit(change)


_ACCOUNT_ID = re.compile(r"[A-Za-z0-9_-]{2,40}")


def remember_account(nickname: str, service: str, place: str, account_id: str) -> str:
    """Pin a nickname to one account in one place (for Slack: team id, user id). Returns 'saved',
    'known', 'pronoun', or 'conflict' (already pinned to another account there, or not an id).
    Never overwrites a pin: a wrong one is fixed by editing the file."""
    nickname, service, place, account_id = (_clean(x) for x in (nickname, service, place, account_id))
    if not nickname or "@" in nickname or not service.isalpha() or not (
        _ACCOUNT_ID.fullmatch(place) and _ACCOUNT_ID.fullmatch(account_id)
    ):
        return "conflict"  # an opaque id, never an address or a login
    if is_pronoun(nickname):
        return "pronoun"

    def change(data: dict) -> tuple[str, bool]:
        table = data.get("accounts") if isinstance(data.get("accounts"), dict) else {}
        key = next((k for k in table if _clean(str(k)).lower() == nickname.lower()), nickname)
        services = table.get(key) if isinstance(table.get(key), dict) else {}
        places = services.get(service) if isinstance(services.get(service), dict) else {}
        pinned = _clean(str(places.get(place) or ""))
        if pinned:
            return ("known" if pinned == account_id else "conflict"), False
        places[place] = account_id
        services[service] = places
        table[key] = services
        data["accounts"] = table
        return "saved", True

    return _edit(change)
