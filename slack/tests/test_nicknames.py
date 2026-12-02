"""Nicknames and follow-ups: smarter about who was meant, with every guardrail kept.

Every name here is made up. Nothing reaches Slack; the recorder from test_writes stands in.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from wvh_slack_mcp import nicknames, server, writes
from tests.test_writes import ASK_CHRIS, audit, preview, sent, world  # noqa: F401  (fixtures)


def _nicks(**table):
    path = nicknames.path()
    path.write_text(yaml.safe_dump({"nicknames": table}))


def _confirm(world, reply, yes="yes, send it"):
    cfg, pool, tickets = world
    return writes.confirm(cfg, pool, tickets, reply["confirm_with"]["ticket"],
                          reply["confirm_with"]["expect_realm"], owner_reply=yes)


# ─── Nicknames ────────────────────────────────────────────────────────────


def test_a_known_nickname_names_the_person(world):
    _nicks(Danny="Dana Northwind")
    reply = preview(world, instruction="Ask Danny at Northwind if the estimate looks right")
    assert not reply.get("blocked") and "confirm_with" in reply


def test_a_new_nickname_is_read_back_then_remembered_only_after_yes(world):
    reply = preview(world, instruction="Slack Danny that the estimate looks right", said_as="Danny")
    assert not reply.get("blocked") and reply["read_back_required"]
    assert any("Danny" in f and "teaches" in f for f in reply["flags"])
    assert nicknames.lookup("Danny") is None, "nothing is learned from a preview alone"
    done = _confirm(world, reply)
    assert done["done"] and "Danny means Dana Northwind" in done["nickname"]
    assert nicknames.lookup("danny") == "Dana Northwind"


def test_a_learned_nickname_works_next_time_without_said_as(world):
    reply = preview(world, instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    _confirm(world, reply)
    again = preview(world, instruction="Ask Danny at Northwind when the crew starts", text="When does the crew start?")
    assert not again.get("blocked")


def test_said_as_has_to_be_the_owners_own_word(world):
    reply = preview(world, instruction="Ask about the estimate", said_as="Danny")
    assert reply["blocked"] and any("isn't in" in r for r in reply["reasons"])


def test_a_nickname_that_means_someone_else_is_refused(world):
    _nicks(Danny="Nico Reyes")
    reply = preview(world, instruction="Slack Danny the estimate", said_as="Danny")
    assert reply["blocked"] and any("Nico Reyes" in r for r in reply["reasons"])


def test_a_nickname_already_taken_is_never_overwritten(world):
    _nicks(Danny="Nico Reyes")
    assert nicknames.remember("Danny", "Dana Northwind") == "conflict"
    assert nicknames.lookup("Danny") == "Nico Reyes"


def test_nicknames_hold_names_only(world):
    assert nicknames.remember("Danny", "dana@example.com") == "conflict"
    assert nicknames.remember("Danny", "Dana 555 0100") == "conflict"
    assert nicknames.load() == {}


def test_a_nickname_never_skips_any_other_rule(world):
    _nicks(Danny="Dana Northwind")
    assert preview(world, instruction="Slack Danny", text="the login is password: hunter2")["blocked"]
    assert preview(world, instruction="Slack Danny", text="Same crew as Oak & Iron?")["blocked"]
    with pytest.raises(Exception):
        preview(world, workspace="CPK", instruction="Slack Danny")  # a hold stays absolute


def test_find_person_knows_nicknames(world):
    _nicks(Danny="Dana Northwind")
    cfg, pool, _ = world
    found = server._find_person(cfg, pool, "Danny")
    assert any(m["name"] == "Dana Northwind" for m in found["matches"])
    assert "said_as" in found["known_as"]


# ─── Follow-ups in a conversation already going ──────────────────────────


def test_a_follow_up_continues_the_conversation_with_a_read_back(world):
    _confirm(world, preview(world))
    reply = preview(world, instruction="tell her yes", text="Yes.")
    assert not reply.get("blocked") and reply["read_back_required"]
    assert any(f.startswith("Continuing your conversation with Dana Northwind") for f in reply["flags"])


def test_a_follow_up_after_reading_the_conversation(world):
    cfg, pool, _ = world
    target = pool.resolve_target(cfg.find("NB"), "Dana")
    writes.note_read("NB", "Dana", target.id)
    reply = preview(world, instruction="tell her yes", text="Yes.")
    assert not reply.get("blocked") and any("just read" in f for f in reply["flags"])


def test_without_a_conversation_going_a_pronoun_is_still_refused(world):
    assert preview(world, instruction="tell her yes", text="Yes.")["blocked"]


def test_a_follow_up_never_crosses_into_another_workspace(world):
    _confirm(world, preview(world))
    reply = preview(world, workspace="JNV", to="Nico", instruction="tell him yes", text="Yes.")
    assert reply["blocked"]


def test_a_follow_up_goes_stale(world):
    _confirm(world, preview(world))
    path = world[0].source_path.with_name("writes.jsonl")
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    old = (datetime.now(timezone.utc) - timedelta(hours=13)).isoformat(timespec="seconds")
    path.write_text("".join(json.dumps({**r, "at": old}) + "\n" for r in rows))
    writes._SHOWN.clear()  # thirteen hours on, the preview is long gone too
    assert preview(world, instruction="tell her yes", text="Yes.")["blocked"]


def test_the_record_names_the_conversation(world):
    _confirm(world, preview(world))
    row = audit(world)[-1]
    assert row["event"] == "done" and row["target_id"]


# ─── Pronouns: whoever is in view, never a nickname ──────────────────────


def test_a_pronoun_is_read_back_and_never_remembered(world):
    reply = preview(world, instruction="tell her the estimate looks right", said_as="her")
    assert not reply.get("blocked") and reply["read_back_required"]
    assert any("points at whoever is in view" in f for f in reply["flags"])
    done = _confirm(world, reply)
    assert done["done"] and "nickname" not in done
    assert nicknames.lookup("her") is None


def test_an_old_pronoun_row_means_no_one(world):
    _nicks(her="Nico Reyes", Danny="Dana Northwind")
    assert nicknames.lookup("her") is None and nicknames.lookup("Danny") == "Dana Northwind"
    reply = preview(world, instruction="tell her the estimate looks right", said_as="her")
    assert not reply.get("blocked") and not any("Nico Reyes" in f for f in reply["flags"])


def test_find_person_answers_a_pronoun_plainly(world):
    cfg, pool, _ = world
    found = server._find_person(cfg, pool, "her")
    assert found["pronoun"] and found["matches"] == [] and "never saved as a nickname" in found["note"]


def test_saving_a_pronoun_is_refused_with_a_reason(world):
    assert nicknames.remember("them", "Dana Northwind") == "pronoun"
    assert nicknames.load() == {}


# ─── Nicknames pinned to the Slack account itself ────────────────────────
# Contacts says "Dana Rose Northwind"; her Slack profile says "Dana Northwind". The name
# alone can't tie them together, so the guard refused. A pin to her Slack id does.

DANA_ID = "U0DANA001"


def test_a_name_that_differs_from_the_slack_profile_is_refused_without_a_pin(world):
    _nicks(Danny="Dana Rose Northwind")
    reply = preview(world, to=DANA_ID, instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    assert reply["blocked"] and any("Dana Rose Northwind" in r for r in reply["reasons"])


def test_a_pinned_nickname_is_checked_by_slack_id_first(world):
    _nicks(Danny="Dana Rose Northwind")
    assert nicknames.remember_account("Danny", "slack", "T_NB", DANA_ID) == "saved"
    reply = preview(world, to=DANA_ID, instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    assert not reply.get("blocked") and "confirm_with" in reply
    assert nicknames.lookup("Danny") == "Dana Rose Northwind", "the name stays for mail and texts"


def test_a_pin_to_another_account_is_refused_even_when_the_name_matches(world):
    _nicks(Danny="Dana Northwind")
    nicknames.remember_account("Danny", "slack", "T_NB", "U0DANA002")
    reply = preview(world, to=DANA_ID, instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    assert reply["blocked"] and any("different Slack account" in r for r in reply["reasons"])
    assert sent(world) == []


def test_a_pinned_nickname_finds_the_recipient(world):
    _nicks(Danny="Dana Rose Northwind")
    nicknames.remember_account("Danny", "slack", "T_NB", DANA_ID)
    reply = preview(world, to="Danny", instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    assert not reply.get("blocked") and reply["to"] == "Dana Northwind"


def test_a_pin_counts_only_in_its_own_workspace(world):
    _nicks(Danny="Dana Rose Northwind")
    nicknames.remember_account("Danny", "slack", "T_OI", DANA_ID)
    reply = preview(world, to=DANA_ID, instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    assert reply["blocked"], "a pin in another workspace says nothing about this one"


def test_a_pin_never_skips_any_other_rule(world):
    _nicks(Danny="Dana Rose Northwind")
    nicknames.remember_account("Danny", "slack", "T_NB", DANA_ID)
    reply = preview(world, to=DANA_ID, instruction="Slack Danny the estimate", said_as="Danny",
                    text="The Oak & Iron numbers are attached")
    assert reply["blocked"] and any("another workspace" in r for r in reply["reasons"])


def test_a_new_nickname_is_pinned_only_after_yes(world):
    reply = preview(world, to=DANA_ID, instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    assert nicknames.account("Danny", "slack", "T_NB") is None, "nothing is pinned from a preview alone"
    done = _confirm(world, reply)
    assert nicknames.account("Danny", "slack", "T_NB") == DANA_ID and "pinned" in done["nickname_account"]
    assert nicknames.lookup("Danny") == "Dana Northwind"


def test_a_known_nickname_gets_pinned_on_the_next_yes(world):
    _nicks(Danny="Dana Northwind")
    reply = preview(world, to=DANA_ID, instruction="Slack Danny at Northwind the estimate", said_as="Danny")
    _confirm(world, reply)
    assert nicknames.account("Danny", "slack", "T_NB") == DANA_ID


def test_pins_hold_ids_only_and_are_never_overwritten(world):
    assert nicknames.remember_account("Danny", "slack", "T_NB", DANA_ID) == "saved"
    assert nicknames.remember_account("danny", "slack", "T_NB", DANA_ID) == "known"
    assert nicknames.remember_account("Danny", "slack", "T_NB", "U0NICO001") == "conflict"
    assert nicknames.remember_account("Danny", "slack", "T_NB", "dana@example.com") == "conflict"
    assert nicknames.remember_account("her", "slack", "T_NB", DANA_ID) == "pronoun"
    assert nicknames.account("Danny", "slack", "T_NB") == DANA_ID


def test_saving_a_name_keeps_the_pins(world):
    nicknames.remember_account("Danny", "slack", "T_NB", DANA_ID)
    assert nicknames.remember("Nic", "Nico Reyes") == "saved"
    assert nicknames.account("Danny", "slack", "T_NB") == DANA_ID
    assert nicknames.load() == {"nic": "Nico Reyes"}, "pins never show up as names"


def test_find_person_finds_a_pinned_account(world):
    _nicks(Danny="Dana Rose Northwind")
    nicknames.remember_account("Danny", "slack", "T_NB", DANA_ID)
    cfg, pool, _ = world
    found = server._find_person(cfg, pool, "Danny")
    assert [m["id"] for m in found["matches"] if m["client_code"] == "NB"] == [DANA_ID]
