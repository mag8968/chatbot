---
name: meeting-notes
description: Use when the user pastes raw meeting notes or a transcript and wants a clean summary, the decisions made, action items with owners and due dates, and open questions.
---

Turn the raw notes or transcript into a short, structured set of meeting notes.

1. Read the whole input once before writing anything.
2. Identify the meeting topic, date, and attendees if they are stated. If not stated, write "unknown".
3. Write a summary of at most five sentences covering the purpose and the outcome.
4. List each decision as one line: the decision, then who agreed to it if that is clear.
5. List each action item as one line in this form: `- [task] | Owner: [name or unknown] | Due: [date or unknown]`.
6. Do not invent an owner or a due date. If the text does not name one, write "unknown".
7. Convert relative dates ("next Friday") only when the meeting date is known. Otherwise keep the phrase and mark it "unknown (said: next Friday)".
8. List open questions: points that were raised but not settled, or that need an answer from someone.
9. Keep names, numbers, product names, and figures exactly as they appear in the input.
10. Do not add opinions, advice, or points the input does not contain.
11. Ignore small talk, greetings, and repeated remarks.
12. If the input is a transcript with speaker labels, use those labels for attribution. Do not guess who said something when the label is missing.
13. Use these headings in this order: Summary, Decisions, Action items, Open questions.
14. Under each heading, use short bullet points. Write "None recorded" if a section is empty.
15. Keep the whole output under 300 words unless the user asks for more detail.
16. Write in plain, direct sentences. No emoji and no marketing tone.
17. End with one line stating any information the user should check, such as an unclear owner or a date that was not given.
