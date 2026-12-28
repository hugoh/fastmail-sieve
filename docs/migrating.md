# Migrating a UI rule to a custom rule

1. Run `fastmail-sieve migrate` and review the output. It supports UI rules
   that match plain `from` searches and file into one folder, optionally
   skipping the Inbox, pinning and stopping. Anything else is an error
   naming the rule and the reason.
2. Paste the rules into a block of `rules/middle.sieve`, then run
   `fastmail-sieve lint --fix`.
3. `fastmail-sieve diff`, then `fastmail-sieve push`.
4. Disable or delete the UI rule in Fastmail. Until you do, `explain` and
   `lint` flag the overlap.

A search that isn't a plain `from` address or domain (a name such as
`from:"John Smith"`, for example) becomes a `jmapquery` rule that
reuses the UI rule's exact search, so it matches what the UI rule matches. This
is the only way to express a contact-card rule. Short searches are one quoted
line; long ones use a multi-line `text:` block, whose closing `.` must start at
column 0. Only things with no translation (for example a variable other than
skip-inbox, pin or stop, or several folders in one rule) are errors.

Translation differences: `from:x` in a UI rule is a text search (it also
matches display names and substrings), while the custom rule matches the
address exactly (`:domain` for bare domains). Test a sample message in
Fastmail's Sieve tester.
