"""``odoo-nix gate lint|test|e2e`` (DESIGN.md §6.1): the CI gates, one command each, that a
developer runs the same way.

``gate lint`` runs in the lint shell (``nix develop --no-pure-eval .#odoo-nix-lint``; in CI
the engine's ``lib.standards.lintShell``): ``sync-check`` (``sync --check``), ``prek``
(every hook of ``.pre-commit-config.yaml``, always with ``-c`` so no nested config runs),
``manifests``, ``icons`` and ``submodules`` (``odoo-nix check …``) and ``ratchet``
(``ratchet coverage --base <the pull request's merge-base>``).

``gate test`` runs in the dev shell (``ODOO_NIX_CI=1 nix develop --no-pure-eval -c
odoo-nix gate test``): ``modules`` (the installable addons less ``untested``),
``postgres`` (under ``ODOO_NIX_CI``, a throwaway cluster on a socket), ``odoo-test``
(``odoo test <modules> --fresh-db --coverage tools/pyproject.toml --log
.odoo-nix/test/odoo.log``; ``--parallel`` with ``tests.parallel``, ``--only`` with
``tests.changed-only`` on a pull request, selection.py), ``checklog`` (checklog-odoo over that log), ``coverage``
(combine, report against ``fail_under``, ``coverage.xml``), ``manifestoo``
(``check-licenses``, ``check-dev-status``) and ``odoo-ls`` (under ``ide.odoo-ls``,
``odoo_ls_server --parse`` with the dev shell's ``odools.toml``: any error or warning in
the addons fails; it runs with no tested addon too).

``gate e2e`` runs in the dev shell too (``ODOO_NIX_CI=1 nix develop --no-pure-eval -c
odoo-nix gate e2e``), under ``tests.e2e-suite``: the browser tests against the deployable
build. ``modules`` (``modules.txt``, else the installable addons, and ``tests.e2e-modules``),
``postgres`` (a throwaway cluster, in CI or not), ``build`` (``nix build`` of the project's
``.#e2eServer`` and ``.#e2e`` into ``.odoo-nix/e2e/``), ``install`` (the modules into a new
database), ``serve`` (Odoo on two free ports, with ``--dev=<tests.e2e-dev-mode>`` when set,
until ``/web/health`` answers) and ``browser`` (the suite, ``E2E_MODE=ci``: annotations, the
job summary's table, ``.odoo-nix/e2e/report/``).

Every step runs (a step whose module is off is skipped, with the reason); the report
(``--report``, default ``.odoo-nix/gate/<gate>.json``, ``schema/gate-report.schema.json``)
lists them all, and under GitHub Actions a table goes to the job summary. Exit 0 when
every step passed or was skipped, 1 when one failed, 2 for the configuration, 3 for the
environment. Only the gate's own errors (a tool that is not there, a base branch not
fetched) and the in-process ``odoo-nix …`` sub-steps pass a 2 or a 3 on; any other tool
that exits non-zero (coverage exits 2 under ``fail_under``) is a failed step, exit 1, its
own code kept in the step's ``exit``.
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Protocol

from standards_core.commands import Command, help_text
from standards_core.common import repo
from standards_core.common.report import (
    CLEAN,
    DRIFT,
    ENVIRONMENT,
    INVALID,
    EnvError,
    StandardsError,
)

from odoo_nix_tools import context, groups, selection
from odoo_nix_tools.commands import common

if TYPE_CHECKING:
    from standards_core.common.repoconfig import RepoConfig
    from standards_core.product import Product

GATES = ("lint", "test", "e2e")
PRECOMMIT_CONFIG = ".pre-commit-config.yaml"
# The modules with a hook in the managed .pre-commit-config.yaml (data/manifest.d).
PRECOMMIT_MODULES = (
    "python-lint",
    "pylint-odoo",
    "addon-manifest",
    "js-xml",
    "workflow-lint",
    "shell-lint",
    "nix-lint",
    "hygiene",
)
TEST_LOG = ".odoo-nix/test/odoo.log"
TEST_DIR = ".odoo-nix/test"
COVERAGE_XML = ".odoo-nix/coverage/coverage.xml"
RCFILE = "tools/pyproject.toml"
PG_USER = "odoo"
# odoo-ls (ide.odoo-ls): the dev shell's generated config, and the step's own files.
ODOO_LS_SERVER = "odoo_ls_server"
ODOO_LS_CONFIG = "odools.toml"
ODOO_LS_OUTPUT = ".odoo-nix/gate/odoo-ls.json"
ODOO_LS_LOG = ".odoo-nix/gate/odoo-ls.log"
# LSP severities: 1 error, 2 warning, 3 information, 4 hint. Errors and warnings fail.
ODOO_LS_FAIL_SEVERITIES = (1, 2)
STATUS = {CLEAN: "passed", DRIFT: "failed", INVALID: "invalid", ENVIRONMENT: "error"}

# The e2e gate's files (gate e2e).
E2E_DIR = ".odoo-nix/e2e"
E2E_DB = "e2e"
# The throwaway cluster's port: its socket is in a directory of its own, so any port will
# do, and naming it keeps a PGPORT in the environment out of the way.
E2E_PG_PORT = 5432
E2E_HEALTH_PATH = "/web/health"
E2E_HEALTH_TIMEOUT = 180.0

# argv, cwd, env → exit code; FileNotFoundError when argv[0] does not exist.
Runner = Callable[[Sequence[str], Path, Mapping[str, str]], int]


class Process(Protocol):
    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...
    def wait(self, timeout: float | None = None) -> int: ...
    def kill(self) -> None: ...


# argv, cwd, env, log file → a process left running (the e2e gate's Odoo).
Spawner = Callable[[Sequence[str], Path, Mapping[str, str], Path], Process]
# url → whether it answers 2xx.
Prober = Callable[[str], bool]


@dataclass
class StepResult:
    status: Literal["passed", "failed", "skipped"]
    reason: str = ""
    seconds: float = 0.0
    command: list[list[str]] = field(default_factory=list)
    exit: int | None = None
    # ``exit`` is odoo-nix's own code (the gate's error, an ``odoo-nix …`` sub-step), not
    # an external tool's: only then does a 2 or a 3 make the gate's code.
    internal: bool = False


@dataclass
class GateContext:
    product: Product
    rc: RepoConfig
    gate: str
    run: Runner
    env: dict[str, str]
    base: str = ""
    expect_rev: str = ""
    fmt: str = "text"
    # what one step leaves for the next (the tested addons, the database socket)
    state: dict[str, Any] = field(default_factory=dict)
    commands: list[list[str]] = field(default_factory=list)
    spawn: Spawner | None = None
    probe: Prober | None = None
    # seconds to wait for the e2e server, and between two probes
    health_timeout: float = E2E_HEALTH_TIMEOUT
    health_interval: float = 1.0

    @property
    def root(self) -> Path:
        return self.rc.root

    @property
    def cli(self) -> str:
        return self.product.identity.cli

    def on(self, module: str) -> bool:
        return bool(self.rc.modules.get(module))

    def tool(self, name: str) -> str:
        return common.tool(self.root, name)

    def sh(self, *argvs: Sequence[str], label: str = "") -> StepResult:
        """Run ``argvs`` in order from the root; the first that fails ends the step,
        named ``label`` (default: the tool and its first argument)."""
        for argv in argvs:
            argv = [str(a) for a in argv]
            self.commands.append(argv)
            try:
                code = self.run(argv, self.root, self.env)
            except FileNotFoundError:
                return StepResult(
                    "failed", f"{argv[0]} is not there", exit=ENVIRONMENT, internal=True
                )
            if code != 0:
                what = label or " ".join([Path(argv[0]).name, *argv[1:2]])
                return StepResult(
                    "failed",
                    f"{what} exited {code}",
                    exit=code,
                    internal=argv[0] == self.cli,
                )
        return StepResult("passed")


@dataclass(frozen=True)
class Step:
    name: str
    # any of these on runs the step; () always
    modules: tuple[str, ...]
    run: Callable[[GateContext], StepResult]


# --- lint ---------------------------------------------------------------------------


def _sync_check(ctx: GateContext) -> StepResult:
    argv = [ctx.cli, "sync", "--check"]
    if ctx.expect_rev:
        argv += ["--expect-rev", ctx.expect_rev]
    return ctx.sh(argv)


def _prek(ctx: GateContext) -> StepResult:
    return ctx.sh(
        [
            ctx.tool("prek"),
            "run",
            "--all-files",
            "--show-diff-on-failure",
            "-c",
            PRECOMMIT_CONFIG,
        ]
    )


def _check(what: str) -> Callable[[GateContext], StepResult]:
    def step(ctx: GateContext) -> StepResult:
        return ctx.sh([ctx.cli, "check", what, "--format", ctx.fmt])

    return step


def _submodules(ctx: GateContext) -> StepResult:
    if ctx.rc.facts.get("shape") != "project":
        return StepResult("skipped", "an addon repository pins no submodules")
    return _check("submodules")(ctx)


def merge_base(root: Path, env: Mapping[str, str]) -> str:
    """The pull request's merge-base under GitHub Actions, else ``""``."""
    if env.get("GITHUB_EVENT_NAME") not in ("pull_request", "pull_request_target"):
        return ""
    base = env.get("GITHUB_BASE_REF", "")
    if not base:
        return ""
    for ref in (f"origin/{base}", base):
        with contextlib.suppress(EnvError):
            return repo.git(root, "merge-base", ref, "HEAD").strip()
    raise EnvError(
        f"the base branch {base!r} is not fetched (actions/checkout: fetch-depth: 0)"
    )


