# Installer et configurer

## Installer

Installez [uv](https://docs.astral.sh/uv/), démarrez votre serveur de modèle (par exemple
Ollama), puis dans un terminal ordinaire (pas VS Code) :

```
uv tool install tancrede
tancrede config init      # quelques questions, teste le modèle, puis indexe vos dossiers
tancrede ui               # l'application de bureau
tancrede shortcut         # facultatif : menu Démarrer (Windows) ou menu des applications (Linux)
```

## Ouvrir l'application

- `tancrede ui` depuis un terminal : les messages et les erreurs s'y affichent.
- `tancrede-ui` : la même application sans fenêtre de console ; le raccourci l'utilise.
- `tancrede shortcut --remove` retire le raccourci.

## Commandes

| Commande | Effet |
|---|---|
| `tancrede help [commande]` | aide sur chaque commande |
| `tancrede version` | versions à coller dans un rapport de bug |
| `tancrede credits` | auteur, licences, polices, bibliothèques |
| `tancrede config check` | valide à nouveau la configuration |
| `tancrede config show` | l'affiche, clés d'API masquées |
| `tancrede config path` | les fichiers utilisés |
| `tancrede config edit` | ouvre `config.toml`, validé à la fermeture |
| `tancrede config connectors` | montre TAME et Outlook, active celui installé après coup |
| `tancrede index` | relit les dossiers autorisés (et les courriels) |
| `tancrede uninstall` | supprime vos données et le raccourci ([Exploitation](../operations.md)) |

`help`, `version` et `credits` fonctionnent sans configuration.

## Configuration

Pour choisir les dossiers que Tancrède lit, utilisez Réglages → Dossiers dans
l'application : ajoutez ou retirez des dossiers et des chemins exclus, puis « Enregistrer et
indexer » ; l'indexation tourne en arrière-plan et la discussion reste utilisable.
Réglages → Indexer maintenant les relit après de nombreux changements.

Les actions Outlook et vos domaines de messagerie se règlent dans Réglages → Outlook
(Outlook connecté) ; ils s'appliquent au prochain démarrage. `config init` écrit les clés
facultatives de `[outlook]` et `[workload]` en commentaire avec leur valeur par défaut :
retirez le `#` pour en changer une (`tancrede config edit`). Toutes les options sont dans le
modèle commenté [`config.example.toml`](../config.example.toml). Les certificats HTTPS sont vérifiés avec
le magasin de certificats du système : une autorité de certification d'entreprise reconnue
par votre navigateur l'est aussi.

Les données sont dans votre dossier de données utilisateur : `%LOCALAPPDATA%\Tancrede`
sous Windows, `~/.local/share/Tancrede` sous Linux.

## Langue

L'interface suit la langue du système (français, sinon anglais). Pour la choisir, mettez
`language = "fr"` ou `"en"` dans `config.toml`, ou utilisez Réglages → Langue dans
l'application (appliqué au prochain démarrage).
