"""``releases.release-branch`` (DESIGN.md §2.2.1): under ``series``, the branch projects
follow (``18.0-release``), the release that names each addon's ``migrations/next``, the
check before the branch moves, the pull-request rules, the ruleset, and a sync of the
addons fixture with it on and off."""

from __future__ import annotations

import unittest
from typing import Any, ClassVar

import yaml
from odoo_nix_tools import discover, policy, release, releaseplease
from odoo_nix_tools.product import PRODUCT
from standards_core.commands import policy as core_policy
from standards_core.common import repo_policy
from standards_core.common.report import ConfigError
from support import SyncCase, TempRepos, git, need_root, run_cli

CFG: dict[str, Any] = {
    "shape": "addons",
    "series": "18.0",
    "integration-branch": "18.0",
    "releases": {"enable": True, "branching": "series", "release-branch": True},
}
FACTS = {"shape": "addons", "series": "18.0", "addons_root": "."}
OFF = {**CFG, "releases": {"enable": True, "branching": "series"}}
MANIFEST = '{"name": "%s", "version": "%s", "license": "AGPL-3"}\n'


def addon(name: str, version: str, installable: bool = True) -> dict[str, Any]:
    return {
        "name": name,
        "path": name,
        "installable": installable,
        "version": version,
    }


