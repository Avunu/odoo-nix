"""The ``production`` branching of a project (DESIGN.md §2.2; release.py, releaseplease.py):
the branching model, release-please's config and manifest, the managed files a sync
renders for it, the pull-request rules, the doctor rows and the refusals."""

from __future__ import annotations

import json
import subprocess
import unittest
from typing import Any

from odoo_nix_tools import policy, release, releaseplease
from odoo_nix_tools.product import PRODUCT
from standards_core.commands.policy import PrContext, Rules
from standards_core.common import repo_policy
from standards_core.common.report import ConfigError
from support import SyncCase, TempRepos, git, need_root, run_cli

ADDONS = [
    {"name": "ab_core", "path": "custom/ab_core", "installable": True},
    {"name": "ab_demo", "path": "custom/ab_demo", "installable": True},
]
MANIFEST = '{"name": "%s", "version": "%s", "license": "AGPL-3"}\n'
PROJECT_TABLE = """
[tool.odoo-nix.releases]
branching = "production"
leave-out = ["fixture_legacy"]
"""


class Model(unittest.TestCase):
    def test_registered(self) -> None:
        self.assertIn(release.PRODUCTION, PRODUCT.branching)

    def test_the_branch_it_derives(self) -> None:
        b = PRODUCT.branching[release.PRODUCTION]
        self.assertEqual(b.integration({}), "main")
        self.assertEqual(b.release_branch({}, {"shape": "project"}), "production")
        self.assertEqual(b.release_pattern, "refs/heads/production")
        self.assertEqual(b.flow, "none")
        self.assertFalse(b.tags)

    def test_the_release_ruleset_is_the_production_branchs(self) -> None:
        cfg: dict[str, Any] = {
            "shape": "project",
            "series": "18.0",
            "integration-branch": "main",
            "releases": {"enable": True, "branching": "production"},
            "repo-policy": {"release-bypass": "integration:7"},
        }
        modules = {"releases": True, "repo-policy": True}
        vals = repo_policy.values(
            PRODUCT, cfg, modules, [], release_branch="production"
        )
        self.assertEqual(vals["release_pattern"], "refs/heads/production")
        self.assertEqual(vals["release_label"], "production")
        # Not a post-merge bump: the integration ruleset keeps no bypass actor.
        self.assertEqual(vals["integration_bypass"], [])

    def test_release_as_is_allowed(self) -> None:
        scheme = PRODUCT.version_schemes["odoo-series"]
        text = "fix(ab_core): x\n\nRelease-As: 0.3.0\n"
        self.assertEqual(
            scheme.message_problems(
                text, {"releases": {"branching": "production"}}, {}
            ),
            [],
        )


class Config(unittest.TestCase):
    def test_one_package_for_the_project(self) -> None:
        cfg = releaseplease.production_config(["custom/ab_demo"])
        self.assertEqual(list(cfg["packages"]), ["."])
        self.assertEqual(cfg["packages"]["."]["exclude-paths"], ["custom/ab_demo"])
        self.assertEqual(
            (
                cfg["release-type"],
                cfg["include-v-in-tag"],
                cfg["include-component-in-tag"],
            ),
            ("simple", True, False),
        )
        # The release PR's title passes the commit rules (scope `release`).
        self.assertEqual(
            cfg["pull-request-title-pattern"], "chore(release): release ${version}"
        )

    def test_the_manifest_follows_version_txt(self) -> None:
        self.assertEqual(releaseplease.production_manifest(None), {".": "0.0.0"})

    def test_leave_out_names_must_be_addons(self) -> None:
        cfg = {"releases": {"leave-out": ["ab_demo", "ab_gone"]}}
        with self.assertRaisesRegex(ConfigError, "ab_gone"):
            release.leave_out_paths(cfg, {"addons": ADDONS})
        found = release.leave_out_paths(
            {"releases": {"leave-out": ["ab_demo"]}}, {"addons": ADDONS}
        )
        self.assertEqual(found, ["custom/ab_demo"])


class VersionFile(TempRepos):
    def test_read_and_refused(self) -> None:
        root = self.make_tree({"version.txt": "0.3.1\n"})
        self.assertEqual(releaseplease.production_manifest(root), {".": "0.3.1"})
        (root / "version.txt").write_text("v1\n")
        with self.assertRaisesRegex(ConfigError, "not x.y.z"):
            releaseplease.production_manifest(root)


