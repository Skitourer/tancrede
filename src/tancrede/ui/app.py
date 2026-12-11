"""Desktop entry point: `tancrede ui`."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QThreadPool, QTranslator
from PySide6.QtWidgets import QApplication, QMessageBox

from tancrede.app.bootstrap import AppContext, bootstrap
from tancrede.app.connectors import ConnectorOffers
from tancrede.config.profiles import Profile
from tancrede.domain.errors import TancredeError
from tancrede.i18n import current_locale, set_locale, t
from tancrede.policy.mode_switch import ModePrompt
from tancrede.ui.appearance import load_appearance
from tancrede.ui.identity import app_icon, set_windows_app_id
from tancrede.ui.shell import DesktopShell

EXIT_WAIT_MS = 10_000  # a running model call or file read; the app then closes anyway


def confirm_in_dialog(prompt: ModePrompt, destinations: str) -> bool:
    """Blocking warning (T-MODE-05, T-MODE-06); "No" is the default button."""
    answer = QMessageBox.warning(
        None,
        t("mode.title"),
        t(f"mode.{prompt.value}", destinations=destinations),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes


def show_startup_failure(error: Exception) -> None:
    """Last resort of `tancrede-ui`, which has no console: name the error and the way to see it."""
    _application = QApplication.instance() or QApplication(sys.argv[:1])  # kept for the box
    QMessageBox.critical(
        None, t("ui.error_title"), t("ui.startup_failed", error=type(error).__name__)
    )


_qt_translator: QTranslator | None = None  # kept alive: Qt does not own it


def install_qt_translations(app: QCoreApplication, locale: str) -> bool:
    """Qt's own texts (standard buttons, file dialogs) in `locale`; English is built in."""
    global _qt_translator  # noqa: PLW0603 - one translator for the application
    if _qt_translator is not None:
        app.removeTranslator(_qt_translator)
        _qt_translator = None
    if locale == "en":
        return False
    translator = QTranslator()
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if not translator.load(f"qtbase_{locale}", folder):
        return False  # a Qt build without translations keeps English buttons
    app.installTranslator(translator)
    _qt_translator = translator
    return True


def run_ui(profile: Profile, config_path: Path | None = None) -> int:
    set_windows_app_id()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if isinstance(app, QApplication):
        app.setWindowIcon(app_icon())
    install_qt_translations(app, current_locale())  # system language until config is read
    try:
        ctx: AppContext = bootstrap(
            profile,
            config_path=config_path,
            confirm_mode=confirm_in_dialog,
        )
    except TancredeError as exc:
        QMessageBox.critical(None, t("ui.error_title"), t("error.startup", message=exc))
        return 2
    language = load_appearance(ctx.paths.root).language
    if language != "auto":  # chosen in the app (Settings → Language), over config.toml
        set_locale(language)
    install_qt_translations(app, current_locale())
    try:
        if ctx.mode_overridden:
            QMessageBox.information(None, t("mode.title"), t("mode.stays_enclave"))
        connectors = ConnectorOffers.at_startup(
            ctx.settings, profile, config_path or ctx.paths.config_file, ctx.paths.root
        )
        shell = DesktopShell(ctx, connectors)
        shell.show()
        return app.exec()
    finally:
        # Background work (indexing stops between two files) must not use a closed database.
        QThreadPool.globalInstance().waitForDone(EXIT_WAIT_MS)
        ctx.close()
