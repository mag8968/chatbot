"""The tools built into the harness.

They are deliberately safe to run without asking: nothing here executes code, and
the file tools can only touch the workspace folder. Anything more powerful comes
from MCP servers, which the user adds on purpose.
"""

from __future__ import annotations

import ast
import ipaddress
import math
import operator
import socket
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from langchain_core.tools import BaseTool, tool

from harness import paths, settings

MAX_TEXT = 20_000  # Characters of a page or file handed to the model in one go
MAX_DOWNLOAD = 2_000_000  # Bytes read from a web page before giving up on the rest
MAX_SECONDS = 30  # Time allowed for fetching one page, redirects included
MAX_EXPRESSION = 500  # Characters in a calculation
MAX_BITS = 4096  # Size of the largest whole number a calculation may produce (over 1,200 digits)


# --- current_time -----------------------------------------------------------------


@tool
def current_time() -> str:
    """Return today's date and the current local time."""
    return datetime.now().astimezone().strftime("%A, %d %B %Y, %H:%M %Z")


# --- calculate --------------------------------------------------------------------

_OPERATORS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}
def _round(value: float, digits: int | None = None) -> float:
    if digits is None:
        return round(value)  # A whole number, as round(2.7) gives in Python.
    if not isinstance(digits, int) or abs(digits) > 15:
        raise ValueError("Rounding is limited to 15 digits.")
    return round(value, digits)


_FUNCTIONS = {
    "sqrt": math.sqrt, "log": math.log, "log10": math.log10, "exp": math.exp, "sin": math.sin,
    "cos": math.cos, "tan": math.tan, "abs": abs, "round": _round, "min": min, "max": max,
}
_CONSTANTS = {"pi": math.pi, "e": math.e}


def _bounded(value: float) -> float:
    """Refuse whole numbers so large that working with them would stall the app."""
    if isinstance(value, int) and value.bit_length() > MAX_BITS:
        raise ValueError("The result is too large.")
    return value


