# fastmail-sieve

Keep your Fastmail Sieve rules in git, and lint, explain, diff and push them
from the command line. **Unofficial**: not made or supported by Fastmail, and
it uses an undocumented Fastmail API that can change without notice (see
[How it works](https://fastmail-sieve.larve.net/how-it-works/)).

- **Edit rules as files** in three fragments (`rules/top.sieve`,
  `rules/middle.sieve`, `rules/bottom.sieve`), review them in git, and push
  them to Fastmail. A long fragment can be
  [split into several files](https://fastmail-sieve.larve.net/writing-rules/#splitting-a-long-file).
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

Run `fastmail-sieve COMMAND --help` for the options of each command.

## Commands

| Command | Does |
|---------|------|
| `init` | Create `rules/`, `variables.toml` and a `.gitignore` line; `--remote` also adds the managed blocks to Fastmail's script |
| `auth` | Check the token and cookie against Fastmail and store them in the keychain |
| `doctor` | Check the project files, the credentials and what Fastmail lets them do |
| `pull` | Overwrite the three fragments with Fastmail's managed blocks |
| `push` | Check everything, show the diff, ask, push, then verify |
| `diff` | Show what a push would change |
| `assemble` | Print the full script (Fastmail's parts plus your fragments) |
| `lint` | The one check: format, syntax, markers, variables, folder ids and names, then warnings |
| `explain [TOPIC]` | Your rules and UI rules in plain language, the whole script, or its variables |
| `migrate` | Print custom rules equivalent to your enabled Fastmail UI rules |
| `folders` | List Fastmail folders and their ids |

## Documentation

The full documentation is at <https://fastmail-sieve.larve.net/>:

- [How it works](https://fastmail-sieve.larve.net/how-it-works/): the managed blocks, the private API and its risks
- [Commands](https://fastmail-sieve.larve.net/commands/): every command, local and live views, CI use
- [Credentials](https://fastmail-sieve.larve.net/credentials/): getting the session token and cookie, and keeping them safe
- [Writing rules](https://fastmail-sieve.larve.net/writing-rules/): folder ids, `with-subdomains` lists, calendar invites
- [Reading `explain`](https://fastmail-sieve.larve.net/explain/)
- [Migrating UI rules](https://fastmail-sieve.larve.net/migrating/)
- [Relationship to Fastmail-Sieve-Sync](https://fastmail-sieve.larve.net/sieve-sync/)

## Development

```sh
uv sync --all-extras
uv run python -m unittest discover -s tests -t .
mise run lint            # every check, via hk
mise run package-check   # build, twine check, install the wheel in a clean env
```

Versions come from git tags (`hatch-vcs`), and releases are published to PyPI
by trusted publishing from CI. The Python is a library of small modules under
`src/fastmail_sieve/` with one small module per command in `commands/`;
library code never prints or exits.

## Relationship to Fastmail-Sieve-Sync

[Fastmail-Sieve-Sync](https://github.com/fuyu0425/Fastmail-Sieve-Sync) (MIT,
by Yu-Fu Fu) is where this project learned that the private `SieveBlocks`
methods exist and what they carry, and it defined the `Managed by Sieve Sync`
markers. This project reimplements that approach in its own code; its license
and copyright notice are reproduced in [`NOTICE`](NOTICE). This project is not
affiliated with Sieve-Sync or its author. The
[full comparison](https://fastmail-sieve.larve.net/sieve-sync/) says when to use which.

## License

MIT, see `LICENSE` and `NOTICE`. "Fastmail" is a trademark of its owner; this
project is not affiliated with or endorsed by Fastmail.
