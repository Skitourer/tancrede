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
- De lui-même, Tancrède ne supprime, ne purge et n'annule jamais rien dans TAME ; rouvrir
  une tâche terminée est refusé (TAME ne sait pas rouvrir une tâche). Les noms de projet ne peuvent
  pas contenir d'espace dans TAME : « Projet Helios » devient `Projet-Helios`.
- Si `tk` est introuvable, Tancrède s'arrête avec un message clair plutôt que d'utiliser
  sa propre base en silence.

## Commandes `tk` dans la discussion

Tapez `/tk` suivi de n'importe quelle commande `tk`, comme dans un terminal : `/tk next`,
`/tk 3 done`, `/tk add project:Orion due:vendredi -- Réserver le banc`. Tancrède lance
`tk` avec exactement ces mots et affiche ce qu'il imprime.

- Toutes les commandes fonctionnent, suppressions comprises : vous les tapez en
  connaissance de cause. Seul `tk` s'exécute ; `;`, `|` ou `>` sont transmis à `tk` comme
  des mots, jamais à un shell.
- Quand `tk` pose une question (« Supprimer la tâche 3 ? »), la discussion affiche Oui et
  Non ; Oui relance la même commande en répondant oui.
- Ce que `tk` affiche n'est jamais envoyé au modèle, ni gardé dans la conversation.
- Une commande s'arrête après 60 s, ou quand vous appuyez sur Annuler. Les commandes qui
  ouvrent un éditeur (`tk config edit`) fonctionnent sous Windows ; sous Linux, utilisez un
  terminal.
