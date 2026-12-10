# Contributing

Tancrède is developed wave by wave (see [`docs/SPEC.md`](docs/SPEC.md) §12). Agent and
contributor conventions live in [`AGENTS.md`](AGENTS.md).

## Setup

```
uv sync
uv run pre-commit install
```

## Standalone build

```
uv sync --group build
uv run python tools/build_app.py
```

`pyside6-deploy` compiles the app with Nuitka (pinned in the `build` group; on Windows it
uses Visual Studio's C compiler if present, otherwise it downloads one; on Linux it needs
`gcc`; `patchelf` comes with the `build` group). The script checks that the executable starts (`--version`, `--help`)
and writes `build/release/tancrede-<version>-<system>-<arch>.zip` (Windows) or `.tar.gz`
(Linux), with `THIRD-PARTY-NOTICES.txt` and the licence texts of everything bundled
(`tools/third_party.py`). Without arguments the executable opens the desktop app; with arguments it is the
`tancrede` command line. The `Build` workflow does the same on Windows and Ubuntu 22.04 and
attaches the archives to each published release.

## Before opening a pull request

```
uv run ruff check
uv run ruff format --check
uv run pyright
uv run pytest --cov
```

- Branch `<type>/<short-description>`, Conventional Commits (`feat`, `fix`, `docs`…).
- One topic per pull request; say why, what you verified and what a human must test.
- Use the `dev` profile and fictitious data only (`fixtures/synthetic/`). Never commit
  real documents, logs or model gateway settings.
- Changes to `policy/`, modes or profiles need the maintainer's review.
