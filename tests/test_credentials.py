import json
import subprocess
import unittest
from unittest import mock

from fastmail_sieve.fastmail.credentials import (
    KEYCHAIN_SERVICE,
    LEGACY_KEYCHAIN_SERVICE,
    LazySources,
    delete_keychain,
    gather,
    keychain_backend,
    load_credentials,
    pick,
    read_keychain,
    store_keychain,
)

SESSION_ENV = {
    "FASTMAIL_SIEVE_TOKEN": "fma1-env",
    "FASTMAIL_SIEVE_COOKIE": "__Http-s_e=1",
}
KEYCHAIN = {"username": "me@example.com", "token": "fma1-key", "cookie": "__Http-s_k=2"}


def keychain(values=KEYCHAIN):
    return lambda: values


def command_result(payload, returncode=0):
    return mock.Mock(
        return_value=subprocess.CompletedProcess(
            [], returncode, json.dumps(payload), None
        )
    )


class PasswordDeleteError(Exception):
    pass


def fake_keyring(stored=None, backend=None):
    """A keyring module with these (service, field) entries and this backend."""
    stored = dict(stored or {})
    keyring = mock.Mock()
    keyring.errors.PasswordDeleteError = PasswordDeleteError

    def delete(service, field):
        if (service, field) not in stored:
            raise PasswordDeleteError(field)
        del stored[(service, field)]

    keyring.delete_password.side_effect = delete
    keyring.stored = stored
    if backend is not None:
        keyring.get_keyring.return_value = backend
    return keyring


def backend_of(module, name="Keyring"):
    return type(name, (), {"__module__": module})()


class DeleteKeychainTest(unittest.TestCase):
    def delete(self, keyring):
        modules = {"keyring": keyring, "keyring.errors": keyring.errors}
        with mock.patch.dict("sys.modules", modules):
            return delete_keychain()

    def test_removes_every_field_under_both_names(self):
        stored = {
            (service, field): "x"
            for service in (KEYCHAIN_SERVICE, LEGACY_KEYCHAIN_SERVICE)
            for field in ("username", "token", "cookie")
        }
        keyring = fake_keyring(stored)
        self.assertEqual(self.delete(keyring), 6)
        self.assertEqual(keyring.stored, {})

    def test_nothing_stored_is_not_an_error(self):
        self.assertEqual(self.delete(fake_keyring()), 0)

    def test_a_half_stored_pair_is_cleared_too(self):
        keyring = fake_keyring({(KEYCHAIN_SERVICE, "token"): "x"})
        self.assertEqual(self.delete(keyring), 1)

    def test_no_usable_keychain_says_so(self):
        keyring = fake_keyring()
        keyring.delete_password.side_effect = RuntimeError("no backend")
        with self.assertRaisesRegex(RuntimeError, "no usable keychain"):
            self.delete(keyring)


class KeychainBackendTest(unittest.TestCase):
    def backend(self, module):
        keyring = fake_keyring(backend=backend_of(module))
        with mock.patch.dict("sys.modules", {"keyring": keyring}):
            return keychain_backend()

    def test_an_os_keychain_is_secure(self):
        name, kind = self.backend("keyring.backends.macOS")
        self.assertEqual((name, kind), ("keyring.backends.macOS.Keyring", "secure"))

    def test_the_fail_backend_means_no_keychain(self):
        self.assertEqual(self.backend("keyring.backends.fail")[1], "none")

    def test_keyrings_alt_stores_in_files(self):
        self.assertEqual(self.backend("keyrings.alt.file")[1], "file")

    def test_a_broken_keyring_is_reported_as_none(self):
        keyring = fake_keyring()
        keyring.get_keyring.side_effect = RuntimeError("boom")
        with mock.patch.dict("sys.modules", {"keyring": keyring}):
            self.assertEqual(keychain_backend(), (None, "none"))


class KeychainNameTest(unittest.TestCase):
    def fake_keyring(self, stored):
        keyring = mock.Mock()
        keyring.get_password.side_effect = lambda service, field: stored.get(
            service, {}
        ).get(field)
        return keyring

    def read(self, stored):
        keyring = self.fake_keyring(stored)
        with mock.patch.dict("sys.modules", {"keyring": keyring}):
            return read_keychain(), keyring

    def test_the_tools_own_name_is_used(self):
        self.assertEqual(KEYCHAIN_SERVICE, "fastmail-sieve")

    def test_values_under_the_old_name_are_still_read(self):
        found, _ = self.read({LEGACY_KEYCHAIN_SERVICE: KEYCHAIN})
        self.assertEqual(found, KEYCHAIN)

    def test_the_new_name_wins_over_the_old_one(self):
        newer = {**KEYCHAIN, "token": "fma1-new"}
        found, _ = self.read(
            {KEYCHAIN_SERVICE: newer, LEGACY_KEYCHAIN_SERVICE: KEYCHAIN}
        )
        self.assertEqual(found["token"], "fma1-new")

    def test_the_old_name_is_not_read_when_the_new_one_has_the_login(self):
        _, keyring = self.read(
            {KEYCHAIN_SERVICE: KEYCHAIN, LEGACY_KEYCHAIN_SERVICE: KEYCHAIN}
        )
        services = {call.args[0] for call in keyring.get_password.call_args_list}
        self.assertEqual(services, {KEYCHAIN_SERVICE})

    def test_new_logins_are_stored_under_the_new_name(self):
        keyring = mock.Mock()
        with mock.patch.dict("sys.modules", {"keyring": keyring}):
            store_keychain("me", "t", "c")
        services = {call.args[0] for call in keyring.set_password.call_args_list}
        self.assertEqual(services, {KEYCHAIN_SERVICE})


