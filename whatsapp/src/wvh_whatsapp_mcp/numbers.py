"""Finding the phone number behind a chat WhatsApp keeps private, so a reply can be typed in.

WhatsApp now names many people by a private id (`...@lid`) instead of their number. The
whatsapp://send link that types a reply into a chat needs the number, so without it a
reply can only go on the clipboard. When a chat is added to the list, this module looks
for the number, most exact first:

1. WhatsApp's own contacts file (ContactsV2.sqlite), which pairs private ids with
   numbers for people in the phone's address book. Matched by id, so never the wrong person.
2. The Mac's Contacts, by the chat's name. Used only when exactly one number fits.

Whatever it finds is saved on the list, never anywhere else. If neither finds one, the
owner can give it with `allow NAME --phone +1...`, or leave the chat on the clipboard.
Both files are opened read-only, and only the one value asked for is read.
"""

from __future__ import annotations

import os
import re
import sqlite3
import unicodedata
from pathlib import Path

from .chats import PERSON, PRIVATE_ID, phone_of
from .config import WHATSAPP_FOLDER
from .db import NoAccess, Refused, open_readonly

CONTACTS_FILE = "ContactsV2.sqlite"


def contacts_db_path() -> Path:
    explicit = os.environ.get("WVH_WHATSAPP_CONTACTS_DB")
    if explicit:
        return Path(explicit).expanduser()
    db = os.environ.get("WVH_WHATSAPP_DB")
    return (Path(db).expanduser().parent if db else WHATSAPP_FOLDER) / CONTACTS_FILE


def address_book_dir() -> Path:
    explicit = os.environ.get("WVH_ADDRESS_BOOK")
    if explicit:
        return Path(explicit).expanduser()
    return Path.home() / "Library" / "Application Support" / "AddressBook"


def clean_phone(raw: str | None) -> str | None:
    """Digits with the country code, as whatsapp://send wants them. None if it can't be sure."""
    if not raw:
        return None
    raw = raw.strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        return digits if 8 <= len(digits) <= 15 else None
    if digits.startswith("00"):
        digits = digits[2:]
        return digits if 8 <= len(digits) <= 15 else None
    if len(digits) == 10:  # a North American number written without the 1
        return "1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return digits
    return None  # no country code and not North American: don't guess


def _fold(name: str) -> str:
    """Letters and digits only, no accents or emoji, lowercase, single spaces."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch if ch.isalnum() else " " for ch in text if not unicodedata.combining(ch))
    return " ".join(text.casefold().split())


# ─── 1. WhatsApp's own pairing of private ids and numbers ───────────────────


def _id_columns(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """(table, private-id column, number column) for every table that pairs the two."""
    found = []
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
        cols = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
        lid = next((c for c in ("ZLID", "ZLIDJID") if c in cols), None)
        number = next((c for c in ("ZWHATSAPPID", "ZPHONENUMBERJID", "ZJID") if c in cols), None)
        if lid and number:
            found.append((table, lid, number))
    return found


def number_from_whatsapp(jid: str, db: Path | None = None) -> str | None:
    if not jid.endswith(PRIVATE_ID):
        return None
    path = db or contacts_db_path()
    if not path.exists():
        return None
    try:
        conn = open_readonly(path)
    except (NoAccess, Refused):
        return None
    try:
        bare = jid.split("@", 1)[0]
        for table, lid, number in _id_columns(conn):
            rows = conn.execute(
                f'SELECT DISTINCT "{number}" FROM "{table}" WHERE "{lid}" IN (?, ?) AND "{number}" LIKE ?',
                (jid, bare, f"%{PERSON}"),
            ).fetchall()
            phones = {p for (value,) in rows if (p := phone_of(value))}
            if len(phones) == 1:
                return phones.pop()
    except sqlite3.DatabaseError:
        return None
    finally:
        conn.close()
    return None


# ─── 2. The Mac's Contacts, by name ─────────────────────────────────────────


def _address_books() -> list[Path]:
    base = address_book_dir()
    return [p for p in [base / "AddressBook-v22.abcddb", *sorted(base.glob("Sources/*/AddressBook-v22.abcddb"))] if p.exists()]


def number_from_contacts(name: str) -> tuple[str | None, str]:
    """(number, note). The number only when exactly one fits the name."""
    wanted = _fold(name)
    if not wanted:
        return None, "the chat has no name to look up"
    phones: set[str] = set()
    for book in _address_books():
        try:
            conn = sqlite3.connect(f"{book.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
            conn.execute("PRAGMA query_only = ON")
            rows = conn.execute(
                "SELECT r.ZFIRSTNAME, r.ZMIDDLENAME, r.ZLASTNAME, r.ZNICKNAME, r.ZORGANIZATION, p.ZFULLNUMBER "
                "FROM ZABCDRECORD r JOIN ZABCDPHONENUMBER p ON p.ZOWNER = r.Z_PK"
            ).fetchall()
            conn.close()
        except (sqlite3.DatabaseError, PermissionError):
            continue
        for first, middle, last, nick, org, number in rows:
            names = {
                _fold(" ".join(x for x in (first, last) if x)),
                _fold(" ".join(x for x in (first, middle, last) if x)),
                _fold(nick or ""),
                _fold(org or "") if not (first or last) else "",
            }
            if wanted in names and (phone := clean_phone(number)):
                phones.add(phone)
    if len(phones) == 1:
        return phones.pop(), "from Contacts"
    if len(phones) > 1:
        return None, f"Contacts has {len(phones)} numbers for that name"
    return None, "no match in Contacts"


def find_number(jid: str, name: str) -> tuple[str | None, str]:
    """(number, where it came from or why there is none). Never a guess."""
    if phone := phone_of(jid):
        return phone, "WhatsApp shows it"
    if not jid.endswith(PRIVATE_ID):
        return None, "groups have no number"
    if phone := number_from_whatsapp(jid):
        return phone, "from WhatsApp's contacts"
    return number_from_contacts(name)
