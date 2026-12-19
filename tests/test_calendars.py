import unittest

from fastmail_sieve.fastmail.calendars import check_ids, fetch_calendars, references
from tests.support import FastmailCase

CALENDARS = [{"id": "C1", "name": "work"}]
RULE = 'processcalendar :allowpublic :calendarid "{}" :outcome "o";'


class ReferencesTest(unittest.TestCase):
    def test_finds_the_calendar_id_among_other_tags(self):
        text = RULE.format("C1") + '\nprocesscalendar\n  :calendarid "C2";'
        self.assertEqual(references(text), ["C1", "C2"])

    def test_processcalendar_without_a_calendar_has_none(self):
        self.assertEqual(references('processcalendar; keep; # :calendarid "x"'), [])


class CheckTest(unittest.TestCase):
    def test_counts_and_names_the_calendars_found(self):
        found, problems = check_ids(CALENDARS, {"f": RULE.format("C1")})
        self.assertEqual((found, problems), (["C1 (work)"], []))

    def test_reports_a_missing_calendar(self):
        found, problems = check_ids(CALENDARS, {"f": RULE.format("GONE")})
        self.assertEqual(found, [])
        self.assertEqual(problems, ["f: calendar id GONE does not exist"])


class FetchTest(FastmailCase):
    def test_reads_ids_and_names_with_the_calendar_capability(self):
        self.reply("Calendar/get", {"list": CALENDARS})
        credentials = {"token": "t", "cookie": "c"}
        self.assertEqual(fetch_calendars(credentials), CALENDARS)
        self.assertIn("urn:ietf:params:jmap:calendars", self.bodies[0]["using"])
