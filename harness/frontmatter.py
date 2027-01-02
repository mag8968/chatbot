"""Markdown files that start with a YAML header between `---` lines.

Skills and sub-agents are both stored this way, the same format Claude and other
agent tools use.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME = 64


def split(text: str) -> tuple[dict[str, Any], str]:
    """Return the header as a dict and the Markdown that follows it.

    The header starts on the first line with `---` and ends at the next line that is
    only `---`. Later `---` lines belong to the body.
    """
    lines = text.splitlines(keepends=True)
    if not lines or not _is_rule(lines[0]):
        return {}, text.strip()
    closing = next((index for index in range(1, len(lines)) if _is_rule(lines[index])), None)
    if closing is None:
        return {}, text.strip()
    try:
        meta = yaml.safe_load("".join(lines[1:closing]))
    except (yaml.YAMLError, ValueError):  # ValueError: YAML that parses but can't exist, like month 13.
        meta = None
    return (meta if isinstance(meta, dict) else {}), "".join(lines[closing + 1 :]).strip()


def _is_rule(line: str) -> bool:
    return line.rstrip("\r\n").rstrip(" \t") == "---"


def read(path: Path) -> tuple[dict[str, Any], str]:
    """Read a file's header and body. A file that can't be read comes back empty instead of raising."""
    try:
        # utf-8-sig drops the invisible mark some editors put at the start of a file.
        return split(path.read_text(encoding="utf-8-sig", errors="replace"))
    except OSError:
        return {}, ""


def join(meta: dict[str, Any], body: str) -> str:
    header = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000).strip()
    return f"---\n{header}\n---\n\n{body.strip()}\n"


def is_name(name: str) -> bool:
    """True for names made of lowercase letters, digits and single hyphens, at most 64 characters."""
    return bool(NAME_RE.match(name)) and len(name) <= MAX_NAME


def check_name(name: str) -> str:
    """Return the name if it is valid. Raises ValueError otherwise."""
    name = name.strip()
    if not is_name(name):
        raise ValueError("Use lowercase letters, digits and hyphens for the name, for example `meeting-notes`.")
    return name
