import re

from fastmail_sieve.fastmail.jmap import invoke

USING = ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:calendars"]
REFERENCE = re.compile(r'^[ \t]*processcalendar\b[^;#]*?:calendarid\s+"([^"]+)"', re.M)


def fetch_calendars(credentials):
    result = invoke(
        credentials, USING, "Calendar/get", {"ids": None, "properties": ["id", "name"]}
    )
    return result["list"]


def references(text):
    """Every calendar id that a `processcalendar` command adds invites to."""
    return REFERENCE.findall(text)


def check_ids(calendars, fragments):
    """(calendars found, as "id (name)"; one problem per id that does not exist)."""
    names = {calendar["id"]: calendar["name"] for calendar in calendars}
    found, problems = [], []
    for file, text in fragments.items():
        for ident in references(text):
            if ident in names:
                found.append(f"{ident} ({names[ident]})")
            else:
                problems.append(f"{file}: calendar id {ident} does not exist")
    return found, problems