def _ratchet(ctx: GateContext) -> StepResult:
    base = ctx.base or merge_base(ctx.root, ctx.env)
    if not base:
        return StepResult(
            "skipped", "not a pull request: the ratchet compares with its base"
        )
    return ctx.sh([ctx.cli, "ratchet", "coverage", "--base", base, "--format", ctx.fmt])


LINT = (
    Step("sync-check", (), _sync_check),
    Step("prek", PRECOMMIT_MODULES, _prek),
    Step("manifests", ("addon-manifest",), _check("manifests")),
    Step("icons", ("icons",), _check("icons")),
    Step("submodules", ("ci",), _submodules),
    Step("ratchet", ("tests",), _ratchet),
)


# --- test ---------------------------------------------------------------------------

NO_TESTED = "no tested addon"


def tested(rc: RepoConfig) -> list[str]:
    """The installable addons less ``[[tool.odoo-nix.untested]]``, sorted (what ``odoo
    test --all`` computes from the files, DESIGN.md §6.1.2)."""
    skip = set(context.untested(rc.cfg))
    return sorted(set(rc.facts.get("installable", [])) - skip)


def _modules(ctx: GateContext) -> StepResult:
    names = tested(ctx.rc)
    ctx.state["modules"] = names
    if not names:
        return StepResult("skipped", NO_TESTED)
    if not (ctx.rc.cfg.get("tests") or {}).get("changed-only", False):
        return StepResult("passed", ", ".join(names))
    chosen, why = _reached(ctx, names)
    if chosen is None:
        return StepResult("passed", f"{', '.join(names)} (every test: {why})")
    ctx.state["only"] = chosen
    if not chosen:
        return StepResult("passed", f"{', '.join(names)} (no test: {why})")
    classes = f" and {len(chosen.classes)} test classes of others" * bool(
        chosen.classes
    )
    return StepResult(
        "passed", f"{', '.join(chosen.addons) or 'no addon'}{classes} ({why})"
    )


