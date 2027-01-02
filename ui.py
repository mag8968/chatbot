"""Interface pieces shared by several pages."""

from __future__ import annotations

import hashlib

import streamlit as st

from harness import models


@st.cache_data(ttl=300, show_spinner="Loading models…")
def _models(connection_id: str, base_url: str, key_mark: str) -> tuple[list[str], str]:
    connection = models.connections().get(connection_id)
    if connection is None:
        return [], "This connection no longer exists."
    try:
        return models.list_models(connection), ""
    except models.ModelError as err:
        return [], str(err)


def available_models(connection: models.Connection) -> tuple[list[str], str]:
    """The models a connection offers and, when the list can't be loaded, the reason.

    The answer is remembered for a few minutes per connection and key, so pages
    don't ask the service again on every rerun.
    """
    key = models.api_key(connection)
    names, error = _models(connection.id, connection.base_url, hashlib.sha256(key.encode()).hexdigest()[:12])
    # Pages show the reason as it is, so make sure a service that repeats the key can't put it on screen.
    return names, error.replace(key, "…") if key else error


def forget_models() -> None:
    """Drop the remembered model lists, for a "try again" after fixing a connection."""
    _models.clear()


def model_picker(
    key: str,
    value: str = "",
    *,
    optional: bool = False,
    none_label: str = "None",
    service_label: str = "Service",
    model_label: str = "Model",
) -> str:
    """Two dropdowns, service then model. Returns "connection/model", or "" when nothing is chosen.

    `value` is the model to start on. Services that are ready to use (no key
    needed, or a key is set) are offered, plus the one in `value` even if its key
    has since gone, so a saved choice is never dropped without the user seeing it.
    With `optional`, the first choice is `none_label`, which returns "".
    """
    everything = models.connections()
    start_service, _, start_model = value.partition("/")
    offered = {c.id: c for c in everything.values() if models.is_ready(c)}
    ready = set(offered)
    if start_service in everything and start_service not in ready:
        offered[start_service] = everything[start_service]
    if not offered:
        st.caption("No model service is set up yet. Add one on the Models page.")
        return ""

    def label(connection_id: str) -> str:
        if not connection_id:
            return none_label
        name = offered[connection_id].name
        return name if connection_id in ready else f"{name} (needs an API key)"

    options = ([""] if optional else []) + list(offered)
    service = st.selectbox(
        service_label,
        options,
        index=options.index(start_service) if start_service in options else 0,
        format_func=label,
        key=f"{key}_service",
    )
    if not service:
        return ""
    default = start_model if service == start_service else ""
    # The dropdown and the typed name are different widgets, so they get different keys:
    # a service can switch between the two when its model list stops or starts loading.
    typed_key, chosen_key = f"{key}_name_{service}", f"{key}_model_{service}"
    if service not in ready:
        model = st.text_input(model_label, value=default, placeholder="Model name", key=typed_key)
        st.caption("This service needs an API key. Add it on the Models page.")
        return f"{service}/{model.strip()}" if model and model.strip() else ""
    names, error = available_models(offered[service])
    if names:
        if default and default not in names:
            names = [default, *names]
        index = names.index(default) if default else (0 if len(names) == 1 else None)
        model = st.selectbox(
            model_label, names, index=index, placeholder="Choose or type a model",
            accept_new_options=True, key=chosen_key,
        )
    else:
        model = st.text_input(model_label, value=default, placeholder="Model name", key=typed_key)
        st.caption(f"Couldn't load the model list. {error}")
    return f"{service}/{model.strip()}" if model and model.strip() else ""


def picked_service(key: str) -> str:
    """The service chosen in the picker `key` ("" for none), even when no model is chosen yet.

    Lets a page tell "nothing chosen" apart from "a service but no model", which
    `model_picker` both report as "".
    """
    return st.session_state.get(f"{key}_service") or ""
