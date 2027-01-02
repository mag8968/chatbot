"""The Models, Skills, Agents and Tools pages, opened through the app's entry script."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from harness import mcp, models, settings, skills, subagents

ENTRY = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
SECRET = "test-key-123"


@pytest.fixture(autouse=True)
def no_model_lists(monkeypatch):
    """Keep the pages from asking any service for its models."""
    import ui

    monkeypatch.setattr(ui, "available_models", lambda connection: ([], "not asked in tests"))


def open_page(name):
    app = AppTest.from_file(ENTRY, default_timeout=30).run()
    app.switch_page(f"app_pages/{name}.py").run()
    assert not app.exception
    return app


def everything_drawn(node):
    """All the text the page sends to the browser, to search for things that must not be there."""
    found = [str(node.proto)] if getattr(node, "proto", None) is not None else []
    for child in getattr(node, "children", {}).values():
        found.append(everything_drawn(child))
    return "\n".join(found)


@pytest.mark.parametrize("name", ["models", "skills", "agents", "tools"])
def test_page_opens_empty_and_with_content(name):
    assert [title.value for title in open_page(name).title] == [name.capitalize()]
    skills.save("meeting-notes", "Use for raw meeting notes.", "Summarise them.")
    subagents.save("researcher", "Reads pages.", "You read pages.", "ollama/some-model")
    mcp.add_server("files", {"command": "npx", "args": ["-y", "some-server"], "env": {"TOKEN": SECRET}})
    models.add_custom("My server", "localhost:8000", True)
    settings.update(model="ollama/some-model", helper_model="ollama/small")
    assert [title.value for title in open_page(name).title] == [name.capitalize()]


def test_models_page_saves_a_key_without_ever_showing_it():
    app = open_page("models")
    assert not models.is_ready(models.connections()["groq"])
    app.text_input(key="models_key_groq").set_value(SECRET)
    next(b for b in app.button if b.label == "Save" and "groq" in (b.proto.form_id or "")).click().run()
    assert not app.exception and models.is_ready(models.connections()["groq"])
    assert app.text_input(key="models_key_groq").value == ""
    assert SECRET not in everything_drawn(app._tree)
    assert any("Groq" in panel.label and "saved key" in panel.label for panel in app.expander)


def test_skills_page_creates_a_skill_and_refuses_a_bad_name():
    app = open_page("skills")
    app.text_input(key="new_skill_name").set_value("Not A Name")
    app.text_input(key="new_skill_description").set_value("Use for poems.")
    app.text_area(key="new_skill_body").set_value("Write three lines.")
    app.button(key="new_skill_create").click().run()
    assert not app.exception and any("lowercase" in error.value for error in app.error)
    app.text_input(key="new_skill_name").set_value("haiku-writer")
    app.button(key="new_skill_create").click().run()
    assert not app.exception and skills.get("haiku-writer").body == "Write three lines."
    app.toggle(key="skill_on:haiku-writer").set_value(False).run()
    assert settings.load()["disabled_skills"] == ["haiku-writer"]


def test_agents_page_saves_instructions_and_creates_a_sub_agent():
    app = open_page("agents")
    app.text_area(key="main_instructions").set_value("Answer briefly.")
    app.button(key="main_instructions_save").click().run()
    assert not app.exception and settings.load()["instructions"] == "Answer briefly."
    app.text_input(key="new_agent_name").set_value("summarizer")
    app.text_input(key="new_agent_description").set_value("Condenses long texts.")
    app.text_area(key="new_agent_prompt").set_value("You summarise.")
    app.button(key="new_agent_create").click().run()
    created = subagents.get("summarizer")
    assert not app.exception and (created.description, created.model) == ("Condenses long texts.", "")


def test_tools_page_switches_a_tool_off_and_adds_a_server_without_showing_its_secrets():
    app = open_page("tools")
    app.toggle(key="tools_builtin_fetch_url").set_value(False).run()
    assert settings.load()["disabled_tools"] == ["fetch_url"]
    app.text_input(key="tools_new_name").set_value("files")
    app.text_input(key="tools_new_command").set_value("npx -y some-server '/my folder'")
    app.text_area(key="tools_new_env").set_value(f"TOKEN={SECRET}")
    app.button(key="tools_add").click().run()
    assert not app.exception
    assert mcp.load_servers()["files"] == {
        "command": "npx", "args": ["-y", "some-server", "/my folder"], "env": {"TOKEN": SECRET}
    }
    drawn = everything_drawn(app._tree)
    assert SECRET not in drawn and "TOKEN" in drawn
