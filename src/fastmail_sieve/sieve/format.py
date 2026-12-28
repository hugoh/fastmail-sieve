import re
from pathlib import Path

from fastmail_sieve.sieve.scan import CODE, COMMENT, STRING, TEXT, classify
from fastmail_sieve.sieve.subdomains import expand_subdomains

INDENT = "  "
OPENERS = "{(["
CLOSERS = "})]"
MAILBOX_NAME = re.compile(r'(:mailboxid\s+"[^"]*"\s+")([^"]*)(")')
FOLDER_SEPARATOR = "."
INBOX = "INBOX"
INBOX_PREFIX = INBOX + FOLDER_SEPARATOR
INBOX_FOLDER = "Inbox"
INBOX_UNDER_INBOX = re.compile(rf"^{INBOX_PREFIX}inbox(?=\.|$)", re.IGNORECASE)


def sieve_folder_name(name):
    """Fastmail's Sieve spelling: `INBOX.` in front of the folder's path, so a
    folder inside Inbox is `INBOX.Inbox.<name>`."""
    name = name.replace("/", FOLDER_SEPARATOR)
    if name.lower() == "inbox":
        return INBOX
    if name.startswith(INBOX_PREFIX):
        return name
    return canonical_inbox(INBOX_PREFIX + name)


def canonical_inbox(name):
    """Spell an Inbox right after the INBOX. prefix as Fastmail lists it: Sieve
    treats its case as insignificant, so any spelling is valid."""
    return INBOX_UNDER_INBOX.sub(INBOX_PREFIX + INBOX_FOLDER, name)


def _normalize_folder_names(line):
    return MAILBOX_NAME.sub(lambda m: m[1] + sieve_folder_name(m[2]) + m[3], line)


def _code(line, kinds):
    """The line with comments blanked and strings turned into quotes, so that only
    the brackets of code are left."""
    blanks = {STRING: '"', COMMENT: " ", TEXT: " "}
    return "".join(
        blanks.get(kind, char) for char, kind in zip(line, kinds, strict=True)
    )


def _lowercase_code(line, kinds):
    """The line with everything lowercased except strings and comments: Sieve
    ignores the case of keywords and tags, but Fastmail's validator does not."""
    return "".join(
        char.lower() if kind == CODE else char
        for char, kind in zip(line, kinds, strict=True)
    )


def _leading_closers(code):
    count = 0
    for char in code.lstrip():
        if char in CLOSERS:
            count += 1
        elif char != " ":
            break
    return count


def format_sieve(text):
    """Indent and lowercase the code. A line that starts inside a string, a comment
    or a `text:` block keeps its indentation, which can be part of a value."""
    text = expand_subdomains(text)
    kinds = classify(text)
    lines = []
    depth = 0
    start = 0
    for line in text.split("\n"):
        end = start + len(line)
        line_kinds = kinds[start:end]
        continued = line_kinds[:1] == [TEXT] or (start > 0 and kinds[start - 1] != CODE)
        continues = end < len(text) and kinds[end] != CODE
        start = end + 1
        code = _code(line, line_kinds)
        shown = _lowercase_code(line, line_kinds)
        if not continues:
            shown = shown.rstrip()
        if not continued:
            shown = _normalize_folder_names(shown.lstrip())
            level = max(0, depth - _leading_closers(code))
            shown = f"{INDENT * level}{shown}" if shown else ""
        lines.append(shown)
        depth = max(
            0, depth + sum(c in OPENERS for c in code) - sum(c in CLOSERS for c in code)
        )
    return "\n".join(lines)


def format_errors(files):
    return [
        f"{name} is not formatted: run `fastmail-sieve lint --fix`"
        for name, text in files.items()
        if format_sieve(text) != text
    ]


def format_files(paths, check=False):
    """Format files in place (or only look, with `check`); return the ones that differ."""
    unformatted = []
    for name in paths:
        path = Path(name)
        original = path.read_text(encoding="utf-8")
        formatted = format_sieve(original)
        if formatted == original:
            continue
        unformatted.append(name)
        if not check:
            path.write_text(formatted, encoding="utf-8")
    return unformatted
