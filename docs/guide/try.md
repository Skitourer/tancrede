# Try without your data

From a clone, the `dev` profile only reads the synthetic corpus in `fixtures/synthetic/` and
only uses a mock model:

```
uv sync
uv run tancrede check-gateway
uv run tancrede index
uv run tancrede ask "When is the Orion prototype review?"
uv run tancrede ui
```
