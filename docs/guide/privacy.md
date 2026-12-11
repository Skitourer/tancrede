# Privacy

How Tancrède protects your data. The same explanation, followed by the settings of your
installation (mode, models called, excluded labels, Outlook), is in the app under
**Help › Privacy**; the mode pill leads there too.

## Everything stays on this machine

The index of your documents, your notes, projects and conversations, and the pseudonym
table are in your profile folder. Logs never contain content. Tancrède sends no telemetry
and no update check: only the models you configured are called.

## Enclave mode (default)

- Models are reached only on this machine or on the servers listed in
  `enclave.allowed_hosts`; any other call is refused.
- The classification filter is mandatory: without an excluded label configured, Tancrède
  refuses to start.

## Open mode

- Any model is allowed, online services included: your data may leave the machine, with no
  confidentiality guarantee.
- It is turned on with `mode = "open"` in `config.toml` and confirmed at the next startup,
  with the name and address of each model. The red pill keeps reminding you; click it to
  see what is sent and where.
- The classification filter still applies when labels are configured.

## What is sent to the model

- your message, the recent conversation and the facts you asked it to remember;
- your tasks, your projects and the summary of your load;
- excerpts of documents, notes, emails and appointments the assistant looks at to answer
  you, after the classification filter.

## Excluded labels

A document carrying an excluded label is neither indexed nor sent; a message carrying one
is refused before any processing. A labelled appointment counts by its times only in your
load; its subject never appears.

## Pseudonyms

Before each call, email addresses and the names read in email headers (sender, recipients) and invitation organisers
are replaced by tokens such as `[email-3]` or `[person-7]`; the real values are put back in
the answer, on your machine. Limit: a name never seen in an email header, in a document body
for instance, is sent as is.

## Outlook (Windows)

Tancrède drives the Outlook on your computer, with no server or online service. Private
and confidential items are skipped (emails) or reduced to their times and categories (appointments), unless
`skip_private = false`. Nothing changes without your confirmation; sending, inviting,
answering an invitation or deleting goes through a strong confirmation that shows exactly
what leaves, and a deletion goes to Deleted Items, never further. See
[Outlook](outlook.md).
