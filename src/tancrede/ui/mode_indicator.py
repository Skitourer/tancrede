"""Mode indicator, always visible in the status bar (SPEC §4, T-MODE-05).

Open mode shows a short red "Mode ouvert" pill; what leaves the machine and where it
goes is shown on hover and on click (keyboard and touch users too).
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QLabel, QToolTip, QWidget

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
        # Colours come from the theme style sheet (`appearance.stylesheet`), by mode.
        self.setProperty("mode", "open" if mode == "open" else "local")
        if mode == "open":
            self.setText(t("mode.indicator_open"))
            self.details = t("mode.details_open", destinations=destinations_text(destinations))
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            key = "mode.indicator_overridden" if overridden else "mode.indicator_enclave"
            self.setText(t(key))
            self.details = t("mode.details_enclave")
        self.setToolTip(_tooltip_html(self.details))
        self.setAccessibleDescription(self.details)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        """A click shows the same details as hovering."""
        QToolTip.showText(self.mapToGlobal(self.rect().topLeft()), self.toolTip(), self)
        event.accept()


def _tooltip_html(details: str) -> str:
    """First line in bold; rich text so the tooltip wraps instead of one long line."""
    first, _, rest = details.partition("\n")
    body = escape(rest).replace("\n", "<br>")
    return f"<p><b>{escape(first)}</b></p><p>{body}</p>" if rest else f"<p>{escape(first)}</p>"
