"""Evidence built by the app from chunks actually retrieved (R4)."""

from __future__ import annotations

from collections.abc import Sequence

from tancrede.domain.evidence import Evidence
from tancrede.persistence.index_repository import ChunkHit

MAX_EVIDENCE = 5


def build_evidence(hits: Sequence[ChunkHit], limit: int = MAX_EVIDENCE) -> list[Evidence]:
    """Best hits first, labelled `E1`, `E2`… for citation."""
    return [
        Evidence(
            id=f"E{number}",
            source_id=hit.source_id,
            source_version=hit.source_version,
            locator=hit.locator,
            path_ref=hit.path_ref,
            excerpt=hit.text,
        )
        for number, hit in enumerate(hits[:limit], start=1)
    ]
