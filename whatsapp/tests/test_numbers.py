"""Finding the number behind a private id, so replies type into the chat. All numbers made up (555)."""

from __future__ import annotations

import sqlite3

import pytest

from wvh_whatsapp_mcp import numbers, opener, setup_cli, tools
from wvh_whatsapp_mcp.chats import PERSON, PRIVATE_ID
from wvh_whatsapp_mcp.config import load_config

PAT = f"99999999999999{PRIVATE_ID}"


@pytest.fixture
def ran(monkeypatch):
    calls = []
    monkeypatch.setattr(opener, "_run", lambda args, stdin=None: calls.append((args, stdin)))
    return calls


def _whatsapp_contacts(folder, rows):
    conn = sqlite3.connect(folder / "ContactsV2.sqlite")
    conn.execute("CREATE TABLE ZWAADDRESSBOOKCONTACT (Z_PK INTEGER PRIMARY KEY, ZFULLNAME TEXT, ZLID TEXT, ZWHATSAPPID TEXT)")
    conn.executemany("INSERT INTO ZWAADDRESSBOOKCONTACT (ZFULLNAME, ZLID, ZWHATSAPPID) VALUES (?,?,?)", rows)
    conn.commit()
    conn.close()


def _address_book(tmp_path, monkeypatch, people):
    base = tmp_path / "AddressBook"
    (base / "Sources" / "A").mkdir(parents=True)
    conn = sqlite3.connect(base / "Sources" / "A" / "AddressBook-v22.abcddb")
    conn.executescript(
        "CREATE TABLE ZABCDRECORD (Z_PK INTEGER PRIMARY KEY, ZFIRSTNAME TEXT, ZMIDDLENAME TEXT, ZLASTNAME TEXT,"
        " ZNICKNAME TEXT, ZORGANIZATION TEXT);"
        "CREATE TABLE ZABCDPHONENUMBER (Z_PK INTEGER PRIMARY KEY, ZOWNER INTEGER, ZFULLNUMBER TEXT);"
    )
    for i, (first, last, number) in enumerate(people, 1):
        conn.execute("INSERT INTO ZABCDRECORD (Z_PK, ZFIRSTNAME, ZLASTNAME) VALUES (?,?,?)", (i, first, last))
        conn.execute("INSERT INTO ZABCDPHONENUMBER (ZOWNER, ZFULLNUMBER) VALUES (?,?)", (i, number))
    conn.commit()
    conn.close()
    monkeypatch.setenv("WVH_ADDRESS_BOOK", str(base))


@pytest.mark.parametrize("raw, want", [
    ("+1 (555) 555-0101", "15555550101"), ("(555) 555-0101", "15555550101"), ("1-555-555-0101", "15555550101"),
    ("+44 7700 900123", "447700900123"), ("0044 7700 900123", "447700900123"), ("07700 900123", None), ("", None),
])
def test_clean_phone(raw, want):
    assert numbers.clean_phone(raw) == want


def test_number_from_whatsapps_contacts(world):
    _whatsapp_contacts(world.parent, [("Pat", PAT, f"15555550177{PERSON}")])
    assert numbers.find_number(PAT, "Private Pat") == ("15555550177", "from WhatsApp's contacts")


def test_whatsapp_contacts_never_guess_between_two(world):
    _whatsapp_contacts(world.parent, [("Pat", PAT, f"15555550177{PERSON}"), ("Pat", PAT, f"15555550178{PERSON}")])
    assert numbers.number_from_whatsapp(PAT) is None


def test_number_from_mac_contacts_by_name(world, tmp_path, monkeypatch):
    _address_book(tmp_path, monkeypatch, [("Private", "Pat", "(555) 555-0188")])
    assert numbers.find_number(PAT, "Private 🌹 Pat") == ("15555550188", "from Contacts")


def test_mac_contacts_two_numbers_is_no_number(world, tmp_path, monkeypatch):
    _address_book(tmp_path, monkeypatch, [("Private", "Pat", "5555550188"), ("Private", "Pat", "5555550189")])
    assert numbers.find_number(PAT, "Private Pat")[0] is None


def test_groups_have_no_number(world):
    assert numbers.find_number(f"1{PERSON.replace('s.whatsapp.net', 'g.us')}", "Crew")[0] is None


def test_allow_saves_number_and_reply_types_in(world, ran, capsys):
    _whatsapp_contacts(world.parent, [("Pat", PAT, f"15555550177{PERSON}")])
    assert setup_cli.main(["allow", "Private Pat"]) == 0
    assert "type into the chat" in capsys.readouterr().out
    assert load_config().phone_for(PAT) == "15555550177"
    out = tools.call("open_reply", {"chat": "Private Pat", "text": "Hi", "instruction": "say hi to Pat"})
    assert out["how"] == "typed_in_chat" and ran == [(["open", "whatsapp://send?phone=15555550177&text=Hi"], None)]


def test_allow_without_number_says_clipboard(world, capsys):
    assert setup_cli.main(["allow", "Private Pat"]) == 0
    out = capsys.readouterr().out
    assert "clipboard" in out and "--phone" in out
    setup_cli.main(["list"])
    assert "Private Pat  (replies: clipboard)" in capsys.readouterr().out


def test_allow_again_fills_in_the_number(world, capsys):
    setup_cli.main(["allow", "Private Pat"])
    assert load_config().phone_for(PAT) is None
    assert setup_cli.main(["allow", "Private Pat", "--phone", "+1 555 555 0166"]) == 0
    assert load_config().phone_for(PAT) == "15555550166"
    assert len(load_config().chats) == 1


def test_phone_refused_for_group_and_bad_number(world):
    assert setup_cli.main(["allow", "Retreat Crew", "--phone", "+15555550101"]) == 1
    assert setup_cli.main(["allow", "Private Pat", "--phone", "12345"]) == 1
    assert load_config().chats == ()


def test_person_with_whatsapp_number_saves_no_copy(world):
    setup_cli.main(["allow", "Dana"])
    assert load_config().chats[0].phone is None


def test_key_file_still_refused_with_contacts_allowed(world):
    from wvh_whatsapp_mcp.db import Refused, open_readonly
    with pytest.raises(Refused):
        open_readonly(world.parent / "Axolotl.sqlite")
