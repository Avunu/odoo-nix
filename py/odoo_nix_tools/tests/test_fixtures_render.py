"""Both fixtures under every profile, through ``sync --write --offline`` and ``--check``
(DESIGN.md §7.2 test_fixtures_render), and the fixtures the package ships.

The addons fixture's table is in ``nix/pyproject.toml`` (core CR1, ``hooks.config_file``).
"""

from __future__ import annotations

import importlib.util
import json
import os
import unittest
from pathlib import Path

import yaml
from odoo_nix_tools.product import PRODUCT
from standards_core.testing import conformance
from support import PACKAGE, SyncCase, need_root, run_cli

FIXTURES = ("standards-project", "standards-addons")
PROFILES = ("minimal", "recommended", "example-org")
# What sync writes under an org profile that turns every module on, per fixture.
WHOLE = {
    ".editorconfig",
    ".ruff.toml",
    ".pylintrc",
    ".pylintrc-mandatory",
    "prettier.config.cjs",
    "eslint.config.cjs",
    ".pre-commit-config.yaml",
    "committed.toml",
    ".github/dependabot.yml",
    ".github/zizmor.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/pr-policy.yml",
    ".github/workflows/deps.yml",
    # ports
    ".github/workflows/port.yml",
    ".claude/skills/port/SKILL.md",
    # ide.agents
    "CLAUDE.md",
    ".claude/settings.json",
}
MERGED = {"tools/pyproject.toml", "package.json"}
LOCKS = {"tools/uv.lock", "pnpm-lock.yaml"}
SEEDS = {"checklog-odoo.cfg", ".git-blame-ignore-revs"}
# The sentinel blocks: (path, begin marker). dev-shell's are in every profile.
DEV_SHELL_BLOCKS = (
    ("flake.nix", "# >>> odoo-nix: inputs (managed) >>>"),
    (".gitignore", "# >>> odoo-nix: dev-shell (managed) >>>"),
)
AGENTS_BLOCK = ("AGENTS.md", "<!-- odoo-nix:begin agents -->")
IDE_LEAF = '"python.languageServer": "None"'
IDE_EXTENSION = "charliermarsh.ruff"
# A leaf the dev shell seeds (data/ide/vscode.json), which the project fixture has.
SEED_LEAF = '"python.defaultInterpreterPath"'


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


