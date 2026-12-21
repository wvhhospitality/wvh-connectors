"""Names with addresses, read and written so that one person stays one person.

A comma separates people in an email header, and it also sits inside names: "Vale, Dana". Here a
name keeps its comma, and text that can't be read as people is an error with a plain reason. It is
never quietly dropped, and never turned into a recipient of its own. Pure functions.
"""

from __future__ import annotations

import email.header
import re
from email.utils import getaddresses, quote

# Characters that mean something in a header, so a name holding one goes in quotes.
_SPECIAL = re.compile(r'[][\\()<>@,:;".]')
_CLOSES = {'"': '"', "<": ">", "(": ")"}
_NAMED = re.compile(r"([^<>]*)<\s*([^\s<>@,;\"]+@[^\s<>@,;\"]+)\s*>")    # Name <address>
_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')


class PeopleError(ValueError):
    """The text isn't a list of people. The message says what to change."""


def person(name: str, address: str) -> str:
    """'Dana Vale <dana@example.org>', with the name in quotes when it needs them."""
    name = " ".join(name.split())
    if not name:
        return address
    return f'"{quote(name)}" <{address}>' if _SPECIAL.search(name) else f"{name} <{address}>"


def _pieces(text: str) -> list[list[str]]:
    """Split at commas that are outside quotes, <> and (). A semicolon also ends a person for good."""
    groups, piece, inside, escaped = [[]], "", "", False
    for ch in text:
        if escaped:
            escaped = False
        elif ch == "\\" and inside == '"':
            escaped = True
        elif inside:
            if ch == _CLOSES[inside]:
                inside = ""
        elif ch in _CLOSES:
            inside = ch
        elif ch in ",;":
            groups[-1].append(piece.strip())
            piece = ""
            if ch == ";":
                groups.append([])
            continue
        piece += ch
    if inside:
        raise PeopleError(f"{text!r} opens with {inside} and never closes it, so it can't be read as people.")
    groups[-1].append(piece.strip())
    return [[p for p in group if p] for group in groups]


def _one(piece: str) -> tuple[str, str]:
    """(name, address) from 'Name <address>' or a plain address."""
    named = _NAMED.fullmatch(piece)
    if named:
        name = named[1].strip()
        quoted = _QUOTED.fullmatch(name)
        return (re.sub(r"\\(.)", r"\1", quoted[1]) if quoted else name.replace('"', "")), named[2]
    found = getaddresses([piece])
    if len(found) != 1 or "@" not in found[0][1]:
        raise PeopleError(f"{piece!r} can't be read as one person. Write it as \"Name\" <address>, with commas between people.")
    return found[0]


def read_people(text: str) -> list[tuple[str, str]]:
    """(name, address) for each person in text someone typed. 'Vale, Dana <dana@example.org>' is one
    person, with or without quotes around the name."""
    out: list[tuple[str, str]] = []
    for group in _pieces(text):
        loose: list[str] = []       # the start of a name: 'Vale' in 'Vale, Dana <dana@example.org>'
        for piece in group:
            if "@" not in piece:
                loose.append(piece.strip('"'))
                continue
            name, address = _one(piece)
            if loose and not name:
                break               # 'Vale, dana@example.org': nothing says whose name that is
            out.append((", ".join([*loose, name]), address))
            loose = []
        if loose:
            raise PeopleError(f"{', '.join(loose)!r} has no address with it. Give each person as \"Name\" <address>, or by name on their own.")
    return out


def _decoded(value: str) -> str:
    try:
        return str(email.header.make_header(email.header.decode_header(value)))
    except Exception:  # noqa: BLE001 - shown as it came
        return value


def header_people(raw) -> list[tuple[str, str]]:
    """(name, address) for each person in a header of a message that arrived. The people are found
    first and their names decoded after, so a comma or an address inside a name adds nobody."""
    if not raw:
        return []
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    line = " ".join(str(raw).split())
    found = [(n, a) for n, a in getaddresses([line]) if "@" in a]
    if not found:   # some senders encode the address along with the name
        found = [(n, a) for n, a in getaddresses([" ".join(_decoded(line).split())]) if "@" in a]
    return [(" ".join(_decoded(n).split()), a.strip()) for n, a in found]
