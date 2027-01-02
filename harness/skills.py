"""Skills: reusable instructions the agent loads only when a task calls for them.

A skill is a folder holding a SKILL.md file, the same format as Agent Skills in
Claude: a YAML header with `name` and `description`, then the instructions. The
agent always sees each skill's name and description, and reads the instructions
with its `load_skill` tool when they are relevant.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from harness import frontmatter, paths, settings


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    path: Path


def _file(name: str) -> Path:
    return paths.skills_dir() / frontmatter.check_name(name) / "SKILL.md"


def exists(name: str) -> bool:
    """True when a SKILL.md is on disk under this name, even one too incomplete to be listed."""
    return frontmatter.is_name(name.strip()) and _file(name).exists()


def list_skills() -> list[Skill]:
    """Every usable skill on disk, by name.

    A folder is skipped when its name isn't a valid skill name or its SKILL.md has
    no description, since the agent chooses skills by their description.
    """
    found = []
    for file in sorted(paths.skills_dir().glob("*/SKILL.md")):
        meta, body = frontmatter.read(file)
        description = str(meta.get("description") or "").strip()
        if frontmatter.is_name(file.parent.name) and description:
            found.append(Skill(file.parent.name, description, body, file))
    return found


def get(name: str) -> Skill | None:
    return next((skill for skill in list_skills() if skill.name == name), None)


def enabled() -> list[Skill]:
    """The skills the agent may use: all of them except the ones switched off."""
    off = set(settings.load()["disabled_skills"])
    return [skill for skill in list_skills() if skill.name not in off]


def set_enabled(name: str, on: bool) -> None:
    off = set(settings.load()["disabled_skills"])
    off.discard(name) if on else off.add(name)
    settings.update(disabled_skills=sorted(off))


def save(name: str, description: str, body: str) -> Skill:
    """Create or replace a skill. Raises ValueError when the name or description can't be used."""
    file = _file(name)
    name = name.strip()
    description = " ".join(description.split())
    if not description:
        raise ValueError("Describe when the skill should be used; the agent decides from this.")
    # Keep header fields this app doesn't use (a licence, say) when editing an imported skill.
    extra = {key: value for key, value in frontmatter.read(file)[0].items() if key not in ("name", "description")}
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(frontmatter.join({"name": name, "description": description, **extra}, body), encoding="utf-8")
    return Skill(name, description, body.strip(), file)


def delete(name: str) -> None:
    folder = _file(name).parent
    if folder.is_dir():
        shutil.rmtree(folder)
    set_enabled(name, True)  # Forget the "switched off" mark along with the skill.


def prompt_section(skills: list[Skill]) -> str:
    """The part of the system prompt that tells the agent which skills exist."""
    if not skills:
        return ""
    lines = [
        "# Skills",
        "You have skills: instructions written for particular kinds of task. When a request matches a "
        "skill's description, call `load_skill` with its name before you start, then follow what it says.",
        "",
    ]
    lines += [f"- `{skill.name}`: {skill.description}" for skill in skills]
    return "\n".join(lines)
