"""A block kept as a directory of files (rules/middle/*.sieve) instead of one file."""

import unittest
from pathlib import Path
from unittest import mock

from fastmail_sieve.config import Project as RulesProject
from fastmail_sieve.config import find_root
from fastmail_sieve.doctor import Doctor
from fastmail_sieve.project import scaffold
from fastmail_sieve.sieve.report import build_full_rules, build_rules
from fastmail_sieve.sieve.script import assemble, join_files, split_files
from tests.test_commands import FILE_A_RULE, REMOTE, Project, run
from tests.test_sieve_blocks import skeleton

HOME = "rules/middle/10-home.sieve"
WORK = "rules/middle/20-work.sieve"
WORK_RULE = FILE_A_RULE.replace("a@b.c", "w@b.c")
JOINED = (
    "#### Managed by fastmail-sieve: file 10-home.sieve ####\n"
    f"{FILE_A_RULE}"
    "#### Managed by fastmail-sieve: file 20-work.sieve ####\n"
    f"{WORK_RULE}"
)


def marked(*names):
    return "".join(
        f"#### Managed by fastmail-sieve: file {name} ####\nstop;\n" for name in names
    )


class JoinAndSplitTest(unittest.TestCase):
    def test_a_comment_names_each_file(self):
        files = {"10-home.sieve": FILE_A_RULE, "20-work.sieve": WORK_RULE}
        self.assertEqual(join_files(files), JOINED)

    def test_splitting_undoes_joining(self):
        for files in (
            {"10-home.sieve": FILE_A_RULE, "20-work.sieve": WORK_RULE},
            {"a.sieve": "\n# x\n\n", "b.sieve": "", "c.sieve": "stop;\n"},
        ):
            with self.subTest(files=files):
                self.assertEqual(split_files(join_files(files)), files)

    def test_a_missing_final_newline_does_not_swallow_the_next_comment(self):
        joined = join_files({"a.sieve": "stop;", "b.sieve": "keep;"})
        self.assertEqual(
            split_files(joined), {"a.sieve": "stop;\n", "b.sieve": "keep;\n"}
        )

    def test_a_file_may_not_contain_a_file_comment(self):
        with self.assertRaisesRegex(RuntimeError, "a.sieve"):
            join_files({"a.sieve": marked("b.sieve")})

    def test_text_without_file_comments_is_refused(self):
        for text in ("", "stop;\n"):
            with self.subTest(text=text), self.assertRaisesRegex(RuntimeError, "file"):
                split_files(text)

    def test_text_before_the_first_file_comment_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, "before the first"):
            split_files("keep;\n" + JOINED)

    def test_names_that_could_leave_the_directory_are_refused(self):
        for name in ("../x.sieve", "/etc/x.sieve", "a/b.sieve", ".x.sieve", "x.txt"):
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, "name"):
                split_files(marked(name))

    def test_files_out_of_order_or_repeated_are_refused(self):
        for names in (
            ("b.sieve", "a.sieve"),
            ("a.sieve", "a.sieve"),
            ("A.sieve", "a.sieve"),
        ):
            with (
                self.subTest(names=names),
                self.assertRaisesRegex(RuntimeError, "order"),
            ):
                split_files(marked(*names))


class SplitProject(Project):
    def setUp(self):
        super().setUp()
        Path("rules/middle.sieve").unlink()
        Path("rules/middle").mkdir()
        Path(WORK).write_text(WORK_RULE)
        Path(HOME).write_text(FILE_A_RULE)
        self.project = RulesProject(Path.cwd())


class ReadTest(SplitProject):
    def test_the_files_are_joined_in_name_order(self):
        self.assertEqual(self.project.read_fragments(), ("", JOINED, ""))

    def test_each_file_can_be_read_on_its_own(self):
        self.assertEqual(
            list(self.project.read_files()),
            ["rules/top.sieve", HOME, WORK, "rules/bottom.sieve"],
        )

    def test_other_and_hidden_files_are_ignored(self):
        Path("rules/middle/notes.md").write_text("x")
        Path("rules/middle/.#10-home.sieve").write_text("x")
        self.assertEqual(self.project.read_fragments()[1], JOINED)

    def test_a_file_and_a_directory_for_one_block_is_an_error(self):
        Path("rules/middle.sieve").write_text("")
        with self.assertRaisesRegex(RuntimeError, r"both rules/middle.sieve and"):
            self.project.read_fragments()

    def test_an_empty_directory_is_not_an_empty_block(self):
        Path(HOME).unlink()
        Path(WORK).unlink()
        with self.assertRaisesRegex(RuntimeError, "rules/middle.sieve not found"):
            self.project.read_fragments()

    def test_names_that_pull_would_refuse_are_refused_here_too(self):
        for name in ("my rules.sieve", "bottom.sieve"):
            path = Path("rules/middle") / name
            path.write_text("")
            with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, "name"):
                self.project.read_fragments()
            path.unlink()

    def test_a_directory_that_is_a_symlink_is_refused(self):
        Path("rules/middle").rename("elsewhere")
        Path("rules/middle").symlink_to(Path("elsewhere").resolve())
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            self.project.read_fragments()

    def test_any_block_can_be_split(self):
        Path("rules/bottom.sieve").unlink()
        Path("rules/bottom").mkdir()
        Path("rules/bottom/a.sieve").write_text("stop;\n")
        self.assertEqual(self.project.read_fragments()[2], marked("a.sieve"))

    def test_a_split_block_alone_marks_the_root(self):
        Path("rules/top.sieve").unlink()
        Path("rules/bottom.sieve").unlink()
        self.assertEqual(find_root(Path.cwd()), Path.cwd())


