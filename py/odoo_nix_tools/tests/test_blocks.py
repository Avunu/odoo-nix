"""The other sentinel block (DESIGN.md §3.1): ``.gitignore``'s ``dev-shell`` block,
which absorbs the same lines written by hand, on representative files
(``tests/shapes/gitignore``: two project checkouts' and edi-addons').

``absorb`` takes the hand-written lines the block holds and, with core CR4, a comment
paragraph left with nothing under it; every other line stays where it is.
"""

from __future__ import annotations

from support import PRODUCT, SHAPES, SyncCase, need_root

BEGIN = "# >>> odoo-nix: dev-shell (managed) >>>"
END = "# <<< odoo-nix: dev-shell (managed) <<<"
BODY = [
    "/odoo.conf",
    "/odools.toml",
    "/.venv",
    "/.devenv/",
    "/.direnv/",
    "/.odoo-nix/",
    "/tools/.venv",
    "/tools/.bin",
    "/node_modules",
    "/result",
    "/result-*",
    "__pycache__/",
    "*.py[cod]",
]
# shape → (fixture, product, lines that must stay outside the block)
GITIGNORE = {
    "edi-addons": (
        "standards-addons",
        PRODUCT,
        ["*.egg-info/", "node_modules/", ".ruff_cache/"],
    ),
    "project-a": (
        "standards-project",
        PRODUCT,
        ["odoo.log", "docs/.obsidian", "/.odoo-nix-backup/"],
    ),
    "project-b": ("standards-project", PRODUCT, ["/notes/"]),
}


def split(text: str) -> tuple[list[str], list[str]]:
    """(the block's body lines, every line outside it)."""
    lines = text.splitlines()
    begin, end = lines.index(BEGIN), lines.index(END)
    return lines[begin + 1 : end], lines[:begin] + lines[end + 1 :]


class Gitignore(SyncCase):
    def test_real_shapes(self) -> None:
        need_root(self)
        for name, (fixture, product, kept) in GITIGNORE.items():
            with self.subTest(shape=name):
                before = (SHAPES / "gitignore" / f"{name}.gitignore").read_text()
                root = self.profile_fixture(fixture, "minimal", {".gitignore": before})
                self.write(root, product=product)
                after = (root / ".gitignore").read_text()
                body, outside = split(after)
                self.assertEqual(body, BODY)
                for line in kept:
                    self.assertIn(line, outside)
                # Nothing the block holds is left outside it, and no line was added.
                self.assertFalse(set(BODY) & {line.strip() for line in outside})
                self.assertLessEqual(
                    {line for line in outside if line.strip()},
                    {line for line in before.splitlines() if line.strip()},
                )
                self.commit(root)
                self.write(root, product=product)
                self.assertEqual((root / ".gitignore").read_text(), after)
                self.check(root, product=product)

    def test_emptied_comment_paragraphs_go(self) -> None:
        """edi-addons' two comment paragraphs ("# odoo-nix addons mode: links …",
        "# devenv state: …") head only lines the block absorbs (core CR4)."""
        before = (SHAPES / "gitignore" / "edi-addons.gitignore").read_text()
        self.assertIn("# odoo-nix addons mode: links the dev shell makes", before)
        root = self.profile_fixture(
            "standards-addons", "minimal", {".gitignore": before}
        )
        self.write(root)
        after = (root / ".gitignore").read_text()
        self.assertNotIn("# odoo-nix addons mode", after)
        self.assertNotIn("# devenv state", after)

    def test_missing_file_is_created(self) -> None:
        root = self.profile_fixture(
            "standards-project", "minimal", {".gitignore": None}
        )
        self.write(root)
        self.assertEqual(
            (root / ".gitignore").read_text(), "\n".join([BEGIN, *BODY, END]) + "\n"
        )
