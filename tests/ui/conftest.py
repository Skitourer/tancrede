"""UI test setup shared by every test of the desktop shell."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QThreadPool

from tancrede.app.bootstrap import AppContext


@pytest.fixture(autouse=True)
def close_after_background_work(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wait for pool tasks before closing the database, as `run_ui` does on exit.

    The shell reads the load in the background as soon as it is built; closing the SQLite
    connection while a pool thread still reads it crashes the interpreter.
    """
    close = AppContext.close

    def wait_then_close(self: AppContext) -> None:
        QThreadPool.globalInstance().waitForDone()
        close(self)

    monkeypatch.setattr(AppContext, "close", wait_then_close)
