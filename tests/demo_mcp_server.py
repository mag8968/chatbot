"""A tiny MCP server for the tests: two harmless tools, spoken over stdin and stdout."""

from mcp.server.fastmcp import FastMCP

server = FastMCP("demo")


@server.tool()
def add(a: int, b: int) -> int:
    """Add two whole numbers."""
    return a + b


@server.tool()
def shout(text: str) -> str:
    """Return the text in capital letters."""
    return text.upper() + "!"


if __name__ == "__main__":
    server.run()
