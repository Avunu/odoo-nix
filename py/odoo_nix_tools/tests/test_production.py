"""The ``production`` branching's tooling (production.py, addonversions.py): the commit
made from a release, the addon versions and migration folders a release names, the
overlay of built files, and ``odoo-nix release`` refusing these steps elsewhere."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from odoo_nix_tools import addonversions, production
from standards_core.common.report import ConfigError
from support import SyncCase, need_root, run_cli

PYPROJECT = '[tool.odoo-nix.releases]\nleave-out = ["demo"]\n'
BUILDS = {"app": "."}
CONF = production.Settings("custom", ("demo",), BUILDS)


def manifest(name: str, depends: list[str], version: str = "18.0.0.1.0") -> str:
    return (
        f"{{\n    'name': '{name}',\n    'version': '{version}',\n"
        f"    'depends': {depends},\n}}\n"
    )


class Case(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        # Run from a git hook (the pre-commit one), git has set its repository
        # variables (the directory, the index file). Left in place, every git
        # command below would act on the real repository.
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        patcher = mock.patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "repo"
        self.root.mkdir()
        self.built = Path(scratch.name) / "built"
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.put("custom/core/__manifest__.py", manifest("Core", ["account"]))
        self.put("custom/core/migrations/18.0.0.1.0/post-old.py", "# shipped\n")
        self.put("custom/core/migrations/next/pre-new.py", "# pending pre\n")
        self.put("custom/core/migrations/next/post-new.py", "# pending post\n")
        self.put("custom/app/__manifest__.py", manifest("App", ["core"]))
        self.put("custom/demo/__manifest__.py", manifest("Demo", ["core"]))
        self.put("custom/demo/seed.py", "# made-up data\n")
        self.put("custom/scripts/ts_watch.mjs", "// not an addon\n")
        self.put("modules.txt", "core\napp\ndemo\nqueue_job\n")
        self.put("pyproject.toml", PYPROJECT)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "feat: first")
        self.git("tag", "v1.0.0")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.root, capture_output=True, text=True, check=True
        ).stdout.strip()

    def put(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def tree(self, sha: str) -> list[str]:
        return self.git("ls-tree", "-r", "--name-only", sha).splitlines()

    def build(self, source: str, version: str, **kw: Any) -> str:
        return production.build(self.root, CONF, source=source, version=version, **kw)

    def version_of(self, addon: str) -> str:
        text = (self.root / "custom" / addon / "__manifest__.py").read_text()
        return addonversions.manifest_version(text, addon)

    def release_versions(self, version: str) -> list[str]:
        return addonversions.apply_release(self.root, "custom", version)


class Build(Case):
    def test_build_leaves_out_the_addons_and_cuts_modules_txt(self) -> None:
        sha = self.build("v1.0.0", "1.0.0")
        self.assertRegex(sha, r"^[0-9a-f]{40}$")
        files = self.tree(sha)
        self.assertIn("custom/core/__manifest__.py", files)
        self.assertIn("custom/app/__manifest__.py", files)
        self.assertIn(
            "custom/scripts/ts_watch.mjs",
            files,
            "a folder that is not an addon goes as it is",
        )
        self.assertFalse([name for name in files if name.startswith("custom/demo/")])
        self.assertEqual(self.git("show", f"{sha}:modules.txt"), "core\napp\nqueue_job")
        self.assertEqual(
            self.git("rev-list", "--count", sha),
            "1",
            "production's first commit has no parent",
        )
        self.assertIn("production v1.0.0", self.git("log", "-1", "--format=%s", sha))
        self.assertEqual(
            self.git("status", "--porcelain"), "", "the checkout is left as it was"
        )
        self.assertEqual(
            self.git("branch", "--list"), "* main", "no branch is made or moved"
        )

    def test_the_next_release_follows_the_last(self) -> None:
        first = self.build("v1.0.0", "1.0.0")
        self.put("custom/core/models.py", "# a fix\n")
        self.put("version.txt", "1.0.1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "fix: core")
        self.git("tag", "v1.0.1")
        second = self.build("v1.0.1", "1.0.1", parent=first)
        self.assertEqual(self.git("rev-parse", f"{second}^"), first)
        self.assertIn("custom/core/models.py", self.tree(second))
        self.assertEqual(self.git("show", f"{second}:version.txt"), "1.0.1")

    def test_building_a_release_again_changes_nothing(self) -> None:
        first = self.build("v1.0.0", "1.0.0")
        self.assertEqual(self.build("v1.0.0", "1.0.0", parent=first), first)

    def test_the_tags_own_settings_decide(self) -> None:
        self.put("pyproject.toml", "[tool.odoo-nix.releases]\nleave-out = []\n")
        self.git("commit", "-q", "-am", "feat: ship the demo")
        self.git("tag", "v1.1.0")
        old = self.build("v1.0.0", "1.0.0")
        self.assertNotIn(
            "custom/demo/__manifest__.py",
            self.tree(old),
            "from the tag, not the checkout",
        )
        new = self.build("v1.1.0", "1.1.0")
        self.assertIn("custom/demo/__manifest__.py", self.tree(new))
        self.assertEqual(
            self.git("show", f"{new}:modules.txt"), "core\napp\ndemo\nqueue_job"
        )

    def test_a_tag_without_settings_leaves_nothing_out(self) -> None:
        self.git("rm", "-q", "pyproject.toml")
        self.git("commit", "-q", "-m", "chore: no settings")
        self.git("tag", "v1.0.1")
        self.assertIn("custom/demo/seed.py", self.tree(self.build("v1.0.1", "1.0.1")))

    def test_a_project_without_modules_txt_builds(self) -> None:
        self.git("rm", "-q", "modules.txt")
        self.git("commit", "-q", "-m", "chore: no modules.txt")
        self.git("tag", "v1.0.1")
        files = self.tree(self.build("v1.0.1", "1.0.1"))
        self.assertNotIn("modules.txt", files)
        self.assertFalse([name for name in files if "custom/demo/" in name])

    def test_a_left_out_folder_without_a_manifest_still_goes(self) -> None:
        self.git("rm", "-q", "custom/demo/__manifest__.py")
        self.git("commit", "-q", "-m", "chore: no manifest")
        self.git("tag", "v1.0.1")
        sha = self.build("v1.0.1", "1.0.1")
        self.assertFalse([name for name in self.tree(sha) if "custom/demo/" in name])

    def test_an_older_release_does_not_roll_production_back(self) -> None:
        first = self.build("v1.0.0", "1.0.0")
        self.put("version.txt", "1.0.1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "fix: core")
        self.git("tag", "v1.0.1")
        second = self.build("v1.0.1", "1.0.1", parent=first)
        self.assertEqual(
            self.build("v1.0.1", "1.0.1", parent=second),
            second,
            "the same release again is not a rollback",
        )
        with self.assertRaisesRegex(ConfigError, "roll production back"):
            self.build("v1.0.0", "1.0.0", parent=second)
        self.assertRegex(
            self.build("v1.0.0", "1.0.0", parent=second, allow_rollback=True),
            r"^[0-9a-f]{40}$",
        )

    def test_a_version_that_is_no_release_is_refused(self) -> None:
        with self.assertRaises(ConfigError):
            self.build("v1.0.0", "1.0")


class Overlay(Case):
    def built_tree(self, files: dict[str, str]) -> Path:
        for rel, text in files.items():
            target = self.built / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return self.built

    def test_built_files_are_added(self) -> None:
        directory = self.built_tree(
            {
                "custom/app/static/dist/index.html": "<html></html>",
                "custom/app/static/dist/assets/app.js": "// built\n",
            }
        )
        sha = self.build("v1.0.0", "1.0.0", overlay_dir=directory)
        files = self.tree(sha)
        self.assertIn("custom/app/static/dist/index.html", files)
        self.assertIn("custom/app/static/dist/assets/app.js", files)
        self.assertEqual(
            self.git("show", f"{sha}:custom/app/static/dist/assets/app.js"), "// built"
        )
        self.assertNotEqual(
            sha, self.build("v1.0.0", "1.0.0"), "the built files make a different tree"
        )

    def test_files_outside_what_a_build_may_add_are_refused(self) -> None:
        for rel in (
            "custom/app/models/evil.py",  # not under static/
            "custom/core/static/dist/x.js",  # core is not built
            "version.txt",
            ".github/workflows/x.yml",
        ):
            with (
                self.subTest(rel=rel),
                self.assertRaisesRegex(
                    ConfigError, "not under what releases.build may add"
                ),
            ):
                self.build("v1.0.0", "1.0.0", overlay_dir=self.built_tree({rel: "x"}))
            shutil.rmtree(self.built)

    def test_a_link_in_the_overlay_is_refused(self) -> None:
        directory = self.built_tree({"custom/app/static/dist/a.js": "a"})
        (directory / "custom/app/static/dist/b.js").symlink_to("/etc/passwd")
        with self.assertRaisesRegex(ConfigError, "symbolic link"):
            self.build("v1.0.0", "1.0.0", overlay_dir=directory)

    def test_an_overlay_file_may_not_replace_a_tracked_one(self) -> None:
        self.put("custom/app/static/dist/index.html", "tracked")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: track a built file")
        self.git("tag", "v1.0.1")
        directory = self.built_tree({"custom/app/static/dist/index.html": "evil"})
        with self.assertRaisesRegex(ConfigError, "is tracked"):
            self.build("v1.0.1", "1.0.1", overlay_dir=directory)

    def test_a_missing_overlay_directory_is_refused(self) -> None:
        with self.assertRaisesRegex(ConfigError, "is not a directory"):
            self.build("v1.0.0", "1.0.0", overlay_dir=self.built / "nope")

    def test_overlay_copies_the_untracked_files_under_static(self) -> None:
        self.put("custom/app/static/src/tracked.js", "// source\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: a tracked static file")
        self.put("custom/app/static/dist/index.html", "<html></html>")
        self.put("custom/app/static/dist/assets/app.js", "// built\n")
        self.put("custom/app/node_modules/x/index.js", "// dependency\n")
        self.put("custom/app/other/junk.txt", "junk\n")
        out = self.built
        copied = production.overlay(
            self.root,
            {"app": "custom/app", "core": "custom/core"},
            CONF,
            out,
            build=False,
        )
        self.assertEqual(
            copied,
            [
                "custom/app/static/dist/assets/app.js",
                "custom/app/static/dist/index.html",
            ],
        )
        self.assertEqual(
            sorted(
                p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()
            ),
            copied,
        )
        # The overlay is what build takes.
        sha = self.build("v1.0.0", "1.0.0", overlay_dir=out)
        self.assertIn("custom/app/static/dist/index.html", self.tree(sha))

    def test_overlay_of_a_build_that_wrote_nothing_is_refused(self) -> None:
        with self.assertRaisesRegex(ConfigError, "wrote nothing"):
            production.overlay(
                self.root, {"app": "custom/app"}, CONF, self.built, build=False
            )

    def test_overlay_runs_the_build_in_the_named_directory(self) -> None:
        self.put("custom/app/static/dist/index.html", "x")
        with mock.patch.object(production.releaseplease, "build_frontend") as built:
            production.overlay(self.root, {"app": "custom/app"}, CONF, self.built)
        built.assert_called_once_with(self.root, "custom/app", ".")


class Settings(Case):
    def test_settings_read_the_releases_table(self) -> None:
        got = production.settings(
            "custom", {"leave-out": ["demo"], "build": {"app": "web"}}
        )
        self.assertEqual(got, production.Settings("custom", ("demo",), {"app": "web"}))
        self.assertEqual(got.built, ("app",))
        self.assertEqual(production.settings("custom", None).leave_out, ())

    def test_badly_typed_settings_are_refused(self) -> None:
        for table in ({"leave-out": "demo"}, {"leave-out": [1]}, {"build": ["app"]}):
            with self.subTest(table=table), self.assertRaises(ConfigError):
                production.settings("custom", table)

    def test_leave_out_of_a_pyproject(self) -> None:
        self.assertEqual(production.leave_out_of(PYPROJECT), ("demo",))
        self.assertEqual(production.leave_out_of("[tool.other]\nx = 1\n"), ())
        with self.assertRaises(ConfigError):
            production.leave_out_of("leave-out = [")

    def test_custom_addons_name_their_dependencies(self) -> None:
        addons = production.custom_addons(self.root, "custom")
        self.assertEqual(sorted(addons), ["app", "core", "demo"])
        self.assertEqual(addons["app"], ["core"])


class Problems(Case):
    def test_a_consistent_checkout_has_none(self) -> None:
        self.assertEqual(production.problems(self.root, CONF), [])

    def test_an_addon_that_needs_a_left_out_one_is_a_problem(self) -> None:
        self.put("custom/app/__manifest__.py", manifest("App", ["core", "demo"]))
        found = production.problems(self.root, CONF)
        self.assertTrue(any("app needs demo" in line for line in found), found)

    def test_leaving_out_an_unknown_addon_is_a_problem(self) -> None:
        conf = production.Settings("custom", ("demo", "ghost"))
        self.assertTrue(
            any(
                "addon ghost is not in custom/" in line
                for line in production.problems(self.root, conf)
            )
        )

    def test_building_a_left_out_or_unknown_addon_is_a_problem(self) -> None:
        conf = production.Settings("custom", ("demo",), {"demo": ".", "ghost": "."})
        found = production.problems(self.root, conf)
        self.assertTrue(any("demo is left out" in line for line in found), found)
        self.assertTrue(any("ghost is not in" in line for line in found), found)

    def test_check_flags_a_folder_odoo_would_skip(self) -> None:
        self.put("custom/core/migrations/pending/post-x.py", "# x\n")
        found = production.problems(self.root, CONF)
        self.assertTrue(any("migrations/pending" in line for line in found), found)

    def test_check_accepts_next_tests_and_0_0_0(self) -> None:
        self.put("custom/core/migrations/0.0.0/end-x.py", "# x\n")
        self.put("custom/core/migrations/tests/test_x.py", "# x\n")
        self.assertEqual(production.problems(self.root, CONF), [])

    def test_check_flags_a_manifest_without_a_version(self) -> None:
        self.put("custom/app/__manifest__.py", "{'name': 'App', 'depends': ['core']}")
        found = production.problems(self.root, CONF)
        self.assertTrue(any("custom/app" in line for line in found), found)

    def test_check_release_wants_every_addon_at_the_release(self) -> None:
        message = "\n".join(production.check(self.root, CONF, "1.0.0"))
        self.assertIn(
            "custom/app/__manifest__.py is at 18.0.0.1.0, not 18.0.1.0.0", message
        )
        self.assertIn("custom/core/migrations/next still has scripts", message)
        self.release_versions("1.0.0")
        self.assertEqual(production.check(self.root, CONF, "1.0.0"), [])


class Versions(Case):
    def test_release_versions_sets_every_manifest_and_names_next(self) -> None:
        lines = self.release_versions("0.4.0")
        self.assertEqual(self.version_of("core"), "18.0.0.4.0")
        self.assertEqual(self.version_of("app"), "18.0.0.4.0")
        self.assertEqual(self.version_of("demo"), "18.0.0.4.0")
        core = self.root / "custom/core/migrations"
        self.assertFalse((core / "next").exists())
        self.assertEqual(
            sorted(path.name for path in (core / "18.0.0.4.0").iterdir()),
            ["post-new.py", "pre-new.py"],
        )
        self.assertTrue((core / "18.0.0.1.0/post-old.py").exists(), "history stays")
        self.assertTrue(any("core" in line and "next" in line for line in lines))
        self.assertTrue(
            self.git("show", "HEAD:custom/app/__manifest__.py").endswith("}"),
            "the committed file is untouched until you commit",
        )
        text = (self.root / "custom/app/__manifest__.py").read_text()
        self.assertTrue(text.endswith("}\n"), "the file keeps its layout")
        self.assertIn("'depends': ['core']", text)

    def test_release_versions_run_again_changes_nothing(self) -> None:
        self.release_versions("0.4.0")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore(release): versions")
        self.assertEqual(self.release_versions("0.4.0"), [])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_scripts_added_after_a_release_wait_for_the_next(self) -> None:
        self.release_versions("0.4.0")
        self.put("custom/core/migrations/next/post-later.py", "# later\n")
        self.release_versions("0.5.0")
        core = self.root / "custom/core/migrations"
        self.assertEqual(
            [path.name for path in (core / "18.0.0.5.0").iterdir()], ["post-later.py"]
        )
        self.assertTrue(
            (core / "18.0.0.4.0/pre-new.py").exists(), "0.4.0 keeps its own"
        )

    def test_a_release_below_a_manifest_is_refused(self) -> None:
        self.put("custom/core/__manifest__.py", manifest("Core", [], "18.0.0.3.0"))
        with self.assertRaisesRegex(ConfigError, "above release 0.2.0"):
            self.release_versions("0.2.0")

    def test_a_release_below_a_migration_folder_is_refused(self) -> None:
        self.put("custom/core/migrations/18.0.0.3.0/post-x.py", "# x\n")
        with self.assertRaisesRegex(ConfigError, "would never run"):
            self.release_versions("0.2.0")
        with self.assertRaisesRegex(ConfigError, "next would become"):
            self.release_versions("0.3.0")  # at the folder: next would join it
        self.release_versions("0.4.0")  # above it is fine
        self.assertEqual(self.version_of("core"), "18.0.0.4.0")

    def test_next_and_its_release_folder_together_are_refused(self) -> None:
        self.put("custom/core/migrations/18.0.0.4.0/post-x.py", "# x\n")
        with self.assertRaisesRegex(ConfigError, "next would become"):
            self.release_versions("0.4.0")

    def test_a_manifest_without_a_series_version_is_refused(self) -> None:
        self.put("custom/app/__manifest__.py", manifest("App", [], "1.0"))
        with self.assertRaises(ConfigError):
            self.release_versions("0.4.0")

    def test_a_refused_release_leaves_the_tree_as_it_was(self) -> None:
        self.put("custom/core/__manifest__.py", manifest("Core", [], "18.0.0.2.0"))
        before = self.git("status", "--porcelain")
        with self.assertRaises(ConfigError):
            self.release_versions("0.1.0")  # core is above it, app and demo are not
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual(self.version_of("app"), "18.0.0.1.0", "app was not written")

    def test_the_first_release_must_clear_the_existing_migration(self) -> None:
        shutil.rmtree(self.root / "custom/core/migrations/next")
        self.put("custom/core/__manifest__.py", manifest("Core", [], "18.0.0.2.0"))
        self.put("custom/core/migrations/18.0.0.3.0/post-x.py", "# x\n")
        for release in ("0.1.0", "0.2.0"):
            with self.subTest(release=release), self.assertRaises(ConfigError):
                self.release_versions(release)
        self.release_versions("0.3.0")
        self.assertEqual(self.version_of("core"), "18.0.0.3.0")

    def test_an_empty_next_folder_is_no_pending_scripts(self) -> None:
        (self.root / "custom/app/migrations/next").mkdir(parents=True)
        self.release_versions("1.0.0")
        self.assertEqual(self.version_of("app"), "18.0.1.0.0")
        self.assertFalse((self.root / "custom/app/migrations/18.0.1.0.0").exists())
        self.assertEqual(
            addonversions.release_problems(self.root, "custom", "1.0.0"), []
        )

    def test_a_single_quoted_or_double_quoted_version_is_kept_in_its_quotes(
        self,
    ) -> None:
        self.put(
            "custom/app/__manifest__.py", '{"name": "App", "version": "18.0.0.1.0"}\n'
        )
        self.release_versions("0.2.0")
        self.assertEqual(
            (self.root / "custom/app/__manifest__.py").read_text(),
            '{"name": "App", "version": "18.0.0.2.0"}\n',
        )


class Rehearse(Case):
    def rehearse(self, undo: bool = False) -> list[str]:
        step = addonversions.rehearse_undo if undo else addonversions.rehearse
        return step(self.root, "custom")

    def test_rehearse_raises_the_version_and_undo_puts_it_back(self) -> None:
        lines = self.rehearse()
        self.assertTrue(any("18.0.0.1.0 -> 18.0.0.1.1" in line for line in lines))
        self.assertEqual(self.version_of("core"), "18.0.0.1.1")
        self.assertEqual(self.version_of("app"), "18.0.0.1.0", "no scripts, no change")
        core = self.root / "custom/core/migrations"
        self.assertFalse((core / "next").exists())
        self.assertTrue((core / "18.0.0.1.1/pre-new.py").exists())
        with self.assertRaisesRegex(ConfigError, "rehearse --undo"):
            self.rehearse()
        self.rehearse(undo=True)
        # The rehearsal's own state file is the only thing it leaves, and it is gone.
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertTrue((core / "next/pre-new.py").exists())

    def test_undo_with_nothing_to_undo_is_refused(self) -> None:
        with self.assertRaisesRegex(ConfigError, "nothing to undo"):
            self.rehearse(undo=True)


class Command(SyncCase):
    """``odoo-nix release <production step>`` outside a project with the production
    branching is a configuration error (exit 2), and sync/unreleased/package keep
    refusing a project."""

    def project(self) -> Path:
        repo = need_root(self)
        profile = repo / "tests/fixtures/standards-profiles/example-org/profile.toml"
        return self.profile_fixture(
            "standards-project",
            "example-org",
            {".standards-profile/profile.toml": profile.read_text()},
        )

    def test_every_production_step_wants_the_production_branching(self) -> None:
        root = self.project()
        steps = (
            ("versions", "--release", "0.1.0"),
            ("overlay", "--out", "out"),
            ("production", "check"),
            ("production", "build", "--source", "HEAD", "--version", "0.1.0"),
            ("rehearse",),
        )
        for step in steps:
            with self.subTest(step=step):
                code, _out, err = run_cli("release", *step, cwd=root)
                self.assertEqual(code, 2, err)
                self.assertIn('releases.branching = "production"', err)

    def test_the_series_steps_still_refuse_a_project(self) -> None:
        code, _out, err = run_cli("release", "unreleased", cwd=self.project())
        self.assertEqual(code, 2, err)
        self.assertIn("addon repository", err)

    def test_the_help_lists_the_production_steps(self) -> None:
        code, out, _err = run_cli("release", "--help")
        self.assertEqual(code, 0)
        for word in ("versions", "overlay", "production", "rehearse"):
            self.assertIn(word, out)


if __name__ == "__main__":
    unittest.main()
