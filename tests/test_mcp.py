import asyncio
import json
import os
import stat
from contextlib import AsyncExitStack

import pytest

from harness import mcp, paths


def config():
    return paths.home() / "mcp.json"


def open_tools(servers=None):
    async def run():
        async with AsyncExitStack() as stack:
            return await mcp.open_tools(stack, servers)

    return asyncio.run(run())


def test_missing_file_means_no_servers():
    assert mcp.load_servers() == {}


@pytest.mark.parametrize("content", ["{broken", "[]", "{}", '{"mcpServers": []}', '{"mcpServers": null}'])
def test_damaged_or_wrongly_shaped_file_means_no_servers(content):
    config().write_text(content)
    assert mcp.load_servers() == {}


def test_entries_that_are_not_objects_are_dropped():
    config().write_text('{"mcpServers": {"a": "nope", "b": {"command": "x"}}}')
    assert mcp.load_servers() == {"b": {"command": "x"}}


def test_add_server_persists_in_the_standard_shape():
    mcp.add_server("files", {"command": "npx"})
    mcp.add_server("search", {"url": "https://example.com/mcp"})
    assert json.loads(config().read_text()) == {
        "mcpServers": {"files": {"command": "npx"}, "search": {"url": "https://example.com/mcp"}}
    }


@pytest.mark.parametrize(
    "name, server",
    [
        ("Bad Name", {"command": "x"}),
        ("a", {}),
        ("a", {"command": "x", "url": "https://example.com"}),
        ("a", {"command": ""}),
        ("a", {"url": "example.com/mcp"}),
        ("a", {"url": "ftp://example.com"}),
    ],
)
def test_add_server_rejects_bad_input(name, server):
    with pytest.raises(ValueError):
        mcp.add_server(name, server)
    assert mcp.load_servers() == {}


def test_set_enabled_marks_and_unmarks():
    mcp.add_server("a", {"command": "x"})
    mcp.set_enabled("a", False)
    assert mcp.load_servers()["a"] == {"command": "x", "disabled": True}
    mcp.set_enabled("a", True)
    assert mcp.load_servers()["a"] == {"command": "x"}


def test_set_enabled_of_unknown_server_writes_nothing():
    mcp.set_enabled("missing", False)
    assert not config().exists()


def test_remove_server():
    mcp.add_server("a", {"command": "x"})
    mcp.add_server("b", {"command": "y"})
    mcp.remove_server("a")
    mcp.remove_server("missing")
    assert list(mcp.load_servers()) == ["b"]


def test_connection_for_a_command():
    assert mcp.connection({"command": "npx", "args": ["-y", 3], "env": {"PORT": 80}}) == {
        "transport": "stdio", "command": "npx", "args": ["-y", "3"], "env": {"PORT": "80"},
    }


def test_connection_for_a_bare_command():
    assert mcp.connection({"command": "x", "env": {}}) == {
        "transport": "stdio", "command": "x", "args": [], "env": None,
    }


@pytest.mark.parametrize("kind, transport", [(None, "streamable_http"), ("http", "streamable_http"), ("sse", "sse")])
def test_connection_for_a_url(kind, transport):
    server = {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer t"}}
    if kind:
        server["type"] = kind
    assert mcp.connection(server) == {
        "transport": transport, "url": "https://example.com/mcp", "headers": {"Authorization": "Bearer t"},
    }


def test_connection_without_headers():
    assert mcp.connection({"url": "http://x"})["headers"] is None


def test_probe_of_unknown_server_raises():
    with pytest.raises(RuntimeError, match="no server called nothing"):
        mcp.probe("nothing")


def test_probe_reports_an_unusable_entry():
    mcp.save_servers({"broken": {"disabled": True}})
    with pytest.raises(RuntimeError, match="command to run or a URL"):
        mcp.probe("broken")


def test_disabled_servers_are_not_opened():
    mcp.save_servers({"a": {"command": "x", "disabled": True}, "b": {"disabled": True}})
    assert open_tools() == ([], {})


def test_unusable_entry_is_reported_not_raised():
    tools, errors = open_tools({"empty": {}, "bad-url": {"url": "ftp://x"}})
    assert tools == []
    assert set(errors) == {"empty", "bad-url"}
    assert "command to run or a URL" in errors["empty"]


def test_reason_unwraps_exception_groups():
    group = BaseExceptionGroup("outer", [ExceptionGroup("inner", [OSError("no such program")])])
    assert mcp._reason(group) == "no such program"
    assert mcp._reason(KeyError()) == "KeyError"


def test_args_given_as_a_string_are_split_like_a_shell_would():
    server = mcp.check_server({"command": "npx", "args": "-y pkg 'a folder'"})
    assert mcp.arguments(server) == ["-y", "pkg", "a folder"]
    assert mcp.connection(server)["args"] == ["-y", "pkg", "a folder"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_config_with_secrets_is_private_to_the_user():
    previous = os.umask(0o022)
    try:
        mcp.add_server("a", {"url": "https://x", "headers": {"Authorization": "Bearer secret"}})
    finally:
        os.umask(previous)
    assert stat.S_IMODE(config().stat().st_mode) & 0o077 == 0


@pytest.mark.parametrize(
    "extra", [{"args": 5}, {"args": {"a": 1}}, {"env": ["A=1"]}, {"env": "A=1"}, {"headers": "x"}]
)
def test_check_server_rejects_wrongly_typed_fields(extra):
    with pytest.raises(ValueError):
        mcp.check_server({"command": "x", **extra})


@pytest.mark.parametrize("args, expected", [(None, []), ("", []), (["a b", 1], ["a b", 1])])
def test_arguments(args, expected):
    assert mcp.arguments({"args": args}) == expected


def test_unbalanced_quotes_in_args_are_refused_when_adding():
    with pytest.raises(ValueError, match="quote mark"):
        mcp.add_server("a", {"command": "x", "args": "'open"})
    assert mcp.load_servers() == {}


def test_unbalanced_quotes_in_a_hand_edited_entry_are_reported_when_opening():
    tools, errors = open_tools({"a": {"command": "x", "args": "'open"}})
    assert tools == [] and "quote mark" in errors["a"]


def test_damaged_config_is_kept_aside_when_saving():
    config().write_text("{precious but broken")
    mcp.add_server("a", {"command": "x"})
    assert (paths.home() / "mcp.damaged.json").read_text() == "{precious but broken"
    assert list(mcp.load_servers()) == ["a"]


def test_healthy_config_is_not_moved_aside():
    mcp.add_server("a", {"command": "x"})
    mcp.add_server("b", {"command": "y"})
    assert not (paths.home() / "mcp.damaged.json").exists()
