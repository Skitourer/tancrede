from __future__ import annotations

from tancrede.domain.text import keywords, normalize


def test_normalize_matches_index_tokenizer() -> None:
    assert normalize("Réunion PRÉVUE à Noël") == "reunion prevue a noel"


def test_keywords_drop_grammar_words_numbers_and_duplicates() -> None:
    assert keywords("When is the Orion prototype review? Orion, 2027") == [
        "orion",
        "prototype",
        "review",
    ]
    assert keywords("Quand est la revue du prototype Orion ?") == ["revue", "prototype", "orion"]
    assert keywords("the of 42") == []
