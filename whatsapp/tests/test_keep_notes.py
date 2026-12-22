"""Notes typed into chats.yaml by hand are still there after a setup command rewrites it."""

import pytest
import yaml

from wvh_whatsapp_mcp import setup_cli
from wvh_whatsapp_mcp.chats import GROUP, PERSON
from wvh_whatsapp_mcp.config import load_config, settings_path

DANA, CREW, OLD_CREW = f"15555550101{PERSON}", f"120363000000000001{GROUP}", f"120363000000000002{GROUP}"
NOTED = f"""\
# Robin keeps this list. Ask before changing it.
owner_name: Robin   # not Rob
timezone: "America/Los_Angeles"

# Robin 12.2: work chats only
chats:
  - name: Dana Northwind    # slow on weekends
    jid: {DANA}
  # the retreat, until March
  - name: Retreat Crew      # the 2026 one
    jid: {CREW}
  - name: Retreat Crew      # last year's
    jid: {OLD_CREW}
# Next: ask Ana
"""
NOTES = [line[line.index("#"):] for line in NOTED.splitlines() if "#" in line]


@pytest.fixture
def noted(world):
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(NOTED, encoding="utf-8")

    def run(*command) -> str:
        assert setup_cli.main(list(command)) == 0
        text = path.read_text(encoding="utf-8")
        assert text != NOTED and [b.read_text(encoding="utf-8") for b in path.parent.glob("*.bak-*")] == [NOTED]
        return text

    return run


def test_every_note_stays_beside_its_setting(noted):
    assert noted("allow", "José Peña") == f"""\
# Robin keeps this list. Ask before changing it.
owner_name: Robin  # not Rob
timezone: America/Los_Angeles

# Robin 12.2: work chats only
chats:
- name: Dana Northwind  # slow on weekends
  jid: {DANA}
# the retreat, until March
- name: Retreat Crew  # the 2026 one
  jid: {CREW}
- name: Retreat Crew  # last year's
  jid: {OLD_CREW}
- name: José Peña
  jid: 15555550125{PERSON}
# Next: ask Ana
"""


@pytest.mark.parametrize("command", [("owner", "Robin Vale", "--timezone", "America/Chicago"), ("allow", "Cousin Sam")])
def test_no_command_loses_a_note(noted, command):
    text = noted(*command)
    for note in NOTES:
        assert text.count(note) == 1, note


def test_a_removed_chat_takes_the_note_on_its_line_and_no_other(noted):
    text = noted("remove", "Dana Northwind")
    assert "# slow on weekends" not in text
    assert f"- name: Retreat Crew  # the 2026 one\n  jid: {CREW}\n- name: Retreat Crew  # last year's\n  jid: {OLD_CREW}" in text


def test_a_note_never_moves_to_another_chat_with_the_same_name(noted):
    from dataclasses import replace

    from wvh_whatsapp_mcp.config import save_config

    config = load_config()
    text = save_config(replace(config, chats=tuple(c for c in config.chats if c.jid != CREW))).read_text(encoding="utf-8")
    assert "# the 2026 one" not in text and f"- name: Retreat Crew  # last year's\n  jid: {OLD_CREW}" in text


def test_a_new_file_has_only_the_settings(world):
    assert setup_cli.main(["owner", "Robin", "--timezone", "America/Chicago"]) == 0
    assert settings_path().read_text(encoding="utf-8") == "owner_name: Robin\ntimezone: America/Chicago\nchats: []\n"
    assert yaml.safe_load(settings_path().read_text(encoding="utf-8"))["chats"] == []
