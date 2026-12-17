"""Reading WhatsApp's chat file: chats, messages, and search. Read only.

The layout is WhatsApp's own (Core Data tables named ZWA...). Only the columns used
here are needed; anything newer WhatsApp adds is ignored.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

APPLE_EPOCH = 978307200  # 2001-01-01 in Unix seconds; WhatsApp stores dates from there

PERSON = "@s.whatsapp.net"
PRIVATE_ID = "@lid"  # a person WhatsApp identifies without showing their number
GROUP = "@g.us"

# Message kinds worth showing. 6 and 10 are WhatsApp's own notices (joined, changed the
# subject, security code changed) and are never shown.
KINDS = {
    0: "text",
    1: "photo",
    2: "video",
    3: "voice note",
    4: "contact card",
    5: "location",
    7: "link",
    8: "document",
    11: "GIF",
    14: "deleted message",
    15: "sticker",
}
NOTICES = {6, 10}


def to_apple(dt: datetime) -> float:
    return dt.timestamp() - APPLE_EPOCH


def from_apple(value: float | None, tz: ZoneInfo) -> str | None:
    if value is None:
        return None
    return datetime.fromtimestamp(float(value) + APPLE_EPOCH, tz=timezone.utc).astimezone(tz).strftime("%Y-%m-%d %H:%M %Z")


def chat_kind(jid: str) -> str | None:
    """'person', 'group', or None for things that aren't conversations (status, broadcasts, channels)."""
    if jid.endswith(PERSON) or jid.endswith(PRIVATE_ID):
        return "person"
    if jid.endswith(GROUP):
        return "group"
    return None


def phone_of(jid: str) -> str | None:
    """The number to open a chat with, when WhatsApp shows it. None for groups and private ids."""
    if jid.endswith(PERSON):
        digits = jid.split("@", 1)[0]
        return digits if digits.isdigit() else None
    return None


@dataclass(frozen=True)
class Chat:
    pk: int
    jid: str
    name: str
    kind: str
    last_at: float | None
    unread: int

    def summary(self, tz: ZoneInfo, listed: frozenset[str]) -> dict:
        return {
            "chat": self.name,
            "kind": self.kind,
            "last_message": from_apple(self.last_at, tz),
            "unread": self.unread,
            "on_list": self.jid in listed,
        }


_CHAT_SQL = """
SELECT Z_PK, ZCONTACTJID, ZPARTNERNAME, ZLASTMESSAGEDATE, ZUNREADCOUNT
FROM ZWACHATSESSION
WHERE ZCONTACTJID IS NOT NULL AND COALESCE(ZREMOVED, 0) = 0 AND COALESCE(ZHIDDEN, 0) = 0
"""


def _chat(row: sqlite3.Row) -> Chat | None:
    jid = row["ZCONTACTJID"] or ""
    kind = chat_kind(jid)
    if kind is None:
        return None
    name = (row["ZPARTNERNAME"] or "").strip() or (phone_of(jid) and f"+{phone_of(jid)}") or "(no name)"
    return Chat(row["Z_PK"], jid, name, kind, row["ZLASTMESSAGEDATE"], int(row["ZUNREADCOUNT"] or 0))


def all_chats(conn: sqlite3.Connection) -> list[Chat]:
    rows = conn.execute(_CHAT_SQL + " ORDER BY ZLASTMESSAGEDATE DESC").fetchall()
    return [c for c in (_chat(r) for r in rows) if c is not None]


def _fold(text: str) -> str:
    import unicodedata

    return "".join(ch for ch in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(ch))


def find_chats(conn: sqlite3.Connection, name: str) -> list[Chat]:
    """Chats whose name contains `name` (accents and case ignored), or whose number contains its digits.

    An exact name match wins on its own, so "Ana" doesn't also bring back "Anabel".
    """
    wanted = _fold(name.strip())
    digits = re.sub(r"\D", "", name)
    chats = all_chats(conn)
    exact = [c for c in chats if _fold(c.name) == wanted]
    if exact:
        return exact
    hits = [c for c in chats if wanted and wanted in _fold(c.name)]
    if len(digits) >= 6:
        hits += [c for c in chats if c not in hits and digits in c.jid]
    return hits


def chat_by_jid(conn: sqlite3.Connection, jid: str) -> Chat | None:
    row = conn.execute(_CHAT_SQL + " AND ZCONTACTJID = ?", (jid,)).fetchone()
    return _chat(row) if row else None


_MESSAGE_SQL = """
SELECT m.Z_PK, m.ZCHATSESSION, m.ZISFROMME, m.ZMESSAGETYPE, m.ZMESSAGEDATE, m.ZTEXT, m.ZPUSHNAME,
       g.ZCONTACTNAME AS member_name, g.ZFIRSTNAME AS member_first, g.ZMEMBERJID AS member_jid,
       p.ZPUSHNAME AS profile_name
FROM ZWAMESSAGE m
LEFT JOIN ZWAGROUPMEMBER g ON g.Z_PK = m.ZGROUPMEMBER
LEFT JOIN ZWAPROFILEPUSHNAME p ON p.ZJID = g.ZMEMBERJID
"""


def _message(row: sqlite3.Row, chat: Chat, owner: str, tz: ZoneInfo) -> dict | None:
    kind_code = row["ZMESSAGETYPE"]
    if kind_code in NOTICES:
        return None
    text = (row["ZTEXT"] or "").strip()
    kind = KINDS.get(kind_code, "other")
    if not text and kind in ("text", "other"):
        return None
    if row["ZISFROMME"]:
        sender = owner
    elif chat.kind == "group":
        sender = row["member_name"] or row["member_first"] or row["profile_name"] or row["ZPUSHNAME"] or "someone in the group"
    else:
        sender = chat.name
    out = {"when": from_apple(row["ZMESSAGEDATE"], tz), "from": sender}
    if kind != "text":
        out["kind"] = kind
    if text:
        out["text"] = text
    return out


def messages(conn: sqlite3.Connection, chat: Chat, owner: str, tz: ZoneInfo, *, since: float | None = None, limit: int = 30) -> list[dict]:
    """The chat's newest messages, shown oldest first."""
    sql = _MESSAGE_SQL + " WHERE m.ZCHATSESSION = ?"
    params: list = [chat.pk]
    if since is not None:
        sql += " AND m.ZMESSAGEDATE >= ?"
        params.append(since)
    sql += " ORDER BY m.ZMESSAGEDATE DESC LIMIT ?"
    params.append(limit * 3)  # notices are dropped after the query
    out = [m for m in (_message(r, chat, owner, tz) for r in conn.execute(sql, params)) if m]
    return list(reversed(out[:limit]))


def search(conn: sqlite3.Connection, text: str, chats: list[Chat], owner: str, tz: ZoneInfo, *, limit: int = 20) -> list[dict]:
    """Messages containing `text`, newest first, within the given chats only."""
    if not chats or not text.strip():
        return []
    by_pk = {c.pk: c for c in chats}
    marks = ",".join("?" * len(by_pk))
    sql = _MESSAGE_SQL + f" WHERE m.ZCHATSESSION IN ({marks}) AND m.ZTEXT LIKE ? ESCAPE '\\' ORDER BY m.ZMESSAGEDATE DESC LIMIT ?"
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    found = []
    for row in conn.execute(sql, [*by_pk, like, limit]):
        chat = by_pk[row["ZCHATSESSION"]]
        msg = _message(row, chat, owner, tz)
        if msg:
            found.append({"chat": chat.name, **msg})
    return found
