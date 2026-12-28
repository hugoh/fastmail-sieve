# Credentials

`fastmail-sieve` needs the **browser session token and cookie** of a logged-in
Fastmail session. Fastmail has no Sieve scope for API tokens, so a normal API
token cannot read or write the script (it is enough for folder lookups, see
below).

!!! danger "The token and cookie are a full web session"
    Whoever has both can act as
    you in Fastmail: read, send and delete mail, change filters (including
    forwarding rules) and create API tokens. Treat them like your password.
    Logging out of that session in Fastmail revokes them. How long a pair
    lasts is not documented by Fastmail.

## Getting them

1. In a browser signed in to Fastmail, open Settings > Filters & Rules > Edit
   custom Sieve code, and open the developer tools on the Network tab.
2. Edit anything in the Sieve box and click Save. Then cancel the edit: do not
   keep it.
3. Find the request that appears (a POST to `api.fastmail.com`).
4. Either right-click it and choose Copy > Copy as cURL, then run
   `pbpaste | fastmail-sieve auth --stdin` (the command is read from standard
   input, so nothing secret lands in your shell history), or copy the value
   after `Authorization: Bearer` (it starts with `fma1-`) and the `Cookie`
   header and run `fastmail-sieve auth` to paste them into two hidden prompts.

`auth` checks the pair against Fastmail and stores it in the keychain (service
`fastmail-sieve`). Run it again when commands fail with HTTP 401.
`auth clear` removes what it stored (credentials in the environment or from a
helper command are not touched, and the Fastmail session stays valid until you
log out in Fastmail). `auth status` also names the keychain backend and warns
if it keeps credentials in a file (`keyrings.alt`) instead of the OS keychain.

## Where credentials are read from

In this order, the first that has them wins:

| Source | How |
|--------|-----|
| Environment | `FASTMAIL_SIEVE_TOKEN` and `FASTMAIL_SIEVE_COOKIE` |
| Helper command | `FASTMAIL_SIEVE_CREDENTIAL_COMMAND` prints JSON on stdout |
| Keychain | what `fastmail-sieve auth` stored |

The helper command lets a secret manager supply the pair so that nothing is
stored by this tool. It is run without a shell (use `sh -c '...'` for a
pipeline) and must print `{"token": "fma1-…", "cookie": "…"}`, optionally with
`"api_token"`. For example, `FASTMAIL_SIEVE_CREDENTIAL_COMMAND='op read
op://Private/fastmail-sieve/json'`. It is read from your environment only,
never from a file in the repository. Because it is run for you, whoever can set
that variable can run code as you: treat it like `PATH`.

**Optional API token for folder lookups.** A read-only Fastmail API token
(Settings > Privacy & Security > Connected apps & API tokens, Email scope) in
`FASTMAIL_API_TOKEN` is used for `folders` and the folder checks in `lint`
instead of the session pair. It cannot read or write the script. The order
above still applies: an API token from the helper command is not looked for when
the environment already has the session pair.

There is no command-line option for a token or cookie, because arguments show
up in `ps` and in shell history. Secrets are never printed: `doctor` and error
messages name sources and tiers, not values. Without a keychain (headless
Linux, CI) use environment variables or the helper command. `lint --offline`
needs no credentials at all, so run that in CI; pushing from CI is not
recommended.

`fastmail-sieve auth status` shows, without contacting Fastmail, each source in
the order it is tried (environment, helper command, keychain), what it provides
and whether it is complete, and which credentials each kind of command would
use: the script needs the session pair, while `folders` takes the first source
that has either and prefers its API token.
It never prints a value, and it reports a failing helper command or a missing
keychain as a state instead of stopping.

`fastmail-sieve doctor` checks the project files, the credentials, what
Fastmail lets them do (folders, the script, managed blocks) and whether
Fastmail advertises an official Sieve API, and says what to fix.
