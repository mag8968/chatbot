"""Sub-agents: helpers the main agent can hand a task to.

Each sub-agent is a Markdown file with a YAML header (`name`, `description`, and
optionally `model`), followed by its instructions. Giving a sub-agent a smaller,
cheaper model lets the main model keep the hard thinking and delegate the rest.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from harness import frontmatter, paths


@dataclass(frozen=True)
class SubAgent:
    name: str
    description: str
    model: str  # "connection/model", or "" to use the helper model from the settings
    prompt: str
    path: Path


def _file(name: str) -> Path:
    return paths.agents_dir() / f"{frontmatter.check_name(name)}.md"


def exists(name: str) -> bool:
    """True when a file is on disk under this name, even one too incomplete to be listed."""
    return frontmatter.is_name(name.strip()) and _file(name).exists()


def list_agents() -> list[SubAgent]:
    """Every usable sub-agent on disk, by name.

    A file is skipped when its name isn't valid or it has no description, since the
    main agent chooses a sub-agent by its description.
    """
    found = []
    for file in sorted(paths.agents_dir().glob("*.md")):
        meta, body = frontmatter.read(file)
        description = str(meta.get("description") or "").strip()
        if frontmatter.is_name(file.stem) and description:
            found.append(SubAgent(file.stem, description, str(meta.get("model") or "").strip(), body, file))
    return found


def get(name: str) -> SubAgent | None:
    return next((agent for agent in list_agents() if agent.name == name), None)


def save(name: str, description: str, prompt: str, model: str = "") -> SubAgent:
    """Create or replace a sub-agent. Raises ValueError when something required is missing."""
    file = _file(name)
    name, model = name.strip(), model.strip()
    description = " ".join(description.split())
    if not description:
        raise ValueError("Describe what to delegate to this sub-agent; the main agent decides from this.")
    if not prompt.strip():
        raise ValueError("Write the sub-agent's instructions.")
    # Keep header fields this app doesn't use when editing an imported file.
    known = ("name", "description", "model")
    extra = {key: value for key, value in frontmatter.read(file)[0].items() if key not in known}
    meta = {"name": name, "description": description, **({"model": model} if model else {}), **extra}
    file.write_text(frontmatter.join(meta, prompt), encoding="utf-8")
    return SubAgent(name, description, model, prompt.strip(), file)


def delete(name: str) -> None:
    _file(name).unlink(missing_ok=True)
