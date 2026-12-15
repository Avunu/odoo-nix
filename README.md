# odoo-nix

Reproducible Nix infrastructure for [Odoo](https://www.odoo.com/) projects built on [Odoo Community Backports (OCB)](https://github.com/OCA/OCB) and [OCA](https://odoo-community.org/) modules, from scaffolding to a container image and a NixOS module. A project that uses it stays a thin `flake.nix` around its lock files.

**Documentation:** [docs.avunu.net/odoo-nix/](https://docs.avunu.net/odoo-nix/). The same pages are in [`docs/`](docs/README.md), so they also read on GitHub.

## What it provides

-   **A scaffolder**, `nix run github:Avunu/odoo-nix`, that creates a project with optional OCA bundles and modules, or brings an existing Odoo tree into odoo-nix in place.
-   **A devenv development shell** with PostgreSQL, Odoo and Mailpit, live reload, odoo-ls integration, and [guard rails](docs/development/guard-rails.md) that stop a restored production database from mailing customers or reaching production storage.
-   **One `odoo` command** for the database lifecycle, module management and workspace updates, the same in the dev shell, on a server and in a container.
-   **Reproducible builds** from your committed `uv.lock`, with `addons_path` and `odoo.conf` derived by Nix.
-   **An OCI container image** and a **NixOS module**, `services.odoo-nix`, with snapshot-protected migrations before every start and secrets kept out of the store.
-   **Addons mode**, for a repository of addons published the OCA way, and **repository standards**: lint, test, Dependabot and CI files kept to one profile, with reusable workflows.

It is consumed as a [flake-parts](https://flake.parts/) module.

## Quick start

```sh
nix run github:Avunu/odoo-nix -- --version 18.0 --name acme --db acme acme
cd acme && direnv allow
devenv up               # PostgreSQL, Odoo, Mailpit
odoo db provision       # (another shell) create the database and install modules.txt
```

The shell's banner prints the server's and Mailpit's addresses. See [Getting started](docs/getting-started.md).

## Where to read more

| I want to… | Read |
| --- | --- |
| try it | [Getting started](docs/getting-started.md) |
| scaffold a project or migrate an existing tree | [Choose a mode](docs/scaffolding/README.md) |
| develop a repository of addons on its own | [A repository of addons](docs/scaffolding/addons-repository.md) |
| write or understand the flake | [Write the flake by hand](docs/scaffolding/write-the-flake.md) |
| work in the dev shell | [The development shell](docs/development/README.md), [The odoo command](docs/development/commands.md), [Manage modules](docs/development/modules.md) |
| restore production data | [Secrets](docs/development/secrets.md), [Restore a production backup](docs/development/restore-from-production.md) |
| deploy | [From development to production](docs/production/README.md), [Run Odoo as a NixOS service](docs/production/nixos-service.md), [The container image](docs/production/container.md) |
| keep repositories to one standard, with CI | [Repository standards](docs/standards/README.md), [CI](docs/standards/ci.md) |
| upgrade odoo-nix | [Upgrading odoo-nix](docs/development/upgrading.md) |
| look up an option | [Reference](docs/reference/README.md) |
| fix an error | [FAQ and troubleshooting](docs/reference/troubleshooting.md) |

## Development

```sh
direnv allow              # or: nix develop
nix fmt                   # format the Nix files
nix flake check           # the flake checks CI runs
prek run --all-files      # the hooks CI's lint job runs
```

Commits follow [Conventional Commits](https://www.conventionalcommits.org/), as `committed.toml` defines them. See [Repository layout](docs/reference/layout.md) for where things live and what CI runs.

## License

MIT, Copyright (c) 2026 Avunu LLC. See [LICENSE](LICENSE). The test fixture addons in `tests/fixtures/` declare `LGPL-3` in their own manifests.
