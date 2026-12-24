"""``odoo-nix release sync|check|unreleased|package`` (DESIGN.md §2.2, ``releaseplease.py``):
the steps of the ``series`` release flow that release-please cannot take.

``sync``: write each addon's version from ``.release-please-manifest.json`` into its
``__manifest__.py`` (the release workflow runs it on release-please's PR branch, then
commits and pushes what changed). Prints the manifests it changed. With
``releases.release-branch`` on, it also renames each released addon's ``migrations/next``
to the version.

``check [TAG ...]`` (``releases.release-branch``): whether ``<series>-release`` may move to
the checkout, the commit the release tags name: each released addon is at its tag's
version, and no addon has scripts in ``migrations/next``. If not, how to recover.

``unreleased``: each installable addon that has no release on this series yet, as JSON
(``[{"path", "tag"}]``), from the tags the clone has (fetch them first). The release
workflow gives each one a first release at the series head before release-please runs.

``package``: ``<addon>-<version>.zip`` and the addon's whool wheel, in ``--out`` (default
``dist``): the tracked files plus what ``releases.build`` builds (``npm ci`` and ``npm
run build`` in the directory it names for the addon). Name addons by name or path, or
``--all``.

The ``production`` branching (a project; ``production.py``, ``addonversions.py``):

``versions --release X.Y.Z``: set every addon's manifest version to ``<series>.X.Y.Z`` and
rename ``migrations/next`` to that version (the release workflow runs it on release-please's
PR branch, then commits and pushes).

``overlay --out DIR``: run each ``releases.build`` front-end build and copy what it wrote
under the addon's ``static/`` to DIR, at repository-relative paths.

``production check [--release X.Y.Z]``: the production settings and the addons agree; with
a release, every addon is at its version and ``next`` is empty. ``production build
--source REV --version X.Y.Z [--parent REV] [--overlay DIR] [--allow-rollback]
[--repair]``: print the sha of production's commit for that release (git objects only;
nothing moves). A release the parent already carries gives the parent; ``--repair`` makes
a new commit anyway, ``--allow-rollback`` builds one older than the parent's.

``rehearse [--undo]``: make the working tree look like a release, to try
``migrations/next``. An addon repository with ``releases.release-branch`` has it too.

Exit 0, 1 when ``sync --check`` finds a version to write (or ``check`` or ``production
check`` a problem), 2 for the configuration, 3 for the environment.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from standards_core.commands import Command, help_text
from standards_core.common import repo
from standards_core.common.report import CLEAN, DRIFT, ConfigError

from odoo_nix_tools import addonversions, production, release, releaseplease
from odoo_nix_tools.commands import common

if TYPE_CHECKING:
    from standards_core.common.repoconfig import RepoConfig
    from standards_core.product import Product


def _installable(rc: RepoConfig) -> list[Mapping[str, Any]]:
    return [a for a in rc.facts.get("addons", []) if a.get("installable")]


def _series(rc: RepoConfig) -> str:
    series = str(rc.facts.get("series") or "")
    if not series:
        raise ConfigError("this checkout has no series (.odoo-series)")
    return series


def _require_addons(rc: RepoConfig) -> None:
    if rc.facts.get("shape") != "addons":
        raise ConfigError("odoo-nix release works in an addon repository")


def _sync(rc: RepoConfig, args: argparse.Namespace) -> int:
    root = Path(rc.root)
    if args.check:
        # Compare without writing: sync into a scratch copy of the manifests.
        wanted = json.loads((root / releaseplease.MANIFEST_FILE).read_text())
        stale = []
        for addon in _installable(rc):
            xyz = wanted.get(str(addon["path"]))
            if isinstance(xyz, str) and addon.get("version") != f"{_series(rc)}.{xyz}":
                stale.append(f"{addon['path']}/__manifest__.py")
        for path in stale:
            print(path)
        return DRIFT if stale else CLEAN
    for line in releaseplease.sync(
        root, _installable(rc), _series(rc), migrations=bool(_release_branch(rc))
    ):
        print(line)
    return CLEAN


def _release_branch(rc: RepoConfig) -> str:
    """``<series>-release`` in an addon repository that has it on, else ""."""
    return release.series_release_branch(rc.cfg, rc.facts)


def _check(rc: RepoConfig, args: argparse.Namespace) -> int:
    branch = _release_branch(rc)
    if not branch:
        raise ConfigError(_NO_RELEASE_BRANCH)
    found = releaseplease.branch_problems(
        Path(rc.root), _installable(rc), _series(rc), args.tags
    )
    if not found:
        print(f"{branch}: ok")
        return CLEAN
    for line in (*found, releaseplease.branch_recovery(branch)):
        print(line, file=sys.stderr)
    return DRIFT


def _unreleased(rc: RepoConfig, args: argparse.Namespace) -> int:
    tags = repo.git(Path(rc.root), "tag", "--list").split()
    found = releaseplease.unreleased(_installable(rc), _series(rc), tags)
    print(json.dumps([{"path": p, "tag": t} for p, t in found]))
    return CLEAN


def _pick(rc: RepoConfig, names: list[str], every: bool) -> list[Mapping[str, Any]]:
    addons = _installable(rc)
    if every:
        if names:
            raise ConfigError("name addons or pass --all, not both")
        return addons
    if not names:
        raise ConfigError("name the addons to package, or pass --all")
    by_key = {str(a["name"]): a for a in addons} | {str(a["path"]): a for a in addons}
    missing = [n for n in names if n.rstrip("/") not in by_key]
    if missing:
        raise ConfigError(f"no installable addon named {', '.join(missing)}")
    return [by_key[n.rstrip("/")] for n in names]


def _package(rc: RepoConfig, args: argparse.Namespace) -> int:
    root = Path(rc.root)
    builds = dict((rc.cfg.get("releases") or {}).get("build") or {})
    names = {str(a["name"]) for a in _installable(rc)}
    unknown = sorted(set(builds) - names)
    if unknown:
        raise ConfigError(
            f"releases.build names {', '.join(unknown)}, which no installable addon is"
        )
    out = Path(args.out)
    if not out.is_absolute():
        out = Path.cwd() / out
    pyproject_build = ""
    if not args.no_wheel:
        linked = root / common.TOOLS_BIN / "pyproject-build"
        if linked.is_file() and os.access(linked, os.X_OK):
            pyproject_build = str(linked)
    for addon in _pick(rc, args.addons, args.all):
        built = releaseplease.package(
            root,
            addon,
            out,
            build_dir="" if args.no_build else str(builds.get(addon["name"], "")),
            wheel=not args.no_wheel,
            pyproject_build=pyproject_build,
        )
        print(built.zip)
        if built.wheel is not None:
            print(built.wheel)
    return CLEAN


_NO_RELEASE_BRANCH = (
    f'this step needs an addon repository with releases.branching = "{release.SERIES}"'
    " and releases.release-branch = true"
)


def _require_pending(rc: RepoConfig) -> None:
    """``rehearse`` works where a release names ``migrations/next``: a project under
    ``production``, or an addon repository with a release branch."""
    if rc.facts.get("shape") != "addons":
        _require_production(rc)
    elif not _release_branch(rc):
        raise ConfigError(_NO_RELEASE_BRANCH)


def _require_production(rc: RepoConfig) -> None:
    branching = (rc.cfg.get("releases") or {}).get("branching")
    shape = rc.facts.get("shape")
    if shape != "project" or branching != release.PRODUCTION:
        raise ConfigError(
            f'this step needs a project with releases.branching = "{release.PRODUCTION}"'
            f" (this is {shape} with {branching or 'no branching'})"
        )
    if not rc.modules.get("releases"):
        raise ConfigError("the releases module is off: set releases.enable = true")


def _settings(rc: RepoConfig) -> production.Settings:
    return production.settings(
        str(rc.facts.get("addons_root") or "custom"), rc.cfg.get("releases")
    )


def _versions(rc: RepoConfig, args: argparse.Namespace) -> int:
    conf = _settings(rc)
    lines = addonversions.apply_release(Path(rc.root), conf.addons_dir, args.release)
    for line in lines or ["every addon is already at it"]:
        print(line)
    return CLEAN


def _overlay(rc: RepoConfig, args: argparse.Namespace) -> int:
    conf = _settings(rc)
    addons = {str(a["name"]): str(a["path"]) for a in rc.facts.get("addons", [])}
    out = Path(args.out)
    if not out.is_absolute():
        out = Path.cwd() / out
    for rel in production.overlay(
        Path(rc.root), addons, conf, out, build=not args.no_build
    ):
        print(rel)
    return CLEAN


def _production(rc: RepoConfig, args: argparse.Namespace) -> int:
    conf = _settings(rc)
    root = Path(rc.root)
    if args.production_step == "check":
        found = production.check(
            root,
            conf,
            args.release,
            str(rc.facts.get("config_file") or "pyproject.toml"),
        )
        for line in found:
            print(line, file=sys.stderr)
        if not found:
            print("production: ok")
        return DRIFT if found else CLEAN
    print(
        production.build(
            root,
            conf,
            source=args.source,
            version=args.version,
            parent=args.parent,
            overlay_dir=Path(args.overlay) if args.overlay else None,
            config_file=str(rc.facts.get("config_file") or "pyproject.toml"),
            allow_rollback=args.allow_rollback,
            repair=args.repair,
        )
    )
    return CLEAN


def _rehearse(rc: RepoConfig, args: argparse.Namespace) -> int:
    conf = _settings(rc)
    step = addonversions.rehearse_undo if args.undo else addonversions.rehearse
    for line in step(Path(rc.root), conf.addons_dir):
        print(line)
    return CLEAN


# The steps of the production branching, which a project runs.
PRODUCTION_STEPS = {
    "versions": _versions,
    "overlay": _overlay,
    "production": _production,
}
# The steps of the series branching, which an addon repository runs.
SERIES_STEPS = {
    "sync": _sync,
    "check": _check,
    "unreleased": _unreleased,
    "package": _package,
}


def run(args: argparse.Namespace) -> int:
    product: Product = args.product
    rc = common.load(product)
    if args.step in PRODUCTION_STEPS:
        _require_production(rc)
        return PRODUCTION_STEPS[args.step](rc, args)
    if args.step == "rehearse":
        _require_pending(rc)
        return _rehearse(rc, args)
    _require_addons(rc)
    return SERIES_STEPS[args.step](rc, args)


def register(sub: argparse._SubParsersAction, product: Product) -> None:
    p = sub.add_parser(
        "release",
        help="the release flows' steps: sync, check, unreleased, package (series);"
        " versions, overlay, production (production); rehearse (both)",
        description=help_text(product, "release", __doc__ or ""),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    steps = p.add_subparsers(dest="step", required=True, metavar="STEP")
    s = steps.add_parser(
        "sync",
        help="write .release-please-manifest.json's versions into the manifests",
    )
    s.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 listing each manifest whose version differs",
    )
    h = steps.add_parser(
        "check",
        help="whether <series>-release may move here: no migrations/next is left",
    )
    h.add_argument(
        "tags", nargs="*", metavar="TAG", help="the release tags on this commit"
    )
    steps.add_parser(
        "unreleased",
        help="the addons with no release on this series yet, as JSON",
    )
    k = steps.add_parser("package", help="build each addon's zip and wheel into --out")
    k.add_argument("addons", nargs="*", metavar="ADDON", help="addon names or paths")
    k.add_argument("--all", action="store_true", help="every installable addon")
    k.add_argument("--out", default="dist", help="the output directory (dist)")
    k.add_argument(
        "--no-wheel", action="store_true", help="the zip only, no whool wheel"
    )
    k.add_argument(
        "--no-build",
        action="store_true",
        help="skip releases.build's front-end builds (package what is on disk)",
    )
    v = steps.add_parser(
        "versions",
        help="set every addon's version to <series>.X.Y.Z and name migrations/next",
    )
    v.add_argument("--release", required=True, metavar="X.Y.Z", help="the release")
    o = steps.add_parser(
        "overlay", help="run the front-end builds and copy their output to --out"
    )
    o.add_argument("--out", required=True, help="the directory to copy to")
    o.add_argument(
        "--no-build",
        action="store_true",
        help="skip releases.build's front-end builds (copy what is on disk)",
    )
    prod = steps.add_parser(
        "production", help="check the production settings; build production's commit"
    )
    ps = prod.add_subparsers(dest="production_step", required=True, metavar="STEP")
    c = ps.add_parser("check", help="the settings and the addons agree")
    c.add_argument(
        "--release", metavar="X.Y.Z", help="also: every addon is at this release"
    )
    b = ps.add_parser("build", help="print the sha of production's commit")
    b.add_argument("--source", required=True, help="the release's tag or commit")
    b.add_argument("--version", required=True, metavar="X.Y.Z", help="the release")
    b.add_argument("--parent", help="production's current commit; none for its first")
    b.add_argument(
        "--overlay", help="a directory of built files (odoo-nix release overlay)"
    )
    b.add_argument(
        "--allow-rollback",
        action="store_true",
        help="build a release older than the one on production",
    )
    b.add_argument(
        "--repair",
        action="store_true",
        help="build a new commit for a release production already has",
    )
    r = steps.add_parser(
        "rehearse", help="make the working tree look like a release, to try next/"
    )
    r.add_argument("--undo", action="store_true", help="put the tree back")
    p.set_defaults(func=run)


RELEASE = Command("release", register)
