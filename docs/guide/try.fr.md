# Essayer sans vos données

Depuis un clone, le profil `dev` ne lit que le corpus synthétique de `fixtures/synthetic/`
et n'utilise qu'un modèle factice :

```
uv sync
uv run tancrede check-gateway
uv run tancrede index
uv run tancrede ask "When is the Orion prototype review?"
uv run tancrede ui
```
