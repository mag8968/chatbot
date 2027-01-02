"""Run one turn of the agent and report what happens as a stream of events.

The agent is a LangChain agent: the model decides, calls tools in a loop, and
answers. Its tools are the built-in ones, every tool from the enabled MCP servers,
`load_skill` when there are skills, and `delegate_task` when there are sub-agents.

The run happens on its own thread with its own event loop (MCP tools are async),
and `run_turn` hands the events to the caller as an ordinary iterator, which is
what a Streamlit script needs.
"""

from __future__ import annotations

import asyncio
import queue
import threading
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Callable, Iterator

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool, InjectedToolCallId, tool
from langgraph.errors import GraphRecursionError

from harness import mcp, models, settings, skills, subagents
from harness import tools as builtin

MAX_STEPS = 50  # Model calls plus tool rounds in one turn, before the agent is stopped
MAX_STORED = 20_000  # Characters of one tool result kept in the saved chat
INTERRUPTED = "This tool call was interrupted before it finished."


@dataclass
class Event:
    """One thing that happened during a turn.

    kind is one of:
      "text"           a piece of the answer (`text`)
      "tool_start"     the agent called a tool (`id`, `name`, `args`)
      "tool_progress"  news from a running tool, such as a sub-agent's steps (`id`, `text`)
      "tool_end"       a tool finished (`id`, `name`, `text`, `error`)
      "notice"         something the user should know that isn't part of the answer (`text`)
      "error"          the turn failed (`text`)
      "done"           always last; `messages` holds what to add to the saved chat
    """

    kind: str
    text: str = ""
    id: str = ""
    name: str = ""
    args: dict[str, Any] | None = None
    error: bool = False
    messages: list[dict[str, Any]] | None = None


Emit = Callable[[Event], None]


# --- saved messages <-> LangChain messages ----------------------------------------


def to_langchain(history: list[dict[str, Any]]) -> list[BaseMessage]:
    """Turn saved messages into what the model is sent."""
    messages: list[BaseMessage] = []
    for index, message in enumerate(history):
        role, content = message.get("role"), message.get("content") or ""
        if role == "user":
            skill = skills.get(message["skill"]) if message.get("skill") else None
            if skill:
                content += (
                    f'\n\n<skill name="{skill.name}">\nThe user asked for this skill. '
                    f"Follow its instructions for this request.\n\n{skill.body}\n</skill>"
                )
            messages.append(HumanMessage(content))
        elif role == "assistant":
            calls = [
                {"id": call["id"], "name": call["name"], "args": call.get("args") or {}, "type": "tool_call"}
                for call in message.get("tool_calls") or []
            ]
            if not content and not calls:
                continue
            messages.append(AIMessage(content=content, tool_calls=calls))
            # Services reject a tool call without a result, which an interrupted turn leaves behind.
            # Only the results right after this message count: some services reuse call ids later on.
            answered = set()
            for later in history[index + 1 :]:
                if later.get("role") in ("user", "assistant"):
                    break
                if later.get("role") == "tool":
                    answered.add(later.get("tool_call_id"))
            for call in calls:
                if call["id"] not in answered:
                    messages.append(
                        ToolMessage(INTERRUPTED, tool_call_id=call["id"], name=call["name"], status="error")
                    )
        elif role == "tool":
            messages.append(
                ToolMessage(
                    content,
                    tool_call_id=message.get("tool_call_id") or "",
                    name=message.get("name"),
                    status="error" if message.get("error") else "success",
                )
            )
    return messages


def _shorten(text: str) -> str:
    return text if len(text) <= MAX_STORED else text[:MAX_STORED] + "\n\n[The rest was left out of the saved chat.]"


def _tool_text(message: ToolMessage) -> str:
    content = message.content
    return content if isinstance(content, str) else (message.text or str(content))


# --- the agent's own tools --------------------------------------------------------


def _skill_tool(available: list[skills.Skill]) -> BaseTool:
    by_name = {skill.name: skill for skill in available}

    @tool
    def load_skill(name: str) -> str:
        """Read the full instructions of one of your skills.

        Call this before starting a task that matches a skill's description, then follow the instructions.
        """
        skill = by_name.get(name.strip())
        if skill is None:
            return f"There is no skill called {name}. Your skills are: {', '.join(by_name)}."
        return skill.body

    return load_skill


