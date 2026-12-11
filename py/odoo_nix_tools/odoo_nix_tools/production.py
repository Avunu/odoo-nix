"""The ``production`` branching's release branch: made from a release of the integration
branch (DESIGN.md §2.2, ``addonversions.py``, ``releaseplease.py``).

A project releases with release-please on its integration branch (one package, ``.``;
the tag is ``vX.Y.Z``). The ``production`` branch gets one commit per release, made from
the tag's tree:

- the addons ``releases.leave-out`` names are taken out of the addons directory, and
  their lines out of ``modules.txt`` when the project has one;
- the front end ``releases.build`` builds, which the integration branch does not track
  (``<addon>/static/dist``), is added from an overlay directory;
- its parent is production's previous commit, so production's history is its releases.

``build`` works on git objects only, through a scratch index: the working tree, the index
and every branch stay as they are. The caller pushes the printed sha to
``refs/heads/production``. The release is what its tag was: ``leave-out`` is read from
the tag's own ``pyproject.toml``, not from the checkout's.

``overlay`` makes the directory ``build`` takes: it runs each ``releases.build`` front-end
build and copies the files it wrote under the addon's ``static/`` (untracked ones) to
that directory at their repository-relative paths. Nothing else is copied, and ``build``
refuses anything else, and anything that would replace a tracked file.
"""

from __future__ import annotations

import ast
import os
import tempfile
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from subprocess import CalledProcessError, run

from standards_core.common import repo
from standards_core.common.report import ConfigError, EnvError

from odoo_nix_tools import addonversions, releaseplease

BRANCH = "production"
MODULES_FILE = "modules.txt"
VERSION_FILE = "version.txt"
# What a front-end build may add to production: files under <addon>/static/.
OVERLAY_DIR = "static"


@dataclass(frozen=True)
class Settings:
    """What the checkout says about its production branch."""

    addons_dir: str  # the addons directory, ``custom``
    leave_out: tuple[str, ...] = ()
    builds: Mapping[str, str] | None = None  # releases.build: addon -> directory

    @property
    def built(self) -> tuple[str, ...]:
        return tuple(sorted(self.builds or {}))


def settings(addons_dir: str, releases: Mapping[str, object] | None) -> Settings:
    """``Settings`` from the resolved ``[releases]`` table."""
    table = releases or {}
    leave = table.get("leave-out") or []
    if not isinstance(leave, list) or not all(isinstance(n, str) for n in leave):
        raise ConfigError("releases.leave-out must be a list of addon names")
    builds = table.get("build") or {}
    if not isinstance(builds, Mapping):
        raise ConfigError("releases.build must map addon names to directories")
    return Settings(addons_dir, tuple(leave), dict(builds))


def leave_out_of(pyproject: str, where: str = "pyproject.toml") -> tuple[str, ...]:
    """``[tool.odoo-nix.releases] leave-out`` of a ``pyproject.toml`` text (a release's
    own, read from its tag)."""
    try:
        data = tomllib.loads(pyproject)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{where}: {e}") from e
    releases = ((data.get("tool") or {}).get("odoo-nix") or {}).get("releases") or {}
    return settings("", releases).leave_out


# --- reading the checkout ------------------------------------------------------------


def custom_addons(root: Path, addons_dir: str) -> dict[str, list[str]]:
    """``{addon: its manifest's depends}`` for every addon directly under
    ``addons_dir``."""
    found: dict[str, list[str]] = {}
    for manifest in addonversions.manifest_paths(root, addons_dir):
        try:
            data = ast.literal_eval(manifest.read_text(encoding="utf-8"))
        except (SyntaxError, ValueError):
            data = None
        depends = data.get("depends", []) if isinstance(data, dict) else []
        found[manifest.parent.name] = [str(name) for name in depends]
    return found


