"""Putting a reply in front of the owner, in WhatsApp itself. Nothing here sends.

For a person whose number WhatsApp shows, the chat opens with the reply already typed
(WhatsApp's own whatsapp://send link). For a group, or a person WhatsApp keeps private,
there is no link that types into the chat, so the reply goes on the clipboard and
WhatsApp is brought forward: the owner opens the chat, pastes and presses Send.

Either way the owner presses Send. This module never touches WhatsApp's files and never
signs in to WhatsApp.
"""

from __future__ import annotations

import subprocess
from urllib.parse import quote

from .chats import Chat, phone_of

MAX_LENGTH = 4000  # comfortably under WhatsApp's own limit for one message


class OpenError(Exception):
    """WhatsApp couldn't be opened. The message is safe to show."""


def send_link(phone: str, text: str) -> str:
    return f"whatsapp://send?phone={phone}&text={quote(text, safe='')}"


def _run(args: list[str], stdin: str | None = None) -> None:
    try:
        subprocess.run(args, input=stdin, text=True, check=True, timeout=15, capture_output=True)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as exc:
        raise OpenError(f"Couldn't open WhatsApp ({type(exc).__name__}). Is WhatsApp installed on this Mac?") from exc


def open_reply(chat: Chat, text: str) -> dict:
    """Open WhatsApp with the reply ready. Returns how, for the owner to be told plainly."""
    phone = phone_of(chat.jid)
    if phone:
        _run(["open", send_link(phone, text)])
        return {
            "how": "typed_in_chat",
            "say_this": f"WhatsApp is open on your chat with {chat.name}, with the reply typed in. Check it and press Send.",
        }
    _run(["pbcopy"], stdin=text)
    _run(["open", "whatsapp://"])
    where = "the group" if chat.kind == "group" else "the chat"
    return {
        "how": "clipboard",
        "say_this": (
            f"WhatsApp is open and the reply is on your clipboard. Open {where} {chat.name}, "
            "paste it (Command-V), check it and press Send."
        ),
    }
