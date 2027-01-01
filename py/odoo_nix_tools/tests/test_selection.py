"""``odoo_nix_tools.selection``: which tests a pull request's changes reach
(``tests.changed-only``). It may run a test too many, never one too few: what it cannot tell
is the whole suite."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from odoo_nix_tools.selection import Everything, Selection, select

DEPENDS = {
    "core": ["base"],
    "api": ["core", "web"],
    "app": ["api"],
    "tool": [],
    "demo": ["core"],
}


class Select(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for addon in DEPENDS:
            self.write(addon, "__init__.py", "")
            self.write(addon, "tests/test_own.py", f"class Test{addon.title()}: pass\n")

    def write(self, addon: str, name: str, text: str) -> None:
        path = self.root / "custom" / addon / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def select(self, *changed: str, tested=tuple(DEPENDS)) -> Selection:
        return select(self.root, "custom", DEPENDS, tested, changed)

    def test_dependents(self) -> None:
        for changed, addons in (
            ("core", ("api", "app", "core", "demo")),
            ("api", ("api", "app")),
            ("app", ("app",)),
            ("tool", ("tool",)),
        ):
            for name in ("src/x.tsx", "tests/common.py", "tests/__init__.py", "a.md"):
                got = self.select(f"custom/{changed}/{name}")
                self.assertEqual(got, Selection(addons), name)

    def test_everything(self) -> None:
        # What Odoo loads from an addon changes the database and web client all share.
        for changed in (
            "custom/app/data/a.sql",
            "custom/app/models/a.py",
            "custom/app/__manifest__.py",
            "custom/app/views/a.xml",
            "custom/app/security/ir.model.access.csv",
            "custom/app/static/src/a.js",
            "flake.lock",
            "modules/oca",
            "odoo",
            ".github/workflows/ci.yml",
            "tools/notes.md",
            "custom/README",
            "custom/gone/src/a.ts",
        ):
            with self.subTest(changed), self.assertRaises(Everything) as caught:
                self.select("custom/tool/src/a.ts", changed)
            self.assertIn(changed, str(caught.exception))

    def test_a_test_file_that_names_it(self) -> None:
        self.write(
            "core",
            "tests/test_screens.py",
            'class TestA:\n    P = file_path("app/src/screens")\nclass TestB: pass\n',
        )
        got = self.select("custom/app/src/screens/a.tsx")
        self.assertEqual(
            got, Selection(("app",), (("core", "TestA"), ("core", "TestB")))
        )
        self.assertEqual(got.spec(), "app,core:TestA,core:TestB")

    def test_a_changed_test_file(self) -> None:
        got = self.select("custom/core/tests/test_own.py")
        self.assertEqual(got, Selection((), (("core", "TestCore"),)))

    def test_what_borrows_from_a_test_file(self) -> None:
        self.write("core", "tests/__init__.py", "from . import test_a, test_b, test_c")
        self.write("core", "tests/test_a.py", "class TestA:\n    at = 'app/src'\n")
        self.write(
            "core", "tests/test_b.py", "from .test_a import X\nclass TestB: pass\n"
        )
        self.write(
            "core", "tests/test_c.py", "from . import test_b\nclass TestC: pass\n"
        )
        self.write(
            "demo",
            "tests/test_d.py",
            "from odoo.addons.core.tests.test_c import Y\nclass TestD: pass\n",
        )
        classes = (
            ("core", "TestA"),
            ("core", "TestB"),
            ("core", "TestC"),
            ("demo", "TestD"),
        )
        for changed, addons in (
            ("custom/core/tests/test_a.py", ()),
            ("custom/app/src/a.ts", ("app",)),
        ):
            self.assertEqual(self.select(changed), Selection(addons, classes))

    def test_a_test_file_with_no_class_or_gone(self) -> None:
        self.write("tool", "tests/test_made.py", "make_tests(globals())\n")
        for name in ("test_made.py", "test_gone.py"):
            got = self.select(f"custom/tool/tests/{name}")
            self.assertEqual(got, Selection(("tool",)))

    def test_a_test_file_that_makes_tests_as_it_loads(self) -> None:
        # Its classes are not all its tests, so its addon runs whole.
        for made in (
            "make_tests(globals())",
            "for n in range(3):\n    globals()[f'Test{n}'] = type(f'Test{n}', (Base,), {})",
            "TestMade = make_test()",
            "globals()['TestMade'] = make_test()",
            "@parameterized_class([{'n': 1}])\nclass TestN: pass",
        ):
            with self.subTest(made):
                own = f"from x import Base\nclass TestTool: pass\n{made}\n"
                self.write("tool", "tests/test_own.py", own)
                got = self.select("custom/tool/tests/test_own.py")
                self.assertEqual(got, Selection(("tool",)))

    def test_a_usual_test_file_runs_alone(self) -> None:
        self.write(
            "tool",
            "tests/test_own.py",
            '"""Doc."""\nimport logging\nfrom odoo.tests import common, tagged\n'
            "_logger = logging.getLogger(__name__)\nA, B = 1, 2\nC: int = 3\n"
            "def helper(): pass\n"
            "@tagged('post_install')\nclass TestTool: pass\n"
            "@common.tagged('x')\nclass TestMore: pass\n",
        )
        got = self.select("custom/tool/tests/test_own.py")
        self.assertEqual(
            got, Selection((), (("tool", "TestMore"), ("tool", "TestTool")))
        )

    def test_an_addons_own_code_or_its_tests_helper(self) -> None:
        # Then any of its tests may use it, and so may those of what stands on it.
        for name in ("models/a.py", "tests/common.py", "tests/__init__.py"):
            with self.subTest(name):
                self.setUp()
                self.write("demo", name, "from odoo.addons.tool import x\n")
                self.assertEqual(
                    self.select("custom/tool/a.ts"), Selection(("demo", "tool"))
                )

    def test_comments_docstrings_and_longer_names_do_not_count(self) -> None:
        self.write(
            "core",
            "models/a.py",
            '"""See tool."""\n# tool\nclass A:\n    """tool"""\n    x = "toolbox my_tool"\n',
        )
        self.assertEqual(self.select("custom/tool/a.ts"), Selection(("tool",)))

    def test_no_test(self) -> None:
        for changed in (["docs/a.md", "README.md"], []):
            got = self.select(*changed)
            self.assertEqual(got, Selection())
            self.assertFalse(got)

    def test_untested_addons_are_not_run_but_reach_others(self) -> None:
        got = self.select("custom/api/a.ts", tested=("app", "core"))
        self.assertEqual(got, Selection(("app",)))

    def test_a_file_python_cannot_read(self) -> None:
        self.write("demo", "models/broken.py", "def (:\n")
        with self.assertRaisesRegex(Everything, "broken.py cannot be read"):
            self.select("custom/tool/a.ts")

    def test_addons_at_the_root(self) -> None:
        for path in (self.root / "custom").iterdir():
            path.rename(self.root / path.name)
        got = select(self.root, ".", DEPENDS, DEPENDS, ["app/a.ts", "README.md"])
        self.assertEqual(got, Selection(("app",)))


if __name__ == "__main__":
    unittest.main()
