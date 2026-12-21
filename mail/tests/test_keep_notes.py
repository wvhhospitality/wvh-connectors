"""Notes typed into the settings file by hand are still there after a setup command rewrites it."""

from pathlib import Path

import pytest
import yaml

from wvh_mail_mcp import keep_notes, setup_cli

from conftest import settings_folder, write_settings

EXAMPLE = Path(__file__).parent.parent / "accounts.example.yaml"
NOTED = """\
# WvH Mail settings. No passwords here: those are in the Mac's Keychain.
# Robin keeps this file. Ask before changing it.
owner_name: Robin
accounts:
- email: robin@example.com    # the main one
  label: Studio
# Robin 12.2: this one is read only
- email: robin.jones@example.net
  label: "Desk #2"            # by the window
internal_domains: [example.com, example.net]  # both are Robin's
sending: true

# Robin 12.2: every send is read back
always_read_back: true
# Next: ask Dana about the shared mailbox
"""


def dump(data) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def rewritten(command, code=0) -> str:
    assert setup_cli.main(command) == code
    return (settings_folder() / "accounts.yaml").read_text()


def test_every_note_stays_beside_its_setting(home):
    write_settings(NOTED)
    assert rewritten(["copy-self", "on", "robin@example.com"]) == """\
# WvH Mail settings. No passwords here: those are in the Mac's Keychain.
# Robin keeps this file. Ask before changing it.
owner_name: Robin
accounts:
- email: robin@example.com  # the main one
  label: Studio
  copy_self_on_send: true
# Robin 12.2: this one is read only
- email: robin.jones@example.net
  label: 'Desk #2'  # by the window
internal_domains:  # both are Robin's
- example.com
- example.net
sending: true

# Robin 12.2: every send is read back
always_read_back: true
# Next: ask Dana about the shared mailbox
"""


def test_a_second_rewrite_changes_nothing_more(home):
    write_settings(NOTED)
    first = rewritten(["copy-self", "on", "robin@example.com"])
    assert rewritten(["copy-self", "on", "robin@example.com"]) == first


@pytest.mark.parametrize("command", [
    ["owner", "Robin Vale", "--timezone", "America/Chicago"], ["sending", "off"], ["drafts", "off"],
    ["copy-self", "on", "robin@example.com"], ["identity", "add", "Desk"],
])
def test_no_command_loses_a_note(home, command):
    write_settings(NOTED)
    text = rewritten(command)
    for note in ("# Robin keeps this file. Ask before changing it.", "# the main one", "# Robin 12.2: this one is read only",
                 "# by the window", "# both are Robin's", "# Robin 12.2: every send is read back",
                 "# Next: ask Dana about the shared mailbox"):
        assert text.count(note) == 1, note
    assert text.count("# WvH Mail settings.") == 1, "the file's own heading isn't repeated"


def test_a_removed_mailbox_takes_the_note_on_its_line_and_no_other(home):
    write_settings(NOTED)
    text = rewritten(["remove", "robin.jones@example.net"])
    assert "# by the window" not in text and "# the main one" in text
    assert "# Robin 12.2: this one is read only\ninternal_domains:" in text, "a note above it is kept, just below"


def test_a_file_without_notes_gets_the_heading(home):
    write_settings("owner_name: Robin\naccounts: []\n")
    assert rewritten(["sending", "off"]) == (
        "# WvH Mail settings. No passwords here: those are in the Mac's Keychain.\nowner_name: Robin\naccounts: []\nsending: false\n")


def test_the_example_file_keeps_all_its_notes():
    old = EXAMPLE.read_text()
    data = yaml.safe_load(old)
    data["accounts"].append({"email": "new@example.org"})
    data["always_read_back"] = True
    new = keep_notes.with_notes(old, dump(data))
    assert yaml.safe_load(new) == data
    notes = [line[line.index("#"):].strip() for line in old.splitlines() if "#" in line]
    assert all(note in new for note in notes) and len(notes) > 40


@pytest.mark.parametrize("value", ["a # b", "'quoted' # not a note", "long " * 40, "two\nlines", "two\n# lines\n", "", "#start", "é — ü"])
def test_a_hash_or_a_long_value_is_never_mistaken_for_a_note(value):
    old = "# top\n" + dump({"one": value, "two": [value, "x"]}).rstrip("\n") + "\n# end\n"
    for data in ({"one": value, "two": [value, "x"]}, {"one": value, "two": [value, "x", "y"], "three": value}, {"two": ["x"]}):
        new = keep_notes.with_notes(old, dump(data))
        assert yaml.safe_load(new) == data
        assert new.startswith("# top\n") and new.count("# top\n") == 1 and new.count("# end\n") == 1


def test_a_note_beside_a_value_that_becomes_several_lines_goes_above_it():
    text = "word " * 40
    new = keep_notes.with_notes(f"a: 1\nnote_text: {text.strip()}  # Robin's words\n", dump({"a": 1, "note_text": text.strip()}))
    assert yaml.safe_load(new) == {"a": 1, "note_text": text.strip()}
    assert "a: 1\n# Robin's words\nnote_text:" in new


def test_a_blank_line_inside_a_value_is_not_carried_like_a_note():
    old = "# top\n" + dump({"one": "two\nlines", "two": 2})
    assert keep_notes.with_notes(old, dump({"one": "two\nlines", "two": 2})) == old


def test_a_note_that_would_change_a_setting_goes_to_the_top_instead(monkeypatch):
    """However a note came to be misplaced, the settings come first and the note is still kept."""
    new = dump({"one": "two\nlines", "two": 2})
    inside = next(i for i, row in enumerate(new.splitlines()) if "lines" in row)
    spots = keep_notes._spots
    monkeypatch.setattr(keep_notes, "_spots", lambda text: [(s, inside if text == new else r, v, k) for s, r, v, k in spots(text)])
    assert keep_notes.with_notes("# a note\none: 1\ntwo: 2\n", new) == "# a note\n" + new
