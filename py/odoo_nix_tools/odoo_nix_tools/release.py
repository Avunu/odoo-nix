"""Version scheme, release tool and branching models (DESIGN.md §2.2).

``series``: each series branch (``18.0``, ``19.0``) is its own integration branch, the
way OCA works: pull requests go to the series they are for, and series are developed in
parallel. Releases are tags, cut by release-please on each series branch: its release PR
raises each changed addon's version and writes its ``CHANGELOG.md``; merging it tags
``<addon>-<series>.x.y.z`` and publishes a GitHub release carrying the addon's zip and
wheel (``odoo-nix release``, ``releaseplease.py``). No branch is moved, unless
``releases.release-branch`` is on: then the release PR also renames each released
addon's ``migrations/next`` to its version, and the CI App fast-forwards
``<series>-release`` (``18.0-release``) to the release, for projects to follow.

``production`` (a project): pull requests go to ``main``. release-please keeps one release
PR open there (the whole project is one release unit: ``version.txt``, ``CHANGELOG.md``,
tags ``vX.Y.Z``); that PR's branch gets every custom addon's manifest version
``<series>.X.Y.Z`` and its ``migrations/next`` renamed (``odoo-nix release versions``).
After a release the CI App commits the tag's tree, minus the ``leave-out`` addons and plus
the built front end, to the ``production`` branch (``odoo-nix release production build``).
No branch equals a tag, and nothing here moves one.

``develop+series``: pull requests go to ``develop``; after a merge the CI App bumps each
changed addon's version (``odoo-nix ci bump``: ``OdooSeries`` over the units
``ManifestTool`` reads) and fast-forwards the series branch ``.odoo-series`` names. A
project has no release branch. ``trunk``: one ``main``, no release flow.

Each addon is a release unit with its own ``<series>.x.y.z`` in its ``__manifest__.py``:
a breaking change (``type!:`` or a ``BREAKING CHANGE`` footer) raises ``x``, ``feat``
raises ``y``, ``fix`` and ``perf`` raise ``z``. Changes to an addon's tests, READMEs,
translations or description page alone never bump it (``EXEMPT``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from standards_core.common.report import ConfigError
from standards_core.product import Branching, ReleaseUnit
from standards_core.scaffold import globs

from odoo_nix_tools import manifests
from odoo_nix_tools.manifests import SERIES_VERSION

if TYPE_CHECKING:
    from standards_core.product import Facts, Level
    from standards_core.scaffold.context import NS

# An addon's own paths whose changes alone never bump it (relative to the addon).
EXEMPT = (
    "tests/**",
    "README.md",
    "README.rst",
    "readme/**",
    "i18n/**",
    "i18n_extra/**",
    "static/description/**",
)
_RELEASE_AS = re.compile(r"^Release-As:", re.IGNORECASE | re.MULTILINE)
# The footers that make release-please release whatever the commit's type is.
RELEASE_FOOTER = re.compile(r"^(?:BREAKING[ -]CHANGE|(?i:Release-As)):", re.MULTILINE)


def _series(cfg: Mapping[str, Any], facts: Facts) -> str:
    return str(facts.get("series") or cfg.get("series") or "")


class OdooSeries:
    """``odoo-series``: ``<series>.x.y.z`` per addon. ``major`` raises x, ``minor`` y and
    ``patch`` z, each resetting the parts after it: ``18.0.1.2.3`` + minor is
    ``18.0.1.3.0``. The series prefix never moves."""

    name = "odoo-series"

    def valid(self, version: str, cfg: Mapping[str, Any], facts: Facts) -> str | None:
        return manifests.version_problem(version, _series(cfg, facts))

    def bump(
        self, version: str, level: Level, cfg: Mapping[str, Any], facts: Facts
    ) -> str:
        m = SERIES_VERSION.match(version)
        if m is None:
            raise ConfigError(f"version {version} is not <series>.x.y.z")
        x, y, z = int(m["x"]), int(m["y"]), int(m["z"])
        if level == "major":
            x, y, z = x + 1, 0, 0
        elif level == "minor":
            y, z = y + 1, 0
        else:
            z += 1
        return f"{m['series']}.{x}.{y}.{z}"

    def message_problems(
        self, text: str, cfg: Mapping[str, Any], facts: Facts
    ) -> list[str]:
        # release-please honours Release-As; only the post-merge bump has no use for it.
        if (cfg.get("releases") or {}).get("branching") in (SERIES, PRODUCTION):
            return []
        if _RELEASE_AS.search(text):
            return [
                (
                    "Release-As has no meaning here: each addon's version moves in"
                    " `ci bump`, from the commits that touch it"
                )
            ]
        return []

    def tag_problem(self, tag: str, cfg: Mapping[str, Any], facts: Facts) -> str | None:
        # Only series with a release branch moves a branch to a tag, and only to a tag of
        # its own series: under the other flows no branch follows one.
        if not tag:
            return None
        if not series_release_branch(cfg, facts):
            return "odoo-series releases make no tags"
        series = _series(cfg, facts)
        if parse_tag(tag, series) is None:
            return f"it is no <addon>-{series}.x.y.z tag"
        return None


class ManifestTool:
    """The release units of an Odoo checkout: one per installable addon, its version in
    its ``__manifest__.py``."""

    name = "odoo-manifest"
    commit_subject = "chore(release): bump {units}"

    def units(self, root: Path, ctx: NS) -> list[ReleaseUnit]:
        addons = ctx["discover"].get("addons", [])
        return [
            ReleaseUnit(a["name"], f"{a['path']}/", f"{a['path']}/__manifest__.py")
            for a in sorted(addons, key=lambda a: a["name"])
            if a.get("installable")
        ]

    def read_version(self, text: str, unit: ReleaseUnit) -> str | None:
        try:
            version = manifests.literal(text, unit.version_file).get("version")
        except ValueError:
            return None
        return version if isinstance(version, str) else None

    def write_version(self, text: str, unit: ReleaseUnit, version: str) -> str:
        return manifests.replace_version(text, version, unit.version_file)

    def exempt(self, unit: ReleaseUnit, path: str) -> bool:
        return globs.match_any(EXEMPT, path.removeprefix(unit.path))


# The branching whose releases are release-please's tags (module docstring).
SERIES = "series"
# The branching of a project whose releases are release-please's tags on ``main`` and one
# derived commit per release on the ``production`` branch (module docstring).
# It is also the name of the derived branch, which is fixed so that the release
# ruleset's pattern is too.
PRODUCTION = "production"
# release-please's tag is `<component><separator><x.y.z>`: with the component
# `<addon>-<series>` and the separator ".", it reads `<addon>-<series>.x.y.z`, the addon's
# full Odoo version, and release-please still parses it back (its tag pattern takes the
# longest component that leaves an x.y.z).
TAG_SEPARATOR = "."


def component(addon: str, series: str) -> str:
    """release-please's component of ``addon`` on ``series``: ``web_x-18.0``."""
    return f"{addon}-{series}"


