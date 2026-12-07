"""Remove the trees an editable install of an OCA addon leaves in its source.

whool (the build backend of every OCA addon's pyproject.toml) builds an
editable wheel by writing ``<addon>/build/__editable__/odoo/addons/<addon>``,
a symlink to the addon's absolute path, and a ``build/.gitignore`` of ``*``
that keeps git from showing any of it. A ``uv sync``, ``uv run`` or
``pip install -e`` run in the project does that for every addon it installs.

odoo-nix never needs them: the development environment is built in the Nix
store (lib/python.nix) and finds the addons through ``$REPO_ROOT``. They only
do harm. Odoo's reload watcher pays for each one as an addons path root
(lib/devwatch), and once the checkout is moved or renamed every link points
nowhere, which no tool that reads every file of an addon -- a checksum over
it, as ``odoo db migrate`` takes -- gets past. Nothing shows they are there.

``sweep`` removes a ``build`` directory only when it holds nothing but that
shape: the ``.gitignore`` whool writes and an ``__editable__/odoo/addons``
tree of symlinks (none, if a cleanup already took them). Anything else in it
is left alone, so a ``build`` directory an addon keeps for itself survives.
A symlink is removed, never followed.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterable, Iterator

#: What whool writes into ``build/.gitignore``.
WHOOL_GITIGNORE = "*"


def _is_editable_tree(addons: str) -> bool:
    """ADDONS (``__editable__/odoo/addons``) holds symlinks and nothing else."""
    try:
        entries = os.listdir(addons)
    except FileNotFoundError:
        return True
    return all(os.path.islink(os.path.join(addons, e)) for e in entries)


def _only(path: str, names: set[str]) -> bool:
    """PATH is a real directory whose entries are among NAMES."""
    return (
        os.path.isdir(path)
        and not os.path.islink(path)
        and set(os.listdir(path)) <= names
    )


def is_editable_build(build: str) -> bool:
    """BUILD is a tree whool's editable build left, and nothing else."""
    if not _only(build, {".gitignore", "__editable__"}):
        return False
    gitignore = os.path.join(build, ".gitignore")
    if os.path.islink(gitignore) or not os.path.isfile(gitignore):
        return False
    try:
        with open(gitignore, encoding="utf-8") as fh:
            if fh.read().strip() != WHOOL_GITIGNORE:
                return False
    except (OSError, UnicodeDecodeError):
        return False
    editable = os.path.join(build, "__editable__")
    if not os.path.lexists(editable):
        return True
    odoo = os.path.join(editable, "odoo")
    if not _only(editable, {"odoo"}):
        return False
    if not os.path.lexists(odoo):
        return True
    if not _only(odoo, {"addons"}):
        return False
    addons = os.path.join(odoo, "addons")
    if os.path.lexists(addons) and (
        os.path.islink(addons) or not os.path.isdir(addons)
    ):
        return False
    return _is_editable_tree(addons)


def _candidates(root: str, depth: int) -> Iterator[str]:
    """``<root>/*/build`` (DEPTH 1) or ``<root>/*/*/build`` (DEPTH 2), through
    real directories only."""
    if depth == 0:
        build = os.path.join(root, "build")
        if os.path.isdir(build) and not os.path.islink(build):
            yield build
        return
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name)
    except (FileNotFoundError, NotADirectoryError):
        return
    for entry in entries:
        if entry.is_dir(follow_symlinks=False) and not entry.name.startswith("."):
            yield from _candidates(entry.path, depth - 1)


def sweep(roots: Iterable[tuple[str, int]]) -> list[str]:
    """Remove every editable-build tree under ROOTS, each a (directory, depth)
    pair: depth 1 for a directory of addons, 2 for a directory of
    repositories of addons. The ``build`` directories it removed."""
    removed = []
    for root, depth in roots:
        for build in _candidates(root, depth):
            if is_editable_build(build):
                # rmtree unlinks a symlink it meets; it never follows one.
                shutil.rmtree(build)
                removed.append(build)
    return removed
