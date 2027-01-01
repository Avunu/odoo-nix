"""Which tests a pull request's changes can reach (``tests.changed-only``, ``gate test``).

The addons under test share one database and one web client, and most tests run once all of
them are installed. So what Odoo loads from an addon (its Python, its XML and CSV data,
``static/``) may change what any other addon's tests see, those of the addons it stands on
too, and a change to it runs the whole suite. So does any file outside the addons (a lock
file, a submodule, a workflow) but the documentation: ``docs/`` and the root's Markdown,
which reach no test.

What is left is narrowed: an addon's tests, and files Odoo does not load itself, such as the
sources of a frontend. They reach their addon's tests and those of every addon that stands on
it: by its manifest's ``depends``, or because its code names the other (an import, a string
such as a file's path), which a manifest does not always say. A test file that names a
reached addon is reached too, and then it alone, not the rest of its addon; a changed
``test_*.py`` reaches itself and the files that import from it. Comments and docstrings do not
count: they name other addons to explain, not to use them.

Whatever this cannot tell is the whole suite (``Everything``). It also runs wherever there is
no pull request, so on the integration branch after each merge, which finds what two pull
requests break together.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass(frozen=True)
class Selection:
    """The addons whose own tests all run, and single test classes of others."""

    addons: tuple[str, ...] = ()
    classes: tuple[tuple[str, str], ...] = ()

    def __bool__(self) -> bool:
        return bool(self.addons or self.classes)

    def spec(self) -> str:
        """``odoo test --only``'s value: ``addon`` and ``addon:Class``, comma-separated."""
        return ",".join([*self.addons, *(f"{a}:{c}" for a, c in self.classes)])


def _docstrings(tree: ast.AST) -> set[int]:
    """The ids of the string nodes that only document: a statement that is a string."""
    return {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant | ast.JoinedStr)
    }


def named(tree: ast.AST, names: re.Pattern[str]) -> set[str]:
    """What of ``names`` the code says: in an import, an identifier or a string that is not
    a docstring."""
    skip = _docstrings(tree)
    found: set[str] = set()
    for node in ast.walk(tree):
        texts: Iterable[str | None] = ()
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str) and id(node) not in skip:
                texts = (node.value,)
        elif isinstance(node, ast.Import):
            texts = (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            texts = (node.module, *(alias.name for alias in node.names))
        elif isinstance(node, ast.Name):
            texts = (node.id,)
        elif isinstance(node, ast.Attribute):
            texts = (node.attr,)
        for text in texts:
            found.update(names.findall(text or ""))
    return found


#: What Odoo loads from an addon, outside its ``tests/``, with ``static/``.
LOADED = (".py", ".xml", ".csv", ".sql")


class Everything(Exception):
    """The changes may reach every test; the message says why."""


@dataclass(frozen=True)
class _Code:
    """What one file names, the classes it defines, and whether those are all its tests."""

    names: frozenset[str]
    classes: tuple[str, ...]
    plain: bool


def _test_file(path: PurePosixPath) -> str | None:
    """The module name of a ``tests/test_*.py`` directly in an addon (what Odoo loads tests
    from), from its path in the addon."""
    if len(path.parts) == 2 and path.match("tests/test_*.py"):
        return path.stem
    return None


def changed_parts(
    changed: Iterable[str], addons_root: str, addons: Iterable[str]
) -> tuple[set[str], set[tuple[str, str]]]:
    """The addons ``changed`` (paths from the repository's root) are in, and the test files,
    as (addon, module), among them. Raises ``Everything``."""
    known = set(addons)
    prefix = PurePosixPath(addons_root or ".").parts
    whole: set[str] = set()
    files: set[tuple[str, str]] = set()
    for name in changed:
        parts = PurePosixPath(name).parts
        inside = parts[len(prefix) :]
        if parts[: len(prefix)] == prefix and len(inside) > 1 and inside[0] in known:
            addon, path = inside[0], PurePosixPath(*inside[1:])
            if test := _test_file(path):
                files.add((addon, test))
            elif path.parts[0] == "tests":
                whole.add(addon)
            elif path.parts[0] == "static" or path.suffix in LOADED:
                raise Everything(f"{name} is part of what Odoo runs")
            else:
                whole.add(addon)
        elif parts[0] != "docs" and not (len(parts) == 1 and name.endswith(".md")):
            raise Everything(f"{name} is outside the addons")
    return whole, files


def _plain(node: ast.stmt) -> bool:
    """Whether a statement of a test file makes no test class but one it spells out: a call
    (``make_tests(globals())``), a loop, ``TestX = type(...)`` or a class decorator other
    than ``tagged`` may."""
    if isinstance(node, ast.ClassDef):
        return all(
            isinstance(d, ast.Call)
            and isinstance(d.func, ast.Name | ast.Attribute)
            and (d.func.id if isinstance(d.func, ast.Name) else d.func.attr) == "tagged"
            for d in node.decorator_list
        )
    if isinstance(node, ast.Assign | ast.AnnAssign):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return all(
            isinstance(name, ast.Name) and not name.id.startswith("Test")
            for target in targets
            for name in (target.elts if isinstance(target, ast.Tuple) else [target])
        )
    if isinstance(node, ast.Expr):
        return isinstance(node.value, ast.Constant)
    return isinstance(
        node, ast.Import | ast.ImportFrom | ast.FunctionDef | ast.AsyncFunctionDef
    )


def _read(path: Path, names: re.Pattern[str]) -> _Code:
    try:
        tree = ast.parse(path.read_bytes())
    except (OSError, SyntaxError, ValueError) as e:
        raise Everything(f"{path.name} cannot be read: {e}") from e
    return _Code(
        frozenset(named(tree, names)),
        tuple(node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)),
        all(map(_plain, tree.body)),
    )


