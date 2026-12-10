# Contribuer

Tancrède est développé vague par vague (voir la [spécification](SPEC.md) §12, en anglais).
Les conventions des agents et des contributeurs sont dans
[`AGENTS.md`](https://github.com/Skitourer/tancrede/blob/main/AGENTS.md).

## Mise en place

```
uv sync
uv run pre-commit install
```

## Avant d'ouvrir une pull request

```
uv run ruff check
uv run ruff format --check
uv run pyright
uv run pytest --cov
```

- Branche `<type>/<courte-description>`, Conventional Commits (`feat`, `fix`, `docs`…).
- Un sujet par pull request ; dites pourquoi, ce que vous avez vérifié et ce qu'un humain
  doit tester.
- Utilisez le profil `dev` et des données fictives uniquement (`fixtures/synthetic/`). Ne
  commitez jamais de documents réels, de journaux ou de réglages de passerelle de modèle.
- Les changements de `policy/`, des modes ou des profils demandent la relecture du
  mainteneur.
- Le profil `real` refuse de démarrer depuis un terminal VS Code ou Claude Code.

## Documentation

Le site est construit avec MkDocs Material ; les pages anglaises sont la source et chacune a
un miroir français `page.fr.md`, mis à jour dans la même pull request. La spécification, les
décisions et la liste des écarts sont en anglais seulement.

```
uv run --only-group docs mkdocs serve
uv run --only-group docs mkdocs build --strict
```

## Sécurité

Signalez les vulnérabilités en privé, voir
[`SECURITY.md`](https://github.com/Skitourer/tancrede/blob/main/SECURITY.md).
