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
from support import SyncCase, git, need_root, run_cli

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

    def built_dir(self, files: dict[str, str]) -> Path:
        for rel, text in files.items():
            target = self.built / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return self.built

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

    def test_a_release_production_has_is_not_built_a_second_time(self) -> None:
        self.put("version.txt", "1.0.0\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: version.txt")
        self.git("tag", "v1.0.1-rc")
        released = self.build("v1.0.1-rc", "1.0.0")
        built = self.built_dir({"custom/app/static/dist/a.js": "// a\n"})
        self.assertEqual(
            self.build("v1.0.1-rc", "1.0.0", parent=released, overlay_dir=built),
            released,
            "its version.txt says 1.0.0: that release is already there",
        )

    def test_repair_builds_a_new_commit_for_a_release_production_has(self) -> None:
        self.put("version.txt", "1.0.0\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: version.txt")
        self.git("tag", "v1.0.1-rc")
        released = self.build("v1.0.1-rc", "1.0.0")
        built = self.built_dir({"custom/app/static/dist/a.js": "// a\n"})
        repaired = self.build(
            "v1.0.1-rc", "1.0.0", parent=released, overlay_dir=built, repair=True
        )
        self.assertNotEqual(repaired, released)
        self.assertEqual(self.git("rev-parse", f"{repaired}^"), released)
        self.assertEqual(
            self.build("v1.0.1-rc", "1.0.0", parent=released, repair=True),
            released,
            "a repair that changes nothing makes nothing",
        )

    def test_a_malformed_settings_file_in_the_tag_is_refused(self) -> None:
        self.put("pyproject.toml", "[tool.odoo-nix.releases\nleave-out = [\n")
        self.git("commit", "-q", "-am", "chore: break the settings")
        self.git("tag", "v1.0.1")
        with self.assertRaisesRegex(ConfigError, "pyproject.toml"):
            self.build("v1.0.1", "1.0.1")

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

    def test_built_bytes_go_in_as_they_are(self) -> None:
        # `ident` would rewrite `$Id: x$` to `$Id$` on the way into git.
        self.put(".gitattributes", "*.js ident\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: attributes")
        self.git("tag", "v1.0.1")
        text = "// $Id: abc$\n"
        directory = self.built_tree({"custom/app/static/dist/a.js": text})
        sha = self.build("v1.0.1", "1.0.1", overlay_dir=directory)
        self.assertEqual(
            self.git("cat-file", "-p", f"{sha}:custom/app/static/dist/a.js"),
            text.strip(),
        )

    def test_a_file_that_is_not_regular_is_refused(self) -> None:
        directory = self.built_tree({"custom/app/static/dist/a.js": "a"})
        os.mkfifo(directory / "custom/app/static/dist/pipe")
        with self.assertRaisesRegex(ConfigError, "not a regular file"):
            self.build("v1.0.0", "1.0.0", overlay_dir=directory)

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

    def test_a_manifest_that_is_not_a_dict_is_reported(self) -> None:
        self.put("custom/app/__manifest__.py", "{'name': 'App', 'depends': [")
        with self.assertRaisesRegex(ConfigError, "custom/app/__manifest__.py"):
            production.custom_addons(self.root, "custom")
        broken: list[str] = []
        addons = production.custom_addons(self.root, "custom", broken)
        self.assertEqual(addons["app"], [])
        self.assertEqual(len(broken), 1)
        self.assertIn("custom/app/__manifest__.py", broken[0])
        found = production.problems(self.root, CONF)
        self.assertTrue(any("custom/app/__manifest__.py" in x for x in found), found)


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
                "releases.leave-out names ghost" in line
                for line in production.problems(self.root, conf)
            )
        )

    def test_building_a_left_out_or_unknown_addon_is_a_problem(self) -> None:
        conf = production.Settings("custom", ("demo",), {"demo": ".", "ghost": "."})
        found = production.problems(self.root, conf)
        self.assertTrue(
            any("build names demo, which releases.leave-out" in line for line in found),
            found,
        )
        self.assertTrue(any("build names ghost" in line for line in found), found)

    def test_a_leave_out_only_a_profile_sets_is_a_problem(self) -> None:
        # `build` reads the tag's own pyproject.toml, so a value from elsewhere would
        # make check and build disagree.
        conf = production.Settings("custom", ("app",), BUILDS)
        found = production.problems(self.root, conf, "pyproject.toml")
        self.assertTrue(
            any("not in a profile" in line and "['app']" in line for line in found),
            found,
        )
        self.assertEqual(production.problems(self.root, CONF, "pyproject.toml"), [])

    def test_a_non_installable_addon_is_no_problem_and_can_be_left_out(self) -> None:
        self.put(
            "custom/stub/__manifest__.py",
            "{'name': 'S', 'version': '0.1', 'installable': False}\n",
        )
        self.assertEqual(production.problems(self.root, CONF), [])
        self.assertIn("stub", production.custom_addons(self.root, "custom"))
        conf = production.Settings("custom", ("demo", "stub"), BUILDS)
        found = production.problems(self.root, conf, "none.toml")
        self.assertFalse(any("stub" in line for line in found), found)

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

    def test_an_addon_that_is_not_installable_is_left_alone(self) -> None:
        stub = "{'name': 'S', 'version': '0.1', 'installable': False}\n"
        self.put("custom/stub/__manifest__.py", stub)
        self.put("custom/stub/migrations/oddly-named/x.py", "# x\n")
        self.release_versions("0.4.0")
        self.assertEqual((self.root / "custom/stub/__manifest__.py").read_text(), stub)
        self.assertEqual(addonversions.folder_problems(self.root, "custom"), [])
        self.assertEqual(
            addonversions.release_problems(self.root, "custom", "0.4.0"), []
        )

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

    def test_an_addon_that_is_not_installable_is_not_rehearsed(self) -> None:
        self.put(
            "custom/stub/__manifest__.py",
            "{'name': 'S', 'version': '0.1', 'installable': False}\n",
        )
        self.put("custom/stub/migrations/next/post-x.py", "# x\n")
        lines = self.rehearse()
        self.assertFalse(any("stub" in line for line in lines), lines)
        self.assertTrue((self.root / "custom/stub/migrations/next").is_dir())

    def test_undo_refuses_a_manifest_that_moved_on(self) -> None:
        self.rehearse()
        self.put("custom/core/__manifest__.py", manifest("Core", [], "18.0.0.9.0"))
        with self.assertRaisesRegex(ConfigError, "is not at 18.0.0.1.1"):
            self.rehearse(undo=True)

    def test_undo_refuses_a_folder_that_is_gone(self) -> None:
        self.rehearse()
        shutil.rmtree(self.root / "custom/core/migrations/18.0.0.1.1")
        with self.assertRaisesRegex(ConfigError, "is gone"):
            self.rehearse(undo=True)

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


