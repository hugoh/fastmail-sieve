# Relationship to Fastmail-Sieve-Sync

[Fastmail-Sieve-Sync](https://github.com/fuyu0425/Fastmail-Sieve-Sync) (MIT,
by Yu-Fu Fu) keeps the managed blocks of your Fastmail Sieve script in sync
with a file. It is where this project learned that the private `SieveBlocks`
methods exist and what they carry, and it defined the `Managed by Sieve Sync`
markers around the managed blocks.

**What this project takes from it.** The approach (read and write the script
through `SieveBlocks`), the idea of marking the managed blocks, and the way the
blocks are handled. That part is reimplemented in this project's own code,
written from reading Sieve-Sync's source; no source file was copied verbatim.
Its license and copyright notice are reproduced in [`NOTICE`](https://github.com/hugoh/fastmail-sieve/blob/main/NOTICE).

**Why a separate tool rather than a dependency or a fork.**

- Sieve-Sync is a command-line tool, not a library, and it is not published on
  PyPI. A package on PyPI cannot depend on a git URL, so depending on it meant
  running it as a subprocess: a temporary config file holding your token, its
  debug output to parse, and a scratch file for the script.
- The checks and the diff here need the script's parts in memory, and
  `push` verifies the result with a fresh read.
- The scope is wider than syncing: lint, explain, migrate and folder
  validation.

**If you only need to sync a file**, Sieve-Sync is smaller and may be all you
need. A script that Sieve-Sync manages keeps its markers here, so you can
switch to this tool and back. A script prepared by this tool has its own
markers, which Sieve-Sync does not recognise, so do not run both tools on the
same script. This project is not affiliated with Sieve-Sync or its author.

## Credits and license

Sieve parsing uses [sievelib](https://github.com/tonioo/sievelib). The session
and method-call flow is standard JMAP
([RFC 8620](https://www.rfc-editor.org/rfc/rfc8620)). See the
section above and
[`NOTICE`](https://github.com/hugoh/fastmail-sieve/blob/main/NOTICE) for
Sieve-Sync.

MIT, see `LICENSE` and `NOTICE` in the repository. "Fastmail" is a
trademark of its owner; this
project is not affiliated with or endorsed by Fastmail.
