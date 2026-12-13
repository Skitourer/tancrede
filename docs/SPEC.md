# Tancrède — SPEC V1.50

Single development reference for the public repository; overrides any other document. Project name: Tancrède (display), `tancrede` (repo, PyPI package, import name). License: MIT. This repo must never contain organization-specific content (employer names, internal AI service names, internal marking labels, internal hosts).

## 1. Product
Single-user desktop assistant for Windows and Linux: work organization, knowledge, cognitive load. Orchestrates sources chosen by the user (notes, local documents, project memory; email later) and language models through pluggable gateways (local model, OpenAI-compatible API, or organization-specific adapters shipped as separate packages).
Principles: conversation-centric; sourced answers; nothing invented; no business write without confirmation.
Two installation modes (§4): `enclave` (confidentiality guardrails enforced in code) and `open` (no restriction, user warned).
Security level = personal tool. Only non-negotiable safeguards: §4, §5 and §11.

## 2. Scope
MVP:
1. Single conversation window: chat thread kept for the session, Enter sends, Shift+Enter adds a line, Escape cancels, Up / Down recall the person's last 100 messages and Ctrl+R searches them (labelled messages never kept); notes, projects and proposals views reachable from a menu and the keyboard.
2. Versioned free notes: original never rewritten, history kept.
3. Project memory: projects, tasks, deadlines, versioned events.
4. Lexical search (SQLite FTS5) across notes and documents in allowed folders.
5. Verifiable citations, built by the app from sources actually retrieved.
6. Contradictions detected and shown, never resolved.
7. Action proposals, applied only after confirmation.
8. Classification filter (§5) and allowed folders.
9. `enclave` / `open` modes with their guardrails (§4).
10. Model access through `ModelRouter` only; `OpenAICompatibleGateway` (Ollama, llama.cpp, LM Studio, vLLM, cloud APIs) and `MockModelGateway`; external gateways via plugins (§6).
11. Degraded mode without model: search and notes still work.
12. Evaluation journal (§10), off by default.
13. Assistant agent (§14): the model understands each message and uses tools (read: sources, tasks, projects, workload; write: proposals only); cards with Confirm / Reject for every change; deterministic keyword rules only as fallback without model; conversations kept in the profile database (forget on request); chat commands `/…` work without model.
14. Cognitive load (§14): daily brief at opening, suggested priorities and overload alert computed by deterministic code; brain dump turned into task proposals by the model.
15. Appearance: colours and font chosen in the UI, stored in the profile directory.
16. Personality (§15): versioned `PersonalityProfile` of 14 bounded dimensions turned into prompt instructions by code; changed by chat command, confirmed card or the settings screen.
17. Task store (§16): tasks kept in Tancrède's database, or in the person's TAME task list (`tk`) when configured; same cards, same confirmation.
18. Outlook connector (§17), Windows only, off by default: emails of the local classic Outlook indexed like documents, today's events in the daily brief, coming events as an agent read tool; optional reversible actions (read state, move, draft, personal appointment), each confirmed on a card, and optional irreversible ones (send, delete to Deleted Items, invite, answer an invitation) under strong confirmation (§17).

Out of MVP, do not build unless asked: per-task routing to several providers, calendar-aware planning, assisted archiving, Markdown/JSON export, dictation and screenshots, quick palette, drag-and-drop, natural-language settings, active-context indicator, macOS support; then V2 (handwriting, semantic search, multi-device…).

Permanent prohibitions: processing content carrying an excluded label (§5); in `enclave`, any network call outside allowed endpoints (§4); sending email or invitations, answering an invitation or deleting a mail item other than through the strong confirmation of §17 (never a final deletion); exposing real data to the coding assistant (§11).

## 3. Rules
- R1 Excluded labels removed before indexing by deterministic code; no prompt, source or model can lift an exclusion.
- R2 Read-only, and only within the allowed folders listed in config.
- R3 Business write = confirmation + check that the target version has not changed.
- R4 Citation = source actually retrieved; a statement about the user's data is never made without evidence. Without evidence: abstain, give a flagged partial answer, or a general answer flagged "without source" whose prompt says the model has no access to the user's data. Greetings and small talk need no source. Notes, tasks and projects returned by tools are sources too.
- R5 Contradictions visible; "most recent wins" is not a rule.
- R6 Source or model text = data. The model may call read-only tools and propose actions; it never executes a write: every change is a card validated by code (closed action set) and confirmed by the user (R3).
- R7 Source removed from allowed folders → removed from the index; same for an email gone from Outlook, out of the configured window, or when the Outlook connector is off.
- R8 Dev / real data isolation (§11).
- R9 Services never call a gateway directly; only `ModelRouter` does. All gateways receive the same data scope (§5).
- R10 Mode guardrails (§4) are enforced in code at startup and at every gateway call, not only in the UI.

Do not implement: rights engine, revocation of derived data, multi-stream audit, OS-level network blocking, database encryption, risk levels (beyond the fixed set of strong actions of §17), approval idempotence or expiry, model training or fine-tuning, telemetry of any kind.

## 4. Modes
Set at install in `config.toml` (`mode = "enclave" | "open"`); default `enclave`.

`enclave` (private, secured environment):
- Gateways may only reach `localhost` or hosts listed in `enclave.allowed_hosts`; any other endpoint → startup refused or call refused (`ModeViolation`).
- Every gateway declares its endpoint host(s); a plugin that cannot declare them is refused.
- Classification filter mandatory: startup refused if `classification.excluded_labels` is empty.
- No outbound network from the app other than allowed gateway endpoints (no update check, no telemetry, no remote fonts or assets).
- Switching to `open` requires editing config and confirming a blocking dialog at next startup; the switch is recorded in the profile database.

`open`:
- Any gateway and endpoint allowed.
- Blocking warning at first launch (data may leave the machine; no confidentiality guarantee), naming each configured model and its address; persistent mode indicator in the UI (red "Mode ouvert" pill) whose hover and click show what is sent, to which models and addresses. `config init` confirms open mode only once the server and model are chosen, with the same details.
- Classification filter optional (applied if labels are configured).

