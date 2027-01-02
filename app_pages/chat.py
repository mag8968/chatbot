"""The chat page: talk to the agent, watch its steps, and come back to saved chats."""

from __future__ import annotations

import json
import re
from typing import Any

import streamlit as st

import ui
from harness import chats, mcp, runtime, settings, skills, subagents
from harness import tools as builtin

CURSOR = ":primary[▍]"
SHOWN = 3000  # Characters of a tool result shown in a step; the model still gets all of it
SUGGESTIONS = {
    ":material/waving_hand: What can you do?": "What can you do? List your tools, skills and sub-agents briefly.",
    ":material/schedule: What's the date today?": "What's the date today, and how many days are left in this year?",
    ":material/lightbulb: Explain MCP simply": "Explain what the Model Context Protocol (MCP) is, simply.",
}


# --- which chat is open -----------------------------------------------------------


def blank_chat() -> chats.Chat:
    return chats.Chat(model=settings.load()["model"])


def open_chat(chat_id: str) -> None:
    st.session_state.chat = chats.load(chat_id) or blank_chat()


def new_chat() -> None:
    st.session_state.chat = blank_chat()


def retry() -> None:
    st.session_state.retry = True


if "chat" not in st.session_state:
    new_chat()
chat: chats.Chat = st.session_state.chat


# --- drawing ------------------------------------------------------------------


def plain(text: str) -> str:
    """Escape Markdown, so a chat title is shown as typed."""
    return re.sub(r"([\\`*_\[\]#$~:<>|])", r"\\\1", text)


def count(number: int, thing: str) -> str:
    return f"{number} {thing}" if number == 1 else f"{number} {thing}s"


def step_label(name: str, args: dict[str, Any]) -> str:
    if name == "delegate_task":
        return f"Asked the sub-agent **{plain(str(args.get('agent', '?')))}**"
    if name == "load_skill":
        return f"Loaded the skill **{plain(str(args.get('name', '?')))}**"
    return f"Used `{name}`"


def group_label(names: list[str]) -> str:
    return "Used 1 tool" if len(names) == 1 else f"Used {len(names)} tools"


def draw_step_input(step: Any, name: str, args: dict[str, Any]) -> None:
    """What the agent asked a tool for."""
    if name == "delegate_task":
        step.markdown(str(args.get("task", "")))
    elif name != "load_skill" and args:
        step.code(json.dumps(args, indent=2, ensure_ascii=False), language="json", wrap_lines=True)


def draw_step_output(step: Any, name: str, text: str) -> None:
    """What the tool answered."""
    if name == "load_skill":
        return  # The skill's text is on the Skills page; repeating it here is noise.
    shown = text if len(text) <= SHOWN else text[:SHOWN] + "\n…"
    if name == "delegate_task":
        step.markdown(shown)
    else:
        step.code(shown, language=None, wrap_lines=True)


def draw_user(message: dict[str, Any]) -> None:
    with st.chat_message("user"):
        if message.get("skill"):
            st.badge(message["skill"], icon=":material/menu_book:")
        st.markdown(message["content"])


def draw_notice(message: dict[str, Any]) -> None:
    if message.get("error"):
        st.error(message["content"], icon=":material/error:")
    else:
        st.caption(f":material/info: {message['content']}")


def draw_answer(turn: list[dict[str, Any]]) -> None:
    """One answer from history: the agent's text and the steps it took, finished and collapsed."""
    results = {m["tool_call_id"]: m for m in turn if m["role"] == "tool"}
    with st.chat_message("assistant"):
        for message in turn:
            if message["role"] != "assistant":
                continue
            if message.get("content"):
                st.markdown(message["content"])
            calls = message.get("tool_calls") or []
            if not calls:
                continue
            with st.status(group_label([c["name"] for c in calls]), type="compact", state="complete"):
                for call in calls:
                    result = results.get(call["id"])
                    state = "error" if result is None or result.get("error") else "complete"
                    step = st.status(step_label(call["name"], call.get("args") or {}), type="step", state=state)
                    draw_step_input(step, call["name"], call.get("args") or {})
                    for line in (result or {}).get("progress") or []:
                        step.caption(line)
                    draw_step_output(step, call["name"], result["content"] if result else runtime.INTERRUPTED)


def draw_history(messages: list[dict[str, Any]]) -> None:
    turn: list[dict[str, Any]] = []
    for message in [*messages, {"role": "end"}]:
        if message["role"] in ("assistant", "tool"):
            turn.append(message)
            continue
        if turn:
            draw_answer(turn)
            turn = []
        if message["role"] == "user":
            draw_user(message)
        elif message["role"] == "notice":
            draw_notice(message)


