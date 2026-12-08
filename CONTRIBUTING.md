# Contributing

Tancrède is developed wave by wave (see [`docs/SPEC.md`](docs/SPEC.md) §12). Agent and
contributor conventions live in [`AGENTS.md`](AGENTS.md).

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
