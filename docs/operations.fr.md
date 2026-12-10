# Exploitation

Tancrède est une application de bureau : il n'y a pas de serveur à déployer. Tout ce qu'il
conserve est dans un seul dossier de données, `%LOCALAPPDATA%\Tancrede` sous Windows et
`~/.local/share/Tancrede` sous Linux (`TANCREDE_HOME` le place ailleurs, pour une
installation portable).

| Fichier | Contenu |
|---|---|
| `config.toml` | configuration ; `config.toml.bak` est la copie faite avant une modification |
| `tancrede.db` | notes, projets, tâches, propositions, conversations, index (SQLite) |
| `appearance.json` | thème, police, langue choisis dans l'application |
| `connector_offers.json` | connecteurs que vous ne voulez plus voir proposés |
| `logs/` | codes d'événement seulement, jamais de contenu |

## Installer

Voir [Installer et configurer](guide/install.md).

## Mettre à jour

Fermez l'application, sauvegardez le dossier de données (ci-dessous), puis :

```
uv tool upgrade tancrede
tancrede version
```

La base est migrée au premier démarrage de la nouvelle version.

## Sauvegarder

Fermez l'application, puis copiez tout le dossier de données en lieu sûr (autre disque,
votre outil de sauvegarde). Le copier pendant que l'application tourne peut donner une base
incohérente.

## Restaurer

Fermez l'application, remettez le dossier copié à la place du dossier de données, démarrez
l'application.

## Revenir en arrière

Installez la version précédente, puis restaurez la sauvegarde faite avant la mise à jour
(une base plus récente peut ne pas s'ouvrir avec une version plus ancienne) :

```
uv tool install "tancrede==<version précédente>"
```

## Désinstaller

`tancrede uninstall` propose une sauvegarde zip dans votre dossier personnel, vous demande
de taper un mot, supprime les fichiers créés par Tancrède et le raccourci, puis vous donne
la commande qui retire le programme (`uv tool uninstall tancrede`). `--keep-data` garde le
dossier de données.
