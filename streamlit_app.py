"""Agent harness: chat with AI models that can use tools, skills and sub-agents.

This file only sets up the pages. The chat itself is in `app_pages/chat.py`, and
everything that talks to models and tools is in the `harness` package.
"""

import streamlit as st

st.set_page_config(page_title="Agent harness", page_icon=":material/smart_toy:", layout="centered")

page = st.navigation(
    [
        st.Page(
            "app_pages/chat.py",
            title="Chat",
            icon=":material/chat:",
            default=True,
            help="Talk to the agent. It can use tools, skills and sub-agents, and your chats are saved.",
        ),
        st.Page(
            "app_pages/models.py",
            title="Models",
            icon=":material/hub:",
            help="Connect AI services and local servers, add API keys, and pick the default model.",
        ),
        st.Page(
            "app_pages/skills.py",
            title="Skills",
            icon=":material/menu_book:",
            help="Reusable instructions the agent loads when a task calls for them. Create and edit them here.",
        ),
        st.Page(
            "app_pages/agents.py",
            title="Agents",
            icon=":material/group:",
            help="Instructions for the main agent, and the sub-agents it can hand simpler tasks to.",
        ),
        st.Page(
            "app_pages/tools.py",
            title="Tools",
            icon=":material/build:",
            help="Switch the built-in tools on or off and connect outside tools through MCP servers.",
        ),
    ],
    position="top",
)

# The chat page draws its own heading; the others share this one.
if page.title != "Chat":
    st.title(page.title)

page.run()