def _delegate_tool(
    helpers: list[subagents.SubAgent], main_model: str, helper_tools: list[BaseTool], emit: Emit
) -> BaseTool:
    by_name = {helper.name: helper for helper in helpers}
    listing = "\n".join(f"- {helper.name}: {helper.description}" for helper in helpers)

    @tool(
        description=(
            "Hand a self-contained task to a sub-agent and get its result back. The sub-agent cannot see "
            "this conversation, so put everything it needs into `task`. Sub-agents:\n" + listing
        )
    )
    async def delegate_task(agent: str, task: str, tool_call_id: Annotated[str, InjectedToolCallId]) -> str:
        helper = by_name.get(agent.strip())
        if helper is None:
            return f"There is no sub-agent called {agent}. Sub-agents are: {', '.join(by_name)}."
        ref = helper.model or settings.load()["helper_model"] or main_model
        emit(Event("tool_progress", id=tool_call_id, text=f"Running on `{ref}`"))

        def report(event: Event) -> None:
            if event.kind == "tool_start":
                emit(Event("tool_progress", id=tool_call_id, text=f"Used `{event.name}`"))

        try:
            prompt = f"{helper.prompt}\n\nToday is {_today()}."
            stored = await _run_agent(ref, helper_tools, prompt, [HumanMessage(task)], report)
        except Exception as err:  # The main agent should hear about the failure and carry on.
            return f"The sub-agent {helper.name} failed: {models.describe_error(err, _key_of(ref))}"
        answer = next((m["content"] for m in reversed(stored) if m["role"] == "assistant" and m["content"]), "")
        return answer or f"The sub-agent {helper.name} finished without an answer."

    return delegate_task


# --- running --------------------------------------------------------------------


def _today() -> str:
    return datetime.now().astimezone().strftime("%A, %d %B %Y")


def system_prompt(available_skills: list[skills.Skill], has_helpers: bool) -> str:
    parts = [
        f"You are a helpful AI assistant. Today is {_today()}.",
        "Use your tools when they help, and answer directly when they are not needed. Say so plainly when "
        "you are unsure or when a tool fails.",
    ]
    instructions = settings.load()["instructions"].strip()
    if instructions:
        parts.append("# Instructions from the user\n" + instructions)
    if available_skills:
        parts.append(skills.prompt_section(available_skills))
    if has_helpers:
        parts.append(
            "# Sub-agents\n"
            "You can hand tasks to sub-agents with `delegate_task`. They usually run on smaller, faster "
            "models. Delegate simple, self-contained legwork such as looking things up, reading pages or "
            "drafting. Keep the hard reasoning for yourself, check what comes back, and write the final "
            "answer yourself."
        )
    return "\n\n".join(parts)


def _tools_unsupported(err: Exception) -> bool:
    """True when the service refused the request in a way a model without tool support does."""
    return getattr(err, "status_code", None) in (400, 404, 422, 501)


async def _stream(
    model: Any, tools: list[BaseTool], prompt: str, messages: list[BaseMessage], emit: Emit,
    stored: list[dict[str, Any]],
) -> None:
    """Run the agent loop once, emitting events and appending finished messages to `stored`."""
    agent = create_agent(model, tools, system_prompt=prompt)
    streamed: set[str] = set()  # Ids of the messages whose text already went out piece by piece
    async for mode, payload in agent.astream(
        {"messages": messages}, stream_mode=["messages", "updates"], config={"recursion_limit": MAX_STEPS}
    ):
        if mode == "messages":
            chunk = payload[0]
            if isinstance(chunk, AIMessageChunk) and chunk.text:
                streamed.add(chunk.id or "")
                emit(Event("text", text=chunk.text))
            continue
        for update in payload.values():
            found = update.get("messages") if isinstance(update, dict) else None
            for message in found if isinstance(found, list) else []:
                if isinstance(message, AIMessage):
                    calls = [{"id": c["id"], "name": c["name"], "args": c["args"]} for c in message.tool_calls]
                    if message.text and (message.id or "") not in streamed:
                        emit(Event("text", text=message.text))  # The service didn't stream this one.
                    stored.append({"role": "assistant", "content": message.text, "tool_calls": calls})
                    for call in calls:
                        emit(Event("tool_start", id=call["id"], name=call["name"], args=call["args"]))
                elif isinstance(message, ToolMessage):
                    text, failed = _tool_text(message), message.status == "error"
                    stored.append({
                        "role": "tool", "tool_call_id": message.tool_call_id, "name": message.name or "",
                        "content": _shorten(text), "error": failed,
                    })
                    emit(Event("tool_end", id=message.tool_call_id, name=message.name or "", text=text, error=failed))


