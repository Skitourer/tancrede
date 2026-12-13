# La conversation

- Entrée envoie, Maj+Entrée ajoute une ligne, Échap annule ; trois points indiquent qu'une
  réponse est en cours d'écriture.
- Les flèches Haut et Bas rappellent vos 100 derniers messages, comme dans un terminal
  (sur la première ou la dernière ligne d'un long message, elles déplacent d'abord le
  curseur) ; Échap rend ce que vous étiez en train d'écrire. Ctrl+R (Conversation ›
  Rechercher dans mes messages) retrouve un message par ses mots : Ctrl+R ou Haut pour un
  résultat plus ancien, Bas pour un plus récent, Entrée pour le reprendre, Échap pour
  annuler. Un message refusé pour son label n'est jamais gardé ; les commandes `/tk` le
  sont jusqu'à la fermeture de l'application.
- Avec un modèle, Tancrède travaille en agent : il lit vos documents, tâches, projets et
  votre charge par des outils et propose les changements sous forme de cartes. Sans modèle
  capable de converser, il se rabat sur des phrases simples : « Note : … », « Ajoute une
  tâche … au projet … pour vendredi », « En vrac : … ».
- Les **commandes directes** s'exécutent sans le modèle. Tapez `/` pour les lister : ↑ ↓
  pour choisir, Tab ou Entrée pour compléter.

| Commande | Effet |
|---|---|
| `/aide` (`/help`) | liste les commandes |
| `/effacer` (`/clear`, Ctrl+L) | efface l'écran ; la conversation continue et reste mémorisée |
| `/nouvelle` | commence une nouvelle conversation (la précédente reste enregistrée) |
| `/quitter` (`/quit`, `/exit`) | ferme Tancrède |
| `/oublier` | supprime la conversation en cours, après confirmation |
| `/perso` | montre la personnalité de Tancrède |
| `/perso humour 2`, `/perso tutoiement vous`, `/perso concision bref` | change une dimension |
| `/perso profil coach` | applique un profil (discret, équilibré, coach, complice) |
| `/perso neutre`, `/perso défaut`, `/perso annuler`, `/perso historique` | réinitialiser, annuler, historique |
| `/perso off`, `/perso on` | désactive ou réactive le style (les garde-fous restent toujours) |

## Apparence

Réglages → Apparence : thèmes « Sauge douce », « Sauge nuit », « Lin et terracotta »,
sépia et bleu, police et couleurs. Le menu Affichage ajoute un **style terminal** (Ctrl+T)
et l'**heure de chaque message** ; les notes, les projets et les propositions y sont aussi
(Ctrl+1…4).

## Indicateur de charge

La barre d'état affiche la charge mentale : ● **Charge : normale** (vert),
◆ **Charge : élevée** (orange) ou ▲ **Surcharge** (rouge). Survolez-le pour lire les
raisons (tâches en retard, échéances, réunions) ; cliquez dessus pour voir le plan du
matin. Il suit vos modifications et se met à jour toutes les 15 minutes ; masquez-le depuis
le menu Affichage. Les heures de travail et les seuils se règlent dans la section
`[workload]` de la configuration.

## Pastille de mode

Toujours visible dans la barre d'état. En mode `open`, elle est rouge ; survolez-la ou
cliquez dessus pour voir ce qui est envoyé, à quel modèle et à quelle adresse. Le panneau
ouvert par un clic reste affiché jusqu'à Échap ou un clic ailleurs, et mène à
**Aide › Confidentialité** ([Confidentialité](privacy.md)).
