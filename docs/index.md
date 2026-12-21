# fastmail-sieve

Keep your Fastmail Sieve rules in git, and lint, explain, diff and push them
from the command line. **Unofficial**: not made or supported by Fastmail, and
it uses an undocumented Fastmail API that can change without notice (see
[How it works](how-it-works.md)).

- **Edit rules as files** in three fragments (`rules/top.sieve`,
  `rules/middle.sieve`, `rules/bottom.sieve`), review them in git, and push
  them to Fastmail.
- **`lint`** is the one check: format, syntax (including Fastmail's own Sieve
  extensions such as `jmapquery` and `mailboxid`), variables, and that every
  folder id in your rules still exists with the right name. It ends with
  warnings (overlaps, duplicates, disabled rules). `lint --fix` reformats your
  rules.
- **`explain`** shows your rules and your Fastmail UI rules in plain language,
  the whole script, or its variables.
- **`migrate`** turns your Fastmail UI rules into custom Sieve rules.
- **`push`** shows the diff and asks before it changes anything.

## Install

```sh
uv tool install fastmail-sieve          # or: pipx install fastmail-sieve
uvx fastmail-sieve --help               # or run it without installing
```

Python 3.11 or newer. The command is also installed as `fmsieve`.

HTTPS requests verify certificates against the `certifi` bundle, not the
operating system's store. Behind a proxy that re-signs TLS, point
`REQUESTS_CA_BUNDLE` (or `SSL_CERT_FILE`) at your organisation's CA file.
Reads are retried with backoff when Fastmail is busy or unreachable (HTTP 429
and 5xx, connection errors, and JMAP `serverFail`, `serverUnavailable` and
`rateLimit` errors), `Retry-After` is honoured, and no new retry starts after
90 seconds. A write is retried only when it provably did not happen. The login
is only ever sent to `api.fastmail.com` or one of its regional hosts such as
`phl.api.fastmail.com`.

## Quick start

```sh
mkdir my-sieve && cd my-sieve
fastmail-sieve init              # rules/, variables.toml, .gitignore
fastmail-sieve auth              # store your token and cookie (see Credentials)
fastmail-sieve init --remote     # once: add the managed blocks to Fastmail
fastmail-sieve pull              # bring Fastmail's current blocks into rules/
$EDITOR rules/middle.sieve
fastmail-sieve lint --fix        # reformat, then check everything
fastmail-sieve diff              # what a push would change
fastmail-sieve push              # shows the diff, asks, pushes, verifies
```
