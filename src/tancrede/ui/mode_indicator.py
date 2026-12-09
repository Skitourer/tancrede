"""Mode indicator, always visible in the status bar (SPEC §4, T-MODE-05)."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

from tancrede.app.destinations import Destination, destinations_text
from tancrede.i18n import t


class ModeIndicator(QLabel):
    def __init__(
        self,
        mode: str,
        overridden: bool,
        destinations: tuple[Destination, ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("modeIndicator")
        if mode == "open":
            # The models receiving data are named, their addresses are in the tooltip.
            models = ", ".join(dict.fromkeys(d.model for d in destinations))
            self.setText(t("mode.indicator_open", models=models or t("mode.no_destination")))
            self.setStyleSheet("QLabel { background: #b3261e; color: white; padding: 2px 8px; }")
        else:
            key = "mode.indicator_overridden" if overridden else "mode.indicator_enclave"
            self.setText(t(key))
            self.setStyleSheet("QLabel { background: #1f6f43; color: white; padding: 2px 8px; }")
        tooltip = self.text()
        if mode == "open":
            tooltip += "\n" + destinations_text(destinations)
        self.setToolTip(tooltip)
