# Gap list

What the MVP (SPEC §2) does not do yet, or does only partly, found during W4. Each item
says what happens today and what would close it. Fixed items leave this list in the pull
request that fixes them.

| Area | Today | To close it |
|---|---|---|
| First launch | Opening the app without `config.toml` shows "startup refused" with the `tancrede config init` command; the person has to open a terminal. | The window offers "Set up now", which opens a terminal running `config init`, then starts the app. |
| Standalone builds | Dropped for the MVP (DECISIONS W4-04): Tancrède installs from PyPI with `uv tool install tancrede`, which needs uv and a terminal. | An executable is worth it only with set-up in the window, an installer and a code-signing certificate; the `pyside6-deploy` tooling of #51 is in the history. |
| Email refresh | Emails reach the agent only after `tancrede index` (SPEC §17); the app does not read new emails by itself, so a fresh install or a new day starts with an old list. | The app refreshes the email index in the background at start and every few minutes. |
| Pseudonyms | Names are replaced only when read in email headers (DECISIONS W3-18); a name in a document body reaches the model as is. | Out of MVP: needs entity recognition. |
| Platforms | macOS untested (SPEC §7). | Out of MVP. |
