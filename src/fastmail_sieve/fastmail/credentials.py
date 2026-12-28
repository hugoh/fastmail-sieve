import json
import os
import shlex
import subprocess
from dataclasses import dataclass

KEYCHAIN_SERVICE = "fastmail-sieve"
LEGACY_KEYCHAIN_SERVICE = "fastmail-sieve-rules"
CREDENTIAL_FIELDS = ("username", "token", "cookie")
ENV_TOKEN = "FASTMAIL_SIEVE_TOKEN"
ENV_COOKIE = "FASTMAIL_SIEVE_COOKIE"
ENV_API_TOKEN = "FASTMAIL_API_TOKEN"
ENV_COMMAND = "FASTMAIL_SIEVE_CREDENTIAL_COMMAND"
COMMAND_TIMEOUT_SECONDS = 60
TIER_LABELS = {"session": "session token + cookie", "api": "API token"}


def read_keychain():
    """The stored values, or None where there is no usable keychain (headless Linux, CI)."""
    try:
        import keyring

        for service in (KEYCHAIN_SERVICE, LEGACY_KEYCHAIN_SERVICE):
            values = {f: keyring.get_password(service, f) for f in CREDENTIAL_FIELDS}
            if any(values.values()):
                return values
        return values
    except Exception:
        return None


def delete_keychain():
    """Remove what `auth` stored, under the current and the old service name;
    return how many entries there were. Nothing stored is not an error."""
    try:
        import keyring
        import keyring.errors

        removed = 0
        for service in (KEYCHAIN_SERVICE, LEGACY_KEYCHAIN_SERVICE):
            for field in CREDENTIAL_FIELDS:
                try:
                    keyring.delete_password(service, field)
                    removed += 1
                except keyring.errors.PasswordDeleteError:
                    pass
        return removed
    except Exception as error:
        raise RuntimeError(
            f"There is no usable keychain here ({type(error).__name__}): "
            "nothing was removed"
        ) from error


def keychain_backend():
    """(name, kind) of the keyring backend in use. kind is "secure" (an OS
    keychain), "file" (keyrings.alt: credentials kept in a file) or "none"."""
    try:
        import keyring

        backend = type(keyring.get_keyring())
    except Exception:
        return None, "none"
    name = f"{backend.__module__}.{backend.__qualname__}"
    if backend.__module__.startswith("keyring.backends.fail"):
        return name, "none"
    if backend.__module__.startswith("keyrings.alt"):
        return name, "file"
    return name, "secure"


def store_keychain(username, token, cookie):
    try:
        import keyring

        for field, value in zip(
            CREDENTIAL_FIELDS, (username, token, cookie), strict=True
        ):
            keyring.set_password(KEYCHAIN_SERVICE, field, value)
    except Exception as error:
        raise RuntimeError(
            "Fastmail accepted the credentials, but nothing was stored: there is no usable "
            f"keychain here ({type(error).__name__}). Set {ENV_TOKEN} and {ENV_COOKIE}, "
            f"or {ENV_COMMAND}, instead."
        ) from error


def _trimmed(value):
    return value.strip() if isinstance(value, str) else value


def _session(token, cookie, username=None):
    token, cookie = _trimmed(token), _trimmed(cookie)
    if not (token and cookie):
        return None
    return {"token": token, "cookie": cookie, "username": username}


def _api(token):
    token = _trimmed(token)
    return {"token": token, "cookie": None, "username": None} if token else None


def _found(session, api):
    return {"session": session, "api": api} if session or api else None


def _from_environment(environ):
    return _found(
        _session(environ.get(ENV_TOKEN), environ.get(ENV_COOKIE)),
        _api(environ.get(ENV_API_TOKEN)),
    )


