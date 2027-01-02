"""The Tools page: the built-in tools and the MCP servers the agent can use."""

import re
import shlex
from urllib.parse import urlsplit, urlunsplit

import streamlit as st

from harness import mcp, paths, settings, tools

COMMAND, ADDRESS = "Command", "Web address"


def plain(text: str) -> str:
    """Show typed text as it is, without Markdown formatting."""
    return re.sub(r"([\\`*_\[\]<>~$:|#])", r"\\\1", text)


def flash(message: str) -> None:
    """Confirm something in a small pop-up on the next run of the page."""
    st.session_state["tools_flash"] = message


def first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s", " ".join((text or "").split()), maxsplit=1)[0]


def safe_url(url: str) -> str:
    """A web address without the parts that can hold a password or token."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "(an address that can't be read)"
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit((parts.scheme, host, parts.path, "…" if parts.query else "", ""))


def hide_secrets(text: str, server: dict) -> str:
    """Remove a server's secret values from a message before showing it."""
    if url := server.get("url"):
        text = text.replace(str(url), safe_url(str(url)))
    for group in ("env", "headers"):
        values = server.get(group)
        if isinstance(values, dict):
            for value in values.values():
                value = str(value)
                # "Bearer abc" may be repeated as just "abc". Very short values aren't secrets.
                for part in [value, *value.split()]:
                    if len(part) >= 6:
                        text = text.replace(part, "•••")
    return text


def toggle_builtin(name: str) -> None:
    tools.set_enabled(name, st.session_state[f"tools_builtin_{name}"])
    flash("Saved")


def toggle_server(name: str) -> None:
    try:
        mcp.set_enabled(name, st.session_state[f"tools_server_{name}"])
    except (ValueError, RuntimeError, OSError) as err:
        st.session_state["tools_list_error"] = str(err)
    else:
        flash("Saved")


@st.dialog("Delete this server?")
def confirm_delete(name: str) -> None:
    st.write(f"**{plain(name)}** and its settings will be removed from this app.")
    with st.container(horizontal=True):
        if st.button("Delete server", type="primary", key="tools_confirm_delete"):
            try:
                mcp.remove_server(name)
            except (ValueError, RuntimeError, OSError) as err:
                st.error(str(err))
            else:
                flash("Server deleted")
                st.rerun()
        if st.button("Cancel", key="tools_cancel_delete"):
            st.rerun()


def parse_lines(text: str, separator: str, name_pattern: str, example: str) -> dict[str, str]:
    """Read one name and value per line. Errors give the line number, never its content."""
    found = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        name, mark, value = line.partition(separator)
        name = name.strip()
        if not mark or not re.fullmatch(name_pattern, name):
            raise ValueError(f"Line {number} isn't right. Write it like `{example}`.")
        found[name] = value.strip()
    return found


def command_entry() -> dict:
    try:
        words = shlex.split(st.session_state.get("tools_new_command", ""))
    except ValueError as err:
        raise ValueError("That command can't be read. Check that every quote mark is closed.") from err
    if not words:
        raise ValueError("Type the command that starts the server.")
    entry: dict = {"command": words[0], "args": words[1:]}
    env = parse_lines(st.session_state.get("tools_new_env", ""), "=", r"[A-Za-z_][A-Za-z0-9_]*", "NAME=value")
    if env:
        entry["env"] = env
    return entry


def address_entry() -> dict:
    url = st.session_state.get("tools_new_url", "").strip()
    if not url:
        raise ValueError("Type the web address of the server.")
    entry: dict = {"url": url}
    headers = parse_lines(
        st.session_state.get("tools_new_headers", ""), ":", r"[A-Za-z0-9!#$%&'*+.^_`|~-]+", "Name: value"
    )
    if headers:
        entry["headers"] = headers
    return entry


def add_server() -> None:
    name = st.session_state.get("tools_new_name", "").strip()
    kind = st.session_state.get("tools_new_kind")
    try:
        if name in mcp.load_servers():
            raise ValueError(f"There is already a server called `{name}`. Choose another name.")
        mcp.add_server(name, command_entry() if kind == COMMAND else address_entry())
    except (ValueError, RuntimeError, OSError) as err:
        st.session_state["tools_add_error"] = str(err)
        return
    for field in ("name", "command", "env", "url", "headers"):
        st.session_state[f"tools_new_{field}"] = ""
    flash("Server added")


