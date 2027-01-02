import keyring
import keyring.backends.null
import keyring.errors
import pytest

from harness import keys, paths


def test_saved_key_is_returned_and_stored_in_the_keychain(fake_keyring):
    keys.save("openai", "sk-saved")
    assert keys.saved("openai") == "sk-saved"
    assert fake_keyring.passwords == {(keys.SERVICE, "openai"): "sk-saved"}


def test_key_is_read_from_the_keychain_after_a_restart():
    keys.save("openai", "sk-saved")
    keys._memory.clear()
    assert keys.get("openai") == "sk-saved"


def test_saved_key_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    keys.save("openai", "sk-saved")
    assert keys.get("openai", "OPENAI_API_KEY") == "sk-saved"
    assert keys.source("openai", "OPENAI_API_KEY") == "saved"


def test_environment_is_used_when_nothing_is_saved(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "  sk-env\n")
    assert keys.get("openai", "OPENAI_API_KEY") == "sk-env"
    assert keys.source("openai", "OPENAI_API_KEY") == "environment"


@pytest.mark.parametrize("env_var", ["", "OPENAI_API_KEY"])
def test_no_key_anywhere(env_var):
    assert keys.get("openai", env_var) == ""
    assert keys.source("openai", env_var) == ""


def test_blank_environment_variable_is_no_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "   ")
    assert keys.source("openai", "OPENAI_API_KEY") == ""


def test_saved_values_are_stripped(fake_keyring):
    keys.save("openai", "  sk-saved \n")
    assert keys.get("openai") == "sk-saved"
    assert fake_keyring.passwords[(keys.SERVICE, "openai")] == "sk-saved"


def test_delete_removes_the_key(fake_keyring):
    keys.save("openai", "sk-saved")
    keys.delete("openai")
    assert keys.get("openai") == ""
    assert fake_keyring.passwords == {}
    keys._memory.clear()
    assert keys.get("openai") == ""


def test_delete_of_a_missing_key_is_quiet():
    keys.delete("openai")
    assert keys.get("openai") == ""


def test_keys_are_not_written_to_the_harness_folder():
    keys.save("openai", "sk-very-secret")
    files = [file for file in paths.home().rglob("*") if file.is_file()]
    assert all("sk-very-secret" not in file.read_text() for file in files)


def test_storage_is_keychain_with_a_working_backend():
    assert keys.storage() == "keychain"


def test_storage_is_memory_with_the_null_backend():
    keyring.set_keyring(keyring.backends.null.Keyring())
    assert keys.storage() == "memory"
    keys.save("openai", "sk-saved")
    assert keys.get("openai") == "sk-saved"


def test_a_failing_keychain_keeps_the_key_in_memory(fake_keyring, monkeypatch):
    def fail(*args):
        raise keyring.errors.KeyringError("locked")

    for method in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(fake_keyring, method, fail)
    assert keys.get("openai") == ""
    keys.save("openai", "sk-saved")
    assert keys.get("openai") == "sk-saved"
    keys.delete("openai")
    assert keys.get("openai") == ""


def test_keychain_is_asked_again_after_a_temporary_failure(fake_keyring, monkeypatch):
    fake_keyring.set_password(keys.SERVICE, "openai", "sk-saved")
    with monkeypatch.context() as locked:
        def fail(*args):
            raise keyring.errors.KeyringLocked("locked")

        locked.setattr(fake_keyring, "get_password", fail)
        assert keys.get("openai") == ""
    assert keys.get("openai") == "sk-saved"


def test_storage_reports_memory_after_the_keychain_refuses_a_key(fake_keyring, monkeypatch):
    def fail(*args):
        raise keyring.errors.PasswordSetError("refused")

    monkeypatch.setattr(fake_keyring, "set_password", fail)
    assert keys.storage() == "keychain"
    keys.save("openai", "sk-saved")
    assert keys.storage() == "memory"
    assert keys.get("openai") == "sk-saved"
