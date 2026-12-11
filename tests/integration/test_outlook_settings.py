"""Settings › Outlook: actions and mail domains written into config.toml from the app."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from tancrede.app.connectors import activate_in_config
from tancrede.app.outlook_settings import parse_domains, save_outlook
from tancrede.config.connector_offers import Connector, Offer
from tancrede.domain.errors import ConfigError, InvalidInput

CONFIG = """# Fictitious configuration
mode = "enclave"

[outlook]
enabled = true
# Actions Tancrède may propose.
# actions = []
# internal_domains = []

[[classification.excluded_labels]]
name = "FICTIVE-SECRET"
patterns = ["FICTIVE-SECRET"]
"""


def test_actions_and_domains_are_saved_in_place_with_a_backup(tmp_path: Path) -> None:
    # Asked by the maintainer: allow the Outlook actions without editing config.toml.
    config = tmp_path / "config.toml"
    config.write_text(CONFIG, encoding="utf-8")
    settings = save_outlook(config, ["send", "move", "read_state"], ["orion.example"])
    assert settings.outlook.actions == ["read_state", "move", "send"]  # dialog order
    assert settings.outlook.internal_domains == ["orion.example"]
    text = config.read_text(encoding="utf-8")
    assert '# Actions Tancrède may propose.\nactions = ["read_state", "move", "send"]\n' in text
    assert (tmp_path / "config.toml.bak").read_text(encoding="utf-8") == CONFIG
    again = save_outlook(config, [], [])
    assert again.outlook.actions == [] and again.outlook.internal_domains == []
    assert tomllib.loads(config.read_text(encoding="utf-8"))["outlook"]["enabled"] is True


def test_an_invalid_result_writes_nothing(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    broken = CONFIG.replace("enabled = true", 'enabled = "maybe"')
    config.write_text(broken, encoding="utf-8")
    with pytest.raises(ConfigError):
        save_outlook(config, ["send"], [])
    assert config.read_text(encoding="utf-8") == broken
    assert not (tmp_path / "config.toml.bak").exists()


def test_domains_are_cleaned_and_checked() -> None:
    assert parse_domains("@Orion.example, helios.example;orion.example ") == [
        "orion.example",
        "helios.example",
    ]
    assert parse_domains("  ") == []
    with pytest.raises(InvalidInput):
        parse_domains("orion example")
    with pytest.raises(InvalidInput):
        parse_domains("alex@orion.example")


def test_activating_outlook_writes_its_options_commented(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text(
        CONFIG.replace("[outlook]\nenabled = true\n", "").replace(
            "# Actions Tancrède may propose.\n# actions = []\n# internal_domains = []\n", ""
        ),
        encoding="utf-8",
    )
    activate_in_config(config, Offer(Connector.OUTLOOK, ""))
    text = config.read_text(encoding="utf-8")
    assert "enabled = true\n" in text and "# actions = []" in text
    assert tomllib.loads(text)["outlook"] == {"enabled": True}


def test_a_config_whose_outlook_section_is_followed_by_labels(tmp_path: Path) -> None:
    # Bug found by the maintainer: no commented keys, then `[[classification…]]`.
    config = tmp_path / "config.toml"
    text = CONFIG.replace(
        "# Actions Tancrède may propose.\n# actions = []\n# internal_domains = []\n", ""
    )
    config.write_text(text, encoding="utf-8")
    settings = save_outlook(config, ["send"], ["orion.example"])
    assert settings.outlook.actions == ["send"]
    assert settings.outlook.internal_domains == ["orion.example"]
    assert [r.name for r in settings.classification.excluded_labels] == ["FICTIVE-SECRET"]