def show_server(name: str, server: dict) -> None:
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{plain(name)}**")
            st.toggle(
                "Enabled",
                value=not server.get("disabled"),
                key=f"tools_server_{name}",
                on_change=toggle_server,
                args=(name,),
            )

        if server.get("command"):
            try:
                words = [str(server["command"]), *(str(a) for a in mcp.arguments(server) if a is not None)]
            except (ValueError, TypeError):  # Arguments edited by hand into something unreadable.
                words = [str(server["command"])]
            st.caption("Starts this program on your computer:")
            st.code(shlex.join(words), language=None, wrap_lines=True)
        elif server.get("url"):
            st.caption("Connects to this web address:")
            st.code(safe_url(str(server["url"])), language=None, wrap_lines=True)
        else:
            st.caption("This entry has no command or web address, so it can't be used.")

        for group, label in (("env", "Environment variables"), ("headers", "Headers")):
            values = server.get(group)
            if isinstance(values, dict) and values:
                st.caption(f"{label} (values hidden): {', '.join(plain(str(k)) for k in values)}")

        with st.container(horizontal=True):
            test = st.button("Test", icon=":material/network_check:", key=f"tools_test_{name}")
            st.button(
                "Delete",
                icon=":material/delete:",
                key=f"tools_delete_{name}",
                on_click=confirm_delete,
                args=(name,),
            )
        if test:
            try:
                with st.spinner("Connecting to the server…"):
                    found = mcp.probe(name)
            except (ValueError, RuntimeError) as err:
                st.error(f"Could not use this server: {hide_secrets(str(err), server)}")
            else:
                st.success(f"It works. {len(found)} {'tool' if len(found) == 1 else 'tools'} available.")
                for tool_name, description in found:
                    st.markdown(f"- `{tool_name}` {plain(' '.join(description.split()))}")


if message := st.session_state.pop("tools_flash", ""):
    st.toast(message, icon=":material/check:")

st.caption("Tools are what the agent can do besides writing text.")

st.subheader("Built-in tools")
st.caption("The file tools can only read and write inside this workspace folder:")
st.code(str(paths.workspace_dir()), language=None, wrap_lines=True)

disabled = set(settings.load()["disabled_tools"])
with st.container(border=True):
    for tool_name, tool in tools.BUILT_IN.items():
        text, switch = st.columns([5, 1], vertical_alignment="center")
        text.markdown(f"`{tool_name}` {first_sentence(tool.description)}")
        switch.toggle(
            "Enabled",
            value=tool_name not in disabled,
            key=f"tools_builtin_{tool_name}",
            on_change=toggle_builtin,
            args=(tool_name,),
        )

st.subheader("MCP servers")
st.markdown(
    "MCP (Model Context Protocol) is the standard way to plug outside tools into an AI app. "
    "A server can be a program started on this computer or a web address."
)
st.warning(
    "A server started from a command runs on this computer with your permissions. Only add servers you trust.",
    icon=":material/warning:",
)

if error := st.session_state.pop("tools_list_error", ""):
    st.error(error)
servers = mcp.load_servers()
if not servers:
    st.info("No servers yet. Add one below to give the agent more tools.", icon=":material/extension:")
for server_name, entry in servers.items():
    show_server(server_name, entry)

st.markdown("**Add a server**")
with st.container(border=True):
    st.text_input(
        "Name",
        key="tools_new_name",
        placeholder="my-server",
        help="Lowercase letters, digits and hyphens.",
    )
    kind = st.segmented_control(
        "How to reach it", [COMMAND, ADDRESS], default=COMMAND, required=True, key="tools_new_kind"
    )
    if kind == COMMAND:
        st.text_input(
            "Command",
            key="tools_new_command",
            placeholder="npx -y @modelcontextprotocol/server-filesystem /some/folder",
        )
        st.text_area(
            "Environment variables (optional)",
            key="tools_new_env",
            placeholder="NAME=value",
            help="One per line. Use this for tokens the program needs.",
        )
    else:
        st.text_input("URL", key="tools_new_url", placeholder="https://example.com/mcp")
        st.text_area(
            "Headers (optional)",
            key="tools_new_headers",
            placeholder="Authorization: Bearer your-token",
            help="One per line. Use this for tokens the server needs.",
        )
    st.button("Add server", icon=":material/add:", on_click=add_server, key="tools_add")
    if error := st.session_state.pop("tools_add_error", ""):
        st.error(error)

st.caption(
    f"The list is stored in `mcp.json` in the app's data folder ({plain(str(paths.home()))}), "
    "in the same format other MCP apps use."
)
