"""One person stays one person when their name has a comma in it, typed or arriving.

Every name and address here is made up, and nothing leaves.
"""

import asyncio
import email
from email.utils import getaddresses

import pytest

from wvh_mail_mcp import attachments as att
from wvh_mail_mcp import guard
from wvh_mail_mcp import imap_client as mail
from wvh_mail_mcp import server as srv
from wvh_mail_mcp import smtp_client as smtp

from conftest import TWO_MAILBOXES, raw_message, write_settings

ALL_MAIL = "[Gmail]/All Mail"
OWN = "robin@example.com"
# As it arrives when the name has an accent: the comma is inside the encoded part.
ENCODED = "=?utf-8?Q?Vale=2C_Dan=C3=A9?= <dana@example.org>"
HIDDEN = "=?utf-8?Q?boss=40example=2Eorg=2C?= <dana@example.org>"


def run(tool: str, **args):
    return asyncio.run(srv._DISPATCH[tool]({"account": "Studio", **args}))


def send(**args):
    return run("send_message", **{"subject": "The deck", "body": "Here it is.", **args})


def with_header(name: str, line: str, **args) -> bytes:
    """A message whose header is exactly this line, as a mail server would hand it over."""
    raw = raw_message(**args).split(b"\n")
    at = next(i for i, row in enumerate(raw) if row.startswith(name.encode() + b":"))
    raw[at] = f"{name}: {line}".encode()
    return b"\n".join(raw)


@pytest.fixture
def ready(isolated, fake_imap, fake_smtp):
    write_settings(TWO_MAILBOXES)
    isolated.set_password("robin-mail", OWN, "abcdabcdabcdabcd")
    fake_imap.folders[ALL_MAIL][1] = (raw_message(sender='"Vale, Dana" <dana@example.org>'), ())
    return fake_imap


# ─── Typed ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("typed, header, addresses", [
    ('"Vale, Dana" <dana@example.org>', '"Vale, Dana" <dana@example.org>', ["dana@example.org"]),
    ("Vale, Dana <dana@example.org>", '"Vale, Dana" <dana@example.org>', ["dana@example.org"]),
    ("van Horn, Dana, PhD <dana@example.org>", '"van Horn, Dana, PhD" <dana@example.org>', ["dana@example.org"]),
    (["Vale, Dana <dana@example.org>", "nico@example.org"], '"Vale, Dana" <dana@example.org>, nico@example.org',
     ["dana@example.org", "nico@example.org"]),
    ("Vale, Dana <dana@example.org>, Reyes, Nico <nico@example.org>",
     '"Vale, Dana" <dana@example.org>, "Reyes, Nico" <nico@example.org>', ["dana@example.org", "nico@example.org"]),
    ("Vale, Dana <dana@example.org>; Reyes, Nico <nico@example.org>;",
     '"Vale, Dana" <dana@example.org>, "Reyes, Nico" <nico@example.org>', ["dana@example.org", "nico@example.org"]),
    ("Dana Vale <dana@example.org>, nico@example.org", "Dana Vale <dana@example.org>, nico@example.org",
     ["dana@example.org", "nico@example.org"]),
    ("dana@example.org,", "dana@example.org", ["dana@example.org"]),
    ("dana@example.org <dana@example.org>", '"dana@example.org" <dana@example.org>', ["dana@example.org"]),
    ('"Dana \\"Dee\\" Vale" <dana@example.org>', '"Dana \\"Dee\\" Vale" <dana@example.org>', ["dana@example.org"]),
    ("Vale, Dané <dana@example.org>", '"Vale, Dané" <dana@example.org>', ["dana@example.org"]),
])
def test_each_person_is_one_recipient(typed, header, addresses):
    msg = smtp.build_message(OWN, typed, "The deck", "Here it is.", cc=typed)
    assert msg["To"] == header == msg["Cc"]
    assert smtp.recipients(msg) == addresses * 2
    arrived = email.message_from_bytes(msg.as_bytes())
    assert [a for _n, a in getaddresses([arrived["To"]])] == addresses, "and still so for whoever gets it"
    assert mail.addresses(arrived["To"]) == addresses


