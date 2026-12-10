# Operations

Tancrède is a desktop app: there is no server to deploy. Everything it keeps is in one data
folder, `%LOCALAPPDATA%\Tancrede` on Windows and `~/.local/share/Tancrede` on Linux
(`TANCREDE_HOME` points elsewhere, for a portable install).

| File | Content |
|---|---|
| `config.toml` | configuration; `config.toml.bak` is the copy made before a change |
| `tancrede.db` | notes, projects, tasks, proposals, conversations, index (SQLite) |
| `appearance.json` | theme, font, language chosen in the app |
| `connector_offers.json` | connectors you asked not to be offered again |
| `logs/` | event codes only, never content |

## Install

See [Install and configure](guide/install.md).

## Upgrade

Close the app, back up the data folder (below), then:

```
uv tool upgrade tancrede
tancrede version
```

The database is migrated at the first start of the new version.

## Back up

Close the app, then copy the whole data folder somewhere safe (another disk, your backup
tool). Copying it while the app runs may give an inconsistent database.

## Restore

Close the app, put the copied folder back in place of the data folder, start the app.

## Roll back

Install the previous version, then restore the backup made before the upgrade (a newer
database may not open with an older version):

```
uv tool install "tancrede==<previous version>"
```

## Uninstall

`tancrede uninstall` offers a zip backup in your home folder, asks you to type a word,
deletes the files Tancrède created and the shortcut, then tells you the command that
removes the program (`uv tool uninstall tancrede`). `--keep-data` keeps the data folder.
