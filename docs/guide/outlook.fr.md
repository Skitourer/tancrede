# Outlook (Windows)

Sous Windows, Tancrède peut lire les courriels et l'agenda d'**Outlook classique** (cible
testée : Outlook 2024 LTSC). Il interroge l'Outlook installé sur votre ordinateur, comme le
ferait une macro : rien n'est installé sur un serveur et Tancrède ne contacte aucun
serveur. Le nouvel Outlook n'est pas pris en charge.

```toml
[outlook]
enabled = true
mail_folders = ["inbox", "sent"]   # ou un chemin comme "Projets/Orion"
```

- Demandez vos courriels à l'assistant (« quels mails dois-je traiter ? ») ou faites-y
  une recherche : il lit dans Outlook les courriels des 90 derniers jours (`mail_days`, au
  plus `mail_max_items`), au plus toutes les 5 minutes, à travers le même filtre de
  classification que les documents. `tancrede index` les lit aussi.
- Le point du jour commence par les événements du jour ; l'assistant peut lister les
  suivants.
- Les réunions comptent dans votre charge : le point du jour indique le temps de réunion et
  les créneaux libres du jour entre 9 h et 17 h 30 (`[workload]` dans `config.toml`). Une
  journée occupée à 75 % par des réunions avec une tâche due ce jour-là est une surcharge ;
  le point du jour en donne les raisons.
- Tous les rendez-vous ne sont pas des réunions. Donnez-lui une catégorie Outlook, ou
  commencez son objet, par l'un de ces noms (casse et accents ignorés), listés sous
  `[workload]` :
  - `focus`, par défaut « concentration », « focus », « travail » : un créneau gardé pour
    travailler sans être dérangé. Il compte comme du temps libre ; le plan du matin y
    propose votre première priorité.
  - `away`, par défaut « congés », « déplacement » : congés ou déplacement, toute la
    journée ou une partie. La journée de travail est plus courte ; une journée entière
    d'absence n'a pas de charge.
  - `personal`, par défaut « perso » : rendez-vous personnel, sport… Même effet que `away`.

  Les rendez-vous affichés **Disponible** ne prennent pas de temps ; **Absent du bureau**
  compte comme une absence. Les éléments privés sont reconnus par leur catégorie seulement.
- Lecture seule par défaut. Avec `actions = ["read_state", "move", "draft", "appointment"]`
  (n'importe quel sous-ensemble), Tancrède peut proposer de marquer un courriel lu ou non
  lu, de le déplacer (jamais vers Éléments supprimés), d'enregistrer un brouillon (jamais
  envoyé) ou d'ajouter un rendez-vous personnel sans participants ; chacun est une carte que
  vous confirmez.
- Envoyer, supprimer (vers Éléments supprimés seulement), inviter, répondre aux
  invitations et supprimer des événements du calendrier demandent `"send"`, `"delete"`,
  `"invite"`, `"respond"`, `"delete_event"` dans `actions`. Supprimer un événement le met
  dans Éléments supprimés ; une réunion que vous organisez est d'abord annulée (chaque
  participant reçoit l'annulation), une invitation reçue est d'abord refusée
  (l'organisateur est prévenu) ; une occurrence d'une série est refusée, car Outlook ne
  pourrait que la supprimer définitivement.
  Cochez-les dans **Réglages → Outlook**, avec vos domaines de messagerie, plutôt que
  d'éditer le fichier ; redémarrez pour appliquer. La
  carte ne fait que préparer : une fenêtre montre ensuite exactement ce qu'Outlook
  enverrait (destinataires, avec les adresses externes et jamais vues signalées, texte
  complet, pièces jointes), et son bouton ne fonctionne qu'après quelques secondes. Listez
  vos propres domaines dans `internal_domains` pour que les autres adresses ressortent.
- Les éléments marqués Privé ou Confidentiel sont ignorés (les événements ne montrent que
  leurs horaires) ; mettez `skip_private = false` pour les inclure.
- Les adresses électroniques, ainsi que les noms des expéditeurs et des destinataires,
  sont remplacés par des jetons comme `[person-7]` avant tout envoi à un modèle, et remis
  en place dans la réponse sur votre ordinateur.
- Sans Outlook classique (aucun, ou seulement le nouvel Outlook), Tancrède le dit une fois
  au démarrage et fonctionne comme si le connecteur était désactivé.
- Si Outlook demande d'autoriser l'accès, l'état de votre antivirus n'est probablement pas
  à jour : Outlook n'autorise l'accès par programme en silence que lorsque Windows signale
  un antivirus à jour.

Toutes les clés sont dans [`config.example.toml`](../config.example.toml).