def _evaluate(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return _bounded(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and isinstance(left, int) and isinstance(right, int) and right > 0:
            # Checked before computing: the power itself is what would take forever. This is the
            # smallest the result can be; anything that passes is small enough to compute and
            # is then measured exactly.
            if (abs(left).bit_length() - 1) * right + 1 > MAX_BITS:
                raise ValueError("The result is too large.")
        return _bounded(_OPERATORS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_evaluate(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTANTS:
        return _CONSTANTS[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS and not node.keywords:
        return _bounded(_FUNCTIONS[node.func.id](*[_evaluate(argument) for argument in node.args]))
    raise ValueError("Only numbers, + - * / // % **, parentheses and basic math functions are supported.")


@tool
def calculate(expression: str) -> str:
    """Work out an arithmetic expression exactly, for example "(3 + 4) * 2 / 7" or "sqrt(2) * 10".

    Supports + - * / // % **, parentheses, the functions sqrt, log, log10, exp, sin,
    cos, tan, abs, round, min and max, and the constants pi and e.
    """
    if len(expression) > MAX_EXPRESSION:
        return f"Could not calculate that: the expression is longer than {MAX_EXPRESSION} characters."
    try:
        return str(_evaluate(ast.parse(expression.strip(), mode="eval").body))
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError) as err:
        return f"Could not calculate that: {err}"
    except (RecursionError, MemoryError):
        return "Could not calculate that: the expression is too deeply nested."


# --- fetch_url --------------------------------------------------------------------


class _TextExtractor(HTMLParser):
    """Collect the readable text of an HTML page."""

    _SKIP = {"script", "style", "noscript", "template", "svg"}
    _BREAK = {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skipping += 1
        elif tag in self._BREAK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")  # Keep table cells apart.

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skipping:
            self._skipping -= 1
        elif tag in self._BREAK:
            self.parts.append("\n")  # Text after a closed block starts a new line.

    def handle_data(self, data):
        if not self._skipping:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html)
    lines = (" ".join(line.split()) for line in "".join(extractor.parts).splitlines())
    return "\n".join(line for line in lines if line)


def _check_public(url: str) -> None:
    """Refuse addresses that are not on the public internet.

    A web page could otherwise talk the agent into reading services on this
    computer or the local network.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Only http and https addresses can be fetched.")
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror as err:
        raise ValueError(f"Could not find {parts.hostname}.") from err
    for entry in found:
        if not ipaddress.ip_address(entry[4][0]).is_global:
            raise ValueError("That address is on this computer or a private network, which this tool may not read.")


def _is_text(media_type: str) -> bool:
    """True for content that reads as text. Office files, for instance, merely have "xml" in their type."""
    return (
        media_type.startswith("text/")
        or media_type in ("application/json", "application/xml", "application/xhtml+xml")
        or media_type.endswith(("+json", "+xml"))
    )


def _download(url: str) -> tuple[str, str]:
    """Fetch a page as (media type, text). Raises ValueError or an httpx error when it can't."""
    deadline = time.monotonic() + MAX_SECONDS
    with httpx.Client(timeout=20, follow_redirects=False, headers={"User-Agent": "chatbot-harness"}) as client:
        for _ in range(6):
            _check_public(url)  # Every hop is checked, so a redirect can't lead inside.
            with client.stream("GET", url) as response:
                if response.is_redirect and response.headers.get("location"):
                    url = urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()
                kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if not _is_text(kind):
                    raise ValueError(f"it holds {kind or 'something that is not text'}, which can't be read as text")
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_DOWNLOAD:
                        break
                    if time.monotonic() > deadline:
                        raise ValueError("it took too long to download")
                try:
                    return kind, body.decode(response.encoding or "utf-8", errors="replace")
                except LookupError:  # The server named an encoding that doesn't exist.
                    return kind, body.decode("utf-8", errors="replace")
    raise ValueError("too many redirects")


@tool
def fetch_url(url: str) -> str:
    """Download a public web page and return its readable text. Use it to read a page the user links to."""
    try:
        kind, text = _download(url.strip())
    except (ValueError, httpx.HTTPError, httpx.InvalidURL) as err:
        return f"Could not fetch that page: {err}"
    if "html" in kind:
        text = html_to_text(text)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n\n[The page continues; only the first part is shown.]"


# --- files in the workspace -------------------------------------------------------


def _workspace_path(path: str) -> Path:
    """Resolve a path inside the workspace, refusing anything that escapes it."""
    root = paths.workspace_dir().resolve()
    target = (root / path).resolve()
    if target != root and root not in target.parents:
        raise ValueError("Files can only be read and written inside the workspace folder.")
    return target


@tool
def list_files() -> str:
    """List the files in the workspace folder, the place where you can keep notes, drafts and results."""
    root = paths.workspace_dir().resolve()
    files = sorted(str(file.relative_to(root)) for file in root.rglob("*") if file.is_file())
    return "\n".join(files) if files else "The workspace is empty."


@tool
def read_file(path: str) -> str:
    """Read a text file from the workspace folder. `path` is relative to the workspace."""
    try:
        text = _workspace_path(path).read_text(encoding="utf-8")
    except (ValueError, OSError, UnicodeDecodeError) as err:
        return f"Could not read that file: {err}"
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n\n[The file continues; only the first part is shown.]"


@tool
def write_file(path: str, content: str) -> str:
    """Create or replace a text file in the workspace folder. `path` is relative to the workspace."""
    try:
        target = _workspace_path(path)
        data = content.encode("utf-8")  # Before touching the file, so text that can't be saved leaves it intact.
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    except (ValueError, OSError) as err:
        return f"Could not write that file: {err}"
    return f"Saved {path} ({len(content)} characters)."


# --- the set ----------------------------------------------------------------------

BUILT_IN: dict[str, BaseTool] = {
    tool_.name: tool_ for tool_ in (current_time, calculate, fetch_url, list_files, read_file, write_file)
}


def enabled() -> list[BaseTool]:
    """The built-in tools the agent may use: all of them except the ones switched off."""
    off = set(settings.load()["disabled_tools"])
    return [tool_ for name, tool_ in BUILT_IN.items() if name not in off]


def set_enabled(name: str, on: bool) -> None:
    off = set(settings.load()["disabled_tools"])
    off.discard(name) if on else off.add(name)
    settings.update(disabled_tools=sorted(off))
