"""Allowed folders and manual exclusions (R2, SPEC §5)."""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from pathlib import Path


def _within(path: Path, parent: Path) -> bool:
    return path == parent or path.is_relative_to(parent)


class AllowedFolders:
    def __init__(self, folders: Iterable[Path], excluded: Iterable[Path] = ()) -> None:
        self._folders = [Path(f).resolve() for f in folders]
        self._excluded = [Path(e).resolve() for e in excluded]

    @property
    def folders(self) -> list[Path]:
        return list(self._folders)

    def contains(self, path: Path) -> bool:
        """True if `path` (symlinks resolved) is inside an allowed folder and not excluded."""
        resolved = Path(path).resolve()
        if any(_within(resolved, e) for e in self._excluded):
            return False
        return any(_within(resolved, f) for f in self._folders)

    def iter_files(self) -> Iterator[Path]:
        """Walk allowed folders without following symlinks out of them.

        Only links and junctions are resolved: on Windows, resolving a path opens it, and
        doing so for every file made a walk of a few thousand files take minutes.
        """
        seen: set[Path] = set()
        for folder in self._folders:
            if folder.is_dir():
                yield from self._walk(folder, seen)

    def _walk(self, folder: Path, seen: set[Path]) -> Iterator[Path]:
        pending = [folder]  # resolved, allowed and not excluded
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    path = Path(entry.path)
                    if entry.is_symlink() or entry.is_junction():
                        target = self._linked_file(path)  # linked folders are not walked
                        if target is not None and target not in seen:
                            seen.add(target)
                            yield target
                    elif any(_within(path, excluded) for excluded in self._excluded):
                        continue
                    elif entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                    elif entry.is_file(follow_symlinks=False) and path not in seen:
                        seen.add(path)
                        yield path

    def _linked_file(self, link: Path) -> Path | None:
        target = link.resolve()
        return target if self.contains(target) and target.is_file() else None
