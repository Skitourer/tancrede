"""Mode indicator, always visible in the status bar (SPEC §4, T-MODE-05).

Open mode shows a short red "Mode ouvert" pill; what leaves the machine and where it
goes is shown on hover, and on click or Enter in a panel that stays open until Escape or
a click elsewhere (a tooltip opened by a click closes as soon as the button is released).
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from tancrede.app.destinations import Destination, destinations_text
from tancrede.i18n import t


class ModeIndicator(QLabel):
    privacy_requested = Signal()  # "More about privacy" in the details panel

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
            self.details = t("mode.details_enclave", destinations=destinations_text(destinations))
        self.setToolTip(_tooltip_html(self.details))
        self.setAccessibleDescription(self.details)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.panel = DetailsPanel(self.toolTip(), self)
        self.panel.label.linkActivated.connect(self._more)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        """A click shows the same details as hovering, in a panel that stays open."""
        self.show_details()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.show_details()
            return
        super().keyPressEvent(event)

    def _more(self, _link: str) -> None:
        self.panel.hide()
        self.privacy_requested.emit()

    def show_details(self) -> None:
        """Open the panel just above the pill (the status bar sits at the window bottom)."""
        self.panel.adjustSize()
        corner = self.mapToGlobal(QPoint(self.width(), 0))
        self.panel.move(corner - QPoint(self.panel.width(), self.panel.height()))
        self.panel.show()


class DetailsPanel(QFrame):
    """Popup with the mode details; Qt closes it on Escape or a click outside."""

    def __init__(self, html: str, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("modeDetails")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        more = f'<p><a href="privacy">{escape(t("ui.privacy.more"))}</a></p>'
        self.label = QLabel(html + more)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setOpenExternalLinks(False)
        self.label.setMinimumWidth(360)
        self.label.setMaximumWidth(520)
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)


def _tooltip_html(details: str) -> str:
    """First line in bold; rich text so the tooltip wraps instead of one long line."""
    first, _, rest = details.partition("\n")
    body = escape(rest).replace("\n", "<br>")
    return f"<p><b>{escape(first)}</b></p><p>{body}</p>" if rest else f"<p>{escape(first)}</p>"
