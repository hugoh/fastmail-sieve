import unittest

from fastmail_sieve.sieve.format import format_errors, format_sieve
from fastmail_sieve.sieve.subdomains import subdomain_errors

DIRECTIVE = "# fastmail-sieve: with-subdomains"


def rule(*body, directive=DIRECTIVE):
    lines = [
        "if anyof (",
        f"  {directive}",
        '  address :domain :matches "from" [',
        *[f"    {line}" for line in body],
        "  ]",
        ") {",
        "  stop;",
        "}",
    ]
    return "\n".join(lines) + "\n"


class ExpandTest(unittest.TestCase):
    def test_adds_a_subdomain_twin_after_each_plain_entry(self):
        self.assertEqual(
            format_sieve(rule('"chase.com",', '"citi.com"')),
            rule(
                '"chase.com",',
                '"*.chase.com",',
                '"citi.com",',
                '"*.citi.com"',
            ),
        )

    def test_is_idempotent(self):
        once = format_sieve(rule('"chase.com"'))
        self.assertEqual(format_sieve(once), once)

    def test_keeps_comments_and_an_existing_twin(self):
        text = rule(
            "# Cards",
            '"chase.com",',
            '"*.chase.com",',
            "# Banks",
            '"ally.com"',
        )
        self.assertEqual(
            format_sieve(text),
            rule(
                "# Cards",
                '"chase.com",',
                '"*.chase.com",',
                "# Banks",
                '"ally.com",',
                '"*.ally.com"',
            ),
        )

    def test_leaves_wildcard_entries_alone(self):
        text = rule('"mail.*.example.com"')
        self.assertEqual(format_sieve(text), text)

    def test_a_trailing_comment_stays_with_its_entry(self):
        self.assertEqual(
            format_sieve(rule('"chase.com" # cards')),
            rule('"chase.com", # cards', '"*.chase.com"'),
        )

    def test_several_entries_on_one_line_get_twins_inline(self):
        self.assertEqual(
            format_sieve(rule('"a.com", "b.com"')),
            rule('"a.com", "*.a.com", "b.com", "*.b.com"'),
        )

    def test_lists_without_the_directive_are_untouched(self):
        text = rule('"chase.com"', directive="# plain")
        self.assertEqual(format_sieve(text), text)

    def test_an_unformatted_list_is_reported_as_drift(self):
        self.assertEqual(len(format_errors({"middle": rule('"chase.com"')})), 1)


class SubdomainErrorsTest(unittest.TestCase):
    def test_a_valid_list_has_no_errors(self):
        self.assertEqual(subdomain_errors("middle", rule('"chase.com"')), [])

    def test_an_orphan_twin_is_an_error_and_is_not_deleted(self):
        text = rule('"*.chase.com"')
        self.assertEqual(format_sieve(text), text)
        (error,) = subdomain_errors("middle", text)
        self.assertIn("middle:4", error)
        self.assertIn("*.chase.com", error)

    def test_a_top_level_domain_wildcard_is_not_an_orphan(self):
        text = rule('"*.sncf"')
        self.assertEqual(subdomain_errors("middle", text), [])
        self.assertEqual(format_sieve(text), text)

    def test_directive_on_the_wrong_test_is_an_error(self):
        text = 'if anyof (\n  # fastmail-sieve: with-subdomains\n  address :domain :is "from" [\n    "a.com"\n  ]\n) {\n  stop;\n}\n'
        (error,) = subdomain_errors("middle", text)
        self.assertIn("middle:2", error)
        self.assertEqual(format_sieve(text), text)

    def test_a_list_with_anything_but_domains_in_it_is_an_error_and_untouched(self):
        closed_on_the_last_entry = (
            f'if anyof (\n  {DIRECTIVE}\n  address :domain :matches "from" [\n'
            '    "a.com",\n    "b.com"]\n) {\n  fileinto "Bank";\n}\n'
            'if address :is "from" [\n  "x@y.com"\n] {\n  keep;\n}\n'
        )
        for text in (
            closed_on_the_last_entry,
            rule('"a.com", /* my bank */', '"b.com"'),
            rule('"a.com", "b', '.com"'),
        ):
            with self.subTest(text=text):
                self.assertNotIn('"*.', format_sieve(text))
                (error,) = subdomain_errors("middle", text)
                self.assertIn("middle:2", error)
                self.assertIn("`]` on a line of its own", error)

    def test_directive_without_a_test_is_an_error(self):
        (error,) = subdomain_errors("middle", DIRECTIVE + "\n")
        self.assertIn("middle:1", error)
