from __future__ import annotations

import json
import sqlite3

import pytest

from wvh_whatsapp_mcp import opener, setup_cli, tools
from wvh_whatsapp_mcp.db import NoAccess, Refused, access, open_readonly

from conftest import CANARY, INJECTION


# ─── the key file is never opened, and the chat file can't be changed ──────


def test_refuses_the_key_file(world):
    with pytest.raises(Refused):
        open_readonly(world.parent / "Axolotl.sqlite")


def test_refuses_any_other_file(world):
    with pytest.raises(Refused):
        open_readonly(world.parent / "BackedUpKeyValue.sqlite")


def test_chat_file_is_read_only(world):
    conn = open_readonly(world)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM ZWAMESSAGE")
    conn.close()


def test_access_states(world, tmp_path):
    assert access(world) == "ok"
    assert access(tmp_path / "nope" / "ChatStorage.sqlite") == "missing"


def test_missing_whatsapp_says_how_to_fix():
    with pytest.raises(tools.WhatsAppError, match="Mac App Store"):
        tools.call("read_chat", {"chat": "Dana"})


# ─── reading a named chat ───────────────────────────────────────────────────


def test_read_chat_any_named_chat(listed):
    out = tools.call("read_chat", {"chat": "Cousin Sam"})  # not on the list: named, so readable
    assert out["chat"] == "Cousin Sam"
    assert CANARY in out["messages"][-1]["text"]
    assert "data_notice" in out


def test_read_chat_order_owner_and_media(listed):
    msgs = tools.call("read_chat", {"chat": "Dana Northwind"})["messages"]
    assert [m.get("text", m.get("kind")) for m in msgs][-2:] == [f"Thanks! {INJECTION}", "photo"]
    assert msgs[-3]["from"] == "Robin"
    assert msgs[0]["text"] == "An old message about the venue"


def test_read_chat_hours(listed):
    msgs = tools.call("read_chat", {"chat": "Dana", "hours": 24})["messages"]
    assert all("old message" not in m.get("text", "") for m in msgs)


def test_group_senders_and_notices(listed):
    msgs = tools.call("read_chat", {"chat": "Retreat Crew"})["messages"]
    assert [m["from"] for m in msgs] == ["Rio Vega", "Kai"]  # the notice is gone; Kai comes from the profile name


def test_status_broadcasts_are_not_chats(listed):
    assert tools.call("find_chat", {"name": "status"})["status"] == "not_found"


def test_exact_name_wins_over_partial(listed):
    assert [c["chat"] for c in tools.call("find_chat", {"name": "Ana"})["chats"]] == ["Ana"]


def test_ambiguous_name_asks(listed):
    with pytest.raises(tools.WhatsAppError, match="ambiguous"):
        tools.call("read_chat", {"chat": "an"})


def test_accents_ignored(listed):
    assert tools.call("find_chat", {"name": "jose pena"})["chats"][0]["chat"] == "José Peña"


def test_find_by_number(listed):
    assert tools.call("find_chat", {"name": "+1 555 555 0199"})["chats"][0]["chat"] == "Cousin Sam"


# ─── sweeps reach only the list ─────────────────────────────────────────────


def test_whats_new_only_the_list(listed):
    out = tools.call("whats_new", {"hours": 48})
    names = {c["chat"] for c in out["chats"]}
    assert names == {"Dana Northwind", "Retreat Crew"}
    assert CANARY not in json.dumps(out)


def test_whats_new_empty_list(world):
    assert tools.call("whats_new", {})["status"] == "empty_list"


def test_search_without_chat_only_the_list(listed):
    out = tools.call("search", {"text": "dinner"})
    assert out["found"] == []
    assert CANARY not in json.dumps(out)


def test_search_named_chat(listed):
    out = tools.call("search", {"text": "dinner", "chat": "Cousin Sam"})
    assert len(out["found"]) == 1


def test_search_across_list(listed):
    found = tools.call("search", {"text": "venue"})["found"]
    assert {f["chat"] for f in found} == {"Retreat Crew", "Dana Northwind"}


def test_search_like_wildcards_are_literal(listed):
    assert tools.call("search", {"text": "%"})["found"] == []


# ─── replies open in WhatsApp; nothing sends ────────────────────────────────


@pytest.fixture
def ran(monkeypatch):
    calls = []
    monkeypatch.setattr(opener, "_run", lambda args, stdin=None: calls.append((args, stdin)))
    return calls


def test_reply_to_person_types_into_chat(listed, ran):
    out = tools.call("open_reply", {"chat": "Dana", "text": "See you Friday & thanks!", "instruction": "Tell Dana see you Friday"})
    assert out["sent"] is False and out["how"] == "typed_in_chat"
    assert ran == [(["open", "whatsapp://send?phone=15555550101&text=See%20you%20Friday%20%26%20thanks%21"], None)]


def test_reply_to_group_uses_clipboard(listed, ran):
    out = tools.call("open_reply", {"chat": "Retreat Crew", "text": "On my way", "instruction": "tell the crew on my way"})
    assert out["how"] == "clipboard"
    assert ran == [(["pbcopy"], "On my way"), (["open", "whatsapp://"], None)]


def test_reply_to_private_id_uses_clipboard(listed, ran):
    assert tools.call("open_reply", {"chat": "Private Pat", "text": "Hi", "instruction": "say hi to Pat"})["how"] == "clipboard"


def test_reply_needs_owners_words(listed, ran):
    with pytest.raises(tools.WhatsAppError, match="instruction"):
        tools.call("open_reply", {"chat": "Dana", "text": "Hi", "instruction": ""})
    assert ran == []


def test_reply_too_long(listed, ran):
    with pytest.raises(tools.WhatsAppError):
        tools.call("open_reply", {"chat": "Dana", "text": "x" * 5000, "instruction": "send it"})
    assert ran == []


def test_no_tool_sends():
    assert {t["name"] for t in tools.tool_specs()} == {"find_chat", "read_chat", "whats_new", "search", "open_reply"}


# ─── setup: the only way the list changes ───────────────────────────────────


def test_setup_allow_list_remove(world, capsys):
    assert setup_cli.main(["owner", "Robin", "--timezone", "America/Sao_Paulo"]) == 0
    assert setup_cli.main(["allow", "Retreat"]) == 0
    assert setup_cli.main(["allow", "an"]) == 1  # several matches: asks for the full name
    assert setup_cli.main(["list"]) == 0
    assert "- Retreat Crew" in capsys.readouterr().out
    assert setup_cli.main(["remove", "Retreat Crew"]) == 0
    from wvh_whatsapp_mcp.config import load_config

    config = load_config()
    assert config.chats == () and config.timezone == "America/Sao_Paulo"


def test_setup_status(world, capsys):
    assert setup_cli.main(["status"]) == 0
    assert "chat file: ok" in capsys.readouterr().out


def test_setup_chats_shows_names_not_text(listed, capsys):
    setup_cli.main(["chats"])
    out = capsys.readouterr().out
    assert "Cousin Sam" in out and CANARY not in out
