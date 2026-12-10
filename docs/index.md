# Tancrède

A local-first desktop assistant for your notes, projects, tasks and cognitive load, for
Windows and Linux. You talk to it in one chat window; it answers from your own documents
with checked sources, keeps an eye on your workload, and proposes changes you confirm.

!!! note "Status: preview"
    Usable day to day for testing. Interface in French and English.

![Tancrède chat window: a structured answer and a proposal card with Confirm and Reject](images/chat-light.png)

## Highlights

- **Conversation first**: one chat window, a daily brief at start (overdue, today, the
  next 7 days, overload alert), the conversation kept from one session to the next.
- **Sourced answers**: every claim points to an excerpt the app actually retrieved;
  invented citations are removed; contradictions between sources are shown.
- **Nothing happens without you**: tasks, projects, notes and personality changes are
  cards you confirm or reject.
- **Bring your own model**: any OpenAI-compatible endpoint (Ollama, llama.cpp, LM Studio,
  vLLM, cloud APIs) or a plugin; without a model, search, notes and commands still work.
- **Two modes**: `enclave` (confidentiality guardrails enforced in code, only allowed
  endpoints, classification filtering) and `open` (no restriction, clearly warned).
- **Works with [TAME](https://github.com/Skitourer/tame)**: your tasks can live in your
  TAME list ([Tasks in TAME](guide/tame.md)).
- **Reads your Outlook** (Windows, classic Outlook, read only unless you enable actions):
  your emails become searchable sources and today's meetings open the daily brief
  ([Outlook](guide/outlook.md)).

## Where to go next

- [Install and configure](guide/install.md) Tancrède, then learn [the chat](guide/chat.md).
- [Operations](operations.md): upgrade, back up, restore, uninstall.
- [Contributing](contributing.md) and the [technical reference](SPEC.md).

Tancrède is open source under the MIT licence and developed with the help of Claude.
