---
title: Production releases
description: The project release flow, `releases.branching = "production"`, where release-please releases `main` as one version and a robot writes each release to a `production` branch, with the addons' manifest versions and migration folders named by the release.
order: 5
tags: [standards, releases, production, release-please, migrations, projects]
updated: 2026-12-24
---

A project (an Odoo deployment: `custom/` addons, a `flake.nix`, a root `pyproject.toml`) has no addon repository's series branches. It has `main`, where work lands, and the servers that run it. With `releases.branching = "production"` a release is a tag on `main`, and **`production`** is a branch that holds one complete, ready-to-run commit per release. Nobody commits to `production`: the release workflow does.

```
 pull requests ──► main ──► release PR (release-please) ──merge──► tag vX.Y.Z
                                                                      │
                                      build the front ends  ◄─────────┤
                                                                      ▼
                          odoo-nix release production build: the tag's tree,
                          minus the leave-out addons, plus the built files
                                                                      │
                                                                      ▼
                                                      one new commit on `production`
```

Servers follow `production`. It carries the bumped `version.txt`, the new `CHANGELOG.md` and exactly the code that runs, and nothing else changes it.

## Words

- **release-please** is a GitHub Action. It reads the conventional commits on `main` since the last release and keeps one pull request open, the _release PR_, with the next version and its changelog.
- **Tag** is a name for one commit. `v0.3.1` is the commit that merged the release PR.
- **Manifest** is an addon's `__manifest__.py`. Its `version` is `<series>.X.Y.Z`: `18.0.0.3.0` is series `18.0`, release `0.3.0`.
- **Migration script** is a Python file in an addon's `migrations/<version>/` that fixes data or tables when a database upgrades past that version.
- **Leave-out addon** is an addon that stays on `main` and is not written to `production` (a demo-data addon, say).
- **Overlay** is the set of built files (the front end's `static/dist`, say) that `main` does not track. A job builds them from the tag, and the `production` commit adds them on top of the tag's tree.
- **Ruleset** is a GitHub setting that limits what can be done to a branch, for example who may push to it. `production`'s lets only the CI App push.
- **exclude-paths** is a release-please setting: a commit that touches only the folders listed there makes no release and no changelog line. odoo-nix fills it from `leave-out`.
- **CI App** is the GitHub App ([CI](ci.md)) whose token opens the release PR and pushes `production`, so what the robot does starts CI.

## Turn it on

In the project's root `pyproject.toml`:

```toml
[tool.odoo-nix.releases]
enable = true
branching = "production"
leave-out = ["ab_demo"]              # addons that stay on main
build = { ab_app = "." }             # the front end: addon = the directory under it with a package.json
```

| Key | Meaning |
| --- | --- |
| `branching` | `"production"`. A project only; an addon repository is refused. |
| `leave-out` | Addon names `production` omits. Each is also an `exclude-paths` entry in `release-please-config.json`, so a commit that touches only a leave-out addon makes no release and no changelog line. Its name is cut from `modules.txt` on `production`, and `check` fails when a kept addon depends on one that goes. Set it in the project's own `[tool.odoo-nix.releases]`, not in an org profile: `production build` reads it from the released tag's own `pyproject.toml`, so a profile's value would make `check` and `build` disagree. |
| `build` | The existing [`releases.build`](versioning.md#series-parallel-series-branches-tagged-releases): that directory's frozen install and `build` script, with pnpm for a `pnpm-lock.yaml` and npm otherwise. What the build writes under the addon and git does not track (`static/dist`) is added to `production`. |

`odoo-init --sync` then writes `release-please-config.json`, `.release-please-manifest.json` and `.github/workflows/release.yml`, and a `release-production` pre-commit hook that runs `odoo-nix release production check`. They are [managed files](managed-files.md): never edit them by hand, and never edit `version.txt`, `CHANGELOG.md` or an addon's manifest `version` either.

The CI App must be set up (`ci.github-app`, then `odoo-nix repo doctor`). The release PR is opened with the App's token so CI runs on it, and the `production` ruleset lets only the App push. A repository on GitHub Free cannot have rulesets while private; protect `production` by hand when it can.

## Version numbers

One version covers every custom addon together: `X.Y.Z` in `version.txt`, `.release-please-manifest.json` and the tag `vX.Y.Z`. The project's addons ship together, so a per-addon version would only be a table to keep in step.

| Commit type | Bump |
| --- | --- |
| `fix:` (Dependabot's `fix(deps):` too) | patch, `0.1.0` → `0.1.1` |
| `feat:` | minor, `0.1.0` → `0.2.0` |
| `feat!:` or a `BREAKING CHANGE:` footer | major (minor while below 1) |
| `perf:`, `refactor:`, `docs:`, `revert:` | in the changelog, no bump on their own |
| `build:`, `chore:`, `ci:`, `style:`, `test:` | not in the changelog |

A `Release-As: 1.0.0` footer in a commit body sets the next version by hand, for example to leave 0.x or to start at a version the migrations need (below).

## Addon versions and migrations

An addon repository can name its migrations the same way, with a version per addon: [The release branch](versioning.md#the-release-branch).

Odoo reads an addon's manifest `version` to decide which migration scripts a database runs: every folder `migrations/<version>/` above the installed version and up to the new one. Nobody writes those versions by hand. The release gives them out:

- A developer puts new scripts in **`migrations/next/`**. Odoo skips a folder whose name is not a version, so a script in `next` never runs by accident. (`migrations/0.0.0/` is not safe for this: Odoo runs it on every upgrade.)
- The release PR carries a commit, made by the `versions` job (`odoo-nix release versions`), that sets every addon's manifest version to `<series>.<release>` (release `0.4.0` on Odoo 18.0 is `18.0.0.4.0`) and renames `migrations/next/` to `migrations/18.0.0.4.0/`.
- Merging the release PR puts both on `main`, which keeps every release's folder; `next` is empty again.

```
 PR adds migrations/next/post-fix.py ─► main ─► release PR (0.4.0)
                                                   │ versions job commits:
                                                   │   manifests → 18.0.0.4.0
                                                   │   next/ → 18.0.0.4.0/
                                                   ▼
                                        merge → tag v0.4.0 → production
```

The rules (`odoo-nix release production check`, the `versions` job and the `production` job all apply them):

- Every manifest `version` has the form `<series>.X.Y.Z`.
- A release may not be below an addon's current version, or below one of its migration folders: a database would skip those scripts. A project that already has `migrations/18.0.0.3.0/` therefore needs its first release to be at least `0.3.0` (`Release-As: 0.3.0`).
- `next` and the folder it would become may not both exist.
- A folder that is neither `next`, `tests`, `0.0.0` nor a version is reported, since Odoo would skip it.
- **A release is not written to `production` unless it is complete.** The `production` job runs `odoo-nix release production check --release X.Y.Z` on the tag: every addon must be at `<series>.X.Y.Z` and `next` must be empty. If the `versions` commit was lost before the release PR merged, the job stops and `production` does not move.

pr-policy refuses what these rules assume nobody does: a pull request that moves a manifest `version`, `version.txt`, `CHANGELOG.md` or `.release-please-manifest.json` by hand, or adds a version-named `migrations/` folder, anywhere but release-please's release PR. The pull request that adopts `production` is the exception for release-please's files: while the base branch has neither `version.txt` nor `.release-please-manifest.json`, it may add them.

**Trying a script before it ships.** The manifest version does not change until the release PR, so `odoo db upgrade` on your branch would run nothing from `next`. To test:

```bash
odoo-nix release rehearse          # next/ → a version one patch up, in your working tree
odoo db upgrade <addon> <db>       # on a throwaway database
odoo-nix release rehearse --undo   # puts the tree back
```

The database keeps the raised version, so use one you can rebuild.

## What happens, step by step

`release.yml` calls `odoo-release-production.yml` on every push to `main`.

1. **A PR merges to `main`.** release-please opens or updates the release PR (`chore(release): release 0.2.0`). The `versions` job adds its commit to the PR's branch (it runs again whenever release-please rewrites the branch). CI runs on it, so it is reviewed like any PR.
2. **Merge the release PR when you want to ship.** release-please tags the merge `v0.2.0` and publishes the GitHub release with the changelog section.
3. **The `overlay` job builds the front ends** from the tag (`odoo-nix release overlay`). `main` does not track the built files. This job runs npm packages, so it holds no secret and no cache: the next job takes only its files.
4. **The `production` job writes the commit** (`odoo-nix release production build`). It first refuses a tag whose commit is not on `main` (a run started by hand with `tag` included), so a tag pushed on an unreviewed branch can never reach `production`. It takes the tag's tree, removes the leave-out addons, cuts them from `modules.txt`, adds the built files (only inside the addons `releases.build` names, and only plain files) and makes one commit whose parent is `production`'s last. It pushes it without force.

A release already on `production` pushes nothing, so re-running is safe: `build` returns the parent commit when its `version.txt` already holds the version. To write a new commit for the same version anyway (a repair), pass `--repair`. An addon whose manifest says `installable: False` is skipped by the version step and the checks, though `leave-out` can still name it. A release older than the one on `production` is refused, so running an old tag by hand cannot roll it back (`--allow-rollback` on `release production build` does it on purpose). If `overlay` or `production` fails, fix the cause and run the `release` workflow by hand (Actions → release → Run workflow) with `tag`, for example `v0.2.0`.

The key-holding jobs (`release-please`, `versions`, `production`) run on GitHub-hosted runners with odoo-nix-tools installed hash-locked before the App's token is minted, like [the other release workflows](ci.md#the-reusable-workflows).

## One-time setup (a repository admin)

- The CI App and its variable and secret (`ci.github-app`). `odoo-nix repo doctor` lists what is missing.
- Protect `production` with a ruleset: no deletion, no force push, no pushes except by the CI App. With `repo-policy` on, odoo-nix writes it ("production (release automation only)"; the bypass actor is `repo-policy.release-bypass`, `integration:<the App's numeric id>`). Pull requests never target it.
- The release PR is merged by a person; nothing merges it automatically.
- The first release PR collects every conventional commit on `main`. Put `Release-As: X.Y.Z` in a commit body to choose the first version.
- Point deployments at `production`.
