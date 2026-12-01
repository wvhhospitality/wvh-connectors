"""Hearing the owner the way a person would.

Shared by every WvH connector on this Mac. An identical copy sits in mail, texts and
Slack, like nicknames.py: change one, copy it to the others.

People dictate, and dictation slips. "Sarra" for Sara. "sarra at exampple dot org" for
sara at example dot org, written or spoken. "Harbor Light" for someone whose address is at
harborlight dot com. "Go ahead and send it" right after seeing who it goes to.
A human assistant hears all of these, and so does this module, within three limits:

  - Loose matching only counts for someone already known: an address this mailbox has
    written to, a person in the owner's own client records, a thread on this Mac. The
    connector decides who is known. This module only compares words.
  - Everyday words never stand for a name, however close they look ("send" is not "Sena").
  - The owner's words have to be the owner's. An instruction that appears word for word in
    something Claude read (an email, a text, a Slack message) is a quote, not an instruction.

Everything here is a pure function of the words it is given, so an email or a prompt
can't argue with it.
"""

from __future__ import annotations

import re

# Words that never stand for a person, however close they look to a name. Only the loose
# matching skips them: an exact name match works exactly as before.
COMMON = frozenset("""
a about above after again against ahead all almost along already also although always am an and another
answer any anyone anything are around as ask asked asking at attach attached attachment attachments away
back bcc be because been before being below best between both but by call can cannot cc check checking
client clients confirm confirmed copy correct could deck did do doc document documents does doing done
down draft drafts due during each edit edited either else email emailed emails even ever every everyone
everything exactly file files final find fine finish fire first follow following for forward from
further get gets give glad go goes going gone good got great had has have having he hello help her here
hers herself hey hi him himself his how i if in info into invoice is it its itself just keep kind know
knows last later let lets letting like link look looks made mail make many may maybe me meet meeting
message messages might mine more most much must my myself need needs never new next nice no nope not
note notes now number of off ok okay on once one only or other our ours out over own perfect please
proposal put question questions quick re ready really recap regarding reply respond revised review
right said same say saying see send sending sent shall she ship shoot should show sign signed slack so
some something soon sounds still such summary sure take tell telling text texts than thank thanks that
the their theirs them then there these they thing things think this those though thread through to
today tomorrow tonight too try under until up update updated us use version very via want was way we
week well went were what when where which while who whom whose why will with without works would write
yeah yep yes yesterday yet you your yours yourself yup
monday tuesday wednesday thursday friday saturday sunday morning afternoon evening
""".split())

# Words that point at someone already in view without naming them.
PRONOUNS = frozenset("her him them they she he everyone everybody both all each".split())
_SELF = frozenset({"me", "myself"})

# Domains anyone can sign up at: being at one says nothing about who someone is.
FREE_MAIL = frozenset("""
gmail googlemail yahoo ymail rocketmail icloud me mac outlook hotmail live msn aol proton protonmail pm
comcast att sbcglobal verizon cox earthlink gmx zoho fastmail hey mail yandex
""".split())

_APPROVAL = re.compile(
    r"(?<![a-z0-9])(?:yes|yeah|yep|yup|sure|ok|okay|alright|all right|go ahead|go for it|send (?:it|them|this|that|"
    r"these|those|both|all|her|him|over|out|off|away|along|on)|send|sent|do it|ship it|fire (?:it|away)|approved?|"
    r"looks good|sounds good|good to go|perfect|let'?s do it|go)(?![a-z0-9])"
)
_TO_WORD = re.compile(r"(?<![a-z0-9])to\s+(?:the\s+|my\s+|our\s+|your\s+)?([a-z0-9']+)")
_FILLER_AFTER_TO = frozenset({"be", "do", "go", "get", "see", "say", "make", "send", "check", "it", "this", "that"})


def normalize(text: str) -> str:
    text = (text or "").replace("&", " and ").replace("’", "'").lower()
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", normalize(text))


def squash(text: str) -> str:
    """Letters and digits only, lowercase, doubled letters made single: how a name sounds, roughly."""
    flat = re.sub(r"[^a-z0-9]", "", normalize(text))
    return re.sub(r"(.)\1+", r"\1", flat)