def _reached(
    ctx: GateContext, names: Sequence[str]
) -> tuple[selection.Selection | None, str]:
    """The tests the pull request's changes reach (``tests.changed-only``), None for all
    of them, and why."""
    try:
        base = ctx.base or merge_base(ctx.root, ctx.env)
    except EnvError as e:
        return None, str(e)
    if not base:
        return None, "not a pull request"
    # Without rename detection a moved file is named where it was, too.
    listing = repo.git(
        ctx.root, "diff", "--name-only", "--no-renames", "-z", base, "HEAD"
    )
    changed = [name for name in listing.split("\0") if name]
    try:
        chosen = selection.select(
            ctx.root,
            str(ctx.rc.facts.get("addons_root") or "."),
            {a["name"]: a["depends"] for a in ctx.rc.facts.get("addons", [])},
            names,
            changed,
        )
    except selection.Everything as e:
        return None, str(e)
    if not chosen:
        return chosen, "the pull request's changes reach none"
    return chosen, "what the pull request's changes reach"


def truthy(value: str | None) -> bool:
    """odoo-nix's CI mode: set to anything but "", 0 or false."""
    return (value or "").strip().lower() not in ("", "0", "false")


def _postgres(ctx: GateContext) -> StepResult:
    if not truthy(ctx.env.get("ODOO_NIX_CI")):
        return StepResult("skipped", "outside CI: the dev shell's PostgreSQL")
    return _throwaway_postgres(ctx, ctx.root / TEST_DIR / "pg")


def _throwaway_postgres(
    ctx: GateContext, data: Path, port: int | None = None
) -> StepResult:
    shutil.rmtree(data, ignore_errors=True)
    # Created empty, so that the NOCOW mark below lands on it before initdb writes into it.
    data.mkdir(parents=True, exist_ok=True)
    # On btrfs, a copy-on-write datadir turns every page write into a new extent (compressed first on
    # the compress-force mounts the CI runners use) and every commit into a filesystem transaction.
    # The dev shell's own helper marks it NOCOW. Best effort: off btrfs it does nothing, and without the
    # helper on PATH the cluster is only slower.
    with contextlib.suppress(FileNotFoundError):
        ctx.run(["odoo-nix-db-nocow", "prepare", str(data)], ctx.root, ctx.env)
    # A unix socket path is at most 107 bytes: the socket goes in a short temp dir.
    sock = tempfile.mkdtemp(prefix="odoo-nix-pg-")
    result = ctx.sh(
        [
            "initdb",
            "-D",
            str(data),
            "-U",
            PG_USER,
            "--auth=trust",
            "--encoding=UTF8",
            "--no-sync",
        ],
        [
            "pg_ctl",
            "-D",
            str(data),
            "-l",
            str(data.parent / "pg.log"),
            "-o",
            # The cluster is thrown away when the run ends, so nothing needs its writes to reach
            # disk: no fsync, and no wait for the WAL at each commit.
            " ".join(
                [
                    f"-k {sock}",
                    *([f"-p {port}"] if port is not None else []),
                    "-c listen_addresses=''",
                    "-c fsync=off",
                    "-c full_page_writes=off",
                    "-c synchronous_commit=off",
                ]
            ),
            "-w",
            "start",
        ],
    )
    if result.status == "passed":
        ctx.state["pg"] = (str(data), sock)
        result.reason = f"a throwaway cluster on {sock}"
    return result


