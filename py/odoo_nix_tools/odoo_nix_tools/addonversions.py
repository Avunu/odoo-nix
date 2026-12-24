"""Addon versions and migration folders the release names (DESIGN.md §2.2): under the
``production`` branching (``production.py``), and under ``series`` with
``releases.release-branch`` (``releaseplease.py``).

Odoo runs ``migrations/<version>/`` scripts when an addon's manifest version rises past
the installed one. Under these flows a developer never writes either version:

- scripts go in ``migrations/next/`` (Odoo skips any folder that is not a version, so a
  script left there never runs, where ``0.0.0`` would run on every upgrade);
- the release PR names them: a workflow step runs ``odoo-nix release versions`` on the
  PR's branch, which sets every addon's manifest version to ``<series>.<release>``
  (release 0.4.0 on 18.0 is 18.0.0.4.0) and renames ``next`` to it. Merging the PR puts
  both on the integration branch, so it keeps every release's folder and ``next`` is
  empty again.

Under ``series`` each addon has a version of its own, so ``odoo-nix release sync`` does
the same per released addon (``set_versions``), with release-please's version for it.

The functions here take the checkout's root and its addons directory (``custom``, or
``.`` in an addon repository); they
return the lines the command prints and raise ``ConfigError`` for a refusal, before they
write anything.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path

from standards_core.common.report import ConfigError

from odoo_nix_tools import manifests

PENDING = "next"
RELEASE = re.compile(r"^\d+\.\d+\.\d+$")
# Odoo's own rule for a migration folder (odoo/modules/migration.py VERSION_RE), for the
# major versions Odoo has today.
FOLDER = re.compile(r"^((\d+)\.0\.)?\d+\.\d+(\.\d+)?$")
REHEARSAL = Path(".odoo-nix") / "rehearsal.json"

Triplet = tuple[int, int, int]


def release_triplet(version: str) -> Triplet:
    if not RELEASE.match(version):
        raise ConfigError(f"{version} is no X.Y.Z release version")
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def manifest_version(text: str, where: str) -> str:
    try:
        version = manifests.literal(text, where).get("version")
    except ValueError as e:
        raise ConfigError(str(e)) from e
    if not isinstance(version, str):
        raise ConfigError(f"{where}: the manifest has no string `version`")
    return version


def set_manifest_version(text: str, version: str, where: str) -> str:
    try:
        return manifests.replace_version(text, version, where)
    except ValueError as e:
        raise ConfigError(str(e)) from e


def split_odoo_version(full: str, where: str) -> tuple[str, Triplet]:
    """``'18.0.0.3.0'`` -> ``('18.0', (0, 3, 0))``."""
    found = manifests.SERIES_VERSION.match(full)
    if found is None:
        raise ConfigError(
            f"{where}: version {full!r} is not <series>.X.Y.Z (18.0.0.3.0)"
        )
    return found["series"], (int(found["x"]), int(found["y"]), int(found["z"]))


def folder_triplet(name: str) -> Triplet | None:
    """The X.Y.Z of a migration folder; None for ``next``, ``tests``, ``0.0.0``, others."""
    if name == "0.0.0" or not FOLDER.match(name):
        return None
    parts = [int(part) for part in name.split(".")]
    if len(parts) == 5:
        return parts[2], parts[3], parts[4]
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    return None


def _above(name: str, series: str, wanted: Triplet) -> bool:
    """Whether the migration folder ``name`` is above ``<series>.<wanted>``. One of an
    older series never is (Odoo compares the whole version), and one of a newer always."""
    triplet = folder_triplet(name)
    if triplet is None:
        return False
    major = int(series.split(".")[0])
    parts = name.split(".")
    folder_major = int(parts[0]) if len(parts) == 5 else major
    return (folder_major, triplet) > (major, wanted)


def release_manifest(
    where: str, text: str, folders: set[str], release: str
) -> tuple[str, str | None]:
    """The manifest text for a release, and the folder ``next`` becomes (None: no
    ``next``). ``where`` is the addon's directory, ``custom/core``.

    Refuses a release that is below the addon's current version or below one of its
    migration folders: either way a database would skip the scripts.
    """
    path = f"{where}/__manifest__.py"
    series, current = split_odoo_version(manifest_version(text, path), path)
    wanted = release_triplet(release)
    if wanted < current:
        raise ConfigError(
            f"{path} is at {'.'.join(map(str, current))}, above release {release}: "
            "the first release must be at least that (a `Release-As:` footer sets it)"
        )
    for name in sorted(folders):
        if _above(name, series, wanted):
            raise ConfigError(
                f"{where}/migrations/{name} is above release {release}: "
                "its scripts would never run (a `Release-As:` footer sets the release)"
            )
    full = f"{series}.{release}"
    if PENDING in folders and full in folders:
        raise ConfigError(
            f"{where}/migrations has {PENDING} and {full}: "
            f"{PENDING} would become {full}; move the scripts of one into the other"
        )
    return set_manifest_version(text, full, path), (
        full if PENDING in folders else None
    )


# --- working-tree commands -----------------------------------------------------------


def addon_path(addons_dir: str, name: str) -> str:
    """An addon's path relative to the root: ``custom/core``, or ``web_x`` where the
    addons are at the root (an addon repository)."""
    return name if addons_dir in ("", ".") else f"{addons_dir}/{name}"


def manifest_paths(root: Path, addons_dir: str) -> list[Path]:
    """Every addon's ``__manifest__.py`` directly under ``addons_dir``, installable or
    not."""
    return sorted((root / addons_dir).glob("*/__manifest__.py"))


def installable_paths(root: Path, addons_dir: str) -> list[Path]:
    """The manifests of the addons a release versions: those not marked
    ``installable: False``. A manifest that cannot be read stays, so the command that
    needs its version reports it."""
    found = []
    for manifest in manifest_paths(root, addons_dir):
        try:
            data = manifests.literal(
                manifest.read_text(encoding="utf-8"), str(manifest)
            )
        except ValueError:
            data = {}
        if data.get("installable", True):
            found.append(manifest)
    return found


def _folders(addon_dir: Path) -> set[str]:
    """The migration folders; an empty ``next`` is no folder (git keeps none)."""
    migrations = addon_dir / "migrations"
    if not migrations.is_dir():
        return set()
    return {
        child.name
        for child in migrations.iterdir()
        if child.is_dir() and (child.name != PENDING or any(child.iterdir()))
    }


def folder_problems(root: Path, addons_dir: str) -> list[str]:
    """Each addon's version that is no ``<series>.X.Y.Z`` and each migration folder
    Odoo would skip (it is no version, and not ``next``, ``tests`` or ``0.0.0``)."""
    found: list[str] = []
    for manifest in installable_paths(root, addons_dir):
        base = manifest.parent
        where = addon_path(addons_dir, base.name)
        path = f"{where}/__manifest__.py"
        try:
            split_odoo_version(
                manifest_version(manifest.read_text(encoding="utf-8"), path), path
            )
        except ConfigError as e:
            found.append(str(e))
        migrations = base / "migrations"
        if not migrations.is_dir():
            continue
        found.extend(
            f"{where}/migrations/{folder.name} is no version and not `{PENDING}`:"
            " Odoo skips it (put new scripts in migrations/next/)"
            for folder in sorted(migrations.iterdir())
            if folder.is_dir()
            and folder.name not in (PENDING, "tests", "0.0.0")
            and not FOLDER.match(folder.name)
        )
    return found


def addon_problems(root: Path, where: str, release: str | None) -> list[str]:
    """What stops the addon at ``where`` from being shipped: it is not at ``release``'s
    version (``None``: this release does not have it), or it has scripts in ``next``."""
    found: list[str] = []
    if release is not None:
        path = f"{where}/__manifest__.py"
        wanted = release_triplet(release)
        try:
            version = manifest_version((root / path).read_text(encoding="utf-8"), path)
            series, _ = split_odoo_version(version, path)
        except ConfigError as e:
            return [str(e)]
        want = f"{series}.{'.'.join(map(str, wanted))}"
        if version != want:
            found.append(f"{path} is at {version}, not {want}")
    if PENDING in _folders(root / where):
        found.append(f"{where}/migrations/{PENDING} still has scripts")
    return found


def release_problems(root: Path, addons_dir: str, release: str) -> list[str]:
    """What stops ``release`` from being on production.

    An addon not at the release's version, or scripts still in ``next``: the release
    PR's ``versions`` job did not run, or its commit was lost.
    """
    release_triplet(release)
    return [
        problem
        for manifest in installable_paths(root, addons_dir)
        for problem in addon_problems(
            root, addon_path(addons_dir, manifest.parent.name), release
        )
    ]


def apply_release(root: Path, addons_dir: str, release: str) -> list[str]:
    """Set every addon to the release's version and name its pending scripts.

    Safe to run again: an addon already at the version with no ``next`` is left alone.
    Returns a line for each addon changed.
    """
    return set_versions(
        root,
        {
            addon_path(addons_dir, manifest.parent.name): release
            for manifest in installable_paths(root, addons_dir)
        },
    )


def set_versions(root: Path, releases: Mapping[str, str]) -> list[str]:
    """Set each addon of ``releases`` (its path -> its ``X.Y.Z``) to that version and
    name its pending scripts; a line for each addon changed."""
    # Every addon is checked before any is written: a refusal leaves the tree as it was.
    plan: list[tuple[Path, str, str, str | None]] = []
    for where, release in releases.items():
        manifest = root / where / "__manifest__.py"
        text = manifest.read_text(encoding="utf-8")
        new_text, folder = release_manifest(
            where, text, _folders(manifest.parent), release
        )
        plan.append((manifest, text, new_text, folder))
    changed: list[str] = []
    for manifest, text, new_text, folder in plan:
        addon = manifest.parent.name
        if folder:
            migrations = manifest.parent / "migrations"
            (migrations / PENDING).rename(migrations / folder)
        if new_text != text:
            manifest.write_text(new_text, encoding="utf-8")
        if new_text != text or folder:
            version = manifest_version(new_text, addon)
            moved = f", migrations/{PENDING} -> migrations/{folder}" if folder else ""
            changed.append(f"{addon}: {version}{moved}")
    return changed


def rehearse(root: Path, addons_dir: str) -> list[str]:
    """Make the working tree look like a release, for addons with pending scripts.

    The manifest version of each goes up by one patch and ``next`` takes that version, so
    ``odoo db upgrade`` runs the scripts. ``rehearse_undo`` puts both back. Run it on a
    throwaway database: its installed version stays raised.
    """
    state = root / REHEARSAL
    if state.exists():
        raise ConfigError(f"{REHEARSAL} exists: run `odoo-nix release rehearse --undo`")
    done: dict[str, dict[str, str]] = {}
    for manifest in installable_paths(root, addons_dir):
        addon = manifest.parent.name
        pending = manifest.parent / "migrations" / PENDING
        if not pending.is_dir() or not any(pending.glob("*.py")):
            continue
        text = manifest.read_text(encoding="utf-8")
        where = f"{addon_path(addons_dir, addon)}/__manifest__.py"
        old = manifest_version(text, where)
        series, (major, minor, patch) = split_odoo_version(old, where)
        new = f"{series}.{major}.{minor}.{patch + 1}"
        target = manifest.parent / "migrations" / new
        if target.exists():
            raise ConfigError(f"{target} exists already")
        pending.rename(target)
        manifest.write_text(set_manifest_version(text, new, where), encoding="utf-8")
        done[addon] = {"old": old, "new": new}
    if not done:
        return [f"no addon has scripts in migrations/{PENDING}/"]
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(done, indent=2) + "\n", encoding="utf-8")
    lines = [f"{addon}: {pair['old']} -> {pair['new']}" for addon, pair in done.items()]
    lines.append(
        "now run `odoo db upgrade <addons> <database>` on a throwaway database,"
    )
    lines.append("then `odoo-nix release rehearse --undo`.")
    return lines


def rehearse_undo(root: Path, addons_dir: str) -> list[str]:
    state = root / REHEARSAL
    if not state.exists():
        raise ConfigError(f"{REHEARSAL} does not exist: nothing to undo")
    done: dict[str, dict[str, str]] = json.loads(state.read_text(encoding="utf-8"))
    lines: list[str] = []
    for addon, pair in done.items():
        manifest = root / addons_dir / addon / "__manifest__.py"
        text = manifest.read_text(encoding="utf-8")
        where = f"{addon_path(addons_dir, addon)}/__manifest__.py"
        if manifest_version(text, where) != pair["new"]:
            raise ConfigError(f"{where} is not at {pair['new']}: undo it by hand")
        folder = manifest.parent / "migrations" / pair["new"]
        if not folder.is_dir():
            raise ConfigError(f"{folder} is gone: undo it by hand")
        folder.rename(manifest.parent / "migrations" / PENDING)
        manifest.write_text(
            set_manifest_version(text, pair["old"], where), encoding="utf-8"
        )
        lines.append(f"{addon}: back to {pair['old']} and migrations/{PENDING}/")
    state.unlink()
    return lines
