import asyncio
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from harness import keys, runtime, settings, skills, subagents


def call(call_id="c1", name="calculate", args=None):
    return {"id": call_id, "name": name, "args": args if args is not None else {"expression": "1"}}


def assistant(content="", calls=()):
    return {"role": "assistant", "content": content, "tool_calls": list(calls)}


def result(call_id="c1", content="1", error=False):
    return {"role": "tool", "tool_call_id": call_id, "name": "calculate", "content": content, "error": error}


def test_maps_each_role():
    messages = runtime.to_langchain(
        [{"role": "user", "content": "hi"}, assistant("ok", [call()]), result(), assistant("done")]
    )
    assert [type(m) for m in messages] == [HumanMessage, AIMessage, ToolMessage, AIMessage]
    assert messages[0].content == "hi"
    sent = messages[1].tool_calls[0]
    assert (sent["id"], sent["name"], sent["args"]) == ("c1", "calculate", {"expression": "1"})
    assert (messages[2].tool_call_id, messages[2].name, messages[2].status) == ("c1", "calculate", "success")
    assert messages[3].content == "done"


def test_failed_tool_result_keeps_its_error_status():
    messages = runtime.to_langchain([assistant("", [call()]), result(error=True)])
    assert messages[1].status == "error"


def test_notices_empty_answers_and_unknown_roles_are_not_sent():
    history = [{"role": "notice", "content": "n"}, assistant(""), {"role": "other", "content": "x"}]
    assert runtime.to_langchain(history) == []


def test_skill_instructions_are_appended_to_the_user_message():
    skills.save("notes", "d", "Write bullet points.")
    [message] = runtime.to_langchain([{"role": "user", "content": "Summarise", "skill": "notes"}])
    assert message.content.startswith('Summarise\n\n<skill name="notes">')
    assert "Write bullet points." in message.content
    assert message.content.endswith("</skill>")


def test_unknown_skill_is_ignored():
    [message] = runtime.to_langchain([{"role": "user", "content": "hi", "skill": "gone"}])
    assert message.content == "hi"


def test_history_is_not_changed():
    skills.save("notes", "d", "body")
    history = [{"role": "user", "content": "hi", "skill": "notes"}]
    runtime.to_langchain(history)
    assert history == [{"role": "user", "content": "hi", "skill": "notes"}]


def test_unanswered_tool_call_gets_an_error_result():
    messages = runtime.to_langchain(
        [assistant("", [call("a"), call("b")]), result("a"), {"role": "user", "content": "again"}]
    )
    synthetic = [m for m in messages if isinstance(m, ToolMessage) and m.content == runtime.INTERRUPTED]
    assert [(m.tool_call_id, m.status) for m in synthetic] == [("b", "error")]
    assert messages.index(synthetic[0]) < messages.index(messages[-1])


def test_answered_call_gets_no_extra_result():
    messages = runtime.to_langchain([assistant("", [call()]), {"role": "notice", "content": "n"}, result()])
    assert [type(m) for m in messages] == [AIMessage, ToolMessage]


def test_interrupted_call_is_repaired_when_the_id_is_reused():
    messages = runtime.to_langchain(
        [
            assistant("", [call("call_0")]),
            {"role": "user", "content": "again"},
            assistant("", [call("call_0")]),
            result("call_0"),
        ]
    )
    assert isinstance(messages[1], ToolMessage)


def test_system_prompt_without_extras():
    prompt = runtime.system_prompt([], False)
    assert "# Instructions from the user" not in prompt
    assert "# Skills" not in prompt
    assert "# Sub-agents" not in prompt


def test_system_prompt_with_everything():
    settings.update(instructions="  Answer in Dutch.  ")
    prompt = runtime.system_prompt([skills.save("notes", "Take notes", "body")], True)
    assert "# Instructions from the user\nAnswer in Dutch." in prompt
    assert "- `notes`: Take notes" in prompt
    assert "delegate_task" in prompt


