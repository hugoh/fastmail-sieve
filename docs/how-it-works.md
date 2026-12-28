# How it works

Fastmail builds your Sieve script from several parts: its own generated code
(spam, blocked senders, your Settings > Filters & Rules), and three places
for your own code that run before and after those parts. `fastmail-sieve`
reads the whole script, shows you all of it, and only ever writes those three
blocks, which are your three fragment files (or directories of files, see
[Splitting a long file](writing-rules.md#splitting-a-long-file)).

Each block is wrapped in a pair of marker comments, which must stay where they
are:

```text
#### Managed by fastmail-sieve: start ####
#### Managed by fastmail-sieve: end ####
```

`init --remote` adds them to a script that has none. A script that was
managed with [Fastmail-Sieve-Sync](sieve-sync.md)
already has its `Managed by Sieve Sync Start` and `End` markers; those are
recognised too and left as they are.
`init --remote --convert-markers` replaces them with this tool's own markers,
after asking: your rules are untouched, but Sieve-Sync no longer recognises the
blocks, so it is a one-way step.

Fastmail has no official API for this. The tool calls the private
`SieveBlocks/get` and `SieveBlocks/set` JMAP methods that Fastmail's own
Sieve editor uses, with the token and cookie of a logged-in web session (see
[Credentials](credentials.md)). **That can break at any time** and carries the
risks described there. `fastmail-sieve doctor` tells you what works for your
account, and whether Fastmail now advertises an official Sieve API (RFC 9661)
that this tool could use instead.

Fastmail's [API Terms of Service](https://www.fastmail.com/policies/api-terms-of-service/)
list "use any unpublished APIs" among the prohibited uses. `SieveBlocks` is
unpublished. It is not clear whether that clause covers a personal tool that
only works on your own account, and this project is not a lawyer: read the
terms and decide for yourself before you use it.
