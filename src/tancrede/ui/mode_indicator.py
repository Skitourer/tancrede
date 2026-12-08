"""Mode indicator, always visible in the status bar (SPEC §4, T-MODE-05)."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

from tancrede.i18n import t


class ModeIndicator(QLabel):
    def __init__(self, mode: str, overridden: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("modeIndicator")
        if mode == "open":
            self.setText(t("mode.indicator_open"))
            self.setStyleSheet("QLabel { background: #b3261e; color: white; padding: 2px 8px; }")
        else:
            key = "mode.indicator_overridden" if overridden else "mode.indicator_enclave"
            self.setText(t(key))
            self.setStyleSheet("QLabel { background: #1f6f43; color: white; padding: 2px 8px; }")
        self.setToolTip(self.text())
