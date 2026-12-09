"""T-PERSO-04 through the UI: dialog, preview, presets and a new version on save."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from tancrede.app.bootstrap import AppContext
from tancrede.domain.personality import DEFAULT, NEUTRAL, PRESETS, Dimension
from tancrede.persistence.personality_repository import PersonalityRepository
from tancrede.ui.personality_dialog import PersonalityDialog
from tancrede.ui.shell import DesktopShell
from tests.helpers_app import open_app, write_config


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[AppContext]:
    home = tmp_path / "home"
    write_config(home)
    context = open_app(home)
    yield context
    context.close()


def test_t_perso_04_every_dimension_is_editable_with_a_live_preview(qtbot: QtBot) -> None:
    dialog = PersonalityDialog(DEFAULT)
    qtbot.addWidget(dialog)
    assert set(dialog.levels) | {Dimension.HUMOUR} == set(Dimension)
    before = dialog.preview.toPlainText()
    box = dialog.levels[Dimension.CONCISION]
    box.setCurrentIndex(box.findData("detailed"))
    assert dialog.value.concision == "detailed"
    assert dialog.preview.toPlainText() != before


def test_presets_and_neutral_fill_the_form(qtbot: QtBot) -> None:
    dialog = PersonalityDialog(DEFAULT)
    qtbot.addWidget(dialog)
    assert dialog.preset.currentData() == "balanced"
    dialog.preset.setCurrentIndex(dialog.preset.findData("companion"))
    assert dialog.value == PRESETS["companion"]
    dialog.humour.setValue(0)
    assert dialog.preset.currentData() == ""  # edited: no longer the preset
    assert not dialog.levels[Dimension.HUMOUR_STYLE].isEnabled()
    dialog.load(NEUTRAL)
    assert dialog.value == NEUTRAL


def test_switching_off_greys_the_dimensions(qtbot: QtBot) -> None:
    dialog = PersonalityDialog(DEFAULT)
    qtbot.addWidget(dialog)
    dialog.enabled.setChecked(False)
    assert not dialog.value.enabled
    assert not dialog.levels[Dimension.WARMTH].isEnabled()


def test_t_perso_04_saving_creates_a_version(
    ctx: AppContext, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell = DesktopShell(ctx)
    qtbot.addWidget(shell)

    def accept_with_more_humour(dialog: PersonalityDialog) -> int:
        dialog.humour.setValue(3)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PersonalityDialog, "exec", accept_with_more_humour)
    shell.edit_personality()
    history = PersonalityRepository(ctx.database).history()
    assert history[0].profile.humour == 3 and history[0].source == "settings"
    shell.edit_personality()  # nothing changed: no new version
    assert len(PersonalityRepository(ctx.database).history()) == len(history)
