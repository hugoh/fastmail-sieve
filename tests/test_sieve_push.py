import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rich.console import Console

from fastmail_sieve.config import Config
from fastmail_sieve.fastmail.blocks import RemoteScript
from fastmail_sieve.steps import (
    FolderChecks,
    Result,
    Session,
    Step,
    lint_steps,
    run_steps,
)
from tests.test_blocks import block


def console():
    return Console(file=io.StringIO(), force_terminal=False, width=80, emoji=False)


def output(c):
    return c.file.getvalue()


class RunStepsTest(unittest.TestCase):
    def test_all_passing_steps_print_a_checklist(self):
        c = console()
        code = run_steps(
            [Step("One", lambda: Result()), Step("Two", lambda: Result())], c
        )
        self.assertEqual(code, 0)
        self.assertEqual(output(c).splitlines(), ["✓ One", "✓ Two"])

    def test_a_failing_step_stops_the_run_and_shows_the_errors(self):
        c = console()
        ran = []

        def third():
            ran.append("three")
            return Result()

        steps = [
            Step("One", lambda: Result()),
            Step("Two", lambda: Result(errors=["bad thing", "worse thing"])),
            Step("Three", third),
        ]
        code = run_steps(steps, c)
        self.assertEqual(code, 1)
        self.assertEqual(ran, [])
        lines = output(c).splitlines()
        self.assertEqual(lines[0], "✓ One")
        self.assertEqual(lines[1], "✗ Two")
        self.assertIn("    bad thing", lines)
        self.assertIn("    worse thing", lines)
        self.assertNotIn("Three", output(c))

    def test_an_exception_is_reported_as_a_failure(self):
        c = console()

        def boom():
            raise RuntimeError("no credentials")

        self.assertEqual(run_steps([Step("Fetch", boom)], c), 1)
        self.assertIn("✗ Fetch", output(c))
        self.assertIn("    no credentials", output(c))

    def test_details_are_shown_after_a_passing_step(self):
        c = console()
        step = Step("Push", lambda: Result(detail="no change so far; skip pushing"))
        run_steps([step], c)
        self.assertEqual(
            output(c).splitlines(), ["✓ Push", "    no change so far; skip pushing"]
        )

    def test_slow_steps_still_report_normally(self):
        c = console()
        self.assertEqual(run_steps([Step("Fetch", lambda: Result(), slow=True)], c), 0)
        self.assertIn("✓ Fetch", output(c))


def project_with(top="", middle="", bottom=""):
    """A project whose three fragments hold this text, without touching disk."""
    return mock.Mock(
        fragment_files=Config().fragment_files,
        read_fragments=mock.Mock(return_value=(top, middle, bottom)),
        read_files=mock.Mock(
            return_value=dict(
                zip(Config().fragment_files, (top, middle, bottom), strict=True)
            )
        ),
        unused_files=[],
        path=Path,
    )


PROJECT = project_with()


class LintFragmentsTest(unittest.TestCase):
    def lint(self, top="", middle="", bottom=""):
        return Session(project_with(top, middle, bottom)).lint_fragments()

    def test_unformatted_fragments_fail_with_the_fix(self):
        result = self.lint(top="if true {\nstop;\n}\n")
        self.assertEqual(
            result.errors,
            ["rules/top.sieve is not formatted: run `fastmail-sieve lint --fix`"],
        )

    def test_a_subdomain_directive_on_the_wrong_test_fails(self):
        middle = (
            "if anyof (\n"
            "  # fastmail-sieve: with-subdomains\n"
            '  address :domain :is "from" "a.com"\n'
            ") {\n  stop;\n}\n"
        )
        (error,) = self.lint(middle=middle).errors
        self.assertIn("middle", error)
        self.assertIn("with-subdomains", error)

    def test_formatted_valid_fragments_pass(self):
        self.assertEqual(self.lint(top="if true {\n  stop;\n}\n").errors, [])

    def test_syntax_errors_still_fail(self):
        self.assertTrue(self.lint(top="if true {\n  stop;\n").errors)


