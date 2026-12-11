"""Cognitive load indicator in the status bar: normal, high, overload (SPEC §14).

Colour, symbol and words together, so the level reads without telling colours apart;
the reasons show on hover, a click opens the morning plan in the chat.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QLabel, QWidget

from tancrede.domain.day_load import LoadAssessment, LoadLevel
from tancrede.domain.workload import Workload
from tancrede.i18n import t
from tancrede.ui.presenters import meetings_line, reason_text

SYMBOLS = {LoadLevel.NORMAL: "●", LoadLevel.HIGH: "◆", LoadLevel.OVERLOAD: "▲"}
# White text on these keeps a contrast ratio of at least 4.5 (WCAG AA), in every theme.
COLOURS = {LoadLevel.NORMAL: "#2e7d4f", LoadLevel.HIGH: "#a85400", LoadLevel.OVERLOAD: "#b3261e"}


def load_tooltip(workload: Workload, load: LoadAssessment) -> str:
    """Level in bold, then its reasons and today's meeting time, as plain lines."""
    lines = [reason_text(reason) for reason in load.reasons]
    if workload.days and not any(r.key.endswith("_today") for r in load.reasons):
        lines.append(meetings_line(workload.days[0]))
    if workload.calendar_unavailable:
        lines.append(t("ui.brief.calendar_unavailable"))
    if not lines:
        lines.append(t("ui.load.calm"))
    items = "".join(f"<li>{escape(line)}</li>" for line in lines)
    title = escape(t(f"ui.load.{load.level.name.lower()}"))
    return f"<p><b>{title}</b></p><ul>{items}</ul><p><i>{escape(t('ui.load.click'))}</i></p>"


class LoadIndicator(QLabel):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("loadIndicator")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.level: LoadLevel | None = None
        self.setText(t("ui.load.unknown"))

    def show_load(self, workload: Workload) -> None:
        load = workload.load
        self.level = load.level
        text = f"{SYMBOLS[load.level]} {t(f'ui.load.{load.level.name.lower()}')}"
        self.setText(text)
        colour = COLOURS[load.level]
        self.setStyleSheet(
            f"QLabel#loadIndicator {{ background: {colour}; color: #ffffff;"
            " border-radius: 9px; padding: 2px 10px; }"
        )
        self.setToolTip(load_tooltip(workload, load))
        self.setAccessibleName(text)
        self.setAccessibleDescription(", ".join(reason_text(r) for r in load.reasons))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        self.clicked.emit()
        event.accept()