class PrCheck(TempRepos):
    """Under production versions and release-please's files move in its PR only."""

    def setUp(self) -> None:
        super().setUp()
        self.root = self.make_tree(
            {
                "custom/ab_core/__manifest__.py": MANIFEST % ("A", "18.0.0.1.0"),
                "custom/ab_core/migrations/0.0.0/post.py": "",
                "version.txt": "0.1.0\n",
            }
        )
        git(self.root, "branch", "-m", "main")
        git(self.root, "checkout", "-q", "-b", "topic")
        self.head = git(self.root, "rev-parse", "HEAD").strip()

    def check(self, head_ref: str, changed: list[str], base: str = "main") -> list[str]:
        rules = Rules(
            scheme=PRODUCT.version_schemes["odoo-series"],
            cfg={"releases": {"branching": "production"}, "series": "18.0"},
            facts={"series": "18.0"},
            integration=base,
        )

        def show(rev: str, path: str) -> str | None:
            try:
                return git(self.root, "show", f"{rev}:{path}")
            except subprocess.CalledProcessError:
                return None

        # The head is whatever the working tree holds after the edits below.
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "feat(ab_core): x", "--allow-empty")
        head = git(self.root, "rev-parse", "HEAD").strip()
        pr = PrContext(
            root=self.root,
            base_ref=base,
            head_sha=head,
            head_ref=head_ref,
            title="feat(ab_core): x",
            author="someone",
            rules=rules,
            show=show,
            changed=lambda: changed,
        )
        return policy.pr_checks(pr)

    def test_a_hand_move_of_a_manifest_version_is_refused(self) -> None:
        manifest = self.root / "custom/ab_core/__manifest__.py"
        manifest.write_text(MANIFEST % ("A", "18.0.0.2.0"))
        found = self.check("topic", ["custom/ab_core/__manifest__.py"])
        self.assertEqual(len(found), 1)
        self.assertIn(
            "release-please's release PR sets every addon's version", found[0]
        )

    def test_the_release_pr_moves_it(self) -> None:
        manifest = self.root / "custom/ab_core/__manifest__.py"
        manifest.write_text(MANIFEST % ("A", "18.0.0.2.0"))
        found = self.check(
            release.rp_branch("main"),
            ["custom/ab_core/__manifest__.py", "version.txt", "CHANGELOG.md"],
        )
        self.assertEqual(found, [])

    def test_release_please_files_are_refused_elsewhere(self) -> None:
        found = self.check("topic", ["version.txt", "CHANGELOG.md", "README.md"])
        self.assertEqual(len(found), 2)
        self.assertIn("version.txt: release-please writes it", found[0])

    def test_the_pull_request_that_adopts_the_branching_adds_them(self) -> None:
        git(self.root, "checkout", "-q", "main")
        git(self.root, "rm", "-q", "version.txt")
        git(self.root, "commit", "-qm", "chore: releases by hand")
        git(self.root, "checkout", "-q", "-B", "topic")
        (self.root / "version.txt").write_text("0.0.0\n")
        (self.root / ".release-please-manifest.json").write_text('{".": "0.0.0"}\n')
        found = self.check("topic", ["version.txt", ".release-please-manifest.json"])
        self.assertEqual(found, [])

    def test_release_please_files_need_the_base_branch(self) -> None:
        found = self.check("topic", ["version.txt"], base="gone")
        self.assertEqual(len(found), 1)
        self.assertIn("'gone' is not fetched", found[0])

    def test_a_new_script_in_a_version_folder_is_refused(self) -> None:
        for rel in ("custom/ab_core/migrations/18.0.0.2.0/post.py",):
            path = self.root / rel
            path.parent.mkdir(parents=True)
            path.write_text("")
        found = self.check("topic", ["custom/ab_core/migrations/18.0.0.2.0/post.py"])
        self.assertEqual(len(found), 1)
        self.assertIn("migrations/next/", found[0])

    def test_a_base_branch_that_is_not_fetched_is_said(self) -> None:
        path = self.root / "custom/ab_core/migrations/18.0.0.2.0/post.py"
        path.parent.mkdir(parents=True)
        path.write_text("")
        found = self.check(
            "topic", ["custom/ab_core/migrations/18.0.0.2.0/post.py"], base="gone"
        )
        self.assertEqual(len(found), 1)
        self.assertIn("'gone' is not fetched", found[0])

    def test_next_and_the_every_upgrade_folder_are_fine(self) -> None:
        for rel in (
            "custom/ab_core/migrations/next/post.py",
            "custom/ab_core/migrations/0.0.0/pre.py",
        ):
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("")
        found = self.check(
            "topic",
            [
                "custom/ab_core/migrations/next/post.py",
                "custom/ab_core/migrations/0.0.0/pre.py",
            ],
        )
        self.assertEqual(found, [])