class Matrix(SyncCase):
    def synced(self, name: str, profile: str) -> Path:
        root = self.profile_fixture(name, profile)
        self.write(root)
        self.commit(root)
        return root

    def test_write_check_and_idempotence(self) -> None:
        for name in FIXTURES:
            for profile in PROFILES:
                with self.subTest(fixture=name, profile=profile):
                    root = self.synced(name, profile)
                    before = snapshot(root)
                    self.write(root)
                    self.assertEqual(snapshot(root), before)
                    self.check(root)
                    files = set(before)
                    for path, marker in DEV_SHELL_BLOCKS:
                        self.assertIn(marker, before[path].decode(), path)
                    has_agents = (
                        AGENTS_BLOCK[1] in before.get("AGENTS.md", b"").decode()
                    )
                    self.assertEqual(has_agents, profile == "example-org")
                    self.assertEqual(
                        ".claude/settings.json" in before, profile == "example-org"
                    )
                    has_ide = (
                        IDE_LEAF in before.get(".vscode/settings.json", b"").decode()
                    )
                    self.assertEqual(has_ide, profile == "example-org")
                    if has_ide and name == "standards-addons":
                        # Sync made the editor files, so they carry the dev shell's
                        # seed, which it writes only into a missing file (O9-16).
                        self.assertIn(
                            SEED_LEAF, before[".vscode/settings.json"].decode()
                        )
                        self.assertIn(
                            "Odoo.odoo", before[".vscode/extensions.json"].decode()
                        )
                    if has_ide and name == "standards-project":
                        # The fixture's Odoo.serverConfigPath is forbidden (bd59032).
                        self.assertNotIn(
                            b"Odoo.serverConfigPath", before[".vscode/settings.json"]
                        )
                    if profile == "minimal":
                        self.assertFalse((WHOLE | MERGED | LOCKS) & files)
                    else:
                        self.assertLessEqual(MERGED | LOCKS | SEEDS, files)
                    if profile == "example-org":
                        self.assertLessEqual(WHOLE, files)
                        self.assertIn("SECURITY.md", files)
                        # The profile retires the addon repositories' mirror workflow.
                        self.assertNotIn(".github/workflows/mirror.yml", files)
                        release = ".github/workflows/release.yml"
                        self.assertEqual(release in files, name == "standards-addons")

    def test_workflow_names(self) -> None:
        root = self.synced("standards-addons", "example-org")
        for path, name in (
            ("ci.yml", "ci"),
            ("pr-policy.yml", "pr-policy"),
            ("release.yml", "release"),
            ("deps.yml", "deps"),
            ("port.yml", "port"),
        ):
            with self.subTest(workflow=path):
                doc = yaml.safe_load((root / ".github/workflows" / path).read_text())
                self.assertEqual(doc["name"], name)
                for job in doc["jobs"].values():
                    self.assertRegex(
                        job["uses"],
                        r"^[a-z]+/odoo-nix/\.github/workflows/odoo-[a-z-]+\.yml@[0-9a-f]{40}$",
                    )
        ci = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
        # `on:` reads as True in YAML 1.1.
        self.assertEqual(ci[True]["push"]["branches"], ["develop"])
        self.assertEqual({j["name"] for j in ci["jobs"].values()}, {"ci"})
        release = yaml.safe_load((root / ".github/workflows/release.yml").read_text())
        self.assertEqual(release["jobs"]["release"]["with"]["release-branch"], "18.0")
        self.assertEqual(
            release["jobs"]["release"]["with"]["client-id"],
            "${{ vars.EXAMPLE_CI_APP_ID }}",
        )
        # The test gate runs the pull request's code: the read-only submodule App, never the
        # CI App's key.
        test = ci["jobs"]["test"]
        self.assertEqual(
            test["with"]["submodule-client-id"], "${{ vars.EXAMPLE_SUBMODULE_APP_ID }}"
        )
        self.assertNotIn("client-id", test["with"])
        self.assertEqual(
            test["secrets"],
            {
                "SUBMODULE_PRIVATE_KEY": "${{ secrets.EXAMPLE_SUBMODULE_PRIVATE_KEY }}",
                "NIX_CACHE_URL": "${{ secrets.NIX_CACHE_URL }}",
            },
        )
        self.assertNotIn(
            "EXAMPLE_CI_PRIVATE_KEY", (root / ".github/workflows/ci.yml").read_text()
        )
        # ci.nix-cache: the test gate reads the cache and asks for no OIDC token; the
        # cache job, after the gates, pushes on the integration branch's push and schedule.
        cache_in = {
            "nix-cache": "${{ vars.NIX_CACHE_AUDIENCE && format('niks3:{0}', "
            "vars.NIX_CACHE_AUDIENCE) || '' }}",
            "nix-cache-key": "${{ vars.NIX_CACHE_KEY }}",
        }
        self.assertLessEqual(cache_in.items(), test["with"].items())
        self.assertEqual(test["permissions"], {"contents": "read"})
        cache = ci["jobs"]["cache"]
        self.assertEqual(cache["needs"], ["lint", "test"])
        self.assertEqual(
            cache["if"],
            "${{ github.event_name == 'push' || github.event_name == 'schedule' }}",
        )
        self.assertEqual(
            cache["permissions"], {"contents": "read", "id-token": "write"}
        )
        self.assertIn("/odoo-cache.yml@", cache["uses"])
        self.assertLessEqual(cache_in.items(), cache["with"].items())
        self.assertEqual(cache["with"]["integration-branch"], "develop")
        self.assertEqual(
            cache["secrets"],
            {
                "SUBMODULE_PRIVATE_KEY": "${{ secrets.EXAMPLE_SUBMODULE_PRIVATE_KEY }}",
                "NIX_CACHE_URL": "${{ secrets.NIX_CACHE_URL }}",
            },
        )
        deps = yaml.safe_load((root / ".github/workflows/deps.yml").read_text())
        self.assertEqual(
            deps["jobs"]["deps"]["secrets"],
            {"APP_PRIVATE_KEY": "${{ secrets.EXAMPLE_CI_PRIVATE_KEY }}"},
        )
        self.assertNotIn("submodule-client-id", deps["jobs"]["deps"]["with"])

    def test_autofix_is_off_until_asked_for(self) -> None:
        root = self.profile_fixture("standards-addons", "example-org")
        self.write(root)
        path = root / ".github/workflows/autofix.yml"
        self.assertFalse(path.exists())
        config = root / "nix/pyproject.toml"
        text = config.read_text()
        table = "[tool.odoo-nix.ci]\n"
        config.write_text(
            text.replace(table, table + "autofix = true\n")
            if table in text
            else f"{text}\n{table}autofix = true\n"
        )
        self.commit(root)
        self.write(root)
        job = yaml.safe_load(path.read_text())["jobs"]["autofix"]
        self.assertIn("/odoo-autofix.yml@", job["uses"])
        self.assertEqual(job["permissions"]["contents"], "write")
        self.assertEqual(job["with"]["client-id"], "${{ vars.EXAMPLE_CI_APP_ID }}")
        self.assertEqual(
            job["secrets"],
            {"APP_PRIVATE_KEY": "${{ secrets.EXAMPLE_CI_PRIVATE_KEY }}"},
        )

    def test_ports(self) -> None:
        root = self.synced("standards-addons", "example-org")
        text = (root / ".github/workflows/port.yml").read_text()
        doc = yaml.safe_load(text)
        on = doc[True]
        self.assertEqual(
            on["pull_request"],
            {"types": ["closed", "labeled"], "branches": ["develop"]},
        )
        self.assertEqual(on["workflow_run"]["branches"], ["port/**"])
        for name in on["workflow_run"]["workflows"]:
            caller = root / ".github/workflows" / f"{name}.yml"
            self.assertEqual(yaml.safe_load(caller.read_text())["name"], name)
        job = doc["jobs"]["port"]
        self.assertEqual(job["with"]["client-id"], "${{ vars.EXAMPLE_CI_APP_ID }}")
        self.assertEqual(job["with"]["merge-method"], "squash")
        self.assertEqual(
            job["with"]["pull-request"],
            "${{ inputs.pull-request || github.event.pull_request.number || '' }}",
        )
        self.assertEqual(
            job["secrets"], {"APP_PRIVATE_KEY": "${{ secrets.EXAMPLE_CI_PRIVATE_KEY }}"}
        )
        skill = (root / ".claude/skills/port/SKILL.md").read_text()
        self.assertTrue(skill.startswith("---\nname: port\n"))

    def test_project_submodule_app(self) -> None:
        root = self.synced("standards-project", "example-org")
        deps = yaml.safe_load((root / ".github/workflows/deps.yml").read_text())
        self.assertEqual(
            deps["jobs"]["deps"]["with"]["submodule-client-id"],
            "${{ vars.EXAMPLE_SUBMODULE_APP_ID }}",
        )
        self.assertEqual(
            deps["jobs"]["deps"]["secrets"],
            {
                "APP_PRIVATE_KEY": "${{ secrets.EXAMPLE_CI_PRIVATE_KEY }}",
                "SUBMODULE_PRIVATE_KEY": "${{ secrets.EXAMPLE_SUBMODULE_PRIVATE_KEY }}",
            },
        )
        ci = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
        self.assertNotIn("APP_PRIVATE_KEY", ci["jobs"]["test"].get("secrets", {}))

    def test_submodule_app_is_never_the_ci_app(self) -> None:
        # Refused before anything renders: the CI App's key would reach the jobs that run
        # the repository's code (odoo-test.yml's test, project-update-plan).
        for key in ("app-id", "private-key"):
            with self.subTest(key=key):
                root = self.profile_fixture("standards-project", "example-org")
                same = {
                    "app-id": "EXAMPLE_SUBMODULE_APP_ID",
                    "private-key": "EXAMPLE_SUBMODULE_PRIVATE_KEY",
                }
                same[key] = {
                    "app-id": "EXAMPLE_CI_APP_ID",
                    "private-key": "EXAMPLE_CI_PRIVATE_KEY",
                }[key]
                with (root / "pyproject.toml").open("a") as f:
                    f.write(
                        "\n[tool.odoo-nix.ci.submodule-app]\n"
                        + "".join(f'{k} = "{v}"\n' for k, v in same.items())
                    )
                code, out = self.write(root, ok=False)
                self.assertEqual(code, 2, out)
                self.assertIn(f"ci.submodule-app names the CI App's {key}", out)
                self.assertFalse((root / ".github/workflows/ci.yml").exists())

    def test_the_test_gate_can_have_runners_of_its_own(self) -> None:
        root = self.synced("standards-project", "recommended")
        path = root / ".github/workflows/ci.yml"
        jobs = yaml.safe_load(path.read_text())["jobs"]
        shared = jobs["lint"]["with"]["runs-on"]
        self.assertEqual(jobs["test"]["with"]["runs-on"], shared)
        config = root / "pyproject.toml"
        text = config.read_text()
        table = "[tool.odoo-nix.ci]\n"
        line = 'test-runs-on = ["self-hosted", "fast"]\n'
        config.write_text(
            text.replace(table, table + line)
            if table in text
            else f"{text}\n{table}{line}"
        )
        self.commit(root)
        self.write(root)
        jobs = yaml.safe_load(path.read_text())["jobs"]
        self.assertEqual(jobs["test"]["with"]["runs-on"], '["self-hosted","fast"]')
        self.assertEqual(jobs["lint"]["with"]["runs-on"], shared)

    def test_project_update_schedule(self) -> None:
        root = self.synced("standards-project", "recommended")
        deps = yaml.safe_load((root / ".github/workflows/deps.yml").read_text())
        self.assertEqual(deps[True]["schedule"], [{"cron": "0 6 * * 1"}])
        self.assertEqual(deps["jobs"]["deps"]["with"]["shape"], "project")
        self.assertNotIn("client-id", deps["jobs"]["deps"]["with"])
        ci = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
        self.assertEqual(ci[True]["push"]["branches"], ["main"])
        # No ci.nix-cache: no cache job, and the test gate passes no cache.
        self.assertNotIn("cache", ci["jobs"])
        self.assertNotIn("nix-cache", ci["jobs"]["test"]["with"])
        self.assertNotIn("NIX_CACHE_URL", ci["jobs"]["test"].get("secrets", {}))

    def test_dependabot_branches_and_local_region(self) -> None:
        root = self.synced("standards-addons", "recommended")
        path = root / ".github/dependabot.yml"
        doc = yaml.safe_load(path.read_text())
        self.assertEqual(
            [(u["package-ecosystem"], u["target-branch"]) for u in doc["updates"]],
            [
                ("github-actions", "develop"),
                ("nix", "develop"),
                ("github-actions", "17.0"),
                ("nix", "17.0"),
            ],
        )
        entry = (
            "  - package-ecosystem: npm\n"
            "    directory: /fixture_b/static\n"
            '    target-branch: "17.0"\n'
            "    schedule:\n"
            "      interval: weekly\n"
        )
        path.write_text(
            path.read_text().replace(
                "  # odoo-nix:local-begin updates\n",
                "  # odoo-nix:local-begin updates\n" + entry,
            )
        )
        self.write(root)
        self.assertIn(entry, path.read_text())
        self.check(root)
        # A region entry with a managed entry's key is exit 2.
        path.write_text(
            path.read_text().replace("npm", "nix").replace("/fixture_b/static", "/")
        )
        code, text = self.check(root, ok=False)
        self.assertEqual(code, 2, text)

    def test_minimal_after_recommended_retracts(self) -> None:
        for name in FIXTURES:
            with self.subTest(fixture=name):
                root = self.synced(name, "example-org")
                config = root / (
                    "pyproject.toml"
                    if name == "standards-project"
                    else "nix/pyproject.toml"
                )
                config.write_text(
                    config.read_text().replace('"./.standards-profile"', '"minimal"')
                )
                self.write(root)
                files = snapshot(root)
                left = set(files)
                self.assertFalse(
                    left & (WHOLE | MERGED | LOCKS), left & (WHOLE | MERGED | LOCKS)
                )
                # The README is never sync's, and the editor leaves go; dev-shell's blocks and
                # the leaves the dev shell seeds stay.
                self.assertEqual(
                    files["README.md"],
                    (
                        need_root(self) / "tests/fixtures" / name / "README.md"
                    ).read_bytes(),
                )
                for path, marker in DEV_SHELL_BLOCKS:
                    self.assertIn(marker, files[path].decode(), path)
                if name == "standards-project":
                    settings = files[".vscode/settings.json"].decode()
                    self.assertNotIn(IDE_LEAF, settings)
                    self.assertIn(SEED_LEAF, settings)
                    extensions = files[".vscode/extensions.json"].decode()
                    self.assertNotIn(IDE_EXTENSION, extensions)
                    self.assertIn("Odoo.odoo", extensions)
                else:
                    # The editor files sync made for ide hold nothing of sync's now;
                    # the seed it wrote with them stays, as the shell's would.
                    for path in (".vscode/settings.json", ".vscode/extensions.json"):
                        if path in files:
                            self.assertNotIn(IDE_EXTENSION, files[path].decode())
                            self.assertNotIn(IDE_LEAF, files[path].decode())
                    if ".vscode/settings.json" in files:
                        self.assertIn(
                            SEED_LEAF, files[".vscode/settings.json"].decode()
                        )
                self.assertNotIn(".github/workflows/release.yml", left)
                # The org profile's [[extra-files]] leave with it: switching to minimal
                # leaves SECURITY.md, which no profile names any more.
                # The seeds are the checkout's.
                self.assertLessEqual(SEEDS, left)
                self.assertIn(".envrc", left)
                self.commit(root)
                self.check(root)


