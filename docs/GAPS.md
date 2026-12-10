# Gap list

What the MVP (SPEC §2) does not do yet, or does only partly, found during W4. Each item
says what happens today and what would close it. Fixed items leave this list in the pull
request that fixes them.

| Area | Today | To close it |
|---|---|---|
| First launch | Opening the app without `config.toml` (double-click on the standalone build) shows "startup refused" with the `tancrede config init` command; the person has to open a terminal. | The window offers "Set up now", which opens a terminal running `config init`, then starts the app. |
| Standalone builds | No installer, no Start menu or desktop entry: the archive is unpacked by hand. | An installer per user (Windows) and a `.desktop` file (Linux). |
| Standalone builds | Executables are not signed: Windows SmartScreen warns on first launch. | A code-signing certificate, used by the `Build` workflow. |
| Standalone builds | Gateway plugins (SPEC §6) are separate packages found through entry points; a standalone build cannot load them. | Plugins through `pip install tancrede`, or a plugin folder read by the build. |
| Standalone builds | The build lists the licences of Python, PySide6 and every Python dependency, but not the attributions of the libraries inside Qt itself (FreeType, HarfBuzz, libpng, zlib…). | Ship Qt's attribution list for the modules bundled. |
| Standalone builds | Linux build checked by CI only (start, `--version`, `--help`); not yet tried by a person. | A manual test on a Linux desktop. |
| Pseudonyms | Names are replaced only when read in email headers (DECISIONS W3-18); a name in a document body reaches the model as is. | Out of MVP: needs entity recognition. |
| Platforms | macOS untested (SPEC §7). | Out of MVP. |
