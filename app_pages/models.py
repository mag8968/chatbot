"""The Models page: the AI services the app can talk to, and their API keys."""

import re

import streamlit as st

import ui
from harness import keys, models, settings


def plain(text: str) -> str:
    """Show typed text as it is, without Markdown formatting."""
    return re.sub(r"([\\`*_\[\]<>~$:|#])", r"\\\1", text)


def flash(message: str) -> None:
    """Confirm something in a small pop-up on the next run of the page."""
    st.session_state["models_flash"] = message


def save_key(connection_id: str) -> None:
    field = f"models_key_{connection_id}"
    value = st.session_state.get(field, "").strip()
    st.session_state["models_open"] = connection_id  # Keep this panel open.
    st.session_state[field] = ""  # Never leave a key sitting in the page.
    if not value:
        st.session_state["models_key_error"] = (connection_id, "Paste your API key first, then save.")
        return
    try:
        keys.save(connection_id, value)
    except (ValueError, RuntimeError) as err:
        st.session_state["models_key_error"] = (connection_id, str(err).replace(value, "•••"))
        return
    ui.forget_models()
    flash("Key saved")


@st.dialog("Remove saved key?")
def confirm_remove_key(connection_id: str, name: str) -> None:
    st.write(f"The saved key for **{plain(name)}** will be deleted. You can paste it again later.")
    with st.container(horizontal=True):
        if st.button("Remove key", type="primary", key="models_confirm_key"):
            try:
                keys.delete(connection_id)
            except (ValueError, RuntimeError) as err:
                st.error(str(err))
            else:
                ui.forget_models()
                st.session_state["models_open"] = connection_id
                flash("Key removed")
                st.rerun()
        if st.button("Cancel", key="models_cancel_key"):
            st.rerun()


@st.dialog("Remove this server?")
def confirm_remove_server(connection_id: str, name: str) -> None:
    st.write(f"**{plain(name)}** and its saved key will be removed from this app.")
    with st.container(horizontal=True):
        if st.button("Remove server", type="primary", key="models_confirm_server"):
            try:
                models.remove_custom(connection_id)
            except (ValueError, RuntimeError) as err:
                st.error(str(err))
            else:
                ui.forget_models()
                flash("Server removed")
                st.rerun()
        if st.button("Cancel", key="models_cancel_server"):
            st.rerun()


def add_server() -> None:
    name = st.session_state.get("models_new_name", "").strip()
    address = st.session_state.get("models_new_address", "").strip()
    try:
        if len(address.split()) > 1:
            raise models.ModelError("A server address can't contain spaces.")
        connection = models.add_custom(name, address, st.session_state.get("models_new_needs_key", False))
    except (ValueError, RuntimeError, models.ModelError) as err:
        st.session_state["models_add_error"] = str(err)
        return
    ui.forget_models()
    st.session_state["models_new_name"] = ""
    st.session_state["models_new_address"] = ""
    st.session_state["models_new_needs_key"] = False
    next_step = " Open it in the list to add its key." if connection.needs_key else ""
    flash(f"Server added.{next_step}")


def show_connection(connection: models.Connection) -> None:
    source = keys.source(connection.id, connection.key_env)
    ready = models.is_ready(connection)
    if not ready:
        status = "Needs an API key"
    elif not connection.needs_key:
        status = "Ready"
    elif source == "saved":
        status = "Ready (saved key)"
    else:
        status = "Ready (key from environment variable)"

    panel = f"models_panel_{connection.id}"
    # A new status changes the panel's label, which would otherwise close it.
    if st.session_state.get("models_open") == connection.id:
        st.session_state[panel] = True
        del st.session_state["models_open"]

    with st.expander(
        f"**{plain(connection.name)}** · {status}",
        icon=":material/check_circle:" if ready else ":material/key:",
        key=panel,
        on_change="rerun",  # Needed to set the panel open from the code above.
    ):
        if connection.note:
            st.markdown(connection.note)
        st.caption(f"Address: `{connection.base_url.replace('`', '')}`")

        if connection.needs_key:
            if source == "environment":
                st.caption(
                    f"The key comes from the `{connection.key_env}` environment variable. "
                    "A key saved here is used instead."
                )
            with st.form(f"models_key_form_{connection.id}", clear_on_submit=True, border=False):
                with st.container(horizontal=True, vertical_alignment="bottom"):
                    st.text_input(
                        "API key",
                        type="password",
                        key=f"models_key_{connection.id}",
                        placeholder="Paste a new key to replace it" if source else "Paste your key",
                    )
                    st.form_submit_button("Save", icon=":material/save:", on_click=save_key, args=(connection.id,))
            error_for, error = st.session_state.get("models_key_error", ("", ""))
            if error_for == connection.id:
                st.error(error)
                del st.session_state["models_key_error"]

        test = False
        with st.container(horizontal=True):
            if ready:
                test = st.button("Test", icon=":material/network_check:", key=f"models_test_{connection.id}")
            if connection.needs_key and connection.key_url:
                st.link_button("Get a key", connection.key_url, icon=":material/open_in_new:")
            if source == "saved":
                st.button(
                    "Remove key",
                    icon=":material/key_off:",
                    key=f"models_remove_key_{connection.id}",
                    on_click=confirm_remove_key,
                    args=(connection.id, connection.name),
                )
            if connection.custom:
                st.button(
                    "Remove",
                    icon=":material/delete:",
                    key=f"models_remove_{connection.id}",
                    on_click=confirm_remove_server,
                    args=(connection.id, connection.name),
                )
        if test:
            ui.forget_models()
            names, error = ui.available_models(connection)
            if error:
                # Some services repeat the key in their error message.
                key = models.api_key(connection)
                st.error(error.replace(key, "•••") if key else error)
            else:
                st.success(f"{len(names)} {'model' if len(names) == 1 else 'models'} available")


if message := st.session_state.pop("models_flash", ""):
    st.toast(message, icon=":material/check:")

where = (
    "Saved keys are kept in this computer's keychain."
    if keys.storage() == "keychain"
    else "Saved keys are kept only until the app stops."
)
st.caption(f"Connect the AI services you want to use. Some need an API key, a kind of password. {where}")

st.subheader("Services")
for connection in models.connections().values():
    show_connection(connection)

st.subheader("Add your own server")
st.caption("Any server that is compatible with OpenAI works, for example vLLM, llama.cpp or a company gateway.")
with st.form("models_add_form"):
    st.text_input("Name", key="models_new_name", placeholder="My server")
    st.text_input("Server address", key="models_new_address", placeholder="http://localhost:8000/v1")
    st.checkbox("Needs an API key", key="models_new_needs_key")
    st.form_submit_button("Add server", icon=":material/add:", on_click=add_server)
    if error := st.session_state.pop("models_add_error", ""):
        st.error(error)

st.subheader("Default model for new chats")
current = settings.load()["model"]
st.caption(f"Current default: {plain(current)}" if current else "No default chosen yet.")
chosen = ui.model_picker("default", current)
if st.button("Save as default", icon=":material/save:", disabled=not chosen, key="models_save_default"):
    settings.update(model=chosen)
    flash("Default model saved")
    st.rerun()
