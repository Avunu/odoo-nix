"""The root README's managed blocks (``readme.py``, ``odoo-nix readme``)."""

from __future__ import annotations

import unittest
from pathlib import Path

from odoo_nix_tools import readme
from support import SyncCase, run_cli

NAMES = readme.BLOCKS
MARKERS = "\n\n".join(
    f"<!-- odoo-nix:begin {n} -->\n<!-- odoo-nix:end {n} -->" for n in NAMES
)
OWN = "## Overview\n\nOurs, and it stays.\n"
ROOT = MARKERS.replace(
    "<!-- odoo-nix:begin addons -->", f"{OWN}\n<!-- odoo-nix:begin addons -->"
)
A = """# Fixture A

Does one thing, as `[x](y)` and [the other](../fixture_b/README.md) do,
over two lines. See [below](#why) and [Odoo](https://odoo.com).

Not in the overview.

## Why
"""


class Overview(unittest.TestCase):
    def test_first_paragraph(self) -> None:
        for text, want in {
            "# T\n\nOne\ntwo.\n\nThree.\n": "One\ntwo.",
            "<!-- (c)\n# no -->\n# T\nOne.\n": "One.",
            "**Bold** first\n": "",
            "# T\n\n**Bold** first.\n": "**Bold** first.",
            "# T\n\n## Why\n\nBecause.\n": "",
            "# T\n\n- a list\n": "",
            "# T\n\n[![CI](x)](y)\n": "",
            "# T\n": "",
            "": "",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(readme.overview(text), want)

    def test_links_move_to_the_root(self) -> None:
        for text, want in {
            "[a](../b/README.md)": "[a](b/README.md)",
            "[`a`](../b/)": "[`a`](b/)",
            "[a](docs/x.md#y)": "[a](a/docs/x.md#y)",
            "[a](#why)": "[a](a/README.md#why)",
            "[a](https://x.y/z)": "[a](https://x.y/z)",
            "`[a](b)`": "`[a](b)`",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(readme.rebase(text, "a"), want)


class Command(SyncCase):
    def addons(self, edit: dict[str, str | None] | None = None) -> Path:
        files = {"README.md": ROOT, "fixture_a/README.md": A, **(edit or {})}
        root = self.profile_fixture("standards-addons", "example-org", files)
        self.write(root, ok=False)
        self.commit(root)
        return root

    def readme(self, root: Path, *argv: str) -> tuple[int, str]:
        code, out, err = run_cli("readme", *argv, cwd=root)
        return code, out + err

    def test_blocks_are_rendered_and_the_rest_kept(self) -> None:
        root = self.addons()
        self.assertEqual((root / "README.md").read_text(), ROOT)  # sync leaves it
        self.assertEqual(self.readme(root, "--check")[0], 1)
        self.assertEqual((root / "README.md").read_text(), ROOT)
        self.assertEqual(self.readme(root)[0], 0)
        text = (root / "README.md").read_text()
        self.assertIn(OWN, text)
        self.assertIn("(fixture_a/README.md)\n\n`fixture_a`\n\nDoes one thing", text)
        self.assertIn("`[x](y)` and [the other](fixture_b/README.md)", text)
        self.assertIn("[below](fixture_a/README.md#why)", text)
        self.assertNotIn("Not in the overview", text)
        self.assertIn("`fixture_b`\n\nA stand-in addon", text)
        self.assertEqual(self.readme(root, "--check")[0], 0)
        self.assertEqual(self.readme(root)[0], 0)
        self.assertEqual((root / "README.md").read_text(), text)

    def test_drift_is_not_a_pull_requests_problem(self) -> None:
        root = self.addons()
        self.check(root)

    def test_a_readme_without_markers_is_left_alone(self) -> None:
        root = self.addons({"README.md": "# Mine\n", "fixture_a/README.md": "# A\n"})
        self.assertEqual(self.readme(root)[0], 0)
        self.assertEqual((root / "README.md").read_text(), "# Mine\n")
        self.check(root)

    def test_a_missing_readme_starts_with_the_markers(self) -> None:
        root = self.addons({"README.md": None})
        self.assertEqual((root / "README.md").read_text(), MARKERS + "\n")

    def test_what_a_pull_request_is_held_to(self) -> None:
        for name, edit, want in (
            ("no paragraph", {"fixture_a/README.md": "# A\n\n## Why\n"}, "no overview"),
            ("a colon", {"fixture_a/README.md": "# A\n\nAdds:\n\n- x\n"}, "colon"),
            (
                "a block gone",
                {
                    "README.md": ROOT.replace(
                        "<!-- odoo-nix:begin support -->\n<!-- odoo-nix:end support -->",
                        "",
                    )
                },
                "it needs each of",
            ),
            (
                "an open block",
                {"README.md": ROOT.replace("<!-- odoo-nix:end license -->", "")},
                "never ends",
            ),
        ):
            with self.subTest(name):
                code, out = self.check(self.addons(edit), ok=False)
                self.assertEqual(code, 1, out)
                self.assertIn(want, out)

    def test_the_docs_page_has_the_addons_too(self) -> None:
        page = (
            "---\ntitle: T\n---\n\nOurs.\n\n<!-- odoo-nix:begin addons -->\n"
            "<!-- odoo-nix:end addons -->\n\n## Ours too\n"
        )
        root = self.addons(
            {"docs/README.md": page, "docs/fixture_a.md": "# Fixture A\n"}
        )
        self.check(root)
        self.assertEqual(self.readme(root, "--check")[0], 1)
        self.assertEqual(self.readme(root)[0], 0)
        text = (root / "docs/README.md").read_text()
        self.assertTrue(text.startswith("---\ntitle: T\n---\n\nOurs.\n"))
        self.assertTrue(text.endswith("<!-- odoo-nix:end addons -->\n\n## Ours too\n"))
        self.assertIn("(fixture_a.md)\n\n`fixture_a`\n\nDoes one thing", text)
        self.assertIn("[the other](../fixture_b/README.md)", text)
        self.assertIn("[below](fixture_a.md#why)", text)
        self.assertIn("(../fixture_b/README.md)\n\n`fixture_b`", text)
        self.assertIn(
            "\n\n<!-- prettier-ignore-end -->\n\n<!-- odoo-nix:end addons -->", text
        )
        self.assertNotIn("prettier", (root / "README.md").read_text())
        self.assertEqual(self.readme(root, "--check")[0], 0)

    def test_the_docs_page_alone(self) -> None:
        page = "<!-- odoo-nix:begin addons -->\n<!-- odoo-nix:end addons -->\n"
        root = self.addons({"README.md": "# Mine\n", "docs/README.md": page})
        self.assertEqual(self.readme(root)[0], 0)
        self.assertEqual((root / "README.md").read_text(), "# Mine\n")
        self.assertIn("`fixture_a`", (root / "docs/README.md").read_text())
        root = self.addons({"README.md": "# Mine\n", "docs/README.md": page * 2})
        code, out = self.check(root, ok=False)
        self.assertEqual(code, 1, out)
        self.assertIn("docs/README.md", out)

    def test_the_old_table_key_gives_a_notice(self) -> None:
        root = self.addons()
        self.assertNotIn("addons-table", self.check(root)[1])
        profile = root / ".standards-profile/profile.toml"
        profile.write_text(
            profile.read_text().replace("[readme]\n", "[readme]\naddons-table = true\n")
        )
        self.assertIn("readme.addons-table does nothing", self.check(root)[1])


if __name__ == "__main__":
    unittest.main()
