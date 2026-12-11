# Install and configure

## Install

Install [uv](https://docs.astral.sh/uv/), start your model server (for example Ollama),
then from a plain terminal (not VS Code):

```
uv tool install tancrede
tancrede config init      # a few questions, tests the model, then indexes your folders
tancrede ui               # the desktop app
tancrede shortcut         # optional: Start menu (Windows) or applications menu (Linux)
```

## Open the app

- `tancrede ui` from a terminal: messages and errors are shown there.
- `tancrede-ui`: the same app without a console window; the shortcut uses it.
- `tancrede shortcut --remove` takes the shortcut away.

## Commands

| Command | Effect |
|---|---|
| `tancrede help [command]` | help on every command |
| `tancrede version` | versions to paste into a bug report |
| `tancrede credits` | author, licences, fonts, libraries |
| `tancrede config check` | validate the configuration again |
| `tancrede config show` | print it, API keys masked |
| `tancrede config path` | the files used |
| `tancrede config edit` | open `config.toml`, validated on close |
| `tancrede config connectors` | show TAME and Outlook, activate one installed later |
| `tancrede index` | read the allowed folders (and emails) again |
| `tancrede uninstall` | delete your data and the shortcut ([Operations](../operations.md)) |

`help`, `version` and `credits` need no configuration.

## Configuration

To choose the folders Tancrède reads, use Settings → Folders in the app: add or remove
folders and excluded paths, then "Save and index"; indexing runs in the background and the
chat stays usable. Settings → Index now reads them again after many changes.

The Outlook actions and your mail domains are set in Settings → Outlook (with Outlook
connected); they apply at the next start. `config init` writes the optional `[outlook]` and
`[workload]` keys commented out with their default value: remove the `#` to change one
(`tancrede config edit`). Every option is in the commented template
[`config.example.toml`](../config.example.toml). HTTPS certificates are checked against the
system trust store, so a company certificate authority trusted by your browser is trusted
too.

Data lives in your user data directory: `%LOCALAPPDATA%\Tancrede` on Windows,
`~/.local/share/Tancrede` on Linux.

## Language

The interface follows the system language (French, otherwise English). To choose it, set
`language = "fr"` or `"en"` in `config.toml`, or use Settings → Language in the app
(applied at the next start).