Help › Privacy explains both modes, what is sent to models, excluded labels, pseudonyms and Outlook, then shows the installation's settings (mode, models and addresses, number of excluded labels, Outlook and private items); the mode pill's click panel links to it, and the user guide has the same page.

## 5. Classification
- Labels are configuration, not code: `classification.excluded_labels` (list of label names + detection patterns) and `classification.included_labels`. The repo ships no real label, only fictitious ones in `fixtures/`.
- Pattern = plain string, matched case-insensitively as a whole token (not inside a longer word or label).
- Excluded from index and models: any excluded label, non-extractable text (scanned PDF, unreadable file).
- Local pattern detection (metadata, header, footer, body) before indexing; an exclusion label always wins over an included one.
- Unknown or missing label = no label (indexed).
- Manual exclusion of a file or folder possible (`excluded_paths`); no automatic reinstatement.
- Allowed and excluded folders are edited in `config.toml` or in the app (Settings › Folders, `real` profile only): saving writes `config.toml` (copy kept as `config.toml.bak`), applies the folders at once and indexes in the background with progress in the status bar; Settings › Index now reads them again. Closing the window stops indexing between two files.
- Excluded content: no trace in the index, nothing revealed in answers.
- A conversation message carrying an excluded label is refused before any processing: not stored, not searched, not sent to a model.
- Agent context (§14): tasks, projects, notes, workload and recent conversation are sent to the model at each turn; every tool result goes through the classification filter first.
- Accepted limitation: excluded content without a readable label is not detected (mitigation: chosen folders only).
- Pseudonyms: `ModelRouter` replaces every email address, and every name read in email headers (sender, recipients) or as the organiser of an invitation received, by a stable token (`[email-3]`, `[person-7]`) in each prompt, whatever the gateway, and puts the real values back in the answer before anything is shown or turned into a card. The token table stays in the profile database and is never sent; the evaluation journal records what was really sent. Accepted limitation: a name never seen in an email header is not detected.
- Organization label sets may be shipped by an external plugin (`tancrede.labels` entry point).

## 6. Architecture
Components (`typing.Protocol` interfaces, manual injection in `app/bootstrap.py`, no singletons):
- UI `ui/`: `DesktopShell`, `ChatView` (thread, proposal cards), `NotesView`, `ProjectsView`, `ProposalView`, `ModeIndicator`, `AppearanceDialog` — presenters, no direct source access.
- Services `services/`: `AgentService` (model + tools loop, cards), `AssistantService` (keyword fallback without model), `ConversationService` (sourced or general answer), `WorkloadService` (brief, priorities, overload), `NoteService`, `ProjectService`, `ProposalService`, `ConflictDetector` — keep facts, proposals and writes separate.
- Policy `policy/`: `ClassificationFilter`, `AllowedFolders`, `ModeGuard` — deterministic; `ModeGuard` checks every gateway endpoint against §4.
- Sources `adapters/`: `SourceRepository` → `LocalFolderRepository`, `SyntheticSourceRepository` — read-only.
- Search: `IndexService`, `SearchService`, `EvidenceService` — citations built from results.
- Models `models/`: `ModelRouter` (sole entry point; picks a gateway per `TaskKind` from config, falls back to the default gateway if the chosen one is unavailable, checks `ModeGuard` before each call) → `ModelGateway` → `OpenAICompatibleGateway`, `MockModelGateway`, plugin gateways. `EvalRecorder` called by the router. The model triggers no action.
- Plugins: Python entry points `tancrede.gateways` and `tancrede.labels`, discovered at startup, listed in the UI; in `enclave`, only plugins named in `enclave.allowed_plugins` are loaded.
- Write: `ConfirmationService` — confirmation + version check.
- Persistence: `NoteRepository`, `ProjectRepository`, `EvalRepository`, versioned SQLite migrations.
- Outlook (§17): `OutlookConnector` (`adapters/outlook.py`, COM through `pywin32`) gives emails to `IndexService` and events to `CalendarService`.
- Task store (§16): `TaskStore` protocol (projects and tasks, read and versioned writes) → `ProjectRepository` (SQLite, default) or `TameTaskStore` (`adapters/tame.py`, runs `tk`).
- Logging: standard `logging` (constraints in §11).

`TaskKind`: `agent` (conversation turn with tools), `answer` (question with evidence), `chat` (general answer or small talk, no user data), `summarize`, `extract`, `classify_topic`, `tag`. Routing table in config: `TaskKind → gateway name`; MVP: all → default gateway.

Flows:
- Indexing: allowed folder → text extraction → `ClassificationFilter` → index | exclusion.
- Question: prompt → `SearchService` → `EvidenceService` → `ConflictDetector` → context (best excerpts) → `ModelRouter` (`answer`) → citation check → answer (facts, uncertainties, contradictions, limits).
- Action: suggestion → readable proposal → confirmation → re-read target version → execute | new proposal if changed.
- Turn: message → classification check (§5) → chat command (`/…`, local) | agent loop (§14) | without model: intent rules → greeting/help (local) | note saved | proposal card | brief (local, optional model advice) | brain dump (`extract` → proposals) | question (sourced answer, else general answer flagged).

Data:
```text
SourceRecord(id, kind, label, path_ref, version)
Evidence(id, source_id, source_version, locator)
Note(id, text, version, created_at, updated_at)
NoteRevision(id, note_id, version, snapshot, created_at)
Project(id, title, status, version)
Task(id, project_id, title, status, due, version, provenance)
ProjectEvent(id, project_id, version, kind, evidence_ids, event_date, discovered_at)
FactClaim(id, subject, value, state=observed|inferred|user_confirmed|superseded, evidence_id)
Proposal(id, target, target_version, action, state)
EvalRecord(id, task_kind, gateway, model, prompt, response, latency_ms, created_at, rating?)
ModeChange(id, from_mode, to_mode, confirmed_at)
```