@pytest.mark.parametrize("typed", [
    "Vale, dana@example.org", "dana@example.org, Vale", "Vale; Dana <dana@example.org>",
    "dana@example.org nico@example.org", "Dana <dana@example.org> nico@example.org", '"Vale, Dana <dana@example.org>',
])
def test_what_cannot_be_read_is_refused_not_guessed(ready, fake_smtp, typed):
    with pytest.raises(smtp.SendError):
        smtp.build_message(OWN, "sam@example.org", "The deck", "Here it is.", cc=typed)
    with pytest.raises(guard.GuardError):
        send(to="dana@example.org", cc=typed, instruction="Email Dana the deck")
    assert not fake_smtp.sent


def test_a_message_goes_to_the_one_person_and_the_preview_says_so(ready, fake_smtp):
    out = send(to="Vale, Dana <dana@example.org>", instruction="Email Dana Vale the deck")
    assert not out.get("blocked") and out["to"] == '"Vale, Dana" <dana@example.org>'
    assert 'to "Vale, Dana" <dana@example.org>;' in out["say_this"]
    run("confirm_send", ticket=out["confirm_with"]["ticket"], expect_account=OWN, owner_reply="yes, send it")
    (msg,) = fake_smtp.sent
    assert smtp.recipients(msg) == ["dana@example.org"]


def test_a_name_that_is_an_address_does_not_hide_who_gets_it(ready):
    """Unquoted, that name made the whole line unreadable, and the checks saw nobody at all."""
    out = send(to='"dana@example.org" <stranger@example.net>', instruction="Email Dana the deck")
    assert out["blocked"] and "stranger@example.net" in out["to"]


def test_a_message_whose_headers_disagree_with_who_it_is_for_is_never_built(monkeypatch):
    """The checks read who gets it back from the finished headers, so the two have to match."""
    monkeypatch.setattr(smtp, "recipients", lambda msg: ["dana@example.org", "stranger@example.net"])
    with pytest.raises(smtp.SendError, match="can't be written safely"):
        smtp.build_message(OWN, "dana@example.org", "The deck", "Here it is.")


def test_a_nickname_for_a_last_first_name(ready, monkeypatch):
    monkeypatch.setattr(srv.nicknames, "lookup", lambda text: "Vale, Dana" if text == "Dee" else None)
    monkeypatch.setattr(srv.contacts, "addresses_for", lambda name: {"dana@example.org"} if name == "Vale, Dana" else set())
    out = send(to="Dee", said_as="Dee", instruction="Email Dee the deck")
    assert out["to"] == '"Vale, Dana" <dana@example.org>'


# ─── Arriving ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("line, people", [
    ('"Vale, Dana" <dana@example.org>', [("Vale, Dana", "dana@example.org")]),
    (ENCODED, [("Vale, Dané", "dana@example.org")]),
    (HIDDEN, [("boss@example.org,", "dana@example.org")]),
    (f"{ENCODED}, nico@example.org", [("Vale, Dané", "dana@example.org"), ("", "nico@example.org")]),
    ("=?utf-8?Q?Dan=C3=A9_=3Cdana=40example=2Eorg=3E?=", [("Dané", "dana@example.org")]),
    ("undisclosed-recipients:;", []),
    (None, []),
])
def test_people_on_a_message_are_found_before_their_names_are_decoded(line, people):
    assert mail.header_people(line) == people
    assert mail.addresses(line) == [a for _n, a in people]


@pytest.mark.parametrize("line", [ENCODED, HIDDEN])
def test_a_reply_goes_only_to_the_sender(ready, line):
    ready.folders["INBOX"][7] = (with_header("From", line), ())
    out = run("reply_message", uid=7, body="Friday works.", instruction="tell Dana Friday works")
    assert out["to"] == "dana@example.org"


def test_an_address_inside_a_name_is_not_on_the_conversation(ready):
    ready.folders["INBOX"][7] = (with_header("From", HIDDEN), ())
    run("read_message", uid=7)
    (seen,) = srv.state.memory._items
    assert seen.people == {"dana@example.org"}


def test_saved_files_are_named_for_the_real_sender():
    assert att.sender_domain(email.message_from_bytes(with_header("From", "=?utf-8?Q?boss=40example=2Enet=2C?= <dana@example.org>"))) == "example.org"
