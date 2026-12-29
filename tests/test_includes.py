"""`include "name";` in a rules file, which a push inlines and a pull restores."""

import unittest
from pathlib import Path
from unittest import mock

from fastmail_sieve.config import Project as RulesProject
from fastmail_sieve.doctor import Doctor
from fastmail_sieve.sieve.includes import extract, included_names, inline
from fastmail_sieve.sieve.report import build_full_rules, build_rules
from fastmail_sieve.sieve.script import assemble
from tests.test_commands import FILE_A_RULE, REMOTE, Project, run
from tests.test_sieve_blocks import skeleton

MIDDLE = "rules/middle.sieve"
HOME = "rules/home.sieve"
WORK = "rules/work.sieve"
WORK_RULE = FILE_A_RULE.replace("a@b.c", "w@b.c")
MAIN = 'include "home";\ninclude "work";\n'


def marked(name, text="stop;\n", statement=None, indent=""):
    return (
        f'{indent}#### Managed by fastmail-sieve: {statement or f"""include "{name}";"""} ####\n'
        f"{text}"
        f'{indent}#### Managed by fastmail-sieve: include end: "{name}" ####\n'
    )


INLINED = marked("home", FILE_A_RULE) + marked("work", WORK_RULE)


class InlineTest(unittest.TestCase):
    def test_comments_name_each_included_file(self):
        files = {"home": FILE_A_RULE, "work": WORK_RULE}
        self.assertEqual(inline(MAIN, files.get), INLINED)

    def test_extracting_undoes_inlining(self):
        files = {"a": "\n# x\n\n", "b": "", "c": "stop;\n"}
        for main in (
            "",
            "stop;\n",
            'include "a";\n',
            '# first\ninclude :personal "a";\nkeep;\n\ninclude "b";\n',
            'if true {\n  include "a";\n}\nelse {\n  include "b";\n  include "c";\n}\n',
        ):
            with self.subTest(main=main):
                used = {name: files[name] for name in included_names(main)}
                self.assertEqual(extract(inline(main, files.get)), (main, used))

    def test_nested_includes_survive_the_round_trip(self):
        files = {"a": 'keep;\ninclude "b";\nstop;\n', "b": "discard;\n"}

        def load(name):
            return inline(files[name], load)

        self.assertEqual(
            extract(inline('include "a";\n', load)), ('include "a";\n', files)
        )

    def test_a_missing_final_newline_does_not_swallow_the_next_comment(self):
        inlined = inline(MAIN, {"home": "stop;", "work": "keep;"}.get)
        self.assertEqual(extract(inlined)[1], {"home": "stop;\n", "work": "keep;\n"})

    def test_comments_and_strings_are_not_includes(self):
        for text in (
            '# include "a";\n',
            '/*\ninclude "a";\n*/\n',
            'set "x" "\ninclude y";\n',
            'addheader "X-include" "include";\n',
        ):
            with self.subTest(text=text):
                self.assertEqual(included_names(text), [])

    def test_other_forms_are_refused_with_their_line(self):
        for statement in (
            'include :global "a";',
            'include :once "a";',
            'include :optional "a";',
            'include ["a"];',
            'include "a"; stop;',
            'include "a"; # why',
            'if true { include "a"; }',
            'include "a"',
        ):
            with (
                self.subTest(statement=statement),
                self.assertRaisesRegex(ValueError, "line 2: write an include"),
            ):
                included_names(f"keep;\n{statement}\n")

    def test_names_that_could_leave_the_directory_are_refused(self):
        for name in ("../x", "/etc/x", "a/b", ".x", "", "my rules", "bottom", "Top"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "valid script name"):
                    included_names(f'include "{name}";\n')
                with self.assertRaisesRegex(ValueError, "valid script name"):
                    extract(marked(name))

    def test_a_file_may_not_contain_an_include_comment(self):
        with self.assertRaisesRegex(ValueError, "must not contain"):
            inline(marked("b"), {}.get)

    def test_damaged_comments_are_refused(self):
        start, body, end = marked("a").splitlines(keepends=True)
        for text, reason in (
            (start + body, "missing"),
            (body + end, "pair up"),
            (start + marked("b").splitlines(keepends=True)[2], "pair up"),
            (marked("a") + marked("A"), "more than once"),
            (marked("a", marked("a")), "more than once"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, reason):
                extract(text)


class IncludeProject(Project):
    def setUp(self):
        super().setUp()
        Path(MIDDLE).write_text(MAIN)
        Path(HOME).write_text(FILE_A_RULE)
        Path(WORK).write_text(WORK_RULE)
        self.project = RulesProject(Path.cwd())


class ReadTest(IncludeProject):
    def test_includes_are_inlined_in_the_order_written(self):
        self.assertEqual(self.project.read_fragments(), ("", INLINED, ""))
        Path(MIDDLE).write_text('include "work";\ninclude "home";\n')
        self.assertEqual(
            self.project.read_fragments()[1],
            marked("work", WORK_RULE) + marked("home", FILE_A_RULE),
        )

    def test_each_file_can_be_read_on_its_own(self):
        self.assertEqual(
            self.project.read_files(),
            {
                "rules/top.sieve": "",
                MIDDLE: MAIN,
                HOME: FILE_A_RULE,
                WORK: WORK_RULE,
                "rules/bottom.sieve": "",
            },
        )

    def test_a_missing_file_is_named_with_the_one_that_includes_it(self):
        Path(HOME).unlink()
        with self.assertRaisesRegex(RuntimeError, f"^{MIDDLE}: .*{HOME}"):
            self.project.read_fragments()

    def test_a_file_can_only_be_included_once(self):
        for path, text in (
            ("rules/bottom.sieve", 'include "home";\n'),
            (WORK, 'include "work";\n'),
        ):
            before = Path(path).read_text()
            Path(path).write_text(text)
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(RuntimeError, "already included"),
            ):
                self.project.read_fragments()
            Path(path).write_text(before)

    def test_a_file_that_links_out_of_the_project_is_refused(self):
        Path(HOME).unlink()
        Path(HOME).symlink_to("/etc/hostname")
        with self.assertRaisesRegex(RuntimeError, "outside the project"):
            self.project.read_fragments()

    def test_a_directory_from_an_older_version_says_how_to_move(self):
        Path(MIDDLE).unlink()
        Path("rules/middle").mkdir()
        Path("rules/middle/10-home.sieve").write_text("stop;\n")
        with self.assertRaisesRegex(RuntimeError, "rules/middle/ is no longer read"):
            self.project.read_fragments()


