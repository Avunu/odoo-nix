"""``odoo-nix readme [--check]``: render the managed blocks of an addon repository's root
``README.md`` (``readme.py``): the header, a section per addon with the addon's own overview,
the installation, support, development and license.

The release workflow's ``readme`` job runs it after each merge and opens a pull request with
the result, so a contributor never has to: run it to see how an overview reads. A README
without the blocks' markers is left alone.

Exit 0, 1 when ``--check`` finds a block to write, 2 for the configuration.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING

from standards_core.commands import Command, help_text
from standards_core.common.report import CLEAN, DRIFT, ConfigError

from odoo_nix_tools import readme
from odoo_nix_tools.commands import common

if TYPE_CHECKING:
    from standards_core.product import Product


def run(args: argparse.Namespace) -> int:
    product: Product = args.product
    rc = common.load(product)
    if rc.facts.get("shape") != "addons":
        raise ConfigError("odoo-nix readme works in an addon repository")
    root = Path(rc.root)
    found = (
        readme.rendered(product, root, rc.cfg, rc.modules, rc.facts)
        if rc.modules.get("readme")
        else None
    )
    if found is None:
        print(f"{readme.PATH}: no managed blocks")
        return CLEAN
    current, wanted = found
    if current == wanted:
        print(f"{readme.PATH}: ok")
        return CLEAN
    if args.check:
        print(f"{readme.PATH}: the managed blocks differ (odoo-nix readme writes them)")
        return DRIFT
    (root / readme.PATH).write_text(wanted, encoding="utf-8")
    print(f"{readme.PATH}: written")
    return CLEAN


def register(sub: argparse._SubParsersAction, product: Product) -> None:
    p = sub.add_parser(
        "readme",
        help="render the root README's managed blocks from the addons",
        description=help_text(product, "readme", __doc__ or ""),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 when a block would change",
    )
    p.set_defaults(func=run)


README = Command("readme", register)
