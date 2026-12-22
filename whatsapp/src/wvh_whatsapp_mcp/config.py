"""Settings: who this install works for, and which chats the automatic check-ins cover.

Everything personal lives in one settings folder, outside the app:

    ~/Library/Application Support/<install-name>/     (or wherever WVH_WHATSAPP_HOME points)
        chats.yaml    your name, time zone, and your list of chats

Reading works the way people expect: Claude reads the chat you name, when you ask.
Automatic sweeps (what's new, searches without a chat named) reach only the chats on
your list. Only the setup command changes the list, never a Claude tool, so nothing a
message says can widen it.

The server learns its install name from WVH_WHATSAPP_INSTALL, set when it is registered
with Claude. Without it, the name is `wvh-whatsapp`.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from . import keep_notes

DEFAULT_INSTALL = "wvh-whatsapp"
DEFAULT_OWNER = "the owner"
SETTINGS_FILE = "chats.yaml"

# Where the WhatsApp app from the Mac App Store keeps its chats. WVH_WHATSAPP_DB moves it (tests).
WHATSAPP_FOLDER = Path.home() / "Library" / "Group Containers" / "group.net.whatsapp.WhatsApp.shared"
CHAT_FILE = "ChatStorage.sqlite"

INSTALL_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class ConfigError(Exception):
    """A settings file is malformed. The message is safe to show."""


def install_name(explicit: str | None = None) -> str:
    name = (explicit or os.environ.get("WVH_WHATSAPP_INSTALL") or DEFAULT_INSTALL).strip()
    if not INSTALL_NAME.fullmatch(name):
        raise ConfigError(
            f"{name!r} can't be an install name. Use lowercase letters, numbers and hyphens, for example robin-whatsapp."
        )
    return name


def home_dir(install: str | None = None) -> Path:
    explicit = os.environ.get("WVH_WHATSAPP_HOME")
    if explicit:
        return Path(explicit).expanduser()
    return Path.home() / "Library" / "Application Support" / install_name(install)


def settings_path(install: str | None = None) -> Path:
    return home_dir(install) / SETTINGS_FILE


def chat_db_path() -> Path:
    explicit = os.environ.get("WVH_WHATSAPP_DB")
    if explicit:
        return Path(explicit).expanduser()
    return WHATSAPP_FOLDER / CHAT_FILE


def python_program() -> Path:
    """The program macOS holds responsible for this connector, and so the one that needs the switch.

    Claude starts the connector's entry script, whose first line names the virtual environment's
    python3.X: a link to the real `bin/python3.X`. That file is the first program started, and
    macOS keeps asking about it even though it hands straight over to `Python.app`. A switch on
    `Python.app` (org.python.python) does not cover it.
    """
    return Path(os.path.realpath(sys.executable))


@dataclass(frozen=True)
class ListedChat:
    name: str
    jid: str
    phone: str | None = None  # for a private id: the number, so a reply can be typed in


@dataclass(frozen=True)
class Config:
    owner_name: str = DEFAULT_OWNER
    timezone: str = "America/Los_Angeles"
    chats: tuple[ListedChat, ...] = field(default_factory=tuple)

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def listed_jids(self) -> frozenset[str]:
        return frozenset(c.jid for c in self.chats)

    def phone_for(self, jid: str) -> str | None:
        return next((c.phone for c in self.chats if c.jid == jid and c.phone), None)


def load_config(install: str | None = None) -> Config:
    path = settings_path(install)
    if not path.exists():
        return Config()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path.name} isn't valid YAML. Run the setup command's status to see the file.") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path.name} should be a set of settings, not a list.")
    tz = str(raw.get("timezone") or "America/Los_Angeles")
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"{tz!r} isn't a time zone. Use one like America/Los_Angeles.") from exc
    chats = []
    for item in raw.get("chats") or []:
        if not isinstance(item, dict) or not item.get("jid"):
            raise ConfigError(f"Every chat on the list in {path.name} needs a jid. Re-add it with the setup command.")
        phone = str(item["phone"]) if item.get("phone") else None
        if phone and not phone.isdigit():
            raise ConfigError(f"The phone for {item.get('name')!r} in {path.name} should be digits only, with the country code.")
        chats.append(ListedChat(name=str(item.get("name") or item["jid"]), jid=str(item["jid"]), phone=phone))
    return Config(owner_name=str(raw.get("owner_name") or DEFAULT_OWNER), timezone=tz, chats=tuple(chats))


def save_config(config: Config, install: str | None = None) -> Path:
    """Write chats.yaml, keeping a dated copy of the old one first. Notes typed into the old file by
    hand stay beside the settings they were beside."""
    from datetime import datetime

    path = settings_path(install)
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old is not None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path.with_name(f"{path.name}.bak-{stamp}").write_text(old, encoding="utf-8")
    data = {
        "owner_name": config.owner_name,
        "timezone": config.timezone,
        "chats": [{"name": c.name, "jid": c.jid, **({"phone": c.phone} if c.phone else {})} for c in config.chats],
    }
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    if old is not None:
        text = keep_notes.with_notes(old, text)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    return path