def select(
    root: Path,
    addons_root: str,
    depends: Mapping[str, Sequence[str]],
    tested: Iterable[str],
    changed: Iterable[str],
) -> Selection:
    """The tests of ``tested`` that ``changed`` can reach. ``depends`` is every addon of the
    repository with its manifest's list. Raises ``Everything``."""
    whole, changed_files = changed_parts(changed, addons_root, depends)
    if not whole and not changed_files:
        return Selection()
    sources = {
        addon: sorted((root / addons_root / addon).rglob("*.py")) for addon in depends
    }
    tests = {
        path: test
        for addon, paths in sources.items()
        for path in paths
        if (test := _test_file(path.relative_to(root / addons_root / addon)))
    }
    words = sorted({*depends, *tests.values()}, key=len, reverse=True)
    names = re.compile(
        rf"(?<![A-Za-z0-9_])(?:{'|'.join(map(re.escape, words))})(?![A-Za-z0-9_])"
    )
    # What each addon stands on, and what each of its test files names beyond that: addons,
    # and the modules of test files, whichever addon these are in.
    uses = {addon: set(on) & set(depends) for addon, on in depends.items()}
    files: dict[tuple[str, str], _Code] = {}
    for addon, paths in sources.items():
        for path in paths:
            code = _read(path, names)
            if path in tests and code.classes and code.plain:
                files[addon, tests[path]] = code
            elif path.match("tests/__init__.py"):
                # It imports every test file, to have Odoo find them.
                uses[addon] |= code.names - set(tests.values())
            else:
                uses[addon] |= code.names
    # A changed test file that is gone, or whose tests its classes do not tell.
    whole |= {addon for addon, test in changed_files if (addon, test) not in files}
    hit = {key for key in changed_files if key in files}
    while True:
        reached = whole | {test for _, test in hit}
        more = {addon for addon, on in uses.items() if (on - {addon}) & reached}
        also = {
            (addon, test)
            for (addon, test), code in files.items()
            if (code.names - {addon, test}) & reached
        }
        if more <= whole and also <= hit:
            break
        whole |= more
        hit |= also
    wanted = set(tested)
    return Selection(
        addons=tuple(sorted(whole & wanted)),
        classes=tuple(
            sorted(
                {
                    (addon, name)
                    for addon, test in hit
                    if addon in wanted - whole
                    for name in files[addon, test].classes
                }
            )
        ),
    )
