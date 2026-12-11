"""Help menu: user guide, chat commands, shortcuts, privacy, logs, bug report and About."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from html import escape
from pathlib import Path

from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout, QWidget

from tancrede.app.about import REPOSITORY, credits_lines, version_lines
from tancrede.config.profiles import repo_root
from tancrede.i18n import current_locale, t

GUIDE_URL = "https://skitourer.github.io/tancrede/"
NEW_ISSUE_URL = f"{REPOSITORY}/issues/new"


def guide_url(locale: str) -> str:
    """The documentation site in the interface language (English pages at the root)."""
    return GUIDE_URL if locale == "en" else f"{GUIDE_URL}{locale}/"


def about_lines() -> list[str]:
    """What `tancrede version` and `tancrede credits` print, in one text."""
    return [*version_lines(sys.prefix, repo_root()), "", *credits_lines()[1:]]


def version_text() -> str:
    """Versions to paste into a bug report: no path, no personal data."""
    return "\n".join(version_lines(sys.prefix, repo_root()))


def shortcut_lines(actions: Iterable[QAction]) -> list[str]:
    """`Ctrl+1  Conversation` for every action that has a shortcut, menu order."""
    lines: list[str] = []
    for action in actions:
        keys = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        if keys:
            lines.append(f"{keys} — {action.text().replace('&', '')}")
    return list(dict.fromkeys(lines))


def lines_html(lines: Iterable[str]) -> str:
    """Plain lines as HTML: the first one and section headings in bold."""
    parts: list[str] = []
    for index, line in enumerate(lines):
        text = escape(line.strip())
        heading = index == 0 or line.endswith(":")
        indent = "&nbsp;" * 4 if line.startswith("  ") else ""
        parts.append(f"{indent}<b>{text}</b>" if heading else f"{indent}{text}")
    return "<br>".join(parts)


class TextDialog(QDialog):
    """A read-only text with Copy and Close (About, keyboard shortcuts)."""

    def __init__(
        self,
        title: str,
        lines: list[str],
        parent: QWidget | None = None,
        link: tuple[str, Callable[[], object]] | None = None,
    ) -> None:
        """`link` (label, action) adds a button, for example to open a guide page."""
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(620, 480)
        self.lines = lines
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setHtml(lines_html(lines))
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        copy = box.addButton(t("ui.help.copy"), QDialogButtonBox.ButtonRole.ActionRole)
        copy.clicked.connect(self.copy)
        if link is not None:
            label, action = link
            button = box.addButton(label, QDialogButtonBox.ButtonRole.HelpRole)
            button.clicked.connect(action)
        box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        layout.addWidget(box)

    def copy(self) -> None:
        QGuiApplication.clipboard().setText("\n".join(self.lines))


def log_folder(logs_dir: Path) -> Path:
    """The log folder, created so the file manager can open it even before any log."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir


def current_guide_url() -> str:
    return guide_url(current_locale())
