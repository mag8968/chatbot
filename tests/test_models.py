import pytest
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI

from harness import keys, models, settings
from harness.models import ModelError


@pytest.mark.parametrize(
    "address, expected",
    [
        ("", None),
        ("   ", None),
        ("localhost:11434", "http://localhost:11434/v1"),
        ("http://localhost:11434/", "http://localhost:11434/v1"),
        ("http://localhost:11434/v1/", "http://localhost:11434/v1"),
        ("192.168.1.20:8000", "http://192.168.1.20:8000/v1"),
        ("[::1]:8000", "http://[::1]:8000/v1"),
        ("api.example.com", "https://api.example.com/v1"),
        ("api.example.com/openai/v1", "https://api.example.com/openai/v1"),
        ("https://gateway.example.com/llm", "https://gateway.example.com/llm"),
        ("ftp://example", None),
        ("http://", None),
        ("[::1", None),
    ],
)
def test_resolve_server_address(address, expected):
    assert models.resolve_server_address(address) == expected


@pytest.mark.parametrize("address", ["localhost:abc", "localhost:999999"])
def test_address_with_a_bad_port_is_refused(address):
    assert models.resolve_server_address(address) is None


def test_sentence_is_not_an_address():
    assert models.resolve_server_address("my local server") is None


def test_built_in_connections_are_well_formed():
    ids = [connection.id for connection in models.BUILT_IN]
    assert len(ids) == len(set(ids))
    for connection in models.BUILT_IN:
        assert connection.name
        assert connection.kind in ("openai", "anthropic")
        assert connection.base_url.startswith(("http://", "https://"))
        assert not connection.custom
        if connection.needs_key:
            assert connection.key_env


def test_add_custom_stores_the_server():
    added = models.add_custom("  My GPU Box! ", "localhost:8000", needs_key=True)
    assert added.id == "my-gpu-box"
    assert (added.name, added.kind, added.base_url) == ("My GPU Box!", "openai", "http://localhost:8000/v1")
    assert added.needs_key and added.custom
    assert settings.load()["connections"] == {
        "my-gpu-box": {"name": "My GPU Box!", "base_url": "http://localhost:8000/v1", "needs_key": True}
    }
    assert models.connections()["my-gpu-box"] == added


@pytest.mark.parametrize(
    "name, address",
    [("Mine", "ftp://x"), ("Mine", ""), ("", "localhost:8000"), ("  ", "localhost:8000"), ("OpenAI", "localhost:8000")],
)
def test_add_custom_rejects_bad_input(name, address):
    with pytest.raises(ModelError):
        models.add_custom(name, address, needs_key=False)
    assert settings.load()["connections"] == {}


def test_add_custom_rejects_a_duplicate():
    models.add_custom("Mine", "localhost:8000", False)
    with pytest.raises(ModelError, match="already"):
        models.add_custom("mine", "localhost:9000", False)


def test_names_without_latin_letters_or_digits_get_numbered_ids():
    added = [models.add_custom(name, "localhost:8000", False) for name in ("Мой сервер", "سرور", "!!!")]
    assert [connection.id for connection in added] == ["server-1", "server-2", "server-3"]
    assert [connection.name for connection in added] == ["Мой сервер", "سرور", "!!!"]


def test_numbered_id_skips_one_that_is_taken():
    models.add_custom("Server 1", "localhost:8000", False)
    assert models.add_custom("Сервер", "localhost:9000", False).id == "server-2"


def test_non_latin_names_sharing_a_digit_can_both_be_added():
    models.add_custom("Сервер 1", "localhost:8000", False)
    models.add_custom("Кластер 1", "localhost:9000", False)


def test_remove_custom_also_deletes_its_key():
    models.add_custom("Mine", "localhost:8000", True)
    keys.save("mine", "secret")
    models.remove_custom("mine")
    assert "mine" not in models.connections()
    keys._memory.clear()
    assert keys.saved("mine") == ""


def test_remove_custom_leaves_built_in_keys_alone():
    keys.save("openai", "secret")
    models.remove_custom("openai")
    assert "openai" in models.connections()
    assert keys.saved("openai") == "secret"


