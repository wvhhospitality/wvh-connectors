"""Rewriting a settings file without losing the notes someone typed into it.

PyYAML reads the settings and writes them back, but drops every `# note` on the way. So the new
text is written first, then each note from the old text goes back beside the setting it was beside:
above it, or at the end of its line. Pure functions: nothing here touches a file.

A note stays with its setting even when the setting moves. If the setting is gone, a note above it
moves down to the next one that is still there, and a note at the end of its line goes with it.

The same file is in Mail, Texts and WhatsApp: change one, copy it to the others.
"""

from __future__ import annotations

import yaml

Spot = tuple  # the way to a setting: ("accounts", "robin@example.com", "label")

# What tells one mailbox, chat or person in a list from another, surest first: two chats can share a name.
KNOWN_BY = ("email", "jid", "chat", "name")


def _name(node: yaml.Node, index: int, taken: set) -> str | int:
    """What an item in a list is known by, so it is still itself after another is added or removed."""
    text: str | int = index
    if isinstance(node, yaml.ScalarNode):
        text = node.value
    elif isinstance(node, yaml.MappingNode):
        fields = {k.value: v.value for k, v in node.value if isinstance(k, yaml.ScalarNode) and isinstance(v, yaml.ScalarNode)}
        text = next((fields[key] for key in KNOWN_BY if fields.get(key)), index)
    if isinstance(text, str):
        text = text.strip().lower()
    return index if text in taken else text


def _spots(text: str) -> list[tuple[Spot, int, yaml.Node, bool]]:
    """Every setting in the text, top to bottom: the way to it, the line it starts on, its value, and
    whether it has a name of its own (an item in a list doesn't)."""
    out: list[tuple[Spot, int, yaml.Node, bool]] = []

    def walk(node: yaml.Node | None, way: Spot) -> None:
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                here = way + (str(key.value),)
                out.append((here, key.start_mark.line, value, True))
                walk(value, here)
        elif isinstance(node, yaml.SequenceNode):
            taken: set = set()
            for index, item in enumerate(node.value):
                name = _name(item, index, taken)
                taken.add(name)
                out.append((way + (name,), item.start_mark.line, item, False))
                walk(item, way + (name,))

    walk(yaml.compose(text, Loader=yaml.SafeLoader), ())
    return out


def _notes(text: str) -> tuple[list[tuple[int, str]], dict[int, str]]:
    """(line, text) for each line that is only a note or blank, and {line: note} for notes after a setting."""
    lines = text.splitlines()
    ends = [0] * len(lines)     # how far along each line the settings themselves reach
    within: set[int] = set()    # lines in the middle of a value, blank ones included
    for token in yaml.scan(text, Loader=yaml.SafeLoader):
        start, end = token.start_mark, token.end_mark
        if end.index == start.index:
            continue            # markers PyYAML adds; they stand for no text
        for row in range(start.line, min(end.line, len(lines) - 1) + 1):
            ends[row] = max(ends[row], end.column if row == end.line else len(lines[row]))
        within.update(range(start.line + 1, end.line))
    alone: list[tuple[int, str]] = []
    beside: dict[int, str] = {}
    for row, line in enumerate(lines):
        rest = line[ends[row]:].strip()
        if row in within:
            continue
        if not ends[row] and (not rest or rest.startswith("#")):
            alone.append((row, rest))
        elif rest.startswith("#"):
            beside[row] = rest
    return alone, beside


def with_notes(old: str, new: str) -> str:
    """The new settings text with the old text's notes put back. The settings themselves never change."""
    alone, beside = _notes(old)
    if not any(note for _row, note in alone) and not beside:
        return new
    before, after = _spots(old), _spots(new)
    named = {spot for spot, _row, _value, key in before if key}
    line_of: dict[Spot, int] = {}
    value_of: dict[Spot, yaml.Node] = {}
    for spot, row, value, _key in after:
        line_of.setdefault(spot, row)
        value_of.setdefault(spot, value)
    lines = new.splitlines()
    above: dict[int, list[str]] = {}
    for row, note in alone:
        # The first setting below the note that is still there; none means the end of the file.
        target = next((line_of[spot] for spot, at, _v, _k in before if at > row and spot in line_of), len(lines))
        above.setdefault(target, []).append(note)
    for row, note in beside.items():
        # On '- email: x' or 'domains: [a, b]' the note is about the named setting, not an item of a list.
        here = [s for s, at, _v, _k in before if at == row and s in line_of]
        spot = next((s for s in here if s in named), here[0] if here else None)
        if spot is None:
            continue
        value = value_of[spot]
        at = line_of[spot]
        if isinstance(value, yaml.ScalarNode) and value.end_mark.line != value.start_mark.line:
            above.setdefault(at, []).append(note)   # a value over several lines has no end of line to use
        else:
            lines[at] += f"  {note}"
    out: list[str] = []
    for row, line in enumerate(lines + [None]):
        indent = line[: len(line) - len(line.lstrip())] if line else ""
        out += [f"{indent}{note}" if note else "" for note in above.get(row, [])]
        if line is not None:
            out.append(line)
    text = "\n".join(out).strip("\n") + "\n"
    if yaml.safe_load(text) == yaml.safe_load(new):
        return text
    # Never let a note change a setting: keep the notes together at the top instead.
    kept = [note for _row, note in alone if note] + list(beside.values())
    return "\n".join(kept) + "\n" + new
