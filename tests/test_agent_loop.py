"""The agent loop end to end: real HTTP and streaming against the scripted model server."""

import sys
import time
from pathlib import Path

import pytest

from harness import mcp, paths, runtime, settings, skills, subagents

LARGE, SMALL = "mock/mock-large", "mock/mock-small"
DEMO_SERVER = {"command": sys.executable, "args": [str(Path(__file__).with_name("demo_mcp_server.py"))]}

pytestmark = pytest.mark.usefixtures("model_server")


def ask(prompt, model=LARGE, history=None, **extra):
    """Run one turn and return every event."""
    return list(runtime.run_turn([*(history or []), {"role": "user", "content": prompt, **extra}], model))


def kinds(events):
    return [event.kind for event in events]


def text(events):
    return "".join(event.text for event in events if event.kind == "text")


def only(events, kind):
    return [event for event in events if event.kind == kind]


def offered_tools(request):
    return {tool["function"]["name"] for tool in request.get("tools") or []}


def test_plain_answer_streams_and_ends_with_done(model_server):
    events = ask("hello")
    assert kinds(events)[-1] == "done" and kinds(events).count("text") > 1
    assert "You said: hello" in text(events)
    assert events[-1].messages == [{"role": "assistant", "content": text(events), "tool_calls": []}]


def test_built_in_tools_are_offered_but_not_skill_or_delegate_tools_without_any(model_server):
    ask("hello")
    names = offered_tools(model_server.requests[-1])
    assert {"current_time", "calculate", "fetch_url", "list_files", "read_file", "write_file"} <= names
    assert not names & {"load_skill", "delegate_task"}


def test_switched_off_tool_is_not_offered(model_server):
    settings.update(disabled_tools=["fetch_url"])
    ask("hello")
    assert "fetch_url" not in offered_tools(model_server.requests[-1])


def test_tool_call_is_reported_run_and_answered():
    events = ask('[[tool:calculate {"expression": "6*7"}]]')
    assert [kind for kind in kinds(events) if kind != "text"] == ["tool_start", "tool_end", "done"]
    start, end = only(events, "tool_start")[0], only(events, "tool_end")[0]
    assert (start.name, start.args) == ("calculate", {"expression": "6*7"})
    assert (end.id, end.text, end.error) == (start.id, "42", False)
    assert "Tool result: 42" in text(events)
    assert [message["role"] for message in events[-1].messages] == ["assistant", "tool", "assistant"]


def test_saved_tool_steps_are_sent_again_on_the_next_turn(model_server):
    first = '[[tool:calculate {"expression": "6*7"}]]'
    history = [{"role": "user", "content": first}, *ask(first)[-1].messages]
    assert "You said: and now?" in text(ask("and now?", history=history))
    sent = [message["role"] for message in model_server.requests[-1]["messages"]]
    assert sent == ["system", "user", "assistant", "tool", "assistant", "user"]


def test_file_tools_write_inside_the_workspace_and_refuse_to_leave_it():
    ask('[[tool:write_file {"path": "notes/a.txt", "content": "hi there"}]]')
    assert (paths.workspace_dir() / "notes" / "a.txt").read_text() == "hi there"
    events = ask('[[tool:read_file {"path": "../settings.json"}]]')
    assert "inside the workspace" in only(events, "tool_end")[0].text


def test_skills_are_listed_to_the_model_and_loaded_on_request():
    skills.save("haiku-writer", "Write a haiku when asked for a poem.", "Write three lines: 5, 7, 5 syllables.")
    prompt = text(ask("[[system]]"))
    assert "haiku-writer" in prompt and "load_skill" in prompt
    events = ask('[[tool:load_skill {"name": "haiku-writer"}]]')
    assert "5, 7, 5 syllables" in only(events, "tool_end")[0].text


def test_switched_off_skill_is_not_listed():
    skills.save("haiku-writer", "Write a haiku when asked for a poem.", "Write three lines.")
    skills.set_enabled("haiku-writer", False)
    assert "haiku-writer" not in text(ask("[[system]]"))


def test_skill_asked_for_by_name_is_attached_to_the_message(model_server):
    skills.save("haiku-writer", "Write a haiku when asked for a poem.", "Write three lines: 5, 7, 5 syllables.")
    ask("a poem about rain", skill="haiku-writer")
    sent = model_server.requests[-1]["messages"][-1]["content"]
    assert sent.startswith("a poem about rain") and '<skill name="haiku-writer">' in sent and "5, 7, 5" in sent


def test_user_instructions_reach_the_model():
    settings.update(instructions="Always answer in French.")
    assert "Always answer in French." in text(ask("[[system]]"))


