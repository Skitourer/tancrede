"""The person's past messages, browsed with Up / Down and searched with Ctrl+R, like a
PowerShell history (W4-32). Pure: the chat view keeps one and feeds it."""

from __future__ import annotations

from collections.abc import Iterable

from tancrede.domain.text import normalize

HISTORY_LIMIT = 100


class PromptHistory:
    """Oldest first; the same message sent twice in a row is kept once."""

    def __init__(self, entries: Iterable[str] = (), limit: int = HISTORY_LIMIT) -> None:
        self._limit = limit
        self._entries: list[str] = []
        for entry in entries:
            self._append(entry)
        self._position: int | None = None  # index shown while browsing
        self._draft = ""  # what was typed before browsing started

    @property
    def entries(self) -> tuple[str, ...]:
        return tuple(self._entries)

    @property
    def browsing(self) -> bool:
        return self._position is not None

    def add(self, text: str) -> None:
        """A message sent: browsing ends, the message becomes the newest entry."""
        self._append(text)
        self._position = None

    def older(self, current: str) -> str | None:
        """The previous message; None at the oldest (nothing changes)."""
        if not self._entries:
            return None
        if self._position is None:
            self._draft = current
            self._position = len(self._entries) - 1
        elif self._position == 0:
            return None
        else:
            self._position -= 1
        return self._entries[self._position]

    def newer(self) -> str | None:
        """The next message; past the newest, the draft. None when not browsing."""
        if self._position is None:
            return None
        if self._position == len(self._entries) - 1:
            return self.restore()
        self._position += 1
        return self._entries[self._position]

    def restore(self) -> str:
        """Browsing ends and gives back what was typed before it."""
        self._position = None
        return self._draft

    def search_session(self, draft: str) -> HistorySearch:
        self._position = None
        return HistorySearch(self.entries, draft)

    def _append(self, text: str) -> None:
        text = text.strip()
        if not text or (self._entries and self._entries[-1] == text):
            return
        self._entries.append(text)
        del self._entries[: -self._limit]


class HistorySearch:
    """Ctrl+R: messages containing the query, newest first; case and accents ignored."""

    def __init__(self, entries: tuple[str, ...], draft: str) -> None:
        self._entries = entries
        self.draft = draft
        self._query = ""
        self._index: int | None = None  # index of the match shown

    def find(self, query: str) -> str | None:
        """The newest match of a new query; None when nothing matches."""
        self._query = normalize(query.strip())
        self._index = self._next(range(len(self._entries) - 1, -1, -1))
        return self._current()

    def older(self) -> str | None:
        """The next older match; None when there is none (the current one stays)."""
        if self._index is None:
            return None
        found = self._next(range(self._index - 1, -1, -1))
        if found is None:
            return None
        self._index = found
        return self._current()

    def newer(self) -> str | None:
        if self._index is None:
            return None
        found = self._next(range(self._index + 1, len(self._entries)))
        if found is None:
            return None
        self._index = found
        return self._current()

    def _next(self, indexes: range) -> int | None:
        if not self._query:
            return None
        return next((i for i in indexes if self._query in normalize(self._entries[i])), None)

    def _current(self) -> str | None:
        return None if self._index is None else self._entries[self._index]
