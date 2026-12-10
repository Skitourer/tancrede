"""Standalone build helpers (`tools/build_app.py`) and the desktop entry point."""

from __future__ import annotations

import struct
import tarfile
import zipfile
from collections.abc import Sequence
from pathlib import Path

import build_app
import pytest

from tancrede.app import cli


def _png(width: int, height: int) -> bytes:
    return build_app.PNG_SIGNATURE + struct.pack(">I4sII", 13, b"IHDR", width, height) + b"rest"


def test_windows_file_version_keeps_three_numbers_and_adds_zero() -> None:
    assert build_app.windows_file_version("0.1.0.dev2") == "0.1.0.0"
    assert build_app.windows_file_version("1.12.3") == "1.12.3.0"


def test_windows_file_version_rejects_a_version_without_three_numbers() -> None:
    with pytest.raises(ValueError, match="major.minor.patch"):
        build_app.windows_file_version("1.0")


def test_png_size_reads_ihdr() -> None:
    assert build_app.png_size(_png(48, 32)) == (48, 32)


def test_png_size_rejects_other_data() -> None:
    with pytest.raises(ValueError, match="PNG"):
        build_app.png_size(b"GIF89a" + bytes(30))


def test_build_ico_directory_points_at_each_png() -> None:
    small, large = _png(16, 16), _png(256, 256)
    ico = build_app.build_ico([small, large])
    assert struct.unpack("<HHH", ico[:6]) == (0, 1, 2)
    first = struct.unpack("<BBBBHHII", ico[6:22])
    second = struct.unpack("<BBBBHHII", ico[22:38])
    assert first == (16, 16, 0, 0, 1, 32, len(small), 38)
    assert second[:2] == (0, 0)  # 0 means 256 pixels
    assert ico[first[7] : first[7] + first[6]] == small
    assert ico[second[7] : second[7] + second[6]] == large


def test_build_ico_rejects_images_over_256_pixels() -> None:
    with pytest.raises(ValueError, match="larger than 256"):
        build_app.build_ico([_png(512, 512)])


def test_shipped_icons_make_a_valid_ico() -> None:
    pngs = [
        (build_app.ICONS / f"tancrede-{size}.png").read_bytes() for size in build_app.ICON_SIZES
    ]
    ico = build_app.build_ico(pngs)
    assert struct.unpack("<HHH", ico[:6])[2] == len(build_app.ICON_SIZES)


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Windows", "AMD64", "tancrede-0.2.0-windows-x64"),
        ("Linux", "x86_64", "tancrede-0.2.0-linux-x64"),
        ("Linux", "aarch64", "tancrede-0.2.0-linux-arm64"),
    ],
)
def test_archive_stem(system: str, machine: str, expected: str) -> None:
    assert build_app.archive_stem("0.2.0", system, machine) == expected


def test_nuitka_args_per_platform() -> None:
    windows = build_app.nuitka_args("0.1.0.dev2", windows=True)
    linux = build_app.nuitka_args("0.1.0.dev2", windows=False)
    for args in (windows, linux):
        assert "--include-package-data=tancrede" in args
        assert "--include-distribution-metadata=tancrede" in args
    assert "--output-filename=tancrede.exe" in windows
    assert "--file-version=0.1.0.0" in windows
    assert "--windows-console-mode=attach" in windows
    assert "--output-filename=tancrede.bin" in linux
    assert not any(arg.startswith("--windows") for arg in linux)


def test_deploy_spec_names_launcher_icon_and_nuitka(tmp_path: Path) -> None:
    spec = build_app.deploy_spec(
        tmp_path / "app", tmp_path / "out", tmp_path / "icon.ico", ["--quiet", "--x=1"]
    )
    assert "[app]\ntitle = tancrede\n" in spec
    assert f"input_file = {tmp_path / 'app' / 'main.py'}" in spec
    assert f"icon = {tmp_path / 'icon.ico'}" in spec
    assert "packages = Nuitka==4.1.1" in spec
    assert "extra_args = --quiet --x=1" in spec
    assert "mode = standalone" in spec


def test_prepare_writes_launcher_icon_and_spec(tmp_path: Path) -> None:
    spec = build_app.prepare(tmp_path / "app", tmp_path / "out", "0.1.0", windows=True)
    assert spec.is_file()
    assert "desktop_main" in (tmp_path / "app" / "main.py").read_text(encoding="utf-8")
    assert (tmp_path / "app" / "tancrede.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_archive_puts_the_build_under_a_tancrede_folder(tmp_path: Path) -> None:
    dist = tmp_path / "out" / "tancrede.dist"
    dist.mkdir(parents=True)
    (dist / "tancrede.bin").write_text("binary", encoding="utf-8")
    result = build_app.archive(dist, tmp_path / "release", "tancrede-0.1.0-linux-x64", False)
    assert result.name == "tancrede-0.1.0-linux-x64.tar.gz"
    with tarfile.open(result) as archive:
        assert "tancrede/tancrede.bin" in archive.getnames()


def test_read_version_matches_the_package() -> None:
    version = build_app.read_version(build_app.REPO / "pyproject.toml")
    assert build_app.windows_file_version(version)


def test_desktop_main_opens_the_app_without_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Sequence[str]] = []

    def fake_main(argv: Sequence[str] | None = None) -> int:
        calls.append(list(argv or []))
        return 0

    monkeypatch.setattr(cli, "main", fake_main)
    assert cli.desktop_main([]) == 0
    assert cli.desktop_main(["config", "init"]) == 0
    assert calls == [["ui"], ["config", "init"]]


def test_archive_zip_keeps_the_build_folder_in_place(tmp_path: Path) -> None:
    dist = tmp_path / "out" / "tancrede.dist"
    (dist / "lib").mkdir(parents=True)
    (dist / "tancrede.exe").write_text("binary", encoding="utf-8")
    (dist / "lib" / "data.toml").write_text("x = 1", encoding="utf-8")
    result = build_app.archive(dist, tmp_path / "release", "tancrede-0.1.0-windows-x64", True)
    assert result.name == "tancrede-0.1.0-windows-x64.zip"
    with zipfile.ZipFile(result) as archive:
        names = archive.namelist()
    assert "tancrede/tancrede.exe" in names
    assert "tancrede/lib/data.toml" in names
    assert dist.is_dir()
