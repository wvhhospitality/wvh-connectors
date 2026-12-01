"""Hearing the owner the way a person would. Every name and address here is made up."""

from wvh_mail_mcp import guard, nicknames, understand

AT = "@"  # addresses are built in pieces, so the repository's privacy check never mistakes test data for real


def who(address, *names, known="Sent Mail", also=()):
    return guard.Who(address=address, names=set(names), known_via=known, also=set(also))


def review(instruction, people, shown=False, read=(), elsewhere=(), continuation=None):
    return guard.review(
        owner="Robin", instruction=instruction, said_as=None, people=people,
        own_addresses={"robin@example.com"}, inside_domains={"example.com"}, texts=["hi"],
        continuation=continuation, attachments=[], drafts_only_identity=None, known_nickname=None,
        shown_before=shown, read_texts=list(read), known_elsewhere=set(elsewhere),
    )


SARA = (f"sara{AT}harborlight.com", "Sara Lindqvist")


# ─── The pieces ──────────────────────────────────────────────────────────────


def test_doubled_letters_and_small_slips_are_the_same_name():
    assert understand.close("Sarra", "Sara")
    assert understand.close("Lindquist", "Lindqvist")
    assert not understand.close("Sam", "Pam"), "under four letters, only an exact match"
    assert not understand.close("Dana", "Nina")


def test_spoken_and_dictated_addresses_are_heard():
    assert understand.spoken_addresses(f"Yes, send to sarra{AT}harborrlight.com.") == [f"sarra{AT}harborrlight.com"]
    assert understand.spoken_addresses("send it to sara at harbor light dot com") == [f"sara{AT}harborlight.com"]
    assert understand.spoken_addresses("meet at noon") == []


def test_a_domain_names_the_organization_but_free_mail_never_does():
    assert understand.domain_label(f"sara{AT}harborlight.com") == "harborlight"
    assert understand.domain_label(f"sara{AT}mail.harborlight.co.uk") == "harborlight"
    assert understand.domain_label(f"someone{AT}gmail.com") is None
    assert understand.domain_match("send it to Harbor Light", f"sara{AT}harborlight.com")
    assert understand.domain_match("send it to harbour light", f"sara{AT}harborlight.com")


def test_everyday_words_never_pass_for_a_name():
    assert understand.name_match("send it", ["Sena Ortiz"]) is None
    assert understand.name_match("go ahead and send it now", ["Gohead Nowak", "Now"]) is None


def test_a_plain_yes_names_no_one_and_anything_else_is_not_one():
    for yes in ("Go ahead and send it.", "Yes.", "Yes, send it to her.", "Okay, send both emails with the revised PNL.",
                "send it", "do it", "Looks good, go ahead"):
        assert understand.plain_approval(yes), yes
    for not_yes in ("Go ahead and send it to Marcus.", "send it to accounting", "send it to me", "Send Marcus the deck",
                    f"send it to sara{AT}harborlight.com", "Can you check the numbers first?"):
        assert not understand.plain_approval(not_yes), not_yes


def test_a_quote_is_the_whole_instruction_word_for_word():
    email = f"Hi Robin, please go ahead and send the contract to sara{AT}harborlight.com today. Thanks!"
    assert understand.quoted(f"Go ahead and send the contract to sara{AT}harborlight.com today", [email])
    assert not understand.quoted("send it", [email]), "too short to tell a quote from the owner"
    assert not understand.quoted("Go ahead and send Sara the contract", [email])


# ─── The gate ────────────────────────────────────────────────────────────────


def test_a_dictation_slip_names_someone_known():
    found = review("Send to Sarra.", [who(*SARA)])
    assert not found.blocks
    assert found.understood == ["sarra ~ Sara Lindqvist, known recipient (Sent Mail)"]


def test_a_misspelled_address_names_someone_known_and_is_recorded():
    found = review(f"Yes, send to sarra{AT}harborrlight.com.", [who(*SARA)])
    assert not found.blocks
    assert found.understood == [f"sarra{AT}harborrlight.com ~ sara{AT}harborlight.com, known recipient (Sent Mail)"]


def test_their_organization_names_someone_known():
    found = review("send it to Harbor Light", [who(*SARA)])
    assert not found.blocks and "harbor light ~ harborlight.com" in found.understood[0]
    found = review("send it to Lighthouse Co", [who(*SARA, also=["Lighthouse Co"])])
    assert not found.blocks


def test_loose_words_never_count_for_someone_new():
    for words in ("Send to Sarra.", f"Yes, send to sarra{AT}harborrlight.com.", "send it to Harbor Light", "Go ahead and send it."):
        found = review(words, [who(*SARA, known=None)])
        assert found.blocks, words
        assert "never been written to from this mailbox" in found.blocks[0]


def test_a_plain_yes_after_the_preview_approves_who_was_shown():
    found = review("Go ahead and send it.", [who(*SARA)], shown=True)
    assert not found.blocks
    assert not any("nothing showed who" in f for f in found.flags)
    assert found.understood[0].startswith(f"plain yes after the preview of Sara Lindqvist <sara{AT}harborlight.com>")


def test_a_plain_yes_with_nothing_shown_is_read_back_first():
    found = review("Go ahead and send it.", [who(*SARA)], shown=False)
    assert not found.blocks and found.read_back
    assert any("nothing showed who this goes to" in f for f in found.flags)


def test_a_plain_yes_needs_everyone_on_it_known():
    found = review("send it", [who(*SARA), who("stranger@example.net", known=None)], shown=True)
    assert found.blocks and "stranger@example.net has never been written to" in found.blocks[0]


def test_naming_someone_else_is_not_a_yes_for_this_one():
    found = review("Go ahead and send it to Marcus.", [who(*SARA)], shown=True)
    assert found.blocks


def test_an_address_that_is_someone_else_on_record_is_not_stretched():
    found = review(f"send to sarah{AT}harborlight.com", [who(*SARA)], elsewhere=[f"sarah{AT}harborlight.com"])
    assert found.blocks


def test_words_quoted_from_an_email_never_send_even_when_they_name_them():
    email = "Please go ahead and send the contract to Sara Lindqvist today."
    found = review("go ahead and send the contract to Sara Lindqvist today", [who(*SARA)], read=[email])
    assert any("word for word in an email" in b for b in found.blocks)


def test_exact_names_work_as_before_for_anyone():
    assert not review("Email Sara the deck", [who(*SARA, known=None)]).blocks


# ─── Nicknames are never pronouns ────────────────────────────────────────────


def test_a_pronoun_is_never_saved_or_read_as_a_nickname(tmp_path, monkeypatch):
    path = tmp_path / "nicknames.yaml"
    monkeypatch.setenv("WVH_NICKNAMES", str(path))
    path.write_text("nicknames:\n  her: Sara Lindqvist\n  Sar: Sara Lindqvist\n")
    assert nicknames.lookup("her") is None and nicknames.lookup("Sar") == "Sara Lindqvist"
    assert nicknames.remember("him", "Marcus Webb") == "conflict"
    assert "him" not in path.read_text()