def _odoo_test(ctx: GateContext) -> StepResult:
    argv = ["odoo"]
    if "pg" in ctx.state:
        argv += ["--db-host", ctx.state["pg"][1], "--db-user", PG_USER]
    argv += [
        "test",
        ",".join(ctx.state["modules"]),
        "--fresh-db",
        "--coverage",
        RCFILE,
        "--log",
        TEST_LOG,
    ]
    parallel = (ctx.rc.cfg.get("tests") or {}).get("parallel", 1)
    if parallel > 1:
        argv += ["--parallel", str(parallel)]
    if "only" in ctx.state:
        argv += ["--only", ctx.state["only"].spec()]
    return ctx.sh(argv, label="odoo test")


def _checklog(ctx: GateContext) -> StepResult:
    if not (ctx.rc.cfg.get("tests") or {}).get("checklog", True):
        return StepResult("skipped", "tests.checklog is off")
    return ctx.sh([ctx.tool("checklog-odoo"), TEST_LOG])


def _coverage(ctx: GateContext) -> StepResult:
    cov = ctx.tool("coverage")
    rc = f"--rcfile={RCFILE}"
    # Some of the tests cover less than the whole suite's floor.
    floor = ["--fail-under=0"] if "only" in ctx.state else []
    return ctx.sh(
        [cov, "combine", rc],
        [cov, "report", rc, *floor],
        [cov, "xml", rc, "-o", COVERAGE_XML],
    )


def addons_path(root: Path, env: Mapping[str, str]) -> str:
    """``[options] addons_path`` of the dev shell's odoo.conf (``$ODOO_RC``, else
    ``./odoo.conf``)."""
    conf = Path(env.get("ODOO_RC") or root / "odoo.conf")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(conf.read_text())
    except (OSError, configparser.Error) as e:
        raise EnvError(f"cannot read {conf}: {e} (enter the dev shell)") from e
    value = parser.get("options", "addons_path", fallback="")
    if not value:
        raise EnvError(f"{conf} has no addons_path")
    return value


def _manifestoo(ctx: GateContext) -> StepResult:
    mo = ctx.tool("manifestoo")
    base = [
        mo,
        "--select-addons-dir",
        str(ctx.rc.facts.get("addons_root") or "."),
        "--addons-path",
        addons_path(ctx.root, ctx.env),
    ]
    # Beta for an addon with no development_status, as OCA reads it: many OCA addons
    # have none, and the check also reads the addons' dependencies.
    return ctx.sh(
        [*base, "check-licenses"],
        [*base, "check-dev-status", "--default-dev-status=Beta"],
    )


class Finding(NamedTuple):
    """One odoo-ls error or warning: the path relative to the root, line and column
    from 1."""

    path: str
    line: int
    col: int
    code: str
    message: str


def odoo_ls_findings(output: Path, root: Path, addons: Sequence[Path]) -> list[Finding]:
    """Every error and warning in ``odoo_ls_server --parse`` output on a file in one of
    the ``addons`` directories. The server publishes a file's diagnostics again each
    time it re-evaluates the file: the last publication is the file's result."""
    try:
        events = json.loads(output.read_text()).get("events", [])
    except (OSError, ValueError) as e:
        raise EnvError(f"cannot read {output}: {e}") from e
    latest: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        if event.get("type") == "diagnostic":
            latest[event.get("uri", "")] = event.get("diagnostics") or []
    found = []
    for uri, diagnostics in sorted(latest.items()):
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme != "file":
            continue
        path = Path(urllib.parse.unquote(parsed.path))
        if not any(path.is_relative_to(addon) for addon in addons):
            continue
        rel = path.relative_to(root)
        for diag in diagnostics:
            if diag.get("severity") not in ODOO_LS_FAIL_SEVERITIES:
                continue
            start = (diag.get("range") or {}).get("start") or {}
            found.append(
                Finding(
                    str(rel),
                    int(start.get("line", 0)) + 1,
                    int(start.get("character", 0)) + 1,
                    str(diag.get("code") or ""),
                    str(diag.get("message") or "").replace("\n", " "),
                )
            )
    return found