def problems(root: Path, conf: Settings) -> list[str]:
    """What is wrong with the production settings and the addons they apply to."""
    addons = custom_addons(root, conf.addons_dir)
    found: list[str] = []
    for name in conf.leave_out:
        if name not in addons:
            found.append(
                f"releases.leave-out: addon {name} is not in {conf.addons_dir}/"
            )
    for name, depends in addons.items():
        if name in conf.leave_out:
            continue
        found.extend(
            f"releases.leave-out: {name} needs {dependency}, "
            "which production would not have"
            for dependency in depends
            if dependency in conf.leave_out
        )
    for name in conf.built:
        if name not in addons:
            found.append(f"releases.build: addon {name} is not in {conf.addons_dir}/")
        elif name in conf.leave_out:
            found.append(
                f"releases.build: {name} is left out of production: nothing to build"
            )
    found.extend(addonversions.folder_problems(root, conf.addons_dir))
    return found


def check(root: Path, conf: Settings, release: str | None = None) -> list[str]:
    """``problems``, and with ``release``, ``addonversions.release_problems``."""
    found = problems(root, conf)
    if release:
        found += addonversions.release_problems(root, conf.addons_dir, release)
    return found


# --- overlay -------------------------------------------------------------------------


def overlay(
    root: Path,
    addons: Mapping[str, str],
    conf: Settings,
    out: Path,
    *,
    build: bool = True,
) -> list[str]:
    """Run each ``releases.build`` front-end build (unless ``build`` is false) and copy
    the untracked files under the addon's ``static/`` to ``out`` at their repository-
    relative paths; those paths. ``addons`` maps an addon's name to its path."""
    copied: list[str] = []
    out.mkdir(parents=True, exist_ok=True)
    for name in conf.built:
        path = addons.get(name)
        if path is None:
            raise ConfigError(f"releases.build names {name}, which is no addon here")
        assert conf.builds is not None
        if build:
            releaseplease.build_frontend(root, path, str(conf.builds[name]))
        tracked = set(repo.git(root, "ls-files", "-z", "--", path).split("\0"))
        prefix = f"{path}/{OVERLAY_DIR}/"
        mine = [
            rel
            for rel in releaseplease.files(root, path, built=True)
            if rel.startswith(prefix) and rel not in tracked
        ]
        if not mine:
            raise ConfigError(f"the build of {name} wrote nothing under {prefix}")
        for rel in mine:
            source = root / rel
            if source.is_symlink():
                raise ConfigError(f"{rel} is a symbolic link: refusing to ship it")
            target = out / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            target.chmod(0o755 if os.access(source, os.X_OK) else 0o644)
            copied.append(rel)
    return sorted(copied)


def overlay_files(directory: Path, conf: Settings) -> list[tuple[str, Path]]:
    """Every file of an overlay directory with its repository-relative path; refuses
    links and any path outside ``<addons dir>/<built addon>/static/``."""
    if not directory.is_dir():
        raise ConfigError(f"--overlay {directory} is not a directory")
    allowed = tuple(f"{conf.addons_dir}/{name}/{OVERLAY_DIR}/" for name in conf.built)
    found: list[tuple[str, Path]] = []
    for base, dirs, files in os.walk(directory, followlinks=False):
        here = Path(base)
        for name in (*dirs, *files):
            if (here / name).is_symlink():
                raise ConfigError(f"--overlay: {here / name} is a symbolic link")
        for name in files:
            file = here / name
            rel = PurePosixPath(file.relative_to(directory).as_posix())
            if ".." in rel.parts or not str(rel).startswith(allowed):
                where = ", ".join(allowed) or "nothing (releases.build is empty)"
                raise ConfigError(
                    f"--overlay: {rel} is not under what releases.build may add: {where}"
                )
            found.append((str(rel), file))
    return sorted(found)


# --- build ---------------------------------------------------------------------------


