"""lib/odoo_nix_cli/migrate_plan.py's checksum without Odoo: addon_hash agrees
with OCA module_auto_update's wherever that one can compute a checksum, and
gets past a symlink that resolves to nothing, which that one cannot, saying
which it left out.

Run: python3 -I tests/test_migrate_plan.py <dir holding odoo_nix_cli>   (checks.migrate-plan)
"""

import hashlib
import os
import sys
import tempfile
import unittest
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, os.path.abspath(sys.argv.pop(1)))

from odoo_nix_cli import migrate_plan

EXCLUDE = migrate_plan.DEFAULT_EXCLUDE_PATTERNS.split(",")


def reference_hash(top, exclude_patterns, keep_langs):
    """module_auto_update's addon_hash.py (server-tools 18.0), as it is: what
    the database's stored checksums were computed with."""
    keep_langs = {lang.split("_")[0] for lang in keep_langs}
    m = hashlib.sha1()
    for dirpath, dirnames, filenames in os.walk(top):
        dirnames.sort()
        reldir = os.path.relpath(dirpath, top)
        if reldir == ".":
            reldir = ""
        for filename in sorted(filenames):
            filepath = os.path.join(reldir, filename)
            if any(fnmatch(filepath, p) for p in exclude_patterns):
                continue
            if keep_langs and reldir in {"i18n", "i18n_extra"}:
                basename, ext = os.path.splitext(filename)
                if ext == ".po" and basename.split("_")[0] not in keep_langs:
                    continue
            m.update(filepath.encode("utf-8"))
            with open(os.path.join(top, filepath), "rb") as f:
                m.update(f.read())
    return m.hexdigest()


class AddonHashTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addon = Path(tmp.name, "date_range")
        self.addon.joinpath("models").mkdir(parents=True)
        self.addon.joinpath("i18n").mkdir()
        self.addon.joinpath("static").mkdir()
        self.addon.joinpath("__manifest__.py").write_text("{'version': '18.0.1.0.0'}")
        self.addon.joinpath("models", "x.py").write_text("x = 1\n")
        self.addon.joinpath("i18n", "fr.po").write_text("msgid ''\n")
        self.addon.joinpath("i18n", "de.po").write_text("msgid ''\n")
        self.addon.joinpath("static", "app.js").write_text("1")

    def hash(self, dangling=None):
        return migrate_plan.addon_hash(str(self.addon), EXCLUDE, ["fr_FR"], dangling)

    def whool_build(self, target):
        links = self.addon / "build" / "__editable__" / "odoo" / "addons"
        links.mkdir(parents=True)
        self.addon.joinpath("build", ".gitignore").write_text("*")
        links.joinpath("date_range").symlink_to(target)
        return links / "date_range"

    def test_matches_module_auto_update(self):
        self.assertEqual(
            self.hash(), reference_hash(str(self.addon), EXCLUDE, ["fr_FR"])
        )

    def test_a_live_link_to_a_directory_is_not_hashed_by_either(self):
        self.whool_build(self.addon.resolve())
        self.assertEqual(
            self.hash(), reference_hash(str(self.addon), EXCLUDE, ["fr_FR"])
        )

    def test_a_dangling_link_is_left_out_and_said(self):
        clean = self.hash()
        # module_auto_update stops at it...
        link = self.whool_build("/gone/date_range")
        with self.assertRaises(FileNotFoundError):
            reference_hash(str(self.addon), EXCLUDE, ["fr_FR"])
        # ...this leaves it out: the build tree's .gitignore is still a file
        # of the addon, so the checksum is that of the tree without the link.
        dangling = []
        got = self.hash(dangling)
        self.assertEqual(dangling, [str(link)])
        link.unlink()
        self.assertEqual(got, reference_hash(str(self.addon), EXCLUDE, ["fr_FR"]))
        self.assertNotEqual(got, clean)

    def test_a_dangling_link_among_the_excluded_is_not_said(self):
        self.addon.joinpath("static", "gone.js").symlink_to("/gone/gone.js")
        dangling = []
        self.hash(dangling)
        self.assertEqual(dangling, [])

    def test_without_a_list_it_is_left_out_quietly(self):
        self.whool_build("/gone/date_range")
        self.hash()


if __name__ == "__main__":
    unittest.main(verbosity=2)
