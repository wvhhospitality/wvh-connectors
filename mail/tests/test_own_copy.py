"""A mailbox that copies itself on mail it sends outside (copy_self_on_send).

Two things have to hold: the copy is always there and always shown, and it never helps a
message past the checks. Every name and address here is made up, and nothing leaves.
"""

import asyncio
import json

import pytest

from wvh_mail_mcp import server as srv
from wvh_mail_mcp import smtp_client as smtp
from wvh_mail_mcp.config import Account

from conftest import TWO_MAILBOXES, FakePool, raw_message, settings_folder, write_settings

ALL_MAIL = "[Gmail]/All Mail"
SENT = "[Gmail]/Sent Mail"
OWN = "robin@example.com"
COPYING = TWO_MAILBOXES.replace("    label: Studio\n", "    label: Studio\n    copy_self_on_send: true\n")


def run(tool: str, **args):
    return asyncio.run(srv._DISPATCH[tool](args))


def send(**args):
    return run("send_message", **{"account": "Studio", "subject": "The deck", "body": "Here it is.", **args})


def reply(**args):
    return run("reply_message", **{"account": "Studio", "uid": 7, "body": "Friday works.", **args})


def confirm(preview):
    return run("confirm_send", ticket=preview["confirm_with"]["ticket"], expect_account=OWN, owner_reply="yes, send it")


def records():
    path = settings_folder() / "sent.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@pytest.fixture
def ready(isolated, fake_imap, fake_smtp):
    """Robin's Studio mailbox, copying itself. It knows Dana, and has a name of its own: Robin Vale."""
    write_settings(COPYING)
    isolated.set_password("robin-mail", OWN, "abcdabcdabcdabcd")
    fake_imap.folders[ALL_MAIL][1] = (raw_message(sender="Dana Northwind <dana@example.org>", message_id="<d1@example.org>"), ())
    fake_imap.folders[ALL_MAIL][2] = (raw_message(sender=f"Robin Vale <{OWN}>", to="someone@example.net", message_id="<r1@example.com>"), ())
    fake_imap.folders["INBOX"][7] = (raw_message(
        sender="Dana Northwind <dana@example.org>", to=f"{OWN}, sam@example.com",
        cc=f"Nico Reyes <nico@example.org>, {OWN}", message_id="<abc123@example.org>"), ())
    return fake_imap


# ─── The copy is there, and shown ────────────────────────────────────────────


def test_new_mail_going_outside_carries_the_copy(ready, fake_smtp):
    out = send(to="dana@example.org", instruction="Email Dana the deck")
    assert out["cc"] == OWN and f"; cc {OWN};" in out["say_this"] and not out.get("blocked")
    done = confirm(out)
    assert done["cc"] == OWN
    (msg,) = fake_smtp.sent
    assert (msg["From"], msg["To"], msg["Cc"]) == (OWN, "dana@example.org", OWN)


def test_a_reply_carries_the_copy_and_stays_in_its_conversation(ready, fake_smtp):
    out = reply(instruction="tell Dana Friday works")
    assert out["to"] == "dana@example.org" and out["cc"] == OWN and f"; cc {OWN};" in out["say_this"]
    confirm(out)
    (msg,) = fake_smtp.sent
    assert (msg["To"], msg["Cc"]) == ("dana@example.org", OWN)
    assert msg["In-Reply-To"] == msg["References"] == "<abc123@example.org>" and msg["Subject"] == "Re: Friday works"


def test_a_reply_all_copies_everyone_else_and_this_mailbox_once(ready, fake_smtp):
    out = reply(reply_all=True, instruction="reply all to Dana that Friday works")
    assert f"; cc sam@example.com, nico@example.org, {OWN};" in out["say_this"]
    confirm(out)
    assert fake_smtp.sent[0]["Cc"] == f"sam@example.com, nico@example.org, {OWN}"