class CommandsTest(IncludeProject):
    def test_lint_checks_and_names_each_file(self):
        Path(WORK).write_text("if true {\n  stop;\n")
        code, out, _ = run("lint", "--offline")
        self.assertEqual(code, 1)
        self.assertIn(WORK, out)
        self.assertNotIn(HOME, out)

    def test_a_chain_may_not_run_across_files(self):
        Path(WORK).write_text("elsif true {\n  stop;\n}\n")
        code, out, _ = run("lint", "--offline")
        self.assertEqual(code, 1)
        self.assertIn(WORK, out)

    def test_fix_formats_each_file_and_the_includes(self):
        Path(MIDDLE).write_text('if true {\nINCLUDE "home";\n}\ninclude "work";\n')
        Path(WORK).write_text("if true {\nstop;\n}\n")
        code, out, _ = run("lint", "--offline", "--fix")
        self.assertEqual(code, 0, out)
        self.assertEqual(Path(WORK).read_text(), "if true {\n  stop;\n}\n")
        self.assertEqual(
            Path(MIDDLE).read_text(),
            'if true {\n  include "home";\n}\ninclude "work";\n',
        )

    def test_a_file_that_nothing_includes_is_a_warning(self):
        Path("rules/spare.sieve").write_text("stop;\n")
        Path("rules/middle").mkdir()
        Path("rules/middle/10-old.sieve").write_text("stop;\n")
        code, out, _ = run("lint", "--offline")
        self.assertEqual(code, 0, out)
        self.assertIn("rules/spare.sieve is never included", out)
        self.assertIn("rules/middle/10-old.sieve is never included", out)
        self.assertEqual(run("lint", "--offline", "--strict")[0], 1)

    def test_the_whole_script_passes_with_the_comments_in_it(self):
        code, out, _ = run("lint", "--offline", "--from-file", "remote.sieve")
        self.assertEqual(code, 0, out)
        self.assertNotIn("never included", out)

    def test_assemble_writes_the_inlined_block(self):
        _, out, _ = run("assemble", "--from-file", "remote.sieve")
        self.assertEqual(out, assemble(REMOTE, "", INLINED, ""))

    def test_explain_works(self):
        for topic in ("rules", "script", "variables"):
            with self.subTest(topic=topic):
                code, out, err = run("explain", topic, "--from-file", "remote.sieve")
                self.assertEqual(code, 0, err)
                self.assertNotIn("Managed by", out)

    def test_doctor_counts_them_and_reports_a_missing_one(self):
        result = Doctor(self.project).project()
        self.assertIn("3 fragments and 2 included files", result.detail)
        Path("rules/top.sieve").unlink()
        self.assertIn(
            "rules/top.sieve is missing", Doctor(self.project).project().errors
        )