class FolderChecksTest(unittest.TestCase):
    BOXES = [{"id": "P1", "name": "home", "parentId": None, "role": None}]

    def checks(self, middle):
        self.fetch = mock.Mock(return_value=self.BOXES)
        patches = (
            mock.patch("fastmail_sieve.steps.LazySources", return_value=SOURCES),
            mock.patch("fastmail_sieve.steps.fetch_mailboxes", self.fetch),
        )
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return FolderChecks(Session(project_with(middle=middle)))

    def test_existing_ids_pass(self):
        result = self.checks('fileinto :mailboxid "P1" "INBOX.home";').check_ids()
        self.assertEqual((result.errors, result.detail), ([], "1 stable id exists"))

    def test_a_missing_id_fails(self):
        result = self.checks('fileinto :mailboxid "GONE" "x";').check_ids()
        self.assertIn("GONE does not exist", result.errors[0])

    def test_a_wrong_name_passes_the_ids_but_fails_the_names(self):
        checks = self.checks('fileinto :mailboxid "P1" "home";')
        self.assertEqual(checks.check_ids().errors, [])
        self.assertIn('expected "INBOX.home"', checks.check_names().errors[0])

    def test_correct_names_pass(self):
        result = self.checks('fileinto :mailboxid "P1" "INBOX.home";').check_names()
        self.assertEqual((result.errors, result.detail), ([], "1 folder name matches"))

    def test_both_steps_share_one_fetch(self):
        checks = self.checks('fileinto :mailboxid "P1" "INBOX.home";')
        checks.check_ids()
        checks.check_names()
        self.assertEqual(self.fetch.call_count, 1)


class CalendarCheckTest(unittest.TestCase):
    def check(self, middle):
        self.fetch = mock.Mock(return_value=[{"id": "C1", "name": "work"}])
        patches = (
            mock.patch("fastmail_sieve.steps.LazySources", return_value=SOURCES),
            mock.patch("fastmail_sieve.steps.fetch_calendars", self.fetch),
        )
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return Session(project_with(middle=middle)).check_calendars()

    def test_an_existing_calendar_passes(self):
        result = self.check('processcalendar :calendarid "C1";')
        self.assertEqual((result.errors, result.detail), ([], "C1 (work)"))

    def test_a_missing_calendar_fails(self):
        result = self.check('processcalendar :calendarid "GONE";')
        self.assertIn("GONE does not exist", result.errors[0])

    def test_rules_without_calendars_do_not_ask_fastmail(self):
        result = self.check("keep;")
        self.assertEqual((result.errors, result.detail), ([], "none used"))
        self.fetch.assert_not_called()


LINT_NAMES = [
    "Valid format and syntax in your rules",
    "Fetch Fastmail's generated script",
    "Assemble the full script",
    "Valid syntax in the assembled script",
    "Valid markers in the assembled script",
    "Valid variables",
    "Accepted by Fastmail's validator",
    "Valid folder stable ids",
    "Valid folder names",
    "Valid calendar ids",
    "Warnings",
]


def names(steps):
    return [step.name for step in steps]


class StepListTest(unittest.TestCase):
    def test_lint_is_the_whole_checklist_ending_with_the_warnings(self):
        self.assertEqual(names(lint_steps(PROJECT)), LINT_NAMES)

    def test_offline_is_only_the_format_and_syntax_check(self):
        self.assertEqual(names(lint_steps(PROJECT, offline=True)), LINT_NAMES[:1])

    def test_fix_formats_first_and_composes_with_offline(self):
        self.assertEqual(
            names(lint_steps(PROJECT, offline=True, fix=True)),
            ["Format your rules", LINT_NAMES[0]],
        )
        self.assertEqual(
            names(lint_steps(PROJECT, fix=True))[:2],
            ["Format your rules", LINT_NAMES[0]],
        )

    def test_from_file_replaces_the_fetch(self):
        steps = names(lint_steps(PROJECT, from_file="saved.sieve"))
        self.assertEqual(steps[1], "Read the saved script")
        self.assertNotIn("Fetch Fastmail's generated script", steps)
        self.assertIn("Valid folder names", steps)

    def test_offline_from_file_drops_only_the_folder_checks(self):
        expected = [
            n
            for n in LINT_NAMES
            if "folder" not in n
            and "calendar" not in n
            and "Fetch" not in n
            and "validator" not in n
        ]
        expected.insert(1, "Read the saved script")
        self.assertEqual(
            names(lint_steps(PROJECT, offline=True, from_file="f")), expected
        )