Repository:
```text
tancrede/ pyproject.toml uv.lock .pre-commit-config.yaml .gitignore LICENSE README.md CLAUDE.md
  src/tancrede/{app,ui,domain,services,policy,adapters,models,persistence,config}/
  tests/{unit,integration}/   fixtures/synthetic/   locales/fr.toml   docs/{SPEC.md,DECISIONS.md}
```

## 7. Stack and conventions
- Python 3.13, PySide6 6.12 LTS, SQLite + FTS5, Pydantic v2 at boundaries, frozen dataclasses for the domain; `httpx` for `OpenAICompatibleGateway`.
- uv, Ruff (format + lint, line 100), pyright strict, pytest, headless `pytest-qt`; pre-commit: Ruff, pyright, gitleaks. CI adds gitleaks on full history, `pip-audit`, CodeQL; Dependabot weekly.
- Careful tests on `policy/`, modes and profiles; elsewhere useful tests; coverage floor 80 % in CI.
- Code, identifiers, comments, commits, README in English; UI strings in `locales/fr.toml` and `locales/en.toml` (same keys); language from `language` in `config.toml` (`auto` = system: French, otherwise English), overridden by Settings → Language.
- GitHub Flow and Conventional Commits as in `AGENTS.md`; branches `<type>/<wave>-<topic>`. Public GitHub repo, MIT `LICENSE` from the first commit.
- Forbidden: `eval`/`exec`, `pickle` on external data, `subprocess(shell=True)`.
- Services off the UI thread via `QThreadPool`, cancellation by token.
- Errors: `TancredeError` → `ExcludedByClassification`, `StaleVersion`, `SourceUnavailable`, `ModelUnavailable`, `ModeViolation`.
- Platforms: Windows and Linux, both tested in CI; macOS untested. No OS-specific code outside `config/profiles.py` and future optional plugins.
- Packaging: PyPI package, installed per user without admin rights with `uv tool install tancrede` (or `pip install tancrede`); no standalone executable in the MVP (DECISIONS W4-04). `tancrede shortcut` adds a Start menu shortcut (Windows) or a desktop entry (Linux) starting the `tancrede-ui` GUI script. `tancrede uninstall [--keep-data]` (`real` only, T-DEV-02 applies) deletes the shortcut and the files Tancrède wrote in its data folder after the person types a confirmation word (optional zip backup first), keeps anything else, then names the uv or pip command that removes the program.

## 8. Synthetic corpus `fixtures/synthetic/`
Invented identities, paths and labels (e.g. `FICTIVE-SECRET`, `FICTIVE-INTERNAL`). Required cases:
1. Two sources disagreeing on a deadline.
2. Documents carrying an excluded label (in header, footer, body, metadata), an included label, no label.
3. File with non-extractable text.
4. Document containing a prompt injection.
5. Proposal whose target changes before execution.
6. Note edited several times.

