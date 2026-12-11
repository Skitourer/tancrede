"""Allowed and excluded folders written into config.toml from the app (pure edit)."""

from __future__ import annotations

import tomllib
from pathlib import PureWindowsPath

from tancrede.config.folder_settings import set_folders

CONFIG = """# Tancrède
mode = "enclave"
# Folders Tancrède may read
allowed_folders = [
    "/home/sam/Notes",
    "/home/sam/Old",
]
excluded_paths = []

[gateways.local]
type = "openai"  # a comment that stays
"""


def test_folders_replace_multi_line_arrays_and_keep_the_rest() -> None:
    edited = set_folders(CONFIG, ["/home/sam/Projects"], ["/home/sam/Projects/Archive"])
    data = tomllib.loads(edited)
    assert data["allowed_folders"] == ["/home/sam/Projects"]
    assert data["excluded_paths"] == ["/home/sam/Projects/Archive"]
    assert "# Folders Tancrède may read" in edited
    assert 'type = "openai"  # a comment that stays' in edited
    assert "/home/sam/Old" not in edited


def test_missing_keys_are_added_before_the_first_section() -> None:
    edited = set_folders('mode = "enclave"\n\n[gateways.local]\ntype = "openai"\n', ["/a"], [])
    data = tomllib.loads(edited)
    assert data["allowed_folders"] == ["/a"] and data["excluded_paths"] == []
    assert "allowed_folders" not in data["gateways"]["local"]


def test_windows_paths_round_trip() -> None:
    folder = str(PureWindowsPath(r"C:\Users\sam\Documents\Projets 'Orion'"))
    edited = set_folders(CONFIG, [folder], [])
    assert tomllib.loads(edited)["allowed_folders"] == [folder]
