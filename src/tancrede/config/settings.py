"""Settings schema, loaded from `config.toml` (SPEC §4, §5, §10)."""

from __future__ import annotations

import tomllib
from datetime import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, model_validator

from tancrede.domain.calendar import TimeRules
from tancrede.domain.errors import ConfigError
from tancrede.domain.task_kind import TaskKind

BUILTIN_GATEWAY_TYPES = frozenset({"mock", "openai"})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GatewayConfig(_Strict):
    """One model gateway. `type` is `mock`, `openai` or the name of a plugin."""

    type: str
    base_url: str | None = None
    model: str | None = None
    api_key: SecretStr | None = None
    timeout_s: float = Field(default=60.0, gt=0)
    # Extra certificate authority (PEM file), trusted on top of the system store.
    ca_bundle: Path | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class LabelRule(_Strict):
    name: str
    patterns: list[str] = Field(default_factory=list)


class ClassificationConfig(_Strict):
    excluded_labels: list[LabelRule] = Field(default_factory=list[LabelRule])
    included_labels: list[LabelRule] = Field(default_factory=list[LabelRule])


class EnclaveConfig(_Strict):
    allowed_hosts: list[str] = Field(default_factory=list)
    allowed_plugins: list[str] = Field(default_factory=list)


class TasksConfig(_Strict):
    """Where tasks live (SPEC §16): Tancrède's database or the TAME list (`tk`)."""

    store: Literal["tancrede", "tame"] = "tancrede"
    tame_command: str = "tk"
    tame_home: Path | None = None  # sets TAME_HOME; default: TAME's own data folder


class RitualsConfig(_Strict):
    """Rituals shown when the window opens (SPEC §14); always available as commands."""

    morning: bool = True
    evening: bool = True
    weekly: bool = True
    energy: bool = False  # optional check-in in the morning plan (T-ENERGY-01)


class WorkloadConfig(_Strict):
    """Working day for the meeting load (SPEC §14); shares of the day, MVP values."""

    day_start: time = time(9, 0)
    day_end: time = time(17, 30)
    busy: float = Field(default=0.50, gt=0, le=1)  # meetings on this share = high load
    saturated: float = Field(default=0.75, gt=0, le=1)  # this share = saturated day
    # Outlook category, or start of the subject, marking what an event's time is for.
    focus: list[str] = Field(default_factory=lambda: list(TimeRules().focus))
    away: list[str] = Field(default_factory=lambda: list(TimeRules().away))
    personal: list[str] = Field(default_factory=lambda: list(TimeRules().personal))

    @model_validator(mode="after")
    def _check_day(self) -> WorkloadConfig:
        if self.day_end <= self.day_start:
            raise ValueError("workload.day_end must be after workload.day_start")
        if self.saturated < self.busy:
            raise ValueError("workload.saturated must be at least workload.busy")
        for key in ("focus", "away", "personal"):
            if any(not name.strip() for name in getattr(self, key)):
                raise ValueError(f"workload.{key} cannot contain an empty name")
        return self

    @property
    def rules(self) -> TimeRules:
        return TimeRules(tuple(self.focus), tuple(self.away), tuple(self.personal))


type OutlookAction = Literal[
    "read_state",
    "move",
    "draft",
    "appointment",
    "send",
    "delete",
    "invite",
    "respond",
    "delete_event",
]


class OutlookConfig(_Strict):
    """Access to the local classic Outlook on Windows (SPEC §17); off by default."""

    enabled: bool = False
    # "inbox", "sent", or a folder path under the mailbox root such as "Projects/Orion".
    mail_folders: list[str] = Field(default_factory=lambda: ["inbox"])
    mail_days: int = Field(default=90, ge=1, le=3650)
    mail_max_items: int = Field(default=2000, ge=1, le=50_000)
    calendar_days: int = Field(default=7, ge=1, le=90)
    # Items marked Private or Confidential in Outlook: emails skipped, events kept as times only.
    skip_private: bool = True
    # Actions Tancrède may propose; none by default. Reversible ones are confirmed on their
    # card (#37); send, delete, invite, respond and delete_event need the strong
    # confirmation (#38).
    actions: list[OutlookAction] = Field(default_factory=list[OutlookAction])
    # Your own email domains: other addresses are shown as external before sending.
    internal_domains: list[str] = Field(default_factory=list[str])


class Settings(_Strict):
    mode: Literal["enclave", "open"] = "enclave"
    allowed_folders: list[Path] = Field(default_factory=list[Path])
    excluded_paths: list[Path] = Field(default_factory=list[Path])
    default_gateway: str | None = None
    routing: dict[TaskKind, str] = Field(default_factory=dict[TaskKind, str])
    gateways: dict[str, GatewayConfig] = Field(default_factory=dict)
    enclave: EnclaveConfig = Field(default_factory=EnclaveConfig)
    classification: ClassificationConfig = Field(default_factory=ClassificationConfig)
    eval_journal: bool = False
    tasks: TasksConfig = Field(default_factory=TasksConfig)
    outlook: OutlookConfig = Field(default_factory=OutlookConfig)
    rituals: RitualsConfig = Field(default_factory=RitualsConfig)
    workload: WorkloadConfig = Field(default_factory=WorkloadConfig)
    language: Literal["auto", "fr", "en"] = "auto"  # "auto": the system language

    @model_validator(mode="after")
    def _check_references(self) -> Settings:
        if self.default_gateway is not None and self.default_gateway not in self.gateways:
            raise ValueError(f"default_gateway '{self.default_gateway}' is not declared")
        for kind, name in self.routing.items():
            if name not in self.gateways:
                raise ValueError(f"routing for '{kind}' targets undeclared gateway '{name}'")
        return self

    @property
    def plugin_gateway_types(self) -> set[str]:
        return {g.type for g in self.gateways.values() if g.type not in BUILTIN_GATEWAY_TYPES}


def parse_settings(data: dict[str, Any]) -> Settings:
    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        # Field locations and messages only; values are not echoed.
        details = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        raise ConfigError("config_invalid", details=details) from None


def load_settings(path: Path) -> Settings:
    if not path.is_file():
        raise ConfigError("config_missing", path=path)
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError("config_bad_toml", path=path, details=exc) from None
    return parse_settings(data)
