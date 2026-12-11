# Tasks in TAME

If you use [TAME](https://github.com/Skitourer/tame) (`tk`, on PyPI as `tame-tasks`),
Tancrède can keep its tasks and projects in your TAME list instead of its own database, so
both tools share one list. `config init` offers it when `tk` is installed; otherwise set
`[tasks] store = "tame"` in `config.toml`.

```mermaid
flowchart LR
    you([You]) -- chat --> T[Tancrède]
    T -- "reads: tk export" --> K[(TAME list)]
    T -- "proposal card" --> you
    you -- confirms --> T
    T -- "writes: tk add / modify / done" --> K
    you -- "tk in a terminal" --> K
```

- Tancrède reads the list with `tk export` and changes it with `tk` commands, only after
  you confirm a card. It never opens TAME's database directly, so TAME's undo and
  recurrence keep working.
- If you change a task in `tk` while a card is waiting, the card is not applied and a new
  one is proposed.
- On its own, Tancrède never deletes, purges or undoes anything in TAME; reopening a
  completed task is refused (TAME cannot reopen tasks). Project names cannot contain spaces in TAME, so
  « Projet Helios » becomes `Projet-Helios`.
- If `tk` cannot be found, Tancrède stops with a clear message rather than silently using
  its own database.

## `tk` commands in the chat

Type `/tk` followed by any `tk` command, as in a terminal: `/tk next`, `/tk 3 done`,
`/tk add project:Orion due:friday -- Book the bench`. Tancrède runs `tk` with exactly
these words and shows what it prints.

- Every command works, deletions included: you type it knowingly. Only `tk` runs; `;`, `|`
  or `>` are passed to `tk` as words, never to a shell.
- When `tk` asks a question (« Delete task 3? »), the chat shows Yes and No; Yes runs the
  same command again, answering yes.
- What `tk` prints is never sent to the model, nor kept in the conversation.
- A command stops after 60 s, or when you press Cancel. Commands that open an editor
  (`tk config edit`) work on Windows; on Linux, use a terminal.
