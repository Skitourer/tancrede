"""Issue #47: which connectors to offer, and the one-section edit of config.toml."""

from __future__ import annotations

import tomllib

from tancrede.config.connector_offers import (
    Connector,
    Offer,
    activation,
    pending_offers,
    set_section_values,
)
from tancrede.config.profiles import Profile
from tancrede.config.settings import Settings

FOUND: dict[Connector, str | None] = {Connector.TAME: "/opt/tame/tk", Connector.OUTLOOK: ""}
CONFIG = """# My configuration
mode = "enclave"

[tasks]
# where tasks live
store = "tancrede"

[outlook]
enabled = false  # off for now
mail_days = 30
"""


def test_t_conn_01_installed_and_unconfigured_connectors_are_offered() -> None:
    offers = pending_offers(Settings(), Profile.REAL, FOUND, frozenset())
    assert offers == (Offer(Connector.TAME, "/opt/tame/tk"), Offer(Connector.OUTLOOK, ""))
    missing: dict[Connector, str | None] = {Connector.TAME: None, Connector.OUTLOOK: None}
    assert pending_offers(Settings(), Profile.REAL, missing, frozenset()) == ()


def test_t_conn_03_declined_or_configured_connectors_are_not_offered() -> None:
    settings = Settings.model_validate({"tasks": {"store": "tame"}})
    offers = pending_offers(settings, Profile.REAL, FOUND, frozenset({Connector.OUTLOOK}))
    assert offers == ()


def test_t_conn_04_dev_profile_never_offers() -> None:
    assert pending_offers(Settings(), Profile.DEV, FOUND, frozenset()) == ()


def test_t_conn_02_only_the_section_changes() -> None:
    section, values = activation(Offer(Connector.OUTLOOK))
    edited = set_section_values(CONFIG, section, values)
    assert edited == CONFIG.replace("enabled = false  # off for now", "enabled = true")

    section, values = activation(Offer(Connector.TAME, 'C:\\Tools\\tk "1".exe'))
    edited = set_section_values(CONFIG, section, values)
    tasks = tomllib.loads(edited)["tasks"]
    assert tasks == {"store": "tame", "tame_command": 'C:\\Tools\\tk "1".exe'}
    assert "# where tasks live" in edited and "mail_days = 30" in edited
    assert edited.index("tame_command") < edited.index("[outlook]")  # added in its section


def test_missing_section_is_appended() -> None:
    edited = set_section_values('mode = "enclave"\n\n', "outlook", {"enabled": "true"})
    assert edited == 'mode = "enclave"\n\n[outlook]\nenabled = true\n'
    assert tomllib.loads(edited)["outlook"] == {"enabled": True}


def test_tame_without_location_keeps_the_command() -> None:
    assert activation(Offer(Connector.TAME)) == ("tasks", {"store": '"tame"'})


def test_a_commented_key_is_set_where_it_stands() -> None:
    text = "[outlook]\nenabled = true\n# Actions.\n# actions = []\n# internal_domains = []\n"
    edited = set_section_values(text, "outlook", {"actions": '["send"]'})
    assert (
        edited
        == '[outlook]\nenabled = true\n# Actions.\nactions = ["send"]\n# internal_domains = []\n'
    )


def test_a_value_on_several_lines_is_replaced_whole() -> None:
    text = '[outlook]\nactions = [\n    "move",\n    "draft",\n]\nskip_private = true\n'
    edited = set_section_values(text, "outlook", {"actions": '["send"]'})
    assert edited == '[outlook]\nactions = ["send"]\nskip_private = true\n'


def test_a_new_section_gets_its_comments() -> None:
    edited = set_section_values('mode = "enclave"\n', "outlook", {"enabled": "true"}, ["# x"])
    assert edited.endswith("[outlook]\nenabled = true\n# x\n")


def test_keys_stay_in_the_section_before_an_array_of_tables() -> None:
    # Bug found by the maintainer: Settings › Outlook wrote `actions` under the
    # `[[classification.excluded_labels]]` that followed `[outlook]`.
    text = '[outlook]\nenabled = true\n\n[[classification.excluded_labels]]\nname = "X"\n'
    edited = set_section_values(text, "outlook", {"actions": '["send"]'})
    assert edited == (
        '[outlook]\nenabled = true\nactions = ["send"]\n\n'
        '[[classification.excluded_labels]]\nname = "X"\n'
    )