def test_shorten():
    exact = "x" * runtime.MAX_STORED
    assert runtime._shorten(exact) == exact
    cut = runtime._shorten(exact + "y")
    assert cut.startswith(exact + "\n")
    assert "left out" in cut and "y" not in cut


class StatusError(Exception):
    def __init__(self, status_code):
        super().__init__("refused")
        self.status_code = status_code


@pytest.mark.parametrize("status, expected", [(400, True), (404, True), (422, True), (501, True),
                                              (401, False), (500, False), (None, False)])
def test_tools_unsupported(status, expected):
    assert runtime._tools_unsupported(StatusError(status)) is expected


def test_error_without_a_status_is_not_about_tools():
    assert not runtime._tools_unsupported(ValueError())


def run_agent_against(monkeypatch, fail_with_tools, fail_without_tools):
    events = []

    async def fake_stream(model, tools, prompt, messages, emit, stored):
        error = fail_with_tools if tools else fail_without_tools
        if error:
            raise error
        stored.append(assistant("answer"))

    monkeypatch.setattr(runtime, "_stream", fake_stream)
    monkeypatch.setattr(runtime.models, "build_chat_model", lambda ref: SimpleNamespace())

    def run():
        return asyncio.run(runtime._run_agent("a/b", ["tool"], "prompt", [], events.append))

    return run, events


def test_model_without_tool_support_falls_back_to_plain_chat(monkeypatch):
    run, events = run_agent_against(monkeypatch, StatusError(400), None)
    assert run() == [assistant("answer")]
    assert [event.kind for event in events] == ["notice"]


def test_no_tool_notice_when_the_request_fails_without_tools_too(monkeypatch):
    run, events = run_agent_against(monkeypatch, StatusError(400), StatusError(400))
    with pytest.raises(StatusError):
        run()
    assert events == []


def test_error_from_the_retry_is_the_one_raised(monkeypatch):
    run, _ = run_agent_against(monkeypatch, StatusError(400), StatusError(401))
    with pytest.raises(StatusError) as caught:
        run()
    assert caught.value.status_code == 401


def test_unwrap_finds_the_first_real_error():
    group = BaseExceptionGroup("outer", [ExceptionGroup("inner", [OSError("first")])])
    assert str(runtime._unwrap(group)) == "first"
    assert isinstance(runtime._unwrap(KeyboardInterrupt()), RuntimeError)


def test_results_only_count_when_they_follow_their_call():
    messages = runtime.to_langchain([assistant("", [call()]), {"role": "user", "content": "x"}, result()])
    assert messages[1].content == runtime.INTERRUPTED


def test_key_of():
    keys.save("openai", "sk-secret")
    assert runtime._key_of("openai/gpt-x") == "sk-secret"
    assert runtime._key_of("nowhere/model") == ""


def test_turn_errors_are_scrubbed_of_the_key(monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("bad key sk-secret")

    monkeypatch.setattr(runtime, "_run_agent", fail)
    keys.save("openai", "sk-secret")
    events = []
    asyncio.run(runtime._turn([], "openai/gpt-x", events.append))
    [error] = [event for event in events if event.kind == "error"]
    assert "bad key" in error.text and "sk-secret" not in error.text


def test_sub_agent_errors_are_scrubbed_of_the_key(monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("bad key sk-secret")

    monkeypatch.setattr(runtime, "_run_agent", fail)
    keys.save("openai", "sk-secret")
    helper = subagents.save("helper", "d", "p", model="openai/gpt-x")
    delegate = runtime._delegate_tool([helper], "openai/gpt-x", [], lambda event: None)
    reply = asyncio.run(
        delegate.ainvoke(
            {"type": "tool_call", "id": "1", "name": "delegate_task", "args": {"agent": "helper", "task": "t"}}
        )
    )
    assert "bad key" in reply.content and "sk-secret" not in reply.content
