import socket
import sys
from pathlib import Path

import keyring
import keyring.backend
import keyring.errors
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness import keys  # noqa: E402

_REAL_CONNECT = socket.socket.connect

KEY_VARIABLES = (
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY",
    "OPENROUTER_API_KEY", "MISTRAL_API_KEY", "CEREBRAS_API_KEY",
)


class FakeKeyring(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.passwords = {}

    def get_password(self, service, username):
        return self.passwords.get((service, username))

    def set_password(self, service, username, password):
        self.passwords[(service, username)] = password

    def delete_password(self, service, username):
        if self.passwords.pop((service, username), None) is None:
            raise keyring.errors.PasswordDeleteError("not stored")


@pytest.fixture(autouse=True)
def fake_keyring(tmp_path, monkeypatch):
    """Isolate every test from real data, keys, keychain and network."""
    monkeypatch.setenv("HARNESS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HARNESS_SKILLS", str(tmp_path / "skills"))
    monkeypatch.setenv("HARNESS_AGENTS", str(tmp_path / "agents"))
    for variable in KEY_VARIABLES:
        monkeypatch.delenv(variable, raising=False)

    def no_network(*args, **kwargs):
        raise AssertionError("A test tried to open a network connection.")

    monkeypatch.setattr(socket.socket, "connect", no_network)

    previous = keyring.get_keyring()
    backend = FakeKeyring()
    keyring.set_keyring(backend)
    keys._memory.clear()
    monkeypatch.setattr(keys, "_keychain_failed", False)
    yield backend
    keys._memory.clear()
    keyring.set_keyring(previous)


@pytest.fixture
def model_server(monkeypatch):
    """A scripted model server on this computer, set up as the connection "mock".

    Lets a test run the real agent loop without a model or a key. Connections to
    this computer are allowed for the test; anything else is still refused.
    """
    from fake_model_server import FakeModelServer

    import ui
    from harness import models

    def this_computer_only(sock, address, *args):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"A test tried to connect to {host}.")
        return _REAL_CONNECT(sock, address, *args)

    monkeypatch.setattr(socket.socket, "connect", this_computer_only)
    server = FakeModelServer()
    models.add_custom("Mock", server.url, False)
    ui._models.clear()
    yield server
    server.close()
    ui._models.clear()
