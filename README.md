# Tancrède

A local-first desktop assistant for your notes, projects, tasks and cognitive load, for
Windows and Linux. You talk to it in one chat window; it answers from your own documents
with checked sources, keeps an eye on your workload, and proposes changes you confirm.

> **Status: preview (0.1.0.dev2).** Usable day to day for testing; the companion features
> (W3d) are in; the release work (W4) is under way. Interface in French and English.

![Tancrède chat window: a structured answer and a proposal card with Confirm and Reject](https://raw.githubusercontent.com/Skitourer/tancrede/main/docs/images/chat-light.png)

<details>
<summary>The same window in English</summary>

![Tancrède chat window in English: an answer about the Orion project and a task proposal card](https://raw.githubusercontent.com/Skitourer/tancrede/main/docs/images/chat-en.png)

</details>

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
  TAME list (see below).
- **Reads your Outlook** (Windows, classic Outlook, read only unless you enable actions):
  your emails become searchable sources and today's meetings open the daily brief.

## Quick start

Install [uv](https://docs.astral.sh/uv/), start your model server (e.g. Ollama), then from
a plain terminal (not VS Code):

```
uv tool install tancrede
tancrede config init      # a few questions, writes config.toml and tests the model
tancrede index            # index the folders you allowed (read-only)
tancrede ui               # the desktop app
tancrede shortcut         # optional: Start menu (Windows) or applications menu (Linux)
```

## Documentation

**[skitourer.github.io/tancrede](https://skitourer.github.io/tancrede/)** (English and
French): install and configuration, the chat and its commands, TAME and Outlook,
operations (upgrade, backup, uninstall), contributing, and the technical reference
([specification](docs/SPEC.md), [decisions](docs/DECISIONS.md), [gap list](docs/GAPS.md)).

To try it without your data, from a clone: `uv sync`, `uv run tancrede index`, then `uv run tancrede ui` (the `dev`
profile reads only the synthetic corpus and uses a mock model). Conventions:
[`AGENTS.md`](AGENTS.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) ·
[`SECURITY.md`](SECURITY.md).

## License

[MIT](LICENSE). Developed with the help of Claude.

The bundled Atkinson Hyperlegible font is © 2020 Braille Institute of America, under the
[SIL Open Font License 1.1](src/tancrede/ui/assets/fonts/OFL.txt).
The bundled Atkinson Hyperlegible Mono font (terminal style) is © 2020-2024 The Atkinson
Hyperlegible Mono Project Authors, under the
[SIL Open Font License 1.1](src/tancrede/ui/assets/fonts/OFL-Mono.txt).
