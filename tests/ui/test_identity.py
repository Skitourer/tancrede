"""House font and icon ship with the package and load (DECISIONS W3-09)."""

from __future__ import annotations

from pathlib import Path

from pytestqt.qtbot import QtBot

from tancrede.ui.appearance import HOUSE_FONT, Appearance, load_appearance
from tancrede.ui.identity import ASSETS, ICON_SIZES, app_icon, load_house_fonts


def test_house_font_is_bundled_and_is_the_default(qtbot: QtBot) -> None:
    assert HOUSE_FONT in load_house_fonts()
    assert Appearance().font_family == HOUSE_FONT
    assert (ASSETS / "fonts" / "OFL-Inter.txt").is_file()  # the licence travels with the font


def test_icon_has_every_size(qtbot: QtBot) -> None:
    icon = app_icon()
    assert not icon.isNull()
    assert {s.width() for s in icon.availableSizes()} == set(ICON_SIZES)


def test_former_house_font_moves_to_the_new_one(tmp_path: Path) -> None:
    # Atkinson Hyperlegible's slashed zero read badly in times and counts (W4-12).
    (tmp_path / "appearance.json").write_text(
        '{"font_family": "Atkinson Hyperlegible", "font_size": 13}', encoding="utf-8"
    )
    loaded = load_appearance(tmp_path)
    assert (loaded.font_family, loaded.font_size) == (HOUSE_FONT, 13)
    assert HOUSE_FONT == "Inter"
