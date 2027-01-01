"""``odoo-nix gate lint|test`` (DESIGN.md §6.1, §7.2 test_gate): which steps run per
module and shape, failure aggregation (every step runs; odoo-nix's own 2 and 3 win over 1,
an external tool's 2 or 3 is a failure), the report
against ``schema/gate-report.schema.json`` and the job summary. The commands are faked;
the in-process ``odoo-nix …`` steps are recorded like the rest. ``tested`` agrees with
``odoo test --all`` (lib/odoo_nix_cli/testrun.py) on both fixtures."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path

from odoo_nix_tools.commands import common, gate
from odoo_nix_tools.product import PRODUCT
from standards_core.common import schema
from support import SyncCase, git, need_root, run_cli


class Fake:
    """A runner: records every command line and answers from ``codes`` (the first key
    that is a prefix of the command's words, the tool's base name first)."""

    def __init__(self, codes: Mapping[str, int] | None = None):
        self.codes = dict(codes or {})
        self.calls: list[list[str]] = []
        self.envs: list[Mapping[str, str]] = []

    def __call__(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> int:
        words = [Path(argv[0]).name, *argv[1:]]
        self.calls.append(words)
        self.envs.append(env)
        line = " ".join(words)
        for key, code in self.codes.items():
            if line.startswith(key):
                if code < 0:
                    raise FileNotFoundError(argv[0])
                return code
        return 0

    def names(self) -> list[str]:
        return [" ".join(c[:3]) for c in self.calls]


class GateCase(SyncCase):
    def setUp(self) -> None:
        super().setUp()
        for key in (
            "GITHUB_ACTIONS",
            "GITHUB_EVENT_NAME",
            "GITHUB_BASE_REF",
            "ODOO_NIX_CI",
        ):
            os.environ.pop(key, None)

    def tools(self, root: Path, *names: str) -> None:
        bin_dir = root / common.TOOLS_BIN
        bin_dir.mkdir(parents=True, exist_ok=True)
        for name in names:
            (bin_dir / name).write_text("#!/bin/sh\n")
            (bin_dir / name).chmod(0o755)

    def project(self, profile: str = "recommended", edit: dict | None = None) -> Path:
        root = self.profile_fixture("standards-project", profile, edit or {})
        self.tools(root, "prek", "checklog-odoo", "coverage", "manifestoo")
        return root

    def addons(self, profile: str = "example-org", edit: dict | None = None) -> Path:
        root = self.profile_fixture("standards-addons", profile, edit or {})
        self.tools(root, "prek", "checklog-odoo", "coverage", "manifestoo")
        return root

    def gate(
        self,
        root: Path,
        which: str,
        fake: Fake,
        product=PRODUCT,
        env: Mapping[str, str] | None = None,
        **kw,
    ) -> tuple[int, dict]:
        rc = common.load(product, root)
        environment = {"PATH": os.environ["PATH"], **(env or {})}
        with contextlib.redirect_stdout(io.StringIO()):
            code = gate.run_gate(product, rc, which, runner=fake, env=environment, **kw)
        report = json.loads((root / ".odoo-nix/gate" / f"{which}.json").read_text())
        errors = schema.Validator(product, "gate-report.schema.json", "report").errors(
            report
        )
        self.assertEqual(errors, [])
        return code, report

    @staticmethod
    def steps(report: dict) -> dict[str, str]:
        return {s["name"]: s["status"] for s in report["steps"]}


class Lint(GateCase):
    def test_project_under_recommended(self) -> None:
        root = self.project()
        fake = Fake()
        code, report = self.gate(root, "lint", fake)
        self.assertEqual(code, 0)
        self.assertEqual(
            self.steps(report),
            {
                "sync-check": "passed",
                "prek": "passed",
                "manifests": "passed",
                "icons": "skipped",
                "submodules": "passed",
                "ratchet": "skipped",
            },
        )
        self.assertEqual(
            fake.calls,
            [
                ["odoo-nix", "sync", "--check"],
                [
                    "prek",
                    "run",
                    "--all-files",
                    "--show-diff-on-failure",
                    "-c",
                    ".pre-commit-config.yaml",
                ],
                ["odoo-nix", "check", "manifests", "--format", "text"],
                ["odoo-nix", "check", "submodules", "--format", "text"],
            ],
        )
        reasons = {s["name"]: s["reason"] for s in report["steps"]}
        self.assertEqual(reasons["icons"], "icons is off")
        self.assertIn("not a pull request", reasons["ratchet"])
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["odoo_nix"], {"version": PRODUCT.identity.version})

    def test_addons_under_example_org(self) -> None:
        root = self.addons()
        fake = Fake()
        code, report = self.gate(root, "lint", fake, base="HEAD", expect_rev="abc")
        self.assertEqual(code, 0)
        steps = self.steps(report)
        self.assertEqual(steps["icons"], "passed")
        self.assertEqual(steps["submodules"], "skipped")
        self.assertEqual(steps["ratchet"], "passed")
        self.assertIn(
            ["odoo-nix", "sync", "--check", "--expect-rev", "abc"], fake.calls
        )
        self.assertIn(
            ["odoo-nix", "ratchet", "coverage", "--base", "HEAD", "--format", "text"],
            fake.calls,
        )
        self.assertEqual(report["odoo_nix"]["expect_rev"], "abc")

    def test_minimal_runs_only_the_sync_check(self) -> None:
        root = self.project("minimal")
        code, report = self.gate(root, "lint", Fake())
        self.assertEqual(code, 0)
        self.assertEqual(
            [n for n, s in self.steps(report).items() if s != "skipped"], ["sync-check"]
        )
        reasons = {s["name"]: s["reason"] for s in report["steps"]}
        self.assertEqual(reasons["prek"], "every module with a pre-commit hook is off")

    def test_the_merge_base_of_a_pull_request(self) -> None:
        root = self.project()
        git(root, "checkout", "-q", "-b", "topic")
        git(root, "commit", "-q", "--allow-empty", "-m", "feat: x")
        fake = Fake()
        env = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_BASE_REF": "main"}
        code, report = self.gate(root, "lint", fake, env=env)
        self.assertEqual(code, 0)
        base = git(root, "rev-parse", "main").strip()
        self.assertIn(
            ["odoo-nix", "ratchet", "coverage", "--base", base, "--format", "text"],
            fake.calls,
        )
        # A base branch that is not fetched fails the step, as the environment.
        env["GITHUB_BASE_REF"] = "nowhere"
        code, report = self.gate(root, "lint", Fake(), env=env)
        self.assertEqual(code, 3)
        self.assertEqual(self.steps(report)["ratchet"], "failed")

    def test_every_step_runs_and_failures_aggregate(self) -> None:
        root = self.project()
        fake = Fake({"prek run": 1, "odoo-nix check manifests": 1})
        code, report = self.gate(root, "lint", fake)
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "failed")
        steps = self.steps(report)
        self.assertEqual((steps["prek"], steps["manifests"]), ("failed", "failed"))
        self.assertEqual(steps["submodules"], "passed")
        prek = next(s for s in report["steps"] if s["name"] == "prek")
        self.assertEqual((prek["reason"], prek["exit"]), ("prek run exited 1", 1))

    def test_configuration_and_environment_codes_win(self) -> None:
        root = self.project()
        cases = (
            ({"odoo-nix sync": 2, "prek": 1}, 2),
            ({"odoo-nix sync": 2, "odoo-nix check submodules": 3}, 3),
            ({"prek": -1}, 3),
        )
        for codes, want in cases:
            with self.subTest(codes=codes):
                code, report = self.gate(root, "lint", Fake(codes))
                self.assertEqual(code, want)
                self.assertEqual(report["exit"], want)

    def test_an_external_tools_2_or_3_is_a_failure(self) -> None:
        root = self.project()
        for code in (2, 3):
            with self.subTest(code=code):
                got, report = self.gate(root, "lint", Fake({"prek": code}))
                self.assertEqual((got, report["status"]), (1, "failed"))
                prek = next(s for s in report["steps"] if s["name"] == "prek")
                self.assertEqual(prek["exit"], code)

    def test_an_unlinked_tool_is_the_environment(self) -> None:
        root = self.project()
        (root / common.TOOLS_BIN / "prek").unlink()
        code, report = self.gate(root, "lint", Fake())
        self.assertEqual(code, 3)
        prek = next(s for s in report["steps"] if s["name"] == "prek")
        self.assertIn("tools/.venv/bin/prek is missing", prek["reason"])

    def test_report_path_summary_and_github_format(self) -> None:
        root = self.project()
        summary = self.tmp / "summary.md"
        rc = common.load(PRODUCT, root)
        out = self.tmp / "out/lint.json"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = gate.run_gate(
                PRODUCT,
                rc,
                "lint",
                runner=Fake({"prek": 1}),
                env={"GITHUB_STEP_SUMMARY": str(summary)},
                fmt="github",
                report=out,
            )
        self.assertEqual(code, 1)
        self.assertTrue(out.is_file())
        self.assertIn(
            "::error title=gate lint: prek::prek run exited 1", buf.getvalue()
        )
        text = summary.read_text()
        self.assertIn("| prek | ❌ failed | prek run exited 1 |", text)
        self.assertIn("| icons | ⏭️ skipped | icons is off |", text)

    def test_cli(self) -> None:
        root = self.project("minimal")
        code, out, err = run_cli(
            "gate", "lint", "--report", str(self.tmp / "r.json"), cwd=root
        )
        # The real sync --check of a fixture that minimal has not synced: drift.
        self.assertEqual(code, 1, out + err)
        self.assertIn("✗ sync-check: odoo-nix sync exited 1", out)
        report = json.loads((self.tmp / "r.json").read_text())
        self.assertEqual(
            report["steps"][0]["command"], [["odoo-nix", "sync", "--check"]]
        )


class Test(GateCase):
    def test_project(self) -> None:
        root = self.project()
        (root / "odoo.conf").write_text("[options]\naddons_path = /a,/b\n")
        fake = Fake()
        code, report = self.gate(root, "test", fake)
        self.assertEqual(code, 0)
        self.assertEqual(
            self.steps(report),
            {
                "modules": "passed",
                "postgres": "skipped",
                "odoo-test": "passed",
                "checklog": "passed",
                "coverage": "passed",
                "manifestoo": "passed",
                "odoo-ls": "skipped",
            },
        )
        rc = "--rcfile=tools/pyproject.toml"
        mo = ["manifestoo", "--select-addons-dir", "custom", "--addons-path", "/a,/b"]
        self.assertEqual(
            fake.calls,
            [
                [
                    "odoo",
                    "test",
                    "fixture_sale",
                    "--fresh-db",
                    "--coverage",
                    "tools/pyproject.toml",
                    "--log",
                    ".odoo-nix/test/odoo.log",
                ],
                ["checklog-odoo", ".odoo-nix/test/odoo.log"],
                ["coverage", "combine", rc],
                ["coverage", "report", rc],
                ["coverage", "xml", rc, "-o", ".odoo-nix/coverage/coverage.xml"],
                [*mo, "check-licenses"],
                [*mo, "check-dev-status", "--default-dev-status=Beta"],
            ],
        )
        self.assertEqual(
            {e["COVERAGE_FILE"] for e in fake.envs},
            {str(root / ".odoo-nix/coverage/.coverage")},
        )

    def addons_with(self, settings: str) -> Path:
        root = self.addons()
        config = root / "nix/pyproject.toml"
        config.write_text(
            config.read_text().replace(
                "[tool.odoo-nix]\n", f"[tool.odoo-nix]\n{settings}", 1
            )
        )
        self.assertIn(settings, config.read_text())
        git(root, "commit", "-q", "-am", "settings")
        return root

    def changed_only(self, *changes: str) -> tuple[list[list[str]], dict]:
        """The commands and the steps of a pull request that changes ``changes``."""
        root = self.addons_with("tests.changed-only = true\ntests.parallel = 3\n")
        conf = self.tmp / "odoo.conf"
        conf.write_text("[options]\naddons_path = /x\n")
        base = git(root, "rev-parse", "HEAD").strip()
        for name in changes:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# changed\n" if name.endswith(".py") else "changed\n")
        if changes:
            git(root, "add", "--", *changes)
            git(root, "commit", "-qm", "change")
        fake = Fake()
        code, report = self.gate(
            root, "test", fake, env={"ODOO_RC": str(conf)}, base=base
        )
        self.assertEqual(code, 0, report)
        return fake.calls, {s["name"]: s for s in report["steps"]}

    def test_changed_only_runs_what_a_change_reaches(self) -> None:
        calls, steps = self.changed_only("fixture_b/src/new.ts")
        odoo = next(c for c in calls if c[0] == "odoo")
        self.assertEqual(odoo[2], "fixture_a,fixture_b")
        self.assertEqual(odoo[-4:-2], ["--parallel", "3"])
        self.assertEqual(odoo[-2], "--only")
        self.assertEqual(odoo[-1], "fixture_b")
        # Part of the suite is not held to the whole suite's floor.
        report = next(c for c in calls if c[:2] == ["coverage", "report"])
        self.assertEqual(report[-1], "--fail-under=0")
        self.assertIn("changes reach", steps["modules"]["reason"])

    def test_changed_only_runs_nothing_for_documentation(self) -> None:
        calls, steps = self.changed_only("docs/guide.md")
        self.assertNotIn("odoo", [c[0] for c in calls])
        for name in ("postgres", "odoo-test", "checklog", "coverage"):
            self.assertEqual(steps[name]["status"], "skipped")
            self.assertIn("reach no test", steps[name]["reason"])
        self.assertEqual(steps["manifestoo"]["status"], "passed")

    def test_changed_only_runs_everything_for_what_all_share(self) -> None:
        calls, steps = self.changed_only("fixture_b/models/new.py")
        odoo = next(c for c in calls if c[0] == "odoo")
        self.assertNotIn("--only", odoo)
        report = next(c for c in calls if c[:2] == ["coverage", "report"])
        self.assertNotIn("--fail-under=0", report)
        self.assertIn("every test: fixture_b/models/new.py", steps["modules"]["reason"])

    def test_changed_only_outside_a_pull_request(self) -> None:
        root = self.addons_with("tests.changed-only = true\n")
        conf = self.tmp / "odoo.conf"
        conf.write_text("[options]\naddons_path = /x\n")
        for env in (
            {"GITHUB_EVENT_NAME": "push"},
            # A pull request whose base was not fetched.
            {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_BASE_REF": "nowhere"},
        ):
            fake = Fake()
            self.gate(root, "test", fake, env={"ODOO_RC": str(conf), **env})
            odoo = next(c for c in fake.calls if c[0] == "odoo")
            self.assertNotIn("--only", odoo)

    def test_ci_cluster(self) -> None:
        root = self.addons()
        conf = self.tmp / "odoo.conf"
        conf.write_text("[options]\naddons_path = /x\n")
        fake = Fake()
        env = {"ODOO_NIX_CI": "1", "ODOO_RC": str(conf), "COVERAGE_FILE": "/elsewhere"}
        code, _ = self.gate(root, "test", fake, env=env)
        self.assertEqual(code, 0)
        names = [c[0] for c in fake.calls]
        self.assertEqual(names[:4], ["odoo-nix-db-nocow", "initdb", "pg_ctl", "odoo"])
        self.assertEqual(fake.calls[-1][-1], "stop")
        # The datadir is marked before initdb writes into it.
        self.assertEqual(fake.calls[0][:2], ["odoo-nix-db-nocow", "prepare"])
        self.assertTrue(fake.calls[0][2].endswith(".odoo-nix/test/pg"))
        start = fake.calls[2]
        sock = start[start.index("-o") + 1].split()[1]
        self.assertTrue(sock.startswith("/"))
        for flag in ("fsync=off", "full_page_writes=off", "synchronous_commit=off"):
            self.assertIn(flag, start[start.index("-o") + 1])
        self.assertEqual(
            fake.calls[3][:6], ["odoo", "--db-host", sock, "--db-user", "odoo", "test"]
        )
        self.assertEqual(fake.calls[3][6], "fixture_a,fixture_b")
        self.assertFalse(Path(sock).exists())
        # An exported COVERAGE_FILE wins.
        self.assertEqual({e["COVERAGE_FILE"] for e in fake.envs}, {"/elsewhere"})

    def test_ci_cluster_runs_without_the_nocow_helper(self) -> None:
        # Off btrfs, or in a shell without odoo-nix-db-nocow, the cluster is still started.
        root = self.addons()
        conf = self.tmp / "odoo.conf"
        conf.write_text("[options]\naddons_path = /x\n")
        fake = Fake({"odoo-nix-db-nocow": -1})
        env = {"ODOO_NIX_CI": "1", "ODOO_RC": str(conf), "COVERAGE_FILE": "/elsewhere"}
        code, report = self.gate(root, "test", fake, env=env)
        self.assertEqual(code, 0)
        self.assertEqual(self.steps(report)["postgres"], "passed")
        names = [c[0] for c in fake.calls]
        self.assertEqual(names[:3], ["odoo-nix-db-nocow", "initdb", "pg_ctl"])

    def test_cluster_stopped_after_a_failure(self) -> None:
        root = self.addons()
        fake = Fake({"odoo": 1})
        env = {"ODOO_NIX_CI": "true", "ODOO_RC": str(self.tmp / "missing.conf")}
        code, report = self.gate(root, "test", fake, env=env)
        self.assertEqual(code, 3)  # manifestoo: odoo.conf is unreadable
        steps = self.steps(report)
        self.assertEqual(steps["odoo-test"], "failed")
        self.assertEqual(steps["checklog"], "passed")  # every step runs
        self.assertEqual((fake.calls[-1][0], fake.calls[-1][-1]), ("pg_ctl", "stop"))

    def test_coverage_under_fail_under_is_a_failure(self) -> None:
        # coverage exits 2 (FAIL_UNDER) when the total is under fail_under: a failed
        # step, not the configuration.
        root = self.project()
        (root / "odoo.conf").write_text("[options]\naddons_path = /a\n")
        code, report = self.gate(root, "test", Fake({"coverage report": 2}))
        self.assertEqual((code, report["status"], report["exit"]), (1, "failed", 1))
        step = next(s for s in report["steps"] if s["name"] == "coverage")
        self.assertEqual(
            (step["status"], step["reason"], step["exit"]),
            ("failed", "coverage report exited 2", 2),
        )

    def test_no_tested_addon(self) -> None:
        root = self.project()
        config = root / "pyproject.toml"
        config.write_text(
            config.read_text()
            + '\n[[tool.odoo-nix.untested]]\naddon = "fixture_sale"\nreason = "planted for the test"\n'
        )
        git(root, "commit", "-q", "-am", "untested")
        fake = Fake()
        code, report = self.gate(root, "test", fake)
        self.assertEqual(code, 0)
        self.assertEqual(set(self.steps(report).values()), {"skipped"})
        # odoo-ls checks the code, not the tests: under recommended it is off.
        self.assertEqual(
            {s["reason"] for s in report["steps"]}, {"no tested addon", "ide is off"}
        )
        self.assertEqual(fake.calls, [])

    def test_checklog_off(self) -> None:
        root = self.project()
        config = root / "pyproject.toml"
        config.write_text(
            config.read_text().replace(
                "[tool.odoo-nix]\n", "[tool.odoo-nix]\ntests.checklog = false\n", 1
            )
        )
        git(root, "commit", "-q", "-am", "checklog off")
        (root / "odoo.conf").write_text("[options]\naddons_path = /a\n")
        code, report = self.gate(root, "test", Fake())
        self.assertEqual(code, 0)
        reasons = {s["name"]: s["reason"] for s in report["steps"]}
        self.assertEqual(reasons["checklog"], "tests.checklog is off")

    def test_tests_off(self) -> None:
        root = self.project("minimal")
        code, report = self.gate(root, "test", Fake())
        self.assertEqual(code, 0)
        self.assertEqual(
            {s["reason"] for s in report["steps"]},
            {"tests is off", "addon-manifest is off", "ide is off"},
        )


def diagnostic(uri: str, *diags: tuple[int, int, int, str, str]) -> dict:
    """One ``--parse`` publication: ``(severity, line, character, code, message)``
    per diagnostic, line and character from 0 as the server writes them."""
    return {
        "type": "diagnostic",
        "uri": uri,
        "version": None,
        "diagnostics": [
            {
                "severity": sev,
                "code": code,
                "message": message,
                "range": {
                    "start": {"line": line, "character": char},
                    "end": {"line": line, "character": char + 1},
                },
            }
            for sev, line, char, code, message in diags
        ],
    }


class FakeOdooLs(Fake):
    """A runner whose ``odoo_ls_server --parse`` writes ``events`` to its ``--output``
    (none: it writes nothing)."""

    def __init__(
        self, events: list[dict] | None, codes: Mapping[str, int] | None = None
    ):
        super().__init__(codes)
        self.events = events

    def __call__(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> int:
        code = super().__call__(argv, cwd, env)
        if "odoo_ls_server" in argv and self.events is not None:
            out = Path(argv[list(argv).index("--output") + 1])
            out.write_text(json.dumps({"events": self.events}))
        return code


class OdooLs(GateCase):
    """The test gate's ``odoo-ls`` step (``ide.odoo-ls``)."""

    def setUp(self) -> None:
        super().setUp()
        # The step looks for odoo_ls_server on PATH before running it under sh.
        self.server_dir = self.tmp / "server-bin"
        self.server_dir.mkdir()
        server = self.server_dir / "odoo_ls_server"
        server.write_text("#!/bin/sh\n")
        server.chmod(0o755)

    def gate(self, root: Path, which: str, fake: Fake, **kw) -> tuple[int, dict]:
        kw.setdefault("env", {"PATH": f"{self.server_dir}:{os.environ['PATH']}"})
        return super().gate(root, which, fake, **kw)

    def enable(
        self, root: Path, config_file: str, lines: str, config: bool, tail: str
    ) -> Path:
        pyproject = root / config_file
        pyproject.write_text(
            pyproject.read_text().replace(
                "[tool.odoo-nix]\n", f"[tool.odoo-nix]\n{lines}", 1
            )
            + tail
        )
        git(root, "commit", "-q", "-am", "odoo-ls")
        (root / "odoo.conf").write_text("[options]\naddons_path = /a\n")
        if config:
            (root / "odools.toml").write_text('[[config]]\nname = "default"\n')
        return root

    def project_with(self, lines: str, config: bool = True, tail: str = "") -> Path:
        return self.enable(self.project(), "pyproject.toml", lines, config, tail)

    def on(self, config: bool = True) -> Path:
        return self.project_with("ide.enable = true\nide.odoo-ls = true\n", config)

    def step(self, report: dict) -> dict:
        return next(s for s in report["steps"] if s["name"] == "odoo-ls")

    def test_clean(self) -> None:
        root = self.on()
        uri = (root / "custom/fixture_sale/models.py").as_uri()
        fake = FakeOdooLs(
            [{"type": "log", "severity": 1, "message": "x"}, diagnostic(uri)]
        )
        code, report = self.gate(root, "test", fake)
        self.assertEqual((code, self.step(report)["status"]), (0, "passed"))
        call = next(c for c in fake.calls if "odoo_ls_server" in c)
        self.assertEqual(call[:2], ["sh", "-c"])
        server = call[call.index("odoo_ls_server") :]
        self.assertEqual(
            server,
            [
                "odoo_ls_server",
                "--parse",
                "--config-path",
                "odools.toml",
                "--selected-config",
                "default",
                "--tracked-folders",
                str(root),
                "--log-level",
                "warn",
                "--color",
                "never",
                "--output",
                str(root / ".odoo-nix/gate/odoo-ls.json"),
            ],
        )
        self.assertEqual(call[4], str(root / ".odoo-nix/gate/odoo-ls.log"))

    def test_findings_fail(self) -> None:
        root = self.on()
        models = (root / "custom/fixture_sale/models.py").as_uri()
        views = (root / "custom/fixture_sale/views.xml").as_uri()
        upstream = (root / "odoo/addons/sale/models.py").as_uri()
        events = [
            # An earlier publication for models.py is replaced by the last one.
            diagnostic(models, (1, 0, 0, "OLS00001", "stale")),
            diagnostic(upstream, (1, 3, 0, "OLS03002", "outside the addons")),
            diagnostic(
                models,
                (1, 9, 4, "OLS03002", "Unknown model"),
                (3, 2, 0, "OLS01000", "information"),
                (4, 2, 0, "OLS01001", "hint"),
            ),
            diagnostic(views, (2, 0, 7, "OLS05000", "a warning")),
        ]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code, report = self.gate(root, "test", FakeOdooLs(events))
        step = self.step(report)
        self.assertEqual((code, step["status"]), (1, "failed"))
        self.assertIn("2 odoo-ls finding(s)", step["reason"])
        found = gate.odoo_ls_findings(
            root / ".odoo-nix/gate/odoo-ls.json", root, [root / "custom/fixture_sale"]
        )
        self.assertEqual(
            found,
            [
                ("custom/fixture_sale/models.py", 10, 5, "OLS03002", "Unknown model"),
                ("custom/fixture_sale/views.xml", 1, 8, "OLS05000", "a warning"),
            ],
        )

    def test_findings_printed(self) -> None:
        root = self.on()
        uri = (root / "custom/fixture_sale/models.py").as_uri()
        events = [diagnostic(uri, (1, 9, 4, "OLS03002", "Unknown model"))]
        rc = common.load(PRODUCT, root)
        env = {"PATH": f"{self.server_dir}:{os.environ['PATH']}"}
        for fmt, line in (
            ("text", "custom/fixture_sale/models.py:10:5: OLS03002 Unknown model"),
            (
                "github",
                (
                    "::error file=custom/fixture_sale/models.py,line=10,col=5,"
                    "title=odoo-ls OLS03002::Unknown model"
                ),
            ),
        ):
            with self.subTest(fmt=fmt):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    gate.run_gate(
                        PRODUCT, rc, "test", runner=FakeOdooLs(events), env=env, fmt=fmt
                    )
                self.assertIn(line, out.getvalue().splitlines())

    def test_runs_with_no_tested_addon(self) -> None:
        root = self.project_with(
            "ide.enable = true\nide.odoo-ls = true\n",
            tail='\n[[tool.odoo-nix.untested]]\naddon = "fixture_sale"\n'
            'reason = "planted for the test"\n',
        )
        code, report = self.gate(root, "test", FakeOdooLs([]))
        self.assertEqual((code, self.step(report)["status"]), (0, "passed"))

    def test_switch_off(self) -> None:
        root = self.project_with("ide.enable = true\n")
        fake = FakeOdooLs([])
        _, report = self.gate(root, "test", fake)
        self.assertEqual(
            (self.step(report)["status"], self.step(report)["reason"]),
            ("skipped", "ide.odoo-ls is off"),
        )
        self.assertFalse(any("odoo_ls_server" in c for c in fake.calls))

    def test_no_config_or_no_output_is_the_environment(self) -> None:
        for config, events, reason in (
            (False, [], "no odools.toml"),
            (True, None, "odoo_ls_server wrote no .odoo-nix/gate/odoo-ls.json"),
        ):
            with self.subTest(reason=reason):
                root = self.on(config=config)
                code, report = self.gate(root, "test", FakeOdooLs(events))
                step = self.step(report)
                self.assertEqual((code, step["status"], step["exit"]), (3, "failed", 3))
                self.assertIn(reason, step["reason"])

    def test_server_failure(self) -> None:
        root = self.on()
        code, report = self.gate(root, "test", FakeOdooLs([], {"sh": 101}))
        step = self.step(report)
        self.assertEqual((code, step["status"], step["exit"]), (1, "failed", 101))
        self.assertIn(".odoo-nix/gate/odoo-ls.log", step["reason"])

    def test_no_server_is_the_environment(self) -> None:
        # Not sh's exit 127: the gate's own "not there", exit 3, as ctx.sh reports it.
        root = self.on()
        fake = FakeOdooLs([])
        code, report = self.gate(root, "test", fake, env={"PATH": str(self.tmp)})
        step = self.step(report)
        self.assertEqual((code, step["status"], step["exit"]), (3, "failed", 3))
        self.assertIn("odoo_ls_server is not there", step["reason"])
        self.assertFalse(any("odoo_ls_server" in c for c in fake.calls))

    def test_addon_repository_counts_only_its_addons(self) -> None:
        # The addons root is the checkout itself: .devenv/ and an OCA setup/ tree sit
        # under it and must not count.
        root = self.enable(
            self.addons(),
            "nix/pyproject.toml",
            "ide.enable = true\nide.odoo-ls = true\n",
            True,
            "",
        )
        events = [
            diagnostic((root / "fixture_a/models/m.py").as_uri(), (1, 0, 0, "A", "a")),
            diagnostic((root / "fixture_b/__init__.py").as_uri(), (2, 0, 0, "B", "b")),
            diagnostic((root / ".devenv/x/y.py").as_uri(), (1, 0, 0, "C", "c")),
            diagnostic(
                (root / "setup/fixture_a/odoo/addons/fixture_a/m.py").as_uri(),
                (1, 0, 0, "D", "d"),
            ),
            diagnostic((root / ".odoo-nix/odoo/x.py").as_uri(), (1, 0, 0, "E", "e")),
        ]
        code, report = self.gate(root, "test", FakeOdooLs(events))
        self.assertEqual(code, 1)
        self.assertIn("2 odoo-ls finding(s)", self.step(report)["reason"])
        addons = [root / "fixture_a", root / "fixture_b"]
        found = gate.odoo_ls_findings(
            root / ".odoo-nix/gate/odoo-ls.json", root, addons
        )
        self.assertEqual(
            [(f.path, f.code) for f in found],
            [("fixture_a/models/m.py", "A"), ("fixture_b/__init__.py", "B")],
        )


