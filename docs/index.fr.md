# Tancrède

Un assistant de bureau local pour vos notes, projets, tâches et votre charge mentale, sous
Windows et Linux. Vous lui parlez dans une seule fenêtre de conversation ; il répond à
partir de vos propres documents avec des sources vérifiées, surveille votre charge de
travail et propose des changements que vous confirmez.

!!! note "État : préversion"
    Utilisable au quotidien pour des essais. Interface en français et en anglais.

![Fenêtre de conversation de Tancrède : une réponse structurée et une carte de proposition avec Confirmer et Refuser](images/chat-light.png)

## Points forts

- **La conversation d'abord** : une seule fenêtre, un point du jour au démarrage (retards,
  aujourd'hui, les 7 prochains jours, alerte de surcharge), la conversation conservée d'une
  session à l'autre.
- **Réponses sourcées** : chaque affirmation renvoie à un extrait réellement retrouvé par
  l'application ; les citations inventées sont retirées ; les contradictions entre sources
  sont signalées.
- **Rien ne se fait sans vous** : tâches, projets, notes et changements de personnalité
  sont des cartes que vous confirmez ou refusez.
- **Votre modèle** : tout point d'accès compatible OpenAI (Ollama, llama.cpp, LM Studio,
  vLLM, API en ligne) ou un plugin ; sans modèle, la recherche, les notes et les commandes
  fonctionnent toujours.
- **Deux modes** : `enclave` (garde-fous de confidentialité appliqués dans le code, seuls
  les points d'accès autorisés, filtrage par classification) et `open` (sans restriction,
  clairement signalé).
- **Fonctionne avec [TAME](https://github.com/Skitourer/tame)** : vos tâches peuvent vivre
  dans votre liste TAME ([Tâches dans TAME](guide/tame.md)).
- **Lit votre Outlook** (Windows, Outlook classique, en lecture seule sauf si vous activez
  des actions) : vos courriels deviennent des sources consultables et les réunions du jour
  ouvrent le point du jour ([Outlook](guide/outlook.md)).

## Pour continuer

- [Installer et configurer](guide/install.md) Tancrède, puis découvrir
  [la conversation](guide/chat.md).
- [Exploitation](operations.md) : mettre à jour, sauvegarder, restaurer, désinstaller.
- [Contribuer](contributing.md) et la [référence technique](SPEC.md) (en anglais).

Tancrède est un logiciel libre sous licence MIT, développé avec l'aide de Claude.