class CommandsTest(SplitProject):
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

    def test_fix_formats_each_file(self):
        Path(WORK).write_text("if true {\nstop;\n}\n")
        code, out, _ = run("lint", "--offline", "--fix")
        self.assertEqual((code, Path(WORK).read_text()), (0, "if true {\n  stop;\n}\n"))
        self.assertIn(WORK, out)

    def test_the_whole_script_passes_with_the_file_comments_in_it(self):
        code, out, _ = run("lint", "--offline", "--from-file", "remote.sieve")
        self.assertEqual(code, 0, out)

    def test_assemble_writes_the_joined_block(self):
        _, out, _ = run("assemble", "--from-file", "remote.sieve")
        self.assertEqual(out, assemble(REMOTE, "", JOINED, ""))

    def test_explain_works(self):
        for topic in ("rules", "script", "variables"):
            with self.subTest(topic=topic):
                code, out, err = run("explain", topic, "--from-file", "remote.sieve")
                self.assertEqual(code, 0, err)
                self.assertNotIn("Managed by", out)

    def test_init_does_not_add_a_second_middle(self):
        created, kept = scaffold(self.project)
        self.assertNotIn("rules/middle.sieve", created)
        self.assertIn("rules/middle/", kept)
        self.assertFalse(Path("rules/middle.sieve").exists())

    def test_doctor_accepts_it(self):
        result = Doctor(self.project).project()
        self.assertEqual(result.errors, [])
        self.assertIn("3 fragments in 4 files", result.detail)


class ReportTest(unittest.TestCase):
    def test_rules_say_which_file_they_come_from(self):
        rules = build_rules({"rules/top.sieve": "stop;\n", HOME: FILE_A_RULE}, REMOTE)
        self.assertEqual([r.source for r in rules], ["top", "middle/10-home"])

    def test_a_split_bottom_still_runs_after_the_ui_rules(self):
        rules = build_rules(
            {"rules/bottom/a.sieve": "stop;\n", HOME: "keep;\n"}, REMOTE
        )
        self.assertEqual([r.source for r in rules], ["middle/10-home", "bottom/a"])

    def test_file_comments_are_not_rule_headings(self):
        for rule in build_full_rules(assemble(REMOTE, "", JOINED, "")):
            self.assertNotIn("Managed by", rule.title)


class PullTest(SplitProject):
    def pull(self, middle, *argv, answer="y"):
        with (
            mock.patch(
                "fastmail_sieve.commands.pull.load_remote",
                return_value=skeleton("", middle, ""),
            ),
            mock.patch("builtins.input", side_effect=[answer]) as ask,
        ):
            code, out, err = run("pull", *argv)
        return code, out + err, ask

    def files(self):
        return {p.name: p.read_text() for p in Path("rules/middle").iterdir()}

    def test_what_was_pushed_is_already_up_to_date(self):
        code, out, ask = self.pull(JOINED)
        self.assertEqual(code, 0)
        self.assertIn("Already up to date", out)
        ask.assert_not_called()

    def test_an_edit_lands_in_its_own_file(self):
        code, out, _ = self.pull(JOINED.replace("w@b.c", "new@b.c"))
        self.assertEqual(code, 0)
        self.assertIn(WORK, out)
        self.assertNotIn(HOME, out.split("Pulled")[0])
        self.assertIn("new@b.c", Path(WORK).read_text())
        self.assertEqual(Path(HOME).read_text(), FILE_A_RULE)
        self.assertFalse(Path("rules/middle.sieve").exists())

    def test_files_fastmail_does_not_have_are_listed_then_deleted(self):
        code, out, ask = self.pull(marked("10-home.sieve", "30-new.sieve"))
        self.assertEqual(code, 0)
        ask.assert_called_once()
        self.assertIn(f"{WORK} (deleted)", out)
        self.assertEqual(
            self.files(), {"10-home.sieve": "stop;\n", "30-new.sieve": "stop;\n"}
        )

    def test_declining_changes_nothing(self):
        before = self.files()
        code, _, _ = self.pull(marked("30-new.sieve"), answer="n")
        self.assertEqual((code, self.files()), (1, before))

    def test_a_block_without_file_comments_is_refused_and_nothing_changes(self):
        before = self.files()
        for middle in ("", "stop;\n"):
            with self.subTest(middle=middle):
                code, out, _ = self.pull(middle, "--yes")
                self.assertEqual((code, self.files()), (1, before))
                self.assertIn("rules/middle/", out)


if __name__ == "__main__":
    unittest.main()
