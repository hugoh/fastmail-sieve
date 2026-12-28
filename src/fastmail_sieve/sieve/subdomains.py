import re

DIRECTIVE = "# fastmail-sieve: with-subdomains"
SUBDOMAIN_PREFIX = "*."
WILDCARD_CHARS = "*?\\"
TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|#.*')
DOMAIN_MATCHES_LIST = re.compile(r"^address\b(?=.*\s:domain\b)(?=.*\s:matches\b).*\[$")


def _is_plain(value):
    return not any(char in value for char in WILDCARD_CHARS)


def _code_before_comment(line):
    stripped = line.strip()
    for match in TOKEN.finditer(stripped):
        if match[0].startswith("#"):
            return stripped[: match.start()].strip()
    return stripped


def _scan(line):
    tokens = list(TOKEN.finditer(line))
    entries = [m[1] for m in tokens if m[1] is not None]
    comment = next((m[0] for m in tokens if m[1] is None), "")
    return entries, comment


def _find_blocks(lines):
    """(directive index, opening index, closing index) per valid directive, and
    the errors for the invalid ones as (line number, message)."""
    blocks = []
    errors = []
    for index, line in enumerate(lines):
        if line.strip() != DIRECTIVE:
            continue
        number = index + 1
        opening = next(
            (
                i
                for i in range(index + 1, len(lines))
                if lines[i].strip() and not lines[i].strip().startswith("#")
            ),
            None,
        )
        if opening is None or not DOMAIN_MATCHES_LIST.match(
            _code_before_comment(lines[opening])
        ):
            errors.append(
                (
                    number,
                    "`with-subdomains` must be followed by an "
                    '`address :domain :matches "..." [` list',
                )
            )
            continue
        closing = next(
            (
                i
                for i in range(opening + 1, len(lines))
                if lines[i].strip().startswith("]")
            ),
            None,
        )
        if closing is None:
            errors.append((number, "`with-subdomains` list is never closed"))
            continue
        if any(
            TOKEN.sub("", line).strip(" \t,") for line in lines[opening + 1 : closing]
        ):
            errors.append(
                (
                    number,
                    "a `with-subdomains` list can only hold quoted domains and `#` "
                    "comments, with the closing `]` on a line of its own",
                )
            )
            continue
        blocks.append((index, opening, closing))
    return blocks, errors


def _orphans(lines, opening, closing):
    body = lines[opening + 1 : closing]
    values = {value for line in body for value in _scan(line)[0]}
    orphans = []
    for offset, line in enumerate(body):
        for value in _scan(line)[0]:
            plain = value[len(SUBDOMAIN_PREFIX) :]
            if (
                value.startswith(SUBDOMAIN_PREFIX)
                and _is_plain(plain)
                and "." in plain
                and plain not in values
            ):
                orphans.append((opening + 2 + offset, value))
    return orphans


def _expand_body(body):
    present = {value for line in body for value in _scan(line)[0]}
    parts = []
    for line in body:
        entries, comment = _scan(line)
        if not entries:
            parts.append(([], comment, line))
            continue
        expanded = []
        for value in entries:
            expanded.append(value)
            twin = SUBDOMAIN_PREFIX + value
            if _is_plain(value) and twin not in present:
                present.add(twin)
                expanded.append(twin)
        if len(entries) == 1 and len(expanded) == 2:
            parts.append(([expanded[0]], comment, line))
            parts.append(([expanded[1]], "", line))
        else:
            parts.append((expanded, comment, line))
    last = max((i for i, (values, _, _) in enumerate(parts) if values), default=None)
    rendered = []
    for i, (values, comment, original) in enumerate(parts):
        if not values:
            rendered.append(original)
            continue
        text = ", ".join(f'"{value}"' for value in values)
        text += "" if i == last else ","
        rendered.append(f"{text} {comment}" if comment else text)
    return rendered


def expand_subdomains(text):
    """Add `*.domain` after each plain domain of every valid `with-subdomains`
    list; invalid ones are left alone (see `subdomain_errors`)."""
    lines = text.split("\n")
    blocks, _ = _find_blocks(lines)
    for _, opening, closing in reversed(blocks):
        if _orphans(lines, opening, closing):
            continue
        lines[opening + 1 : closing] = _expand_body(lines[opening + 1 : closing])
    return "\n".join(lines)


def subdomain_errors(name, text):
    lines = text.split("\n")
    blocks, found = _find_blocks(lines)
    for _, opening, closing in blocks:
        found.extend(
            (number, f"`{value}` has no `{value[len(SUBDOMAIN_PREFIX) :]}` entry")
            for number, value in _orphans(lines, opening, closing)
        )
    return [f"{name}:{number}: {message}" for number, message in sorted(found)]