class Model(unittest.TestCase):
    def test_the_branch(self) -> None:
        self.assertEqual(release.series_release_branch(CFG, FACTS), "18.0-release")
        b = PRODUCT.branching[release.SERIES]
        self.assertEqual(b.release_branch(CFG, FACTS), "18.0-release")
        # The core's tags flow audits one `v*` tag for the repository (A2, A11).
        self.assertEqual(b.flow, "none")

    def test_none_where_it_is_not_on(self) -> None:
        for cfg, facts in (
            (OFF, FACTS),
            (CFG, {**FACTS, "shape": "project"}),
            ({**CFG, "releases": {**CFG["releases"], "branching": "trunk"}}, FACTS),
        ):
            self.assertEqual(release.series_release_branch(cfg, facts), "")

    def test_tags(self) -> None:
        scheme = PRODUCT.version_schemes["odoo-series"]
        self.assertIsNone(scheme.tag_problem("web_a-18.0.1.2.0", CFG, FACTS))
        for tag in ("web_a-19.0.1.2.0", "v1.2.0", "18.0.1.2.0", "web_a-18.0.1.2"):
            with self.subTest(tag=tag):
                self.assertIn(
                    "no <addon>-18.0.x.y.z", scheme.tag_problem(tag, CFG, FACTS) or ""
                )
        self.assertEqual(
            scheme.tag_problem("web_a-18.0.1.2.0", OFF, FACTS),
            "odoo-series releases make no tags",
        )

    def rulesets(self, cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
        cfg = {**cfg, "repo-policy": {"release-bypass": "integration:7"}}
        branch = PRODUCT.branching["series"].release_branch(cfg, FACTS)
        found = repo_policy.for_target(
            PRODUCT,
            cfg,
            {"releases": True, "repo-policy": True},
            [],
            phase="full",
            release_branch=branch,
        )
        return {r["name"]: r for r in found.rulesets}

    def test_only_the_app_moves_it(self) -> None:
        rules = self.rulesets(CFG)
        found = rules["*.0-release (release automation only)"]
        self.assertEqual(
            found["conditions"]["ref_name"]["include"], ["refs/heads/*.0-release"]
        )
        self.assertEqual([a["actor_id"] for a in found["bypass_actors"]], [7])
        self.assertEqual(
            {r["type"] for r in found["rules"]},
            {"creation", "update", "deletion", "non_fast_forward"},
        )
        # Pull requests still need the integration ruleset, which nobody bypasses.
        self.assertEqual(rules["series branches (*.0)"]["bypass_actors"], [])

    def test_no_ruleset_where_it_is_off(self) -> None:
        self.assertEqual(
            sorted(self.rulesets(OFF)), ["* tags", "series branches (*.0)"]
        )


class Submodules(unittest.TestCase):
    def test_a_release_branch_follows_the_series(self) -> None:
        ours = {"url": "https://github.com/Avunu/web-addons.git"}
        oca = {"url": "https://github.com/OCA/web.git"}
        for sub, branch, ok in (
            (ours, "18.0", True),
            (ours, "18.0-release", True),
            (ours, "19.0-release", False),
            (ours, None, False),
            (oca, "18.0", True),
            (oca, "18.0-release", False),
        ):
            with self.subTest(url=sub["url"], branch=branch):
                self.assertEqual(
                    discover.on_series({**sub, "branch": branch}, "18.0"), ok
                )


class Release(TempRepos):
    """The release PR's step and the check before the branch moves."""

    ADDONS: ClassVar = [
        addon("web_a", "18.0.1.3.0"),
        addon("web_b", "18.0.2.0.1"),
        addon("old", "16.0.1.0.0", installable=False),
    ]

    def setUp(self) -> None:
        super().setUp()
        self.root = self.make_tree(
            {
                "web_a/__manifest__.py": MANIFEST % ("A", "18.0.1.3.0"),
                "web_a/migrations/17.0.9.0.0/post.py": "# an older series\n",
                "web_a/migrations/18.0.1.3.0/post.py": "# shipped\n",
                "web_a/migrations/next/post.py": "# pending\n",
                "web_b/__manifest__.py": MANIFEST % ("B", "18.0.2.0.1"),
                "old/__manifest__.py": MANIFEST % ("Old", "16.0.1.0.0"),
                "old/migrations/next/post.py": "# never released\n",
                releaseplease.MANIFEST_FILE: '{"web_a": "1.4.0", "web_b": "2.0.1"}',
            }
        )

    def sync(self) -> list[str]:
        return releaseplease.sync(self.root, self.ADDONS, "18.0", migrations=True)

    def problems(self, *tags: str) -> list[str]:
        return releaseplease.branch_problems(self.root, self.ADDONS, "18.0", tags)

    def test_a_released_addon_gets_its_version_and_folder(self) -> None:
        self.assertEqual(
            self.sync(),
            ["web_a: 18.0.1.4.0, migrations/next -> migrations/18.0.1.4.0"],
        )
        self.assertTrue((self.root / "web_a/migrations/18.0.1.4.0/post.py").is_file())
        self.assertFalse((self.root / "web_a/migrations/next").exists())
        self.assertIn("18.0.2.0.1", (self.root / "web_b/__manifest__.py").read_text())
        self.assertEqual(self.sync(), [])
        self.assertEqual(self.problems("web_a-18.0.1.4.0"), [])

    def test_an_addon_not_released_keeps_next(self) -> None:
        pending = self.root / "web_b/migrations/next/post.py"
        pending.parent.mkdir(parents=True)
        pending.write_text("")
        self.sync()
        self.assertTrue(pending.is_file())
        # Its new code is on the release's commit, so the branch may not move there.
        self.assertEqual(
            self.problems("web_a-18.0.1.4.0"),
            ["web_b/migrations/next still has scripts"],
        )

    def test_a_script_merged_just_before_the_release(self) -> None:
        self.sync()
        late = self.root / "web_a/migrations/next/post.py"
        late.parent.mkdir()
        late.write_text("")
        self.assertEqual(
            self.problems("web_a-18.0.1.4.0"),
            ["web_a/migrations/next still has scripts"],
        )

    def test_a_lost_sync_commit(self) -> None:
        self.assertEqual(
            self.problems("web_a-18.0.1.4.0"),
            [
                "web_a/__manifest__.py is at 18.0.1.3.0, not 18.0.1.4.0",
                "web_a/migrations/next still has scripts",
            ],
        )

    def test_a_folder_above_the_release_is_refused(self) -> None:
        (self.root / "web_a/migrations/18.0.1.5.0").mkdir()
        with self.assertRaisesRegex(ConfigError, "above release 1.4.0"):
            self.sync()
        self.assertTrue((self.root / "web_a/migrations/next").is_dir())

    def test_without_the_release_branch_next_is_left(self) -> None:
        changed = releaseplease.sync(self.root, self.ADDONS, "18.0")
        self.assertEqual(changed, ["web_a/__manifest__.py"])
        self.assertTrue((self.root / "web_a/migrations/next").is_dir())

    def test_a_tag_that_is_no_release(self) -> None:
        for tag, why in (("v1", "is no"), ("gone-18.0.1.0.0", "no installable")):
            with self.assertRaisesRegex(ConfigError, why):
                self.problems(tag)


class PrCheck(TempRepos):
    """Migration scripts in a pull request to the series branch."""

    def setUp(self) -> None:
        super().setUp()
        self.root = self.make_tree(
            {
                "web_a/__manifest__.py": MANIFEST % ("A", "18.0.1.0.0"),
                "web_a/migrations/18.0.1.0.0/post.py": "# shipped\n",
                "web_a/migrations/next/pre.py": "# pending\n",
                "old/__manifest__.py": '{"version": "17.0.1.0.0", "installable": False}',
            }
        )
        git(self.root, "branch", "-m", "18.0")
        git(self.root, "checkout", "-q", "-b", "topic")

    def check(
        self,
        files: dict[str, str],
        title: str = "fix(web_a): x",
        *,
        cfg: dict[str, Any] = CFG,
        base: str = "18.0",
        head_ref: str = "topic",
        body: str = "",
    ) -> list[str]:
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", f"{title}\n\n{body}")
        pr = core_policy.pr_context(
            self.root,
            core_policy.Rules(
                scheme=PRODUCT.version_schemes["odoo-series"],
                cfg=cfg,
                facts=FACTS,
                integration="18.0",
            ),
            base=base,
            head_sha=git(self.root, "rev-parse", "HEAD").strip(),
            head_ref=head_ref,
            title=title,
            author="someone",
        )
        return policy.pr_checks(pr)

    NAMED: ClassVar = {"web_a/migrations/18.0.1.1.0/post.py": ""}
    NEXT: ClassVar = {"web_a/migrations/next/post.py": ""}

    def test_a_hand_named_folder_is_refused(self) -> None:
        [found] = self.check(self.NAMED)
        self.assertIn("put it in web_a/migrations/next/", found)

    def test_a_folder_that_is_there_stays_valid(self) -> None:
        self.assertEqual(
            self.check({"web_a/migrations/18.0.1.0.0/post.py": "# fixed\n"}), []
        )

    def test_the_release_pr_names_it(self) -> None:
        self.assertEqual(self.check(self.NAMED, head_ref=release.rp_branch("18.0")), [])

    def test_next_needs_a_type_that_releases(self) -> None:
        [found] = self.check(self.NEXT, "refactor(web_a): x")
        self.assertIn("makes no release", found)

    def test_types_that_release(self) -> None:
        for title in ("feat: x", "fix(web_a): x", "perf: x", "refactor(web_a)!: x"):
            with self.subTest(title=title):
                self.assertEqual(self.check({**self.NEXT, "x": title}, title), [])

    def test_a_footer_releases(self) -> None:
        self.assertEqual(
            self.check(self.NEXT, "chore(web_a): x", body="Release-As: 1.4.0"), []
        )

    def test_a_pending_script_may_be_edited_under_any_type(self) -> None:
        self.assertEqual(
            self.check({"web_a/migrations/next/pre.py": "# y\n"}, "refactor: x"), []
        )

    def test_a_new_addon_brings_its_history_but_no_pending_script(self) -> None:
        files = {
            "web_n/__manifest__.py": MANIFEST % ("N", "18.0.1.0.0"),
            "web_n/migrations/18.0.0.9.0/post.py": "",
            "web_n/migrations/next/post.py": "",
            # Installable from now on: as new to release-please as web_n.
            "old/migrations/18.0.1.0.0/post.py": "",
        }
        [found] = self.check(files, "feat(web_n): add")
        self.assertIn("web_n is new here", found)

    def test_not_where_it_is_off_nor_on_a_stacked_base(self) -> None:
        self.assertEqual(self.check(self.NAMED, cfg=OFF), [])
        git(self.root, "branch", "parent", "18.0")
        self.assertEqual(self.check(self.NEXT, "refactor: x", base="parent"), [])


class Synced(SyncCase):
    """The addons fixture under ``series``, on 18.0, with the release branch."""

    def series(self, extra: str) -> None:
        repo = need_root(self)
        profile = repo / "tests/fixtures/standards-profiles/example-org/profile.toml"
        text = profile.read_text().replace(
            'branching = "develop+series"', f'branching = "series"\n{extra}'
        )
        config = repo / "tests/fixtures/standards-addons/nix/pyproject.toml"
        table = (
            config.read_text()
            .replace('profile = "recommended"', 'profile = "./.standards-profile"')
            .replace('["develop", "17.0"]', '["18.0", "17.0"]')
        )
        self.root = self.profile_fixture(
            "standards-addons",
            "example-org",
            {".standards-profile/profile.toml": text, "nix/pyproject.toml": table},
        )
        git(self.root, "branch", "-m", "18.0")
        self.sync(self.root, "--write", "--offline")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "chore: sync")

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text()

    def caller(self) -> dict[str, Any]:
        workflow = yaml.safe_load(self.read(".github/workflows/release.yml"))
        return workflow["jobs"]["release"]["with"]

    def pending(self) -> None:
        script = self.root / "fixture_a/migrations/next/post.py"
        script.parent.mkdir(parents=True)
        script.write_text("")

    def test_the_caller_names_the_branch(self) -> None:
        self.series("release-branch = true")
        self.assertEqual(self.caller()["release-branch"], "18.0-release")
        self.assertNotIn("\n\n\n", self.read(".github/workflows/release.yml"))

    def test_off_by_default(self) -> None:
        self.series("")
        self.assertNotIn("release-branch", self.caller())
        self.pending()
        for step in (("check",), ("rehearse",)):
            code, _, err = run_cli("release", *step, cwd=self.root)
            self.assertEqual(code, 2, err)
            self.assertIn("releases.release-branch = true", err)

    def test_check(self) -> None:
        self.series("release-branch = true")
        tag = "fixture_a-18.0.1.0.0"
        code, out, err = run_cli("release", "check", tag, cwd=self.root)
        self.assertEqual((code, out), (0, "18.0-release: ok\n"), err)
        self.pending()
        code, _, err = run_cli("release", "check", tag, cwd=self.root)
        self.assertEqual(code, 1, err)
        self.assertIn("fixture_a/migrations/next still has scripts", err)
        self.assertIn("To recover:", err)
        self.assertIn("fix(<addon>): ...", err)

    def test_rehearse_and_back(self) -> None:
        self.series("release-branch = true")
        self.pending()
        before = self.read("fixture_a/__manifest__.py")
        code, out, err = run_cli("release", "rehearse", cwd=self.root)
        self.assertEqual(code, 0, err)
        self.assertIn("fixture_a: 18.0.1.0.0 -> 18.0.1.0.1", out)
        self.assertTrue(
            (self.root / "fixture_a/migrations/18.0.1.0.1/post.py").is_file()
        )
        code, _, err = run_cli("release", "rehearse", "--undo", cwd=self.root)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read("fixture_a/__manifest__.py"), before)
        self.assertTrue((self.root / "fixture_a/migrations/next/post.py").is_file())


if __name__ == "__main__":
    unittest.main()
