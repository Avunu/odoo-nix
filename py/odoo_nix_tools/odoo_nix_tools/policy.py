"""odoo-nix's part of ``odoo-nix policy`` (core DESIGN.md §6.2; DESIGN.md §2.1, §3.1).

``committed_argv``: the checkout's own ``committed``, ``tools/.bin/committed`` (the dev
shell links ``tools/.bin`` to the engine's Nix tools, DESIGN.md §5.2), else the one on
``PATH`` (CI's pr-policy installs it from the locked engine).

``pr_checks``: under a ``post-merge-bump`` branching (``develop+series``) the CI App
bumps each addon's version after the merge (``ci bump``), so a pull request to the
integration branch that moves a version by hand would be bumped twice (or skipped, with a
notice): it is refused, naming the manifest. Under ``series`` versions move in
release-please's release PR only (its head is ``release-please--branches--<series>``,
where ``odoo-nix release sync`` writes them), so the same hand edit is refused in every
other pull request: release-please would release from the old version and overwrite it.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from standards_core.common import repo
from standards_core.common.report import EnvError

from odoo_nix_tools import addonversions, manifests, releaseplease

if TYPE_CHECKING:
    from standards_core.commands.policy import PrContext

COMMITTED_LINK = "tools/.bin/committed"
MANIFEST = "__manifest__.py"


def committed_argv(root: Path) -> list[str]:
    """``committed`` from ``tools/.bin`` when the dev shell linked it, else ``PATH``'s."""
    linked = Path(root) / COMMITTED_LINK
    if linked.is_file() and os.access(linked, os.X_OK):
        return [str(linked)]
    return ["committed"]


def _version(text: str | None, path: str) -> str | None:
    if text is None:
        return None
    try:
        version = manifests.literal(text, path).get("version")
    except ValueError:
        return None
    return version if isinstance(version, str) else None


def _merge_base(pr: PrContext) -> str | None:
    for ref in (f"origin/{pr.base_ref}", pr.base_ref):
        try:
            return repo.git(pr.root, "merge-base", ref, pr.head_sha).strip()
        except EnvError:
            continue
    return None


def _branching(pr: PrContext) -> str:
    if pr.rules.scheme is None:  # releases off
        return ""
    return str((pr.rules.cfg.get("releases") or {}).get("branching", ""))


def _post_merge_bump(pr: PrContext) -> bool:
    from odoo_nix_tools.release import BRANCHING

    branching = BRANCHING.get(_branching(pr))
    return branching is not None and branching.flow == "post-merge-bump"


def _release_please_pr(pr: PrContext) -> bool | None:
    """``None`` outside the ``series`` and ``production`` branchings, else whether ``pr``
    is release-please's release PR (on its series, or on the project's integration
    branch)."""
    from odoo_nix_tools import release

    if _branching(pr) == release.PRODUCTION:
        return pr.head_ref == release.rp_branch(pr.rules.integration)
    if _branching(pr) != release.SERIES:
        return None
    series = str(pr.rules.facts.get("series") or pr.rules.cfg.get("series") or "")
    return pr.head_ref == release.rp_branch(series)


def pr_checks(pr: PrContext) -> list[str]:
    """A version moved by hand in a pull request to the integration branch, under a
    ``post-merge-bump`` branching, or outside release-please's release PR under
    ``series`` and ``production``; under ``production`` also release-please's own files
    and a migration folder named for a version."""
    from odoo_nix_tools import release

    release_pr = _release_please_pr(pr)
    if release_pr is not None and _branching(pr) == release.PRODUCTION:
        if release_pr or pr.base_ref != pr.rules.integration:
            return []
        return _hand_moved(pr, _PRODUCTION_WHY) + _production_files(pr)
    if release_pr is not None:
        return [] if release_pr else _hand_moved(pr, _SERIES_WHY)
    if not _post_merge_bump(pr) or pr.base_ref != pr.rules.integration:
        return []
    return _hand_moved(pr, _BUMP_WHY.format(branching=_branching(pr)))


_BUMP_WHY = (
    "under {branching} the release bumps it after the merge, from the conventional"
    " commits that touch the addon"
)
_SERIES_WHY = (
    "under series release-please's release PR moves it, from the conventional commits"
    " that touch the addon (use a `Release-As: x.y.z` footer to choose the version)"
)


_PRODUCTION_WHY = (
    "under production release-please's release PR sets every addon's version when it"
    " releases the project (`odoo-nix release versions`; use a `Release-As: x.y.z`"
    " footer to choose the version)"
)
# release-please's own files, at the root.
RELEASE_FILES = (
    releaseplease.VERSION_FILE,
    "CHANGELOG.md",
    releaseplease.MANIFEST_FILE,
)


def _production_files(pr: PrContext) -> list[str]:
    """Release-please's files edited by hand, and a script added to a migration folder
    named for a version: the release PR names it from ``migrations/next/``. The pull
    request that adopts the branching adds release-please's files (`odoo-init --sync`
    writes the manifest), so they are refused only once the base branch has them."""
    out = []
    root = str(pr.rules.facts.get("addons_root") or "custom")
    changed = pr.changed()
    base = None
    if any(path in RELEASE_FILES for path in changed):
        base = _merge_base(pr)
        if base is None:
            return [f"the base branch {pr.base_ref!r} is not fetched (fetch-depth: 0)"]
        if _adopted(pr, base):
            out.extend(
                f"{path}: release-please writes it in the release PR, not by hand"
                for path in changed
                if path in RELEASE_FILES
            )
    for path in changed:
        parts = path.split("/")
        if (
            len(parts) < 5
            or parts[0] != root
            or parts[2] != "migrations"
            or parts[3] == "0.0.0"
            or not addonversions.FOLDER.match(parts[3])
        ):
            continue
        base = base or _merge_base(pr)
        if base is None:
            return [
                *out,
                f"the base branch {pr.base_ref!r} is not fetched (fetch-depth: 0)",
            ]
        if pr.show(base, path) is None:
            out.append(
                f"{path}: a new script in a folder named for a version: put it in"
                f" {'/'.join(parts[:3])}/next/, and the release PR names the folder"
            )
    return out


def _adopted(pr: PrContext, base: str) -> bool:
    """Whether the base branch already releases through release-please: it holds its
    version file or its manifest."""
    return any(
        pr.show(base, path) is not None
        for path in (releaseplease.VERSION_FILE, releaseplease.MANIFEST_FILE)
    )


def _hand_moved(pr: PrContext, why: str) -> list[str]:
    manifests_changed = [
        p for p in pr.changed() if p == MANIFEST or p.endswith("/" + MANIFEST)
    ]
    if not manifests_changed:
        return []
    base = _merge_base(pr)
    if base is None:
        return [f"the base branch {pr.base_ref!r} is not fetched (fetch-depth: 0)"]
    out = []
    for path in manifests_changed:
        old = _version(pr.show(base, path), path)
        new = _version(pr.show(pr.head_sha, path), path)
        if old is not None and new is not None and old != new:
            out.append(
                f"{path}: version moved by hand ({old} → {new}): {why}; keep {old}"
            )
    return out
