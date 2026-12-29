"""Sieve's `include "name";` (RFC 6609), resolved here because Fastmail has none.
A push replaces each one with the script it names, between two comments that let a
pull put the rules back into the same files."""

import re

from fastmail_sieve.sieve.scan import CODE, classify
from fastmail_sieve.sieve.script import BLOCK_NAMES, INCLUDE_TEXT

OWNER = INCLUDE_TEXT.removesuffix(": include")
STATEMENT = r'include(?:[ \t]+:personal)?[ \t]+"(?P<name>[^"\\\n]*)"[ \t]*;'
INCLUDE = re.compile(
    rf"^(?P<indent>[ \t]*)(?P<statement>{STATEMENT})[ \t]*$",
    re.MULTILINE | re.IGNORECASE,
)
KEYWORD = re.compile(r"(?<![\w:])include\b", re.IGNORECASE)
START = re.compile(
    rf"(?P<indent>[ \t]*)#### {OWNER}: (?P<statement>{STATEMENT}) ####",
    re.IGNORECASE,
)
END = re.compile(rf'[ \t]*#### {INCLUDE_TEXT} end: "(?P<name>[^"]*)" ####')
START_LINE = re.compile(rf"^{START.pattern}$", re.MULTILINE | re.IGNORECASE)
END_LINE = re.compile(rf"^{END.pattern}$", re.MULTILINE)
FILE_COMMAND = "fastmail_sieve_file"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _check_name(name):
    """Names come back from Fastmail on a pull, so they must not lead elsewhere."""
    if not NAME.fullmatch(name) or name.casefold() in BLOCK_NAMES:
        raise ValueError(
            f"{name!r} is not a valid script name to include: use letters, digits, "
            f"`.`, `_` and `-`, and not {', '.join(BLOCK_NAMES)}"
        )


def _find(text):
    """The include statements of a script, ignoring comments and strings."""
    kinds = classify(text)
    found = [
        match
        for match in INCLUDE.finditer(text)
        if kinds[match.start("statement")] == CODE
    ]
    known = {match.start("statement") for match in found}
    for word in KEYWORD.finditer(text):
        if kinds[word.start()] == CODE and word.start() not in known:
            line = text.count("\n", 0, word.start()) + 1
            raise ValueError(
                f'line {line}: write an include as `include "name";`, on a line of '
                "its own (:personal is the only option supported)"
            )
    for match in found:
        _check_name(match["name"])
    return found


def included_names(text):
    return [match["name"] for match in _find(text)]


def without_includes(text):
    """The script with a harmless action for each include, to check it on its own."""
    _find(text)
    return INCLUDE.sub(r"\g<indent>keep;", text)


def inline(text, load):
    """The script with each include replaced by `load(name)`."""
    if INCLUDE_TEXT in text:
        raise ValueError(f"it must not contain a `{INCLUDE_TEXT}` comment")
    parts, position = [], 0
    for match in _find(text):
        body = load(match["name"])
        if body and not body.endswith("\n"):
            body += "\n"
        indent = match["indent"]
        parts += [
            text[position : match.start()],
            f"{indent}#### {OWNER}: {match['statement']} ####\n",
            body,
            f'{indent}#### {INCLUDE_TEXT} end: "{match["name"]}" ####',
        ]
        position = match.end()
    return "".join([*parts, text[position:]])


def extract(text):
    """Undo `inline`: the script, and name -> text of everything it includes."""
    files, stack = {}, [("", [])]
    for line in re.split(r"(?<=\n)", text):
        content = line.removesuffix("\n")
        if start := START.fullmatch(content):
            name = start["name"]
            _check_name(name)
            open_names = [open_name for open_name, _ in stack]
            if name.casefold() in {n.casefold() for n in (*files, *open_names)}:
                raise ValueError(f"it includes {name!r} more than once")
            stack[-1][1].append(f"{start['indent']}{start['statement']}\n")
            stack.append((name, []))
        elif end := END.fullmatch(content):
            name, lines = stack.pop()
            if not stack or name != end["name"]:
                raise ValueError(f"the comments around {end['name']!r} do not pair up")
            files[name] = "".join(lines)
        else:
            stack[-1][1].append(line)
    if len(stack) > 1:
        raise ValueError(f"the comment that ends {stack[-1][0]!r} is missing")
    return "".join(stack[0][1]), files


def mark_files(text):
    """An inlined script with a `fastmail_sieve_file` command in place of each include
    comment: the parser drops the place of a comment inside a block."""
    text = START_LINE.sub(rf'{FILE_COMMAND} "\g<name>";', text)
    return END_LINE.sub(f'{FILE_COMMAND} "";', text)


class Position:
    """Which file the commands of a marked block come from, followed in order:
    `middle`, or `middle/home` inside `include "home";`."""

    def __init__(self, block):
        self._block = block
        self._names = []

    @property
    def source(self):
        return "/".join([self._block, *self._names[-1:]])

    def move(self, command):
        name = command.arguments["name"].strip('"')
        if name:
            self._names.append(name)
        elif self._names:
            self._names.pop()
