"""Qt's own buttons (OK, Cancel, Restore Defaults…) follow the interface language."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QDialogButtonBox
from pytestqt.qtbot import QtBot

from tancrede.ui.app import install_qt_translations


@pytest.fixture
def app(qapp: QApplication) -> Iterator[QApplication]:
    yield qapp
    install_qt_translations(qapp, "en")  # back to Qt's English for the other tests


def test_standard_buttons_are_translated(app: QApplication, qtbot: QtBot) -> None:
    # Bug: "Restore Defaults", "OK" and "Cancel" stayed in English in a French interface.
    assert install_qt_translations(app, "fr")
    box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.RestoreDefaults | QDialogButtonBox.StandardButton.Cancel
    )
    qtbot.addWidget(box)
    texts = {button.text().replace("&", "") for button in box.buttons()}
    assert "Annuler" in texts and "Restore Defaults" not in texts


def test_english_needs_no_translation(app: QApplication) -> None:
    assert not install_qt_translations(app, "en")
    assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "Cancel"