def test_task_is_delegated_to_a_sub_agent_on_its_own_model(model_server):
    subagents.save("researcher", "Looks things up.", "You are a careful researcher.", SMALL)
    events = ask('[[tool:delegate_task {"agent": "researcher", "task": "[[tool:current_time]]"}]]')
    progress = [event.text for event in only(events, "tool_progress")]
    assert progress == [f"Running on `{SMALL}`", "Used `current_time`"]
    end = only(events, "tool_end")[0]
    assert end.name == "delegate_task" and end.text.startswith("Tool result: ")
    stored = next(message for message in events[-1].messages if message["role"] == "tool")
    assert stored["progress"] == progress
    # Only the main agent's words are streamed: its answer repeats the sub-agent's once.
    assert text(events).count("Tool result:") == 2
    helper_request = next(request for request in model_server.requests if request["model"] == "mock-small")
    assert "careful researcher" in helper_request["messages"][0]["content"]
    assert "delegate_task" not in offered_tools(helper_request)  # Sub-agents can't delegate further.


def test_sub_agent_without_a_model_uses_the_helper_model_then_the_chat_model():
    subagents.save("writer", "Drafts short texts.", "You draft short texts.")
    call = '[[tool:delegate_task {"agent": "writer", "task": "hello"}]]'
    assert only(ask(call), "tool_progress")[0].text == f"Running on `{LARGE}`"
    settings.update(helper_model=SMALL)
    assert only(ask(call), "tool_progress")[0].text == f"Running on `{SMALL}`"


def test_unknown_sub_agent_is_reported_to_the_model():
    subagents.save("writer", "Drafts short texts.", "You draft short texts.")
    events = ask('[[tool:delegate_task {"agent": "nobody", "task": "hello"}]]')
    assert "no sub-agent called nobody" in only(events, "tool_end")[0].text
    assert "error" not in kinds(events)


def test_failing_sub_agent_is_reported_to_the_model_and_the_turn_goes_on():
    subagents.save("broken", "Always fails.", "You fail.", "mock/mock-broken")
    events = ask('[[tool:delegate_task {"agent": "broken", "task": "hello"}]]')
    assert "The sub-agent broken failed" in only(events, "tool_end")[0].text and "(500)" in only(events, "tool_end")[0].text
    assert "error" not in kinds(events) and "Tool result:" in text(events)


def test_model_without_tool_support_answers_as_plain_chat():
    events = ask("hello", model="mock/mock-no-tools")
    assert "You said: hello" in text(events) and "error" not in kinds(events)
    assert "can't use tools" in only(events, "notice")[0].text
    assert kinds(events).index("notice") > kinds(events).index("text")  # Said only once the retry worked.


def test_failing_model_gives_a_readable_error_and_still_ends_with_done():
    events = ask("hello", model="mock/mock-broken")
    assert kinds(events) == ["error", "done"] and events[-1].messages == []
    assert "(500)" in events[0].text and "mock model is broken" in events[0].text


@pytest.mark.parametrize(
    ("model", "message"),
    [("nowhere/x", "not a model this app knows"), ("groq/some-model", "needs an API key"), ("", "not a model")],
)
def test_unusable_model_gives_a_readable_error(model, message):
    events = ask("hello", model=model)
    assert kinds(events) == ["error", "done"] and message in events[0].text


def test_interrupted_tool_call_in_the_history_is_repaired(model_server):
    history = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_x", "name": "current_time", "args": {}}]},
    ]
    assert "error" not in kinds(ask("second", history=history))
    sent = [message["role"] for message in model_server.requests[-1]["messages"]]
    assert sent == ["system", "user", "assistant", "tool", "user"]


def test_stopping_early_returns_at_once():
    started = time.monotonic()
    events = runtime.run_turn([{"role": "user", "content": "hello " * 300}], LARGE)
    assert next(events).kind == "text"
    events.close()
    assert time.monotonic() - started < 3


def test_mcp_server_tools_can_be_listed_and_called():
    mcp.add_server("demo", DEMO_SERVER)
    assert [name for name, _ in mcp.probe("demo")] == ["demo_add", "demo_shout"]
    events = ask('[[tool:demo_add {"a": 2, "b": 3}]]')
    end = only(events, "tool_end")[0]
    assert (end.name, end.text.strip(), end.error) == ("demo_add", "5", False)
    assert "Tool result: 5" in text(events)


def test_broken_mcp_server_is_reported_and_the_others_keep_working():
    mcp.add_server("demo", DEMO_SERVER)
    mcp.add_server("ghost", {"command": sys.executable, "args": ["/no/such/server.py"]})
    with pytest.raises(RuntimeError):
        mcp.probe("ghost")
    events = ask('[[tool:demo_shout {"text": "hi"}]]')
    assert "ghost" in only(events, "notice")[0].text and "error" not in kinds(events)
    assert only(events, "tool_end")[0].text.strip() == "HI!"
    assert events[-1].messages[0]["role"] == "notice"  # Kept with the chat, so the user sees why.
    mcp.set_enabled("ghost", False)
    assert "notice" not in kinds(ask("hello"))
