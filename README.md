# Tancrède

A desktop assistant for notes, projects and cognitive load.

> **Status: early design.** No usable release yet. The specification lives in [`docs/SPEC.md`](docs/SPEC.md).

## What it aims to be

- **Conversation first**: ask questions about your notes, documents and projects.
- **Sourced answers**: every claim points to a source the app actually retrieved; no invented citations.
- **Your notes are never rewritten**: versioned notes, project memory, visible contradictions.
- **Nothing happens without you**: actions are proposals you confirm.
- **Bring your own model**: any OpenAI-compatible endpoint (Ollama, llama.cpp, LM Studio, vLLM, cloud APIs) or a plugin.

## Two modes

- **`enclave`**: for sensitive environments. Only allowed endpoints can be reached, classification filtering is mandatory, no telemetry, no outbound network beyond your model.
- **`open`**: no restriction; you are clearly warned that data may leave your machine.

## Try it (waves W0–W3: model connection, indexing, sourced answers, desktop app)

Works on Windows and Linux.

```
uv sync
uv run tancrede check-gateway                    # dev profile, mock model
uv run tancrede index                            # dev profile, synthetic corpus
uv run tancrede search "Orion prototype review"   # lexical search, no model needed
uv run tancrede ask "When is the Orion prototype review?"
uv run tancrede ui                               # desktop app: one chat window
```

`ask` answers only from retrieved excerpts, checks every citation, shows contradictions
between sources and abstains when nothing is found. Without any reachable model it falls
back to a degraded mode that still lists the sources. Set `eval_journal = true` in the
configuration to keep each model call in the local evaluation journal (off by default).

The desktop app is a single chat window (Enter sends, Shift+Enter adds a line, Escape
cancels). It opens on a daily brief (overdue tasks, today, the next 7 days, an overload alert)
and keeps the conversation from one session to the next. With a model, Tancrède works as an
agent: it reads your documents, tasks, projects and workload through tools, answers with
checked citations, and proposes changes (task, project, note, its own personality) as cards
you confirm or reject; nothing is written before you confirm. Without a model able to
converse (or with the dev mock), it falls back to keyword rules: "Note : …",
"Ajoute une tâche … au projet … pour vendredi", "En vrac : …".

If you use [TAME](https://github.com/Skitourer/tame) (`tk`), Tancrède can keep its tasks and
projects in your TAME list instead of its own database: `config init` offers it when `tk` is
installed, or set `[tasks] store = "tame"` in `config.toml`. Tancrède reads the list with
`tk export` and changes it with `tk` commands, only after you confirm a card.

Chat commands work without a model: `/aide`, `/perso` (show the personality),
`/perso humour 2`, `/perso tutoiement vous`, `/perso concision bref`, `/perso profil coach`,
`/perso neutre`, `/perso annuler`, `/nouvelle` (new conversation), `/oublier` (delete the
current one after confirmation). Colours and font are set in Réglages → Apparence; notes,
projects and proposals stay available from the Affichage menu (Ctrl+1…4).

The mode stays visible at all times. Notes are versioned (older versions stay
readable) and searchable without a model. Project and task changes are proposals: nothing is
written until you confirm, and a proposal whose target changed meanwhile is replaced by a new
one instead of being applied. Switching from `enclave` to `open` asks for a blocking
confirmation; without it Tancrède stays in `enclave`.

To use your own model, start your model server (e.g. Ollama), then from a plain terminal (not
VS Code):

```
uv run tancrede --profile real config init    # questions, writes config.toml, tests the model
uv run tancrede --profile real config check   # validate the configuration and test the model again
uv run tancrede --profile real index
uv run tancrede --profile real ask "…"
```

`config show` prints the effective configuration (API keys masked), `config path` the files used,
`config edit` opens `config.toml` in `$VISUAL`, `$EDITOR` or Notepad and validates it on close.
HTTPS certificates are checked against the system trust store, so a company certificate
authority trusted by your browser is trusted too (`ca_bundle` adds one otherwise).
The commented template is [`docs/config.example.toml`](docs/config.example.toml); the file lives
in your user data directory (`%LOCALAPPDATA%\Tancrede` on Windows, `~/.local/share/Tancrede` on
Linux).

Installed as a tool (`uv tool install git+https://github.com/Skitourer/tancrede`), Tancrède
defaults to the `real` profile: `tancrede config init`, `tancrede ui`.

## Development

```
uv sync
uv run pre-commit install
uv run pytest
```

The `dev` profile only reads `fixtures/synthetic/` and only uses mock models. The `real` profile
refuses to start from a VS Code or Claude Code terminal.

Conventions: [`AGENTS.md`](AGENTS.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`SECURITY.md`](SECURITY.md).

## License

[MIT](LICENSE). Developed with the help of Claude.

The bundled Atkinson Hyperlegible font is © 2020 Braille Institute of America, under the
[SIL Open Font License 1.1](src/tancrede/ui/assets/fonts/OFL.txt).
The bundled Atkinson Hyperlegible Mono font (terminal style) is © 2020-2024 The Atkinson
Hyperlegible Mono Project Authors, under the
[SIL Open Font License 1.1](src/tancrede/ui/assets/fonts/OFL-Mono.txt).