def tag(addon: str, version: str) -> str:
    """The release tag of ``addon`` at its full manifest ``version``:
    ``web_x-18.0.1.2.3``."""
    return f"{addon}-{version}"


def parse_tag(name: str, series: str) -> tuple[str, str] | None:
    """``(addon, x.y.z)`` of a release tag of ``series``, None for any other name."""
    addon, _, version = name.rpartition("-")
    found = SERIES_VERSION.match(version)
    if not addon or found is None or found["series"] != series:
        return None
    return addon, f"{found['x']}.{found['y']}.{found['z']}"


# The release branch of a series is `<series><suffix>`: 18.0-release. The integration
# ruleset's `*.0` does not match it, so it has a ruleset of its own.
RELEASE_SUFFIX = "-release"


def series_release_branch(cfg: Mapping[str, Any], facts: Mapping[str, Any]) -> str:
    """The branch a ``series`` release moves (``18.0-release``), "" unless the addon
    repository turned ``releases.release-branch`` on."""
    releases = cfg.get("releases") or {}
    series = _series(cfg, facts)
    if (
        releases.get("branching") != SERIES
        or not releases.get("release-branch")
        or facts.get("shape") != "addons"
        or not series
    ):
        return ""
    return f"{series}{RELEASE_SUFFIX}"


