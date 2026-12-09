"""Personality settings: every dimension, presets and a preview without model (T-PERSO-04)."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from tancrede.domain.personality import (
    HUMOUR_MAX,
    HUMOUR_SETTINGS,
    LEVELS,
    NEUTRAL,
    PRESETS,
    Dimension,
    PersonalityProfile,
)
from tancrede.i18n import t
from tancrede.services.personality_preview import sample_answer, sample_question
from tancrede.ui.presenters import dimension_label, level_label, model_text_html


class PersonalityDialog(QDialog):
    """Edits a copy of the profile; the caller saves `value` when accepted."""

    def __init__(self, current: PersonalityProfile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("ui.personality.title"))
        self.value = current
        self._loading = False

        self.enabled = QCheckBox(t("ui.personality.enabled"))
        self.preset = QComboBox()
        self.preset.addItem(t("ui.personality.custom"), "")
        for name in PRESETS:
            self.preset.addItem(t(f"personality.preset.{name}"), name)
        self.humour = QSpinBox()
        self.humour.setRange(0, HUMOUR_MAX)
        self.levels: dict[Dimension, QComboBox] = {}
        for dimension, values in LEVELS.items():
            box = QComboBox()
            for value in values:
                box.addItem(level_label(dimension, value), value)
            box.currentIndexChanged.connect(self._edited)
            self.levels[dimension] = box
        self.preview = QTextBrowser()
        self.preview.setMinimumWidth(380)

        layout = QHBoxLayout(self)
        layout.addLayout(self._settings_column())
        layout.addLayout(self._preview_column())
        self.enabled.toggled.connect(self._edited)
        self.humour.valueChanged.connect(self._edited)
        self.preset.currentIndexChanged.connect(self._preset_chosen)
        self.load(current)

    def _settings_column(self) -> QVBoxLayout:
        form = QFormLayout()
        form.addRow(t("ui.personality.preset"), self.preset)
        humour = QGroupBox(t("ui.personality.humour"))
        humour_form = QFormLayout(humour)
        humour_form.addRow(dimension_label(Dimension.HUMOUR), self.humour)
        for dimension in Dimension:
            if dimension in HUMOUR_SETTINGS:
                humour_form.addRow(dimension_label(dimension), self.levels[dimension])
            elif dimension is not Dimension.HUMOUR:
                form.addRow(dimension_label(dimension), self.levels[dimension])
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        neutral = QPushButton(t("ui.personality.neutral"))
        neutral.clicked.connect(lambda: self.load(replace(NEUTRAL, enabled=self.value.enabled)))
        buttons.addButton(neutral, QDialogButtonBox.ButtonRole.ResetRole)
        column = QVBoxLayout()
        column.addWidget(self.enabled)
        column.addLayout(form)
        column.addWidget(humour)
        column.addWidget(buttons)
        return column

    def _preview_column(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.addWidget(QLabel(f"<b>{t('ui.personality.preview')}</b>"))
        column.addWidget(QLabel(f"<i>{sample_question()}</i>"))
        column.addWidget(self.preview, 1)
        return column

    def load(self, profile: PersonalityProfile) -> None:
        """Show `profile` in every widget without treating it as a manual edit."""
        self._loading = True
        self.enabled.setChecked(profile.enabled)
        self.humour.setValue(profile.humour)
        for dimension, box in self.levels.items():
            box.setCurrentIndex(box.findData(profile.value(dimension)))
        self._loading = False
        self._edited()

    def _read(self) -> PersonalityProfile:
        profile = PersonalityProfile(enabled=self.enabled.isChecked(), humour=self.humour.value())
        for dimension, box in self.levels.items():
            profile = profile.with_value(dimension, str(box.currentData()))
        return profile

    def _edited(self) -> None:
        if self._loading:
            return
        self.value = self._read()
        for box in self.levels.values():
            box.setEnabled(self.value.enabled)
        self.humour.setEnabled(self.value.enabled)
        for dimension in HUMOUR_SETTINGS:
            self.levels[dimension].setEnabled(self.value.enabled and self.value.humour > 0)
        self._sync_preset()
        self.preview.setHtml(model_text_html(sample_answer(self.value)))

    def _sync_preset(self) -> None:
        style = replace(self.value, enabled=True)
        name = next((n for n, p in PRESETS.items() if p == style), "")
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(self.preset.findData(name))
        self.preset.blockSignals(False)

    def _preset_chosen(self) -> None:
        name = str(self.preset.currentData())
        if name:
            self.load(replace(PRESETS[name], enabled=self.value.enabled))
