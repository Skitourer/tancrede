"""Error hierarchy (SPEC §7).

Errors carry a message code and parameters; the text shown to the user comes from
the translation resources (`[errors]` in `locales/*.toml`), never from code.
"""

from __future__ import annotations

from tancrede.i18n import has_key, t


class TancredeError(Exception):
    """Base class for every error raised by Tancrède.

    Parameters must never contain source, prompt or answer text: messages may end
    up in `real` logs (SPEC §11). A code without translation (for example free text
    from a third-party gateway plugin) is shown as is.
    """

    def __init__(self, code: str, **params: object) -> None:
        super().__init__(code)
        self.code = code
        self.params = params

    def __str__(self) -> str:
        key = f"errors.{self.code}"
        return t(key).format(**self.params) if has_key(key) else self.code


class ConfigError(TancredeError):
    """Invalid or missing configuration."""


class ProfileViolation(TancredeError):
    """A `dev` / `real` isolation rule was broken (SPEC §11)."""


class ExcludedByClassification(TancredeError):
    """Content carries an excluded label (SPEC §5)."""


class StaleVersion(TancredeError):
    """The target of a proposal changed before execution (R3)."""


class SourceUnavailable(TancredeError):
    """A source cannot be read."""


class ModelUnavailable(TancredeError):
    """No gateway could serve the request."""


class ModeViolation(TancredeError):
    """An `enclave` guardrail was broken (SPEC §4)."""


class InvalidInput(TancredeError, ValueError):
    """A user entry was refused (empty title, bad date…)."""


class TaskStoreError(TancredeError):
    """The external task list (TAME) could not be read or changed (SPEC §16)."""
