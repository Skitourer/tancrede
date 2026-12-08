"""T-DEV-04: a fake secret is caught by the pre-commit secret scanner (gitleaks)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

FAKE_KEY = "AKIA" + "QZ7RT2MWX4NPL6VB"  # split so this test file is not flagged itself


def test_t_dev_04_fake_secret_is_detected(tmp_path: Path) -> None:
    gitleaks = shutil.which("gitleaks")
    if gitleaks is None:
        pytest.skip("gitleaks not on PATH (installed in CI)")
    (tmp_path / "config.toml").write_text(f'aws_access_key_id = "{FAKE_KEY}"\n', encoding="utf-8")
    result = subprocess.run(  # noqa: S603 - fixed arguments, binary resolved from PATH
        [gitleaks, "dir", str(tmp_path), "--no-banner", "--redact", "--exit-code", "1"],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1, "the fake key must be flagged"


def test_pre_commit_runs_gitleaks(repo: Path) -> None:
    config = (repo / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert "gitleaks/gitleaks" in config
    assert "id: gitleaks" in config
