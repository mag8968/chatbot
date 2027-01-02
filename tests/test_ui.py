import pytest
from streamlit.testing.v1 import AppTest

import ui
from harness import keys, models


def picker_script(value="", optional=False, key="m"):
    import streamlit as st

    import ui

    st.session_state["result"] = ui.model_picker(key, value, optional=optional, none_label="No helper")
    st.session_state["picked"] = ui.picked_service(key)


@pytest.fixture(autouse=True)
def fresh_cache():
    ui._models.clear()
    yield
    ui._models.clear()


@pytest.fixture
def lists(monkeypatch):
    """Per-service answers for the model list: (names, error). Services not named have no models."""
    answers = {}
    monkeypatch.setattr(ui, "available_models", lambda c: answers.get(c.id, ([], "unreachable")))
    return answers


def run(**kwargs):
    app = AppTest.from_function(picker_script, kwargs=kwargs, default_timeout=30).run()
    assert not app.exception
    return app


def result(app):
    return app.session_state["result"]


def names_of(*ids):
    return [models.connections()[i].name for i in ids]


def test_only_ready_services_are_offered(lists):
    app = run()
    assert app.selectbox[0].options == names_of("pollinations", "ollama", "lmstudio")
    keys.save("groq", "made-up")
    assert run().selectbox[0].options == names_of("groq", "pollinations", "ollama", "lmstudio")


def test_saved_service_without_its_key_is_still_offered(lists):
    app = run(value="openai/gpt-x")
    assert app.selectbox[0].value == "openai"
    assert "OpenAI (needs an API key)" in app.selectbox[0].options
    assert app.text_input[0].value == "gpt-x"
    assert "needs an API key" in app.caption[0].value
    assert result(app) == "openai/gpt-x"


def test_unknown_saved_service_is_ignored(lists):
    assert run(value="gone/model").selectbox[0].value == "pollinations"


def test_optional_puts_none_first_and_returns_nothing(lists):
    app = run(optional=True)
    assert app.selectbox[0].options[0] == "No helper"
    assert app.selectbox[0].value == ""
    assert result(app) == ""
    assert len(app.selectbox) == 1 and len(app.text_input) == 0


def test_saved_model_is_preselected(lists):
    lists["ollama"] = (["a", "b", "c"], "")
    app = run(value="ollama/b")
    assert app.selectbox[1].value == "b"
    assert result(app) == "ollama/b"


def test_saved_model_missing_from_the_list_is_kept(lists):
    lists["ollama"] = (["a"], "")
    app = run(value="ollama/old")
    assert app.selectbox[1].options == ["old", "a"]
    assert result(app) == "ollama/old"


def test_single_model_is_selected(lists):
    lists["pollinations"] = (["only"], "")
    assert result(run()) == "pollinations/only"


def test_several_models_need_a_choice(lists):
    lists["pollinations"] = (["a", "b"], "")
    app = run()
    assert app.selectbox[1].value is None
    assert result(app) == ""
    app.selectbox[1].select("b").run()
    assert result(app) == "pollinations/b"


def test_failed_list_offers_a_text_box_with_the_reason(lists):
    lists["ollama"] = ([], "Ollama is not running.")
    app = run(value="ollama/qwen")
    assert app.text_input[0].value == "qwen"
    assert "Couldn't load the model list. Ollama is not running." in app.caption[0].value
    assert result(app) == "ollama/qwen"
    app.text_input[0].input("  llama  ").run()
    assert result(app) == "ollama/llama"


@pytest.mark.parametrize("loads_first", [True, False])
def test_list_can_start_or_stop_loading_between_runs(lists, loads_first):
    loaded, failed = (["a", "b"], ""), ([], "down")
    lists["ollama"] = loaded if loads_first else failed
    app = run(value="ollama/a")
    for answer in (failed, loaded, failed) if loads_first else (loaded, failed, loaded):
        lists["ollama"] = answer
        app.run()
        assert not app.exception
        assert result(app) == "ollama/a"


def test_picked_service_is_known_before_a_model_is(lists):
    app = run(optional=True)
    assert app.session_state["picked"] == ""
    app.selectbox[0].select("ollama").run()
    assert app.session_state["picked"] == "ollama"
    assert result(app) == ""


def test_no_service_at_all(lists, monkeypatch):
    monkeypatch.setattr(models, "is_ready", lambda connection: False)
    app = run()
    assert "No model service is set up yet" in app.caption[0].value
    assert result(app) == ""


def test_selected_service_that_loses_its_key_does_not_crash(lists):
    keys.save("groq", "made-up")
    app = run()
    app.selectbox[0].select("groq").run()
    keys.delete("groq")
    app.run()
    assert not app.exception
    assert app.selectbox[0].value == "pollinations"


def test_model_list_is_cached_per_key_until_forgotten(monkeypatch):
    calls = []
    monkeypatch.setattr(models, "list_models", lambda c: calls.append(c.id) or ["a"])
    ollama = models.connections()["ollama"]
    assert ui.available_models(ollama) == (["a"], "")
    ui.available_models(ollama)
    assert len(calls) == 1
    keys.save("ollama", "made-up")
    ui.available_models(ollama)
    assert len(calls) == 2
    ui.forget_models()
    ui.available_models(ollama)
    assert len(calls) == 3


def test_model_list_failure_is_returned_as_the_reason(monkeypatch):
    def fail(connection):
        raise models.ModelError("nope")

    monkeypatch.setattr(models, "list_models", fail)
    assert ui.available_models(models.connections()["ollama"]) == ([], "nope")
