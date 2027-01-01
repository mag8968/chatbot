# 💬 Chatbot

A simple Streamlit chatbot that talks to any OpenAI-compatible API. Give it an API key, a server address, or both:

| You enter | It talks to |
| --- | --- |
| An API key | OpenAI |
| A server address | A local or self-hosted server that needs no key, such as Ollama or LM Studio |
| Both | A hosted OpenAI-compatible service or gateway |

The app asks the server which models it offers, so you pick one from a list (or type a name). The sidebar also has an optional system prompt and a button to clear the chat.

### How to run it on your own machine

1. Install the requirements

   ```
   $ pip install -r requirements.txt
   ```

2. Run the app

   ```
   $ streamlit run streamlit_app.py
   ```

3. In the sidebar, enter an API key or a server address, choose a model, and start chatting.

### Free servers to try

The **Free examples** menu in the sidebar fills in the address of a server you can use without paying:

| Example | Server address | What you need |
| --- | --- | --- |
| Pollinations | `https://text.pollinations.ai/openai` | Nothing: no key, no sign-up. A public community service, so don't send anything private. |
| Ollama | `http://localhost:11434/v1` | [Ollama](https://ollama.com/download) running on your computer with a model downloaded. No key. |
| LM Studio | `http://localhost:1234/v1` | [LM Studio](https://lmstudio.ai) with a model loaded and its local server started. No key. |
| Groq | `https://api.groq.com/openai/v1` | A free API key from [console.groq.com/keys](https://console.groq.com/keys). |
| OpenRouter | `https://openrouter.ai/api/v1` | A free API key from [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys). Pick a model whose name ends in `:free`. |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | A free API key from [aistudio.google.com/apikey](https://aistudio.google.com/apikey). |
| Cerebras | `https://api.cerebras.ai/v1` | A free API key from [cloud.cerebras.ai](https://cloud.cerebras.ai). |
| Mistral | `https://api.mistral.ai/v1` | A free API key from [console.mistral.ai/api-keys](https://console.mistral.ai/api-keys). |

For the examples that need a key, create it on the linked page and paste it into **API key** after picking the example; the models load once the key is in. Picking an example empties the **API key** field, so a key typed for one service is never sent to another.

The hosted services limit how much you can use for free, and they change their free offers from time to time, so check their sites for the current terms.

### Server addresses

The server address is the base URL of the API, and any OpenAI-compatible server works, not only the examples above.

Short forms are completed for you: `localhost:11434` becomes `http://localhost:11434/v1`. The sidebar shows the address that requests are sent to.

### Defaults from the environment

To avoid typing the same values on every start, set them before running the app:

- `OPENAI_BASE_URL` fills in the server address.
- `OPENAI_API_KEY` is used when the API key field is left empty. It is only sent to the server from `OPENAI_BASE_URL` (or to OpenAI if that is not set), never to a different address typed into the sidebar.

Anyone who can open the app can chat using that key, so keep the app on your own machine (`streamlit run streamlit_app.py --server.address localhost`) when you set it.