class GatherTest(unittest.TestCase):
    def test_environment_session_credentials(self):
        [(source, found)] = gather(environ=SESSION_ENV, keychain=keychain(None))
        self.assertEqual(source, "environment")
        self.assertEqual(
            (found["session"]["token"], found["session"]["cookie"]),
            ("fma1-env", "__Http-s_e=1"),
        )
        self.assertIsNone(found["api"])

    def test_surrounding_whitespace_is_dropped_from_every_value(self):
        env = {
            "FASTMAIL_SIEVE_TOKEN": " fma1-env\n",
            "FASTMAIL_SIEVE_COOKIE": " __Http-s_e=1\n",
            "FASTMAIL_API_TOKEN": "api-1\n",
        }
        ((_, found),) = gather(environ=env, keychain=keychain(None))
        self.assertEqual(
            (found["session"]["token"], found["session"]["cookie"]),
            ("fma1-env", "__Http-s_e=1"),
        )
        self.assertEqual(found["api"]["token"], "api-1")

    def test_an_api_token_is_its_own_tier(self):
        [(source, found)] = gather(
            environ={"FASTMAIL_API_TOKEN": "api-1"}, keychain=keychain(None)
        )
        self.assertEqual(
            (source, found["api"]["token"], found["api"]["cookie"]),
            ("environment", "api-1", None),
        )
        self.assertIsNone(found["session"])

    def test_a_token_without_a_cookie_is_not_a_session(self):
        self.assertEqual(
            gather(environ={"FASTMAIL_SIEVE_TOKEN": "t"}, keychain=keychain(None)), []
        )

    def test_the_keychain_is_a_source(self):
        [(source, found)] = gather(environ={}, keychain=keychain())
        self.assertEqual((source, found["session"]["token"]), ("keychain", "fma1-key"))

    def test_a_missing_keychain_backend_is_not_an_error(self):
        self.assertEqual(gather(environ={}, keychain=keychain(None)), [])

    def test_the_command_prints_json(self):
        run = command_result(
            {"token": "fma1-cmd", "cookie": "c=1", "api_token": "api-cmd"}
        )
        [(source, found)] = gather(
            environ={"FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "op read-fastmail"},
            keychain=keychain(None),
            run=run,
        )
        self.assertEqual(source, "credential command")
        self.assertEqual(
            (found["session"]["token"], found["api"]["token"]), ("fma1-cmd", "api-cmd")
        )
        self.assertEqual(run.call_args.args[0], ["op", "read-fastmail"])
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_a_failing_command_reports_the_exit_code_and_never_its_output(self):
        run = command_result({"token": "fma1-SECRET"}, returncode=3)
        with self.assertRaises(RuntimeError) as raised:
            gather(
                environ={"FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "x"},
                keychain=keychain(None),
                run=run,
            )
        self.assertIn("exit status 3", str(raised.exception))
        self.assertNotIn("SECRET", str(raised.exception))

    def test_invalid_command_output_is_reported_without_echoing_it(self):
        run = mock.Mock(
            return_value=subprocess.CompletedProcess(
                [], 0, "fma1-SECRET not json", None
            )
        )
        with self.assertRaises(RuntimeError) as raised:
            gather(
                environ={"FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "x"},
                keychain=keychain(None),
                run=run,
            )
        self.assertIn("JSON", str(raised.exception))
        self.assertNotIn("SECRET", str(raised.exception))

    def test_a_missing_executable_is_reported(self):
        run = mock.Mock(side_effect=FileNotFoundError("nope"))
        with self.assertRaisesRegex(RuntimeError, "could not be run"):
            gather(
                environ={"FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "x"},
                keychain=keychain(None),
                run=run,
            )

    def test_sources_come_in_precedence_order(self):
        run = command_result({"token": "t", "cookie": "c"})
        sources = gather(
            environ={**SESSION_ENV, "FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "x"},
            keychain=keychain(),
            run=run,
        )
        self.assertEqual(
            [name for name, _ in sources],
            ["environment", "credential command", "keychain"],
        )


class PickTest(unittest.TestCase):
    def sources(self, **env):
        return gather(environ=env, keychain=keychain())

    def test_the_script_needs_the_session_pair(self):
        self.assertEqual(
            pick(self.sources(**SESSION_ENV), session_required=True)["token"],
            "fma1-env",
        )

    def test_the_environment_beats_the_keychain(self):
        self.assertEqual(pick(self.sources(**SESSION_ENV))["source"], "environment")

    def test_folders_prefer_an_api_token_over_the_session(self):
        chosen = pick(
            self.sources(**SESSION_ENV, FASTMAIL_API_TOKEN="api-1"),
            session_required=False,
        )
        self.assertEqual((chosen["token"], chosen["kind"]), ("api-1", "api"))

    def test_folders_fall_back_to_the_session(self):
        chosen = pick(self.sources(), session_required=False)
        self.assertEqual(
            (chosen["token"], chosen["kind"], chosen["source"]),
            ("fma1-key", "session", "keychain"),
        )

    def test_an_api_token_alone_cannot_do_the_script(self):
        with self.assertRaisesRegex(
            RuntimeError, r"API token cannot.*Sieve script.*fastmail-sieve auth"
        ):
            pick(
                gather(environ={"FASTMAIL_API_TOKEN": "api-1"}, keychain=keychain(None))
            )

    def test_nothing_found_lists_every_way_to_provide_credentials(self):
        with self.assertRaises(RuntimeError) as raised:
            pick([])
        message = str(raised.exception)
        for needle in (
            "fastmail-sieve auth",
            "FASTMAIL_SIEVE_TOKEN",
            "FASTMAIL_SIEVE_COOKIE",
            "FASTMAIL_SIEVE_CREDENTIAL_COMMAND",
        ):
            self.assertIn(needle, message)
        self.assertNotIn("FASTMAIL_API_TOKEN", message)

    def test_nothing_found_for_folders_also_mentions_the_api_token(self):
        with self.assertRaisesRegex(RuntimeError, "FASTMAIL_API_TOKEN"):
            pick([], session_required=False)

    def test_the_picked_credentials_carry_no_stray_fields(self):
        chosen = pick(self.sources(**SESSION_ENV))
        self.assertEqual(set(chosen), {"token", "cookie", "username", "source", "kind"})


class LazySourcesTest(unittest.TestCase):
    ENV_AND_STALE_HELPER = {**SESSION_ENV, "FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "false"}

    def test_a_working_environment_never_touches_the_helper_or_the_keychain(self):
        run = mock.Mock()
        read = mock.Mock(return_value=KEYCHAIN)
        sources = LazySources(environ=self.ENV_AND_STALE_HELPER, keychain=read, run=run)
        self.assertEqual(pick(sources)["source"], "environment")
        run.assert_not_called()
        read.assert_not_called()

    def test_a_stale_helper_command_does_not_break_a_run_that_has_the_login(self):
        failing = command_result({"token": "x"}, returncode=1)
        sources = LazySources(
            environ=self.ENV_AND_STALE_HELPER, keychain=keychain(None), run=failing
        )
        self.assertEqual(pick(sources)["token"], "fma1-env")

    def test_later_sources_are_read_only_when_the_earlier_ones_have_nothing(self):
        read = mock.Mock(return_value=KEYCHAIN)
        self.assertEqual(
            pick(LazySources(environ={}, keychain=read))["source"], "keychain"
        )
        read.assert_called_once()

    def test_what_was_read_is_remembered_across_picks(self):
        read = mock.Mock(return_value=KEYCHAIN)
        sources = LazySources(environ={}, keychain=read)
        pick(sources)
        pick(sources, session_required=False)
        list(sources)
        read.assert_called_once()

    def test_folders_prefer_an_api_token_so_a_later_source_may_be_needed(self):
        run = command_result({"api_token": "api-cmd"})
        sources = LazySources(
            environ={**SESSION_ENV, "FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "helper"},
            keychain=keychain(None),
            run=run,
        )
        chosen = pick(sources, session_required=False)
        self.assertEqual(
            (chosen["kind"], chosen["source"]), ("api", "credential command")
        )
        run.assert_called_once()

    def test_a_failing_helper_is_still_an_error_when_it_is_reached(self):
        failing = command_result({}, returncode=3)
        sources = LazySources(
            environ={"FASTMAIL_SIEVE_CREDENTIAL_COMMAND": "helper"},
            keychain=keychain(KEYCHAIN),
            run=failing,
        )
        with self.assertRaisesRegex(RuntimeError, "exit status 3"):
            pick(sources)


class LoadCredentialsTest(unittest.TestCase):
    def test_reads_environment_then_keychain(self):
        with mock.patch(
            "fastmail_sieve.fastmail.credentials.read_keychain", return_value=KEYCHAIN
        ):
            self.assertEqual(
                load_credentials(environ=SESSION_ENV)["source"], "environment"
            )
            self.assertEqual(load_credentials(environ={})["source"], "keychain")


if __name__ == "__main__":
    unittest.main()
