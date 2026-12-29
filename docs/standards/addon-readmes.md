---
title: The README of an addon repository
description: "The root README.md of an addon repository: a header, a section per addon with the addon's own overview, installation, support, development and license, rendered by odoo-nix and refreshed by CI after each merge."
nav_title: READMEs
order: 8
tags: [standards, readme, addons, ci]
updated: 2026-12-28
---

# The README of an addon repository

With the `readme` module on, the root `README.md` of an addon repository is rendered from the addons. Every installable addon has a section, and what the section says comes from the addon itself. Nobody edits the list by hand, and nobody has to remember to run anything: CI refreshes the file after each merge.

## An addon's overview

The overview is the **first paragraph under the title of the addon's own `README.md`**:

```markdown
# Import Preview

A persistent reference sample per template, and a live preview of what each line's
pattern matches while you edit it.

## Why
```

Say what the addon does, in two or three sentences. Everything after that paragraph stays in the addon's README, which the section's heading links to. Relative links work: they are rewritten for the root.

`odoo-nix sync --check`, so the lint gate, fails when an installable addon has no such paragraph, or when it ends in a colon (the list it introduces would be missing from the root README).

## The blocks

The root README has six managed blocks, all required and in this order. Sections of your own go anywhere between them; an `## Overview` before `addons` is the usual place to say what the addons have in common.

| Block | What it holds |
| --- | --- |
| `header` | the addons' icon, `readme.title` (default: the repository's name), `readme.tagline`, and badges for CI, the license, the Odoo series and the documentation site |
| `addons` | a section per installable addon, sorted by folder: the manifest's `name`, the folder's name and the overview |
| `installation` | the branch to install from ([the release branch](versioning.md#the-release-branch) when there is one), and the repositories `externalSources` takes addons from |
| `support` | the documentation, `org.support-url` or GitHub issues, and `org.email` |
| `development` | the dev shell's first commands |
| `license` | the license most addons have, and the ones that differ |

Each is between two comments:

```markdown
<!-- odoo-nix:begin addons -->
<!-- odoo-nix:end addons -->
```

A repository without a `README.md` gets one with the six empty blocks from `odoo-init --sync`. To adopt them in a README of your own, add the markers. A README without markers is left alone.

```toml
[tool.odoo-nix.readme]
title = "Avunu EDI addons"
tagline = "Turn PDFs, emails and printed documents into Odoo records"
```

## The documentation site's page

`docs/README.md`, the repository's home on the documentation site, can hold the `addons` block too:

```markdown
<!-- odoo-nix:begin addons -->
<!-- odoo-nix:end addons -->
```

It is filled with the same sections. A heading links to the addon's page, `docs/<addon>.md`, when there is one (a symlink to `../<addon>/README.md` keeps it current by itself), and to the addon's README otherwise. The rest of the page is yours.

## How it stays up to date

After each merge to a series branch, the release workflow's `readme` job renders the blocks of both files. When something changed it opens a pull request, `chore: refresh the README`, which merges by itself once the required checks pass. It needs the CI App and `releases.branching = "series"`.

A pull request that adds or changes an addon therefore leaves the blocks alone, and `sync` neither writes the blocks nor reports them as out of date. If each pull request carried the change, porting it to a series with other addons would conflict.

To see the result before a merge, run `odoo-nix readme` (`--check` writes nothing and exits 1 when a block would change).
