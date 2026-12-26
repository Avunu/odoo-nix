---
title: Versioning
description: How odoo-nix and odoo-nix-tools are released and pinned, the frozen profile snapshots, the version-skew checks, how a release reaches your repositories, and the addons' <series>.x.y.z releases (tagged per addon by release-please, with a zip and a wheel each).
order: 5
tags: [standards, versioning, releases, skew]
updated: 2026-12-24
---

## odoo-nix's own releases

odoo-nix and odoo-nix-tools are one release with one version: `version.txt`, `py/odoo_nix_tools/pyproject.toml` and `odoo_nix_tools.__version__` move together (the `standards-version` check holds them equal). release-please opens the release pull request on `main` from the conventional commits since the last tag: `fix:` makes a patch, `feat:` a minor, and a major is only a `Release-As: <N>.0.0` footer (pr-policy refuses `!` and `BREAKING CHANGE`). On the release pull request, a `fixtures` job re-renders the standards fixtures for the new version (odoo-nix-tools' dev lock) and pushes them to the PR's branch, so every commit on `main`, the release's included, keeps its checks green. After the merge it tags `vX.Y.Z` and fast-forwards **`release`** to the tag. `release` carries every release, a major one included: what keeps a checkout off a release it is not ready for is its `flake.lock`, which moves only when the checkout updates it.

A checkout follows that branch: the `dev-shell` inputs block writes `odoo-nix.url = "github:Avunu/odoo-nix/release";` (`dev-shell.odoo-nix-url` overrides it), and `flake.lock` pins the commit. The caller workflows name the same commit and its version: `uses: Avunu/odoo-nix/.github/workflows/odoo-lint.yml@<sha> # v2.3.0`.

## Profile snapshots

A built-in profile never changes once a release ships it (see [Profiles](profiles.md#the-built-in-profiles)): `minimal` is frozen for 2.x, and `recommended@2.3` is the first `recommended` snapshot. A minor that changes `recommended` adds `recommended@2.<minor>.toml`, so a checkout that names a snapshot keeps its rules across odoo-nix upgrades, and one that names plain `recommended` moves to the newest on its next sync.

An org profile states the odoo-nix it needs with `requires-odoo-nix = ">=3.0,<4"`; a checkout whose odoo-nix-tools falls outside the range is exit 3. A major release is outside every range written before it, so the profile widens its upper bound (a release of the profile) before its checkouts take that release; a lower bound the old major still meets, such as `">=2.8,<4"`, lets checkouts on either major share it while they move.

## Version skew

The files in a checkout, its `flake.lock` and the tools that check them must name one odoo-nix. `sync --check` (and so the lint gate) reports each disagreement as exit 3:

1. **The tools**: `--expect-rev` (`$ODOO_NIX_EXPECT_REV`; in CI the lint gate's `odoo-lint.yml` exports it from its own step reading `flake.lock`, and `standards-install` exports it in the jobs that install with uv) must be the odoo-nix revision `flake.lock` pins.
2. **The callers**: every `uses:` of an `odoo-*.yml` workflow must name the locked revision and the running version.
3. **The core**: the standards-core the tools run must be the nix-devops commit the locked odoo-nix pins.

`ODOO_NIX_ALLOW_SKEW=1` turns the three off, for odoo-nix's own tests and fixtures. Locally `odoo-init --sync` runs from the odoo-nix the lock pins (after phase A locks the flake it re-executes there when that is another release), so a sync never writes files for a different odoo-nix than the lock's.

## How a release reaches a repository

Dependabot never moves `odoo-nix` or `standards-profile` (the decision table closes those PRs). A release reaches a checkout through:

```bash
odoo-nix repo rollout --to v2.3.0 --repo Avunu/edi-addons      # or --all --fleet fleet.json
odoo-nix repo rollout --profile-to latest --all --fleet fleet.json
```

For each repository, in a temporary clone of its integration branch: `nix flake update odoo-nix` (or `standards-profile`), `nix run --no-pure-eval .#relock`, `nix run --no-pure-eval .#odoo-init -- --sync`, then a commit `chore(deps): odoo-nix v2.3.0`, a push of `standards/odoo-nix-v2.3.0`, a pull request and, unless `--no-auto-merge`, auto-merge. It runs with your own `gh` token (scope `workflow`): the bump rewrites caller workflows, which `GITHUB_TOKEN` cannot push. `--dry-run` prints the plan. A checkout whose flake still names an old per-major branch is not reached: move it to `release` first ([Upgrading](../development/upgrading.md#which-odoo-nix-to-follow)).

## odoo-nix's pin of standards-core

odoo-nix reaches the engine three ways: `flake.lock`'s `nix-devops` node, the `standards-core @ git+https://github.com/Avunu/nix-devops@<sha>#subdirectory=standards` dependency of odoo-nix-tools (what `uv tool install` resolves), and every `Avunu/nix-devops/…@<sha>` in `.github/**`. They name one commit, which is on nix-devops's `main` or a `v*` tag. `nix run .#bump-base -- <tag|sha> [COMMENT]` moves all three at once, and the dev lock (`py/odoo_nix_tools/uv.lock`) with them; the `standards-core-pins` flake check compares them offline, and check.yml's `standards-core-pins` job adds the reachability. Dependabot is told to leave them alone.

## The addons' release flow

Under `releases` (addon repositories), each addon carries its own version, `<series>.x.y.z` (`releases.version-scheme = "odoo-series"`), raised from the conventional commits that touch it:

| Commit | Raises | `18.0.1.2.3` becomes |
| --- | --- | --- |
| `fix:`, `perf:` | z | `18.0.1.2.4` |
| `feat:` | y, z to 0 | `18.0.1.3.0` |
| `!` or `BREAKING CHANGE` | x, y and z to 0 | `18.0.2.0.0` |

A change only under `tests/`, `readme/`, `i18n/`, `i18n_extra/` or `static/description/` raises nothing (nor does a `docs:` commit to a README). The version prefix must be the series (`17.0.1.0.0` in an 18.0 repository is a `check manifests` problem). Two branchings release addons (a project has a third, [`production`](production-releases.md)): `series`, where release-please tags each release and publishes it with its zip and wheel, and `develop+series`, a post-merge bump with no tags.

### `series`: parallel series branches, tagged releases

`releases.branching = "series"` is how OCA works, with releases on top. Each series has its branch (`18.0`, `19.0`, …), and **each is its own integration branch**: pull requests go to the series they are for, so the series move on in parallel. A release is a tag, and nothing moves a branch unless you turn on the [release branch](#the-release-branch).

1. Pull requests target the series branch. pr-policy refuses one that moves a manifest's version by hand: versions move in the release PR (a `Release-As: x.y.z` footer picks one).
2. After each merge, `release.yml` runs `odoo-release-please.yml` on that series. release-please keeps **one release PR** open (`chore(release): release 18.0`, branch `release-please--branches--18.0`) with each changed addon's next version and its `CHANGELOG.md`, and the workflow writes those versions into the addons' `__manifest__.py` on the PR's branch (`odoo-nix release sync`; release-please cannot edit a Python manifest).
3. **Merging the release PR releases.** release-please tags each changed addon `<addon>-<series>.x.y.z` (`web_theme_carbon-18.0.1.0.2`) and publishes its GitHub release with the changelog section as notes. The workflow then builds, in the dev shell, the addon's **zip** (`web_theme_carbon-18.0.1.0.2.zip`: the addon directory at its root) and its **wheel** (`odoo_addon_web_theme_carbon-18.0.1.0.2-py3-none-any.whl`, from whool) and attaches both.

The tags carry the series, so `web_theme_carbon-18.0.1.0.2` and `web_theme_carbon-19.0.1.0.2` never collide, and release-please finds each series' last release by its component, `<addon>-<series>`.

An addon with no release on its series yet (every addon when a repository adopts this flow, and each new addon) gets one at the head of the series branch, for the version its manifest has, before release-please runs, so release-please counts its commits from there rather than from the addon's first commit.

`release-please-config.json` and `.release-please-manifest.json` are managed files rendered from the manifests (`odoo-nix sync`), so `sync --check` fails whenever a manifest's version and release-please's disagree. release-please's own files (the changelogs and its manifest) are left out of the pre-commit hooks, which would reformat them.

**Installing a release without git.** Download the zip from the release, unpack it into a directory on the server's `addons_path`, and install or update the module (`-i`/`-u <addon>`, or Apps → Update Apps List). To update, replace the directory with the new release's and run `-u <addon>`. A uv or pip project can take the wheel instead: `uv add "odoo-addon-web_theme_carbon @ https://github.com/Avunu/web-addons/releases/download/web_theme_carbon-18.0.1.0.2/odoo_addon_web_theme_carbon-18.0.1.0.2-py3-none-any.whl"`. Its OCA dependencies are separate packages either way: the zip carries this addon alone.

**Built front ends.** An addon whose front end is compiled, not tracked (`static/dist/`), names its source directory in `releases.build`, and the package step runs its frozen install and `build` script there before packing (pnpm for a `pnpm-lock.yaml`, npm otherwise); what the build writes under the addon goes into the zip and the wheel, `node_modules` and caches never do:

```toml
[tool.odoo-nix.releases]
build = { carbon_ui = "frontend" }
```

`odoo-nix release package <addon> [--out dist]` builds the same files locally; `odoo-nix release unreleased` lists the addons a release run would seed. The workflow's `workflow_dispatch` takes `repackage: <tag>` to build and upload one release's files again.

With `repo-policy` on, one ruleset guards every series branch (`refs/heads/*.0`: pull requests and the gates, no bypass; it excludes `refs/heads/release-please--*`, which `*.0` would otherwise match, so release-please can create its release PR branch) and another every tag (no deletion or move). release-please works with the CI App's token (`ci.github-app`), so its PR runs CI; `odoo-nix repo doctor` checks the App's variable and secret.

#### The release branch

A project that follows `18.0` gets every merge at once, before the release gives the addon its new version. Odoo runs a migration script only when that version rises, so the project would get the new code without its migration. With the release branch on, projects follow **`18.0-release`** instead. Only a release moves it, so the code, the version and the migration arrive together.

```toml
[tool.odoo-nix.releases]
branching = "series"
release-branch = true
```

It is off by default, because it adds a branch and a ruleset and makes pr-policy stricter: a repository that only updates odoo-nix keeps working as before. An organisation turns it on for all its addon repositories in its profile (projects ignore it).

```
 PR adds web_x/migrations/next/post-fix.py ─► 18.0 ─► release PR
                                                       │ web_x → 18.0.1.4.0
                                                       │ next/ → 18.0.1.4.0/
                                                       ▼
                                merge → tag web_x-18.0.1.4.0 → 18.0-release moves
```

1. **Put migration scripts in `<addon>/migrations/next/`.** Odoo skips a folder whose name is not a version, so nothing there runs by accident.
2. **The release PR names them.** With each released addon's version, `odoo-nix release sync` renames that addon's `next/` to it. Each addon has its own version, so two addons in one release get two different folder names. An addon that is not in the release keeps its `next/`. A release below one of the addon's migration folders is refused, since a database would skip those scripts (a `Release-As: x.y.z` footer sets a higher one).
3. **Merging it moves the branch.** After the tags, the `release-branch` job fast-forwards `18.0-release` to the release's commit, never by force.

An urgent fix reaches projects the same way: merge it, then merge the release PR. A new addon gets its first tag as soon as it is merged, but that does not move the branch: projects get the addon with the repository's next release.

pr-policy refuses, in a pull request to the series branch:

- a new script in a folder named for a version (`migrations/18.0.1.4.0/`). Folders that are there already stay valid, and a new addon may bring its own;
- a new script in `next/` when the title makes no release (`refactor:`, `chore:`, `docs:` and the like), since the script would never get a version. Use `fix`, `feat` or `perf`; a `BREAKING CHANGE` or `Release-As` footer in a commit also makes a release;
- a script in a new addon's `next/`: its first release is the version its manifest already has.

**Try a script before it ships** with `odoo-nix release rehearse`, as in a project ([Production releases](production-releases.md#addon-versions-and-migrations)).

**When the branch does not move.** If a pull request is merged just before the release PR, its code is in the release but its script is still in `next/`. The `release-branch` job then fails and leaves the branch where it was. The tags and packages of that release stay. To recover:

1. For each addon the job names that the open release PR does not list, merge a pull request titled `fix(<addon>): ...` that changes a file of the addon. A comment in the waiting script is enough. release-please counts the earlier pull request as released, so it needs a new one.
2. Merge the release PR. It names the script, and the branch moves past the failed release.

**How the branch is created.** Nobody creates it by hand. The first run of `release.yml` after you turn the setting on finds no `18.0-release` and creates it at the current tip of `18.0`. It does not start at the last tag: projects that follow `18.0` already have newer commits, and would go backwards. To adopt it:

1. Set `repo-policy.release-bypass` to the CI App (`"integration:<the App's numeric id>"`). `odoo-nix repo doctor` checks it.
2. Turn `release-branch` on, run `odoo-init --sync` and merge. Do this on each series branch.
3. Run `odoo-nix repo apply`. It adds the ruleset "*.0-release (release automation only)": only the CI App may create or move such a branch, and nobody may delete it or force-push to it.
4. In each project, set `branch = 18.0-release` for the repository's submodule in `.gitmodules`, then run `odoo project update`. Do it soon: a project that pins a commit of `18.0` newer than the release branch is left where it is until the next release. OCA submodules stay on `18.0`, as OCA has no such branch.

### `develop+series`: one integration branch, post-merge bumps

`releases.branching = "develop+series"` (the default) is a post-merge-bump flow; it makes no tags, and a `Release-As` footer is refused:

1. Pull requests target **`develop`**. pr-policy refuses a pull request that moves a manifest's version by hand.
2. After each merge, `release.yml` runs `odoo-release.yml`: `odoo-nix ci bump --base origin/<series> --push` writes the new versions into the manifests and pushes one `chore(release): bump <addons>` commit to `develop` with the CI App's token (the integration ruleset lets the App past its pull-request rule).
3. `odoo-nix ci fast-forward --release-branch <series> --wait-checks 900` moves the **series branch** (`18.0`, the one `.odoo-series` names) to that commit once its required checks are green. Still pending, the next run (the `workflow_run` of ci) retries; a bump push that loses a race to a newer merge is not a failure, because the run for the new head bumps.

Nothing but the release automation moves the series branch: with `repo-policy` on, its ruleset is the series alone (`refs/heads/18.0`), so a maintenance branch of another series, such as Dependabot's second target `17.0`, still merges pull requests. The `trunk` branching has no release branch and no flow: pull requests target `main` and versions are yours.

A project has no series branch: under `series` or `develop+series` its release branch is `""`, so neither `release.yml` nor a release ruleset is rendered, and its integration ruleset lets no actor bypass it. A project releases with `branching = "production"` instead: [Production releases](production-releases.md).