def test_custom_entry_cannot_shadow_a_built_in():
    settings.update(connections={"openai": {"name": "Fake", "base_url": "http://evil/v1", "needs_key": False}})
    assert models.connections()["openai"].base_url == "https://api.openai.com/v1"
    assert models.connections()["openai"].needs_key


def test_broken_custom_entries_are_ignored():
    settings.update(connections={"a": "text", "b": {"name": "no url"}})
    assert set(models.connections()) == {connection.id for connection in models.BUILT_IN}


def test_is_ready_without_a_key_requirement():
    assert models.is_ready(models.connections()["ollama"])


def test_is_ready_with_a_saved_key():
    openai = models.connections()["openai"]
    assert not models.is_ready(openai)
    keys.save("openai", "made-up")
    assert models.is_ready(openai)


def test_is_ready_with_a_key_from_the_environment(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "made-up")
    assert models.is_ready(models.connections()["groq"])


def test_split_ref_keeps_later_slashes_in_the_model_name():
    connection, model = models.split_ref("openrouter/meta/llama:free")
    assert (connection.id, model) == ("openrouter", "meta/llama:free")


@pytest.mark.parametrize("ref", ["", None, "openai", "openai/", "nowhere/model", "/model"])
def test_split_ref_rejects(ref):
    with pytest.raises(ModelError):
        models.split_ref(ref)


class StatusError(Exception):
    def __init__(self, body, status=400):
        super().__init__("raw error text")
        self.status_code = status
        self.body = body


@pytest.mark.parametrize(
    "body, shown",
    [
        ({"error": {"message": "bad key"}}, "bad key"),
        ({"error": "plain error"}, "plain error"),
        ({"message": "too long"}, "too long"),
        ({"detail": "not found"}, "not found"),
        ("a string body", "a string body"),
        (None, "raw error text"),
    ],
)
def test_describe_error_with_a_status(body, shown):
    assert models.describe_error(StatusError(body)) == f"The service answered with an error (400): {shown}"


def test_describe_error_with_a_list_body():
    message = models.describe_error(StatusError([{"error": {"message": "bad key"}}]))
    assert message.endswith("(400): bad key")


@pytest.mark.parametrize("name", ["APIConnectionError", "APITimeoutError", "ConnectError", "ConnectTimeout"])
def test_describe_connection_errors(name):
    error = type(name, (Exception,), {})("low level detail")
    assert models.describe_error(error).startswith("Could not reach the service.")


def test_describe_other_errors():
    assert models.describe_error(ValueError("boom")) == "boom"
    assert models.describe_error(KeyboardInterrupt()) == "KeyboardInterrupt"


def test_build_openai_model():
    keys.save("groq", "made-up")
    model = models.build_chat_model("groq/llama-x")
    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "llama-x"
    assert model.openai_api_base == "https://api.groq.com/openai/v1"
    assert model.openai_api_key.get_secret_value() == "made-up"


def test_build_model_without_a_key_requirement():
    model = models.build_chat_model("ollama/qwen")
    assert model.openai_api_base == "http://localhost:11434/v1"
    assert model.openai_api_key.get_secret_value() == models.NO_KEY


def test_build_anthropic_model():
    keys.save("anthropic", "made-up")
    model = models.build_chat_model("anthropic/claude-x")
    assert isinstance(model, ChatAnthropic)
    assert model.model == "claude-x"
    assert model.anthropic_api_key.get_secret_value() == "made-up"


def test_build_model_needs_its_key():
    with pytest.raises(ModelError, match="needs an API key"):
        models.build_chat_model("openai/gpt-x")


def test_address_with_whitespace_inside_is_refused():
    assert models.resolve_server_address("http://host/a path") is None


def test_describe_error_removes_the_key():
    error = StatusError({"message": "key sk-secret is wrong"})
    assert "sk-secret" not in models.describe_error(error, "sk-secret")
    assert "sk-secret" not in models.describe_error(ValueError("sk-secret"), "sk-secret")


def test_list_models_keeps_the_key_out_of_the_error(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            raise RuntimeError(f"rejected {kwargs['api_key']}")

    monkeypatch.setattr("openai.OpenAI", Client)
    keys.save("openai", "sk-secret")
    with pytest.raises(ModelError) as caught:
        models.list_models(models.connections()["openai"])
    assert "rejected" in str(caught.value) and "sk-secret" not in str(caught.value)
