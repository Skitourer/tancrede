"""Issue #47: activating, declining and listing late-installed connectors."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.app.cli import build_parser
from tancrede.app.config_commands import run_config
from tancrede.app.connectors import ConnectorOffers, activate_in_config, read_declined
from tancrede.app.destinations import refuse_open
from tancrede.config.connector_offers import Connector, Offer
from tancrede.config.profiles import Profile
from tancrede.config.settings import Settings, parse_settings
from tancrede.domain.errors import ConfigError
from tancrede.ui.chat_view import ChatView
from tests.helpers_agent import ScriptedGateway, build_agent
from tests.helpers_app import open_app, write_config
from tests.integration.test_config_command import ScriptedConsole

CONFIG = """# Fictitious configuration
mode = "enclave"
default_gateway = "local"

[gateways.local]
type = "openai"
base_url = "http://localhost:11434/v1"
model = "tiny"

[[classification.excluded_labels]]
name = "FICTITIOUS-SECRET"
patterns = ["FICTITIOUS-SECRET"]

[tasks]
store = "tancrede"  # for now
"""
TAME: dict[Connector, str | None] = {Connector.TAME: "/opt/tame/tk", Connector.OUTLOOK: None}


def _config(folder: Path, text: str = CONFIG) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _settings(path: Path) -> Settings:
    return parse_settings(tomllib.loads(path.read_text(encoding="utf-8")))


def test_t_conn_02_activation_keeps_a_backup(tmp_path: Path) -> None:
    path = _config(tmp_path)
    backup = activate_in_config(path, Offer(Connector.TAME, "/opt/tame/tk"))
    assert backup.read_text(encoding="utf-8") == CONFIG
    settings = _settings(path)
    assert (settings.tasks.store, settings.tasks.tame_command) == ("tame", "/opt/tame/tk")
    assert path.read_text(encoding="utf-8").startswith("# Fictitious configuration")


def test_t_conn_02_invalid_result_writes_nothing(tmp_path: Path) -> None:
    text = 'mode = "enclave"\ntasks = { store = "tancrede" }\n'  # [tasks] would be a duplicate
    path = _config(tmp_path, text)
    with pytest.raises(ConfigError):
        activate_in_config(path, Offer(Connector.TAME, "/opt/tame/tk"))
    assert path.read_text(encoding="utf-8") == text
    assert not (tmp_path / "config.toml.bak").exists()


def test_t_conn_03_declined_survives_restarts_and_later_asks_again(tmp_path: Path) -> None:
    path = _config(tmp_path)
    settings = _settings(path)
    first = ConnectorOffers.at_startup(settings, Profile.REAL, path, tmp_path, TAME)
    assert first.pending == (Offer(Connector.TAME, "/opt/tame/tk"),)
    again = ConnectorOffers.at_startup(settings, Profile.REAL, path, tmp_path, TAME)
    assert again.pending == first.pending  # "Later": nothing stored, asked at the next start
    again.decline(again.pending[0])
    assert read_declined(tmp_path / "connector_offers.json") == {Connector.TAME}
    assert ConnectorOffers.at_startup(settings, Profile.REAL, path, tmp_path, TAME).pending == ()


def test_damaged_declined_file_declines_nothing(tmp_path: Path) -> None:
    for text in ("{oops", "[1]", '{"declined": "tame"}', '{"declined": ["tame", 3, "x"]}'):
        (tmp_path / "d.json").write_text(text, encoding="utf-8")
        expected: set[Connector] = {Connector.TAME} if "3" in text else set()
        assert read_declined(tmp_path / "d.json") == expected


def test_t_conn_04_dev_profile_looks_for_nothing(tmp_path: Path) -> None:
    offers = ConnectorOffers.at_startup(Settings(), Profile.DEV, tmp_path / "c.toml", tmp_path)
    assert offers.pending == ()


def _run_connectors(env: dict[str, str], answers: list[str], profile: str = "real") -> str:
    console = ScriptedConsole(answers)
    args = build_parser().parse_args(["--profile", profile, "config", "connectors"])
    code = run_config(
        args,
        Profile(profile),
        env,
        console,
        refuse_open,
        tame_finder=lambda: "/opt/tame/tk",
        outlook_finder=lambda: False,
    )
    return f"{code}\n{console.output}"


def test_t_conn_05_config_connectors_shows_and_activates(clean_env: dict[str, str]) -> None:
    path = _config(Path(clean_env["TANCREDE_HOME"]))
    output = _run_connectors(clean_env, ["oui"])
    assert output.startswith("0\n")
    assert "TAME (liste de tâches tk) : installé, pas encore activé." in output
    assert "Outlook classique (courriels et agenda, lecture seule) : non installé" in output
    assert _settings(path).tasks.store == "tame"
    assert "TAME (liste de tâches tk) : activé." in _run_connectors(clean_env, [])


def test_config_connectors_is_for_the_real_profile(clean_env: dict[str, str]) -> None:
    assert _run_connectors(clean_env, [], profile="dev").startswith("2\n")


@pytest.fixture
def ctx(tmp_path: Path) -> AppContext:
    home = tmp_path / "home"
    write_config(home)
    return open_app(home)


def test_t_conn_01_card_in_the_chat_activates_on_click(
    ctx: AppContext, tmp_path: Path, qtbot: QtBot
) -> None:
    path = _config(tmp_path / "real")
    offers = ConnectorOffers(path, tmp_path / "real", (Offer(Connector.TAME, "/opt/tame/tk"),))
    view = ChatView(build_agent(ctx, ScriptedGateway([])), ctx.projects, connectors=offers)
    qtbot.addWidget(view)
    [card] = view.connector_cards
    assert "/opt/tame/tk" in card.label.text()
    assert path.read_text(encoding="utf-8") == CONFIG  # nothing before a click
    card.activate_button.click()
    assert _settings(path).tasks.store == "tame"
    assert "Redémarrez" in card.status.text() and not card.later_button.isEnabled()
    ctx.close()


def test_card_later_and_decline(ctx: AppContext, tmp_path: Path, qtbot: QtBot) -> None:
    offer = Offer(Connector.OUTLOOK)
    offers = ConnectorOffers(_config(tmp_path), tmp_path, (offer, offer))
    view = ChatView(build_agent(ctx, ScriptedGateway([])), ctx.projects, connectors=offers)
    qtbot.addWidget(view)
    later, decline = view.connector_cards
    later.later_button.click()
    assert read_declined(tmp_path / "connector_offers.json") == frozenset()
    decline.decline_button.click()
    assert read_declined(tmp_path / "connector_offers.json") == {Connector.OUTLOOK}
    ctx.close()


def test_answered_card_shows_its_status_below_the_question(
    ctx: AppContext, tmp_path: Path, qtbot: QtBot
) -> None:
    # Bug: the long status shared the button row and was drawn over the question.
    path = _config(tmp_path / "real")
    offers = ConnectorOffers(path, tmp_path / "real", (Offer(Connector.OUTLOOK),))
    view = ChatView(build_agent(ctx, ScriptedGateway([])), ctx.projects, connectors=offers)
    qtbot.addWidget(view)
    view.resize(500, 600)
    view.show()
    [card] = view.connector_cards
    card.activate_button.click()
    qtbot.waitUntil(lambda: card.status.geometry().top() >= card.label.geometry().bottom())
    assert not card.activate_button.isVisible()
    assert card.height() >= card.label.height() + card.status.height()
    assert "config.toml.bak" in card.status.text()
    assert str(tmp_path) not in card.status.text()  # the file name, not a long path
    ctx.close()
