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

When a fragment gets long, move parts of it to other files in `rules/` and
include them with Sieve's own `include` statement
([RFC 6609](https://www.rfc-editor.org/rfc/rfc6609)). `include "money";` stands
for `rules/money.sieve`:

```sieve
# rules/middle.sieve
include "security";
include "money";

if not string :is "${stop}" "Y" {
  include "catch-all";
}
```

Fastmail has no `include`, so `fastmail-sieve` puts the content of each file in
its place when it assembles the script. That makes a few things different from a
server that supports it:

- Variables are shared: an included file sees and changes the same variables as
  the file that includes it. The RFC keeps them apart unless they are declared
  `global`; here `global` and `return` are not supported, and no
  `require "include"` is needed.
- Write each `include` on a line of its own. `:personal` is accepted and is the
  default; `:global`, `:once` and `:optional` are refused.
- A file can only be included once in the whole project, so that `pull` knows
  where its rules go. Included files can include others.

Each file must be valid on its own: an `if`/`elsif` chain cannot continue in
another file. Names use letters, digits, `.`, `_` and `-`, without the `.sieve`.
`lint` warns about a file in `rules/` that nothing includes, because its rules
never run.

In Fastmail's script each included file sits between two comments:

```text
#### Managed by fastmail-sieve: include "money"; ####
#### Managed by fastmail-sieve: include end: "money" ####
```

`pull` uses them to put the rules back into the right files, so leave them where
they are if you edit the script in Fastmail. If they are missing or damaged,
`pull` stops and changes nothing. After splitting a file, `push` before you
`pull`. `pull` also deletes a file you include but Fastmail's script does not. It
lists the file and asks first.

### Moving from a directory of files

Version 0.5 read a fragment from a directory such as `rules/middle/*.sieve`. That
is gone. Move the files to `rules/`, write a `rules/middle.sieve` that includes
them in the order they ran, then `push` before you `pull`. The rules stay the
same; only the comments around them change.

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
