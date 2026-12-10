"""Evidence, contradictions and answers (SPEC §6 data, R4, R5)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath


@dataclass(frozen=True)
class Evidence:
    """An excerpt the app actually retrieved; `id` is the citation marker (`E1`, `E2`…)."""

    id: str
    source_id: int
    source_version: int
    locator: str
    path_ref: str
    excerpt: str

    @property
    def source_name(self) -> str:
        """The source as named to a model: a file's name without its folders, which name
        the person's account and directories; notes and emails keep their reference."""
        return model_source_name(self.path_ref)


def model_source_name(path_ref: str) -> str:
    """File name of an absolute Windows or POSIX path; any other reference unchanged."""
    for path in (PureWindowsPath(path_ref), PurePosixPath(path_ref)):
        if path.is_absolute():
            return path.name
    return path_ref


@dataclass(frozen=True)
class DateClaim:
    value: date
    evidence_id: str
    sentence: str


@dataclass(frozen=True)
class Contradiction:
    """Sources disagreeing on a date for the same subject; shown, never resolved (R5)."""

    subject: tuple[str, ...]
    claims: tuple[DateClaim, ...]


class AnswerStatus(StrEnum):
    ANSWERED = "answered"  # model answer with at least one verified citation
    UNSUPPORTED = "unsupported"  # model answer without verified citation: flagged partial
    NO_EVIDENCE = "no_evidence"  # nothing retrieved: abstain, no model call
    DEGRADED = "degraded"  # no model available: evidence only (T-OFF-01)
    GENERAL = "general"  # nothing retrieved: general answer flagged "without source" (R4)


@dataclass(frozen=True)
class Answer:
    status: AnswerStatus
    text: str
    evidence: tuple[Evidence, ...] = ()
    citations: tuple[Evidence, ...] = ()
    contradictions: tuple[Contradiction, ...] = ()
    removed_citations: tuple[str, ...] = field(default=())
