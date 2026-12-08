"""Lexical search over the index (SPEC §2 item 4), usable without any model."""

from __future__ import annotations

import math

from tancrede.domain.text import keywords
from tancrede.persistence.index_repository import ChunkHit, IndexRepository

CANDIDATES = 50


class SearchService:
    """Natural-language query → best matching chunks.

    Any keyword may match (BM25 ranking), but a chunk must contain at least half
    of the query keywords: a single common word is not evidence.
    """

    def __init__(self, repository: IndexRepository) -> None:
        self._repo = repository

    def search(self, query: str, limit: int = 10) -> list[ChunkHit]:
        terms = keywords(query)
        if not terms:
            return []
        needed = math.ceil(len(terms) / 2)
        hits = self._repo.search(" ".join(terms), CANDIDATES, match_any=True)
        relevant = [h for h in hits if len(set(terms) & set(keywords(h.text))) >= needed]
        return relevant[:limit]
