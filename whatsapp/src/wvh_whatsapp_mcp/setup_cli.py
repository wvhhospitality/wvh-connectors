"""Setting up WvH WhatsApp, and the only way to change the list of chats Claude checks in on.

    wvh-whatsapp-setup --install robin-whatsapp owner Robin --timezone America/Los_Angeles
    wvh-whatsapp-setup --install robin-whatsapp status
    wvh-whatsapp-setup --install robin-whatsapp chats [WORDS]      names of recent chats, to pick from
    wvh-whatsapp-setup --install robin-whatsapp allow "NAME"       add a chat to the list
    wvh-whatsapp-setup --install robin-whatsapp allow "NAME" --phone +15555550101
                                     give the number of a person WhatsApp keeps private
    wvh-whatsapp-setup --install robin-whatsapp remove "NAME"
    wvh-whatsapp-setup --install robin-whatsapp list

Nothing here reads message text. `chats` shows names, kinds and dates only.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import chats as wa
from .config import (
    Config, ConfigError, ListedChat, chat_db_path, install_name, load_config, python_program, save_config,
    settings_path,
)
from .db import access, full_disk_access_fix, open_readonly
from .selfcheck import AS_CLAUDE, SHELL_ONLY, look, look_as_claude
from .numbers import clean_phone, find_number


def _say(text: str) -> None:
    print(text)


def _conn():
    state = access(chat_db_path())
    if state != "ok":
        raise ConfigError(
            full_disk_access_fix() if state == "blocked"
            else "WhatsApp's chat file isn't on this Mac yet. Install WhatsApp from the Mac App Store and link it to the phone."
        )
    return open_readonly(chat_db_path())


def cmd_owner(args) -> int:
    tz = args.timezone or "America/Los_Angeles"
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        _say(f"{tz!r} isn't a time zone. Use one like America/Los_Angeles.")
        return 2
    config = replace(load_config(args.install), owner_name=args.name, timezone=tz)
    path = save_config(config, args.install)
    _say(f"OK: this install works for {args.name}, times in {tz}. Settings: {path}")
    return 0


def cmd_status(args) -> int:
    config = load_config(args.install)
    seen, how = look_as_claude(), AS_CLAUDE
    if seen is None:
        seen, how = look(), SHELL_ONLY
    state = seen["chat"]
    _say(f"Install: {install_name(args.install)}")
    _say(f"Owner: {config.owner_name} ({config.timezone})")
    _say(f"Settings: {settings_path(args.install)}")
    _say(f"WhatsApp chat file: {state}")
    if how == AS_CLAUDE:
        _say(f"Checked: {AS_CLAUDE}: this Python answering for itself, not borrowing permission from the program "
             "this command was run from")
    else:
        _say(f"Checked: {SHELL_ONLY}: the program this command was run from can lend its own permission, "
             "so ok here does not prove Claude can read it")
    _say(f"Python for macOS: {python_program()}")
    _say("  (the program Claude starts first, so the one macOS asks about. Full Disk Access goes to this exact "
         "file, and to Claude. A switch on Python.app does not cover it)")
    if state == "blocked":
        if look()["chat"] == "ok":
            _say("Run straight from this shell it opens, but that is this shell's permission, not this Python's. "
                 "Claude gets the answer above.")
        _say(full_disk_access_fix())
    elif state == "missing":
        _say("Install WhatsApp from the Mac App Store, link it to the phone, and leave it open a few minutes.")
    elif look()["chat"] == "ok":
        with open_readonly(chat_db_path()) as conn:
            _say(f"Chats WhatsApp has on this Mac: {len(wa.all_chats(conn))}")
    _say(f"On the list: {len(config.chats)}")
    return 0 if state == "ok" else 1


def cmd_chats(args) -> int:
    config = load_config(args.install)
    with _conn() as conn:
        found = wa.find_chats(conn, args.words) if args.words else wa.all_chats(conn)[:40]
    for c in found:
        mark = "  [on list]" if c.jid in config.listed_jids else ""
        _say(f"{c.name}  ({c.kind}, last {wa.from_apple(c.last_at, config.tz) or 'never'}){mark}")
    if not found:
        _say("No chats match.")
    return 0


def cmd_allow(args) -> int:
    config = load_config(args.install)
    with _conn() as conn:
        found = wa.find_chats(conn, args.name)
    if not found:
        _say(f"No WhatsApp chat matches {args.name!r}. Run `chats` to see the names.")
        return 1
    if len(found) > 1:
        _say(f"{args.name!r} could be several chats. Use the full name:")
        for c in found[:10]:
            _say(f"  {c.name}  ({c.kind})")
        return 1
    chat = found[0]
    if args.phone:
        phone = clean_phone(args.phone)
        if not phone or chat.kind != "person":
            _say("Give a person's number with the country code, for example +15555550101." if chat.kind == "person"
                 else "A group has no number; its replies go on the clipboard.")
            return 1
        how = "the number you gave"
    else:
        phone, how = find_number(chat.jid, chat.name)
    listed = next((c for c in config.chats if c.jid == chat.jid), None)
    saved = phone if wa.phone_of(chat.jid) is None else None  # WhatsApp's own number needs no copy
    if listed is not None:
        if listed.phone == saved or (saved is None and listed.phone):
            _say(f"{chat.name} is already on the list.")
        else:
            chats = tuple(replace(c, phone=saved) if c.jid == chat.jid else c for c in config.chats)
            save_config(replace(config, chats=chats), args.install)
            _say(f"OK: {chat.name} is on the list; replies now type into the chat ({how}).")
        return 0
    save_config(replace(config, chats=(*config.chats, ListedChat(chat.name, chat.jid, saved))), args.install)
    _say(f"OK: {chat.name} ({chat.kind}) is on the list.")
    if chat.kind == "person":
        _say(f"  Replies type into the chat ({how})." if phone else
             f"  No number found ({how}), so replies go on the clipboard. To fix: allow \"{chat.name}\" --phone +1...")
    return 0


def cmd_remove(args) -> int:
    config = load_config(args.install)
    wanted = args.name.casefold()
    keep = tuple(c for c in config.chats if c.name.casefold() != wanted)
    if len(keep) == len(config.chats):
        _say(f"{args.name!r} isn't on the list. Run `list` to see it.")
        return 1
    save_config(replace(config, chats=keep), args.install)
    _say(f"OK: {args.name} is off the list.")
    return 0


def cmd_list(args) -> int:
    config = load_config(args.install)
    if not config.chats:
        _say("The list is empty.")
    for c in config.chats:
        how = "" if c.jid.endswith("@g.us") else ("" if (c.phone or wa.phone_of(c.jid)) else "  (replies: clipboard)")
        _say(f"- {c.name}{how}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wvh-whatsapp-setup", description="Set up WvH WhatsApp.")
    parser.add_argument("--install", help="This install's name, for example robin-whatsapp.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("owner")
    p.add_argument("name")
    p.add_argument("--timezone")
    sub.add_parser("status")
    p = sub.add_parser("chats")
    p.add_argument("words", nargs="?")
    p = sub.add_parser("allow")
    p.add_argument("name")
    p.add_argument("--phone", help="For a person WhatsApp keeps private: their number, with the country code.")
    p = sub.add_parser("remove")
    p.add_argument("name")
    sub.add_parser("list")
    args = parser.parse_args(argv)
    if args.install:
        os.environ["WVH_WHATSAPP_INSTALL"] = install_name(args.install)
    handler = {
        "owner": cmd_owner, "status": cmd_status, "chats": cmd_chats,
        "allow": cmd_allow, "remove": cmd_remove, "list": cmd_list,
    }[args.command]
    try:
        return handler(args)
    except ConfigError as exc:
        _say(str(exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
