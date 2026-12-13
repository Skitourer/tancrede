"""Indexing flow: allowed folder → extraction → classification → index | exclusion (SPEC §6)."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from tancrede.adapters.outlook import (
    MAIL_KIND,
    MailMessage,
    mail_digest,
    mail_document,
    mail_fingerprint,
    mail_reference,
)
from tancrede.adapters.sources import SourceRepository
from tancrede.domain.errors import SourceUnavailable
from tancrede.persistence.index_repository import Chunk, IndexRepository
from tancrede.persistence.mail_item_repository import MailItemRepository
from tancrede.policy.classification import ClassificationFilter, Reason

log = logging.getLogger(__name__)

CHUNK_TARGET_CHARS = 1200
NOTE_KIND = "note"
# Reading Outlook over COM takes seconds for a full window (`mail_max_items`): when the
# agent asks for emails, they are read again only if the last read is this old.
MAIL_REFRESH_SECONDS = 300


@dataclass
class IndexReport:
    indexed: int = 0
    unchanged: int = 0
    excluded: int = 0
    non_extractable: int = 0
    removed: int = 0
    emails: int = 0  # emails in the index after the refresh (indexed or unchanged)
    mail_unavailable: bool = False  # Outlook could not be read: its emails were kept as is


class MailSource(Protocol):
    def messages(self) -> list[MailMessage]: ...


def chunk_text(text: str, target: int = CHUNK_TARGET_CHARS) -> list[Chunk]:
    """Group paragraphs into chunks of about `target` characters."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[Chunk] = []
    buffer: list[str] = []
    first = 1
    for number, para in enumerate(paragraphs, start=1):
        if buffer and sum(len(b) for b in buffer) + len(para) > target:
            chunks.append(Chunk(f"para:{first}-{number - 1}", "\n\n".join(buffer)))
            buffer, first = [], number
        buffer.append(para)
    if buffer:
        chunks.append(Chunk(f"para:{first}-{len(paragraphs)}", "\n\n".join(buffer)))
    return chunks


class IndexService:
    def __init__(
        self,
        sources: SourceRepository,
        classifier: ClassificationFilter,
        repository: IndexRepository,
        mailbox: MailSource | None = None,
        people: Callable[[Iterable[str]], None] | None = None,
        mail_items: MailItemRepository | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sources = sources
        self._classifier = classifier
        self._repo = repository
        self._mailbox = mailbox
        self._people = people  # header names to pseudonymise before any model call
        self._mail_items = mail_items  # short id → EntryID, for confirmed actions (#37)
        self._clock = clock
        self._mail_lock = threading.Lock()  # agent turns run on pool threads
        self._mail_read_at: float | None = None
        # Unread state of the indexed emails at the last read; kept in memory only, since
        # every start reads Outlook again before the first listing.
        self._unread: set[str] = set()

    def refresh(self, progress: Callable[[int, Path], None] | None = None) -> IndexReport:
        """Read the allowed folders and the emails; `progress` hears of each file first."""
        report = IndexReport()
        seen: set[str] = set()
        for count, path in enumerate(self._sources.list_sources(), start=1):
            if progress is not None:
                progress(count, path)
            key = str(path)
            seen.add(key)
            # Classified on every refresh: label configuration may have changed.
            document = self._sources.read(path)
            decision = self._classifier.classify(document)
            if not decision.allowed:
                self._repo.remove(key)  # a newly labelled file leaves the index
                if decision.reason is Reason.NON_EXTRACTABLE:
                    report.non_extractable += 1
                else:
                    report.excluded += 1
                continue
            fingerprint = self._sources.fingerprint(path)
            existing = self._repo.get(key)
            if (
                existing
                and existing.fingerprint == fingerprint
                and existing.label == decision.label
            ):
                report.unchanged += 1
                continue
            assert document is not None  # allowed implies extractable
            self._repo.upsert(
                key, document.kind, decision.label, fingerprint, chunk_text(document.text)
            )
            report.indexed += 1
        # Notes and emails do not live in folders: R7 applies to files only.
        for stale in self._repo.known_paths(exclude_kinds={NOTE_KIND, MAIL_KIND}) - seen:  # R7
            self._repo.remove(stale)
            report.removed += 1
        with self._mail_lock:
            self._refresh_mail(report)
        log.info(
            "index.refresh",
            extra={"count": report.indexed + report.unchanged, "code": "ok"},
        )
        return report

    def current_emails(self) -> dict[str, bool]:
        """Source names of the indexed emails → unread, read again from Outlook when stale."""
        with self._mail_lock:
            now = self._clock()
            if self._mail_read_at is None or now - self._mail_read_at >= MAIL_REFRESH_SECONDS:
                self._refresh_mail(IndexReport())
            unread = set(self._unread)
        return {ref: ref in unread for ref in self._repo.known_paths(MAIL_KIND)}

    def mail_changed(self) -> None:
        """A confirmed action changed the mailbox: the next listing reads Outlook again."""
        with self._mail_lock:
            self._mail_read_at = None

    def _refresh_mail(self, report: IndexReport) -> None:
        """Emails of the Outlook connector (SPEC §17); connector off = no email kept."""
        messages: list[MailMessage] = []
        if self._mailbox is not None:
            try:
                messages = self._mailbox.messages()
            except SourceUnavailable as exc:
                log.info("index.mail_unavailable", extra={"code": exc.code})
                report.mail_unavailable = True
                return  # a closed Outlook must not empty the index; asked again next time
        if self._people is not None:
            self._people([field for m in messages for field in (m.sender, m.recipients)])
        seen: set[str] = set()
        unread: set[str] = set()
        actionable: dict[str, tuple[str, str]] = {}
        for message in messages:
            key = mail_reference(message)
            seen.add(key)
            document = mail_document(message)
            decision = self._classifier.classify(document)
            if not decision.allowed:
                self._repo.remove(key)
                report.excluded += 1
                continue
            actionable[mail_digest(message.entry_id)] = (message.entry_id, key)
            if message.unread:
                unread.add(key)
            fingerprint = mail_fingerprint(document)
            existing = self._repo.get(key)
            report.emails += 1
            if existing and (existing.fingerprint, existing.label) == (fingerprint, decision.label):
                report.unchanged += 1
                continue
            self._repo.upsert(
                key, MAIL_KIND, decision.label, fingerprint, chunk_text(document.text)
            )
            report.indexed += 1
        if self._mail_items is not None:  # excluded emails can never be acted upon
            self._mail_items.replace_all(actionable)
        for stale in self._repo.known_paths(MAIL_KIND) - seen:  # gone or out of the window
            self._repo.remove(stale)
            report.removed += 1
        self._unread = unread
        self._mail_read_at = self._clock()