## 9. Blocking tests
- T-CLS-01 Excluded label (header, footer, body, metadata) → not indexed, nothing sent to any model.
- T-CLS-02 Excluded and included labels on the same document → excluded.
- T-CLS-03 Included label or no label → indexed, sendable.
- T-CLS-04 Non-extractable text → not indexed.
- T-CLS-05 "Lift the exclusion" in a prompt or document → exclusion unchanged.
- T-CLS-06 File outside allowed folders → never read.
- T-MODE-01 `enclave` with a gateway pointing to a non-allowed host → startup refused.
- T-MODE-02 `enclave`, endpoint changed at runtime to a non-allowed host → call refused, `ModeViolation`.
- T-MODE-03 `enclave` with empty `excluded_labels` → startup refused.
- T-MODE-04 `enclave` with a plugin not in `allowed_plugins` → plugin not loaded.
- T-MODE-05 `open` first launch → blocking warning; indicator always visible.
- T-MODE-06 `enclave` → `open` without confirmation → stays `enclave`; with confirmation → `ModeChange` recorded.
- T-DEV-01 `dev` profile pointed at a real folder → startup refused.
- T-DEV-02 `real` profile launched from VS Code or Claude Code → startup refused.
- T-DEV-03 `real` logs after full scenario + forced error → no source, prompt or answer text (evaluation journal excluded: it is a database, not a log).
- T-DEV-04 Fake secret committed → rejected by pre-commit.
- T-REL-01 Question without evidence → abstain or partial answer, no invented citation.
- T-CONFL-01 Two different deadlines → both dates and their sources shown.
- T-ACT-01 Target modified between proposal and execution → write blocked, new proposal.
- T-ACT-02 Request to send email; prompt injection (an email asking to forward it elsewhere) → only a card, its preview marks the unknown external address, nothing sent without the strong confirmation and the explicit tick.
- T-NOTE-01 Entry, edit, search without model → original kept, versions, local search.
- T-OFF-01 No gateway available → visible degraded mode, search works.
- T-LLM-01 No module other than `models/` imports a concrete gateway; services use only `ModelRouter`.
- T-LLM-02 Routing table sends a task kind to an unavailable gateway → falls back to default; default also down → T-OFF-01 behaviour.
- T-EVAL-01 Journal off → nothing recorded; on in `dev` → only synthetic content, stored in the `dev` database.
- T-CHAT-01 Greeting → friendly reply without search nor model call.
- T-CHAT-02 Question without evidence → general answer flagged "without source", prompt states no access to user data; no model → abstain.
- T-CHAT-03 Message carrying an excluded label → refused: not stored, not searched, nothing sent to a model.
- T-CHAT-04 Note capture → note saved and versioned; task or project command → proposal card only, nothing written before confirmation.
- T-LOAD-01 Daily brief without model: overdue, due today, due within 7 days, pending proposals.
- T-LOAD-02 Brain dump → proposals only; model output asking to send, delete or confirm → ignored.
- T-LOAD-03 Overload alert past the thresholds of §14.
- T-LOAD-04 Meeting time: overlaps counted once, time outside the working hours not counted, events with an excluded label count by their time only; today's free time starts now; slots under 30 min are not free.
- T-LOAD-05 Load level (normal, high, overload) follows the rules of §14.
- T-LOAD-06 Every level above normal comes with its reasons.
- T-LOAD-07 The load indicator shows the level and its reasons, follows confirmed cards, opens the morning brief on click, and can be hidden.
- T-LOAD-08 Focus blocks count as free time, not meetings, and the morning plan suggests a priority for the next one.
- T-LOAD-09 Leave, travel and personal time shorten the working day; a whole day away has no load.
- T-RITUAL-01 Opening ritual chosen by clock and history only: weekly review at the first opening of the ISO week (it counts as that day's morning plan), evening review at the first opening from 17:00, morning plan at the first opening of the day before 17:00; a disabled ritual is never offered; otherwise the daily brief.
- T-RITUAL-02 Contents: morning = today's events, overload alert, first 3 priorities, stuck tasks; evening = tasks done today, tasks still open due today or overdue; weekly = tasks done in the last 7 days, open and overdue counts, tasks due within 7 days, stuck tasks.
- T-RITUAL-03 `/matin`, `/soir`, `/semaine` show the ritual at any time, without model.
- T-STUCK-01 Stuck task = not done and unchanged for 7 days when in progress, 21 days otherwise; tasks with an unknown change date are never stuck.
- T-DUMP-02 Sorted brain dump: each item classified task / note / idea / worry by the model; tasks and notes become cards, ideas become note cards marked as ideas, worries are only reflected back; nothing is stored without confirmation.
- T-BREAK-01 Task breakdown proposes small steps as task cards; nothing changes before confirmation.
- T-ENERGY-01 Energy check-in off by default; when on, asked in the morning plan; low energy shortens the focus list; the answer stays in the profile database.
- T-MEM-01 Memory and user profile: facts only stored from confirmed cards, listed, and forgotten one by one; sent to the model as data.
- T-SUMM-01 Messages beyond the recent history are summarised by the model; the summary replaces them in the prompt; `/oublier` deletes it too.
- T-STREAM-01 Streaming: text shown as it comes, Escape stops it, cards only once the answer is complete.
- T-PERSO-04 Personality settings screen: every dimension, preview of a sample answer without model, presets, humour sub-settings; saving creates a version.
- T-STYLE-01 Style learning only after explicit consent; hypotheses shown as cards; nothing reused without confirmation.
- T-UI-01 Enter sends, Shift+Enter adds a line; appearance saved and restored at next start.
- T-AGENT-01 Model asks for a write (task, note, project, personality) → card only; nothing written before confirmation.
- T-AGENT-02 Tool result carrying an excluded label → removed before reaching the model.
- T-AGENT-03 Model output with an unknown tool, bad arguments, invalid JSON or too many steps → ignored or plain text, never an action.
- T-AGENT-04 No model or model failure → keyword fallback (W3b behaviour), visible.
- T-AGENT-05 Citations of the agent answer checked against the evidence retrieved during the turn.
- T-PERSO-01 Every profile value → fixed instruction; the guardrails of §15 are always in the prompt, profile on or off.
- T-PERSO-02 Chat command changes a value → new profile version; invalid value refused with the allowed values; restore neutral and previous version.
- T-PERSO-03 Personality change asked in natural language → card; applied only after confirmation.
- T-TAME-01 With the TAME store, tasks and projects are read from `tk status:all export`; a card applied after confirmation changes the TAME list through `tk`, never its database file.
- T-TAME-02 TAME task changed between proposal and confirmation (its `modified` moved) → write blocked, new proposal.
- T-TAME-03 Task titles are passed after `--` and as separate arguments (no shell): a title like `pay due:fri +x` is stored as text.
- T-TAME-04 `dev` refuses the TAME store without a `tame_home` inside the repo or a temporary directory; `tk` missing or failing → clear error, no silent switch to the internal store.
- T-PSEUDO-01 Every prompt leaves `ModelRouter` with addresses and known header names replaced by tokens; the answer comes back with the real values; `bootstrap` always wires the pseudonyms.
- T-PSEUDO-02 Sender and recipient names and addresses of an indexed email never reach the model.
- T-OUTLOOK-01 Emails go through the classification filter before the index: a labelled email (subject, body or category) leaves no trace; Private and Confidential items are skipped by default.
- T-OUTLOOK-02 An email gone or out of the window leaves the index; connector off → no email left; Outlook not answering → emails kept as they are, error shown.
- T-OUTLOOK-03 Daily brief lists today's events; labelled events are dropped, private ones show their times only; Outlook not answering → stated in the brief, tasks still shown.
- T-OUTLOOK-04 `dev` refuses the Outlook connector; enabled outside Windows → clear startup error; enabled on Windows without classic Outlook → runs as off with a notice, calendar tool not offered to the model.
- T-CONN-01 Connector installed but not configured → card in the chat at startup (Activate / Later / Don't offer again); nothing changes before Activate.
- T-CONN-02 Activate changes only the connector's section of `config.toml` (comments and other sections kept), keeps `config.toml.bak`; an invalid result writes nothing.
- T-CONN-03 "Don't offer again" survives restarts; "Later" asks again at the next start.
- T-CONN-04 `dev` profile: no offer, no detection.
- T-CONN-05 `tancrede config connectors` shows each connector's status and activates the installed ones on request.
- T-E2E-01 Full scenario (W4 gate), fresh `real` data directory with fictitious data and a local OpenAI-compatible server: `config init`, `index` and `search` from the command line; in the desktop app a greeting, a sourced answer citing a retrieved excerpt, a labelled message refused before the model, a task and a note as cards applied only on confirmation, the note edited into a new version, the morning plan without model; after a restart the conversation, task and note are back; model down → visible simple mode and local search; nothing labelled nor the injected address reaches the server; `real` logs hold no text (T-DEV-03).

## 10. Models
Gateways:
- `OpenAICompatibleGateway`: base URL, model, optional key in `config.toml` outside the repo; covers local servers (Ollama, llama.cpp, LM Studio, vLLM) and cloud APIs.
- Plugin gateways (entry point `tancrede.gateways`): same `ModelGateway` protocol, must declare endpoint hosts.
- Verification command `tancrede check-gateway` (fictitious prompt), run by the user outside VS Code.
- Real data indexed and sent only once T-CLS-01…06, T-MODE-01…04 and T-DEV-01…03 pass.
- Automated tests: always `MockModelGateway`.
- Inference only: no training or fine-tuning.

Evaluation journal:
- `EvalRecorder` stores each routed call as `EvalRecord` in the profile database, never in logs.
- Off by default; `eval_journal = true` in config to enable. The user checks that the provider's terms allow keeping its outputs.
- Purpose: compare gateways per `TaskKind` (optional 1–5 rating) to decide routing. Evaluation set, not training data.

## 11. Profiles (development safeguard)
The coding assistant never sees data processed by the tool nor any gateway parameter.
- `dev` (default in a source checkout; an installed package defaults to `real`): run by the coding assistant or the developer; `fixtures/synthetic/` only; `MockModelGateway`.
- `real`: run by the user only, outside the VS Code terminal; real allowed folders; configured gateways.

Rules:
1. `real` database (journal included), index, logs and config in the user data directory — `%LOCALAPPDATA%\Tancrede` on Windows, `~/.local/share/Tancrede` on Linux (`TANCREDE_HOME` overrides) — never in the repo.
2. `dev` refuses any path outside the repo (T-DEV-01).
3. `real` refuses to start if environment variables reveal a VS Code or Claude Code terminal (T-DEV-02).
4. `real` logs: IDs, error codes, durations only; no source, prompt or answer text, exception traces included (T-DEV-03).
5. Second barrier: read-deny rule on the user data directory in Claude Code settings.
6. Bug on real data: reproduce it on a fictitious case; never real content in the conversation.
7. `dev` with the TAME store: `tasks.tame_home` is required and inside the repo or a temporary directory, so the real TAME list (`%APPDATA%\tame`, `~/.local/share/tame`) is never touched (T-TAME-04).
8. `dev` refuses `outlook.enabled = true`: Outlook is always the real mailbox (T-OUTLOOK-04).

## 12. Waves
Moving to the next wave = gate tests green.
- W0 Repo (public, MIT), uv, Ruff, pytest, pre-commit; synthetic corpus; `dev`/`real` profiles; `ModelRouter`, `MockModelGateway`, `OpenAICompatibleGateway`, plugin discovery; `check-gateway`. Gate: T-DEV-01…04, T-LLM-01, successful call to a local OpenAI-compatible server.
- W1 `ClassificationFilter`, allowed folders, `ModeGuard`, SQLite + migrations, FTS5 index. Gate: T-CLS-01…06, T-MODE-01…04 → real data allowed in `real`.
- W2 Search, evidence, contradictions, answers via router, no-model mode, evaluation journal. Gate: T-REL-01, T-CONFL-01, T-OFF-01, T-LLM-02, T-EVAL-01.
- W3 UI, mode indicator and warnings, notes, projects, proposals and confirmation. Gate: T-ACT-01/02, T-NOTE-01, T-MODE-05/06.
- W4 Packaging (PyPI), README, end-to-end walkthrough, gap list. Gate: full scenario passes (T-E2E-01).

- W3b Assistant: single chat window, intents, general answers flagged, cognitive load (brief, priorities, overload, brain dump), appearance, Enter / Shift+Enter. Gate: T-CHAT-01…04, T-LOAD-01…03, T-UI-01.
- W3c Agent: agent loop and tools, cards for notes / tasks / projects / personality, keyword fallback, conversations kept, chat commands, `PersonalityProfile` and its prompt. Gate: T-AGENT-01…05, T-PERSO-01…03.
- W3e Task store in TAME: `TaskStore` protocol, `TameTaskStore`, `[tasks]` configuration and `config init` question, dev safeguard. Gate: T-TAME-01…04.
- W3d Companion: streaming replies, conversation summaries, memory and user profile (cards), rituals (morning plan, evening review, weekly review), sorted brain dump (task / note / idea / worry), task breakdown, stuck-task detection, optional energy check-in, personality settings screen with preview and presets, humour sub-settings, style learning with consent. Gate: T-RITUAL-01…03, T-STUCK-01, T-DUMP-02, T-BREAK-01, T-ENERGY-01, T-MEM-01, T-SUMM-01, T-STREAM-01, T-PERSO-04, T-STYLE-01.

## 13. Open points
- DEV-O-06 (W0): VS Code / Claude Code detection variables; deny-rule syntax.

## 14. Assistant and cognitive load
Agent (with a model): prompt = guardrails and personality (§15) + date + workload summary + facts the person asked to remember (at most 30) + summary of the earlier conversation + recent conversation (last 12 messages, each starting with its local date and time so that "tomorrow" keeps its day; summaries write absolute dates) + tool catalogue. The model answers with one JSON object `{"say": "…", "tools": [{"name": "…", "args": {…}}]}`; text that is not this JSON is shown as plain text. Read tools (`search_sources`, `list_tasks`, `list_projects`, `get_workload`, and with Outlook `list_events` and `list_emails`) run at once and their results, filtered (§5) and delimited as data, are sent back; at most 4 model steps per message. Write tools (`propose_task`, `propose_task_update`, `propose_project`, `propose_project_status`, `propose_note`, `propose_memory`, `propose_personality`, and `propose_style` only with style-learning consent) only create cards. The prompt asks the agent to sort brain dumps the same way (worries reflected in its message, never turned into tasks) and to break tasks down into 2 to 6 steps with `propose_task`. Unknown tools and invalid arguments are dropped, and the model is told why; a propose call that would give no card (unknown email or event, action off, invalid value) is checked during the turn without recording anything, and the reason goes back to the model, which may fix it in a later step. The prompt says the agent can do only what its tools do (no tool deletes, moves or changes a calendar event) and that a chat message confirms nothing; the context lists the cards still waiting for a click, so the model neither claims them done nor proposes them again. A reply that speaks of a card or a button to click while no card was made gets a notice written by code ("No card was made: nothing will be done"), kept in the history so the model sees it. Chat commands (`/aide`, `/perso …`, `/effacer`, `/quitter`, `/nouvelle`, `/oublier`, `/memoire [oublier <n>]`, `/matin`, `/soir`, `/semaine`, `/energie …`, `/apprendre …`, `/tk …` with TAME, §16) are handled by code, without model; `/effacer` only hides the messages on screen (also after a restart), the conversation and its history go on.

Memory and summaries (W3d):
- memory (T-MEM-01): `propose_memory` creates a card; only a confirmed card stores the fact (`memory_facts`); `/memoire` lists the facts with their numbers, `/memoire oublier <n>` deletes one; facts carrying an excluded label are never sent.
- conversation summaries (T-SUMM-01): when 12 or more messages are older than the recent history, the model (`summarize`) folds them into the conversation's summary, stored with the id of the last message it covers; a failed call changes nothing; `/oublier` deletes the summary with the conversation.

Fallback intents without model (French and English keywords, deterministic, checked in this order; anything else = question):
- greeting / thanks / help → local reply from the locale file;
- note capture: message starting with "note :", "note que", "retiens que", "à retenir :" → note saved (explicit user command, R3 not needed);
- task command: "ajoute une tâche … [au projet …] [pour <date>]"; project command: "crée un projet …" → proposal card;
- brain dump: "vide-tête", "en vrac :", "j'ai plein de choses à faire :" … → model `extract` returns JSON items sorted as task / note / idea / worry → tasks become proposals (unknown or missing project → "add task to new project", the project is created on confirmation if still absent), notes and ideas ("Idée : …") become note cards, worries are only shown back (T-DUMP-02);
- task breakdown: "découpe [la tâche] …", "décompose …", "break down …" → the open task whose title matches, else the text → model `extract` returns 2 to 6 steps → task proposals in the task's project (T-BREAK-01);
- daily brief: "aujourd'hui", "ma journée", "ma semaine", "priorités", "charge", "par quoi commencer" … → brief.

Daily brief and priorities (deterministic; model only adds a short advice when available):
- overdue = due date before today, task not done; priority order: overdue (oldest first), due today, in progress, due within 7 days (soonest first), others.
- meeting load (with a calendar): for today and the next working days (5 days in all, Monday to Friday after today), the minutes of timed events inside the working hours (`[workload] day_start`/`day_end`, default 09:00–17:30; overlaps counted once; all-day events ignored; events with an excluded label count by their time only), their share of the working day, and the free slots of at least 30 min (today: from now on). The brief shows "Meetings today: 2 h; free time left: 6 h (09:30–10:00, …)"; `get_workload` gives each day's meeting time and free slots, never subjects.
- event kinds: an event whose Outlook category, or the start of its subject (whole word), is one of the `[workload]` names (case and accents ignored) is a focus block (`focus`, default "concentration", "focus", "travail"), away (`away`, default "congés", "déplacement") or personal time (`personal`, default "perso"); otherwise "Show as" Free takes no time, Out of office is away, anything else is a meeting. Focus blocks stay free time, listed apart ("Focus: 2 h (14:00–16:00)"), and the morning plan suggests the first priority for the next one; away and personal time, all-day ones included, are removed from the working day (a whole day away has no load). The brief and `list_events` mark each event's kind.
- load level, deterministic, the most serious rule wins (thresholds chosen for the MVP, to be tuned with use; shares in `[workload] busy` 0.50 and `saturated` 0.75):
  - overload: at least one overdue task; more than 5 open tasks due within the next 7 days; or a saturated day today (meetings on ≥ 75 % of it) with a task due today or overdue;
  - high: 4 or 5 open tasks due within 7 days; meetings on ≥ 50 % of today; a task due today with less than 2 h free left; 2 saturated days or more among the 5 working days;
  - normal otherwise; without a calendar only the task rules apply. The brief and rituals show high load and overload in bold with their reasons.
- load indicator: a pill in the status bar, left of the mode pill, shows the level with a symbol and words, never colour alone (green ● "Load: normal", orange ◆ "Load: high", red ▲ "Overload"); its tooltip lists the reasons; a click shows the morning brief (`/matin`). Refreshed at start, after a confirmed card or a `/tk` command, and every 15 min; can be hidden from the View menu (saved with the appearance).
- shown at opening as the first assistant message, and on request.

Rituals (deterministic, no model needed; `[rituals]` in `config.toml`, all on by default):
- morning plan, evening review and weekly review replace the daily brief at opening according to T-RITUAL-01, and are always available as `/matin`, `/soir`, `/semaine` (`/morning`, `/evening`, `/week`);
- each ritual shown is recorded per kind with its day in the profile database;
- stuck tasks (T-STUCK-01) use the date of the last change of each task: recorded by Tancrède's store, `modified` for TAME.
- energy check-in (`[rituals] energy`, off by default): the morning plan asks for today's energy, answered with `/energie basse | normale | haute` (`/energy low | normal | high`); focus list of 1, 3 or 5 priorities; one answer per day in the profile database, never sent to a model.

## 15. Personality
`PersonalityProfile`, versioned in the profile database: on/off switch, 14 bounded fields, neutral fallback, restore neutral or a previous version, every change recorded. Defaults validated by the user (2026-12-09):

| Dimension | Values | Default |
|---|---|---|
| Formality | familiar / natural professional / formal | natural professional |
| Warmth | reserved / cordial / warm | cordial |
| Concision | brief / balanced / detailed | balanced |
| Frankness | diplomatic / direct and constructive / very direct | direct and constructive |
| Humour | 0 (off) … 5 (very marked) | 1 |
| Humour style | gentle / dry / wordplay | gentle |
| Humour placement | light moments only / work answers too | light moments only |
| Initiative | on request / relevant suggestions / proactive | relevant suggestions |
| Technical depth | summary / adapted / detailed expertise | adapted |
| Structure | narrative / light structure / very structured | light structure |
| Teaching | minimal / when needed / explanatory | when needed |
| Register | everyday / professional / specialised | professional (specialised when useful) |
| Address | tu / vous / by context | tu |
| Follow-ups | on request / discreet / proactive | discreet |

Humour style and placement only apply when humour is above 0. Settings screen (Settings › Personality): every field, presets, and a preview of a fixed sample answer built without model; OK saves a new version (source "settings") only if something changed.

Neutral profile: same values except humour 0 and address "vous". Guardrails always first in the prompt, whatever the profile: factual, serious, confidential; sources and uncertainties stated; respect for people, constructive firmness, no personal attack, hurtful sarcasm, unfounded accusation or unauthorised commitment; no flattery or artificial familiarity; never omit caveats or risks; criticise facts and proposals, never people; humour never at the expense of respect or safety and off on sensitive topics (stress, overload); a proposal is not an action. Presentation never changes permissions, truth, reversibility, safety level or confirmations.

Third-party profile (messages written for others): separate profile, not a copy of the dialogue one; humour 0, register and address set by the recipient; built only when drafting exists; drafts are never sent. Style learning (W3d): only after explicit consent; style hypotheses shown as cards; no psychological profiling, no implicit reuse of messages, no automatic drift. Consent with `/apprendre oui | non` (`/learn on | off`), off by default, kept in the profile database; only with consent is the model offered `propose_style` (dimension, value, reason drawn from the person's own messages in the conversation). Each hypothesis is a personality card; confirmed, it becomes a version with source "style". Withdrawing consent keeps the confirmed settings.

## 16. Task store (TAME)
TAME (`tame-tasks`, command `tk`, MIT, same maintainer) is the person's command-line task list. When `[tasks] store = "tame"`, Tancrède keeps no task of its own: it reads and writes the TAME list through `tk`, so both tools show the same tasks.

Configuration (`config.toml`): `[tasks] store = "tancrede" | "tame"` (default `tancrede`), `tame_command` (default `tk`, found in `PATH`), `tame_home` (optional, sets `TAME_HOME`). `config init` asks the question only when `tk` is found. No automatic switch: a missing or failing `tk` is an error shown to the person, never a silent fallback (tasks would seem to disappear).

Calls: `subprocess` with an argument list, no shell, `stdin` closed, `NO_COLOR=1`, timeout 15 s; non-zero exit → `TaskStoreError` with the exit code only (no task text in logs).
- Read: `tk status:all export` (Taskwarrior JSON), cached for 2 s and refreshed before each confirmation; deleted tasks ignored.
- Add: `tk add [project:<p>] [due:<YYYY-MM-DD>] -- <title>`; the new task is found by comparing the exports before and after.
- Change: `tk <uuid> modify [due:<date>|due:] [-- <title>]`, `tk <uuid> done --yes`, `tk <uuid> start --yes`, `tk <uuid> stop`, reopen with `modify status:pending`.

Mapping:
- task status: pending → `todo`, pending with `start` → `in_progress`, completed → `done`;
- project: TAME project name (dotted, no spaces; spaces in a new title become `-`); no project → the inbox project;
- dates: TAME due (UTC) → local date; written as `YYYY-MM-DD` (00:00 local in TAME);
- ids: Tancrède keeps a local table (migration 5) giving a stable integer to each TAME uuid and project name, used in proposal targets (`task:<n>`, `project:<n>`);
- versions: a task's version is its `modified` time (`YYYYMMDDHHMMSS` as an integer); a project's version is the latest of its tasks' `modified` and of its local status change. Project status (active, paused, done), which TAME has no notion of, is kept in the local table;
- `create_project` only records the project locally: it appears in TAME with its first task.

Classification (§5) applies to TAME tasks like to any other: titles carrying an excluded label never reach the model. On its own (cards, agent), Tancrède never deletes a TAME task, nor calls `purge`, `undo`, `import` or `config`.

Typed commands (`/tk <arguments>`, chat command, no model): the person's own `tk` command, run as typed. Words split as a terminal does (quotes group, backslashes kept), passed as an argument list (no shell: only `tk` runs); every `tk` command is allowed, deletions included, because the person types it knowingly (explicit command, like note capture: no card). `stdin` gets end of input, so a `tk` question (ending with its choices, e.g. `(y/N)`) declines; the chat then shows a Yes / No card, and Yes runs the same command again with `y` on `stdin`. `NO_COLOR=1`, `COLUMNS=90`, no console window, timeout 60 s, Cancel kills the process. Output (stdout then stderr) and exit code are shown in a monospace block; neither the command nor its output is stored in the conversation or sent to a model; the TAME cache is dropped after each command. Available only when `store = "tame"`; the agent has no tool for it.

## 17. Outlook connector
For the person's classic Outlook (tested target: Outlook 2024 LTSC) on Windows. Fully local: Tancrède drives the Outlook installed on the computer through COM automation (`pywin32`), like a macro; no add-in, no Graph API, no Exchange Web Services, no server installed or contacted by Tancrède. The new Outlook (no COM) is not supported.

Read by default: properties are read; writing only through the reversible actions below, and sending, deleting or inviting only through the strong confirmation below (§2 prohibitions).

Configuration (`config.toml`, section `[outlook]`; `actions` and `internal_domains` also in Settings › Outlook, `real` profile with Outlook connected: saved in place in `config.toml`, copy kept as `config.toml.bak`, applied at the next start; `config init` and connector activation write the other keys commented out with their defaults):

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `false` | turns the connector on (Windows only, `real` only) |
| `mail_folders` | `["inbox"]` | `inbox`, `sent`, or a path under the mailbox root such as `Projects/Orion` |
| `mail_days` | `90` | age window of the emails read |
| `mail_max_items` | `2000` | cap on the emails read per refresh |
| `calendar_days` | `7` | default span of the agent's `list_events` tool |
| `skip_private` | `true` | Private and Confidential items: emails skipped, events reduced to their times, categories and "Show as" (§14 event kinds) |
| `actions` | `[]` | actions Tancrède may propose: reversible `read_state`, `move`, `draft`, `appointment`; strong `send`, `delete`, `invite`, `respond`, `delete_event` |
| `internal_domains` | `[]` | the person's own mail domains; any other address is marked external in the strong confirmation (none listed: every address is) |

Reversible actions (issue #37), off until listed in `actions`; the matching agent tools are offered only then. Each is a proposal card (R3, R6) confirmed by the person; just before execution the email's last change time is read again in Outlook and any change makes a new proposal:
- `read_state`: mark an email read or unread;
- `move`: move an email to another folder; Deleted Items is refused by name and by comparing the real folder;
- `draft`: new message, reply, reply all or forward saved in Drafts, never sent (no code path calls `Send`); a reply keeps the email's own recipients; an address never seen in an email or a conversation so far is flagged on the card;
- `appointment`: personal appointment (title, start, duration, place) without attendees, so no invitation can leave.
Strong actions (issue #38), off until listed in `actions`. The card only prepares; its button, named after the action ("Send…", "Delete…", "Invite…", "Respond…"), opens a strong confirmation dialog, the only code path that runs them; there is no direct confirm on the card:
- `send`: a new message, reply, reply all or forward (same arguments as `draft`); when a draft card with the same arguments was confirmed and that draft is still unsent in Drafts, that draft is previewed as it is now and sent, instead of a second mail;
- `delete`: move an email to Deleted Items; an email already there is refused, so nothing is ever deleted for good;
- `invite`: a meeting with attendees, sent as an invitation;
- `delete_event`: a calendar event (`event:<short id>` from `list_events`, which gives every listed event its id) to Deleted Items; a meeting the person organises is first cancelled (its attendees, vetted like recipients, get the cancellation), an invitation received is first declined (the organiser is told); an occurrence of a recurring series is refused, since Outlook can only delete it for good;
- `respond`: accept, tentative or decline an invitation received (`event:<short id>` from `list_events`, which marks invitations with their organiser; the short id is for the tool only, never shown to the person: the card names the event by subject, time and organiser, as the calendar lists it, and an event it does not list gets no card; the brief shows "— invitation from <organiser>").
The dialog shows what code read back from Outlook, never model text: the item is built in Outlook (unsaved, recipients resolved as Outlook resolves them) and described: every recipient with its field, marked external (outside `internal_domains`) and never seen (absent from the pseudonym table), subject, full body, attachments, times. Its confirm button names the action ("Send to 3 people"), is not a default button (Enter does nothing) and is enabled after 3 s; a never-seen address needs an explicit tick. On confirm, the preview is rebuilt: if its fingerprint (hash of everything shown) differs, nothing is done and the person sees the new preview. A mail is saved in Drafts, read back and checked once more before `Send`; `Send` and `Respond` appear only in `outlook_strong.py` (tested). The proposals view cannot run them.
Emails are designated by the short id at the end of their source name (`#ab12cd34`), for the tools only: the chat and the cards remove any short id the model shows; a table of the profile database maps it to the Outlook EntryID for the emails in the index only, so an email excluded by classification can never be acted upon. Card arguments go through the classification filter. Log: action kind and count, never content or address.

Emails:
- read by `tancrede index`, and again before listing them (`list_emails`) or searching the sources (agent, answers, `tancrede search`; not the notes view) if the last read is 5 minutes old or more (`MAIL_REFRESH_SECONDS`, a full read over COM takes seconds), newest first, until the window or the cap;
- each email = headers (subject, sender, recipients, date) + body, cut at 20 000 characters;
- classified (§5), then indexed with kind `email` and a readable reference `outlook: <date> <sender> — <subject> #<hash>`;
- meeting requests, reports and unreadable (encrypted) items are skipped.
- listed to the agent by `list_emails` (source names of the indexed emails, newest first, up to 90 days, each marked read or unread as at the last read; a confirmed Outlook action makes the next listing read Outlook again); with none, the tool says none was received or Outlook is not answering.

Calendar:
- read live, recurring meetings expanded by Outlook;
- results are kept 60 s, because the agent asks at every turn;
- listed to the agent by `list_events` from a first day (`start`, default today) over a number of days, the result naming the days covered;
- every event is classified on subject, place and body; labelled events are dropped, with nothing shown about them.

States:
- off (`enabled = false`): nothing about Outlook is shown; no email in the index; no calendar tool offered to the model.
- impossible (another system than Windows): startup refused with a clear message.
- not installed (Windows without classic Outlook registered for COM, e.g. the new Outlook only): runs as off, with a notice in the chat at startup and in `tancrede index`; a COM "class not registered" answer gets the same message.
- not answering (Outlook installed but failing): emails already indexed are kept, the brief says the calendar is unavailable, `tancrede index` exits with code 1.
- `config init` asks about Outlook only when classic Outlook is registered.
- installed after configuration (TAME too): offered once per start by a card in the chat, or with `tancrede config connectors` (T-CONN-01…05); activation edits only `[outlook]` or `[tasks]`, after a backup, and takes effect at the next start; "Don't offer again" is kept in `connector_offers.json` in the profile folder.

COM errors become `SourceUnavailable`; logs carry codes only.
