# Confidentialité

Comment Tancrède protège vos données. La même explication, suivie des réglages de votre
installation (mode, modèles appelés, marquages exclus, Outlook), est dans l'application sous
**Aide › Confidentialité** ; la pastille de mode y mène aussi.

## Tout reste sur cette machine

L'index de vos documents, vos notes, projets et conversations, et la table des pseudonymes
sont dans votre dossier de profil. Les journaux ne contiennent jamais de contenu. Tancrède
n'envoie ni télémétrie ni vérification de mise à jour : seuls les modèles que vous avez
configurés sont appelés.

## Mode enclave (par défaut)

- Les modèles ne sont joints que sur cette machine ou sur les serveurs listés dans
  `enclave.allowed_hosts` ; tout autre appel est refusé.
- Le filtre de classification est obligatoire : sans marquage exclu configuré, Tancrède
  refuse de démarrer.

## Mode ouvert

- Tout modèle est permis, y compris un service en ligne : vos données peuvent quitter la
  machine, sans garantie de confidentialité.
- Il s'active avec `mode = "open"` dans `config.toml` et se confirme au démarrage suivant,
  avec le nom et l'adresse de chaque modèle. La pastille rouge le rappelle en permanence ;
  cliquez dessus pour voir ce qui est envoyé et où.
- Le filtre de classification reste appliqué si des marquages sont configurés.

## Ce qui est envoyé au modèle

- votre message, la conversation récente et les faits que vous lui avez demandé de retenir ;
- vos tâches, vos projets et le résumé de votre charge ;
- les extraits de documents, de notes, de courriels et de rendez-vous que l'assistant
  consulte pour vous répondre, après le filtre de classification.

## Marquages exclus

Un document qui porte un marquage exclu n'est ni indexé ni envoyé ; un message qui en porte
un est refusé avant tout traitement. Un rendez-vous marqué compte seulement par ses horaires
dans votre charge ; son objet n'apparaît jamais.

## Pseudonymes

Avant chaque envoi, les adresses électroniques et les noms lus dans les en-têtes des
courriels (expéditeur, destinataires) et les organisateurs des invitations sont remplacés par des jetons comme `[email-3]` ou
`[person-7]` ; les vraies valeurs sont remises dans la réponse, sur votre machine. Limite :
un nom jamais vu dans un en-tête de courriel, dans le corps d'un document par exemple, part
tel quel.

## Outlook (Windows)

Tancrède pilote l'Outlook de votre poste, sans serveur ni service en ligne. Les éléments
privés et confidentiels sont ignorés (courriels) ou réduits à leurs horaires et catégories (rendez-vous),
sauf si `skip_private = false`. Rien n'est modifié sans votre confirmation ; envoyer,
inviter, répondre à une invitation ou supprimer passe par une confirmation renforcée qui
montre exactement ce qui part, et une suppression va dans Éléments supprimés, jamais
au-delà. Voir [Outlook](outlook.md).
