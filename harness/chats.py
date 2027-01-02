"""Saved chats: one JSON file per conversation in the harness home folder.

Messages are stored in a small, provider-neutral shape so a chat can be reopened
with any model:

    {"role": "user", "content": "...", "skill": "optional-skill-name"}
    {"role": "assistant", "content": "...", "tool_calls": [{"id", "name", "args"}], "model": "..."}
    {"role": "tool", "tool_call_id": "...", "name": "...", "content": "...", "error": false}
    {"role": "notice", "content": "..."}   # Shown in the chat, never sent to the model
"""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from harness import paths
from harness.settings import read_json, write_json

UNTITLED = "New chat"
ID_RE = re.compile(r"^[a-f0-9]{8,32}$")


def _now() -> str:
    # Milliseconds, so chats saved in the same second still list in order.
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class Chat:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = UNTITLED
    created: str = field(default_factory=_now)
    updated: str = field(default_factory=_now)
    model: str = ""  # "connection/model" last used in this chat
    messages: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class ChatInfo:
    """What the list of chats needs to know about one chat."""

    id: str
    title: str
    updated: str


def _path(chat_id: str) -> Path:
    if not ID_RE.match(chat_id):
        raise ValueError(f"Not a chat id: {chat_id!r}")
    return paths.chats_dir() / f"{chat_id}.json"


def title_from(text: str, limit: int = 60) -> str:
    """A chat title made from its first message."""
    line = " ".join(text.split())
    if len(line) <= limit:
        return line or UNTITLED
    cut = line[:limit]
    if line[limit] != " " and " " in cut:  # The limit falls inside a word: drop the broken word.
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" .,;:") + "…"


def save(chat: Chat) -> None:
    """Write the chat to disk, stamping it as just updated."""
    chat.updated = _now()
    if chat.title == UNTITLED:
        first = next((m["content"] for m in chat.messages if m.get("role") == "user" and m.get("content")), "")
        if first:
            chat.title = title_from(first)
    write_json(_path(chat.id), asdict(chat))


def load(chat_id: str) -> Chat | None:
    """Read a chat, or None when it doesn't exist or can't be read."""
    try:
        data = read_json(_path(chat_id), None)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
        return None
    known = {name: data[name] for name in ("id", "title", "created", "updated", "model", "messages") if name in data}
    return Chat(**{**known, "id": chat_id})


def delete(chat_id: str) -> None:
    _path(chat_id).unlink(missing_ok=True)


def rename(chat_id: str, title: str) -> None:
    chat = load(chat_id)
    if chat and title.strip():
        chat.title = title.strip()
        updated = chat.updated
        write_json(_path(chat.id), {**asdict(chat), "updated": updated})  # Renaming doesn't reorder the list.


def list_chats() -> list[ChatInfo]:
    """Every saved chat, most recently updated first."""
    found = []
    for file in paths.chats_dir().glob("*.json"):
        data = read_json(file, None)
        # The same conditions as `load`, so every chat listed can be opened.
        if isinstance(data, dict) and isinstance(data.get("messages"), list) and ID_RE.match(file.stem):
            found.append(ChatInfo(file.stem, str(data.get("title") or UNTITLED), str(data.get("updated") or "")))
    return sorted(found, key=lambda info: info.updated, reverse=True)


def group_by_age(chats: list[ChatInfo], now: datetime | None = None) -> list[tuple[str, list[ChatInfo]]]:
    """Group chats the way chat apps list them: Today, Yesterday, Previous 7 days, Older."""
    today = (now or datetime.now().astimezone()).date()
    groups: dict[str, list[ChatInfo]] = {"Today": [], "Yesterday": [], "Previous 7 days": [], "Older": []}
    for info in chats:
        try:
            day = datetime.fromisoformat(info.updated).astimezone().date()
        except ValueError:
            day = None
        if day is None or day < today - timedelta(days=7):
            groups["Older"].append(info)
        elif day >= today:
            groups["Today"].append(info)
        elif day == today - timedelta(days=1):
            groups["Yesterday"].append(info)
        else:
            groups["Previous 7 days"].append(info)
    return [(label, items) for label, items in groups.items() if items]


def export_markdown(chat: Chat) -> str:
    """The conversation as Markdown, for downloading."""
    lines = [f"# {chat.title}", ""]
    for message in chat.messages:
        role, content = message.get("role"), message.get("content") or ""
        if role == "user":
            lines += ["## You", "", content, ""]
        elif role == "assistant":
            for call in message.get("tool_calls") or []:
                lines += [f"*Used tool `{call.get('name')}`*", ""]
            if content:
                lines += ["## Assistant", "", content, ""]
    return "\n".join(lines).rstrip() + "\n"
