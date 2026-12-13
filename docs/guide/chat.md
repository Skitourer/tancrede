# The chat

- Enter sends, Shift+Enter adds a line, Escape cancels; three dots show that a reply is
  being written.
- Up and Down bring back your last 100 messages, as in a terminal (on the first or last
  line of a long message they move the cursor first); Escape gives back what you were
  typing. Ctrl+R (Conversation › Search my messages) finds a message by its words: Ctrl+R
  or Up for an older match, Down for a newer one, Enter to take it, Escape to cancel. A
  message refused for its label is never kept; `/tk` commands are kept until you close
  the app.
- With a model, Tancrède works as an agent: it reads your documents, tasks, projects and
  workload through tools and proposes changes as cards. Without a model able to converse,
  it falls back to simple phrases: « Note : … », « Ajoute une tâche … au projet … pour
  vendredi », « En vrac : … ».
- **Direct commands** run without the model. Type `/` to list them: ↑ ↓ to choose, Tab or
  Enter to complete.

| Command | Effect |
|---|---|
| `/aide` (`/help`) | list the commands |
| `/effacer` (`/clear`, Ctrl+L) | clear the screen; the conversation goes on and is remembered |
| `/nouvelle` | start a new conversation (the previous one stays stored) |
| `/quitter` (`/quit`, `/exit`) | close Tancrède |
| `/oublier` | delete the current conversation, after confirmation |
| `/perso` | show Tancrède's personality |
| `/perso humour 2`, `/perso tutoiement vous`, `/perso concision bref` | change one dimension |
| `/perso profil coach` | apply a preset (discret, équilibré, coach, complice) |
| `/perso neutre`, `/perso défaut`, `/perso annuler`, `/perso historique` | reset, undo, history |
| `/perso off`, `/perso on` | turn the style off or on (guardrails always stay) |

## Appearance

Settings → Appearance: themes « Sauge douce », « Sauge nuit », « Lin et terracotta »,
sepia and blue, font and colours. The View menu adds a **terminal style** (Ctrl+T) and the
**time of each message**; notes, projects and proposals are there too (Ctrl+1…4).

## Load indicator

The status bar shows the cognitive load: ● **Load: normal** (green), ◆ **Load: high**
(orange) or ▲ **Overload** (red). Hover it to read the reasons (overdue tasks, deadlines,
meetings); click it to see the morning plan. It follows your changes and refreshes every
15 minutes; hide it from the View menu. Working hours and thresholds are set in the
`[workload]` section of the configuration.

## Mode pill

Always visible in the status bar. In `open` mode it is red; hover or click it to see what
is sent and to which model and address. The panel opened by a click stays until Escape or
a click elsewhere, and leads to **Help › Privacy** ([Privacy](privacy.md)).