class ReportTest(unittest.TestCase):
    def sources(self, middle="", bottom=""):
        fragments = {MIDDLE: middle, "rules/bottom.sieve": bottom}
        by_file = [r.source for r in build_rules(fragments, REMOTE)]
        script = assemble(REMOTE, "", middle, bottom)
        in_script = [r.source for r in build_full_rules(script)]
        self.assertEqual([s for s in in_script if s != "fastmail"], by_file)
        return by_file

    def test_rules_say_which_file_they_come_from(self):
        self.assertEqual(
            self.sources(f"keep;\n{INLINED}stop;\n"),
            ["middle", "middle/home", "middle/work", "middle"],
        )

    def test_a_file_included_by_another_is_named_itself(self):
        inner = f"keep;\n{marked('b')}discard;\n"
        self.assertEqual(
            self.sources(marked("a", inner)), ["middle/a", "middle/b", "middle/a"]
        )

    def test_rules_included_in_a_condition_keep_it(self):
        middle = (
            'if header :is "subject" "x" {\n  keep;\n'
            f"{marked('a', indent='  ')}}}\n{marked('b')}discard;\n"
        )
        self.assertEqual(
            self.sources(middle), ["middle", "middle/a", "middle/b", "middle"]
        )
        included = build_rules({MIDDLE: middle}, REMOTE)[1]
        self.assertIsNotNone(included.cond)

    def test_files_included_by_bottom_run_after_the_ui_rules(self):
        self.assertEqual(self.sources("keep;\n", marked("a")), ["middle", "bottom/a"])


class PullTest(IncludeProject):
    def pull(self, middle, *argv, answer="y", bottom=""):
        with (
            mock.patch(
                "fastmail_sieve.commands.pull.load_remote",
                return_value=skeleton("", middle, bottom),
            ),
            mock.patch("builtins.input", side_effect=[answer]) as ask,
        ):
            code, out, err = run("pull", *argv)
        return code, out + err, ask

    def files(self):
        return {p.name: p.read_text() for p in Path("rules").iterdir()}

    def test_what_was_pushed_is_already_up_to_date(self):
        code, out, ask = self.pull(INLINED)
        self.assertEqual(code, 0)
        self.assertIn("Already up to date", out)
        ask.assert_not_called()

    def test_an_edit_lands_in_its_own_file(self):
        code, out, _ = self.pull(INLINED.replace("w@b.c", "new@b.c"))
        self.assertEqual(code, 0)
        self.assertIn(WORK, out.split("Pulled")[0])
        self.assertNotIn(HOME, out.split("Pulled")[0])
        self.assertIn("new@b.c", Path(WORK).read_text())
        self.assertEqual(Path(HOME).read_text(), FILE_A_RULE)
        self.assertEqual(Path(MIDDLE).read_text(), MAIN)

    def test_a_missing_included_file_is_restored(self):
        Path(HOME).unlink()
        code, out, _ = self.pull(INLINED)
        self.assertEqual((code, Path(HOME).read_text()), (0, FILE_A_RULE), out)

    def test_files_fastmail_does_not_have_are_listed_then_deleted(self):
        Path("rules/spare.sieve").write_text("mine;\n")
        code, out, ask = self.pull(marked("home") + marked("new"))
        self.assertEqual(code, 0)
        ask.assert_called_once()
        self.assertIn(f"{WORK} (deleted)", out)
        self.assertEqual(
            self.files(),
            {
                "top.sieve": "",
                "middle.sieve": 'include "home";\ninclude "new";\n',
                "bottom.sieve": "",
                "home.sieve": "stop;\n",
                "new.sieve": "stop;\n",
                "spare.sieve": "mine;\n",
            },
        )

    def test_declining_changes_nothing(self):
        before = self.files()
        code, _, _ = self.pull(marked("new"), answer="n")
        self.assertEqual((code, self.files()), (1, before))

    def test_blocks_that_cannot_be_put_back_are_refused_and_nothing_changes(self):
        before = self.files()
        for middle, bottom in (
            ("", ""),
            ("stop;\n", ""),
            (INLINED.rsplit("####", 2)[0], ""),
            (INLINED, marked("home")),
        ):
            with self.subTest(middle=middle, bottom=bottom):
                code, out, _ = self.pull(middle, "--yes", bottom=bottom)
                self.assertEqual((code, self.files()), (1, before))
                self.assertIn("cannot pull rules/", out)


if __name__ == "__main__":
    unittest.main()
