"""Connections to AI services, and the chat models behind them.

A connection is one place models are served from: a hosted service, or a server on
your own computer. Most speak the OpenAI API, so one client covers them; Anthropic
has its own. A model is named "connection/model", for example
"groq/llama-3.3-70b-versatile".
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from langchain_core.language_models import BaseChatModel

from harness import keys, settings

# Local servers ignore the key, but the OpenAI client refuses to start without one.
NO_KEY = "not-needed"


@dataclass(frozen=True)
class Connection:
    id: str
    name: str
    kind: str  # "openai" for any OpenAI-compatible API, or "anthropic"
    base_url: str
    needs_key: bool
    key_env: str = ""  # Environment variable that can supply the key
    key_url: str = ""  # Where to create a key
    note: str = ""
    custom: bool = False


BUILT_IN = [
    Connection(
        "anthropic", "Anthropic (Claude)", "anthropic", "https://api.anthropic.com", True,
        "ANTHROPIC_API_KEY", "https://console.anthropic.com/settings/keys",
    ),
    Connection(
        "openai", "OpenAI", "openai", "https://api.openai.com/v1", True,
        "OPENAI_API_KEY", "https://platform.openai.com/api-keys",
    ),
    Connection(
        "gemini", "Google Gemini", "openai", "https://generativelanguage.googleapis.com/v1beta/openai", True,
        "GEMINI_API_KEY", "https://aistudio.google.com/apikey", "Has a free tier.",
    ),
    Connection(
        "groq", "Groq", "openai", "https://api.groq.com/openai/v1", True,
        "GROQ_API_KEY", "https://console.groq.com/keys", "Has a free tier.",
    ),
    Connection(
        "openrouter", "OpenRouter", "openai", "https://openrouter.ai/api/v1", True,
        "OPENROUTER_API_KEY", "https://openrouter.ai/settings/keys",
        "Many models behind one key. Models whose name ends in `:free` cost nothing.",
    ),
    Connection(
        "mistral", "Mistral", "openai", "https://api.mistral.ai/v1", True,
        "MISTRAL_API_KEY", "https://console.mistral.ai/api-keys", "Has a free tier.",
    ),
    Connection(
        "cerebras", "Cerebras", "openai", "https://api.cerebras.ai/v1", True,
        "CEREBRAS_API_KEY", "https://cloud.cerebras.ai", "Has a free tier.",
    ),
    Connection(
        "pollinations", "Pollinations", "openai", "https://text.pollinations.ai/openai", False,
        note="Free, with no key or sign-up. A public community service, so don't send anything private.",
    ),
    Connection(
        "ollama", "Ollama (on your computer)", "openai", "http://localhost:11434/v1", False,
        note="Runs on your own computer. Install [Ollama](https://ollama.com/download) and download a model first.",
    ),
    Connection(
        "lmstudio", "LM Studio (on your computer)", "openai", "http://localhost:1234/v1", False,
        note="Runs on your own computer. In [LM Studio](https://lmstudio.ai), load a model and start its local server.",
    ),
]


class ModelError(Exception):
    """A problem reaching or using a model, with a message fit to show the user."""


def _is_local(host: str) -> bool:
    """True for localhost and bare IP addresses, which are normally served over http."""
    if host == "localhost":
        return True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def resolve_server_address(address: str) -> str | None:
    """Turn a typed server address into a base URL, or None if it isn't usable.

    A missing scheme is filled in (http for localhost and IP addresses, https
    otherwise) and a bare host gets the conventional /v1 path, so
    "localhost:11434" becomes "http://localhost:11434/v1".
    """
    address = address.strip()
    if not address or any(character.isspace() for character in address):
        return None
    try:
        if "://" not in address:
            host = urlsplit("//" + address).hostname or ""
            address = ("http://" if _is_local(host) else "https://") + address
        url = urlsplit(address)
        url.port  # Raises ValueError for a port that isn't a number in range.
    except ValueError:
        return None
    if url.scheme not in ("http", "https") or not url.hostname:
        return None
    address = address.rstrip("/")
    return address if url.path.strip("/") else address + "/v1"


def connections() -> dict[str, Connection]:
    """Every connection by id: the built-in ones, then the servers the user added."""
    found = {connection.id: connection for connection in BUILT_IN}
    for connection_id, custom in settings.load()["connections"].items():
        if connection_id not in found and isinstance(custom, dict) and custom.get("base_url"):
            found[connection_id] = Connection(
                connection_id, custom.get("name") or connection_id, "openai", custom["base_url"],
                bool(custom.get("needs_key")), custom=True,
            )
    return found


def add_custom(name: str, address: str, needs_key: bool) -> Connection:
    """Add a server of the user's own. Raises ModelError when the address or name can't be used."""
    base_url = resolve_server_address(address)
    if base_url is None:
        raise ModelError("That doesn't look like a server address. Try something like `http://localhost:8000/v1`.")
    name = name.strip()
    if not name:
        raise ModelError("Give the server a name.")
    existing = connections()
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if any(name.lower() in (c.name.lower(), c.id) for c in existing.values()):
        raise ModelError(f"There is already a connection called `{name}`.")
    # The id is what model names start with. A name without Latin letters or digits has no
    # slug, and two different names can share one, so number the id until it is free.
    connection_id = slug or "server-1"
    number = 2
    while connection_id in existing:
        connection_id = f"{slug or 'server'}-{number}"
        number += 1
    custom = dict(settings.load()["connections"])
    custom[connection_id] = {"name": name, "base_url": base_url, "needs_key": needs_key}
    settings.update(connections=custom)
    return connections()[connection_id]


def remove_custom(connection_id: str) -> None:
    custom = dict(settings.load()["connections"])
    if custom.pop(connection_id, None) is not None:
        settings.update(connections=custom)
        keys.delete(connection_id)


def api_key(connection: Connection) -> str:
    return keys.get(connection.id, connection.key_env)


def is_ready(connection: Connection) -> bool:
    """True when nothing is missing to call this connection: it needs no key, or has one."""
    return not connection.needs_key or bool(api_key(connection))


def split_ref(ref: str) -> tuple[Connection, str]:
    """Split "connection/model" into its connection and model name."""
    connection_id, _, model = (ref or "").partition("/")
    connection = connections().get(connection_id)
    if connection is None or not model:
        raise ModelError(f"`{ref}` is not a model this app knows. Choose a model again.")
    return connection, model


def describe_error(err: Exception, secret: str = "") -> str:
    """A short, readable message for a failed request to a model service.

    `secret` is the API key that was used; it is removed in case the service repeats it.
    """
    message = _describe(err)
    return message.replace(secret, "…") if secret else message


def _describe(err: Exception) -> str:
    status = getattr(err, "status_code", None)
    if status is not None:
        detail = getattr(err, "body", None)
        # Services disagree on the error shape; dig out the message when there is one.
        for _ in range(4):
            if isinstance(detail, list) and detail:
                detail = detail[0]
            elif isinstance(detail, dict) and any(detail.get(k) for k in ("error", "message", "detail")):
                detail = detail.get("error") or detail.get("message") or detail.get("detail")
            else:
                break
        return f"The service answered with an error ({status}): {detail or err}"
    if type(err).__name__ in ("APIConnectionError", "APITimeoutError", "ConnectError", "ConnectTimeout"):
        return "Could not reach the service. Check the address and that the server is running."
    return str(err) or type(err).__name__


def list_models(connection: Connection) -> list[str]:
    """Ask the service which models it offers. Raises ModelError with a readable message."""
    try:
        if connection.kind == "anthropic":
            from anthropic import Anthropic

            client = Anthropic(api_key=api_key(connection), timeout=10, max_retries=0)
            return sorted(model.id for model in client.models.list(limit=100))
        from openai import OpenAI

        client = OpenAI(
            api_key=api_key(connection) or NO_KEY, base_url=connection.base_url, timeout=10, max_retries=0
        )
        return sorted(model.id for model in client.models.list())
    except Exception as err:  # Any failure means "no list"; the caller shows why.
        raise ModelError(describe_error(err, api_key(connection))) from err


def build_chat_model(ref: str) -> BaseChatModel:
    """Create the LangChain chat model for "connection/model"."""
    connection, model = split_ref(ref)
    if not is_ready(connection):
        raise ModelError(f"{connection.name} needs an API key. Add it on the Models page.")
    if connection.kind == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=model, api_key=api_key(connection))
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=model, base_url=connection.base_url, api_key=api_key(connection) or NO_KEY)