class AgreesWithOdooTestAll(GateCase):
    """``gate.tested`` and ``odoo test --all`` (testrun.all_modules) name the same
    addons."""

    def setUp(self) -> None:
        super().setUp()
        path = need_root(self) / "lib/odoo_nix_cli/testrun.py"
        if not path.is_file():
            self.skipTest("lib/odoo_nix_cli/testrun.py is not available")
        spec = importlib.util.spec_from_file_location("testrun", path)
        assert spec is not None and spec.loader is not None
        self.testrun = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.testrun)

    def untested(self, config: Path, addon: str) -> None:
        config.write_text(
            config.read_text()
            + f'\n[[tool.odoo-nix.untested]]\naddon = "{addon}"\nreason = "planted for the test"\n'
        )

    def test_both_shapes(self) -> None:
        cases = (
            ("standards-project", PRODUCT, "pyproject.toml", {}, "fixture_sale"),
            (
                "standards-addons",
                PRODUCT,
                "nix/pyproject.toml",
                {"ODOO_NIX_LOCAL_ADDONS": "."},
                "fixture_b",
            ),
        )
        for name, product, config, env, skip in cases:
            with self.subTest(fixture=name):
                root = self.profile_fixture(name, "recommended")
                rc = common.load(product, root)
                self.assertEqual(gate.tested(rc), self.testrun.all_modules(root, env))
                self.untested(root / config, skip)
                git(root, "commit", "-q", "-am", "untested")
                rc = common.load(product, root)
                if gate.tested(rc):
                    self.assertEqual(
                        gate.tested(rc), self.testrun.all_modules(root, env)
                    )
                self.assertNotIn(skip, gate.tested(rc))