TABLE = """
[tool.odoo-nix.releases]
branching = "production"
leave-out = ["fixture_legacy"]
"""
BUILT = "custom/fixture_sale/static/dist/index.html"


class ProductionCommand(SyncCase):
    """``odoo-nix release <step>`` on a project that releases with ``production``."""

    def project(
        self, table: str = TABLE, edit: dict[str, str | None] | None = None
    ) -> Path:
        repo = need_root(self)
        config = (repo / "tests/fixtures/standards-project/pyproject.toml").read_text()
        config = config.replace(
            'profile = "recommended"', 'profile = "./.standards-profile"'
        )
        profile = repo / "tests/fixtures/standards-profiles/example-org/profile.toml"
        files: dict[str, str | bytes | None] = {
            "pyproject.toml": config + table,
            ".standards-profile/profile.toml": profile.read_text(),
            **(edit or {}),
        }
        root = self.profile_fixture("standards-project", "example-org", files)
        git(root, "branch", "-m", "main")
        return root

    def version_of(self, root: Path) -> str:
        text = (root / "custom/fixture_sale/__manifest__.py").read_text()
        return addonversions.manifest_version(text, "fixture_sale")

    def test_check_is_ok_on_a_consistent_project(self) -> None:
        code, out, err = run_cli("release", "production", "check", cwd=self.project())
        self.assertEqual((code, out.strip()), (0, "production: ok"), err)

    def test_check_lists_what_is_wrong_on_stderr_and_exits_1(self) -> None:
        root = self.project()
        code, out, err = run_cli(
            "release", "production", "check", "--release", "1.4.0", cwd=root
        )
        self.assertEqual(code, 1, out)
        self.assertNotIn("production: ok", out)
        self.assertIn("custom/fixture_sale/__manifest__.py is at 18.0.1.0.0", err)

    def test_check_refuses_a_leave_out_a_profile_sets(self) -> None:
        # The project's own table names none; the settings that count are the tag's.
        root = self.project(
            table='\n[tool.odoo-nix.releases]\nbranching = "production"\n'
        )
        profile = root / ".standards-profile/profile.toml"
        profile.write_text(
            profile.read_text().replace(
                "[releases]", '[releases]\nleave-out = ["fixture_legacy"]', 1
            )
        )
        code, _out, err = run_cli("release", "production", "check", cwd=root)
        self.assertEqual(code, 1, err)
        self.assertIn("not in a profile", err)

    def test_versions_sets_the_addons_and_runs_again_quietly(self) -> None:
        root = self.project()
        code, out, err = run_cli("release", "versions", "--release", "1.2.0", cwd=root)
        self.assertEqual(code, 0, err)
        self.assertIn("fixture_sale: 18.0.1.2.0", out)
        self.assertEqual(self.version_of(root), "18.0.1.2.0")
        legacy = (root / "custom/fixture_legacy/__manifest__.py").read_text()
        self.assertIn("18.0.1.0.0", legacy, "an addon that is not installable stays")
        code, out, _err = run_cli("release", "versions", "--release", "1.2.0", cwd=root)
        self.assertEqual(code, 0)
        self.assertIn("already at it", out)

    def test_versions_refuses_a_release_below_the_manifests(self) -> None:
        root = self.project()
        code, _out, err = run_cli("release", "versions", "--release", "0.1.0", cwd=root)
        self.assertEqual(code, 2, err)
        self.assertEqual(self.version_of(root), "18.0.1.0.0")

    def test_overlay_copies_the_built_files(self) -> None:
        root = self.project(
            table=TABLE + '\n[tool.odoo-nix.releases.build]\nfixture_sale = "."\n'
        )
        (root / BUILT).parent.mkdir(parents=True)
        (root / BUILT).write_text("<html></html>")
        out_dir = root.parent / "overlay-out"
        code, out, err = run_cli(
            "release", "overlay", "--out", str(out_dir), "--no-build", cwd=root
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.split(), [BUILT])
        self.assertEqual((out_dir / BUILT).read_text(), "<html></html>")

    def test_overlay_without_a_build_to_copy_is_refused(self) -> None:
        root = self.project(
            table=TABLE + '\n[tool.odoo-nix.releases.build]\nfixture_sale = "."\n'
        )
        code, _out, err = run_cli(
            "release",
            "overlay",
            "--out",
            str(root.parent / "o"),
            "--no-build",
            cwd=root,
        )
        self.assertEqual(code, 2, err)
        self.assertIn("wrote nothing", err)

    def build(self, root: Path, *argv: str) -> tuple[int, str, str]:
        return run_cli(
            "release", "production", "build", "--source", "HEAD", *argv, cwd=root
        )

    def test_build_prints_the_commit_and_takes_a_parent_and_an_overlay(self) -> None:
        root = self.project(
            table=TABLE + '\n[tool.odoo-nix.releases.build]\nfixture_sale = "."\n',
            edit={"version.txt": "1.0.0\n"},
        )
        code, out, err = self.build(root, "--version", "1.0.0")
        self.assertEqual(code, 0, err)
        first = out.strip()
        self.assertRegex(first, r"^[0-9a-f]{40}$")
        left_out = git(root, "ls-tree", "-r", "--name-only", first)
        self.assertNotIn("custom/fixture_legacy/__manifest__.py", left_out)
        # The same release again: production's own commit, even with new built files.
        overlay = root.parent / "built"
        (overlay / BUILT).parent.mkdir(parents=True)
        (overlay / BUILT).write_text("<html></html>")
        code, out, _err = self.build(
            root, "--version", "1.0.0", "--parent", first, "--overlay", str(overlay)
        )
        self.assertEqual((code, out.strip()), (0, first))
        # --repair makes the new commit it was asked for.
        code, out, err = self.build(
            root,
            "--version",
            "1.0.0",
            "--parent",
            first,
            "--overlay",
            str(overlay),
            "--repair",
        )
        self.assertEqual(code, 0, err)
        repaired = out.strip()
        self.assertNotEqual(repaired, first)
        self.assertEqual(git(root, "rev-parse", f"{repaired}^").strip(), first)
        self.assertIn(BUILT, git(root, "ls-tree", "-r", "--name-only", repaired))

    def test_build_refuses_a_rollback_unless_told_to(self) -> None:
        root = self.project(edit={"version.txt": "1.1.0\n"})
        code, out, err = self.build(root, "--version", "1.1.0")
        self.assertEqual(code, 0, err)
        newer = out.strip()
        code, _out, err = self.build(root, "--version", "1.0.0", "--parent", newer)
        self.assertEqual(code, 2, err)
        self.assertIn("roll production back", err)
        code, out, err = self.build(
            root, "--version", "1.0.0", "--parent", newer, "--allow-rollback"
        )
        self.assertEqual(code, 0, err)
        self.assertRegex(out.strip(), r"^[0-9a-f]{40}$")

    def test_build_refuses_an_overlay_outside_the_built_addons(self) -> None:
        root = self.project()
        overlay = root.parent / "evil"
        overlay.mkdir()
        (overlay / "version.txt").write_text("9.9.9\n")
        code, _out, err = self.build(
            root, "--version", "1.0.0", "--overlay", str(overlay)
        )
        self.assertEqual(code, 2, err)
        self.assertIn("not under what releases.build may add", err)

    def test_the_steps_need_the_releases_module(self) -> None:
        root = self.project(
            table='\n[tool.odoo-nix.releases]\nenable = false\nbranching = "production"\n'
        )
        code, _out, err = run_cli("release", "production", "check", cwd=root)
        self.assertEqual(code, 2, err)
        self.assertIn("releases module is off", err)

    def test_rehearse_and_undo_through_the_cli(self) -> None:
        root = self.project()
        pending = root / "custom/fixture_sale/migrations/next/post-x.py"
        pending.parent.mkdir(parents=True)
        pending.write_text("# x\n")
        code, out, err = run_cli("release", "rehearse", cwd=root)
        self.assertEqual(code, 0, err)
        self.assertIn("18.0.1.0.0 -> 18.0.1.0.1", out)
        code, _out, err = run_cli("release", "rehearse", "--undo", cwd=root)
        self.assertEqual(code, 0, err)
        self.assertTrue(pending.exists())

    def test_agents_are_told_where_new_migration_scripts_go(self) -> None:
        root = self.project()
        self.sync(root, "--write", "--offline")
        agents = (root / "AGENTS.md").read_text()
        self.assertIn("`migrations/next/`", agents)
        self.assertIn("`version.txt`", agents)


if __name__ == "__main__":
    unittest.main()
