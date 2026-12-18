"""The check that stands where Claude stands: a Python that answers to macOS for itself."""

import json
import sys

import pytest

from wvh_whatsapp_mcp import selfcheck, setup_cli
from wvh_whatsapp_mcp.config import python_program
from wvh_whatsapp_mcp.db import full_disk_access_fix

mac_only = pytest.mark.skipif(sys.platform != "darwin", reason="macOS decides this, so only a Mac can run it")


def test_look_gives_a_state_never_a_message(world):
    assert selfcheck.look() == {"chat": "ok"}


def test_look_says_missing_without_whatsapp():
    assert selfcheck.look() == {"chat": "missing"}


def test_what_the_copy_prints_is_one_line_of_states(world, capsys):
    assert selfcheck.main() == 0
    printed = json.loads(capsys.readouterr().out)
    assert set(printed) == {"chat", "self", "program"}


def test_off_a_mac_there_is_no_claude_way_to_test(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert selfcheck.look_as_claude() is None


def test_no_answer_when_macos_will_not_start_it_that_way(world, monkeypatch):
    monkeypatch.setattr(selfcheck, "_spawn_disclaimed", lambda argv, fd: None)
    assert selfcheck.look_as_claude() is None


@mac_only
def test_the_copy_really_answers_for_itself(world):
    seen = selfcheck.look_as_claude()
    assert seen is not None, "macOS would not start a disclaimed Python here"
    assert seen["self"] is not False
    assert seen["chat"] == "ok"
    assert seen["program"] == str(python_program())


def test_an_answer_from_a_different_python_is_not_believed(world, monkeypatch, tmp_path):
    monkeypatch.setattr(selfcheck, "python_program", lambda: tmp_path / "Python.app" / "Contents" / "MacOS" / "Python")
    assert selfcheck.look_as_claude() is None


def test_status_says_how_it_checked_and_names_the_program(world, capsys, monkeypatch):
    monkeypatch.setattr(setup_cli, "look_as_claude", lambda: None)
    assert setup_cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "Checked: from this shell only" in out
    assert f"Python for macOS: {python_program()}" in out


def test_status_blocked_as_claude_shows_the_fix(world, capsys, monkeypatch):
    monkeypatch.setattr(setup_cli, "look_as_claude", lambda: {"chat": "blocked", "self": True, "program": "x"})
    assert setup_cli.main(["status"]) == 1
    out = capsys.readouterr().out
    assert "chat file: blocked" in out and "Checked: as Claude runs it" in out
    assert "this shell's permission" in out  # the shell itself can open it in the test world
    assert "Python.app" in out and "Command-Shift-G" in out


def test_the_fix_names_the_real_program_not_python_app():
    fix = full_disk_access_fix()
    assert str(python_program()) in fix
    assert "does not cover it" in fix
