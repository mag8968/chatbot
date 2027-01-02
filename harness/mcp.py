"""MCP servers: outside tools the agent reaches through the Model Context Protocol.

Servers are listed in `mcp.json` in the harness home folder, in the same shape
Claude and other MCP clients use:

    {"mcpServers": {
        "files":  {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "/some/folder"]},
        "search": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ..."}}
    }}

A server with `"disabled": true` is kept in the file but not used. The file can
hold secrets (tokens in `env` or `headers`), so it is never committed.
"""

from __future__ import annotations

import asyncio
import os
import shlex
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from harness import frontmatter, paths
from harness.settings import read_json, write_json

CONNECT_TIMEOUT = 30  # Seconds to wait for one server to start and list its tools


def _path() -> Path:
    return paths.home() / "mcp.json"


def load_servers() -> dict[str, dict[str, Any]]:
    """Every configured server by name, including the disabled ones."""
    data = read_json(_path(), {})
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return {}
    return {name: server for name, server in servers.items() if isinstance(server, dict)}


def save_servers(servers: dict[str, dict[str, Any]]) -> None:
    path = _path()
    if path.exists() and not isinstance(read_json(path, None), dict):
        # The file is damaged. Keep a copy instead of silently replacing whatever it held.
        damaged = path.replace(path.with_name("mcp.damaged.json"))
        os.chmod(damaged, 0o600)
    write_json(path, {"mcpServers": servers}, private=True)  # It can hold tokens.


def check_server(server: dict[str, Any]) -> dict[str, Any]:
    """Return the server entry if it is usable. Raises ValueError otherwise."""
    if bool(server.get("command")) == bool(server.get("url")):
        raise ValueError("A server needs either a command to run or a URL to connect to.")
    if server.get("url") and not str(server["url"]).startswith(("http://", "https://")):
        raise ValueError("The URL must start with http:// or https://.")
    if not isinstance(server.get("args") or [], (list, str)):
        raise ValueError("`args` must be a list of arguments.")
    try:
        arguments(server)
    except ValueError as err:
        raise ValueError("The arguments can't be read. Check that every quote mark is closed.") from err
    for field in ("env", "headers"):
        if not isinstance(server.get(field) or {}, dict):
            raise ValueError(f"`{field}` must be a set of name and value pairs.")
    return server


def add_server(name: str, server: dict[str, Any]) -> None:
    """Add or replace a server. Raises ValueError when the name or entry can't be used."""
    name = frontmatter.check_name(name)  # Tool names are built from it, so keep it simple.
    servers = load_servers()
    servers[name] = check_server(server)
    save_servers(servers)


def remove_server(name: str) -> None:
    servers = load_servers()
    if servers.pop(name, None) is not None:
        save_servers(servers)


def set_enabled(name: str, on: bool) -> None:
    servers = load_servers()
    if name in servers:
        servers[name].pop("disabled", None) if on else servers[name].update(disabled=True)
        save_servers(servers)


def arguments(server: dict[str, Any]) -> list[Any]:
    """A command server's arguments as a list, also accepting one string such as "-y some-package"."""
    args = server.get("args")
    # Windows paths use backslashes, which the POSIX rules would treat as escapes.
    return shlex.split(args, posix=os.name != "nt") if isinstance(args, str) else list(args or [])


def connection(server: dict[str, Any]) -> dict[str, Any]:
    """Translate an `mcp.json` entry into what the MCP client expects."""
    if server.get("command"):
        return {
            "transport": "stdio",
            "command": server["command"],
            "args": [str(argument) for argument in arguments(server)],
            "env": {str(k): str(v) for k, v in (server.get("env") or {}).items()} or None,
        }
    transport = "sse" if server.get("type") == "sse" else "streamable_http"
    return {"transport": transport, "url": server["url"], "headers": server.get("headers") or None}


async def open_tools(
    stack: AsyncExitStack, servers: dict[str, dict[str, Any]] | None = None
) -> tuple[list[BaseTool], dict[str, str]]:
    """Connect to every enabled server and return its tools, named "server_tool".

    The connections stay open until `stack` closes, so the tools can be called in
    between. A server that fails to start is reported in the second return value
    (name -> reason) instead of stopping the others.
    """
    servers = load_servers() if servers is None else servers
    tools: list[BaseTool] = []
    errors: dict[str, str] = {}
    for name, server in servers.items():
        if server.get("disabled"):
            continue
        try:
            client = MultiServerMCPClient({name: connection(check_server(server))})
            async with asyncio.timeout(CONNECT_TIMEOUT):
                session = await stack.enter_async_context(client.session(name))
                tools += await load_mcp_tools(session, server_name=name, tool_name_prefix=True)
        except TimeoutError:
            errors[name] = f"No answer within {CONNECT_TIMEOUT} seconds."
        except Exception as err:  # A broken server must not take the others down with it.
            errors[name] = _reason(err)
    return tools, errors


def _reason(err: BaseException) -> str:
    """The most useful line of an error, unwrapping the groups async code raises."""
    while isinstance(err, BaseExceptionGroup) and err.exceptions:
        err = err.exceptions[0]
    return str(err) or type(err).__name__


def probe(name: str) -> list[tuple[str, str]]:
    """Connect to one server and list its tools as (name, description). Raises RuntimeError on failure."""
    server = load_servers().get(name)
    if server is None:
        raise RuntimeError(f"There is no server called {name}.")

    async def run() -> list[tuple[str, str]]:
        async with AsyncExitStack() as stack:
            tools, errors = await open_tools(stack, {name: {**server, "disabled": False}})
            if errors:
                raise RuntimeError(errors[name])
            return [(tool.name, tool.description or "") for tool in tools]

    try:
        return asyncio.run(run())
    except RuntimeError:
        raise
    except BaseException as err:  # Includes the exception groups raised while a server shuts down.
        if isinstance(err, (KeyboardInterrupt, SystemExit)):
            raise
        raise RuntimeError(_reason(err)) from err
