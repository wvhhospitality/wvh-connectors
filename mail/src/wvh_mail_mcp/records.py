"""People the owner already works with, from their own client records. Optional.

    ~/Library/Application Support/wvh-connectors/known_people.yaml

    people:
      - name: Dana Northwind
        also: [Northwind Builders]      # a company, a brand, another name they go by
        email: [dana@example.org]
      - email: [front.desk@example.org]   # an address alone: known, named by what the mailbox calls it

Something of the owner's writes this file (a sync from their client records); a connector
only reads it. Being on it makes someone KNOWN, the same as being in this mailbox's Sent
Mail: loose wording in the owner's instruction can count for them ("Dana" misspelled, their
company's name). It never sends anything and never skips a preview. A missing or unreadable
file is simply nobody extra.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Person:
    name: str
    also: set[str] = field(default_factory=set)
    emails: set[str] = field(default_factory=set)


def path() -> Path:
    explicit = os.environ.get("WVH_KNOWN_PEOPLE")
    if explicit:
        return Path(explicit).expanduser()
    home = Path(os.environ.get("HOME") or Path.home())
    return home / "Library" / "Application Support" / "wvh-connectors" / "known_people.yaml"


_cache: dict[str, tuple[float | None, dict[str, Person]]] = {}


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [str(value).strip()] if str(value).strip() else []


def by_address() -> dict[str, Person]:
    """{address (lowercase): Person}, re-read whenever the file changes."""
    target = path()
    try:
        stamp = target.stat().st_mtime
    except OSError:
        return {}
    hit = _cache.get(str(target))
    if hit and hit[0] == stamp:
        return hit[1]
    table: dict[str, Person] = {}
    try:
        data = yaml.safe_load(target.read_text()) or {}
    except (OSError, yaml.YAMLError):
        data = {}
    rows = data.get("people") if isinstance(data, dict) else None
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        person = Person(str(row.get("name") or "").strip(), set(_as_list(row.get("also"))),
                        {e.lower() for e in _as_list(row.get("email")) if "@" in e})
        for address in person.emails:
            table[address] = person
    _cache[str(target)] = (stamp, table)
    return table


def lookup(address: str) -> Person | None:
    return by_address().get((address or "").strip().lower())
