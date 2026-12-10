# Tâches dans TAME

Si vous utilisez [TAME](https://github.com/Skitourer/tame) (`tk`, sur PyPI sous le nom
`tame-tasks`), Tancrède peut garder ses tâches et ses projets dans votre liste TAME plutôt
que dans sa propre base, pour que les deux outils partagent une seule liste. `config init`
le propose quand `tk` est installé ; sinon mettez `[tasks] store = "tame"` dans
`config.toml`.

```mermaid
flowchart LR
    you([Vous]) -- conversation --> T[Tancrède]
    T -- "lit : tk export" --> K[(Liste TAME)]
    T -- "carte de proposition" --> you
    you -- confirme --> T
    T -- "écrit : tk add / modify / done" --> K
    you -- "tk dans un terminal" --> K
```

- Tancrède lit la liste avec `tk export` et la modifie avec des commandes `tk`, seulement
  après que vous avez confirmé une carte. Il n'ouvre jamais directement la base de TAME :
  l'annulation et les récurrences de TAME continuent de fonctionner.
- Si vous modifiez une tâche dans `tk` pendant qu'une carte attend, la carte n'est pas
  appliquée et une nouvelle est proposée.
- Tancrède ne supprime, ne purge et n'annule jamais rien dans TAME ; rouvrir une tâche
  terminée est refusé (TAME ne sait pas rouvrir une tâche). Les noms de projet ne peuvent
  pas contenir d'espace dans TAME : « Projet Helios » devient `Projet-Helios`.
- Si `tk` est introuvable, Tancrède s'arrête avec un message clair plutôt que d'utiliser
  sa propre base en silence.
