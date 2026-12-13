"""Lexical search over the index (SPEC §2 item 4), usable without any model."""

from __future__ import annotations

import math
from collections.abc import Callable

from tancrede.domain.text import keywords
from tancrede.persistence.index_repository import ChunkHit, IndexRepository

CANDIDATES = 50


class SearchService:
    """Natural-language query → best matching chunks.

    Any keyword may match (BM25 ranking), but a chunk must contain at least half
    of the query keywords: a single common word is not evidence.
    """

    def __init__(
        self, repository: IndexRepository, before_search: Callable[[], object] | None = None
    ) -> None:
        self._repo = repository
        # Reads stale emails again (IndexService.current_emails), so a search sees an
        # email received since the last read, as `list_emails` does (DECISIONS W4-25).
        self._before_search = before_search

    def search(self, query: str, limit: int = 10) -> list[ChunkHit]:
        terms = keywords(query)
        if not terms:
            return []
        if self._before_search is not None:
            self._before_search()
        needed = math.ceil(len(terms) / 2)
        hits = self._repo.search(" ".join(terms), CANDIDATES, match_any=True)
        relevant = [h for h in hits if len(set(terms) & set(keywords(h.text))) >= needed]
        return relevant[:limit]
