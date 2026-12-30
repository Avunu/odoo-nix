"""lib/odoo_nix_cli/sanitize.py's rules and its search for real values, and
fork.py's database names, without a database.

Run: python3 -I tests/test_sanitize.py <dir holding odoo_nix_cli>   (checks.sanitize-unit)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(sys.argv.pop(1)))

from odoo_nix_cli import fork, sanitize
from odoo_nix_cli.sanitize import Column, Known, Rules, SanitizeError


def column(ttype=None, category="S"):
    return Column("public", "t", "c", category, "text", None, False, ttype, True)


class RulesTest(unittest.TestCase):
    def test_the_careful_answer_wins(self):
        rules = Rules.parse(
            'keep = ["t.*"]\nclear = ["t.gone"]\n[fake]\n"*.email" = "email"\n"t.email" = "blank"',
            "x",
        )
        self.assertEqual(rules.action("t", "a"), "keep")
        self.assertEqual(rules.action("t", "gone"), "clear")
        self.assertEqual(rules.action("u", "email"), "email")
        self.assertEqual(rules.action("t", "email"), "blank")
        self.assertIsNone(rules.action("u", "a"))

    def test_refusals(self):
        for text in (
            'keep = ["*.*"]',
            'keep = ["*.?*"]',
            'keep = ["name"]',
            'keep = "t.a"',
            'keeps = ["t.a"]',
            '[fake]\n"t.a" = "nmae"',
            "keep = [",
        ):
            with self.subTest(text), self.assertRaises(SanitizeError):
                Rules.parse(text, "x")

    def test_the_builtin_rules(self):
        rules = sanitize.builtin_rules()
        self.assertEqual(rules.action("res_partner", "name"), "name")
        self.assertEqual(rules.action("sale_order", "name"), "keep")
        self.assertEqual(rules.action("hr_employee", "birthday"), "clear")
        # Not named, so blanked.
        self.assertIsNone(rules.action("res_partner", "comment"))
        self.assertIsNone(rules.action("payment_provider", "stripe_secret_key"))

    def test_what_can_hold_text(self):
        self.assertTrue(column("char").free)
        self.assertTrue(column(None, "U").free)  # a json column nothing describes
        self.assertTrue(column("html", "U").free)
        self.assertFalse(column("selection").free)
        self.assertFalse(column("many2one", "U").free)  # company-dependent: jsonb
        self.assertFalse(column(None, "N").free)


class KnownTest(unittest.TestCase):
    def setUp(self):
        self.known = Known(["Public User", "info@sample.test", "ROW-07"])
        for kind, value in (
            ("name", "Ezekiel  Stoltz"),
            ("name", "Public user"),
            ("name", "Acme"),
            ("street", "12 Old Mill Road"),
            ("email", "Zeke <Zeke@Mail.test>"),
            ("email", "info@sample.test"),
            ("phone", "+1 (717) 555-0142"),
            ("code", "STZ41"),
            ("code", "ABCDE"),
            ("code", "Row-07"),
        ):
            self.known.add(kind, value)

    def test_found(self):
        for text, kind in (
            ("call ezekiel stoltz.", "name or address"),
            ("<b>Ezekiel</b> Stoltz", "name or address"),
            ("at 12 old mill road, back door", "name or address"),
            ("to zeke@mail.test", "email"),
            ("ring 717-555-0142 now", "phone or account number"),
            ("Ezekiel Smith, 14 Old Mill Lane, zek@mail.test, 717-555-0143", None),
            ("INV/STZ41/2026", "code"),
            ("ABCDE and STZ42", None),
            ("see row-07", None),
            ("Public User at Acme, info@sample.test", None),
        ):
            with self.subTest(text):
                self.assertEqual(self.known.find(text), kind)


class NameTest(unittest.TestCase):
    def test_a_branch_as_a_database(self):
        self.assertEqual(fork.database_name("feat/ab_core-gifts"), "feat-ab_core-gifts")
        self.assertEqual(fork.database_name("--/x y/"), "x-y")
        self.assertEqual(len(fork.database_name("a" * 90)), 63)
        self.assertEqual(fork.database_name("///"), "")


if __name__ == "__main__":
    unittest.main()
