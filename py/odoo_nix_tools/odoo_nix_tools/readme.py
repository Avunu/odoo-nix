"""The root ``README.md`` of an addon repository (DESIGN.md §3.1, readme): six managed blocks
with the repository's own sections between them::

    <!-- odoo-nix:begin addons -->
    …rendered…
    <!-- odoo-nix:end addons -->

``header``, ``addons``, ``installation``, ``support``, ``development`` and ``license``, in
that order, each rendered from ``data/templates/readme/<name>.md.j2``. ``addons`` has a
section per installable addon: the manifest's name, and the addon's own overview, the first
paragraph under the title of its ``README.md``. An addon says what it is in one place.

The blocks are not sync's. An addon's pull request leaves the root README alone, and after
the merge the release workflow's ``readme`` job runs ``odoo-nix readme`` and opens a pull
request with what changed. Written in each pull request instead, the block would conflict in
every port to a series that has other addons. ``checks`` (part of ``sync --check``) holds a
pull request to what that job needs: the markers, and an overview in every addon.

A README without any marker is the repository's own, and nothing here touches it.

``docs/README.md``, the documentation site's home of the repository, can hold the ``addons``
block too. The rest of that page is the repository's own. An addon's heading links to its
page there (``docs/<addon>.md``, usually a symlink to its README) when it has one.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlsplit

from standards_core.common.report import ConfigError
from standards_core.scaffold import blocks, render

from odoo_nix_tools import manifests, release, series

if TYPE_CHECKING:
    from standards_core.product import Product

PATH = "README.md"
BLOCKS = ("header", "addons", "installation", "support", "development", "license")
DOCS = "docs/README.md"
PAGES = {PATH: BLOCKS, DOCS: ("addons",)}

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# What cannot start a paragraph: a heading, list, table, quote, HTML, code or badge line.
_NOT_PROSE = re.compile(r"#|[-*+]\s|\d+[.)]\s|\||>|<|```|~~~|\[?!\[")
_CODE_SPAN = re.compile(r"(`+)(?:(?!`).)+?\1(?!`)", re.DOTALL)
_TARGET = re.compile(r"\]\((?P<target>[^)\s]+)")
_EXTERNAL = re.compile(r"\bsrc\s*=\s*inputs\.(?P<name>[\w-]+)\s*;")
_GITHUB = re.compile(r"github:(?P<repo>[^/]+/[^/?]+)")


# --- the addons' overviews -----------------------------------------------------------------


def overview(text: str) -> str:
    """The first paragraph under the title of an addon's README; "" when something else
    (a heading, a list) comes first."""
    lines = _COMMENT.sub("", text).splitlines()
    title = next((n for n, line in enumerate(lines) if line.startswith("# ")), None)
    if title is None:
        return ""
    rest = lines[title + 1 :]
    while rest and not rest[0].strip():
        rest.pop(0)
    if not rest or _NOT_PROSE.match(rest[0].lstrip()):
        return ""
    out = []
    for line in rest:
        if not line.strip():
            break
        out.append(line.rstrip())
    return "\n".join(out)


def rebase(text: str, path: str, href: Callable[[str], str] = str) -> str:
    """``text``'s relative links, written for the addon at ``path``, as the root's; ``href``
    says how the page that shows them writes a path of the repository."""

    def moved(m: re.Match[str]) -> str:
        target = m["target"]
        if target.startswith("#"):
            return f"]({href(f'{path}/{PATH}')}{target}"
        if target.startswith("/") or urlsplit(target).scheme:
            return m[0]
        target, hash_, anchor = target.partition("#")
        slash = "/" if target.endswith("/") else ""
        moved_to = posixpath.normpath(posixpath.join(path, target))
        return f"]({href(moved_to)}{slash}{hash_}{anchor}"

    out, last = [], 0
    for span in _CODE_SPAN.finditer(text):
        out += [_TARGET.sub(moved, text[last : span.start()]), span[0]]
        last = span.end()
    return "".join([*out, _TARGET.sub(moved, text[last:])])


def _read(root: Path, path: str) -> str:
    try:
        return (root / path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"cannot read {path}: {e}") from e


def _installable(facts: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [a for a in facts.get("addons", []) if a["installable"]]


def _docs_href(root: Path, addons: list[Mapping[str, Any]]) -> Callable[[str], str]:
    """A path of the repository as ``docs/README.md`` links it: an addon's README is its page
    beside it, when there is one."""
    pages = {
        f"{a['path']}/{PATH}": f"{a['name']}.md"
        for a in addons
        if (root / "docs" / f"{a['name']}.md").is_file()
    }
    return lambda path: pages.get(path) or f"../{path}"


def _addon(
    root: Path, addon: Mapping[str, Any], href: Callable[[str], str]
) -> dict[str, str]:
    path = str(addon["path"])
    manifest = manifests.literal(
        _read(root, f"{path}/__manifest__.py"), f"{path}/__manifest__.py"
    )
    title = " ".join(str(manifest.get("name") or addon["name"]).split())
    return {
        "name": str(addon["name"]),
        "link": href(f"{path}/{PATH}"),
        "title": title.replace("[", "\\[").replace("]", "\\]"),
        "overview": rebase(overview(_read(root, f"{path}/{PATH}")), path, href)
        or str(addon["summary"]),
    }


# --- the blocks ----------------------------------------------------------------------------


def _scan(product: Product, text: str, page: str = PATH) -> list[blocks.Found]:
    wanted = PAGES[page]
    found = [
        f
        for f in blocks.scan(text, product, "html", path=page, owned=wanted)
        if not f.foreign
    ]
    names = [f.name for f in found]
    if names and names != list(wanted):
        raise ConfigError(
            f"{page}: the managed blocks are {', '.join(map(str, names))}; it needs"
            f" each of {', '.join(wanted)}, in that order"
        )
    return found


def problems(
    product: Product, root: Path, facts: Mapping[str, Any]
) -> list[tuple[str, str]]:
    """``(path, problem)`` for what the ``readme`` job could not render."""
    if facts.get("shape") != "addons":
        return []
    out = []
    managed = False
    for page in PAGES:
        try:
            managed = bool(_scan(product, _read(root, page), page)) or managed
        except ConfigError as e:
            out.append((page, str(e)))
    if not managed:
        return out
    for addon in _installable(facts):
        if addon["readme"] != PATH:  # none at all is readme.required's to report
            continue
        path = f"{addon['path']}/{PATH}"
        text = overview(_read(root, path))
        problem = ""
        if not text:
            problem = (
                "no overview: say what the addon does in a paragraph under the title"
            )
        elif text.endswith(":"):
            problem = (
                "the overview (its first paragraph) ends in a colon: the root README"
                " shows it without what follows"
            )
        if problem:
            out.append((path, problem))
    return out


def _sources(root: Path, facts: Mapping[str, Any]) -> list[str]:
    """The GitHub repositories ``externalSources`` takes addons from, sorted."""
    inputs = (facts.get("flake") or {}).get("inputs") or {}
    found = set()
    flake = _read(root, "flake.nix")
    for m in _EXTERNAL.finditer(flake):
        repo = _GITHUB.match(str(inputs.get(m["name"]) or ""))
        if repo:
            # The fact is lowercase; the flake has the owner's own spelling.
            written = re.search(re.escape(repo["repo"]), flake, re.IGNORECASE)
            found.add(written[0] if written else repo["repo"])
    return sorted(found, key=str.lower)


def _badge(label: str, value: str) -> str:
    def part(text: str) -> str:
        return quote(text.replace("-", "--").replace("_", "__"), safe="")

    return f"https://img.shields.io/badge/{part(label)}-{part(value)}-blue"


def _logo(root: Path, addons: list[Mapping[str, Any]]) -> str:
    for addon in addons:
        for name in ("icon.svg", "icon.png"):
            path = f"{addon['path']}/static/description/{name}"
            if (root / path).is_file():
                return path
    return ""


def values(
    root: Path,
    cfg: Mapping[str, Any],
    modules: Mapping[str, Any],
    facts: Mapping[str, Any],
) -> dict[str, Any]:
    """What the block templates read."""
    repo = str(cfg.get("repo") or "")
    if not repo:
        raise ConfigError(
            f'{PATH} links the repository, which is unknown: set repo ("<owner>/<repo>")'
            " or an origin remote"
        )
    org = cfg.get("org") or {}

    def org_url(key: str) -> str:
        out = str(org.get(key) or "")
        for name, value in series.url_pairs(repo):
            out = out.replace("{" + name + "}", value)
        return out

    readme = cfg.get("readme") or {}
    found = _installable(facts)
    counts = Counter(str(a["license"] or "") for a in found)
    licence = counts.most_common(1)[0][0] if counts else str(org.get("license") or "")
    docs = org_url("docs-url") if (root / "docs/README.md").is_file() else ""
    docs_at = urlsplit(docs)
    odoo = str(facts["series"])
    integration = str(cfg["integration-branch"])
    return {
        "repo": repo,
        "repo_name": repo.split("/")[-1],
        "title": readme.get("title") or repo.split("/")[-1],
        "tagline": readme.get("tagline") or "",
        "series": odoo,
        "integration": integration,
        "branch": release.series_release_branch(cfg, facts) or integration,
        "releases": bool(modules.get("releases")),
        "ci": bool(modules.get("ci")),
        "logo": _logo(root, found),
        "odoo_badge": _badge("Odoo", odoo),
        "license": licence,
        "license_badge": _badge("license", licence),
        "license_file": (root / "LICENSE").is_file(),
        "other_licenses": [
            (a["name"], a["license"]) for a in found if (a["license"] or "") != licence
        ],
        "copyright_holder": str(org.get("copyright-holder") or ""),
        "docs_url": docs,
        "docs_label": f"{docs_at.netloc}{docs_at.path}",
        "docs_badge": _badge("docs", docs_at.netloc),
        "dev_docs_url": org_url("dev-docs-url"),
        "support_url": org_url("support-url"),
        "email": str(org.get("email") or ""),
        "sources": _sources(root, facts),
    }


def rendered(
    product: Product,
    root: Path,
    cfg: Mapping[str, Any],
    modules: Mapping[str, Any],
    facts: Mapping[str, Any],
) -> dict[str, tuple[str, str]]:
    """Each page that has managed blocks: its text as it is, and with every block rendered."""
    out = {}
    for page in PAGES:
        current = _read(root, page)
        found = _scan(product, current, page)
        if not found:
            continue
        addons = _installable(facts)
        docs = page == DOCS
        href = _docs_href(root, addons) if docs else str
        data = {
            # The docs page needs no more than its addons, so no repository's name either.
            **({} if docs else values(root, cfg, modules, facts)),
            "addons": [_addon(root, a, href) for a in addons],
            "prettier": docs,
        }
        out[page] = current, _fill(product, current, found, data)
    return out


def _fill(
    product: Product, current: str, found: list[blocks.Found], data: Mapping[str, Any]
) -> str:
    env = render.environment(product)
    lines = current.split("\n")
    out: list[str] = []
    last = 0
    for block in found:
        body = env.get_template(f"readme/{block.name}.md.j2").render(**data)
        # A blank line on each side: GitHub reads Markdown again only after one.
        out += [*lines[last : block.begin + 1], "", *body.strip("\n").split("\n"), ""]
        last = block.end
    return "\n".join([*out, *lines[last:]])
