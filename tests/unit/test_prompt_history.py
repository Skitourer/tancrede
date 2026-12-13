"""Browsing and searching the person's past messages, like a shell history."""

from __future__ import annotations

from tancrede.domain.prompt_history import PromptHistory


def test_up_and_down_walk_the_history_and_give_back_the_draft() -> None:
    history = PromptHistory(["/matin", "Ajoute une tâche", "Ajoute une tâche", "Quels mails ?"])
    assert history.entries == ("/matin", "Ajoute une tâche", "Quels mails ?")  # no repeats
    assert history.older("en cours") == "Quels mails ?"
    assert history.older("Quels mails ? modifié") == "Ajoute une tâche"  # edits not kept
    assert history.older("") == "/matin"
    assert history.older("") is None  # the oldest: stays there
    assert history.newer() == "Ajoute une tâche"
    assert history.newer() == "Quels mails ?"
    assert history.newer() == "en cours"  # past the newest: the draft comes back
    assert not history.browsing and history.newer() is None


def test_escape_gives_back_the_draft_and_sending_adds_once() -> None:
    history = PromptHistory(["Bonjour"])
    assert history.older("brouillon") == "Bonjour"
    assert history.restore() == "brouillon" and not history.browsing
    history.add("Bonjour")
    history.add("  ")
    assert history.entries == ("Bonjour",)
    history.add("Revue Orion")
    assert history.older("") == "Revue Orion"


def test_empty_history_and_limit() -> None:
    assert PromptHistory().older("brouillon") is None
    history = PromptHistory([f"message {n}" for n in range(150)], limit=100)
    assert len(history.entries) == 100 and history.entries[0] == "message 50"
    history.add("dernier")
    assert len(history.entries) == 100 and history.entries[-1] == "dernier"


def test_search_finds_the_newest_match_then_older_ones() -> None:
    history = PromptHistory(["Revue Orion jeudi", "/matin", "Prépare la revue", "Bonjour"])
    search = history.search_session("brouillon")
    assert search.find("REVUE") == "Prépare la revue"  # case and accents ignored
    assert search.older() == "Revue Orion jeudi"
    assert search.older() is None  # no older match: the current one stays
    assert search.newer() == "Prépare la revue"
    assert search.find("revue o") == "Revue Orion jeudi"  # typing narrows from the newest
    assert search.find("introuvable") is None
    assert search.find("") is None
    assert search.draft == "brouillon"
    assert search.find("prepare") == "Prépare la revue"
