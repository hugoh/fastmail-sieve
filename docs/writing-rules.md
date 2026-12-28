# Writing rules

## Starting a project

`fastmail-sieve init` creates `rules/top.sieve`, `rules/middle.sieve`,
`rules/bottom.sieve`, `variables.toml` and a `.gitignore` entry, and never
overwrites a file. Run `fastmail-sieve init --remote` once to add the three
managed blocks to Fastmail's script if it has none yet (a one-time write that
keeps any code already there), then `fastmail-sieve pull`. Commands find the
project from any subdirectory, or use `-C DIR`; a parent directory is only
used if you own it and it is not world-writable (so a shared `/tmp` can never
supply rules), otherwise run from the project itself or use `-C`. An optional
`fastmail-sieve.toml` in the project root can set `rules-dir` and
`variables-file`; both must be relative paths that stay inside the project. A rules file that is a
symlink to somewhere outside the project is refused.

## Splitting a long file

When a fragment gets long, keep it as a directory of files instead:
`rules/middle/*.sieve` in place of `rules/middle.sieve` (the same works for
`top` and `bottom`). Fastmail has no `include`, so the files are joined into the
one block, in name order. Number them to make the order clear:

```text
rules/
  top.sieve
  middle/
    10-security.sieve
    20-money.sieve
    90-catch-all.sieve
  bottom.sieve
```

- Each file must be valid on its own: an `if`/`elsif` chain cannot continue in
  the next file. Start each file with its own guard, such as
  `if not string :is "${stop}" "Y" { ... }`.
- Names use letters, digits, `.`, `_` and `-`. Keep either the file or the
  directory, not both. Hidden files and other extensions are ignored.
- In Fastmail's script each file starts with a
  `#### Managed by fastmail-sieve: file 20-money.sieve ####` comment. `pull`
  uses those comments to put the rules back into the right files, so leave them
  where they are if you edit the script in Fastmail. If they are missing,
  `pull` stops and changes nothing. After splitting a file, `push` before you
  `pull`.
- `pull` also deletes a local file that Fastmail's script does not have. It
  lists the file and asks first.

## Folder ids and names

Rules file mail with `fileinto :mailboxid "ID" "name"`. The id is what Fastmail
uses and it survives a folder rename; the name is only a hint, but it has to
be right for `lint` to pass. In Sieve the name is the folder's path with `.`
separators and an `INBOX.` prefix: `INBOX.finance.taxes`, and
`INBOX.Inbox.Shopping` for a folder inside the Inbox. `fastmail-sieve lint --fix`
writes them that way, and `lint` compares them with the live folders. Look ids
up with `fastmail-sieve folders`.

## Domains and their subdomains

Sieve has no "this domain or any subdomain" test short of a regex, and a glob
such as `*chase.com` would also match `notchase.com`. Put this comment above an
`address :domain :matches` list and write each domain once:

```sieve
# fastmail-sieve: with-subdomains
address :domain :matches "from" [
  "chase.com",
  "citi.com"
]
```

`lint --fix` adds a `"*.chase.com"` entry after each plain domain, so Fastmail
gets exact `:matches` globs with no regex to compile. `lint` reports a list that
is missing entries, a `*.domain` entry with no `domain` entry, and the comment
on any other kind of test. The list can only hold quoted domains and `#`
comments, and its closing `]` goes on a line of its own; `lint` reports anything
else and `--fix` leaves that list alone. Lists without the comment are never changed, so use
a separate `address :domain :is` test for a domain that must not match its
subdomains. A `*.tld` entry (such as `"*.sncf"`) is allowed on its own, and a
glob entry with other wildcards is left as it is.

## Calendar invites

A rule can add invites to a calendar other than the default with
`processcalendar :allowpublic :deletecancelled :calendarid "ID";`. `lint` checks
that each id exists and shows the calendar's name. It reads calendars with your
session token.