class Defects(SyncCase):
    def test_missing_readme(self) -> None:
        root = self.profile_fixture(
            "standards-addons", "example-org", {"fixture_b/README.md": None}
        )
        code, text = self.write(root, ok=False)
        self.assertEqual(code, 1, text)
        self.commit(root)
        code, text = self.check(root, ok=False)
        self.assertEqual(code, 1, text)
        self.assertIn("fixture_b has no README.md", text)

    def test_hand_edited_tools_project(self) -> None:
        root = self.profile_fixture("standards-project", "recommended")
        self.write(root)
        self.commit(root)
        path = root / "tools/pyproject.toml"
        path.write_text(path.read_text().replace('"prek==0.5.7"', '"prek==0.6.0"'))
        code, text = self.check(root, ok=False)
        self.assertEqual(code, 1, text)
        self.assertIn("tools/uv.lock predates tools/pyproject.toml", text)

    def test_exit_codes(self) -> None:
        root = self.profile_fixture("standards-project", "recommended")
        config = root / "pyproject.toml"
        config.write_text(
            config.read_text() + '\n[tool.odoo-nix.python-lint]\nextra-select = "B"\n'
        )
        code, text = self.check(root, ok=False)
        self.assertEqual(code, 2, text)
        outside = self.tmp / "not-a-checkout"
        outside.mkdir()
        code, out, err = run_cli("sync", "--check", cwd=outside)
        self.assertEqual(code, 3, out + err)


