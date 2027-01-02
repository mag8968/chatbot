from datetime import datetime, timedelta

import pytest

from harness import chats, paths
from harness.chats import Chat, ChatInfo


def user(text):
    return {"role": "user", "content": text}


@pytest.fixture
def clock(monkeypatch):
    """Control the time stamped on saved chats."""
    now = {"value": "2026-03-01T10:00:00+00:00"}
    monkeypatch.setattr(chats, "_now", lambda: now["value"])
    return now


def test_new_chat_ids_are_valid_and_unique():
    ids = {Chat().id for _ in range(50)}
    assert len(ids) == 50
    assert all(chats.ID_RE.fullmatch(chat_id) for chat_id in ids)


def test_save_then_load_round_trips():
    messages = [
        user("Héllo"),
        {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "name": "calculate", "args": {"a": 1}}]},
        {"role": "tool", "tool_call_id": "1", "name": "calculate", "content": "2", "error": False},
        {"role": "notice", "content": "note"},
    ]
    chat = Chat(model="groq/llama", messages=messages)
    chats.save(chat)
    assert chats.load(chat.id) == chat


def test_save_stamps_the_update_time(clock):
    chat = Chat(updated="2000-01-01T00:00:00+00:00")
    chats.save(chat)
    assert chats.load(chat.id).updated == clock["value"]


def test_title_comes_from_the_first_user_message():
    chat = Chat(messages=[{"role": "notice", "content": "hi"}, user(""), user("Plan my trip"), user("Other")])
    chats.save(chat)
    assert chat.title == "Plan my trip"


def test_title_is_not_overwritten_once_set():
    chat = Chat(messages=[user("First")])
    chats.save(chat)
    chat.messages.insert(0, user("Changed"))
    chats.save(chat)
    assert chats.load(chat.id).title == "First"


def test_chat_without_user_text_stays_untitled():
    chat = Chat()
    chats.save(chat)
    assert chat.title == "New chat"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Short title", "Short title"),
        ("  spread \n\t over   lines ", "spread over lines"),
        ("", "New chat"),
        (" \n ", "New chat"),
        ("x" * 60, "x" * 60),
        ("x" * 80, "x" * 60 + "…"),
    ],
)
def test_title_from(text, expected):
    assert chats.title_from(text) == expected


def test_long_title_is_cut_at_a_word():
    assert chats.title_from("alpha bravo, charlie delta", limit=15) == "alpha bravo…"


def test_title_keeps_a_word_that_ends_at_the_limit():
    assert chats.title_from("aaaa bbbb cccc", limit=9) == "aaaa bbbb…"


def test_list_is_newest_first(clock):
    for day, title in (("02", "middle"), ("03", "newest"), ("01", "oldest")):
        clock["value"] = f"2026-03-{day}T10:00:00+00:00"
        chats.save(Chat(title=title))
    assert [info.title for info in chats.list_chats()] == ["newest", "middle", "oldest"]


def test_list_skips_junk_files():
    chat = Chat(title="real")
    chats.save(chat)
    folder = paths.chats_dir()
    (folder / "abcdef123456.json").write_text("{broken")
    (folder / "abcdef654321.json").write_text("[]")
    (folder / "notes.json").write_text('{"title": "bad name"}')
    (folder / "abcdef000000.txt").write_text("{}")
    assert [info.id for info in chats.list_chats()] == [chat.id]


def test_every_listed_chat_can_be_opened():
    (paths.chats_dir() / "abcdef123456.json").write_text('{"title": "no messages"}')
    assert all(chats.load(info.id) is not None for info in chats.list_chats())


def test_rename_keeps_the_update_time(clock):
    chat = Chat(messages=[user("hi")])
    chats.save(chat)
    clock["value"] = "2026-04-01T10:00:00+00:00"
    chats.rename(chat.id, "  Better name  ")
    renamed = chats.load(chat.id)
    assert renamed.title == "Better name"
    assert renamed.updated == "2026-03-01T10:00:00+00:00"
    assert renamed.messages == chat.messages


def test_rename_ignores_blank_titles():
    chat = Chat(title="keep")
    chats.save(chat)
    chats.rename(chat.id, "   ")
    assert chats.load(chat.id).title == "keep"


def test_rename_of_a_missing_chat_creates_nothing():
    chats.rename("abcdef123456", "x")
    assert chats.list_chats() == []


def test_delete():
    chat = Chat()
    chats.save(chat)
    chats.delete(chat.id)
    assert chats.load(chat.id) is None
    chats.delete(chat.id)


@pytest.mark.parametrize("chat_id", ["abcdef123456", "../x", "", "ABCDEF123456", "abc", "abcdef12/../x"])
def test_load_of_missing_or_malformed_id_is_none(chat_id):
    assert chats.load(chat_id) is None


def test_delete_refuses_a_path_as_id():
    with pytest.raises(ValueError):
        chats.delete("../settings")


@pytest.mark.parametrize("content", ["{broken", "[]", "{}", '{"messages": "no"}'])
def test_load_of_a_damaged_file_is_none(content):
    (paths.chats_dir() / "abcdef123456.json").write_text(content)
    assert chats.load("abcdef123456") is None


def test_load_trusts_the_file_name_over_the_stored_id():
    (paths.chats_dir() / "abcdef123456.json").write_text('{"id": "../x", "extra": 1, "messages": []}')
    assert chats.load("abcdef123456").id == "abcdef123456"


def test_group_by_age():
    now = datetime(2026, 3, 20, 12, 0).astimezone()

    def info(days_ago):
        return ChatInfo(str(days_ago), "t", (now - timedelta(days=days_ago)).isoformat())

    items = [info(days) for days in (0, 1, 2, 7, 8)]
    grouped = [(label, [item.id for item in group]) for label, group in chats.group_by_age(items, now)]
    assert grouped == [
        ("Today", ["0"]),
        ("Yesterday", ["1"]),
        ("Previous 7 days", ["2", "7"]),
        ("Older", ["8"]),
    ]


def test_group_by_age_omits_empty_groups_and_keeps_undated_chats():
    now = datetime(2026, 3, 20, 12, 0).astimezone()
    undated = ChatInfo("a", "t", "")
    assert chats.group_by_age([undated], now) == [("Older", [undated])]
    assert chats.group_by_age([], now) == []


def test_export_markdown():
    chat = Chat(
        title="My chat",
        messages=[
            user("What is 2+2?"),
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "name": "calculate", "args": {}}]},
            {"role": "tool", "tool_call_id": "1", "name": "calculate", "content": "RAW RESULT"},
            {"role": "assistant", "content": "It is 4."},
            {"role": "notice", "content": "INTERNAL NOTE"},
        ],
    )
    text = chats.export_markdown(chat)
    assert text.startswith("# My chat\n")
    assert text.endswith("It is 4.\n")
    assert "## You\n\nWhat is 2+2?" in text
    assert "*Used tool `calculate`*" in text
    assert "## Assistant\n\nIt is 4." in text
    assert "RAW RESULT" not in text and "INTERNAL NOTE" not in text


def test_timestamps_have_milliseconds():
    assert len(Chat().updated.split(".")[1].split("+")[0]) == 3
