"""API keys, one per connection.

A key is looked up in this order: a key saved from the app, then the connection's
environment variable. Saved keys go to the operating system's keychain when there
is one; otherwise they are only kept in memory until the app stops. Keys are never
written to the settings file or to saved chats.
"""

from __future__ import annotations

import os

import keyring
import keyring.errors

SERVICE = "chatbot-harness"

# Keys saved or looked up during this run. Also the only storage when there is no keychain.
_memory: dict[str, str] = {}
# Set when the keychain refused to store a key, so the app can say where keys really are.
_keychain_failed = False


def _keychain_usable() -> bool:
    backend = type(keyring.get_keyring())
    return backend.__module__.split(".")[-1] not in ("fail", "null")


def storage() -> str:
    """Where saved keys end up: "keychain" or "memory"."""
    return "keychain" if _keychain_usable() and not _keychain_failed else "memory"


def saved(connection_id: str) -> str:
    """The key saved from the app for this connection, or an empty string."""
    if connection_id in _memory:
        return _memory[connection_id]
    try:
        value = keyring.get_password(SERVICE, connection_id) or ""
    except keyring.errors.KeyringError:
        return ""  # Not remembered, so a keychain that was only locked is asked again next time.
    _memory[connection_id] = value
    return value


def get(connection_id: str, env_var: str = "") -> str:
    """The key to use for this connection, or an empty string when there is none."""
    return saved(connection_id) or (os.environ.get(env_var, "").strip() if env_var else "")


def source(connection_id: str, env_var: str = "") -> str:
    """Where the key in use comes from: "saved", "environment" or "" when there is none."""
    if saved(connection_id):
        return "saved"
    if env_var and os.environ.get(env_var, "").strip():
        return "environment"
    return ""


def save(connection_id: str, value: str) -> None:
    global _keychain_failed
    value = value.strip()
    _memory[connection_id] = value
    try:
        keyring.set_password(SERVICE, connection_id, value)
        _keychain_failed = False
    except keyring.errors.KeyringError:
        _keychain_failed = True  # The key stays in memory for this run.


def delete(connection_id: str) -> None:
    _memory[connection_id] = ""
    try:
        keyring.delete_password(SERVICE, connection_id)
    except keyring.errors.KeyringError:
        pass  # Nothing was stored, or there is no keychain.
