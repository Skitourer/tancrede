"""Build a real-profile `AppContext` under a temporary data directory (fictitious data)."""

from __future__ import annotations

from pathlib import Path

from tancrede.app.bootstrap import AppContext, bootstrap
from tancrede.app.destinations import ConfirmOpen, refuse_open
from tancrede.config.profiles import Profile
from tests.conftest import SYNTHETIC

LABELS = (
    '[[classification.excluded_labels]]\nname = "FICTIVE-SECRET"\n'
    '[[classification.included_labels]]\nname = "FICTIVE-INTERNAL"\n'
)
MOCK = 'default_gateway = "mock"\n[gateways.mock]\ntype = "mock"\n'


# Opening rituals depend on the clock: off unless a test is about them.
NO_RITUALS = "[rituals]\nmorning = false\nevening = false\nweekly = false\n"


def write_config(
    home: Path, mode: str = "enclave", gateways: str = MOCK, rituals: str = NO_RITUALS
) -> None:
    home.mkdir(parents=True, exist_ok=True)
    folder = (SYNTHETIC / "documents").as_posix()
    body = f"mode = \"{mode}\"\nallowed_folders = ['{folder}']\n{gateways}\n{rituals}\n{LABELS}"
    (home / "config.toml").write_text(body, encoding="utf-8")


def open_app(home: Path, confirm: ConfirmOpen = refuse_open) -> AppContext:
    return bootstrap(Profile.REAL, environ={"TANCREDE_HOME": str(home)}, confirm_mode=confirm)
