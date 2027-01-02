"""Where the harness keeps its files.

Each location can be moved with an environment variable, which is how the tests
keep their data away from real chats and settings.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _dir(path: Path, mode: int = 0o777) -> Path:
    path = path.expanduser()
    path.mkdir(mode=mode, parents=True, exist_ok=True)
    return path


def home() -> Path:
    """Private data: settings, saved chats, MCP servers and the agent's workspace. Never committed.

    When this creates the folder, only its owner can open it.
    """
    return _dir(Path(os.environ.get("HARNESS_HOME") or ROOT / ".harness"), mode=0o700)


def chats_dir() -> Path:
    return _dir(home() / "chats")


def workspace_dir() -> Path:
    """The only folder the agent's file tools can read and write."""
    return _dir(home() / "workspace")


def skills_dir() -> Path:
    """One folder per skill, each holding a SKILL.md."""
    return _dir(Path(os.environ.get("HARNESS_SKILLS") or ROOT / "skills"))


def agents_dir() -> Path:
    """One Markdown file per sub-agent."""
    return _dir(Path(os.environ.get("HARNESS_AGENTS") or ROOT / "agents"))