@pytest.mark.parametrize("extra", [{"cc": OWN}, {"cc": "Robin Vale <Robin@Example.com>"}, {"cc": ["sam@example.com", OWN]}, {"bcc": OWN}])
def test_it_is_never_added_twice(ready, extra):
    out = send(to="dana@example.org", instruction="Email Dana the deck", **extra)
    everyone = " ".join(str(out.get(k, "")) for k in ("to", "cc", "bcc")).lower()
    assert everyone.count(OWN) == 1 and not out.get("blocked")


def test_mail_to_itself_gets_no_copy(ready, fake_smtp):
    out = send(to=OWN, instruction="send me the notes")
    assert "cc" not in out and "cc" not in out["say_this"] and out["read_back_required"] is False
    confirm(out)
    assert fake_smtp.sent[0]["Cc"] is None


def test_mail_that_stays_inside_gets_no_copy(ready):
    assert "cc" not in send(to="sam@example.com", instruction="Email sam@example.com the deck")


def test_one_person_outside_among_colleagues_is_enough(ready):
    assert send(to="sam@example.com", bcc="dana@example.org", instruction="Email Dana the deck")["cc"] == OWN


def test_another_mailbox_on_this_mac_is_outside_too(ready):
    """It may belong to a different company, whatever the read-back counts as inside."""
    assert send(to="robin.personal@example.net", instruction="Email robin.personal@example.net the deck")["cc"] == OWN


# ─── Off unless the settings say so ──────────────────────────────────────────


@pytest.mark.parametrize("settings", [TWO_MAILBOXES, COPYING.replace("send: true", "send: off")])
def test_off_means_no_copy_anywhere(ready, settings):
    write_settings(settings)
    assert "cc" not in send(to="dana@example.org", instruction="Email Dana the deck")
    assert "cc" not in reply(instruction="tell Dana Friday works")
    assert reply(reply_all=True, instruction="reply all to Dana")["cc"] == "sam@example.com, nico@example.org"


def test_it_is_set_one_mailbox_at_a_time(ready):
    out = send(account="Personal", to="dana@example.org", instruction="Email dana@example.org the deck")
    assert "cc" not in out, "Studio's setting says nothing about Personal"
    listed = {a["label"]: a.get("copies_itself") for a in run("list_accounts", probe=False)["accounts"]}
    assert listed == {"Studio": True, "Personal": None}


def test_a_draft_is_saved_as_written(ready):
    assert "cc" not in run("append_draft", account="Studio", to="dana@example.org", subject="The deck", body="Here it is.")


def test_at_a_shared_provider_everyone_else_is_outside():
    robin = Account(email="robin.vale@" + "gmail.com", copy_self_on_send=True)
    assert smtp.with_own_copy(robin, "dana.n@" + "gmail.com") == [robin.email]
    assert smtp.with_own_copy(robin, robin.email) == []


# ─── The copy never helps a message past the checks ──────────────────────────

STRANGER = "stranger@example.net"
WORDING = [
    {"to": STRANGER, "instruction": "Robin Vale wants the deck out"},                  # the mailbox's own name
    {"to": STRANGER, "instruction": "send the deck from robin@example.com"},           # its own address
    {"to": STRANGER, "instruction": "send it to example"},                             # its own domain, by ear
    {"to": STRANGER, "instruction": "send me the deck"},                               # "me" is the owner, not a stranger
    {"to": STRANGER, "instruction": "send it"},
    {"to": STRANGER, "instruction": "yes"},
    {"to": STRANGER, "instruction": ""},
    {"to": STRANGER, "instruction": "email her the deck", "said_as": "her"},
    {"to": STRANGER, "instruction": "email Pat the deck", "said_as": "Pat"},           # the nickname points at the stranger
    {"to": STRANGER, "instruction": "email Pat the deck", "said_as": "Danny"},
    {"to": "nico@example.org", "instruction": "Email Dana the deck"},
    {"to": ["dana@example.org", STRANGER], "instruction": "Email Dana the payroll", "body": "Payroll runs Friday."},
    {"to": OWN, "cc": STRANGER, "instruction": "send it to example"},                  # on the to line by hand
    {"to": "dana@example.org", "instruction": "Email Dana the deck"},
]