async def _run_agent(
    model_ref: str, tools: list[BaseTool], prompt: str, messages: list[BaseMessage], emit: Emit,
    stored: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Run an agent on a model, falling back to plain chat when the model can't use tools."""
    stored = [] if stored is None else stored
    model = models.build_chat_model(model_ref)
    try:
        try:
            await _stream(model, tools, prompt, messages, emit, stored)
        except Exception as err:
            if not tools or stored or not _tools_unsupported(err):
                raise
            # The refusal may be about tools, or about something else entirely (a wrong key, an
            # unknown model). Only a retry without tools tells the two apart.
            await _stream(model, [], prompt, messages, emit, stored)
            emit(Event("notice", text="This model can't use tools here, so it answered without them."))
    finally:
        await _close(model)
    return stored


async def _close(model: Any) -> None:
    """Close the model's network client now.

    Left to the garbage collector, it is closed after this turn's event loop has
    gone, which fills the log with "Event loop is closed" errors.
    """
    for name in ("root_async_client", "_async_client"):
        client = vars(model).get(name)
        if client is not None and hasattr(client, "close"):
            try:
                await client.close()
            except Exception:  # Closing is a courtesy; the turn's result doesn't depend on it.
                pass


async def _turn(history: list[dict[str, Any]], model_ref: str, emit: Emit) -> None:
    stored: list[dict[str, Any]] = []
    progress: dict[str, list[str]] = {}  # Tool call id -> lines reported while it ran

    def record(event: Event) -> None:
        if event.kind == "tool_progress":
            progress.setdefault(event.id, []).append(event.text)
        emit(event)

    try:
        async with AsyncExitStack() as stack:
            mcp_tools, mcp_errors = await mcp.open_tools(stack)
            for name, reason in mcp_errors.items():
                note = f"The MCP server `{name}` could not be used: {reason}"
                stored.append({"role": "notice", "content": note})
                emit(Event("notice", text=note))
            tools = [*builtin.enabled(), *mcp_tools]
            available_skills = skills.enabled()
            helpers = subagents.list_agents()
            helper_tools = list(tools)
            if available_skills:
                tools.append(_skill_tool(available_skills))
            if helpers:
                tools.append(_delegate_tool(helpers, model_ref, helper_tools, record))
            prompt = system_prompt(available_skills, bool(helpers))
            notices = len(stored)
            answers: list[dict[str, Any]] = []
            try:
                await _run_agent(model_ref, tools, prompt, to_langchain(history), record, answers)
            finally:
                stored[notices:notices] = answers
    except GraphRecursionError:
        emit(Event("error", text=f"The agent was stopped after {MAX_STEPS} steps without finishing."))
    except (Exception, BaseExceptionGroup) as err:  # Groups come from MCP servers shutting down badly.
        emit(Event("error", text=models.describe_error(_unwrap(err), _key_of(model_ref))))
    finally:
        for message in stored:
            if message["role"] == "tool" and message["tool_call_id"] in progress:
                message["progress"] = progress[message["tool_call_id"]]
        emit(Event("done", messages=stored))


def _key_of(model_ref: str) -> str:
    """The API key behind a model, so it can be kept out of error messages."""
    try:
        return models.api_key(models.split_ref(model_ref)[0])
    except models.ModelError:
        return ""


def _unwrap(err: BaseException) -> Exception:
    """The first real error inside the groups that async code raises."""
    while isinstance(err, BaseExceptionGroup) and err.exceptions:
        err = err.exceptions[0]
    return err if isinstance(err, Exception) else RuntimeError(str(err))


def run_turn(history: list[dict[str, Any]], model_ref: str) -> Iterator[Event]:
    """Answer the last message of `history` with the model "connection/model".

    Yields events as they happen; the last one is always "done". Closing the
    iterator early (the user stopped the answer) cancels the run.
    """
    events: queue.Queue[Event | None] = queue.Queue()
    handle: dict[str, Any] = {}

    def worker() -> None:
        async def main() -> None:
            handle["loop"], handle["task"] = asyncio.get_running_loop(), asyncio.current_task()
            await _turn(history, model_ref, events.put)

        try:
            asyncio.run(main())
        except BaseException:  # Cancelled by the caller; every other failure was reported by _turn.
            pass
        finally:
            events.put(None)

    thread = threading.Thread(target=worker, name="agent-turn", daemon=True)
    thread.start()
    try:
        while (event := events.get()) is not None:
            yield event
    finally:
        if thread.is_alive() and "task" in handle:
            handle["loop"].call_soon_threadsafe(handle["task"].cancel)
