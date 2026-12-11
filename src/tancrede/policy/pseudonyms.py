"""Pseudonyms for email addresses and people's names sent to models (SPEC §5).

Deterministic and local: every email address, and every name read in email headers,
is replaced by a stable token such as `[email-3]` or `[person-7]` before a prompt
leaves `ModelRouter`; tokens in the model's answer are put back before anything is
shown or turned into a card. The table of tokens stays in the profile database and is
never sent.

Accepted limitation: a name that never appeared in an email header (e.g. only in a
signature or a document body) is not detected.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Literal, Protocol

Kind = Literal["email", "person"]

# Pragmatic address pattern: local part, @, dotted domain with a letter TLD.
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Brackets optional: models often drop them ("**person-9**"); a token never shows.
TOKEN_PATTERN = re.compile(r"(?<![\w-])\[?(email|person)-(\d+)\]?(?![\w-])", re.IGNORECASE)
MIN_NAME_CHARS = 4  # shorter display names ("Al", "IT") would hide ordinary words
NAME_SEPARATORS = re.compile(r"[;\n]")


class PseudonymStore(Protocol):
    def token_id(self, kind: Kind, key: str, value: str) -> int:
        """Stable id of `key` (created on first sight); `value` is kept for display."""
        ...

    def value_of(self, kind: Kind, token_id: int) -> str | None: ...

    def has_key(self, kind: Kind, key: str) -> bool: ...

    def names(self) -> list[str]: ...


TOKEN_WORDS = frozenset({"email", "person"})  # a name equal to them would match inside tokens


def _key(value: str) -> str:
    return " ".join(value.split()).casefold()


def header_names(field: str) -> list[str]:
    """Display names of an email header field ("Sam Durand; Alex Martin")."""
    names: list[str] = []
    for part in NAME_SEPARATORS.split(field):
        name = " ".join(part.strip().strip("'\"").split())
        if (
            len(name) >= MIN_NAME_CHARS
            and not EMAIL_PATTERN.fullmatch(name)
            and name.casefold() not in TOKEN_WORDS
        ):
            names.append(name)
    return names


class Pseudonymizer:
    """`mask` before a model call, `unmask` on its answer."""

    def __init__(self, store: PseudonymStore) -> None:
        self._store = store
        self._name_pattern: re.Pattern[str] | None = None
        self._names_loaded = False

    def register_headers(self, fields: Iterable[str]) -> None:
        """Sender and recipient fields of an email: their names are masked from now on."""
        added = False
        for field in fields:
            for name in header_names(field):
                self._store.token_id("person", _key(name), name)
                added = True
        if added:
            self._names_loaded = False

    def mask(self, text: str) -> str:
        masked = EMAIL_PATTERN.sub(lambda m: self._token("email", m.group(0)), text)
        pattern = self._names()
        if pattern is None:
            return masked
        return pattern.sub(lambda m: self._token("person", m.group(0)), masked)

    def known_address(self, address: str) -> bool:
        """Seen before in a text given to a model (an email, the conversation)."""
        return self._store.has_key("email", _key(address))

    def unmask(self, text: str) -> str:
        def restore(match: re.Match[str]) -> str:
            kind: Kind = "email" if match.group(1).lower() == "email" else "person"
            value = self._store.value_of(kind, int(match.group(2)))
            return value if value is not None else match.group(0)  # unknown: left as is

        return TOKEN_PATTERN.sub(restore, text)

    def _token(self, kind: Kind, value: str) -> str:
        return f"[{kind}-{self._store.token_id(kind, _key(value), value)}]"

    def _names(self) -> re.Pattern[str] | None:
        if not self._names_loaded:
            names = sorted(set(self._store.names()), key=len, reverse=True)  # longest first
            escaped = (r"\s+".join(map(re.escape, n.split())) for n in names)
            alternatives = "|".join(escaped)
            self._name_pattern = (
                re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE) if names else None
            )
            self._names_loaded = True
        return self._name_pattern
