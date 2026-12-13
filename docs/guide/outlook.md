# Outlook (Windows)

On Windows, Tancrède can read the emails and the calendar of **classic Outlook** (tested
target: Outlook 2024 LTSC). It asks the Outlook installed on your computer, as a macro would:
nothing is installed on a server and Tancrède contacts no server. The new Outlook is not
supported.

```toml
[outlook]
enabled = true
mail_folders = ["inbox", "sent"]   # or a path such as "Projects/Orion"
```

- Ask the assistant for your emails ("which emails should I handle?") or search them: it
  reads the emails of the last 90 days (`mail_days`, at most `mail_max_items`) from
  Outlook, at most every 5 minutes, through the same classification filter as documents.
  `tancrede index` reads them too.
- The daily brief starts with today's events; the assistant can list the coming ones.
- Meetings count in your load: the brief shows today's meeting time and free slots
  between 09:00 and 17:30 (`[workload]` in `config.toml`). A day with meetings on 75 % of
  it and a task due that day is an overload; the brief gives the reasons.
- Not every event is a meeting. Give it an Outlook category, or start its subject, with
  one of these names (case and accents ignored), listed under `[workload]`:
  - `focus`, default "concentration", "focus", "travail": a block kept to work
    undisturbed. It counts as free time; the morning plan suggests your first priority
    for it.
  - `away`, default "congés", "déplacement": leave or travel, all day or part of it. The
    working day is shorter; a whole day away has no load.
  - `personal`, default "perso": a personal appointment, sport… Same effect as `away`.

  Events shown as **Free** take no time; **Out of office** counts as away. Private items
  are recognised by their category only.
- Read only by default. With `actions = ["read_state", "move", "draft", "appointment"]`
  (any subset), Tancrède may propose to mark an email read or unread, move it (never to
  Deleted Items), save a draft (never sent) or add a personal appointment without
  attendees; each one is a card you confirm.
- Sending, deleting (to Deleted Items only), inviting, answering invitations and deleting
  calendar events need `"send"`, `"delete"`, `"invite"`, `"respond"`, `"delete_event"` in
  `actions`. Deleting an event moves it to Deleted Items; a meeting you organise is
  cancelled first (each attendee gets the cancellation), an invitation you received is
  declined first (the organiser is told); an occurrence of a recurring series is refused,
  since Outlook could only delete it for good. Tick them in
  **Settings → Outlook**, with your mail domains, rather than editing the file; restart to
  apply. The card only prepares: a
  dialog then shows exactly what Outlook would send (recipients, with external and
  never-seen addresses marked, full text, attachments), and its button only works after a
  few seconds. List your own domains in `internal_domains` so other addresses stand out.
- Items marked Private or Confidential are skipped (events show their times only); set
  `skip_private = false` to include them.
- Email addresses, and the names of senders and recipients, are replaced by tokens such as
  `[person-7]` before anything goes to a model, and put back in the answer on your
  computer.
- Without classic Outlook (none, or the new Outlook only), Tancrède says so once at start
  and runs as if the connector were off.
- If Outlook asks whether to allow access, your antivirus status is probably out of date:
  Outlook only allows programmatic access silently when Windows reports an up-to-date
  antivirus.

All keys are in [`config.example.toml`](../config.example.toml).
