"""The chat page end to end, driven headlessly against the scripted model server.

The app is opened through its entry script, so the navigation is part of what is tested.
"""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from harness import chats, settings, skills

PAGE = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")


@pytest.fixture
def app(model_server):
    """The chat page, freshly opened with the scripted model chosen."""
    settings.update(model="mock/mock-large")
    return open_page()


def open_page():
    page = AppTest.from_file(PAGE, default_timeout=60).run()
    assert not page.exception
    return page


def say(page, message):
    page.chat_input[0].set_value(message).run()
    assert not page.exception
    return page


def press(page, label):
    next(button for button in (*page.sidebar.button, *page.button) if label in button.label).click().run()
    assert not page.exception
    return page


def shown(page):
    return [element.value for element in page.markdown]


def test_start_screen_has_the_model_chosen_and_nothing_saved(app):
    assert any("What can I help with?" in title.value for title in app.title)
    assert [box.value for box in app.sidebar.selectbox] == ["mock", "mock-large"]
    assert not app.chat_input[0].disabled
    assert chats.list_chats() == []


def test_question_and_answer_are_drawn_and_saved(app):
    say(app, "hello there")
    (saved,) = chats.list_chats()
    assert saved.title == "hello there"
    chat = chats.load(saved.id)
    assert [message["role"] for message in chat.messages] == ["user", "assistant"]
    assert "You said: hello there" in chat.messages[1]["content"] and chat.model == "mock/mock-large"
    assert len(app.chat_message) == 2 and any("You said: hello there" in text for text in shown(app))
    assert any("hello there" in button.label for button in app.sidebar.button)


def test_tool_steps_are_saved_and_sent_back_on_the_next_turn(app, model_server):
    say(app, "hello there")
    say(app, '[[tool:calculate {"expression": "6*7"}]]')
    chat = chats.load(chats.list_chats()[0].id)
    assert [m["role"] for m in chat.messages] == ["user", "assistant", "user", "assistant", "tool", "assistant"]
    assert any("Tool result: 42" in text for text in shown(app))
    assert chat.title == "hello there"  # The title comes from the first message only.
    assert [m["role"] for m in model_server.requests[-1]["messages"]][-2:] == ["assistant", "tool"]


def test_new_chat_starts_empty_and_old_chats_can_be_reopened(app):
    say(app, "first chat")
    press(app, "New chat")
    assert len(app.chat_message) == 0 and any("What can I help with?" in title.value for title in app.title)
    say(app, "second chat")
    assert [chat.title for chat in chats.list_chats()] == ["second chat", "first chat"]
    press(app, "first chat")
    assert len(app.chat_message) == 2 and any("You said: first chat" in text for text in shown(app))


def test_saved_chats_are_listed_in_a_new_browser_session(app):
    say(app, "remember me")
    again = open_page()
    assert any("remember me" in button.label for button in again.sidebar.button)
    assert len(again.chat_message) == 0  # A new session opens on a new chat.


def test_skill_asked_for_with_a_slash_is_stored_and_sent(app, model_server):
    skills.save("haiku-writer", "Write a haiku when asked for a poem.", "Write three lines: 5, 7, 5 syllables.")
    say(app, "/haiku-writer about rain")
    chat = chats.load(chats.list_chats()[0].id)
    assert chat.messages[0] == {"role": "user", "content": "about rain", "skill": "haiku-writer"}
    assert "5, 7, 5 syllables" in model_server.requests[-1]["messages"][-1]["content"]


def test_unknown_slash_name_is_an_ordinary_message(app):
    say(app, "/not-a-skill hello")
    chat = chats.load(chats.list_chats()[0].id)
    assert chat.messages[0] == {"role": "user", "content": "/not-a-skill hello"}


def test_failing_model_shows_the_error_and_keeps_it_with_the_chat(app):
    app.sidebar.selectbox[1].set_value("mock-broken").run()
    say(app, "will fail")
    chat = chats.load(chats.list_chats()[0].id)
    assert chat.messages[-1]["error"] and "(500)" in chat.messages[-1]["content"]
    assert any("(500)" in error.value for error in app.error)
    assert settings.load()["model"] == "mock/mock-broken"  # New chats start on the model used last.


def test_interrupted_answer_can_be_tried_again(app):
    interrupted = chats.Chat(model="mock/mock-large", messages=[{"role": "user", "content": "unanswered"}])
    chats.save(interrupted)
    page = open_page()
    press(page, "unanswered")
    assert any("interrupted" in caption.value for caption in page.caption)
    press(page, "Try again")
    assert [message["role"] for message in chats.load(interrupted.id).messages] == ["user", "assistant"]


def test_without_a_model_the_input_is_off_and_nothing_crashes(model_server, monkeypatch):
    # No default model, and a service picked that offers nothing to choose from.
    import ui

    monkeypatch.setattr(ui, "available_models", lambda connection: ([], "unreachable"))
    page = open_page()
    assert page.chat_input[0].disabled
    assert any("Choose a model" in text for text in shown(page))
