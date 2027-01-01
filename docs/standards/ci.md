---
title: CI
description: The gates odoo-nix's standards run, the caller workflows sync writes, the reusable odoo-*.yml workflows they call, the CI App, and the Dependabot decision table.
order: 4
tags: [standards, ci, github-actions, gates, dependabot]
updated: 2026-12-24
---

With `ci` on, sync writes small **caller** workflows into `.github/workflows/`. Each calls a **reusable** workflow of odoo-nix (`Avunu/odoo-nix/.github/workflows/odoo-*.yml`) at the revision your `flake.lock` pins, so CI moves only when odoo-nix does (`odoo-init --sync` rewrites the `uses:` SHAs). Every job is named `ci`, so a gate's check reads `ci / lint`, `ci / test`, `ci / e2e` or `ci / pr-policy`. The required checks are the gates that are on: `lint` with any lint module, `test` with `tests` and an installable addon that is not `untested`, `e2e` with `tests` and `tests.e2e-suite`, `pr-policy` with `commits` or `releases`. A gate that is off has no caller, so its check never reports; do not require it.

## The gates

A gate is one command that a developer runs the same way CI does.

### `lint`

```bash
nix develop --no-pure-eval .#odoo-nix-lint -c odoo-nix gate lint
```

| Step | What | Module |
| --- | --- | --- |
| `sync-check` | `odoo-nix sync --check` (with `--expect-rev $ODOO_NIX_EXPECT_REV`) | always |
| `prek` | every hook of `.pre-commit-config.yaml`, with `-c` | any hook module |
| `manifests` | `odoo-nix check manifests`: the website template, `<series>.x.y.z` versions, the series branch and `.odoo-series` | `addon-manifest` |
| `icons` | `odoo-nix check icons`: a square `static/description/icon.png` of at least `icons.min-size` pixels and at most `icons.max-bytes` bytes (`--fix` adds a missing one from the org profile's `icons.src-icon`) | `icons` |
| `submodules` | `odoo-nix check submodules`: every `.gitmodules` entry on `branch = <series>`, or `<series>-release` outside OCA (projects) | `ci` |
| `ratchet` | `odoo-nix ratchet coverage --base <merge-base>`: `fail_under` does not fall, `untested` does not grow | `tests` |

The lint shell is the one the odoo-nix your `flake.lock` pins builds over the checkout's path: it links `tools/.venv`, `tools/.bin` and `node_modules` from the checkout's locks, and never evaluates the checkout's own flake, so a project's submodules are not fetched.

### `test`

```bash
ODOO_NIX_CI=1 nix develop --no-pure-eval -c odoo-nix gate test
```

| Step | What | Module |
| --- | --- | --- |
| `modules` | the installable addons, less `[[tool.odoo-nix.untested]]`, and with `tests.changed-only` the tests a pull request reaches ([below](#a-suite-that-takes-long)) | `tests` |
| `postgres` | under `ODOO_NIX_CI`, a throwaway cluster: its data directory is `.odoo-nix/test/pg`, marked copy-on-write off on btrfs by `odoo-nix-db-nocow`, started with `fsync`, `full_page_writes` and `synchronous_commit` off (the cluster is thrown away after the run), its socket in a temporary directory | `tests` |
| `odoo-test` | `odoo test <modules> --fresh-db --coverage tools/pyproject.toml --log .odoo-nix/test/odoo.log`, with `--parallel` and `--only` as [below](#a-suite-that-takes-long) | `tests` |
| `checklog` | checklog-odoo over that log with `checklog-odoo.cfg` | `tests.checklog` |
| `coverage` | combine, report against `fail_under`, write `coverage.xml` | `tests` |
| `manifestoo` | `check-licenses` and `check-dev-status` (an addon with no `development_status` counts as Beta, as in OCA) | `addon-manifest` |
| `odoo-ls` | `odoo_ls_server --parse` with the dev shell's `odools.toml`: any error or warning in the addons fails, each printed as `path:line:col: code message`. It runs with no tested addon too ([Editors](../development/editors.md#odoo-ls-as-a-gate)) | `ide.odoo-ls` |

Outside CI the test gate uses the dev shell's PostgreSQL. `COVERAGE_FILE` is `.odoo-nix/coverage/.coverage` unless you export one.

#### A suite that takes long

Odoo runs its tests one after another on one CPU core. Two settings shorten a long suite, both off by default:

```toml
[tool.odoo-nix]
tests.parallel = 4
tests.changed-only = true
```

- **`tests.parallel`** shares the test classes among that many runs of Odoo, side by side in the one job. Each run installs the addons into a database of its own and has its own ports, and their logs and coverage are put together for the steps after. Each takes a CPU core and about 1 GB of memory, so count the jobs the runner takes at once. The check is still `ci / test`, and each test still runs once. The tests of one class stay together; a class that passes only after another one left something behind may now fail.
- **`tests.changed-only`** runs on a pull request only the tests its changes can reach. All the addons are still installed.

| The pull request changes | Tests that run |
| --- | --- |
| what Odoo loads from an addon: its Python, XML, CSV and SQL files, and `static/` | all: the addons share one database and one web client, so it may change what any test sees |
| another file of an addon, such as the sources of a frontend, or a helper in its `tests/` | the addon's own, and those of every addon that depends on it or whose code names it (an import, or a string such as a file's path). A test file that names one of these runs too, without the rest of its addon |
| a `tests/test_*.py` | its own, and those of the test files that import from it |
| `docs/` or Markdown in the root | none |
| anything else outside the addons: a lock file, a submodule, a workflow, `pyproject.toml` | all |

A push to the integration branch, a scheduled run and a run by hand test everything, so what two pull requests break together shows there, after the merge. The `modules` step says what it chose and why. A link no Python code names (a name put together from parts, say) is not seen before the merge either. A run of some of the tests is not held to `fail_under`. To see locally what a branch would run: `odoo-nix gate test --base "$(git merge-base main HEAD)"`, with your changes committed.

### `e2e`

```
ODOO_NIX_CI=1 nix develop --no-pure-eval -c odoo-nix gate e2e
```

The project's browser tests (`tests.e2e-suite`) against the deployable build: `modules`, `postgres` (always a throwaway cluster), `build` (`.#e2eServer` and `.#e2e`), `install`, `serve` and `browser`. A step after one that failed is skipped. See [Browser tests](../development/browser-tests.md).

### What a gate reports

Every step runs, and a step whose module is off is skipped with the reason. `--report` (default `.odoo-nix/gate/<gate>.json`, schema `odoo-nix data-path schema/gate-report.schema.json`) lists each step's status, command, exit code and time; under GitHub Actions a table goes to the job summary and problems become `::error` annotations (`--format github`). The gate exits `1` when a step failed; `2` and `3` only for its own configuration and environment errors and those of the `odoo-nix …` sub-steps. A tool that exits non-zero, coverage under `fail_under` included, is a failed step, exit 1.

### `pr-policy`

`odoo-nix policy --pr` checks a pull request: its base is the integration branch, a `commits.pr-allowed-bases` glob or (with `commits.allow-stacked`) another open PR's head; its title and every commit pass `committed` with the rendered `committed.toml`; under `develop+series` no addon's manifest version was moved by hand (the bump owns it); with a [release branch](versioning.md#the-release-branch), new migration scripts are in `migrations/next/` and the title makes a release. A Dependabot PR is exempt from the subject length alone. `odoo-nix policy --commit-msg-file F` is the same per-commit check as a commit-msg hook.

## The callers

| Caller | Triggers | Calls |
| --- | --- | --- |
| `ci.yml` (`name: ci`), when the `lint` or the `test` gate is on | push to the integration branch, `pull_request`, `workflow_dispatch`, and `ci.schedules.ci` when set | `odoo-lint.yml`, `odoo-test.yml`, `odoo-e2e.yml` (each gate that is on); with `ci.nix-cache`, `odoo-cache.yml` after them, on a push or schedule ([The binary cache](#the-binary-cache)) |
| `pr-policy.yml` (`name: pr-policy`), only with `commits` or `releases` on | `pull_request` (opened, edited, synchronize, reopened), push to the integration branch, `workflow_dispatch` | `odoo-pr-policy.yml` (skipped on the push, which a required check counts as passed) |
| `release.yml` | push to the integration branch, `workflow_run` of `ci` on it, `workflow_dispatch`; concurrency `release`, never cancelled | `odoo-release.yml` ([Versioning](versioning.md#the-addons-release-flow)); with `branching = "series"`, `odoo-release-please.yml`; in a project with `branching = "production"`, `odoo-release-production.yml` ([Production releases](production-releases.md)), whose `workflow_dispatch` takes a `tag` |
| `deps.yml` | `pull_request`, push to the integration branch (with `dependabot.update-branches`), the `ci.project-update` schedule (projects), `workflow_dispatch` | `odoo-deps.yml` |
| `port.yml`, with `ports` on | `pull_request` (closed, labeled) on the integration branch, `workflow_run` of `ci` and `pr-policy` on `port/**` branches (read from the default branch only), `workflow_dispatch` | `odoo-port.yml` ([Ports](ports.md)) |

`release.yml` is written only where the checkout has a release branch or a release flow: an addon repository with `releases` on, or a project with `releases.branching = "production"`.

## Autofix

Off by default; `ci.autofix = true` turns it on, in an org profile or the repository's table. `autofix.yml` calls `odoo-autofix.yml` on each pull request from a branch of the repository: the prek hooks run in the lint gate's shell, and what they rewrite is pushed as a `style:` commit. `ci / lint` stays the gate.

It is two jobs. `fix` runs the hooks on `ci.runs-on` with `contents: read` and uploads their fixes as a patch. `push` runs none of the pull request's code, on `ubuntu-latest`: it checks the patch (changes to file contents only, nothing under `.github/`) and pushes it. With `ci.github-app` it pushes with the App's token, so the checks start by themselves; without, it pushes with `GITHUB_TOKEN` and dispatches `ci.yml` and `pr-policy.yml`. It never pushes a fix on top of its own.

Forks, Dependabot's and release-please's branches are left alone. Pull before you push again.

## The reusable workflows

All of them pin every action by SHA, pass inputs through `env:`, clear `$RUNNER_TEMP` on self-hosted runners, and run a fork's pull request on `ubuntu-latest` whatever `ci.runs-on` says. A job that can hold the CI App's private key runs on GitHub-hosted `ubuntu-latest` whatever `ci.runs-on` says, and runs none of the repository's code or its dependencies: `odoo-release.yml`'s `release`; `odoo-release-please.yml`'s `release-please`, `sync`, `upload`, `release-branch` and `readme`; `odoo-release-production.yml`'s `release-please`, `versions` and `production`; and `odoo-deps.yml`'s `relock-push`, `automerge`, `update-branches` and `project-update`. Each installs odoo-nix-tools hash-locked before it mints the token (`standards-install` with `hardened: "true"`: from `Avunu/odoo-nix` only, at the full revision `flake.lock` pins, every dependency from that revision's `py/odoo_nix_tools/uv.lock` by hash, with a pinned uv and no uv cache), and none restores a cache a job that ran the repository's code could have saved.

The code runs in jobs without the key, which hand over what the key job publishes: `package` builds the zip and the wheel and `upload` attaches them; `overlay` builds a project's front ends and `production` adds the files to the release's commit; `relock-plan` relocks a Dependabot nix PR and `relock-push` pushes the patch; `project-update-plan` runs `odoo project update --no-sync` and `project-update` pushes the patch to a branch of its own (`standards/project-update-<run>`) and opens its PR, closing the one it replaces. `package`, `overlay`, `relock-plan`, `project-update-plan` and `repackage` run on `ubuntu-latest` too, whatever `ci.runs-on` says, so no shared self-hosted runner makes what a key job pushes: `odoo-deps.yml` ignores `runs-on`. A key job never trusts the patch: it checks out the base itself, refuses a rename, copy, deletion, mode change, symlink, `..`, `.gitmodules`, `flake.lock` or `.github/` change, and runs `odoo-nix verify-patch` before it mints the token. That allows only the lock directory's `pyproject.toml` and `uv.lock`, and for `project-update` a submodule's gitlink moved to another commit:

- `pyproject.toml` changes only inside odoo-nix's managed blocks, and each line there is one their writers write: the install set one quoted requirement per line, with no direct URL, `@`, backslash or quote of its own, so no line closes the array or opens a table; module sources relative path sources in the repository; build dependencies setuptools or what the base's block grants. Parsed, it equals the base outside `project.dependencies`, `tool.uv.sources` and `tool.uv.extra-build-dependencies`, which hold only requirements without a URL, path sources in the repository and build-dependency lists.
- `uv.lock`: every source PyPI, a relative path in the repository or one the base's lock has; every new sdist and wheel on `files.pythonhosted.org` and named for its package and version.
- A moved gitlink must be the tip of the branch the base's `.gitmodules` pairs it with, at the URL it names (`odoo-nix verify-patch project-update --tips`, `git ls-remote`), which is all `odoo project update` moves it to: not a fork's pull-request commit or an older one. A private submodule's tip is read with `ci.submodule-app`'s token, else `GITHUB_TOKEN`.
 Each pushes without force. `relock-push` and `automerge` compute whether the PR moves a rollout input from the `flake.lock`s through the API, not from `relock-plan`; `automerge` reads whether `relock-plan` ran from its result, and takes its "nothing to relock" only for a PR whose files are `flake.lock` and the relock's. `upload` refuses any tag but the dispatch's `repackage` one.

The jobs that run the repository's code never get the CI App's key. `odoo-test.yml` takes no `APP_PRIVATE_KEY`: it fetches private submodules with `ci.submodule-app`, an App with Contents read and no other permission, else with `GITHUB_TOKEN`, which reads public submodules only (a private one then fails, naming `ci.submodule-app`). So does `project-update-plan`. The token they fetch with is asked for only for the owner's submodule repositories `GITHUB_TOKEN` cannot read (private or internal); with none, the submodules are fetched with `GITHUB_TOKEN`. Whenever `SUBMODULE_PRIVATE_KEY` is passed, whether or not a submodule needs it, each first mints a Metadata-read token of that key's installation on the owner, which names the App the key signs for, and refuses an App whose permissions go beyond Contents and Metadata read (the CI App's key under other names included), and a key passed with no client ID, before any of the repository's code runs. On a GitHub-hosted runner, `odoo-test.yml` also deletes the preinstalled toolchains it doesn't use and clones submodules at depth 1, because Nix clones each submodule's full history itself.

| Workflow | Inputs | What it runs |
| --- | --- | --- |
| `odoo-lint.yml` | `integration-branch`, `runs-on` | the lint shell of the locked odoo-nix, then `odoo-nix gate lint --format github` |
| `odoo-test.yml` | `integration-branch`, `runs-on`, `test-timeout-minutes`, `submodule-client-id`, `nix-cache`, `nix-cache-key`; secrets `SUBMODULE_PRIVATE_KEY`, `NIX_CACHE_URL` | the checkout with its submodules (the submodule App's token for private ones), the niks3 cache read when `nix-cache` is set, a port offset of its own (`ODOO_NIX_PORT_OFFSET`, the first free from a hash of the run, attempt and runner, so jobs sharing a self-hosted host don't meet on the project's hashed ports), `ODOO_NIX_CI=1 nix develop --no-pure-eval -c odoo-nix gate test`, the log and `coverage.xml` as an artifact |
| `odoo-e2e.yml` | as `odoo-test.yml` | `odoo-test.yml`'s checkout, submodules, cache read and port offset, then `ODOO_NIX_CI=1 nix develop --no-pure-eval -c odoo-nix gate e2e --format github`. Next, nix-devops's `playwright-report`, which uploads the report, the traces and the summary (`e2e`) and, on a failure, `failures-e2e`. Then the gate's report and Odoo's logs (`gate-e2e`) |
| `odoo-cache.yml` | `integration-branch`, `runs-on`, `submodule-client-id`, `nix-cache`, `nix-cache-key`; secrets `SUBMODULE_PRIVATE_KEY`, `NIX_CACHE_URL` (required) | on a push or schedule of the integration branch only: the checkout with its submodules as `odoo-test.yml`'s, the test gate's shell built (`nix print-dev-env --profile`), and its closure pushed to the niks3 cache with the job's OIDC token; the caller grants `id-token: write` |
| `odoo-pr-policy.yml` | `integration-branch`, `runs-on` | odoo-nix-tools installed at the locked revision, `committed` from the locked odoo-nix, then the policy |
| `odoo-release.yml` | `integration-branch`, `release-branch` (required), `runs-on`, `client-id`; secret `APP_PRIVATE_KEY` | the bump and the fast-forward, with the App's token |
| `odoo-release-please.yml` | `series-branch` (required), `release-branch`, `repackage`, `runs-on` (ignored), `client-id`; secret `APP_PRIVATE_KEY` | release-please on a series branch, the manifest versions written into its release PR, each release's zip and wheel attached and, with `release-branch`, that branch moved to the release, and a pull request that refreshes the root README ([READMEs](addon-readmes.md)), all with the App's token ([Versioning](versioning.md)) |
| `odoo-release-production.yml` | `integration-branch` (required), `tag`, `node-version` (24), `runs-on` (ignored), `client-id`; secret `APP_PRIVATE_KEY` | release-please on the integration branch, the addon versions and migration folders set on its release PR, the front ends built with no secret, and one commit per release pushed to `production`, only from a tag that is on the integration branch ([Production releases](production-releases.md)) |
| `odoo-deps.yml` | `shape` (required), `integration-branch`, `runs-on`, `auto-merge`, `auto-merge-policy`, `update-branches`, `merge-method`, `client-id`, `submodule-client-id`; secrets `APP_PRIVATE_KEY`, `SUBMODULE_PRIVATE_KEY` | `relock-plan`/`relock-push` (addons), `automerge`, `update-branches`, `project-update-plan`/`project-update` (projects) |
| `odoo-port.yml` | `pull-request`, `again`, `merge-method`, `client-id`; secret `APP_PRIVATE_KEY` | `port`: the pull request cherry-picked onto the next series; `status`: a port labelled when its checks failed, or merged when they are green ([Ports](ports.md)) |

Where a job needs `odoo-nix` itself, it installs odoo-nix-tools at the odoo-nix revision the checkout's `flake.lock` pins (with `uv tool install`, or, in a job that can hold the CI App's key, hash-locked from that revision's `uv.lock`), through nix-devops's composite actions (`standards-install`, then `standards-pr-policy`, `standards-release-ff`, `standards-deps-automerge` or `standards-update-branches`); `standards-install` exports `ODOO_NIX_EXPECT_REV` for the skew check. It reads the revision from `flake.lock`'s `odoo-nix` node, which must be locked from a `github:` URL: with `dev-shell.odoo-nix-url` set to a `git+…` URL, `odoo-pr-policy.yml`, `odoo-release.yml`, `odoo-deps.yml` and `fleet-audit.yml` fail (`odoo-lint.yml` and `odoo-test.yml` still run). Nix runs what needs it: the lint shell, the test gate, `committed`, the relock and `odoo project update`.

### The CI App

`ci.github-app` names the Actions variable that holds a GitHub App's client ID and the secret that holds its private key:

```toml
[tool.odoo-nix.ci]
github-app = { app-id = "AVUNU_CI_APP_ID", private-key = "AVUNU_CI_PRIVATE_KEY" }
```

The release flow needs it: the bump commit and the series branch's move are pushed with its token, which the integration ruleset lets past its pull-request rule. `odoo-deps.yml` uses it when it is there, so its pushes, PRs and merges start CI by themselves. Without one (`""`, the default), `GITHUB_TOKEN` pushes raise no event, so the jobs dispatch `ci.yml` and `pr-policy.yml` on the new head instead. A Dependabot run sees only Dependabot secrets: store the private key there too. `odoo-nix repo doctor` lists what is missing ([Fleet](fleet.md#repo-doctor)).

The CI App can write contents, pull requests and workflows across the organisation, so it never goes to a job that runs the repository's code. Private submodules are fetched with a second App instead, `ci.submodule-app`, with **Contents: read** and no other permission, installed on every private (or internal) repository of the owner that a project's `.gitmodules` names, or on all the organisation's repositories, since it can only read. The projects themselves don't need it, and nor do public submodules: the workflows ask its token only for the private ones, and a token asked for a repository the App is not installed on is refused (HTTP 422):

```toml
[tool.odoo-nix.ci]
submodule-app = { app-id = "SUBMODULE_APP_ID", private-key = "SUBMODULE_PRIVATE_KEY" }
```

The test gate and `project-update-plan` fail before any of the repository's code runs when the App that key belongs to can do more than read contents, whatever names hold it, and whether or not any submodule is private. `odoo-nix sync` and `--check` refuse a `ci.submodule-app` that names `ci.github-app`'s variable or secret, and render nothing; `odoo-nix repo doctor` flags it, and flags a project whose `.gitmodules` names a private repository of its owner while `ci.submodule-app` is unset or its variable or secret is missing. Without one (`""`, the default), the workflows fetch with `GITHUB_TOKEN`, which reads public submodules only. Store its key as a Dependabot secret too, for Dependabot's test runs.

**Upgrading a project with private submodules.** Since odoo-nix#184, `odoo-test.yml` takes no `APP_PRIVATE_KEY` and `client-id`: a project whose `.gitmodules` names a private repository needs `ci.submodule-app` before the rollout to this version, or its `ci / test` (the rollout PR's own included) fails to fetch that submodule. Create the App, store its variable and secret, set `ci.submodule-app` (in the org profile, or the project's `[tool.odoo-nix.ci]`), then roll out.

## The binary cache

A project can have a [niks3](https://github.com/Mic92/niks3) binary cache of its own, served at `https://cache.<domain>/<path>`, where the random path is the read credential. CI reads it and, on the integration branch, pushes to it, and developers' machines read it through the flake.

```toml
[tool.odoo-nix.ci.nix-cache]   # or the org profile's [ci.nix-cache]
audience = "NIX_CACHE_AUDIENCE" # an Actions variable: the cache's OIDC audience
key = "NIX_CACHE_KEY"           # an Actions variable: its public key ("" if the flake lists it)
url = "NIX_CACHE_URL"           # a secret: the cache's URL, its read credential
```

These are names, never values, as for the Apps. With `audience` and `url` named, sync writes into `ci.yml`:

- on the `test` job, `nix-cache: niks3:<audience>` (empty while the variable is unset, which turns the cache off), `nix-cache-key` and the secret `NIX_CACHE_URL`. `odoo-test.yml` then runs nix-devops's `nix-cache` action after the Nix installer: it sets `accept-flake-config = true`, so Nix honours the flake's `nixConfig`, and adds the URL and key as substituters. The test job only reads, so it asks for no OIDC token.
- a `cache` job (`ci / cache`), which needs the gates and runs only on a push or schedule. It calls `odoo-cache.yml` with `permissions: contents: read, id-token: write`. That workflow builds the test gate's shell and pushes its whole closure with the job's GitHub OIDC token, so no secret can write to the cache. The cache's push rule binds the repository (or its owner), `refs/heads/<integration branch>` and the `push` or `schedule` event, so a pull request's token is refused even if a workflow asked for one.

GitHub checks the permissions every job of a called workflow asks for when the run starts, whatever its `if:` says. A job of `odoo-test.yml` that asked for `id-token: write` would therefore break every caller that does not grant it. That is why the push lives in `odoo-cache.yml`, which only a caller with a cache calls. A caller you write by hand passes the same inputs and secret, and grants `id-token: write` on the job that calls `odoo-cache.yml` and on no other.

The URL in the secret is enough for CI. For developers' machines, commit the project's cache and the two layers' in the flake's `nixConfig`: odoo-nix's, which holds what every project builds on (odoo-ls, the CLI and the Odoo Python builds), and nix-devops's. `avc cache show <client> --layers odoo-nix,nix-devops` prints the block:

```nix
nixConfig = {
  extra-substituters = [
    "https://devenv.cachix.org"
    "https://cache.<domain>/<the project's path>"
    "https://cache.avunu.io/odoo-nix"
    "https://cache.avunu.io/nix-devops"
  ];
  extra-trusted-public-keys = [
    "devenv.cachix.org-1:w1cLUi8dv3hnoSPGAuibQv+f9TZLr6cv/Hm9XgU50cw="
    "<client>-1:<key>"
    "odoo-nix-1:WTRUJiAGsQUDQiq7fO01e69NXowa6Wk2kdkUeTD1Zjw="
    "nix-devops-1:yB/UIHsKLQXLTkDUo+pIbsDj1R9gpKsjqVpR7ZHu1gE="
  ];
};
```

Nix asks each developer once whether to trust these settings. The project's URL is its read credential, so it is only as private as the least private repository that commits it, and a public repository never commits it. The two layers' caches are public.

A self-hosted runner's Nix uses a substituter that the flake or `NIX_CONFIG` names only for a trusted user, or when the daemon lists the cache in `trusted-substituters`. On NixOS, set `nix.settings.trusted-users` to include the runner's user, or put the cache's full URL (`https://cache.<domain>/<path>`) in `nix.settings.trusted-substituters` and its key in `trusted-public-keys`: Nix compares the whole URL, so the hostname alone trusts nothing. A GitHub-hosted runner's Nix already trusts its user.

## Dependabot

`.github/dependabot.yml` updates GitHub Actions and the Nix inputs, one entry per `dependabot.target-branches` branch (default: the integration branch), on `dependabot.schedule` with a `cooldown-days` cooldown, except for an addon repository's `ocb` input, which follows the branch tip (a cooldown would lock an odoo/odoo commit that OCB merged, which has no OCB `pyproject.toml`); its `updates` local region takes your own entries (an addon's own `package.json`, say). The locked tools (`tools/uv.lock`, `pnpm-lock.yaml`) are not configured: they follow the series data.

With `dependabot.auto-merge`, `odoo-deps.yml` gives every Dependabot PR a verdict, `auto` (auto-merge, where every enabled gate is a required check of the integration branch), `review` (labelled `needs-review`), `relock` or `close`. The first rule of the PR's ecosystem that matches decides:

| # | Ecosystem | Matches | Verdict |
| --- | --- | --- | --- |
| 1 | github-actions | odoo-nix's reusable workflows (`$engine`, `Avunu/odoo-nix/*`) | review, sticky: they move with the locked odoo-nix |
| 2 | github-actions | `Avunu/nix-devops`, `Avunu/nix-devops/*` | review, sticky |
| 3, 4 | github-actions | grouped, or a single named action | auto |
| 5 | nix | `odoo-nix`, `standards-profile` | close: they move with `odoo-nix repo rollout` |
| 6 | nix | any other input (nixpkgs, `ocb`, an `oca-*` source) | relock: `nix run .#relock` on the PR first (addons mode) |
| 7, 8 | npm, uv | the locked tools at `/` and `/tools` | close, sticky |
| 9 | npm | an addon's own `package.json`, minor or patch | auto |
| 10 | submodules | a project's submodule | relock |

No match is `review`. `dependabot.auto-merge-policy = "all"` auto-merges everything a sticky rule does not hold. A nix PR in an addon repository is relocked by `relock-plan` (which runs the PR's code with no write token) and `relock-push` (which applies the patch with the App's token); in a project nothing relocks it here, so its verdict leaves it to a person. When no job that holds the key decides a Dependabot head (`relock-plan` failed, `relock-push` refused its patch, or `automerge` refused the plan's claim or did not finish), `hold` turns off the auto-merge an earlier head's run enabled and labels the PR `needs-review`, with `GITHUB_TOKEN`: GitHub keeps auto-merge on when Dependabot refreshes a PR in place, so the plan, which runs the PR's code, cannot leave it armed by failing. In a project, `project-update` (on `ci.project-update`'s schedule) moves every submodule to its branch's tip with `odoo project update --no-sync`, relocks, and opens `standards/project-update-<run>`, closing the PR it replaces. With `dependabot.update-branches`, bot PRs that fall behind the integration branch are brought up to date on every push.
