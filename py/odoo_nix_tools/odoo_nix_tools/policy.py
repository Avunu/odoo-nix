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
With ``releases.release-branch`` the release PR names migration folders too, so a pull
request to the series branch may add scripts in ``migrations/next/`` only, and only with
a title that makes a release (``_series_migrations``).
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from standards_core.ci import conventional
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
    ``series`` and ``production``; under ``production`` also release-please's own files,
    and there and under ``series`` with a release branch a migration folder named for a
    version."""
    from odoo_nix_tools import release

    release_pr = _release_please_pr(pr)
    if release_pr is not None and _branching(pr) == release.PRODUCTION:
        if release_pr or pr.base_ref != pr.rules.integration:
            return []
        return _hand_moved(pr, _PRODUCTION_WHY) + _production_files(pr)
    if release_pr is not None:
        if release_pr:
            return []
        out = _hand_moved(pr, _SERIES_WHY)
        if (
            release.series_release_branch(pr.rules.cfg, pr.rules.facts)
            and pr.base_ref == pr.rules.integration
        ):
            out += _series_migrations(pr)
        return out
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
    scripts = [s for s in _scripts(changed, root) if s.named]
    if scripts:
        base = base or _merge_base(pr)
        if base is None:
            return [
                *out,
                f"the base branch {pr.base_ref!r} is not fetched (fetch-depth: 0)",
            ]
        out.extend(_hand_named(s) for s in scripts if pr.show(base, s.path) is None)
    return out


@dataclass(frozen=True)
class _Script:
    """A changed file of an addon's ``migrations/<folder>/``."""

    path: str
    addon: str  # the addon's path
    folder: str

    @property
    def named(self) -> bool:
        """The folder is named for a version (``0.0.0`` runs on every upgrade)."""
        return self.folder != "0.0.0" and bool(addonversions.FOLDER.match(self.folder))


def _scripts(changed: Iterable[str], addons_dir: str) -> list[_Script]:
    depth = 0 if addons_dir in ("", ".") else len(addons_dir.split("/"))
    out = []
    for path in changed:
        parts = path.split("/")
        if len(parts) < depth + 4 or parts[depth + 1] != "migrations":
            continue
        addon = "/".join(parts[: depth + 1])
        if addon == addonversions.addon_path(addons_dir, parts[depth]):
            out.append(_Script(path, addon, parts[depth + 2]))
    return out


def _hand_named(script: _Script) -> str:
    return (
        f"{script.path}: a new script in a folder named for a version: put it in"
        f" {script.addon}/migrations/next/, and the release PR names the folder"
    )


def _series_migrations(pr: PrContext) -> list[str]:
    """New migration scripts the release PR would never name, under ``series`` with a
    release branch: one in a folder named for a version, and one in ``next`` that no
    release would take, because the title's type makes none or the addon is new (its
    first release is the version its manifest has). A new addon may bring folders named
    for a version, its history elsewhere."""
    root = str(pr.rules.facts.get("addons_root") or ".")
    scripts = [
        s
        for s in _scripts(pr.changed(), root)
        if s.named or s.folder == addonversions.PENDING
    ]
    if not scripts:
        return []
    base = _merge_base(pr)
    if base is None:
        return [f"the base branch {pr.base_ref!r} is not fetched (fetch-depth: 0)"]
    out = []
    releases = _makes_release(pr, base)
    for script in scripts:
        if pr.show(base, script.path) is not None:
            continue
        new_addon = not _installable_at(pr, base, script.addon)
        if script.named:
            if not new_addon:
                out.append(_hand_named(script))
        elif new_addon:
            out.append(
                f"{script.path}: {script.addon} is new here, and its first release is"
                " the version in its manifest, so no release would name this folder:"
                " leave the script out, or name the folder for that version"
            )
        elif not releases:
            out.append(
                f"{script.path}: a pull request titled {pr.title!r} makes no release, so"
                " the script would never get a version: use a type that makes one"
                " (`fix`, `feat`, `perf`)"
            )
    return out


def _installable_at(pr: PrContext, rev: str, addon: str) -> bool:
    """Whether ``rev`` has the addon, installable: release-please releases no other."""
    path = f"{addon}/{MANIFEST}"
    text = pr.show(rev, path)
    if text is None:
        return False
    try:
        return bool(manifests.literal(text, path).get("installable", True))
    except ValueError:
        return True


def _makes_release(pr: PrContext, base: str) -> bool:
    """Whether merging ``pr`` makes release-please release the addons it touches: by its
    title, which is the squashed commit's subject, or by a ``BREAKING CHANGE`` or
    ``Release-As`` footer in one of its commits, which are that commit's body."""
    from odoo_nix_tools import release

    title = conventional.parse(pr.title)
    if title and (title.breaking or releaseplease.makes_release(title.type)):
        return True
    log = repo.git(pr.root, "log", "--format=%b", f"{base}..{pr.head_sha}")
    return bool(release.RELEASE_FOOTER.search(log))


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