class FakeServer:
    """The e2e gate's Odoo: running until ``exit_code`` says otherwise."""

    def __init__(self, exit_code: int | None = None):
        self.exit_code = exit_code
        self.terminated = False

    def poll(self) -> int | None:
        return 0 if self.terminated else self.exit_code

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        self.terminated = True


class E2E(GateCase):
    """``gate e2e``: under ``tests.e2e-suite``, the deployable build and the suite (nix
    build, faked), a throwaway cluster, the modules installed, the server until its
    health answers, then the suite with ``E2E_MODE=ci``."""

    SETTINGS = (
        'tests.e2e-suite = "custom/fixture_app"\n'
        'tests.e2e-modules = ["fixture_demo"]\n'
        'tests.e2e-dev-mode = "xml"\n'
    )

    def e2e_project(
        self, settings: str = SETTINGS, modules_txt: str | None = None
    ) -> Path:
        root = self.project()
        config = root / "pyproject.toml"
        config.write_text(
            config.read_text().replace(
                "[tool.odoo-nix]\n", f"[tool.odoo-nix]\n{settings}", 1
            )
        )
        if modules_txt is not None:
            (root / "modules.txt").write_text(modules_txt)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "e2e")
        return root

    def suite(self, root: Path) -> Path:
        """What `nix build .#e2e` leaves (the build itself is faked)."""
        command = root / ".odoo-nix/e2e/suite/bin/fixture-e2e"
        command.parent.mkdir(parents=True, exist_ok=True)
        command.write_text("#!/bin/sh\n")
        command.chmod(0o755)
        return command

    def run_e2e(
        self,
        root: Path,
        fake: Fake,
        server: FakeServer | None = None,
        healthy: bool = True,
    ) -> tuple[int, dict, list[list[str]], list[str]]:
        spawned: list[list[str]] = []
        probed: list[str] = []
        srv = server or FakeServer()

        def spawn(argv, cwd, env, log):
            spawned.append([str(a) for a in argv])
            return srv

        def probe(url: str) -> bool:
            probed.append(url)
            return healthy

        code, report = self.gate(
            root,
            "e2e",
            fake,
            spawn=spawn,
            probe=probe,
            health_timeout=0.05,
            health_interval=0.01,
        )
        return code, report, spawned, probed

    def test_off_without_a_suite(self) -> None:
        root = self.project()
        fake = Fake()
        code, report = self.gate(root, "e2e", fake)
        self.assertEqual(code, 0)
        self.assertEqual(
            {s["reason"] for s in report["steps"]}, {"tests.e2e-suite is unset"}
        )
        self.assertEqual(fake.calls, [])

    def test_runs_the_suite_against_the_build(self) -> None:
        root = self.e2e_project(
            modules_txt="fixture_sale\n# a comment\n\nfixture_demo\n"
        )
        suite = self.suite(root)
        fake = Fake()
        code, report, spawned, probed = self.run_e2e(root, fake)
        self.assertEqual(code, 0, report)
        self.assertEqual(
            self.steps(report),
            {
                "modules": "passed",
                "postgres": "passed",
                "build": "passed",
                "install": "passed",
                "serve": "passed",
                "browser": "passed",
            },
        )
        names = [" ".join(c[:2]) for c in fake.calls]
        self.assertEqual(
            names,
            [
                "odoo-nix-db-nocow prepare",
                "initdb -D",
                "pg_ctl -D",
                "nix build",
                "nix build",
                "odoo-e2e-server -d",
                "fixture-e2e",
                "pg_ctl -D",
            ],
        )
        # The cluster's own port, whatever PGPORT says.
        start = fake.calls[2]
        self.assertIn("-p 5432", start[start.index("-o") + 1])
        self.assertEqual(fake.calls[3][-1], ".#e2eServer")
        self.assertEqual(fake.calls[4][-1], ".#e2e")
        install = fake.calls[5]
        # modules.txt's, then tests.e2e-modules, once each.
        self.assertEqual(install[install.index("-i") + 1], "fixture_sale,fixture_demo")
        self.assertIn("--stop-after-init", install)
        self.assertEqual(install[install.index("--db_port") + 1], "5432")
        # The server: its own ports, the e2e database only, --dev from the settings.
        (serve,) = spawned
        self.assertIn("--dev=xml", serve)
        self.assertEqual(serve[serve.index("--db-filter") + 1], "^e2e$")
        port = serve[serve.index("--http-port") + 1]
        self.assertEqual(probed[0], f"http://127.0.0.1:{port}/web/health")
        # The suite: CI mode, against that server, reporting under .odoo-nix/e2e/report.
        env = fake.envs[6]
        self.assertEqual(fake.calls[6], [suite.name])
        self.assertEqual(env["E2E_MODE"], "ci")
        self.assertEqual(env["E2E_BASE_URL"], f"http://127.0.0.1:{port}")
        self.assertTrue(env["E2E_OUTPUT_DIR"].endswith(".odoo-nix/e2e/report"))

    def test_installable_addons_without_modules_txt(self) -> None:
        root = self.e2e_project(settings=self.SETTINGS + 'shape = "project"\n')
        git(root, "rm", "-q", "modules.txt")
        git(root, "commit", "-q", "-m", "no modules.txt")
        self.suite(root)
        fake = Fake()
        code, report, _, _ = self.run_e2e(root, fake)
        self.assertEqual(code, 0, report)
        install = next(c for c in fake.calls if c[0] == "odoo-e2e-server")
        self.assertEqual(install[install.index("-i") + 1], "fixture_sale,fixture_demo")

    def test_a_failed_test_fails_the_gate_and_stops_everything(self) -> None:
        root = self.e2e_project()
        self.suite(root)
        server = FakeServer()
        fake = Fake({"fixture-e2e": 1})
        code, report, _, _ = self.run_e2e(root, fake, server=server)
        self.assertEqual((code, report["status"]), (1, "failed"))
        self.assertEqual(self.steps(report)["browser"], "failed")
        self.assertTrue(server.terminated)
        self.assertEqual((fake.calls[-1][0], fake.calls[-1][-1]), ("pg_ctl", "stop"))

    def test_steps_after_a_failure_are_skipped(self) -> None:
        root = self.e2e_project()
        fake = Fake({"nix build": 1})
        code, report, spawned, _ = self.run_e2e(root, fake)
        self.assertEqual(code, 1)
        steps = self.steps(report)
        self.assertEqual(steps["build"], "failed")
        for name in ("install", "serve", "browser"):
            self.assertEqual(steps[name], "skipped")
        self.assertEqual(spawned, [])

    def test_a_server_that_exits_or_never_answers(self) -> None:
        root = self.e2e_project()
        self.suite(root)
        code, report, _, _ = self.run_e2e(
            root, Fake(), server=FakeServer(exit_code=255)
        )
        self.assertEqual(code, 1)
        serve = next(s for s in report["steps"] if s["name"] == "serve")
        self.assertIn("Odoo exited 255", serve["reason"])
        self.assertEqual(self.steps(report)["browser"], "skipped")

        code, report, _, probed = self.run_e2e(root, Fake(), healthy=False)
        self.assertEqual(code, 1)
        serve = next(s for s in report["steps"] if s["name"] == "serve")
        self.assertIn("did not answer", serve["reason"])
        self.assertTrue(probed)

    def test_no_suite_command_is_the_environment(self) -> None:
        root = self.e2e_project()
        code, report, _, _ = self.run_e2e(root, Fake())
        self.assertEqual(code, 3)
        self.assertEqual(self.steps(report)["browser"], "failed")

    def test_the_gate_is_on_with_a_suite(self) -> None:
        from odoo_nix_tools import context

        on = {"tests": True}
        facts = {"installable": ["a"]}
        self.assertIn(
            "e2e", context.gates(on, {"tests": {"e2e-suite": "custom/app"}}, facts)
        )
        self.assertNotIn("e2e", context.gates(on, {"tests": {}}, facts))
        self.assertNotIn(
            "e2e", context.gates({"tests": False}, {"tests": {"e2e-suite": "x"}}, facts)
        )
