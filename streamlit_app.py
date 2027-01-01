"""A simple Streamlit chatbot for any OpenAI-compatible API.

Give it an API key (OpenAI), a server address (Ollama, LM Studio, vLLM, a gateway,
...), or both.
"""

import ipaddress
import os
from typing import NamedTuple
from urllib.parse import urlsplit

import streamlit as st
from openai import APIConnectionError, APIStatusError, OpenAI

OPENAI_URL = "https://api.openai.com/v1"
# Local servers ignore the key, but the OpenAI client refuses to start without one.
NO_KEY = "not-needed"
# Optional defaults, so the fields don't have to be filled in on every start.
ENV_SERVER = os.environ.get("OPENAI_BASE_URL", "").strip()
ENV_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()

class Example(NamedTuple):
    """A server that can be used for free, offered in the sidebar."""

    address: str
    needs_key: bool
    note: str


EXAMPLES = {
    "Pollinations (no key)": Example(
        "https://text.pollinations.ai/openai",
        False,
        "No key or sign-up needed. It is a public community service, so don't send anything private.",
    ),
    "Ollama (on your computer)": Example(
        "http://localhost:11434/v1",
        False,
        "Runs on your own computer, no key needed. Install [Ollama](https://ollama.com/download) "
        "and download a model first.",
    ),
    "LM Studio (on your computer)": Example(
        "http://localhost:1234/v1",
        False,
        "Runs on your own computer, no key needed. In [LM Studio](https://lmstudio.ai), load a model "
        "and start its local server first.",
    ),
    "Groq (free key)": Example(
        "https://api.groq.com/openai/v1",
        True,
        "Free to use with a key. Create one at [console.groq.com/keys](https://console.groq.com/keys) "
        "and paste it below.",
    ),
    "OpenRouter (free key)": Example(
        "https://openrouter.ai/api/v1",
        True,
        "Models whose name ends in `:free` cost nothing, but still need a key. Create one at "
        "[openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) and paste it below.",
    ),
    "Google Gemini (free key)": Example(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        True,
        "Free to use with a key. Create one at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) "
        "and paste it below.",
    ),
    "Cerebras (free key)": Example(
        "https://api.cerebras.ai/v1",
        True,
        "Free to use with a key. Create one at [cloud.cerebras.ai](https://cloud.cerebras.ai) and paste it below.",
    ),
    "Mistral (free key)": Example(
        "https://api.mistral.ai/v1",
        True,
        "Free to use with a key. Create one at [console.mistral.ai/api-keys](https://console.mistral.ai/api-keys) "
        "and paste it below.",
    ),
}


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
    """Turn what was typed into a base URL, or None if it isn't a usable address.

    Empty means OpenAI. A missing scheme is filled in (http for localhost and IP
    addresses, https otherwise) and a bare host gets the conventional /v1 path, so
    "localhost:11434" becomes "http://localhost:11434/v1".
    """
    address = address.strip()
    if not address:
        return OPENAI_URL
    try:
        if "://" not in address:
            host = urlsplit("//" + address).hostname or ""
            address = ("http://" if _is_local(host) else "https://") + address
        url = urlsplit(address)
    except ValueError:
        return None
    if url.scheme not in ("http", "https") or not url.hostname:
        return None
    address = address.rstrip("/")
    return address if url.path.strip("/") else address + "/v1"


def describe_error(err: Exception) -> str:
    """A short, readable message for a failed request."""
    if isinstance(err, APIStatusError):
        detail = err.body
        # Servers disagree on the error shape; dig out the message when there is one.
        if isinstance(detail, dict):
            detail = detail.get("error", detail)
        if isinstance(detail, dict):
            detail = detail.get("message") or detail.get("detail") or detail
        return f"The server answered with an error ({err.status_code}): {detail}"
    if isinstance(err, APIConnectionError):
        return "Could not reach the server. Check the address and that the server is running."
    return str(err)


@st.cache_data(ttl=120, show_spinner="Loading models…")
def fetch_models(base_url: str, api_key: str) -> tuple[list[str], str | None]:
    """Ask the server which models it offers. Returns (model names, error message)."""
    try:
        client = OpenAI(api_key=api_key, base_url=base_url, timeout=8, max_retries=0)
        return sorted(model.id for model in client.models.list()), None
    except Exception as err:  # Listing is a convenience: any failure falls back to typing a name.
        return [], describe_error(err)