def rp_branch(integration: str) -> str:
    """The head branch of release-please's release PR on ``integration``: an addon
    repository's series branch, or a project's ``main``."""
    return f"release-please--branches--{integration}"


BRANCHING = MappingProxyType(
    {
        "develop+series": Branching(
            name="develop+series",
            flow="post-merge-bump",
            integration=lambda cfg: "develop",
            release_branch=lambda cfg, facts: (
                str(facts.get("series") or "") if facts.get("shape") == "addons" else ""
            ),
            # Narrowed to the checkout's own series by hooks.repo_policy_values (O8).
            release_pattern="refs/heads/*.0",
            release_label="*.0",
            tags=False,
        ),
        SERIES: Branching(
            name=SERIES,
            # release-please tags. "none", not the core's "tags", with a release branch
            # too: the core's audit of that flow (A2, A11) looks for one `v*` tag for the
            # whole repository, and an addon repository has one per addon.
            flow="none",
            # discover.derive sets the series; a checkout without one has no default.
            integration=lambda cfg: str(cfg.get("series") or ""),
            release_branch=series_release_branch,
            # Every series' release branch, as the integration ruleset covers `*.0`. It
            # is applied only where there is a release branch.
            release_pattern=f"refs/heads/*.0{RELEASE_SUFFIX}",
            release_label=f"*.0{RELEASE_SUFFIX}",
            # The tags ruleset (`<addon>-<series>.x.y.z` tags: fleet.repo_policy_values).
            tags=True,
        ),
        PRODUCTION: Branching(
            name=PRODUCTION,
            # Nothing the core moves: the release workflow writes the derived commit.
            flow="none",
            integration=lambda cfg: "main",
            release_branch=lambda cfg, facts: PRODUCTION,
            # The ruleset that lets only the release automation write the branch.
            release_pattern=f"refs/heads/{PRODUCTION}",
            release_label=PRODUCTION,
        ),
        "trunk": Branching(
            name="trunk",
            flow="none",
            integration=lambda cfg: "main",
            release_branch=lambda cfg, facts: "",
        ),
    }
)


def leave_out_paths(cfg: Mapping[str, Any], facts: Mapping[str, Any]) -> list[str]:
    """The paths of ``releases.leave-out``'s addons, sorted; ConfigError for a name that
    is no addon of the checkout."""
    names = (cfg.get("releases") or {}).get("leave-out") or []
    by_name = {str(a["name"]): str(a["path"]) for a in facts.get("addons", [])}
    unknown = sorted(set(names) - set(by_name))
    if unknown:
        raise ConfigError(unknown_addons("leave-out", unknown))
    return sorted(by_name[n] for n in set(names))


def unknown_addons(key: str, names: Iterable[str]) -> str:
    """The message for ``releases.<key>`` naming addons the checkout does not have (the
    preflight, ``leave_out_paths`` and ``production check`` all say it this way)."""
    return (
        f"releases.{key} names {', '.join(sorted(names))}, which no addon of this"
        " repository is"
    )


def left_out_builds(names: Iterable[str]) -> str:
    """The message for ``releases.build`` naming addons ``releases.leave-out`` takes out
    of production: there is nothing to build into them."""
    return (
        f"releases.build names {', '.join(sorted(names))}, which releases.leave-out"
        " leaves out of production"
    )
