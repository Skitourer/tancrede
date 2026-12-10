# Contributing

Tancrède is developed wave by wave (see the [specification](SPEC.md) §12). Agent and
contributor conventions live in
[`AGENTS.md`](https://github.com/Skitourer/tancrede/blob/main/AGENTS.md).

## Setup

```
uv sync
uv run pre-commit install
```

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
- The `real` profile refuses to start from a VS Code or Claude Code terminal.

## Documentation

The site is built with MkDocs Material; English pages are the source and each has a French
mirror `page.fr.md`, updated in the same pull request. The specification, decisions and gap
list are in English only.

```
uv run --only-group docs mkdocs serve
uv run --only-group docs mkdocs build --strict
```

## Security

Report vulnerabilities privately, see
[`SECURITY.md`](https://github.com/Skitourer/tancrede/blob/main/SECURITY.md).