def _git(
    root: Path,
    *args: str,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
) -> str:
    try:
        done = run(
            ["git", "-C", str(root), *args],
            env=dict(env) if env is not None else None,
            input=stdin,
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError as e:
        raise EnvError("git is not on PATH") from e
    except CalledProcessError as e:
        raise EnvError(f"git {' '.join(args)} failed:\n{e.stderr}") from e
    return done.stdout.strip()


def _has(root: Path, rev: str, path: str) -> bool:
    return bool(_git(root, "ls-tree", "--name-only", rev, "--", path))


def _refuse_rollback(root: Path, parent_sha: str, version: str) -> None:
    """A release older than the one on production would put production back."""
    if not _has(root, parent_sha, VERSION_FILE):
        return
    shipped = _git(root, "show", f"{parent_sha}:{VERSION_FILE}")
    if addonversions.release_triplet(shipped) > addonversions.release_triplet(version):
        raise ConfigError(
            f"production is at {shipped}, above release {version}: building it would "
            "roll production back (--allow-rollback does it on purpose)"
        )


def build(
    root: Path,
    conf: Settings,
    *,
    source: str,
    version: str,
    parent: str | None = None,
    overlay_dir: Path | None = None,
    config_file: str = "pyproject.toml",
    allow_rollback: bool = False,
) -> str:
    """The sha of production's commit for ``source`` (a tag or commit): the tree of
    ``source`` less the addons its own ``config_file`` leaves out, plus ``overlay_dir``,
    on top of ``parent``. Prints and moves nothing; when ``parent``'s tree is already
    that tree, ``parent`` itself."""
    addonversions.release_triplet(version)
    source_sha = _git(root, "rev-parse", "--verify", f"{source}^{{commit}}")
    # The source's own settings: the release is what it was.
    leave_out = (
        leave_out_of(_git(root, "show", f"{source_sha}:{config_file}"), config_file)
        if _has(root, source_sha, config_file)
        else ()
    )
    files = overlay_files(overlay_dir, conf) if overlay_dir else []
    listed = (
        _git(
            root, "ls-tree", "-d", "--name-only", f"{source_sha}:{conf.addons_dir}"
        ).splitlines()
        if _has(root, source_sha, conf.addons_dir)
        else []
    )
    dropped = [f"{conf.addons_dir}/{name}" for name in listed if name in leave_out]
    with tempfile.TemporaryDirectory() as scratch:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(scratch, "index"))}
        _git(root, "read-tree", source_sha, env=env)
        if dropped:
            _git(root, "rm", "-r", "-q", "--cached", "--", *dropped, env=env)
        _cut_modules(root, source_sha, leave_out, env)
        tracked = set(_git(root, "ls-files", "-z", env=env).split("\0"))
        for rel, file in files:
            if rel in tracked:
                raise ConfigError(f"--overlay: {rel} is tracked: it would replace it")
            blob = _git(root, "hash-object", "-w", "--", str(file))
            mode = "100755" if os.access(file, os.X_OK) else "100644"
            _git(
                root,
                "update-index",
                "--add",
                "--cacheinfo",
                f"{mode},{blob},{rel}",
                env=env,
            )
        tree = _git(root, "write-tree", env=env)

    parent_sha = (
        _git(root, "rev-parse", "--verify", f"{parent}^{{commit}}") if parent else None
    )
    if parent_sha and not allow_rollback:
        _refuse_rollback(root, parent_sha, version)
    if parent_sha and _git(root, "rev-parse", f"{parent_sha}^{{tree}}") == tree:
        return parent_sha  # this release is already on production
    name = f"v{version}"
    added = f"{len(files)} built file(s)" if files else "nothing"
    message = (
        f"chore(release): production {name}\n\n"
        f"The integration branch at {source_sha} ({name}), with the addons "
        f"releases.leave-out names taken out of {conf.addons_dir}/ "
        f"({', '.join(dropped) or 'none'}), {MODULES_FILE} cut to match, "
        f"and built files added: {added}.\n"
    )
    args = ["commit-tree", tree, *(["-p", parent_sha] if parent_sha else [])]
    return _git(root, *args, stdin=message)


def _cut_modules(
    root: Path, source_sha: str, leave_out: tuple[str, ...], env: Mapping[str, str]
) -> None:
    """``modules.txt`` without the left-out addons' lines, when the project has one."""
    if not leave_out or not _has(root, source_sha, MODULES_FILE):
        return
    lines = _git(root, "show", f"{source_sha}:{MODULES_FILE}").splitlines()
    kept = [line for line in lines if line.strip() not in leave_out]
    if kept == lines:
        return
    blob = _git(root, "hash-object", "-w", "--stdin", stdin="\n".join(kept) + "\n")
    _git(
        root,
        "update-index",
        "--add",
        "--cacheinfo",
        f"100644,{blob},{MODULES_FILE}",
        env=env,
    )