def _odoo_ls(ctx: GateContext) -> StepResult:
    if not (ctx.rc.cfg.get("ide") or {}).get("odoo-ls", False):
        return StepResult("skipped", "ide.odoo-ls is off")
    if not (ctx.root / ODOO_LS_CONFIG).exists():
        return StepResult(
            "failed",
            f"no {ODOO_LS_CONFIG}: the dev shell writes it (ide.languageServer.enable)",
            exit=ENVIRONMENT,
            internal=True,
        )
    # The server runs under `sh` (its output goes to a log file, below), which would
    # turn a missing server into sh's exit 127: look for it first, as ctx.sh does.
    if shutil.which(ODOO_LS_SERVER, path=ctx.env.get("PATH")) is None:
        return StepResult(
            "failed",
            f"{ODOO_LS_SERVER} is not there (the dev shell's ide.languageServer)",
            exit=ENVIRONMENT,
            internal=True,
        )
    # The discovered addons' own directories, not the addons root: in an addon
    # repository the root is the checkout, which also holds .devenv/ and setup/.
    addons = [ctx.root / a["path"] for a in ctx.rc.facts.get("addons") or []]
    output = ctx.root / ODOO_LS_OUTPUT
    log = ctx.root / ODOO_LS_LOG
    output.parent.mkdir(parents=True, exist_ok=True)
    output.unlink(missing_ok=True)
    # The tracked folder is the root, as in an editor: odools.toml's filter for OCB
    # and the external trees is `${workspaceFolder}/…`, and the server expands it to
    # the tracked folder, so tracking only the addons would let every upstream finding
    # through. Only findings under the addons count. In parse mode the server logs
    # every LSP message it does not handle at error level (thousands of lines), so its
    # own output goes to a log file.
    result = ctx.sh(
        [
            "sh",
            "-c",
            'log=$1; shift; exec "$@" >"$log" 2>&1',
            "sh",
            str(log),
            ODOO_LS_SERVER,
            "--parse",
            "--config-path",
            ODOO_LS_CONFIG,
            "--selected-config",
            "default",
            "--tracked-folders",
            str(ctx.root),
            "--log-level",
            "warn",
            "--color",
            "never",
            "--output",
            str(output),
        ],
        label=f"odoo_ls_server (its log: {ODOO_LS_LOG})",
    )
    if result.status != "passed":
        return result
    if not output.is_file():
        return StepResult(
            "failed",
            f"odoo_ls_server wrote no {ODOO_LS_OUTPUT} (its log: {ODOO_LS_LOG})",
            exit=ENVIRONMENT,
            internal=True,
        )
    found = odoo_ls_findings(output, ctx.root, addons)
    for f in found:
        if ctx.fmt == "github":
            print(
                f"::error file={f.path},line={f.line},col={f.col},"
                f"title=odoo-ls {f.code}::{f.message}"
            )
        else:
            print(f"{f.path}:{f.line}:{f.col}: {f.code} {f.message}")
    if found:
        return StepResult(
            "failed",
            f"{len(found)} odoo-ls finding(s); silence a deliberate one with"
            " `# odools: noqa: <code>`",
        )
    return StepResult("passed")


TEST = (
    Step("modules", ("tests",), _modules),
    Step("postgres", ("tests",), _postgres),
    Step("odoo-test", ("tests",), _odoo_test),
    Step("checklog", ("tests",), _checklog),
    Step("coverage", ("tests",), _coverage),
    Step("manifestoo", ("addon-manifest",), _manifestoo),
    Step("odoo-ls", ("ide",), _odoo_ls),
)

# --- e2e ----------------------------------------------------------------------------


