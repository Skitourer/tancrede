"""Card offering a connector installed after configuration (issue #47)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from tancrede.app.connectors import ConnectorOffers
from tancrede.config.connector_offers import Offer
from tancrede.domain.errors import TancredeError
from tancrede.i18n import t


def offer_text(offer: Offer) -> str:
    name = t(f"connectors.name.{offer.connector.value}")
    if offer.location:
        return t("connectors.offer_at", name=name, location=offer.location)
    return t("connectors.offer", name=name)


class ConnectorCard(QFrame):
    """Activate / Later / Don't offer again; nothing changes before a click."""

    answered = Signal()

    def __init__(self, offer: Offer, offers: ConnectorOffers) -> None:
        super().__init__()
        self.setObjectName("proposalCard")
        self.offer = offer
        self._offers = offers
        self.label = QLabel(offer_text(offer))
        self.label.setTextFormat(Qt.TextFormat.PlainText)  # the location is a file path
        self.label.setWordWrap(True)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.activate_button = QPushButton(t("connectors.activate"))
        self.later_button = QPushButton(t("connectors.later"))
        self.decline_button = QPushButton(t("connectors.decline"))
        for button in (self.later_button, self.decline_button):
            button.setObjectName("secondary")
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.decline_button)
        buttons.addWidget(self.later_button)
        buttons.addWidget(self.activate_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.addWidget(self.label)
        # Own row: a wrapped label beside the buttons did not make the card grow and was
        # drawn over the question.
        layout.addWidget(self.status)
        layout.addLayout(buttons)
        self.status.hide()
        self.activate_button.clicked.connect(self.activate)
        self.later_button.clicked.connect(self.later)
        self.decline_button.clicked.connect(self.decline)

    def activate(self) -> None:
        try:
            backup = self._offers.activate(self.offer)
        except (TancredeError, OSError) as exc:
            self._done(t("connectors.failed", message=exc))
            return
        self._done(t("connectors.activated", backup=backup.name))

    def later(self) -> None:
        self._done(t("connectors.postponed"))

    def decline(self) -> None:
        try:
            self._offers.decline(self.offer)
        except OSError as exc:
            self._done(t("connectors.failed", message=exc))
            return
        self._done(t("connectors.declined"))

    def _done(self, status: str) -> None:
        self.status.setText(status)
        self.status.show()
        for button in (self.activate_button, self.later_button, self.decline_button):
            button.setEnabled(False)
            button.hide()
        self.answered.emit()
