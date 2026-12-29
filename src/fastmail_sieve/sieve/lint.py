from sievelib import commands
from sievelib.parser import Parser

from fastmail_sieve.sieve.includes import without_includes
from fastmail_sieve.sieve.script import BLOCK_COUNT as MANAGED_BLOCKS
from fastmail_sieve.sieve.script import ENDS, MARKER_PAIRS, STARTS, contains_marker

_STRING = ["string"]


class FileintoCommand(commands.FileintoCommand):
    args_definition = [
        {
            "name": "specialuse",
            "type": ["tag"],
            "values": [":specialuse"],
            "extra_arg": {"type": _STRING},
            "required": False,
            "extension": "special-use",
        },
        {
            "name": "mailboxid",
            "type": ["tag"],
            "values": [":mailboxid"],
            "extra_arg": {"type": _STRING},
            "required": False,
            "extension": "mailboxid",
        },
        *commands.FileintoCommand.args_definition,
    ]


class Implicit_keep_targetCommand(commands.ActionCommand):
    extension = "vnd.cyrus.implicit_keep_target"
    args_definition = [
        {
            "name": "mailboxid",
            "type": ["tag"],
            "values": [":mailboxid"],
            "extra_arg": {"type": _STRING},
            "required": False,
        },
        {"name": "mailbox", "type": _STRING, "required": True},
    ]


class ProcesscalendarCommand(commands.ActionCommand):
    extension = "processcalendar"
    args_definition = [  # ty: ignore[invalid-assignment]
        {
            "name": "allowpublic",
            "type": ["tag"],
            "values": [":allowpublic"],
            "required": False,
        },
        {
            "name": "deletecancelled",
            "type": ["tag"],
            "values": [":deletecancelled"],
            "required": False,
        },
        *(
            {
                "name": name,
                "type": ["tag"],
                "values": [f":{name}"],
                "extra_arg": {"type": _STRING},
                "required": False,
            }
            for name in ("calendarid", "outcome", "reason")
        ),
    ]


class JmapqueryCommand(commands.TestCommand):
    extension = "vnd.cyrus.jmapquery"
    args_definition = [{"name": "query", "type": _STRING, "required": True}]


class MailboxidexistsCommand(commands.TestCommand):
    extension = "mailboxid"
    args_definition = [
        {"name": "mailbox-ids", "type": _STRING + ["stringlist"], "required": True}
    ]


class AddheaderCommand(commands.ActionCommand):
    extension = "editheader"
    args_definition = [
        {"name": "last", "type": ["tag"], "values": [":last"], "required": False},
        {"name": "field-name", "type": _STRING, "required": True},
        {"name": "value", "type": _STRING, "required": True},
    ]


class StringCommand(commands.TestCommand):
    extension = "variables"
    args_definition = [
        commands.comparator,
        commands.match_type,
        {"name": "source", "type": _STRING + ["stringlist"], "required": True},
        {"name": "key-list", "type": _STRING + ["stringlist"], "required": True},
    ]


def _option(name, type):
    return {
        "name": name,
        "type": ["tag"],
        "values": [f":{name}"],
        "extra_arg": {"type": type},
        "required": False,
    }


class MailboxexistsCommand(commands.TestCommand):
    extension = "mailbox"
    args_definition = [
        {"name": "mailbox-names", "type": _STRING + ["stringlist"], "required": True}
    ]


class DuplicateCommand(commands.TestCommand):
    """All its arguments are optional, so only the token after the test ends it:
    sievelib then calls `reassign_arguments`, as it does for `hasflag`."""

    extension = "duplicate"
    non_deterministic_args = True
    _ended = False
    args_definition = [
        _option("handle", _STRING),
        _option("header", _STRING),
        _option("uniqueid", _STRING),
        _option("seconds", ["number"]),
        {"name": "last", "type": ["tag"], "values": [":last"], "required": False},
    ]

    def reassign_arguments(self):
        self._ended = True

    def iscomplete(self, atype=None, avalue=None):
        return self._ended and super().iscomplete(atype, avalue)


class SnoozeCommand(commands.ActionCommand):
    extension = "vnd.cyrus.snooze"
    args_definition = [
        _option("mailbox", _STRING),
        _option("mailboxid", _STRING),
        _option("specialuse", _STRING),
        _option("addflags", _STRING + ["stringlist"]),
        _option("removeflags", _STRING + ["stringlist"]),
        _option("weekdays", _STRING + ["stringlist"]),
        _option("tzid", _STRING),
        {"name": "times", "type": _STRING + ["stringlist"], "required": True},
    ]


class LogCommand(commands.ActionCommand):
    extension = "vnd.cyrus.log"
    args_definition = [{"name": "message", "type": _STRING, "required": True}]


class Fastmail_sieve_fileCommand(commands.ActionCommand):
    """Never in a real script: see `includes.mark_files`."""

    args_definition = [{"name": "name", "type": _STRING, "required": True}]


commands.comparator["extra_arg"]["values"].append('"i;ascii-numeric"')

commands.add_commands(
    [
        StringCommand,
        AddheaderCommand,
        FileintoCommand,
        Implicit_keep_targetCommand,
        ProcesscalendarCommand,
        JmapqueryCommand,
        MailboxidexistsCommand,
        MailboxexistsCommand,
        DuplicateCommand,
        SnoozeCommand,
        LogCommand,
        Fastmail_sieve_fileCommand,
    ]
)


def check_syntax(text):
    parser = Parser()
    return None if parser.parse(text) else parser.error


def parse(text, name=None):
    """The commands of a script; a syntax error is a ValueError, naming the file."""
    parser = Parser()
    if not parser.parse(text):
        raise ValueError(f"{name}: {parser.error}" if name else parser.error)
    return parser.result


FASTMAIL_REQUIRE = (
    'require ["fileinto", "reject", "vacation", "envelope", "body", "relational", "regex", '
    '"subaddress", "copy", "mailbox", "mboxmetadata", "servermetadata", "date", "index", '
    '"comparator-i;ascii-numeric", "variables", "imap4flags", "editheader", "duplicate", '
    '"vacation-seconds", "fcc", "vnd.cyrus.jmapquery", "vnd.cyrus.log", "mailboxid", '
    '"special-use", "vnd.cyrus.snooze", "processcalendar", "vnd.cyrus.implicit_keep_target"];\n'
)


def check_file(name, text):
    """Each rules file must be valid on its own; the error's line is the file's."""
    error = check_syntax(FASTMAIL_REQUIRE.rstrip("\n") + " " + without_includes(text))
    return f"{name}: {error}" if error else None


def check_fragments(*fragments):
    if any(contains_marker(f) for f in fragments):
        return "fragments must not contain managed-block markers"
    return check_syntax(FASTMAIL_REQUIRE + "".join(fragments))


def check_markers(text):
    found = [line for line in text.splitlines() if line in STARTS + ENDS]
    pairs = list(zip(found[0::2], found[1::2], strict=False))
    if len(found) != 2 * MANAGED_BLOCKS or any(
        pair not in MARKER_PAIRS for pair in pairs
    ):
        return (
            f"expected {MANAGED_BLOCKS} start/end marker pairs in order, found {found}"
        )
    return None
