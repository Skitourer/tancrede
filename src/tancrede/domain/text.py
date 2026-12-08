"""Deterministic text helpers shared by search and contradiction detection."""

from __future__ import annotations

import re
import unicodedata

WORD_RE = re.compile(r"\w+")

# Grammatical words carry no topic: they are ignored in queries and subject matching.
# French and English, the two languages of the corpus and of the UI (SPEC §7).
STOPWORDS = frozenset(
    """
    a about after again all also am an and any are as at be been before being but by can
    could did do does doing during each for from had has have having he her here hers him
    his how i if in into is it its just me more most my no nor not now of on once only or
    other our out over own same she should so some such than that the their them then there
    these they this those through to too under until up very was we were what when where
    which while who whom why will with would you your yours au aux avec ce ces cet cette
    dans de des du elle elles en est et etait eu il ils je la le les leur leurs lui ma mais
    me meme mes moi mon ne nos notre nous on ou par pas pour qu quand que quel quelle
    quelles quels qui sa sans se ses son sont sur ta te tes toi ton tu un une vos votre vous
    y ete etre avoir ai as avons avez ont sera seront comment combien pourquoi
    """.split()  # noqa: SIM905 - one block of words reads better than a long list
)


def normalize(text: str) -> str:
    """Lower case without diacritics, matching the index tokenizer (`remove_diacritics 2`)."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def keywords(text: str) -> list[str]:
    """Meaningful words of `text`, normalized, in order, without duplicates."""
    seen: dict[str, None] = {}
    for word in WORD_RE.findall(normalize(text)):
        if len(word) > 1 and word not in STOPWORDS and not word.isdigit():
            seen.setdefault(word, None)
    return list(seen)