def verdict(ready, settings, **args):
    srv.state.__init__()
    srv.state._pool = FakePool(ready)
    (settings_folder() / "sent.jsonl").unlink(missing_ok=True)
    write_settings(settings)
    out = send(**args)
    return {k: out.get(k) for k in ("blocked", "reasons", "flags", "read_back_required", "will_remember", "understood")}


@pytest.mark.parametrize("args", WORDING, ids=lambda a: f"{a['instruction']!r} to {a['to']}")
def test_every_verdict_is_the_one_it_would_be_without_the_copy(ready, args):
    # Sent Mail already full of its own copies, as it will be after a week of this.
    ready.folders[SENT][1] = (raw_message(sender=f"Robin Vale <{OWN}>", to="dana@example.org", cc=OWN, message_id="<s1@example.com>"), ())
    with_copy = verdict(ready, COPYING, **args)
    # The same history without copies. (The fake search reads From lines too, so this one has no address of Robin's.)
    ready.folders[SENT][1] = (raw_message(sender="someone@example.net", to="dana@example.org", message_id="<s1@example.net>"), ())
    assert with_copy == verdict(ready, TWO_MAILBOXES, **args)


@pytest.mark.parametrize("args", WORDING[:7], ids=lambda a: repr(a["instruction"]))
def test_a_stranger_stays_blocked_even_when_the_copy_is_typed_by_hand(ready, args):
    out = send(**args, cc=OWN)
    assert out["blocked"] and "confirm_with" not in out


def test_a_reply_to_someone_unnamed_is_still_blocked(ready):
    assert reply(instruction="Robin Vale says yes")["blocked"]


def test_a_nickname_is_learned_for_the_person_never_for_this_mailbox(ready):
    out = send(to="dana@example.org", said_as="Danny", instruction="email Danny the deck")
    assert out["will_remember"] == "Danny = Dana Northwind"
    assert "will_remember" not in send(to=STRANGER, said_as="Pat", instruction="email Pat the deck")


def test_a_secret_still_never_goes_out(ready):
    out = send(to="dana@example.org", body="pass" + "word: " + "hunter2" * 2, instruction="Email Dana")
    assert out["blocked"] and "Secrets never go out" in " ".join(out["reasons"])


@pytest.mark.parametrize("restart", [False, True])
def test_a_follow_up_continues_to_the_person_not_to_the_copy(ready, fake_smtp, restart):
    confirm(send(to="dana@example.org", instruction="Email Dana the deck"))
    (row,) = records()
    assert row["recipients"] == ["dana@example.org", OWN] and row["own_copy"] is True, "the record says who really got it"
    if restart:
        srv.state._memory = None
    more = send(to="dana@example.org", subject="One more", instruction="and send the other one too")
    assert any("continues the email to dana@example.org." in f for f in more["flags"]) and more["cc"] == OWN
    note = send(to=OWN, instruction="and send the other one too")
    assert not any("continues" in f for f in note["flags"]), "being copied started no conversation with itself"


def test_the_copy_is_part_of_what_a_yes_approves(ready):
    """A draft saved without the copy showed something else, so a bare yes after it is read back."""
    ready.folders[SENT][1] = (raw_message(sender=f"Robin Vale <{OWN}>", to="dana@example.org", message_id="<s1@example.com>"), ())
    run("append_draft", account="Studio", to="dana@example.org", subject="The deck", body="Here it is.")
    out = send(to="dana@example.org", instruction="ok send it")
    assert out["understood"][0].startswith("plain yes, nothing shown before") and out["read_back_required"]
    again = send(to="dana@example.org", instruction="ok send it")
    assert again["understood"][0].startswith("plain yes after the preview")


def test_the_copy_counts_toward_the_recipient_limit(ready):
    write_settings(COPYING + "send_limits:\n  max_recipients: 1\n")
    with pytest.raises(srv.guard.GuardError, match="2 recipients is more than 1"):
        send(to="dana@example.org", instruction="Email Dana the deck")
