import unittest

from fastmail_sieve.sieve.scan import CODE, COMMENT, STRING, TEXT, classify


def kinds_of(text):
    """(kind, characters) runs, so a test reads like the script."""
    runs = []
    for kind, char in zip(classify(text), text, strict=True):
        if runs and runs[-1][0] == kind:
            runs[-1][1] += char
        else:
            runs.append([kind, char])
    return [tuple(run) for run in runs]


class ClassifyTest(unittest.TestCase):
    def test_a_string_may_span_lines_and_hold_escaped_quotes(self):
        self.assertEqual(
            kinds_of('reject "a\n\\"b # c";'),
            [(CODE, "reject "), (STRING, '"a\n\\"b # c"'), (CODE, ";")],
        )

    def test_a_hash_comment_ends_with_its_line(self):
        self.assertEqual(
            kinds_of('keep; # "a\nstop;'),
            [(CODE, "keep; "), (COMMENT, '# "a'), (CODE, "\nstop;")],
        )

    def test_a_block_comment_may_start_mid_line_and_span_lines(self):
        self.assertEqual(
            kinds_of('a /* "x\n# */ b'),
            [(CODE, "a "), (COMMENT, '/* "x\n# */'), (CODE, " b")],
        )

    def test_a_text_block_runs_to_the_line_that_is_only_a_dot(self):
        self.assertEqual(
            kinds_of('reject text: # note\n"a\n.b\n.\n;'),
            [
                (CODE, "reject text: "),
                (COMMENT, "# note"),
                (CODE, "\n"),
                (TEXT, '"a\n.b\n.'),
                (CODE, "\n;"),
            ],
        )

    def test_the_word_text_elsewhere_does_not_start_a_block(self):
        self.assertEqual(kinds_of("context:\nstop;"), [(CODE, "context:\nstop;")])

    def test_whatever_is_never_closed_runs_to_the_end(self):
        self.assertEqual(kinds_of('"a\nb'), [(STRING, '"a\nb')])
        self.assertEqual(kinds_of("/* a\nb"), [(COMMENT, "/* a\nb")])
        self.assertEqual(kinds_of("text:\nb"), [(CODE, "text:\n"), (TEXT, "b")])


if __name__ == "__main__":
    unittest.main()