class ShippedFixtures(unittest.TestCase):
    def test_generated_from_the_tree(self) -> None:
        repo = need_root(self)
        script = PACKAGE / "scripts" / "gen_fixture_data.py"
        if not script.is_file():
            self.skipTest("scripts/ is not in the package build")
        spec = importlib.util.spec_from_file_location("gen_fixture_data", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name in module.FIXTURES:
            with self.subTest(fixture=name):
                shipped = json.loads(
                    (Path(PRODUCT.data_root) / "fixtures" / f"{name}.json").read_text()
                )
                self.assertEqual(shipped, module.build(repo, name))

    def test_product_fixtures(self) -> None:
        self.assertEqual(list(PRODUCT.fixtures), ["project", "addons"])
        for name, config in (
            ("project", "pyproject.toml"),
            ("addons", "nix/pyproject.toml"),
        ):
            with self.subTest(name):
                files = PRODUCT.fixtures[name].files
                self.assertNotIn("[tool.odoo-nix]", files[config])
                for path in (
                    "flake.nix",
                    "flake.lock",
                    config,
                    "tools/uv.lock",
                    "pnpm-lock.yaml",
                ):
                    self.assertIn(path, files)
        self.assertNotIn("pyproject.toml", PRODUCT.fixtures["addons"].files)
        # The project's table is the profile alone (the core turns on what releases
        # needs, CR8); the addons fixture's carries its two-branch Dependabot subtable.
        self.assertEqual(PRODUCT.fixtures["project"].table, "")
        table = PRODUCT.fixtures["addons"].table
        self.assertTrue(table.startswith("\n[tool.odoo-nix.dependabot]\n"), table)
        self.assertIn('target-branches = ["develop", "17.0"]\n', table)

    def test_conformance_render_and_ci_parts(self) -> None:
        # The render part, then the CI part: under develop+series the fixture's ci.yml
        # and pr-policy.yml run on push to the integration branch.
        saved = dict(os.environ)
        try:
            self.assertEqual(conformance.check(PRODUCT), [])
        finally:
            os.environ.clear()
            os.environ.update(saved)


if __name__ == "__main__":
    unittest.main()