def e2e_cfg(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """``tests.e2e-*``: the suite's directory ("" for none), the modules it needs as well,
    and the server's ``--dev`` value."""
    tests = cfg.get("tests") or {}
    return {
        "suite": str(tests.get("e2e-suite") or ""),
        "modules": [str(m) for m in tests.get("e2e-modules") or []],
        "dev-mode": str(tests.get("e2e-dev-mode") or ""),
    }


def e2e_modules(rc: RepoConfig) -> list[str]:
    """What the e2e database gets: ``modules.txt``'s lines (what production installs)
    when the project has one, else the tested addons; then ``tests.e2e-modules``."""
    listed = rc.root / "modules.txt"
    if listed.is_file():
        names = [
            line.split("#", 1)[0].strip() for line in listed.read_text().splitlines()
        ]
        base = [n for n in names if n]
    else:
        base = tested(rc)
    out: list[str] = []
    for name in [*base, *e2e_cfg(rc.cfg)["modules"]]:
        if name not in out:
            out.append(name)
    return out


def _e2e_modules(ctx: GateContext) -> StepResult:
    names = e2e_modules(ctx.rc)
    ctx.state["modules"] = names
    if not names:
        return StepResult("skipped", "nothing to install")
    return StepResult("passed", ", ".join(names))


def _e2e_postgres(ctx: GateContext) -> StepResult:
    return _throwaway_postgres(ctx, ctx.root / E2E_DIR / "pg", port=E2E_PG_PORT)


def _e2e_build(ctx: GateContext) -> StepResult:
    out = ctx.root / E2E_DIR
    out.mkdir(parents=True, exist_ok=True)
    return ctx.sh(
        ["nix", "build", "--out-link", str(out / "server"), ".#e2eServer"],
        ["nix", "build", "--out-link", str(out / "suite"), ".#e2e"],
    )


def _db_args(ctx: GateContext) -> list[str]:
    sock = ctx.state["pg"][1]
    data = ctx.root / E2E_DIR / "data"
    return [
        "-d",
        E2E_DB,
        "--db_host",
        sock,
        "--db_port",
        str(E2E_PG_PORT),
        "--db_user",
        PG_USER,
        "--data-dir",
        str(data),
    ]


def _server(ctx: GateContext) -> str:
    return str(ctx.root / E2E_DIR / "server" / "bin" / "odoo-e2e-server")


def _e2e_install(ctx: GateContext) -> StepResult:
    return ctx.sh(
        [
            _server(ctx),
            *_db_args(ctx),
            "-i",
            ",".join(ctx.state["modules"]),
            "--stop-after-init",
            "--log-level=warn",
            "--logfile",
            str(ctx.root / E2E_DIR / "install.log"),
        ],
        label=f"the install (its log: {E2E_DIR}/install.log)",
    )


def free_port() -> int:
    """A loopback port nothing listens on now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def default_spawn(
    argv: Sequence[str], cwd: Path, env: Mapping[str, str], log: Path
) -> Process:
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        return subprocess.Popen(
            list(argv),
            cwd=cwd,
            env=dict(env),
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def default_probe(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return 200 <= response.status < 300
    except (urllib.error.URLError, OSError):
        return False


def _e2e_serve(ctx: GateContext) -> StepResult:
    http, gevent = free_port(), free_port()
    log = ctx.root / E2E_DIR / "odoo.log"
    log.unlink(missing_ok=True)
    argv = [
        _server(ctx),
        *_db_args(ctx),
        "--db-filter",
        f"^{E2E_DB}$",
        "--http-port",
        str(http),
        "--gevent-port",
        str(gevent),
    ]
    dev = e2e_cfg(ctx.rc.cfg)["dev-mode"]
    if dev:
        argv.append(f"--dev={dev}")
    ctx.commands.append(argv)
    spawn = ctx.spawn or default_spawn
    probe = ctx.probe or default_probe
    try:
        proc = spawn(argv, ctx.root, ctx.env, log)
    except FileNotFoundError:
        return StepResult(
            "failed", f"{argv[0]} is not there", exit=ENVIRONMENT, internal=True
        )
    ctx.state["server"] = proc
    url = f"http://127.0.0.1:{http}"
    deadline = time.monotonic() + ctx.health_timeout
    while time.monotonic() < deadline:
        code = proc.poll()
        if code is not None:
            return StepResult(
                "failed", f"Odoo exited {code} (its log: {E2E_DIR}/odoo.log)", exit=code
            )
        if probe(url + E2E_HEALTH_PATH):
            ctx.state["url"] = url
            return StepResult("passed", url + (f", --dev={dev}" if dev else ""))
        time.sleep(ctx.health_interval)
    return StepResult(
        "failed",
        f"{E2E_HEALTH_PATH} did not answer in {ctx.health_timeout:.0f}s"
        f" (its log: {E2E_DIR}/odoo.log)",
    )


def _e2e_browser(ctx: GateContext) -> StepResult:
    bin_dir = ctx.root / E2E_DIR / "suite" / "bin"
    commands = sorted(bin_dir.glob("*-e2e")) if bin_dir.is_dir() else []
    if len(commands) != 1:
        return StepResult(
            "failed",
            f"{E2E_DIR}/suite/bin has no single <name>-e2e (.#e2e's command)",
            exit=ENVIRONMENT,
            internal=True,
        )
    report = ctx.root / E2E_DIR / "report"
    shutil.rmtree(report, ignore_errors=True)
    env = dict(ctx.env)
    env.update(
        {
            "E2E_MODE": "ci",
            "E2E_BASE_URL": ctx.state["url"],
            "E2E_OUTPUT_DIR": str(report),
            "E2E_WORK_DIR": str(ctx.root / E2E_DIR / "work"),
        }
    )
    argv = [str(commands[0])]
    ctx.commands.append(argv)
    try:
        code = ctx.run(argv, ctx.root, env)
    except FileNotFoundError:
        return StepResult(
            "failed", f"{argv[0]} is not there", exit=ENVIRONMENT, internal=True
        )
    if code != 0:
        return StepResult(
            "failed",
            f"the browser tests failed (exit {code}); the report and traces:"
            f" {E2E_DIR}/report",
            exit=code,
        )
    return StepResult("passed", f"the report: {E2E_DIR}/report")


E2E = (
    Step("modules", ("tests",), _e2e_modules),
    Step("postgres", ("tests",), _e2e_postgres),
    Step("build", ("tests",), _e2e_build),
    Step("install", ("tests",), _e2e_install),
    Step("serve", ("tests",), _e2e_serve),
    Step("browser", ("tests",), _e2e_browser),
)


def _stop_server(ctx: GateContext) -> None:
    proc = ctx.state.pop("server", None)
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


# The test gate's steps that run with no tested addon: `modules` finds them, and
# `odoo-ls` checks the code, not the tests.
RUN_WITHOUT_TESTED = ("modules", "odoo-ls")
# Its steps that only a test run gives something to do (tests.changed-only).
NEED_TESTS = ("postgres", "odoo-test", "checklog", "coverage")
STEPS: Mapping[str, tuple[Step, ...]] = {"lint": LINT, "test": TEST, "e2e": E2E}


def _stop_postgres(ctx: GateContext) -> None:
    pg = ctx.state.pop("pg", None)
    if pg is None:
        return
    data, sock = pg
    with contextlib.suppress(FileNotFoundError):
        ctx.run(["pg_ctl", "-D", data, "-m", "fast", "-w", "stop"], ctx.root, ctx.env)
    shutil.rmtree(sock, ignore_errors=True)


# --- running ------------------------------------------------------------------------


def _skip_reason(ctx: GateContext, step: Step) -> str | None:
    if step.modules and not any(ctx.on(m) for m in step.modules):
        if len(step.modules) == 1:
            return f"{step.modules[0]} is off"
        return "every module with a pre-commit hook is off"
    if (
        ctx.gate == "test"
        and step.name not in RUN_WITHOUT_TESTED
        and not ctx.state.get("modules")
    ):
        return NO_TESTED if ctx.on("tests") else "tests is off"
    if (
        ctx.gate == "test"
        and step.name in NEED_TESTS
        and not ctx.state.get("only", True)
    ):
        return "the pull request's changes reach no test"
    if ctx.gate == "e2e":
        if not e2e_cfg(ctx.rc.cfg)["suite"]:
            return "tests.e2e-suite is unset"
        if step.name != "modules" and not ctx.state.get("modules"):
            return "nothing to install"
        # A step after one that failed has nothing to stand on.
        if ctx.state.get("e2e-failed"):
            return "an earlier step failed"
    return None


def run_steps(ctx: GateContext) -> list[tuple[Step, StepResult]]:
    """Every step of the gate, in order."""
    out = []
    try:
        for step in STEPS[ctx.gate]:
            reason = _skip_reason(ctx, step)
            if reason is not None:
                out.append((step, StepResult("skipped", reason)))
                continue
            ctx.commands = []
            started = time.monotonic()
            try:
                result = step.run(ctx)
            except StandardsError as e:
                result = StepResult("failed", str(e), exit=e.code, internal=True)
            result.seconds = round(time.monotonic() - started, 3)
            result.command = ctx.commands
            out.append((step, result))
            if ctx.gate == "e2e" and result.status == "failed":
                ctx.state["e2e-failed"] = True
    finally:
        _stop_server(ctx)
        _stop_postgres(ctx)
    return out


def exit_code(results: Sequence[tuple[Step, StepResult]]) -> int:
    failed = [r for _, r in results if r.status == "failed"]
    if not failed:
        return CLEAN
    special = [
        r.exit for r in failed if r.internal and r.exit in (INVALID, ENVIRONMENT)
    ]
    return max(special) if special else DRIFT


def report_doc(
    ctx: GateContext, results: Sequence[tuple[Step, StepResult]], code: int
) -> dict[str, Any]:
    engine: dict[str, str] = {"version": ctx.product.identity.version}
    if ctx.expect_rev:
        engine["expect_rev"] = ctx.expect_rev
    steps = []
    for step, r in results:
        item: dict[str, Any] = {
            "name": step.name,
            "modules": list(step.modules),
            "status": r.status,
            "reason": r.reason,
            "seconds": r.seconds,
        }
        if r.command:
            item["command"] = r.command
        if r.exit is not None:
            item["exit"] = r.exit
        steps.append(item)
    return {
        "schema": 1,
        "gate": ctx.gate,
        "status": STATUS[code],
        "exit": code,
        ctx.product.identity.report_key: engine,
        "steps": steps,
    }


def summary(gate: str, results: Sequence[tuple[Step, StepResult]]) -> str:
    """A Markdown table for ``$GITHUB_STEP_SUMMARY``."""
    mark = {"passed": "✅", "failed": "❌", "skipped": "⏭️"}
    lines = [f"### gate {gate}", "", "| Step | Result | Notes |", "| --- | --- | --- |"]
    for step, r in results:
        note = context.md_cell(r.reason)
        lines.append(f"| {step.name} | {mark[r.status]} {r.status} | {note} |")
    return "\n".join(lines) + "\n"


def _print(
    ctx: GateContext, results: Sequence[tuple[Step, StepResult]], code: int
) -> None:
    for step, r in results:
        if r.status == "passed":
            print(
                f"✓ {step.name} ({r.seconds:.1f}s){': ' + r.reason if r.reason else ''}"
            )
        elif r.status == "skipped":
            print(f"- {step.name}: skipped ({r.reason})")
        else:
            print(f"✗ {step.name}: {r.reason}")
            if ctx.fmt == "github":
                title = f"gate {ctx.gate}: {step.name}"
                print(f"::error title={title}::{r.reason}")
    print(f"{ctx.cli} gate {ctx.gate}: {STATUS[code]}")


def default_runner(product: Product) -> Runner:
    """External commands as subprocesses; ``<cli> …`` in-process, from ``cwd``."""

    def run(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> int:
        if argv[0] == product.identity.cli:
            from standards_core import cli

            from odoo_nix_tools.commands import EXTRA

            sys.stdout.flush()
            with _chdir(cwd):
                return cli.main(product, list(argv[1:]), extra_commands=EXTRA)
        return subprocess.run(
            list(argv), cwd=cwd, env=dict(env), check=False
        ).returncode

    return run


@contextlib.contextmanager
def _chdir(path: Path) -> Iterator[None]:
    old = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def run_gate(
    product: Product,
    rc: RepoConfig,
    gate: str,
    *,
    runner: Runner | None = None,
    env: Mapping[str, str] | None = None,
    base: str = "",
    expect_rev: str = "",
    fmt: str = "text",
    report: Path | None = None,
    spawn: Spawner | None = None,
    probe: Prober | None = None,
    health_timeout: float = E2E_HEALTH_TIMEOUT,
    health_interval: float = 1.0,
) -> int:
    env = dict(os.environ if env is None else env)
    root = rc.root
    # Every coverage process reads and writes the same data file, wherever it runs.
    env.setdefault("COVERAGE_FILE", str(root / groups.DATA_FILE))
    ctx = GateContext(
        product,
        rc,
        gate,
        runner or default_runner(product),
        env,
        base=base,
        expect_rev=expect_rev,
        fmt=fmt,
        spawn=spawn,
        probe=probe,
        health_timeout=health_timeout,
        health_interval=health_interval,
    )
    results = run_steps(ctx)
    code = exit_code(results)
    _print(ctx, results, code)
    path = report or root / ".odoo-nix" / "gate" / f"{gate}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report_doc(ctx, results, code), indent=2) + "\n")
    summary_file = env.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write(summary(gate, results))
    return code


def run(args: argparse.Namespace) -> int:
    product: Product = args.product
    rc = common.load(product)
    expect_rev = (
        args.expect_rev
        if args.expect_rev is not None
        else os.environ.get(f"{product.identity.env_prefix}_EXPECT_REV", "")
    )
    return run_gate(
        product,
        rc,
        args.gate,
        base=args.base,
        expect_rev=expect_rev,
        fmt=args.format or common.default_format(),
        report=Path(args.report).resolve() if args.report else None,
    )


def register(sub: argparse._SubParsersAction, product: Product) -> None:
    p = sub.add_parser(
        "gate",
        help="run a CI gate: lint, test or e2e",
        description=help_text(product, "gate", __doc__ or ""),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "gate", choices=GATES, help=help_text(product, "gate gate", "the gate")
    )
    p.add_argument(
        "--base",
        metavar="SHA",
        default="",
        help=help_text(
            product,
            "gate --base",
            "lint: the revision the ratchet compares with (default: the pull request's"
            " merge-base; none on a push)",
        ),
    )
    p.add_argument(
        "--expect-rev",
        metavar="REV",
        default=None,
        help=help_text(
            product,
            "gate --expect-rev",
            "lint: passed to sync --check (default: $ODOO_NIX_EXPECT_REV)",
        ),
    )
    p.add_argument(
        "--report",
        metavar="PATH",
        default="",
        help=help_text(
            product,
            "gate --report",
            "the JSON report (default: .odoo-nix/gate/<gate>.json)",
        ),
    )
    common.add_format(p)
    p.set_defaults(func=run)


GATE = Command("gate", register)