def answer(history: list[dict[str, Any]], model: str) -> list[dict[str, Any]]:
    """Run the agent on the chat and draw what it does as it happens. Returns the messages to save."""
    new: list[dict[str, Any]] = []
    with st.chat_message("assistant"):
        area = st.container()
        slot, text = None, ""  # Where the current piece of text is being written
        group, names = None, []  # The open "Working" toggle and the tools called under it
        steps: dict[str, tuple[Any, str, str]] = {}  # Tool call id -> (its step, its label, tool name)

        def close_group() -> None:
            nonlocal group, names
            if group is not None:
                group.update(label=group_label(names), state="complete", expanded=False)
            group, names = None, []

        events = runtime.run_turn(history, model)
        try:
            for event in events:
                if event.kind == "text":
                    if slot is None:
                        close_group()
                        slot, text = area.empty(), ""
                    text += event.text
                    slot.markdown(text + CURSOR)
                    continue
                if slot is not None:  # Anything else ends the current piece of text.
                    slot.markdown(text)
                    slot = None
                if event.kind == "tool_start":
                    if group is None:
                        group = area.status(":shimmer[Working]", type="compact", expanded=True)
                    label = step_label(event.name, event.args or {})
                    step = group.status(f":shimmer[{label}]", type="step")
                    draw_step_input(step, event.name, event.args or {})
                    steps[event.id] = (step, label, event.name)
                    names.append(event.name)
                elif event.kind == "tool_progress" and event.id in steps:
                    steps[event.id][0].caption(event.text)
                elif event.kind == "tool_end" and event.id in steps:
                    step, label, name = steps[event.id]
                    draw_step_output(step, name, event.text)
                    step.update(label=label, state="error" if event.error else "complete")
                elif event.kind == "notice":
                    close_group()
                    area.caption(f":material/info: {event.text}")
                elif event.kind == "error":
                    close_group()
                    area.error(event.text, icon=":material/error:")
                    new.append({"role": "notice", "content": event.text, "error": True})
                elif event.kind == "done":
                    new = [*(event.messages or []), *new]
        finally:
            events.close()  # Stops the agent if the user stopped the answer.
        close_group()
    return new


# --- dialogs ------------------------------------------------------------------


@st.dialog("Rename chat")
def rename_dialog() -> None:
    title = st.text_input("Title", value=chat.title, max_chars=100)
    if st.button("Save", type="primary", disabled=not title.strip()):
        chats.rename(chat.id, title)
        chat.title = title.strip()
        st.rerun()


@st.dialog("Delete chat")
def delete_dialog() -> None:
    st.write(f"Delete **{plain(chat.title)}**? This can't be undone.")
    if st.button("Delete", type="primary", icon=":material/delete:"):
        chats.delete(chat.id)
        new_chat()
        st.rerun()


# --- sidebar: new chat, model, saved chats ------------------------------------------

with st.sidebar:
    st.button("New chat", icon=":material/edit_square:", width="stretch", on_click=new_chat)
    model = ui.model_picker(f"chat_{chat.id}", chat.model or settings.load()["model"])
    for age, group_of_chats in chats.group_by_age(chats.list_chats()):
        with st.container(gap="xsmall"):
            st.caption(age)
            with st.container(gap=None):
                for info in group_of_chats:
                    title = plain(info.title)
                    st.button(
                        f"**{title}**" if info.id == chat.id else title,
                        type="tertiary",
                        wrap=False,
                        key=f"open_{info.id}",
                        on_click=open_chat,
                        args=(info.id,),
                    )

# --- what was asked ---------------------------------------------------------------

typed = st.chat_input(
    "Message the agent, or start with /skill-name", submit_mode="stop", disabled=not model
)
history = chat.messages
waiting = bool(history) and history[-1]["role"] == "user"  # A question without an answer yet
retrying = bool(st.session_state.pop("retry", False)) and waiting
suggestion_key = f"suggestion_{chat.id}"
prompt = typed
if prompt is None and not history and (picked := st.session_state.get(suggestion_key)):
    prompt = SUGGESTIONS[picked]

# --- the conversation ---------------------------------------------------------

if not history and prompt is None:
    st.space("large")
    with st.container(horizontal_alignment="center", gap="small"):
        st.title("What can I help with?", anchor=False, text_alignment="center")
        if model:
            extras = [
                count(len(builtin.enabled()), "built-in tool"),
                count(sum(not server.get("disabled") for server in mcp.load_servers().values()), "MCP server"),
                count(len(skills.enabled()), "skill"),
                count(len(subagents.list_agents()), "sub-agent"),
            ]
            st.markdown(f":gray[{' · '.join(extras)}]", text_alignment="center")
            st.space("small")
            st.pills("Try asking", list(SUGGESTIONS), label_visibility="collapsed", key=suggestion_key)
        else:
            st.markdown(":gray[Choose a model in the sidebar to start.]", text_alignment="center")
            st.page_link("app_pages/models.py", label="Set up a model service", icon=":material/hub:")
elif history:
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.markdown(f"**{plain(chat.title)}**", width="content")
        with st.container(horizontal=True, gap="small", width="content"):
            st.download_button(
                "",
                chats.export_markdown(chat),
                file_name=f"{chat.title[:40]}.md",
                mime="text/markdown",
                icon=":material/download:",
                type="tertiary",
                on_click="ignore",
                help="Download the conversation",
            )
            action = st.menu_button("More", ["Rename", "Delete"], type="tertiary", help="Rename or delete this chat")
    if action == "Rename":
        rename_dialog()
    elif action == "Delete":
        delete_dialog()

    draw_history(history)
    if waiting and prompt is None and not retrying:
        with st.chat_message("assistant"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.caption("This answer was interrupted.")
                st.button(
                    "Try again", icon=":material/refresh:", type="tertiary", on_click=retry, disabled=not model
                )

if (prompt is not None or retrying) and model:
    if prompt is not None:
        # "/skill-name rest" asks for a skill by name; anything else is an ordinary message.
        message: dict[str, Any] = {"role": "user", "content": prompt}
        command = re.match(r"/([a-z0-9-]+)\s*(.*)", prompt, re.DOTALL)
        if command and any(skill.name == command.group(1) for skill in skills.enabled()):
            message = {
                "role": "user",
                "content": command.group(2).strip() or f"Use the {command.group(1)} skill.",
                "skill": command.group(1),
            }
        history.append(message)
        draw_user(message)
    chat.model = model
    chats.save(chat)  # Saved before the answer, so a stopped answer doesn't lose the question.
    history.extend(answer(history, model))
    chats.save(chat)
    if settings.load()["model"] != model:
        settings.update(model=model)  # New chats start on the model used last.
    st.rerun()
