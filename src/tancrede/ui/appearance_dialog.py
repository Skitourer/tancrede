"""Appearance settings: theme, colours and font, previewed live (SPEC §2 item 15)."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from tancrede.i18n import t
from tancrede.ui.appearance import COLOUR_FIELDS, PRESET_FIELDS, PRESETS, Appearance, contrast

FONT_NAME_ALLOWED = set(" .-_")


def safe_font_name(name: str) -> str:
    """Font family reduced to the characters `Appearance` accepts."""
    return "".join(c for c in name if c.isalnum() or c in FONT_NAME_ALLOWED)[:80]


class AppearanceDialog(QDialog):
    def __init__(
        self,
        current: Appearance,
        preview: Callable[[Appearance], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("ui.appearance.title"))
        self._initial = current
        self._preview = preview
        self.value = current

        self.preset = QComboBox()
        self.preset.addItem(t("ui.appearance.custom"), "")
        for name in PRESETS:
            self.preset.addItem(t(f"ui.appearance.preset_{name}"), name)
        self.font_box = QFontComboBox()
        if current.font_family:
            self.font_box.setCurrentFont(QFont(current.font_family))
        self.size_box = QSpinBox()
        self.size_box.setRange(8, 28)
        self.size_box.setValue(current.font_size)
        self.colour_buttons: dict[str, QPushButton] = {}

        form = QFormLayout()
        form.addRow(t("ui.appearance.preset"), self.preset)
        form.addRow(t("ui.appearance.font"), self.font_box)
        form.addRow(t("ui.appearance.size"), self.size_box)
        for name in COLOUR_FIELDS:
            button = QPushButton()
            button.clicked.connect(partial(self.pick_colour, name))
            self.colour_buttons[name] = button
            form.addRow(t(f"ui.appearance.{name}"), button)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        restore = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        restore.clicked.connect(lambda: self.apply(Appearance()))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.preset.currentIndexChanged.connect(self._preset_chosen)
        self.font_box.currentFontChanged.connect(self._font_changed)
        self.size_box.valueChanged.connect(self._size_changed)
        self._refresh_buttons()

    def apply(self, value: Appearance) -> None:
        """New value, shown at once in the main window."""
        self.value = value
        self._refresh_buttons()
        self._preview(value)

    def pick_colour(self, name: str) -> None:
        chosen = QColorDialog.getColor(QColor(getattr(self.value, name)), self)
        if chosen.isValid():
            self.set_colour(name, chosen.name())

    def set_colour(self, name: str, colour: str) -> None:
        self.apply(self._updated({name: colour}))

    def reject(self) -> None:
        self._preview(self._initial)  # cancel: back to what was shown before
        super().reject()

    def _preset_chosen(self, index: int) -> None:
        name = self.preset.itemData(index)
        if name:
            self.apply(self._updated(PRESETS[name].model_dump(include=PRESET_FIELDS)))

    def _font_changed(self, font: QFont) -> None:
        self.apply(self._updated({"font_family": safe_font_name(font.family())}))

    def _size_changed(self, size: int) -> None:
        self.apply(self._updated({"font_size": size}))

    def _updated(self, changes: dict[str, object]) -> Appearance:
        return Appearance.model_validate({**self.value.model_dump(), **changes})

    def _refresh_buttons(self) -> None:
        if (
            self.value.font_family
            and self.font_box.currentFont().family() != self.value.font_family
        ):
            self.font_box.blockSignals(True)  # showing the value must not change it
            self.font_box.setCurrentFont(QFont(self.value.font_family))
            self.font_box.blockSignals(False)
        for name, button in self.colour_buttons.items():
            colour = getattr(self.value, name)
            button.setText(colour)
            button.setStyleSheet(
                f"QPushButton {{ background: {colour}; color: {contrast(colour)}; }}"
            )
