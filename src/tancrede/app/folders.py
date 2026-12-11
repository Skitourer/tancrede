"""Allowed and excluded folders changed from the app (Settings › Folders)."""

from __future__ import annotations

import logging
import shutil
import tomllib
from collections.abc import Sequence
from pathlib import Path

from tancrede.adapters.sources import LocalFolderRepository
from tancrede.config.folder_settings import set_folders
from tancrede.config.settings import Settings, parse_settings
from tancrede.domain.errors import ConfigError
from tancrede.policy.allowed_folders import AllowedFolders
from tancrede.policy.mode_guard import check_settings

log = logging.getLogger(__name__)


def save_folders(config_file: Path, allowed: Sequence[Path], excluded: Sequence[Path]) -> Settings:
    """Write the folders into `config_file`, keeping a `.bak` copy; invalid → nothing written."""
    text = config_file.read_text(encoding="utf-8")
    try:
        edited = set_folders(text, [str(p) for p in allowed], [str(p) for p in excluded])
        settings = parse_settings(tomllib.loads(edited))
        check_settings(settings)
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        raise ConfigError("folders_invalid") from exc
    shutil.copy2(config_file, config_file.with_name(f"{config_file.name}.bak"))
    config_file.write_text(edited, encoding="utf-8")
    log.info("folders.saved", extra={"count": len(allowed)})
    return settings


def apply_folders(
    config_file: Path,
    sources: LocalFolderRepository,
    allowed: Sequence[Path],
    excluded: Sequence[Path],
) -> None:
    """Save the folders, then read from them at once; the caller refreshes the index."""
    settings = save_folders(config_file, allowed, excluded)
    sources.change_folders(AllowedFolders(settings.allowed_folders, settings.excluded_paths))
