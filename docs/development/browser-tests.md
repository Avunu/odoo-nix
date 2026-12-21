---
title: Browser tests
description: A project's Playwright suite, run against the deployable build as the e2e gate (ci / e2e), and on a timer inside the production host with services.odoo-nix.e2e, through a loopback listener under the public name.
order: 9
tags: [testing, playwright, e2e, ci, monitoring]
updated: 2026-12-21
---

# Browser tests

A project keeps its browser tests in its own repository, as a [Playwright](https://playwright.dev) suite in one of its JavaScript targets (an addon with a `package.json`, such as a frontend app). The same suite runs in three places, from one package that nix-devops's `lib.playwright.mkSuite` builds. The browsers are always nixpkgs' Playwright and Chromium, never a download.

| Where | What runs | How it shows |
| --- | --- | --- |
| a laptop | `npx playwright test` in the suite's directory, against `devenv up` | Playwright's own reporters |
| CI: the `e2e` gate, `ci / e2e` | every test, against the deployable build with the modules the tests need | `::error` annotations on the failing lines, a table in the job summary, the report and traces as the `e2e` artifact, the check report's comment |
| production: `services.odoo-nix.e2e` | the tests tagged `@prod`, on a timer, inside the host | node_exporter metrics (`e2e_*`), the journal, the failed run's report on disk |

The suite's config stays a plain Playwright config. The runner lays its settings over it from `E2E_*` variables: the address, the reporters, the output directory and the tag filter (nix-devops docs/library.md, Browser tests).

## Setting it up

In `pyproject.toml`'s `[tool.odoo-nix]`:

```toml
tests.e2e-suite = "custom/acme_app"          # the directory with playwright.config.ts
tests.e2e-modules = ["acme_demo"]            # installed for the gate, beside modules.txt
tests.e2e-include = ["custom/acme_demo/seed.py"]  # other files the suite reads
tests.e2e-dev-mode = "xml"                   # the gate's server runs with --dev=xml
```

Then `odoo-init --sync`: `ci.yml` gains the `e2e` job, which calls `odoo-e2e.yml`.

- The suite's `@playwright/test` must be the minor nixpkgs ships, or evaluation stops with the `npm install` command that fixes it.
- `tests.e2e-dev-mode` is for a project whose own code relaxes a sign-in step under `--dev`, as a `devenv up` server does. An emailed second-factor code is one such step.

The flake gains two packages:

- `packages.e2e`: the suite as a command, `<name>-e2e`.
- `packages.e2eServer`: the deployable Odoo (`packages.default`) with an `odoo.conf` of its own, which is `settings` with the package's addons and no database, port or data directory.

## The e2e gate

```
ODOO_NIX_CI=1 nix develop --no-pure-eval -c odoo-nix gate e2e
```

| Step | What it does |
| --- | --- |
| `modules` | `modules.txt`'s lines (what production installs), else the installable addons, then `tests.e2e-modules` |
| `postgres` | a throwaway cluster on a socket of its own, in CI or not |
| `build` | `nix build` of `.#e2eServer` and `.#e2e` into `.odoo-nix/e2e/` |
| `install` | the modules into a new database `e2e` (its log: `.odoo-nix/e2e/install.log`) |
| `serve` | Odoo on two free ports until `/web/health` answers (its log: `.odoo-nix/e2e/odoo.log`) |
| `browser` | the suite with `E2E_MODE=ci` against that server. Its report and the traces of what failed go to `.odoo-nix/e2e/report/` |

The gate tests the build that deploys: the app's front end is the one Nix built into the package, not a dev build. A trace replays with `npx playwright show-trace <trace.zip>`, or at [trace.playwright.dev](https://trace.playwright.dev), which opens it in the browser without uploading it.

## In production

```nix
services.odoo-nix = {
  nginx = { enable = true; domain = "erp.example.com"; };
  e2e = {
    enable = true;
    package = inputs.myproject.packages.x86_64-linux.e2e;
    # The @prod tests' sign-in: E2E_SYNTHETIC_LOGIN=… lines, from agenix.
    environmentFile = config.age.secrets.e2e.path;
    metricsDir = "/var/lib/prometheus-node-exporter-text";
  };
};
```

The suite opens `https://<hostname>`, so redirects, cookies and Odoo's idea of its own URL are production's. It never leaves the host:

- the vhost gets a second listener, on `127.0.0.1:443` only, with a self-signed certificate for that name that `odoo-e2e-tls.service` makes at boot;
- the browser and the test process both send the name there (nix-devops's `E2E_RESOLVE`).

The run uses the same locations, and nginx sends the same `X-Forwarded-Proto: https` as on the public side.

**Choosing the tests.** Only the tests whose title carries `@prod` run here, and setup projects run whole. A `@prod` test only reads. It signs in as a dedicated user with the least role that can see what it checks, with that user's own second factor. Its secret comes in `environmentFile`.

**Results.** A run that reports succeeds whatever the tests found. The metrics carry the result:

- `e2e_last_run_success{suite}`
- `e2e_last_run_timestamp_seconds{suite}`
- `e2e_tests{suite,project,result}`

A failed run's HTML report and traces are kept at `/var/lib/e2e/<name>/runs/latest-failure` for seven days (`retentionDays`).