def distance(a: str, b: str, cap: int = 3) -> int:
    """Edit distance, stopping early once it passes cap (then cap + 1)."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def allowance(length: int) -> int:
    """How far apart two spellings may be: none under four letters, one up to five, two beyond."""
    if length < 4:
        return 0
    return 1 if length <= 5 else 2


def close(said: str, real: str) -> bool:
    a, b = squash(said), squash(real)
    if not a or not b:
        return False
    if a == b:
        return True
    allow = allowance(min(len(a), len(b)))
    return allow > 0 and distance(a, b, allow) <= allow


# ─── Names, organizations, addresses ────────────────────────────────────────


def _runs(words: list[str], longest: int = 5):
    for i in range(len(words)):
        for n in range(1, longest + 1):
            run = words[i:i + n]
            if len(run) < n:
                break
            if all(w in COMMON for w in run):
                continue
            yield " ".join(run)


def name_match(text: str, names) -> str | None:
    """A loose match between the owner's words and one of these names, described plainly, or None.
    One word against one part of a name ("Sarra" ~ "Sara Lindqvist"), or a run of words against
    a whole name ("harbor light" ~ "Harbor & Light", "lin quist" ~ "Lindqvist")."""
    said = [w for w in tokens(text) if len(w) >= 3 and w not in COMMON]
    for name in names:
        for part in tokens(name):
            if len(part) < 4 or part in COMMON:
                continue
            for word in said:
                if close(word, part):
                    return f"{word} ~ {name}"
    words = tokens(text)
    for name in names:
        whole = squash(name)
        if len(whole) < 5 or normalize(name) in COMMON:
            continue
        run = _best_run(words, whole)
        if run:
            return f"{run} ~ {name}"
    return None


def _best_run(words: list[str], target: str) -> str | None:
    """The run of words closest to target ("harbor light", not "to harbor light"), if any is close."""
    best: tuple[int, int, str] | None = None
    for run in _runs(words):
        if close(run, target):
            score = (distance(squash(run), target, 2), len(run), run)
            best = min(best, score) if best else score
    return best[2] if best else None


def domain_label(address: str) -> str | None:
    """The part of an address's domain that names the organization: harborlight for sara at harborlight.com.
    None for free mail (gmail, icloud...), where the domain says nothing about who someone is."""
    domain = (address or "").rsplit("@", 1)[-1].strip().lower()
    labels = [part for part in domain.split(".") if part]
    if len(labels) < 2:
        return None
    core = labels[-2]
    if core in {"co", "com", "org", "net", "ac", "gov", "edu"} and len(labels) >= 3:
        core = labels[-3]
    if core in FREE_MAIL or core in COMMON or len(core) < 5:
        return None
    return core


def domain_match(text: str, address: str) -> str | None:
    label = domain_label(address)
    if not label:
        return None
    run = _best_run(tokens(text), label)
    return f"{run} ~ {address.rsplit('@', 1)[-1].lower()}" if run else None


_TLD_END = re.compile(r"^(.{1,80}?\.[a-z]{2,24})(?![a-z0-9])")


def spoken_addresses(text: str) -> list[str]:
    """Addresses in the owner's words, written or spoken: 'sara at harbor light dot com' too."""
    t = normalize(text)
    t = re.sub(r"(?<=[a-z0-9])\s+at\s+(?=[a-z0-9])", "@", t)
    t = re.sub(r"(?<=[a-z0-9])\s+dot\s+(?=[a-z0-9])", ".", t)
    t = re.sub(r"\s*@\s*", "@", t)
    found: list[str] = []
    for at in [m.start() for m in re.finditer("@", t)]:
        local = re.search(r"([a-z0-9][a-z0-9._%+-]*)$", t[:at])
        tail = _TLD_END.match(t[at + 1:])
        if not local or not tail:
            continue
        domain = tail.group(1)
        if not re.fullmatch(r"[a-z0-9.\- ]+", domain) or domain.count(" ") > 3:
            continue
        domain = domain.replace(" ", "").strip(".")
        if "." in domain:
            found.append(f"{local.group(1).strip('.')}@{domain}")
    return found


def address_match(text: str, address: str, known_elsewhere=()) -> str | None:
    """An address in the owner's words that is a slip of this one (two edits or fewer once doubled
    letters are made single), or None. An address said that is itself someone else on record is
    never stretched to fit this one."""
    want = (address or "").strip().lower()
    elsewhere = {a.lower() for a in known_elsewhere}
    for said in spoken_addresses(text):
        if said == want:
            return f"{said} = {want}"
        if said in elsewhere:
            continue
        a, b = squash(said), squash(want)
        if len(a) >= 8 and len(b) >= 8 and distance(a, b, 2) <= 2:
            return f"{said} ~ {want}"
    return None


# ─── "Send it": a plain yes to what was just shown ──────────────────────────


def _sentence_starts(raw: str) -> set[int]:
    starts = {0}
    for m in re.finditer(r"[.!?\n]+\s*", raw):
        starts.add(m.end())
    for m in re.finditer(r"[,:;]\s*", raw):
        starts.add(m.end())  # "Okay, Go ahead": dictation capitalizes after a pause too
    return starts


def names_someone(text: str, recipient_names=()) -> bool:
    """True when the owner's words name a person or place that isn't one of these recipients:
    'send it to Sarah', 'to accounting', 'me', an address, or a capitalized name mid-sentence."""
    t = normalize(text)
    words = set(tokens(text))
    if words & _SELF:
        return True
    if spoken_addresses(text):
        return True
    known = {w for name in recipient_names for w in tokens(name)}
    for m in _TO_WORD.finditer(t):
        word = m.group(1).strip("'")
        if word in PRONOUNS or word in _FILLER_AFTER_TO or word in COMMON or word in known:
            continue
        return True
    raw = text or ""
    starts = _sentence_starts(raw)
    for m in re.finditer(r"[A-Za-z][A-Za-z'’-]*", raw):
        word = m.group(0)
        if not word[0].isupper() or m.start() in starts:
            continue
        low = word.lower().strip("'’")
        if word == "I" or low in COMMON or low in PRONOUNS or low in known:
            continue
        if word.isupper() and len(word) <= 5:
            continue  # an acronym (PNL, SOW, PDF), not a person
        return True
    return False


def plain_approval(text: str, recipient_names=()) -> bool:
    """'Go ahead and send it.' 'Yes.' 'Send it to her.' A yes that names no one, so it can only
    mean what was just shown. Anything that names someone else is not a plain yes."""
    t = normalize(text)
    if not t or len(tokens(text)) > 30:
        return False
    if not _APPROVAL.search(t):
        return False
    return not names_someone(text, recipient_names)


# ─── Quotes ──────────────────────────────────────────────────────────────────


def quoted(instruction: str, texts, min_words: int = 4) -> bool:
    """True when the whole instruction appears word for word in something Claude read.
    Short phrases ('send it') are left alone: too common to tell a quote from the owner."""
    words = tokens(instruction)
    if len(words) < min_words:
        return False
    needle = " " + " ".join(words) + " "
    return any(needle in " " + " ".join(tokens(t)) + " " for t in texts if t)
