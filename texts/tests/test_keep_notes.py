"""Notes typed into people.yaml by hand are still there after a setup command rewrites it."""

from pathlib import Path

import pytest
import yaml

from wvh_texts_mcp import keep_notes, setup_cli

REPO = Path(__file__).parents[2]
CREW, OTHER_CREW = "chat600000000000000001", "chat600000000000000002"
HEADING = """\
# WvH Texts settings. Sweeps reach only the people and group chats on this list.
# Change it with wvh-texts-setup, not by hand.
"""
NOTED = HEADING + f"""\
owner_name: Robin
sending: on       # Robin 12.2: any session may send

# Robin 12.2: every text is read back
always_read_back: true
allow:
  # the Northwind job
  - name: Dana Northwind      # call, don't text, on Sundays
    handles: ["3125550101"]   # work phone only
  - name: Nico Reyes          # Robin's cousin
groups:
  - name: Crew                # the 2026 one
    chat: {CREW}
  - name: Crew                # the old one
    chat: {OTHER_CREW}
sweep_hold: [Nico Reyes]      # until the move is done
# Next: ask Dana about Sam
"""
NOTES = [line[line.index("#"):] for line in NOTED.removeprefix(HEADING).splitlines() if "#" in line]


@pytest.fixture
def noted(world):
    world.settings.parent.mkdir(parents=True, exist_ok=True)
    world.settings.write_text(NOTED)

    def run(*command) -> str:
        before = yaml.safe_load(world.settings.read_text())
        assert setup_cli.main(["--install", "robin-texts", *command]) == 0
        text = world.settings.read_text()
        assert text.startswith(HEADING) and text.count("# WvH Texts settings.") == text.count("# Change it with") == 1
        assert yaml.safe_load(text) != before, "the command did its job"
        return text

    return run


def test_every_note_stays_beside_its_setting(noted):
    assert noted("allow", "Dana Northwind") == HEADING + f"""\
owner_name: Robin
sending: true  # Robin 12.2: any session may send

# Robin 12.2: every text is read back
always_read_back: true
allow:
# the Northwind job
- name: Dana Northwind  # call, don't text, on Sundays
  handles:  # work phone only
  - '3125550101'
  - dana@example.com
- name: Nico Reyes  # Robin's cousin
groups:
- name: Crew  # the 2026 one
  chat: {CREW}
- name: Crew  # the old one
  chat: {OTHER_CREW}
sweep_hold:  # until the move is done
- Nico Reyes
# Next: ask Dana about Sam
"""


@pytest.mark.parametrize("command", [
    ("owner", "Robin Vale", "--timezone", "America/Chicago"), ("sending", "off"), ("scope", "clients"),
    ("allow", "Nico Alvarez"), ("nickname", "Dee", "Dana Northwind"), ("opt-out", "Sam Hollis"), ("sweep-hold", "Dana Northwind"),
])
def test_no_command_loses_a_note(noted, command):
    text = noted(*command)
    for note in NOTES:
        assert text.count(note) == 1, note


def test_a_removed_group_takes_its_own_note_not_its_namesakes(noted):
    text = noted("remove", CREW)
    assert "# the 2026 one" not in text
    assert f"- name: Crew  # the old one\n  chat: {OTHER_CREW}" in text


def test_a_removed_person_takes_the_note_on_their_line_and_no_other(noted):
    text = noted("remove", "Nico Reyes")
    assert "# Robin's cousin" not in text
    assert "- name: Dana Northwind  # call, don't text, on Sundays" in text and "# until the move is done" in text


def test_a_new_file_starts_with_the_heading(world):
    assert setup_cli.main(["--install", "robin-texts", "sending", "off"]) == 0
    assert world.settings.read_text() == HEADING + "sending: false\n"


def test_the_example_file_keeps_all_its_notes():
    old = (REPO / "texts" / "people.example.yaml").read_text()
    data = yaml.safe_load(old)
    data["allow"].append({"name": "Sam Hollis"})
    new = keep_notes.with_notes(old, yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    notes = [line[line.index("#"):].strip() for line in old.splitlines() if "#" in line]
    assert yaml.safe_load(new) == data and all(note in new for note in notes) and len(notes) > 25


def test_every_connector_has_the_same_copy():
    copies = list(REPO.glob("*/src/*/keep_notes.py"))
    assert len(copies) >= 3 and len({copy.read_bytes() for copy in copies}) == 1