class WarningsDisplayTest(unittest.TestCase):
    def test_warnings_are_shown_with_a_mark_and_do_not_fail(self):
        c = console()
        step = Step("Warnings", lambda: Result(warnings=["overlap: a", "disabled: b"]))
        self.assertEqual(run_steps([step, Step("After", lambda: Result())], c), 0)
        self.assertEqual(
            output(c).splitlines(),
            ["! Warnings", "    overlap: a", "    disabled: b", "✓ After"],
        )


SOURCES = [
    ("test", {"session": {"token": "t", "cookie": "c", "username": None}, "api": None})
]


def remote_script(start="old;\n", middle="", end=""):
    return RemoteScript(
        require='require ["fileinto"];',
        start=block(start),
        blocked="### blocked",
        middle=block(middle),
        rules="### rules",
        end=block(end),
    )


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.script = remote_script()
        self.fresh = [self.script]
        self.get_script = mock.Mock(
            side_effect=lambda credentials: (
                self.fresh.pop(0) if self.fresh else self.script
            )
        )
        self.set_blocks = mock.Mock()
        for name, value in (
            ("get_script", self.get_script),
            ("set_blocks", self.set_blocks),
            ("LazySources", mock.Mock(return_value=SOURCES)),
        ):
            patcher = mock.patch(f"fastmail_sieve.steps.{name}", value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fetched(self, project=None):
        session = Session(project or project_with("new;\n"))
        session.fetch()
        return session

    def test_fetch_keeps_the_remote_script_and_its_text(self):
        session = self.fetched()
        self.assertEqual(session.remote, self.script.text)

    def test_assemble_puts_the_local_fragments_in_without_touching_disk(self):
        session = self.fetched()
        session.assemble()
        self.assertIn("new;\n", session.assembled)
        self.assertNotIn("old;", session.assembled)

    def test_the_assembled_checks_look_at_the_assembled_script(self):
        session = self.fetched()
        session.assemble()
        with (
            mock.patch(
                "fastmail_sieve.steps.check_syntax", return_value="bad"
            ) as syntax,
            mock.patch(
                "fastmail_sieve.steps.check_markers", return_value=None
            ) as markers,
        ):
            self.assertEqual(session.check_syntax().errors, ["bad"])
            self.assertEqual(session.check_markers().errors, [])
        syntax.assert_called_once_with(session.assembled)
        markers.assert_called_once_with(session.assembled)

    def test_the_validator_step_fails_with_fastmails_description(self):
        session = self.fetched()
        session.assemble()
        with mock.patch(
            "fastmail_sieve.steps.validate_sieve", return_value="line 3: syntax error"
        ) as validate:
            result = session.validate()
        self.assertEqual(result.errors, ["line 3: syntax error"])
        validate.assert_called_once_with(mock.ANY, session.assembled)

    def test_the_validator_step_passes_when_fastmail_accepts_the_script(self):
        session = self.fetched()
        session.assemble()
        with mock.patch("fastmail_sieve.steps.validate_sieve", return_value=None):
            self.assertEqual(session.validate().errors, [])

    def test_read_file_uses_a_saved_script_and_never_asks_fastmail(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "saved.sieve"
            path.write_text("saved script\n")
            session = Session(PROJECT)
            self.assertEqual(session.read_file(str(path)).errors, [])
        self.assertEqual(session.remote, "saved script\n")
        self.get_script.assert_not_called()

    def warnings_for(self, found, strict):
        session = self.fetched()
        session.assemble()
        with (
            mock.patch("fastmail_sieve.steps.build_rules"),
            mock.patch("fastmail_sieve.steps.disabled_ui_rules"),
            mock.patch("fastmail_sieve.steps.load_variable_docs", return_value={}),
            mock.patch(
                "fastmail_sieve.steps.load_report",
                return_value=mock.Mock(warnings=["stale: x"]),
            ),
            mock.patch(
                "fastmail_sieve.steps.collect_warnings", return_value=found
            ) as c,
        ):
            result = session.warnings(strict)
        return result, c

    def test_warnings_are_listed_and_include_the_variable_warnings(self):
        result, collect = self.warnings_for([("overlap", "a")], strict=False)
        self.assertEqual((result.errors, result.warnings), ([], ["overlap: a"]))
        self.assertEqual(collect.call_args.args[2], ["stale: x"])

    def test_no_warnings_is_reported_as_none(self):
        result, _ = self.warnings_for([], strict=False)
        self.assertEqual(
            (result.errors, result.warnings, result.detail), ([], [], "none")
        )

    def test_strict_turns_the_warnings_into_errors(self):
        result, _ = self.warnings_for([("overlap", "a")], strict=True)
        self.assertEqual((result.errors, result.warnings), (["overlap: a"], []))

    def test_push_writes_the_changed_blocks(self):
        session = self.fetched()
        result = session.push()
        self.assertEqual(result.errors, [])
        [_, sent], _ = self.set_blocks.call_args
        self.assertEqual(sent.fragments, ("new;\n", "", ""))
        self.assertEqual(
            (sent.require, sent.blocked, sent.rules),
            (self.script.require, "### blocked", "### rules"),
        )

    def test_a_file_edited_after_the_checks_is_not_pushed(self):
        project = project_with("new;\n")
        session = self.fetched(project)
        session.assemble()
        project.read_fragments.return_value = ("edited at the prompt;\n", "", "")
        session.push()
        [_, sent], _ = self.set_blocks.call_args
        self.assertEqual(sent.fragments, ("new;\n", "", ""))
        self.fresh = [sent]
        self.assertEqual(session.verify().errors, [])

    def test_every_step_judges_the_files_as_they_were_first_read(self):
        project = project_with("new;\n")
        session = Session(project)
        before = session.rules_files()
        project.read_files.return_value = {"rules/top.sieve": "edited;\n"}
        self.assertEqual(session.rules_files(), before)

    def test_push_stops_when_fastmail_changed_since_the_diff(self):
        session = self.fetched()
        self.fresh = [remote_script(start="an edit made in Fastmail's editor\n")]
        result = session.push()
        self.assertRegex(result.errors[0], "changed while you were deciding")
        self.set_blocks.assert_not_called()

    def test_push_reads_again_right_before_it_writes(self):
        session = self.fetched()
        session.push()
        self.assertEqual(self.get_script.call_count, 2)

    def test_push_with_nothing_to_change_writes_nothing(self):
        self.script = remote_script(start="new;\n")
        self.fresh = [self.script]
        result = self.fetched().push()
        self.set_blocks.assert_not_called()
        self.assertIn("nothing to push", result.detail)

    def test_verify_passes_when_fastmail_now_has_the_local_fragments(self):
        session = self.fetched()
        self.fresh = [remote_script(start="new;\n")]
        self.assertEqual(session.verify().errors, [])

    def test_verify_accepts_a_file_without_a_final_newline_after_a_push(self):
        session = self.fetched(project_with("keep;"))
        self.assertEqual(session.push().errors, [])
        [_, sent], _ = self.set_blocks.call_args
        self.fresh = [sent]
        self.assertEqual(session.verify().errors, [])

    def test_verify_fails_when_the_blocks_still_differ(self):
        session = self.fetched()
        self.fresh = [remote_script(start="old;\n")]
        self.assertEqual(
            session.verify().errors,
            ["Fastmail's managed blocks differ from the local fragments"],
        )


if __name__ == "__main__":
    unittest.main()