def _from_command(command, run):
    try:
        completed = run(
            shlex.split(command),
            stdout=subprocess.PIPE,
            text=True,
            timeout=COMMAND_TIMEOUT_SECONDS,
        )
    except (FileNotFoundError, PermissionError) as error:
        raise RuntimeError(
            f"The credential command could not be run: {error.strerror or 'not executable'}"
        ) from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(
            f"The credential command did not finish within {COMMAND_TIMEOUT_SECONDS} seconds"
        ) from error
    if completed.returncode != 0:
        raise RuntimeError(
            f"The credential command failed with exit status {completed.returncode}"
        )
    try:
        data = json.loads(completed.stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise RuntimeError(
            'The credential command must print JSON such as {"token": "...", "cookie": "..."}'
        )
    return _found(
        _session(data.get("token"), data.get("cookie"), data.get("username")),
        _api(data.get("api_token")),
    )


def _from_keychain(read):
    values = read()
    if not values:
        return None
    return _found(
        _session(values.get("token"), values.get("cookie"), values.get("username")),
        None,
    )


def _sources(environ, keychain, run):
    """Where credentials may come from, in precedence order, read lazily."""
    yield "environment", _from_environment(environ)
    command = environ.get(ENV_COMMAND)
    if command:
        yield "credential command", _from_command(command, run)
    yield "keychain", _from_keychain(keychain)


def gather(environ=None, keychain=None, run=subprocess.run):
    """Every source that has credentials, as (source, {"session": ..., "api": ...})."""
    environ = os.environ if environ is None else environ
    keychain = keychain or read_keychain
    return [(name, found) for name, found in _sources(environ, keychain, run) if found]


class LazySources:
    """Sources with credentials, read one at a time and remembered. A later source
    (a helper command, the keychain) is touched only if the earlier ones did not
    have what was asked for, so a stale helper cannot break a run that has its
    login in the environment."""

    def __init__(self, environ=None, keychain=None, run=subprocess.run):
        environ = os.environ if environ is None else environ
        keychain = keychain or read_keychain
        self._found = (
            (name, found) for name, found in _sources(environ, keychain, run) if found
        )
        self._seen = []

    def __iter__(self):
        index = 0
        while True:
            if index == len(self._seen):
                following = next(self._found, None)
                if following is None:
                    return
                self._seen.append(following)
            yield self._seen[index]
            index += 1


def _chosen(source, credentials, kind):
    return {**credentials, "source": source, "kind": kind}


def _missing(session_required, have_api_token):
    if session_required and have_api_token:
        return (
            "This needs the browser session token and cookie: a Fastmail API token cannot "
            "read or write the Sieve script. Run `fastmail-sieve auth`, or set "
            f"{ENV_TOKEN} and {ENV_COOKIE}."
        )
    message = (
        "No Fastmail credentials found. Run `fastmail-sieve auth` to store them in the "
        f"keychain, or set {ENV_TOKEN} and {ENV_COOKIE}, or set {ENV_COMMAND} to a "
        "command that prints them as JSON"
    )
    if not session_required:
        message += f" ({ENV_API_TOKEN} also works for folder lookups)"
    return message + "."


def pick(gathered, session_required=True):
    """The credentials to use. The script needs the session pair; a folder lookup
    prefers a scoped API token when there is one."""
    seen = []
    for source, found in gathered:
        seen.append((source, found))
        if session_required and found["session"]:
            return _chosen(source, found["session"], "session")
        if not session_required and found["api"]:
            return _chosen(source, found["api"], "api")
    if not session_required:
        for source, found in seen:
            if found["session"]:
                return _chosen(source, found["session"], "session")
    raise RuntimeError(
        _missing(session_required, any(found["api"] for _, found in seen))
    )


def load_credentials(
    session_required=True, environ=None, keychain=None, run=subprocess.run
):
    return pick(LazySources(environ, keychain, run), session_required)


@dataclass(frozen=True)
class SourceStatus:
    """What one credential source offers, for `auth status`: names and states only,
    with the credentials themselves kept in `found` and never shown."""

    name: str
    state: str
    tiers: tuple = ()
    detail: str = ""
    found: dict | None = None


def _inspect_environment(environ):
    if not any(environ.get(n) for n in (ENV_TOKEN, ENV_COOKIE, ENV_API_TOKEN)):
        return SourceStatus(
            "environment",
            "not set",
            detail=f"set {ENV_TOKEN} and {ENV_COOKIE}, or {ENV_API_TOKEN}",
        )
    missing = [n for n in (ENV_TOKEN, ENV_COOKIE) if not environ.get(n)]
    set_half = next((n for n in (ENV_TOKEN, ENV_COOKIE) if environ.get(n)), None)
    note = f"{set_half} is set but {missing[0]} is missing" if len(missing) == 1 else ""
    found = _found(
        _session(environ.get(ENV_TOKEN), environ.get(ENV_COOKIE)),
        _api(environ.get(ENV_API_TOKEN)),
    )
    if found is None:
        return SourceStatus("environment", "incomplete", detail=note)
    tiers = tuple(kind for kind in ("session", "api") if found[kind])
    provided = [ENV_TOKEN, ENV_COOKIE] if found["session"] else []
    provided += [ENV_API_TOKEN] if found["api"] else []
    detail = ", ".join(provided) + (f"; {note}" if note else "")
    return SourceStatus("environment", "found", tiers, detail, found)


def _inspect_command(environ, run):
    command = environ.get(ENV_COMMAND)
    if not command:
        return SourceStatus(
            "credential command",
            "not set",
            detail=f"set {ENV_COMMAND} to a command that prints JSON",
        )
    try:
        found = _from_command(command, run)
    except RuntimeError as error:
        return SourceStatus("credential command", "failed", detail=str(error))
    if found is None:
        return SourceStatus(
            "credential command",
            "incomplete",
            detail="it printed JSON without a token and cookie, or an api_token",
        )
    tiers = tuple(kind for kind in ("session", "api") if found[kind])
    return SourceStatus("credential command", "found", tiers, "", found)


def _inspect_keychain(read):
    values = read()
    if values is None:
        return SourceStatus(
            "keychain",
            "unavailable",
            detail="no usable keychain backend here: use environment variables "
            "or a credential command",
        )
    session = _session(
        values.get("token"), values.get("cookie"), values.get("username")
    )
    if session:
        user = values.get("username")
        detail = f"stored for {user}" if user else "stored"
        return SourceStatus(
            "keychain", "found", ("session",), detail, _found(session, None)
        )
    if values.get("token") or values.get("cookie"):
        return SourceStatus(
            "keychain",
            "incomplete",
            detail="only part of the pair is stored: run `fastmail-sieve auth`",
        )
    return SourceStatus(
        "keychain", "not set", detail="nothing stored: run `fastmail-sieve auth`"
    )


def inspect_sources(environ=None, keychain=None, run=subprocess.run):
    """Every source, in precedence order, with what it offers. Unlike `gather`, a
    broken source is reported as a state instead of raising."""
    environ = os.environ if environ is None else environ
    keychain = keychain or read_keychain
    return [
        _inspect_environment(environ),
        _inspect_command(environ, run),
        _inspect_keychain(keychain),
    ]
