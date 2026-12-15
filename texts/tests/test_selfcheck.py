"""The check that stands where Claude stands: a Python that answers to macOS for itself."""

import json
import sys

import pytest

from wvh_texts_mcp import selfcheck
from wvh_texts_mcp.config import python_program

mac_only = pytest.mark.skipif(sys.platform != "darwin", reason="macOS decides this, so only a Mac can run it")


def test_look_gives_states_and_a_count_never_a_message(world):
    assert selfcheck.look() == {"messages": "ok", "contacts": "ok", "cards": 6}


def test_look_reports_blocked_contacts_and_missing_messages(world, monkeypatch, tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o000)
    monkeypatch.setenv("WVH_TEXTS_CONTACTS", str(locked))
    monkeypatch.setenv("WVH_TEXTS_CHAT_DB", str(tmp_path / "nowhere" / "chat.db"))
    try:
        assert selfcheck.look() == {"messages": "missing", "contacts": "blocked", "cards": 0}
    finally:
        locked.chmod(0o755)


def test_what_the_copy_prints_is_one_line_of_states(world, capsys):
    assert selfcheck.main() == 0
    printed = json.loads(capsys.readouterr().out)
    assert set(printed) == {"messages", "contacts", "cards", "self", "program"}


def test_off_a_mac_there_is_no_claude_way_to_test(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert selfcheck.look_as_claude() is None


def test_no_answer_when_macos_will_not_start_it_that_way(world, monkeypatch):
    monkeypatch.setattr(selfcheck, "_spawn_disclaimed", lambda argv, fd: None)
    assert selfcheck.look_as_claude() is None


@mac_only
def test_the_copy_really_answers_for_itself(world):
    """Started the way Claude starts the connector, against the made-up databases."""
    seen = selfcheck.look_as_claude()
    assert seen is not None, "macOS would not start a disclaimed Python here"
    assert seen["self"] is not False
    assert (seen["messages"], seen["contacts"], seen["cards"]) == ("ok", "ok", 6)
    assert seen["program"] == str(python_program()), "the copy must be the program the entry script starts"


def test_an_answer_from_a_different_python_is_not_believed(world, monkeypatch, tmp_path):
    """Python.app's own binary is another identity to macOS: its answer says nothing about the connector."""
    monkeypatch.setattr(selfcheck, "python_program", lambda: tmp_path / "Python.app" / "Contents" / "MacOS" / "Python")
    assert selfcheck.look_as_claude() is None


@mac_only
def test_a_copy_that_borrows_permission_is_not_believed(world, monkeypatch):
    """If the copy is still under someone else's permission, its ok means nothing: fall back."""
    import os

    def plain_spawn(argv, stdout_fd):
        pid = os.fork()
        if pid == 0:
            os.dup2(stdout_fd, 1)
            os.execv(argv[0], argv)
        return pid

    monkeypatch.setattr(selfcheck, "_spawn_disclaimed", plain_spawn)
    assert selfcheck.look_as_claude() is None
