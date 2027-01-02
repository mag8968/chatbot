# Agent harness

A chat app for working with AI agents, in the spirit of Claude, ChatGPT and GitHub Copilot, that you run yourself and can point at almost any model.

The agent can use tools, follow skills, hand simpler work to sub-agents on smaller models, and reach outside tools through MCP. Your chats are saved and listed in the sidebar, so you can come back to them.

It is built with [Streamlit](https://streamlit.io) for the interface and [LangChain](https://docs.langchain.com) for the agent loop and the connections to models.

## What it does

| | |
| --- | --- |
| **Many models** | Anthropic (Claude), OpenAI, Google Gemini, Groq, OpenRouter, Mistral, Cerebras, Pollinations, Ollama, LM Studio, and any server of your own that speaks the OpenAI API. Pick the model per chat. |
| **Tools** | Built in: the date and time, exact arithmetic, reading a web page, and reading and writing files in a workspace folder. Each can be switched off. |
| **MCP servers** | Plug in outside tools through the [Model Context Protocol](https://modelcontextprotocol.io), as a program on your computer or a web address. Same `mcp.json` format other MCP apps use. |
| **Skills** | Reusable instructions in the Agent Skills format (`SKILL.md`). The agent loads one when a task matches, or you ask for it with `/skill-name`. |
| **Sub-agents** | Helpers the main agent can delegate to. Give them a smaller, cheaper model and let the main model keep the hard thinking. |
| **Saved chats** | Every chat is kept on disk and listed by date. Rename, delete, or download one as Markdown. |
| **Visible steps** | Each tool call and delegation is shown as a step under the answer, with what was asked and what came back. |

## Getting started

1. Install the requirements

   ```
   $ pip install -r requirements.txt
   ```

2. Run the app

   ```
   $ streamlit run streamlit_app.py
   ```

3. Start chatting. With no setup, the app uses Pollinations, a free service that needs no key. It is a public community service, so don't send anything private through it.

4. To use another model, open **Models**, add the API key for a service (or start Ollama or LM Studio on your computer), then choose the service and model in the chat's sidebar.

## The pages

- **Chat**: the conversation. The sidebar has a new-chat button, the model picker, and your saved chats.
- **Models**: the services the app can talk to, their API keys, your own servers, and the default model for new chats.
- **Skills**: switch skills on and off, edit them, and write new ones.
- **Agents**: instructions for the main agent, the helper model, and the sub-agents.
- **Tools**: switch built-in tools on and off, and add, test and remove MCP servers.

## How the pieces work

### Models

A model is named `service/model`, for example `groq/llama-3.3-70b-versatile`. Most services speak the OpenAI API, so one client covers them; Anthropic uses its own. The list of models is read from each service, so you always choose from what it offers today.

If a model can't use tools, the agent answers without them and says so.

### API keys

Keys you enter on the Models page are stored in your operating system's keychain. Where there is no keychain, they are kept only until the app stops. You can also supply a key through an environment variable instead: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `MISTRAL_API_KEY` or `CEREBRAS_API_KEY`.

Keys are never written to the settings file or to saved chats.

### Skills

A skill is a folder in `skills/` holding a `SKILL.md`:

```markdown
---
name: meeting-notes
description: Use when the user pastes raw meeting notes and wants a summary, decisions and action items.
---

The instructions the agent follows once it loads the skill.
```

The agent always sees each skill's name and description. It reads the instructions only when a request matches, so many skills cost little. To ask for a skill yourself, start a message with `/` and its name, for example `/meeting-notes` followed by your notes.

Three examples are included: `meeting-notes`, `explain-simply` and `research-brief`.

### Sub-agents

A sub-agent is a Markdown file in `agents/` with the same kind of header, plus an optional `model`:

```markdown
---
name: researcher
description: Hand this helper a question plus web page addresses when the answer must come from those pages.
model: groq/llama-3.1-8b-instant
---

You are a research helper. ...
```

The main agent hands it a self-contained task and gets one answer back. A sub-agent without its own `model` uses the helper model from the Agents page, and if none is set, the chat's model. Sub-agents can use the built-in tools and MCP tools, but cannot delegate further.

Three examples are included: `researcher`, `summarizer` and `proofreader`.

### MCP servers

Add servers on the Tools page, or edit `mcp.json` in the data folder directly. [mcp.example.json](mcp.example.json) shows the format:

```json
{
  "mcpServers": {
    "files": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/a/folder"]
    }
  }
}
```

A server's tools appear to the agent as `servername_toolname`. A server that fails to start is reported in the chat and the others keep working.

A server started from a command runs on your computer with your permissions, so only add servers you trust.

## Where your data is kept

Everything private lives in the `.harness/` folder next to the app, which git ignores:

| File or folder | What it holds |
| --- | --- |
| `chats/` | One JSON file per saved chat |
| `settings.json` | The default model, helper model, your instructions, and what is switched off |
| `mcp.json` | Your MCP servers. It can hold tokens, so it is readable only by you |
| `workspace/` | The only folder the agent's file tools can read and write |

Skills and sub-agents are ordinary files in `skills/` and `agents/`, so you can edit them in any editor and keep them in git.

To keep the data somewhere else, set `HARNESS_HOME`. `HARNESS_SKILLS` and `HARNESS_AGENTS` move the other two folders.

## Good to know

- **It is a tool for one person on their own computer.** Anyone who can open the app can use your saved keys and read your chats. That is why it only answers on this computer by default; see [.streamlit/config.toml](.streamlit/config.toml) to change that.
- **Tools run without asking first.** There is no approval prompt before a tool call. The built-in tools are limited on purpose: none runs code, the file tools stay inside the workspace, and the web tool refuses addresses on your computer or local network. Switch off anything you don't want, and be selective about MCP servers.
- **There is no web search built in.** The agent can read a page when it has the address. Add a search MCP server if you want it to search.
- **Long chats are sent whole.** Nothing is summarised, so a very long chat can exceed what a model accepts. Start a new chat when that happens.
- **Text only.** Files and images can't be attached to a message.

## For developers

```
streamlit_app.py     The pages and the navigation
app_pages/           One file per page
ui.py                Interface pieces shared by several pages
harness/             Everything that is not interface (no Streamlit imports)
  models.py            Services, keys in use, building chat models
  keys.py              Where API keys are stored
  runtime.py           Running one turn of the agent and reporting events
  tools.py             The built-in tools
  mcp.py               MCP servers
  skills.py            Skills
  subagents.py         Sub-agents
  chats.py             Saved chats
  settings.py          The settings file
skills/, agents/     Example skills and sub-agents
tests/               Tests
```

Run the tests with:

```
$ pip install -r requirements-dev.txt
$ python -m pytest tests -q
```

The tests use a small scripted stand-in for a model server, so they need no API key and make no outside requests.