class ProductionSync(SyncCase):
    """The project fixture under example-org with ``branching = "production"``."""

    def project(self, table: str = PROJECT_TABLE, version: str | None = None) -> None:
        repo = need_root(self)
        config = (repo / "tests/fixtures/standards-project/pyproject.toml").read_text()
        config = config.replace(
            'profile = "recommended"', 'profile = "./.standards-profile"'
        )
        edit: dict[str, str | bytes | None] = {"pyproject.toml": config + table}
        profile = repo / "tests/fixtures/standards-profiles/example-org/profile.toml"
        edit[".standards-profile/profile.toml"] = profile.read_text()
        if version is not None:
            edit["version.txt"] = version
        self.root = self.profile_fixture("standards-project", "example-org", edit)
        git(self.root, "branch", "-m", "main")

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text()

    def test_the_managed_files(self) -> None:
        self.project()
        self.write(self.root)
        cfg = json.loads(self.read(releaseplease.CONFIG_FILE))
        self.assertEqual(list(cfg["packages"]), ["."])
        self.assertEqual(
            cfg["packages"]["."]["exclude-paths"], ["custom/fixture_legacy"]
        )
        self.assertEqual(
            json.loads(self.read(releaseplease.MANIFEST_FILE)), {".": "0.0.0"}
        )
        for rel in (releaseplease.CONFIG_FILE, releaseplease.MANIFEST_FILE):
            self.assertTrue(self.read(rel).endswith("}\n"), rel)
        self.assertFalse((self.root / "version.txt").exists())

    def test_the_caller_workflow(self) -> None:
        self.project()
        self.write(self.root)
        workflow = self.read(".github/workflows/release.yml")
        self.assertIn("odoo-release-production.yml", workflow)
        self.assertIn('integration-branch: "main"', workflow)
        self.assertIn("tag: ${{ inputs.tag || '' }}", workflow)
        self.assertNotIn("series-branch", workflow)

    def test_the_hook_and_the_release_files_excluded(self) -> None:
        self.project()
        self.write(self.root)
        text = self.read(".pre-commit-config.yaml")
        self.assertIn("id: release-production", text)
        self.assertIn("entry: odoo-nix release production check", text)
        self.assertIn(r"(^|/)CHANGELOG\.md$", text)

    def test_no_hook_in_the_other_flows(self) -> None:
        self.project(table="")
        self.write(self.root)
        self.assertNotIn("release-production", self.read(".pre-commit-config.yaml"))
        self.assertFalse((self.root / releaseplease.CONFIG_FILE).exists())

    def test_the_manifest_follows_version_txt(self) -> None:
        self.project(version="0.4.0\n")
        self.write(self.root)
        self.assertEqual(
            json.loads(self.read(releaseplease.MANIFEST_FILE)), {".": "0.4.0"}
        )
        self.check(self.root)

    def test_release_please_bumping_both_files_is_not_drift(self) -> None:
        self.project(version="0.4.0\n")
        self.write(self.root)
        (self.root / "version.txt").write_text("0.5.0\n")
        (self.root / releaseplease.MANIFEST_FILE).write_text('{\n  ".": "0.5.0"\n}\n')
        code, _ = self.check(self.root, ok=False)
        # The manifest is rendered from version.txt, so the pair agrees: the other
        # managed files carry nothing of the version.
        self.assertEqual(code, 0)

    def test_a_manifest_that_lags_version_txt_is_drift(self) -> None:
        self.project(version="0.4.0\n")
        self.write(self.root)
        (self.root / "version.txt").write_text("0.5.0\n")
        code, _ = self.check(self.root, ok=False)
        self.assertEqual(code, 1)

    def test_an_unknown_leave_out_is_refused(self) -> None:
        self.project(table=PROJECT_TABLE.replace("fixture_legacy", "no_such"))
        code, out = self.sync(self.root, "--write", "--offline", ok=False)
        self.assertEqual(code, 2, out)
        self.assertIn("no_such", out)

    def test_a_build_of_a_left_out_addon_is_refused(self) -> None:
        table = (
            PROJECT_TABLE + '\n[tool.odoo-nix.releases.build]\nfixture_legacy = "."\n'
        )
        self.project(table=table)
        code, out = self.sync(self.root, "--write", "--offline", ok=False)
        self.assertEqual(code, 2, out)
        self.assertIn("leaves out", out)

    def test_a_bad_version_txt_is_refused(self) -> None:
        self.project(version="v1\n")
        code, out = self.sync(self.root, "--write", "--offline", ok=False)
        self.assertEqual(code, 2, out)
        self.assertIn("version.txt", out)

    def test_an_addon_repository_cannot_take_it(self) -> None:
        repo = need_root(self)
        config = (
            repo / "tests/fixtures/standards-addons/nix/pyproject.toml"
        ).read_text()
        config = config.replace(
            'profile = "recommended"', 'profile = "./.standards-profile"'
        ).replace('["develop", "17.0"]', '["18.0", "17.0"]')
        profile = repo / "tests/fixtures/standards-profiles/example-org/profile.toml"
        text = profile.read_text().replace(
            'branching = "develop+series"', 'branching = "production"'
        )
        root = self.profile_fixture(
            "standards-addons",
            "example-org",
            {".standards-profile/profile.toml": text, "nix/pyproject.toml": config},
        )
        git(root, "branch", "-m", "18.0")
        code, out = self.sync(root, "--write", "--offline", ok=False)
        self.assertEqual(code, 2, out)
        self.assertIn("is for a project", out)

    def test_no_notice_that_releases_do_nothing(self) -> None:
        self.project()
        _, out = self.write(self.root)
        self.assertNotIn("releases applies to addon repositories", out)

    def test_the_series_flow_still_renders_nothing_for_a_project(self) -> None:
        # A profile shared with addon repositories says `series`; a project that says
        # nothing of its own gets no release flow (test_releaseplease.SeriesProject).
        self.project(table="")
        code, _, _ = run_cli("config", "releases", cwd=self.root)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
