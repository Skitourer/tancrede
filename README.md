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

Two ways to open the app: `tancrede ui` from a terminal, which shows messages and errors
there, and `tancrede-ui`, the same app without a console window, which the shortcut uses.
`tancrede shortcut --remove` takes the shortcut away. `tancrede help [command]`,
`tancrede version` (paste it into a bug report) and `tancrede credits` (author, licences,
fonts, libraries) need no configuration.

`tancrede uninstall` deletes your Tancrède data and the shortcut (it offers a
backup and asks you to type a word first), then tells you the command that removes the program. `tancrede config check` validates the configuration again, `config show` prints it (API keys
masked), `config path` gives the files used and `config edit` opens `config.toml` and
validates it on close. `config connectors` shows TAME and Outlook and activates one installed
after the configuration (the app also offers it in the chat at startup). HTTPS certificates are checked against the system trust store, so a
company certificate authority trusted by your browser is trusted too. The commented template
is [`docs/config.example.toml`](docs/config.example.toml). Data lives in your user data
directory (`%LOCALAPPDATA%\Tancrede` on Windows, `~/.local/share/Tancrede` on Linux).

The interface follows the system language (French, otherwise English). To choose it, set
`language = "fr"` or `"en"` in `config.toml`, or use Settings → Language in the app (applied
at the next start).

## Using the chat

- Enter sends, Shift+Enter adds a line, Escape cancels; three dots show that a reply is
  being written.
- With a model, Tancrède works as an agent: it reads your documents, tasks, projects and
  workload through tools and proposes changes as cards. Without a model able to converse,
  it falls back to simple phrases: « Note : … », « Ajoute une tâche … au projet … pour
  vendredi », « En vrac : … ».
- **Direct commands** run without the model. Type `/` to list them: ↑ ↓ to choose, Tab or
  Enter to complete.

| Command | Effect |
|---|---|
| `/aide` (`/help`) | list the commands |
| `/effacer` (`/clear`, Ctrl+L) | clear the screen; the conversation goes on and is remembered |
| `/nouvelle` | start a new conversation (the previous one stays stored) |
| `/oublier` | delete the current conversation, after confirmation |
| `/perso` | show Tancrède's personality |
| `/perso humour 2`, `/perso tutoiement vous`, `/perso concision bref` | change one dimension |
| `/perso profil coach` | apply a preset (discret, équilibré, coach, complice) |
| `/perso neutre`, `/perso défaut`, `/perso annuler`, `/perso historique` | reset, undo, history |
| `/perso off`, `/perso on` | turn the style off or on (guardrails always stay) |

- **Appearance** (Réglages → Apparence): themes « Sauge douce », « Sauge nuit », « Lin et
  terracotta », sepia and blue, font and colours. The Affichage menu adds a **terminal
  style** (Ctrl+T) and the **time of each message**; notes, projects and proposals are
  there too (Ctrl+1…4).
- **Mode pill**: always visible in the status bar. In `open` mode it is red; hover or click
  it to see what is sent and to which model and address.

## Tasks in TAME

If you use [TAME](https://github.com/Skitourer/tame) (`tk`, on PyPI as `tame-tasks`),
Tancrède can keep its tasks and projects in your TAME list instead of its own database, so
both tools share one list. `config init` offers it when `tk` is installed; otherwise set
`[tasks] store = "tame"` in `config.toml`.

```mermaid
flowchart LR
    you([You]) -- chat --> T[Tancrède]
    T -- "reads: tk export" --> K[(TAME list)]
    T -- "proposal card" --> you
    you -- confirms --> T
    T -- "writes: tk add / modify / done" --> K
    you -- "tk in a terminal" --> K
```

- Tancrède reads the list with `tk export` and changes it with `tk` commands, only after
  you confirm a card. It never opens TAME's database directly, so TAME's undo and
  recurrence keep working.
- If you change a task in `tk` while a card is waiting, the card is not applied and a new
  one is proposed.
- Tancrède never deletes, purges or undoes anything in TAME; reopening a completed task is
  refused (TAME cannot reopen tasks). Project names cannot contain spaces in TAME, so
  « Projet Helios » becomes `Projet-Helios`.
- If `tk` cannot be found, Tancrède stops with a clear message rather than silently using
  its own database.

## Outlook (Windows)

On Windows, Tancrède can read the emails and the calendar of **classic Outlook** (tested
target: Outlook 2024 LTSC). It asks the Outlook installed on your computer, as a macro would:
nothing is installed on a server and Tancrède contacts no server. The new Outlook is not
supported.

```toml
[outlook]
enabled = true
mail_folders = ["inbox", "sent"]   # or a path such as "Projects/Orion"
```

- `tancrede index` adds the emails of the last 90 days (`mail_days`, at most
  `mail_max_items`) to the search, through the same classification filter as documents.
- The daily brief starts with today's events; the assistant can list the coming ones.
- Read only by default. With `actions = ["read_state", "move", "draft", "appointment"]`
  (any subset), Tancrède may propose to mark an email read or unread, move it (never to
  Deleted Items), save a draft (never sent) or add a personal appointment without
  attendees; each one is a card you confirm.
- Sending, deleting (to Deleted Items only), inviting and answering invitations need
  `"send"`, `"delete"`, `"invite"`, `"respond"` in `actions`. The card only prepares: a
  dialog then shows exactly what Outlook would send (recipients, with external and
  never-seen addresses marked, full text, attachments), and its button only works after a
  few seconds. List your own domains in `internal_domains` so other addresses stand out.
- Items marked Private or Confidential are skipped (events show their times only); set
  `skip_private = false` to include them.
- Email addresses, and the names of senders and recipients, are replaced by tokens such as
  `[person-7]` before anything goes to a model, and put back in the answer on your
  computer.
- Without classic Outlook (none, or the new Outlook only), Tancrède says so once at start
  and runs as if the connector were off.
- If Outlook asks whether to allow access, your antivirus status is probably out of date:
  Outlook only allows programmatic access silently when Windows reports an up-to-date
  antivirus.

All keys are in [`docs/config.example.toml`](docs/config.example.toml).

## Try it without your data

From a clone, the `dev` profile only reads the synthetic corpus in `fixtures/synthetic/` and
only uses a mock model:

```
uv sync
uv run tancrede check-gateway
uv run tancrede index
uv run tancrede ask "When is the Orion prototype review?"
uv run tancrede ui
```

## Documentation

- [`docs/SPEC.md`](docs/SPEC.md): the product specification (modes, classification,
  agent, personality, TAME task store, Outlook connector, tests, waves).
- [`docs/DECISIONS.md`](docs/DECISIONS.md): one line per technical decision.
- [`docs/GAPS.md`](docs/GAPS.md): what the MVP does not do yet.
- [`docs/config.example.toml`](docs/config.example.toml): every configuration option.

## Development

```
uv sync
uv run pre-commit install
uv run pytest
```

The `real` profile refuses to start from a VS Code or Claude Code terminal. Conventions:
[`AGENTS.md`](AGENTS.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) ·
[`SECURITY.md`](SECURITY.md).

## License

[MIT](LICENSE). Developed with the help of Claude.

The bundled Atkinson Hyperlegible font is © 2020 Braille Institute of America, under the
[SIL Open Font License 1.1](src/tancrede/ui/assets/fonts/OFL.txt).
The bundled Atkinson Hyperlegible Mono font (terminal style) is © 2020-2024 The Atkinson
Hyperlegible Mono Project Authors, under the
[SIL Open Font License 1.1](src/tancrede/ui/assets/fonts/OFL-Mono.txt).