def text_chunks(stream):
    """Yield only the text of a streamed reply, skipping chunks that carry none."""
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


st.set_page_config(page_title="Chatbot", page_icon="💬")

# The chat history lives in session state so it survives Streamlit's reruns.
if "messages" not in st.session_state:
    st.session_state.messages = []
st.session_state.setdefault("server_address", ENV_SERVER)

with st.sidebar:
    st.header("Connection")
    # Picking an example fills in its address. The key field is emptied too, so a key
    # typed for one service is never sent to another.
    if picked := st.menu_button("Free examples", list(EXAMPLES), help="Fill in a server you can use for free."):
        st.session_state.server_address = EXAMPLES[picked].address
        if st.session_state.get("api_key"):
            st.session_state.api_key = ""
            st.toast("The API key was removed because the server changed.")

    server_address = st.text_input(
        "Server address",
        key="server_address",
        placeholder=OPENAI_URL,
        help=(
            "Base URL of an OpenAI-compatible server. Leave empty to use OpenAI, "
            "or pick a server from **Free examples**."
        ),
    )
    base_url = resolve_server_address(server_address)
    # The address counts as an example whether it was picked from the menu or typed.
    example = next((e for e in EXAMPLES.values() if e.address == base_url), None)
    if base_url is None:
        st.error("That doesn't look like a server address. Try something like `http://localhost:11434/v1`.")
    elif server_address.strip():
        if base_url != server_address.strip():
            st.caption(f"Requests go to `{base_url}`")
        if example:
            st.caption(example.note)

    api_key = st.text_input(
        "API key",
        key="api_key",
        type="password",
        help="Needed for OpenAI and most hosted services. Local servers usually work without one.",
    ).strip()
    # The key from the environment belongs to the server from the environment, so it is
    # never sent to a different address typed in above.
    if not api_key and ENV_API_KEY and server_address.strip() == ENV_SERVER:
        api_key = ENV_API_KEY
        st.caption("Using the API key from `OPENAI_API_KEY`.")

    # Without its key, a hosted example only answers with an error, so ask for the key
    # instead of calling it.
    missing_key = bool(example and example.needs_key and not api_key)
    if missing_key:
        st.info("This server needs an API key. Paste it above and press Enter to load its models.")

    # An API key alone means OpenAI; a server address alone means a server without a key.
    has_connection = base_url is not None and bool(api_key or server_address.strip()) and not missing_key

    model = None
    if has_connection:
        models, models_error = fetch_models(base_url, api_key or NO_KEY)
        if models:
            model = st.selectbox(
                "Model",
                models,
                index=0 if len(models) == 1 else None,
                placeholder="Choose or type a model",
                accept_new_options=True,
            )
        else:
            model = st.text_input("Model", placeholder="Model name").strip()
            st.caption(f"Couldn't load the model list. {models_error or 'The server lists no models.'}")
            st.button("Try again", on_click=fetch_models.clear)

    st.header("Chat")
    system_prompt = st.text_area("System prompt", placeholder="Optional instructions for the model").strip()
    if st.button("Clear chat"):
        st.session_state.messages = []

st.title("💬 Chatbot")
st.write(
    "Chat with any model behind an OpenAI-compatible API. "
    "Enter an API key, a server address, or both in the sidebar."
)

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

if missing_key:
    st.info("Paste the API key for this server in the sidebar to start.", icon="🗝️")
elif not has_connection:
    st.info("Enter an API key or a server address in the sidebar to start.", icon="🗝️")
elif not model:
    st.info("Choose a model in the sidebar to start.", icon="🤖")

if prompt := st.chat_input("Type a message", disabled=not model):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    request_messages = st.session_state.messages
    if system_prompt:
        request_messages = [{"role": "system", "content": system_prompt}, *request_messages]

    with st.chat_message("assistant"):
        try:
            client = OpenAI(api_key=api_key or NO_KEY, base_url=base_url)
            stream = client.chat.completions.create(model=model, messages=request_messages, stream=True)
            response = st.write_stream(text_chunks(stream))
        except (APIConnectionError, APIStatusError) as err:
            # Drop the unanswered message so the history stays a clean user/assistant
            # exchange and the same text can simply be sent again.
            st.session_state.messages.pop()
            st.error(f"{describe_error(err)}\n\nYour message was not answered. Send it again once this is fixed.")
        else:
            st.session_state.messages.append({"role": "assistant", "content": response})
