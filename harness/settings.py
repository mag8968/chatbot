"""User settings, kept as one small JSON file in the harness home folder."""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

from harness import paths

DEFAULTS: dict[str, Any] = {
    # "connection/model" used for new chats, e.g. "groq/llama-3.3-70b-versatile".
    "model": "",
    # A smaller, cheaper model for sub-agents that don't name their own.
    "helper_model": "",
    # Extra instructions added to the main agent's system prompt.
    "instructions": "",
    "disabled_tools": [],
    "disabled_skills": [],
    # Servers the user added: id -> {"name", "base_url", "needs_key"}.
    "connections": {},
}


def _path() -> Path:
    return paths.home() / "settings.json"


def write_json(path: Path, data: Any, *, private: bool = False) -> None:
    """Write JSON through a temporary file, so a crash never leaves a half-written file.

    `private` makes the file readable by its owner only, for files that can hold secrets.
    """
    temporary = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    if private:
        os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def read_json(path: Path, default: Any) -> Any:
    """Read JSON, falling back to `default` when the file is missing or damaged."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict[str, Any]:
    """Every setting. Values that are missing or of the wrong kind in the file come back as the default."""
    merged = copy.deepcopy(DEFAULTS)
    stored = read_json(_path(), {})
    if isinstance(stored, dict):
        for key, default in DEFAULTS.items():
            value = stored.get(key)
            if not isinstance(value, type(default)):
                continue
            if isinstance(value, list):  # Lists here hold names.
                value = [item for item in value if isinstance(item, str)]
            elif isinstance(value, dict):  # Mappings here hold one entry per name.
                value = {name: entry for name, entry in value.items() if isinstance(entry, dict)}
            merged[key] = value
    return merged


def save(settings: dict[str, Any]) -> None:
    write_json(_path(), {key: settings.get(key, default) for key, default in DEFAULTS.items()})


def update(**changes: Any) -> dict[str, Any]:
    """Change some settings and return all of them."""
    settings = load()
    settings.update(changes)
    save(settings)
    return load()
