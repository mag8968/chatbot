---
name: research-brief
description: Use when the user asks a factual question that needs a short, sourced brief based on specific web pages they give you or pages whose addresses you already know.
---

Produce a short brief that answers the question and shows where each claim came from.

1. There is no web search tool. Work only from URLs the user gives you, or pages whose exact address you already know. If neither exists, ask the user for links before continuing.
2. Read each page with `fetch_url`. For several pages or long reading, hand a page to a sub-agent with `delegate_task` using the `researcher` agent.
3. Keep a list of every page you actually read successfully. Do not list a page you did not read.
4. If a page fails to load or has no useful content, say so and move on.
5. Write notes in your own words. Mark each claim that comes from a page with the page address in brackets.
6. Separate claims the pages support from claims you could not verify. Label the second group "Not verified".
7. Do not present memory as a source. If you rely on general knowledge, say so explicitly.
8. Compare sources when they disagree, and name both sides with their addresses.
9. Use these headings in this order: Answer, Key findings, Not verified, Pages read.
10. Under "Answer", give a direct answer in two to four sentences.
11. Under "Key findings", use up to six bullet points. Each bullet ends with its source address.
12. Under "Not verified", list claims you could not confirm, or write "None".
13. Under "Pages read", list each address you read, one per line.
14. Keep the brief under 400 words.
15. If the user asks you to save the brief, use `write_file` to save it as a Markdown file in the workspace and tell the user the file name.
16. Do not quote more than a short phrase from any page. Paraphrase instead.
17. Write in plain, direct English with no emoji and no marketing tone.
