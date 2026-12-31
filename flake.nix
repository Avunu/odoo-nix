{
  description = "Reusable Nix infrastructure for Odoo (OCB) + OCA projects";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-parts.url = "github:hercules-ci/flake-parts";
    # Decrypts age secrets into a dev shell. Imported by
    # modules/flake-module.nix, so consumers do not declare it themselves.
    # The agenix *CLI* is deliberately not an input (ryantm/agenix drags
    # darwin + home-manager into every consumer's lock); `pkgs.ragenix` is a
    # drop-in with the same RULES / -e / -r interface.
    agenix-shell = {
      url = "github:aciceri/agenix-shell";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.flake-parts.follows = "flake-parts";
    };
    # Shared building blocks with frappe-nix: the secrets toolkit
    # (lib.secrets), the backup fetch layer (lib.backups) and the repository
    # checks (lib.checks). And devenv: nix-devops pins and tests it, so a new
    # one comes with a nix-devops release and is not an input here. nixpkgs and
    # flake-parts are followed.
    nix-devops = {
      url = "github:Avunu/nix-devops/release";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.flake-parts.follows = "flake-parts";
    };
    nix2container = {
      url = "github:nlewo/nix2container";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    pyproject-nix = {
      url = "github:pyproject-nix/pyproject.nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    uv2nix = {
      url = "github:pyproject-nix/uv2nix";
      inputs.pyproject-nix.follows = "pyproject-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    pyproject-build-systems = {
      url = "github:pyproject-nix/build-system-pkgs";
      inputs.pyproject-nix.follows = "pyproject-nix";
      inputs.uv2nix.follows = "uv2nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # An addon's pnpm-lock.yaml as one fetch per package, by the integrity
    # hashes the lock carries (nix-devops's lib.node passes it to
    # pnpm2nix's lockfile.nix). A source tree, not a flake: its own inputs
    # would only add nodes to a consumer's lock.
    pnpm2nix = {
      url = "github:FliegendeWurst/pnpm2nix-nzbr";
      flake = false;
    };

    # ---------------------------------------------------------------------- #
    # THE OCB TREES THE TEST SUITE BUILDS.                                     #
    #                                                                         #
    # odoo-nix is a library: consumers assemble the real Odoo. Its own        #
    # checks do the same, from these pins, with the same library code the     #
    # flake-parts module calls (tests/series.nix). `flake = false` -- a       #
    # source tree, in the shape docs/scaffolding/write-the-flake.md ("A       #
    # repository of modules") prescribes for consumers. flake.lock records    #
    # the revision; dependabot moves it weekly. tests/fixtures/<series>/     #
    # uv.lock was locked against a revision of this tree;                     #
    # checks.lock-fresh-<major> says when they drift.                         #
    # ---------------------------------------------------------------------- #
    ocb-18 = {
      url = "github:OCA/OCB/18.0";
      flake = false;
    };
    ocb-19 = {
      url = "github:OCA/OCB/19.0";
      flake = false;
    };
    ocb-20 = {
      url = "github:OCA/OCB/20.0";
      flake = false;
    };

    # odoo-ls (github.com/odoo/odoo-ls): the Odoo-aware Rust language server,
    # packaged in lib/odoo-ls.nix. Pinned to its stable 1.6.2 tag (even-minor
    # = stable per its own release convention). odoo-ls-typeshed is the exact
    # commit its own `server/typeshed` git submodule points at for that tag --
    # bump both together (`nix run .#relock-odoo-ls` also refreshes
    # lib/odoo-ls-Cargo.lock and lib/odoo-ls-git-hashes.nix, since odoo-ls
    # does not commit a lock upstream).
    odoo-ls-src = {
      url = "github:odoo/odoo-ls?ref=1.6.2";
      flake = false;
    };
    odoo-ls-typeshed = {
      url = "github:python/typeshed?rev=80fd73de22748b0fa97d9cc414c0ba854bd6901e";
      flake = false;
    };
  };

  # The second cache is odoo-nix's own, public, filled by
  # .github/workflows/cache-populate.yml. Nix takes a nixConfig only from the flake it is run
  # on, never from an input, so the third is nix-devops's, the layer below, and a project
  # that builds on odoo-nix names both beside its own.
  nixConfig = {
    extra-substituters = [
      "https://devenv.cachix.org"
      "https://cache.avunu.io/odoo-nix"
      "https://cache.avunu.io/nix-devops"
    ];
    extra-trusted-public-keys = [
      "devenv.cachix.org-1:w1cLUi8dv3hnoSPGAuibQv+f9TZLr6cv/Hm9XgU50cw="
      "odoo-nix-1:WTRUJiAGsQUDQiq7fO01e69NXowa6Wk2kdkUeTD1Zjw="
      "nix-devops-1:yB/UIHsKLQXLTkDUo+pIbsDj1R9gpKsjqVpR7ZHu1gE="
    ];
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-parts,
      ...
    }@inputs:
    let
      # No x86_64-darwin: nixpkgs 26.11 dropped it (its Darwin stdenv is
      # gone), so evaluating anything for it is an error, and consumers
      # `follows` this nixpkgs.
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f (import nixpkgs { inherit system; }));
      # odoo-nix-tools, the `odoo-nix` command and odoo-init
      # (lib/standards/packages.nix), with standards-core from the
      # nix-devops input at its locked rev.
      standardsPackages =
        pkgs:
        import ./lib/standards/packages.nix {
          inherit pkgs base;
          coreRev = inputs.nix-devops.rev or null;
        };
      odooInit = pkgs: (standardsPackages pkgs).odooInit;
      # lib/standards/shell.nix over a checkout at `root` (a plain path): the
      # lint shell CI builds, and what the standards checks evaluate. `tools`
      # can be read from another directory holding the tool manifests and locks.
      standardsShellFor =
        pkgs:
        {
          root,
          toolsRoot ? root,
          addonsMode ? false,
          configFile ? if addonsMode then "nix/pyproject.toml" else "pyproject.toml",
        }:
        import ./lib/standards/shell.nix {
          inherit (pkgs) lib;
          inherit pkgs addonsMode configFile;
          workspaceRoot = root;
          inherit (standardsPackages pkgs) odooNix odooInit;
          tools = import ./lib/standards/tools.nix {
            inherit pkgs base;
            inherit (pkgs) lib;
            inherit (inputs)
              uv2nix
              pyproject-nix
              pyproject-build-systems
              pnpm2nix
              ;
            workspaceRoot = toolsRoot;
            odooPython = pkgs.python311;
          };
        };

      # Series -> pinned OCB. The interpreter per series comes from the same
      # presets file odoo-init uses, so the fixtures cannot disagree with it.
      ocbInputs = {
        "18.0" = inputs.ocb-18;
        "19.0" = inputs.ocb-19;
        "20.0" = inputs.ocb-20;
      };
      presets = builtins.fromJSON (builtins.readFile ./lib/odoo-presets.json);

      base = inputs.nix-devops.lib;

      # The repo's own Nix files, for `nix fmt` and checks.nix-lint alike:
      # everything but templates/ (@PLACEHOLDERS@, not Nix that parses),
      # tests/fixtures/ (stand-ins for consumer projects) and odoo-nix-tools'
      # shapes (consumers' flake.nix files, kept byte for byte).
      nixLintIgnore = [
        "templates"
        "tests/fixtures"
        "py/odoo_nix_tools/tests/shapes"
      ];
      nixFiles = pkgs: ''
        ${pkgs.findutils}/bin/find . \( -path ./templates -o -path ./tests/fixtures -o -path ./.git \
          -o -path ./py/odoo_nix_tools/tests/shapes \
          -o -path ./.direnv -o -path ./.devenv -o -name result -o -name 'result-*' \) -prune \
          -o -name '*.nix' -type f -print0
      '';

      # One small derivation per assertion: `nix flake check` names what
      # broke, and a slow Odoo run cannot mask a fast check. Every check is
      # registered through nix-devops's lib.checks.mk (docs/conventions.md,
      # Tests): checks.<system>.<x>, built as odoo-nix-<x>-check, or
      # vm-test-run-odoo-nix-<x> for a VM test.
      checksFor =
        pkgs:
        base.checks.mk {
          inherit pkgs;
          product = "odoo-nix";
        };

      # Its `script`, with two additions. `refute CMD...` fails the check when
      # CMD succeeds: a bare `! CMD` never does, bash exempts `!` pipelines
      # from errexit. And an Odoo log the script left (odoo.log) is kept in
      # the output for inspection. The script runs in the build directory.
      scriptCheck =
        pkgs: name: args: text:
        (checksFor pkgs).script name args ''
          refute() {
            if "$@"; then
              echo "refuted, but it succeeded: $*" >&2
              exit 1
            fi
          }
          ${text}
          if [ -e odoo.log ]; then
            mkdir -p "$out"
            cp odoo.log "$out/"
          fi
        '';

      # The interpreters every preset names: the devguard loads into Odoo's own.
      devguardInterpreters = base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; };
      devguardPackage =
        pkgs:
        {
          settings ? { },
        }:
        import ./lib/devguard.nix { inherit pkgs base settings; };
      cliPackage = pkgs: import ./lib/cli-package.nix { inherit pkgs base; };
      # The `odoo` CLI with no Odoo behind it and no workspace: enough for
      # `odoo db restore --help`, which checks.command-flags reads.
      helpCli =
        pkgs:
        import ./lib/cli.nix {
          inherit pkgs base;
          inherit (pkgs) lib;
          python = pkgs.python3;
          name = "odoo-nix-help-cli";
          rawOdooBin = "${pkgs.coreutils}/bin/false";
          targetPythonEnv = pkgs.python3;
        };
      journaldGraft = pkgs: import ./lib/journald.nix { inherit pkgs base; };
      devwatchGraft = pkgs: import ./lib/devwatch.nix { inherit pkgs base; };
      shellTools = pkgs: import ./lib/shell-tools.nix { inherit pkgs base; };

      # odoo-nix-tools (py/odoo_nix_tools, its DESIGN.md), the standards tools,
      # built against `python`.
      odooNixTools = pkgs: (standardsPackages pkgs).tools;

      # The `odoo-nix` command: odoo-nix-tools behind a wrapper (lib/standards/cli.nix).
      odooNixCli = pkgs: (standardsPackages pkgs).odooNix;

      relockFixtures =
        pkgs:
        import ./tests/relock-fixtures.nix {
          inherit pkgs ocbInputs presets;
          buildDeps = import ./lib/build-deps.nix { inherit pkgs base; };
          cliPackage = cliPackage pkgs;
        };

      # services.odoo-nix, with nix-devops's library as the module
      # argument `odooNixBase` (modules/nixos.nix takes the thread caps from
      # it) and its packages, by system, as `odooNixPackages` (pdfkiln, the PDF
      # renderer). The checks import this, not ./modules/nixos.nix alone.
      nixosModule = {
        # services.e2e (nix-devops's lib.playwright runner), which
        # services.odoo-nix.e2e drives.
        imports = [
          ./modules/nixos.nix
          base.playwright.nixosModule
        ];
        _module.args.odooNixBase = base;
        _module.args.odooNixPackages = inputs.nix-devops.packages;
      };
    in
    {
      flakeModules.default = ./modules/flake-module.nix;

      nixosModules.default = nixosModule;

      lib = {
        # Wrapper around flake-parts.lib.mkFlake that merges odoo-nix's own inputs
        # with the consumer's, so a consuming flake only declares odoo-nix +
        # nixpkgs.follows. Mirrors frappe-nix.lib.mkFlake.
        mkFlake =
          {
            inputs ? { },
            ...
          }:
          config:
          flake-parts.lib.mkFlake {
            inputs = self.inputs // inputs;
          } config;

        # Composable Python package overrides for native-build packages:
        # nix-devops's shared fixes one by one, and libsass.
        overrides = import ./lib/overrides.nix { pythonLib = base.python; };

        # The addons_path synthesis core, exposed for testing / advanced use.
        addons = import ./lib/addons.nix;

        # The odoo-ls (Odoo language server) package builder.
        odoo-ls = import ./lib/odoo-ls.nix;

        # The standards' lint shell over a checkout, without evaluating its flake
        # (py/odoo_nix_tools/DESIGN.md §5.2, §6.4): odoo-nix-lint.yml runs
        #   nix develop --impure --expr 'let e = builtins.getFlake "github:<owner>/<repo>/<rev>";
        #     in e.lib.standards.lintShell { system = builtins.currentSystem; root = /. + builtins.getEnv "PWD"; }'
        # with the engine the checkout's flake.lock pins. `root` is read only at
        # tools/{pyproject.toml,uv.lock} and {package.json,pnpm-lock.yaml}.
        standards.lintShell =
          { system, root }: (standardsShellFor nixpkgs.legacyPackages.${system} { inherit root; }).lintShell;
      };

      # checks.<system> (names: nix-devops docs/conventions.md, Tests):
      #   addons-*, odoo-ini-*, odoo-ini-render               pure library tests (all systems)
      #   journald-formatter                                  the CLI's journald output (all systems)
      #   devwatch                                            the autoreload watcher's filter, ODOO_NIX_WATCH_EXCLUDE[_IF_COVERED] (all systems)
      #   devguard-core, devguard, devguard-baked             the dev guard rails: base core, odoo-nix's side (all systems)
      #   sources                                             shell entry's submodule checkout (all systems)
      #   bootstrap, bootstrap-lock-*                         the fresh-clone checkout before `use flake` (all systems)
      #   repair                                              settling submodules Nix cannot read (all systems)
      #   scaffold, odoo-init-unit                            odoo-init: its projects, offline; its pieces (all systems)
      #   odoo-module-cli, odoo-module-unit                   `odoo module add|add-bundle|remove`, offline; their pieces (all systems)
      #   relock                                              a project's `nix run .#relock`, offline (all systems)
      #   relock-stale-lock                                   it evaluates where the stale-lock audit stops the shell (Linux only)
      #   relock-odoo-ls-hashes                               the hashes file tests/relock-odoo-ls-hashes.py writes, and its refusals, offline
      #   db-nocow                                            the dev datadir's btrfs NOCOW (Linux only)
      #   nix-lint, shared-config                             nix-devops's repository checks (all systems)
      #   ci-pins, dependabot, check-names, env-vars, command-flags
      #                                                       nix-devops's conformance checks (all systems)
      #   option-paths, config-blocks                         the same over the modules' options (Linux only)
      #   workflows                                           actionlint and zizmor on .github and the synced standards fixtures' (all systems)
      #   app-key-jobs                                        the reusable workflows' jobs that can hold the CI App's key or run the code, statically, and their patch, `verify-patch` and `moved` checks run (all systems)
      #   standards-shell-eval-*                              the standards' dev-shell additions, opted in and not (Linux only)
      #   standards-unit, standards-version                   odoo-nix-tools' suites on python3 and python311; one version (all systems)
      #   standards-conformance                               odoo-nix-tools against the core's contract (all systems)
      #   standards-core-pins                                 flake.lock, the standards-core URL and .github/** name one core commit (all systems)
      #   bump-base                                           `nix run .#bump-base`'s rewrite of those pins, offline, with a made-up commit (all systems)
      #   standards-fixtures-{project,addons}                 each standards fixture synced offline under every profile (all systems)
      #   standards-prek-{project,addons}, standards-prettier-stable
      #                                                       the synced fixtures under their own locked hooks and prettier (all systems)
      #   templates-nix-lint                                  odoo-init's flake templates, rendered, under nixfmt, statix and deadnix (all systems)
      #   backups, backup-layout                              the backup fetch layer, base and odoo-nix's side (all systems)
      #   odoo-db-compat                                      the CLI's one API over Odoo's two database-management APIs (all systems)
      #   raw-odoo                                            lib/raw-odoo.nix and its coverage hook, with stand-in trees (all systems)
      #   sanitize-unit                                       `odoo db sanitize`'s rules and search, `odoo db fork`'s names (all systems)
      #   odoo-test-unit                                      `odoo test`'s pieces and command line, without Odoo (all systems)
      #   secrets-*                                           odoo-nix's secrets module (all systems)
      #   lock-audit-*                                        the stale-lock audit on a stale fixture (all systems)
      #   newer-macos-wheels                                  on a Mac, newer-macOS wheels in place of sdists that cannot build (all systems)
      #   restore-*                                           the dev shell's restore options (Linux only)
      #   service-*                                           services.odoo-nix evaluation (Linux only)
      #   container-*                                         the OCI image's name, user, labels, healthcheck (Linux only)
      #   python-default-*                                    the series' default interpreter (Linux only)
      #   settings-*                                          the dev shell's odoo.conf, by section (Linux only)
      #   removed-*, identity-*                               removed dev-shell options; the identity (Linux only)
      #   {ports,mailpit,watch,postgres}-*, ci-mode, tree              the dev shell's option tree and its ports (Linux only)
      #   addons-mode-*                                       a repository of addons (addons mode, externalSources) (Linux only)
      #   fixture-requires-python-<major>, built-odoo-{addons-path,version}-<major>,
      #   lock-audit-<major>, lock-fresh-<major>, build-deps-<major>
      #                                                       per-series, no Odoo run (all systems)
      #   built-odoo-<major>, built-odoo-no-odoo-bin-<major>, odoo-init-<major>,
      #   odoo-test-<major>, cli-*-<major>                    run Odoo (Linux only)
      #   odoo-test-ci-18                                     `odoo test --all --fresh-db --coverage --log`, checklog-odoo (Linux only)
      #   service-<major>, multi-db-<major>, nginx, pdf-hardened                NixOS VM tests (Linux only)
      checks = forAllSystems (
        pkgs:
        let
          inherit (pkgs) lib;
          isLinux = pkgs.stdenv.hostPlatform.isLinux;
          evalTests = import ./tests/eval.nix { inherit pkgs lib; };
          evalChecks =
            suffix:
            lib.mapAttrs' (n: v: lib.nameValuePair "${n}${suffix}" ((checksFor pkgs).eval "${n}${suffix}" v));
          perSeries = lib.concatMapAttrs (
            series: ocb:
            let
              major = lib.versions.major series;
              s = import ./tests/series.nix {
                inherit
                  pkgs
                  lib
                  inputs
                  series
                  ocb
                  ;
                python = pkgs.${presets.${series}.python};
                scriptCheck = scriptCheck pkgs;
                inherit (checksFor pkgs) nixosTest;
              };
              suffixed = lib.mapAttrs' (n: v: lib.nameValuePair "${n}-${major}" v);
            in
            evalChecks "-${major}" s.eval // suffixed (s.all // lib.optionalAttrs isLinux s.linux)
          ) ocbInputs;
          # The standards fixtures, synced (tests/standards/fixtures.nix).
          standardsFixtures = import ./tests/standards/fixtures.nix {
            inherit pkgs lib;
            scriptCheck = scriptCheck pkgs;
            odooNix = odooNixCli pkgs;
            standardsShell = standardsShellFor pkgs;
          };
        in
        evalChecks "" evalTests.pairs
        # The addons' JavaScript (lib/node.nix): discovery over a fixture
        # workspace, and a real offline build of each into the assembled tree.
        // (
          let
            nodeTests = import ./tests/node.nix {
              inherit pkgs lib inputs;
              scriptCheck = scriptCheck pkgs;
            };
          in
          evalChecks "" nodeTests.pairs // { node-built = nodeTests.built; }
        )
        // {
          # The rendered INI, not just the attrset: pkgs.formats.ini is part of
          # the contract (True/False literals, extra sections verbatim).
          odoo-ini-render = scriptCheck pkgs "odoo-ini-render" { } ''
            f=${evalTests.rendered}
            grep -qE '^\[queue_job\]$' "$f"
            grep -qE '^enabled=True$' "$f"
            grep -qE '^port=2525$' "$f"
            grep -qE '^without_demo=True$' "$f"
            grep -qE '^list_db=False$' "$f"
            grep -qE '^server_wide_modules=base,rpc,web,queue_job$' "$f"
            grep -qE '^log_handler=werkzeug:WARNING$' "$f"
            grep -qE '^proxy_mode=True$' "$f"
            refute grep -qE '^log_db=' "$f"
            refute grep -qE '^db_password=' "$f"
            grep -qE '^http_interface=127\.0\.0\.1$' "$f"
            grep -qE '^limit_time_real=1200$' "$f"
          '';

          # odoo_journald (lib/journald.nix) needs neither Odoo nor the CLI's
          # click/rich, so it runs on plain interpreters: every one a preset
          # names, since it loads into Odoo's own. Against the graft as
          # lib/python.nix puts it in the environments, with nix-devops's
          # core and hook beside it, and the CLI package that execs odoo-bin.
          journald-formatter = scriptCheck pkgs "journald-formatter" { } (
            lib.concatMapStrings (py: ''
              ${pkgs.${py}.interpreter} -I ${./tests/test_journald.py} ${journaldGraft pkgs} ${cliPackage pkgs}
            '') devguardInterpreters
          );

          # odoo_devwatch (lib/devwatch.nix): the autoreload watcher's filter,
          # against a stand-in odoo.service.server, on every interpreter a preset
          # names, since it loads into Odoo's own. Plain Python: no Odoo needed.
          devwatch = scriptCheck pkgs "devwatch" { } (
            lib.concatMapStrings (py: ''
              ${pkgs.${py}.interpreter} -I ${./tests/test_devwatch.py} ${devwatchGraft pkgs}
            '') devguardInterpreters
          );

          # relock-odoo-ls-hashes (tests/relock-odoo-ls-hashes.py): the file it writes
          # for a lock, and its refusals, with a fake nix standing in for the fetch.
          # Plain Python, and no network.
          relock-odoo-ls-hashes = scriptCheck pkgs "relock-odoo-ls-hashes" { } ''
            ${pkgs.python3.interpreter} -I ${./tests/test_relock_odoo_ls_hashes.py} ${./tests/relock-odoo-ls-hashes.py}
          '';

          # What shell entry does about the project's submodules: checks out a
          # fresh clone's once, and past that touches nothing. Git only, with
          # file:// remotes standing in for GitHub.
          # The devguard core (nix-devops, python/devguard): its own
          # tests against its stub product -- the hook, settings precedence,
          # the egress matrix and passage(), the mail transport -- on every
          # interpreter a preset names, since it loads into Odoo's
          # (nix-devops docs/library.md, Python versions).
          devguard-core = base.devguard.check {
            inherit pkgs;
            product = "odoo-nix";
            interpreters = devguardInterpreters;
          };

          # odoo-nix's side (lib/devguard/odoo_devguard), without Odoo or a
          # network: _product.py's names and defaults, and the Odoo-facing
          # guards against stand-in modules, in the package lib/devguard.nix
          # builds (the core merged in), on the same interpreters.
          devguard = scriptCheck pkgs "devguard" { } (
            lib.concatMapStrings (py: ''
              ${pkgs.${py}.interpreter} -I ${./tests/test_devguard.py} ${devguardPackage pkgs { }}
            '') devguardInterpreters
          );

          # ...and with Nix-baked settings actually reaching the guard, the
          # log prefix and the .pth file name the shell and the docs promise.
          devguard-baked =
            let
              pkg = devguardPackage pkgs {
                settings.guards = {
                  mail.port = 2525;
                  egress.allow_hosts = [ "api.example.com" ];
                  jobs.extra_blocked = [ "my_module.ir_cron_sync" ];
                };
              };
            in
            scriptCheck pkgs "devguard-baked" { } ''
              test "${base.python.pthName pkg.module}" = zzz-odoo-devguard.pth
              PYTHONPATH=${pkg} ${pkgs.python3}/bin/python3 - <<'PY'
              import odoo_devguard as g
              from odoo_devguard import _patch, _settings
              st = g.settings()
              assert st.mail_port == 2525, st.mail_port
              assert st.items("egress", "allow_hosts") == ["api.example.com"], st.items("egress", "allow_hosts")
              assert st.mail_host == "127.0.0.1"  # untouched keys keep their defaults
              # The product's built-in denylist, then the baked additions.
              assert st.blocked_jobs[0] == "auto_backup.ir_cron_backup_scheduler_0", st.blocked_jobs
              assert st.blocked_jobs[-1] == "my_module.ir_cron_sync", st.blocked_jobs
              assert _settings.PACKAGE == "odoo_devguard", _settings.PACKAGE
              assert _settings.env_name("mail", "port") == "ODOO_DEVGUARD_MAIL_PORT"
              PY
              PYTHONPATH=${pkg} ${pkgs.python3}/bin/python3 -c \
                'from odoo_devguard import _patch; _patch.warn("egress", "probe")' 2> warn.log
              grep -qxF 'WARNING odoo_devguard[egress] probe' warn.log
            '';

          # nix-devops's backup fetch layer, which the `odoo` CLI
          # imports in-process: the base's own tests, on every interpreter a
          # preset runs the CLI on (nix-devops docs/library.md, Python
          # versions).
          backups = base.backups.check {
            inherit pkgs;
            product = "odoo-nix";
            interpreters = base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; };
          };

          # odoo-nix's side of it (lib/odoo_nix_cli/backups.py,
          # backup_layout.py): the layout, the names, `--at`, without Odoo or
          # a network, on the same interpreters, against the package as
          # lib/cli.nix vendors it.
          backup-layout = scriptCheck pkgs "backup-layout" { } (
            lib.concatMapStrings (py: ''
              ${pkgs.${py}.interpreter} -I ${./tests/test_backups.py} ${cliPackage pkgs}
            '') (base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; })
          );

          # lib/odoo_nix_cli/odoo_db.py: one set of names over Odoo's two
          # database-management APIs (odoo.service.db through 19.0,
          # odoo.modules.db from 20.0), against stand-ins shaped like each,
          # on the interpreters the CLI runs on.
          odoo-db-compat = scriptCheck pkgs "odoo-db-compat" { } (
            lib.concatMapStrings (py: ''
              ${pkgs.${py}.interpreter} -I ${./tests/test_odoo_db.py} ${cliPackage pkgs}
            '') (base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; })
          );

          # lib/odoo_nix_cli/migrate_plan.py's checksum: OCA
          # module_auto_update's wherever that one computes one, and past a
          # symlink that resolves to nothing (an editable install's leftover
          # in a moved checkout), on the interpreters the CLI runs on.
          migrate-plan = scriptCheck pkgs "migrate-plan" { } (
            lib.concatMapStrings (py: ''
              ${pkgs.${py}.interpreter} -I ${./tests/test_migrate_plan.py} ${cliPackage pkgs}
            '') (base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; })
          );

          # `odoo db sanitize`'s rules and its search for real values, and the
          # name `odoo db fork` makes of a branch's, without Odoo or a database.
          # Against real Odoo: cli-sanitize-<major>.
          sanitize-unit = scriptCheck pkgs "sanitize-unit" { } (
            lib.concatMapStrings (py: ''
              ${pkgs.${py}.interpreter} -I ${./tests/test_sanitize.py} ${cliPackage pkgs}
            '') (base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; })
          );

          # `odoo test` without Odoo (lib/odoo_nix_cli/testrun.py): the addons
          # --all means, the odoo-bin line (-u, or -i into a fresh database
          # with the series' demo flag), the log, the coverage variables and
          # the exit code, on the interpreters the CLI runs on. Against real
          # Odoo: odoo-test-ci-18.
          odoo-test-unit = scriptCheck pkgs "odoo-test-unit" { } (
            lib.concatMapStrings (py: ''
              ${
                base.python.rich {
                  python = pkgs.${py};
                  extraPackages = ps: [ ps.click ];
                }
              }/bin/python3 -I ${./tests/test_odoo_test.py} ${cliPackage pkgs}
            '') (base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; })
          );

          # lib/raw-odoo.nix: a tree's odoo-bin, or Odoo as `python -m odoo`
          # runs it when the tree has none, with stand-in trees; and its
          # coverage hook, either way.
          raw-odoo =
            let
              script =
                name: coverage:
                pkgs.writeShellScript name ''
                  tree=$1
                  shift
                  ${import ./lib/raw-odoo.nix {
                    inherit pkgs coverage;
                    python = pkgs.python3.interpreter;
                  }}
                '';
            in
            scriptCheck pkgs "raw-odoo" { } ''
              ${pkgs.python3.interpreter} -I ${./tests/test_raw_odoo.py} \
                ${script "raw-odoo" null} ${script "raw-odoo-coverage" pkgs.python3.pkgs.coverage}
            '';

          # nixfmt-rs (what `nix fmt` writes), statix (statix.toml, compared
          # with the base's) and deadnix, over the files `nix fmt` covers.
          nix-lint = base.checks.nixLint {
            inherit pkgs;
            src = ./.;
            product = "odoo-nix";
            ignore = nixLintIgnore;
          };

          # odoo-init's flake templates, rendered with sample values (their
          # @PLACEHOLDERS@ do not parse, so nix-lint skips templates/), under
          # nixfmt, statix and deadnix: what a new project or addon repository
          # starts from is lint-clean (py/odoo_nix_tools/DESIGN.md §5.5).
          templates-nix-lint =
            scriptCheck pkgs "templates-nix-lint"
              {
                tools = [
                  pkgs.gnused
                  pkgs.nixfmt-rs
                  pkgs.statix
                  pkgs.deadnix
                ];
              }
              ''
                for shape in project addons; do
                  mkdir -p "$shape"
                  sed -e 's/@PROJECT_NAME@/acme/g; s/@SERIES@/18.0/g' \
                    -e 's/@PYTHON@/python311/g; s/@DB_NAME@/acme/g; s/@REQUIRES_PYTHON@/>=3.11/g' \
                    ${./templates}/"$shape"/flake.nix > "$shape/flake.nix"
                  refute grep -q '@[A-Z_]*@' "$shape/flake.nix"
                  echo "== templates/$shape/flake.nix"
                  nixfmt --check "$shape/flake.nix"
                  statix check --config ${./statix.toml} "$shape/flake.nix"
                  deadnix --fail "$shape/flake.nix"
                done
              '';

          # .editorconfig, .pre-commit-config.yaml and ruff.toml carry the
          # base's settings (nix-devops docs/conventions.md, Repository files).
          shared-config = base.checks.sharedConfig {
            inherit pkgs;
            src = ./.;
            product = "odoo-nix";
          };

          # odoo-nix-tools' unittest suites: the package's check phase on
          # python3, and again on python311, the core's floor.
          standards-unit = scriptCheck pkgs "standards-unit" { } ''
            echo "python3:   ${odooNixTools pkgs pkgs.python3}"
            echo "python311: ${odooNixTools pkgs pkgs.python311}"
          '';

          # odoo-nix-tools against the core's contract (core DESIGN.md §11.4): the
          # static part (modules schema, profiles, manifest, variable names) and the
          # render part (product.fixtures synced under each built-in profile).
          # base.standards.conformance runs it without git on PATH, which the
          # render part's throwaway checkouts need (DESIGN.md §14, O4-12): the same
          # command, with git and a home.
          standards-conformance =
            let
              env = pkgs.python3.withPackages (_: [ (odooNixTools pkgs pkgs.python3) ]);
            in
            scriptCheck pkgs "standards-conformance" { tools = [ pkgs.git ]; } ''
              export HOME="$TMPDIR" PYTHONDONTWRITEBYTECODE=1
              ${env}/bin/python -m standards_core.testing.conformance odoo_nix_tools.product:PRODUCT
            '';

          # Each standards fixture under each built-in profile and example-org,
          # synced offline and checked (tests/standards/fixtures.nix).
          # The same synced under example-org with their tools linked: the managed
          # files under their own hooks, and prettier's form (DESIGN.md §7.3).
          inherit (standardsFixtures)
            standards-fixtures-project
            standards-fixtures-addons
            standards-prek-project
            standards-prek-addons
            standards-prettier-stable
            ;

          # The three pins of the core agree (core DESIGN.md §10.3): flake.lock's
          # nix-devops rev, py/odoo_nix_tools/pyproject.toml's
          # standards-core URL and every Avunu/nix-devops/...@sha in
          # .github/**. Offline; check.yml's standards-core-pins job adds the
          # reachability from main or a v* tag (network). `nix run .#bump-base`
          # moves all of them.
          standards-core-pins = base.standards.pins {
            inherit pkgs;
            src = ./.;
            product = "odoo-nix";
            owner = "Avunu";
          };

          # `nix run .#bump-base`'s rewrite (lib/standards/bump_base.py), offline:
          # over a copy of .github/**, py/odoo_nix_tools/pyproject.toml and
          # flake.lock, a made-up commit replaces every live pin (each
          # uncommented `Avunu/nix-devops/...@<sha>` and the
          # standards-core URL) and nothing commented out; the pins check
          # refuses the result until flake.lock names the same commit, then
          # passes.
          bump-base =
            let
              src = lib.fileset.toSource {
                root = ./.;
                fileset = lib.fileset.unions [
                  ./.github
                  ./flake.lock
                  ./py/odoo_nix_tools/pyproject.toml
                ];
              };
              core = pkgs.python3.withPackages (_: [ (base.standards.package { inherit pkgs; }) ]);
            in
            scriptCheck pkgs "bump-base" { tools = [ pkgs.jq ]; } ''
              cp -r --no-preserve=mode ${src} tree
              node='.nodes[.nodes.root.inputs["nix-devops"]].locked.rev'
              old=$(jq -r "$node" tree/flake.lock)
              new=0123456789abcdef0123456789abcdef01234567
              pins() {
                ${core}/bin/python -m standards_core.testing.pins --root tree \
                  --owner Avunu
              }
              live() {
                grep -rhE '^[^#]*Avunu/nix-devops/[^@[:space:]]+@[0-9a-f]{40}' tree/.github
              }
              printf '      # uses: Avunu/nix-devops/.github/actions/x@%s # v0\n' \
                "$old" >>tree/.github/workflows/check.yml
              before=$(live | wc -l)
              ${pkgs.python3}/bin/python -I ${./lib/standards/bump_base.py} tree "$new" "made up"
              moved=$(live | grep -c "@$new # made up\$")
              url=$(grep -c "@$new#subdirectory=standards" tree/py/odoo_nix_tools/pyproject.toml)
              echo "live pins in .github: $before; moved: $moved and $url standards-core URL"
              [ "$before" -ge 18 ] && [ "$moved" -eq "$before" ] && [ "$url" -eq 1 ]
              refute grep -q "$old" <(live)
              grep -qF "# uses: Avunu/nix-devops/.github/actions/x@$old # v0" \
                tree/.github/workflows/check.yml
              refute pins
              jq --arg new "$new" "$node = \$new" tree/flake.lock >lock
              mv lock tree/flake.lock
              pins
            '';

          # odoo-nix and odoo-nix-tools share one version: version.txt,
          # py/odoo_nix_tools/pyproject.toml and __version__, which
          # release-please moves together (release-please-config.json).
          standards-version =
            let
              tools = ./py/odoo_nix_tools;
              assigned = lib.findFirst (m: m != null) null (
                map (builtins.match ''__version__ = "([^"]*)".*'') (
                  lib.splitString "\n" (builtins.readFile (tools + "/odoo_nix_tools/__init__.py"))
                )
              );
              version = lib.trim (builtins.readFile ./version.txt);
            in
            (checksFor pkgs).eval "standards-version" {
              expected = {
                pyproject = version;
                "__version__" = version;
              };
              actual = {
                pyproject = (lib.importTOML (tools + "/pyproject.toml")).project.version;
                "__version__" = if assigned == null then null else lib.head assigned;
              };
            };

          # The workflows: actionlint (with shellcheck over each `run:`) and
          # zizmor offline, with .github/zizmor.yml (every `uses:` SHA-pinned);
          # then the same over both standards fixtures synced under example-org,
          # their callers checked against the reusable workflows here
          # (tests/standards/fixtures.nix).
          workflows =
            scriptCheck pkgs "workflows"
              {
                tools = with pkgs; [
                  git
                  actionlint
                  shellcheck
                  zizmor
                  gnused
                  gnugrep
                  coreutils
                ];
              }
              ''
                export HOME="$TMPDIR" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
                export ODOO_NIX_ALLOW_SKEW=1 PYTHONDONTWRITEBYTECODE=1
                export GIT_AUTHOR_NAME=fixtures GIT_AUTHOR_EMAIL=fixtures@example.org
                export GIT_COMMITTER_NAME=fixtures GIT_COMMITTER_EMAIL=fixtures@example.org
                mkdir repo
                cp -r ${./.github} repo/.github
                chmod -R u+w repo
                (
                  cd repo
                  git init -q
                  actionlint
                  zizmor --offline --config .github/zizmor.yml .github/workflows
                )
                ${standardsFixtures.workflowsScript}
              '';

          # The reusable workflows' jobs that can hold the CI App's key
          # (tests/app_key_jobs.py): on ubuntu-latest, odoo-nix-tools installed
          # hash-locked before the token, no cache, none running the repository's
          # code; the jobs that do run it take only the read-only submodule App, and
          # refuse one that can write; relock-push's and project-update's patch checks
          # (`odoo-nix verify-patch` included) run on accepted and refused patches,
          # automerge's relock state on its cases, and the `moved` jq program against
          # standards-core's relock.input_node; package and repackage hosted, upload
          # held to the repackage tag; Dependabot's github-actions and uv bumps held.
          app-key-jobs =
            let
              core = pkgs.python3.withPackages (_: [ (base.standards.package { inherit pkgs; }) ]);
            in
            scriptCheck pkgs "app-key-jobs"
              {
                tools = with pkgs; [
                  bash
                  git
                  jq
                  gnugrep
                  coreutils
                ];
              }
              ''
                export HOME="$TMPDIR" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
                export PYTHONDONTWRITEBYTECODE=1
                ${core}/bin/python -I ${./tests/app_key_jobs.py} ${./.github} \
                  ${./py/odoo_nix_tools/odoo_nix_tools/data/templates/github/workflows} \
                  ${./py/odoo_nix_tools}
              '';

          # The scaffolder, offline (odoo-nix-sources and uv stood in, git
          # real): every flag and branch, its exit codes, and what it writes;
          # addons mode, and the standards flags on the standards fixtures
          # (tests/odoo-init.sh).
          scaffold =
            let
              # The standards fixtures the standards flags run on.
              fixtures = lib.fileset.toSource {
                root = ./tests/fixtures;
                fileset = lib.fileset.unions [
                  ./tests/fixtures/standards-project
                  ./tests/fixtures/standards-locks
                ];
              };
            in
            scriptCheck pkgs "scaffold"
              {
                tools = with pkgs; [
                  git
                  jq
                  gawk
                  gnused
                  gnugrep
                  coreutils
                  python3
                ];
              }
              ''
                bash ${./tests/odoo-init.sh} ${(odooInit pkgs).script} ${fixtures}
              '';

          # Its pieces, without git remotes, uv or a terminal: the command
          # line, the config and presets schemas, the template, the OCA
          # catalog (odoo_nix_cli.oca), mode and series detection, and the
          # prompts (rich faked). On odoo-init's interpreter and on every one
          # a preset runs the `odoo` CLI on, which imports odoo_nix_cli.oca.
          odoo-init-unit = scriptCheck pkgs "odoo-init-unit" { tools = [ pkgs.git ]; } (
            lib.concatMapStrings
              (py: ''
                ODOO_NIX_PRESETS=${./lib/odoo-presets.json} ${py.interpreter} -I ${./tests/test_odoo_init.py} \
                  ${cliPackage pkgs} ${./data} ${./templates/project} ${./templates/addons}
              '')
              (
                lib.unique (
                  [ pkgs.python3 ]
                  ++ map (py: pkgs.${py}) (base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; })
                )
              )
          );

          # `odoo module add`, `add-bundle` and `remove`, offline: the `odoo`
          # CLI with the workspace scripts and no Odoo, odoo-nix-sources stood
          # in (but for `pull`, the real command), git real, uv real and offline
          # (tests/module.sh).
          odoo-module-cli =
            let
              python = pkgs.${presets."18.0".python};
              cli = import ./lib/cli.nix {
                inherit pkgs lib python;
                name = "odoo-nix-module-cli";
                rawOdooBin = "${pkgs.coreutils}/bin/false";
                targetPythonEnv = python;
                inherit base;
                cliScripts = import ./lib/cli-scripts.nix {
                  inherit lib pkgs;
                  odooSeries = "18.0";
                  ocaDataset = ./data/oca-modules.json;
                  bundlesFile = ./data/oca-bundles.json;
                  layout = {
                    coreSrc = "odoo";
                    externalDir = "modules";
                    customDir = "custom";
                  };
                  python = "${pkgs.python3}/bin/python";
                  # The stand-ins on PATH (tests/module.sh).
                  sourcesBin = "odoo-nix-sources";
                  standardsInit = "odoo-init";
                  buildDeps = import ./lib/build-deps.nix { inherit pkgs base; };
                };
              };
            in
            scriptCheck pkgs "odoo-module-cli"
              {
                # python3: uv's interpreter, as the dev shell has one on PATH.
                tools = with pkgs; [
                  git
                  gnused
                  gnugrep
                  coreutils
                  python3
                ];
              }
              ''
                bash ${./tests/module.sh} ${cli}/bin/odoo ${./templates/project/pyproject.toml} \
                  ${lib.getExe (shellTools pkgs).sources}
              '';

          # A project's `nix run .#relock` (lib/relock.nix) over a stale lock,
          # offline: the app with a shell's workspace configuration, OCB a
          # stand-in coreSource, uv and odoo-nix-build-deps stood in, git and
          # odoo-nix-sources real (tests/relock.sh). relock-stale-lock checks
          # it evaluates there.
          relock =
            let
              python = pkgs.${presets."18.0".python};
              # One line per call to $CALLS: the tool, its arguments, whether
              # odoo/ is the lock-time shadow, and the interpreter uv locks with.
              stub =
                name: body:
                pkgs.writeShellScriptBin name ''
                  case "$(readlink odoo)" in *odoo-nix-core-shadow.*) at=shadow ;; *) at=- ;; esac
                  printf '%s %s %s UV_PYTHON=%s\n' "${name}" "$*" "$at" "''${UV_PYTHON:-}" >> "$CALLS"
                  ${body}
                '';
              uv = stub "uv" ''
                [ -z "''${UV_FAIL:-}" ] || { echo "error: no solution" >&2; exit 3; }
                [ "$1" != lock ] || echo locked > uv.lock
              '';
              buildDeps = stub "build-deps" ''[ -z "''${BUILD_DEPS_FAIL:-}" ] || exit 4'';
              ocb = pkgs.runCommand "relock-ocb" { } ''
                mkdir -p $out/odoo $out/addons $out/setup
                echo 'setup()' > $out/setup.py
              '';
              app = import ./lib/relock.nix {
                inherit pkgs base python;
                inherit
                  (import ./lib/cli-scripts.nix {
                    inherit
                      lib
                      pkgs
                      uv
                      buildDeps
                      ;
                    odooSeries = "18.0";
                    ocaDataset = ./data/oca-modules.json;
                    bundlesFile = ./data/oca-bundles.json;
                    layout = {
                      coreSrc = "odoo";
                      externalDir = "modules";
                      customDir = "custom";
                    };
                    python = python.interpreter;
                    sourcesBin = lib.getExe (shellTools pkgs).sources;
                    coreSource = ocb;
                  })
                  workspaceConfig
                  ;
              };
            in
            scriptCheck pkgs "relock" { tools = [ pkgs.git ]; } ''
              bash ${./tests/relock.sh} ${lib.getExe app} ${ocb} \
                ${./templates/project/pyproject.toml} ${python.interpreter}
            '';

          # Their pieces (lib/odoo_nix_cli/workspace): the config schema, what a
          # removal takes, and the in-use check against databases with Odoo
          # stood in. On each interpreter a preset runs the CLI on, with click.
          odoo-module-unit = scriptCheck pkgs "odoo-module-unit" { tools = [ pkgs.git ]; } (
            lib.concatMapStrings (py: ''
              ${
                base.python.rich {
                  python = pkgs.${py};
                  extraPackages = ps: [ ps.click ];
                }
              }/bin/python3 -I ${./tests/test_workspace.py} ${cliPackage pkgs} ${./data} ${./lib/oca_sources.py}
            '') (base.python.interpreters { presets = [ ./lib/odoo-presets.json ]; })
          );

          # odoo-nix-bootstrap and the template's .envrc: a fresh clone, its
          # tree dirty, gets its submodules from the pinned odoo-nix-sources
          # before `use flake`; `nix` is a stub (tests/bootstrap.sh).
          bootstrap =
            scriptCheck pkgs "bootstrap"
              {
                tools = [
                  pkgs.git
                  pkgs.gawk
                ];
              }
              ''
                bash ${./tests/bootstrap.sh} ${lib.getExe (shellTools pkgs).bootstrap} \
                  ${./templates/project/.envrc} odoo-nix
              '';

          # odoo-nix-sources (nix-devops's lib.sources, configured in
          # lib/shell-tools.nix): odoo-nix's acceptance test of it.
          sources =
            scriptCheck pkgs "sources"
              {
                tools = [
                  pkgs.git
                  pkgs.findutils
                  pkgs.gawk
                ];
              }
              ''
                bash ${./tests/sources.sh} ${lib.getExe (shellTools pkgs).sources}
              '';

          # odoo-nix-repair: nix-devops's lib.sources repair, as this
          # flake configures it (tests/repair.sh).
          repair =
            scriptCheck pkgs "repair"
              {
                tools = [
                  pkgs.git
                ];
              }
              ''
                bash ${./tests/repair.sh} ${lib.getExe (shellTools pkgs).repair}
              '';
        }
        // lib.optionalAttrs isLinux {
          # The dev datadir's btrfs NOCOW attribute (nix-devops's
          # lib.dbNocow, configured in lib/shell-tools.nix): arranged for a
          # datadir initdb has yet to create, reported on one holding a
          # cluster, and the one-off copy that fixes that. The base's own
          # test, run against odoo-nix's command. Branches on the sandbox's own
          # filesystem, so it checks the real attribute on a btrfs builder and
          # the no-op path everywhere else (TMPDIR=<btrfs dir> to run the
          # former by hand).
          db-nocow =
            scriptCheck pkgs "db-nocow"
              {
                tools = [
                  pkgs.e2fsprogs
                  pkgs.procps
                ];
              }
              ''
                bash ${inputs.nix-devops}/tests/db-nocow.sh \
                  ${lib.getExe (shellTools pkgs).dbNocow} parent pidfile odoo-nix
              '';
        }
        // perSeries
        // evalChecks "" (
          # lib/bootstrap-lock.nix: the pinned odoo-nix, from the lock alone.
          let
            pinned = import ./lib/bootstrap-lock.nix;
            lock = {
              version = 7;
              root = "root";
              nodes = {
                root.inputs = {
                  odoo-nix = "odoo-nix_2";
                  nixpkgs = [
                    "odoo-nix_2"
                    "nixpkgs"
                  ];
                };
                odoo-nix_2.locked = {
                  type = "github";
                  owner = "Avunu";
                  repo = "odoo-nix";
                  rev = "5557173c4cfb5cd2e245763c181236678c5293a4";
                  narHash = "sha256-OlOiOcu7OpTvDBKYSHgEIQ9HbJQLCVoGKvLLMlhjKPA=";
                  lastModified = 1792505124;
                };
              };
            };
          in
          {
            bootstrap-lock-renamed-node = {
              expected = "github:Avunu/odoo-nix/5557173c4cfb5cd2e245763c181236678c5293a4?narHash=sha256-OlOiOcu7OpTvDBKYSHgEIQ9HbJQLCVoGKvLLMlhjKPA%3D";
              actual = pinned {
                inherit lock;
                input = "odoo-nix";
              };
            };
            bootstrap-lock-follows = {
              expected = false;
              actual =
                (builtins.tryEval (pinned {
                  inherit lock;
                  input = "nixpkgs";
                })).success;
            };
            bootstrap-lock-no-input = {
              expected = false;
              actual =
                (builtins.tryEval (pinned {
                  inherit lock;
                  input = "frappe-nix";
                })).success;
            };
          }
        )
        // evalChecks "" (
          import ./tests/lock-audit.nix {
            inherit pkgs lib inputs;
            python = pkgs.${presets."18.0".python};
          }
        )
        # On a Mac, a wheel for a newer macOS than nixpkgs' SDK rather than an
        # sdist (lib/python.nix, newerMacosWheels), over a fixture lock.
        // evalChecks "" (import ./tests/newer-macos-wheels.nix { inherit lib inputs; })
        // evalChecks "" (
          import ./tests/secrets-module.nix {
            inherit pkgs lib inputs;
            inherit (self.lib) mkFlake;
          }
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/module-eval.nix {
              inherit pkgs base;
              odooModule = nixosModule;
            }
          )
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/restore-eval.nix {
              inherit pkgs inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/containers-eval.nix {
              inherit pkgs inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/python-default-eval.nix {
              inherit pkgs inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/relock-eval.nix {
              inherit pkgs inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/addons-mode-eval.nix {
              inherit pkgs lib inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        # The standards' shell additions (tests/standards/shell-eval.nix).
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/standards/shell-eval.nix {
              inherit pkgs lib inputs;
              inherit (self.lib) mkFlake;
              inherit (self.lib.standards) lintShell;
              standardsShell = standardsShellFor pkgs;
            }
          )
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/shell-tree-eval.nix {
              inherit pkgs lib inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        # `odoo ui` (nix-devops's lib.tui): the 19.0 fixture shell's
        # spec, the store's plugin over a workspace and the real OCA data, the
        # command catalogs it builds, the CLI's dispatch to it, and the TUI
        # headless; then the program itself, which refuses to start without a
        # terminal, with the tabs or the store alone.
        // lib.optionalAttrs isLinux {
          tui =
            let
              inherit (pkgs.stdenv.hostPlatform) system;
              run =
                (self.lib.mkFlake
                  {
                    inputs.self = {
                      outPath = ./.;
                      inherit inputs;
                    };
                  }
                  {
                    debug = true;
                    systems = [ system ];
                    imports = [ ./modules/flake-module.nix ];
                    perSystem.odoo-nix = {
                      enable = true;
                      name = "acme";
                      workspaceRoot = ./tests/fixtures/19.0;
                      coreSource = inputs.ocb-19;
                      odooSeries = "19.0";
                    };
                  }
                ).allSystems.${system}.odoo-nix.tui;
            in
            scriptCheck pkgs "tui" { } ''
              ${run.tui.python}/bin/python3 -I ${./tests/test_tui.py} ${run.tui.modules} ${run.spec}
              refute ${lib.getExe run} < /dev/null 2> err
              grep -qF 'the menu needs a terminal. Run `odoo --help`' err
              # The store alone is there (no "has no store here"), and needs one too.
              refute ${lib.getExe run} --only store < /dev/null 2> err
              grep -qF 'the menu needs a terminal' err
            '';
        }
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/settings-eval.nix {
              inherit pkgs lib inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        // lib.optionalAttrs isLinux (
          evalChecks "" (
            import ./tests/removed-eval.nix {
              inherit pkgs lib inputs;
              inherit (self.lib) mkFlake;
            }
          )
        )
        // lib.optionalAttrs isLinux {
          # The nginx/socket contract test, against a stub Odoo (see the file
          # header). Real-Odoo module tests are odoo-service-<major>.
          nginx = (checksFor pkgs).nixosTest "nginx" (
            import ./tests/nginx.nix {
              inherit pkgs base;
              odooModule = nixosModule;
            }
          );
          # The sandbox of the units that render PDFs (tests/pdf-hardened.nix): a
          # hardened unit with their profiles renders a PDF with pdfkiln.
          pdf-hardened = (checksFor pkgs).nixosTest "pdf-hardened" (
            import ./tests/pdf-hardened.nix {
              inherit pkgs base;
              pdfkiln = inputs.nix-devops.packages.${pkgs.stdenv.hostPlatform.system}.pdfkiln;
            }
          );
        }
        # nix-devops's conformance checks (docs/conventions.md, Tests):
        # ci-pins, dependabot, check-names, env-vars and command-flags; and on
        # Linux, where the modules are evaluated, option-paths and
        # config-blocks.
        // base.checks.conventions (
          {
            inherit pkgs;
            src = ./.;
            product = "odoo-nix";
            checks = self.checks.${pkgs.stdenv.hostPlatform.system};
            commands = {
              restore = [
                (lib.getExe' (helpCli pkgs) "odoo")
                "db"
                "restore"
              ];
              scaffolder = lib.getExe (odooInit pkgs);
            };
            # odoo-nix-tools' dev lock is development-only (.github/dependabot.yml).
            dependabot.development = [
              {
                ecosystem = "uv";
                directory = "/py/odoo_nix_tools";
              }
            ];
            envVars.exceptions = [
              "ODOO_RC" # Odoo's own: the config file
              "ODOO_HTTP_SOCKET_FD" # Odoo's own: a 19.0 reload hands its socket on by it
              "ODOO_NIX" # not a variable: odoo-nix-tools' env_prefix, which the core extends to ODOO_NIX_<X>
            ];
          }
          // lib.optionalAttrs isLinux (
            let
              inherit (pkgs.stdenv.hostPlatform) system;
              odooIni = import ./lib/odoo-ini.nix { inherit pkgs lib; };
              ini = module: {
                inherit module;
                path = [ "settings" ];
                format = "ini";
                # Odoo's INI writes a list as one value.
                args.listToValue = odooIni.toIniValue;
              };
            in
            {
              options = {
                # perSystem's options, through lib.mkFlake as a consumer has
                # them (debug exposes them).
                shell =
                  (self.lib.mkFlake
                    {
                      inputs.self = {
                        outPath = ./.;
                        inherit inputs;
                      };
                    }
                    {
                      debug = true;
                      systems = [ system ];
                      imports = [ ./modules/flake-module.nix ];
                    }
                  ).allSystems.${system}.options;
                nixos =
                  (import "${pkgs.path}/nixos/lib/eval-config.nix" {
                    inherit system;
                    modules = [ nixosModule ];
                  }).options;
              };
              # Identity options: Odoo's db_name in the dev shell, nixpkgs'
              # `domain` on a server.
              tenant = {
                shell = "dbName";
                nixos = "domain";
              };
              settings = [
                (ini "shell")
                (ini "nixos")
              ];
              optionPaths.exceptions = [
                # frappe-nix's tree, not odoo-nix's yet (odoo-nix#120).
                "odoo-nix.devguard.mail.sender"
                "odoo-nix.devguard.mail.unmute"
                "odoo-nix.mailpit.pop3.enable"
                "odoo-nix.mailpit.pop3.password"
                "odoo-nix.mailpit.pop3.port"
                "odoo-nix.mailpit.pop3.user"
                # nginx.domain here (odoo-nix#121).
                "services.odoo-nix.domain"
              ];
            }
          )
        )
      );

      # `nix run github:<owner>/odoo-nix` scaffolds a new Odoo + OCA project.
      # sources and bootstrap are the submodule checkout, outside the dev
      # shell: a project's .envrc runs bootstrap on a fresh clone, before Nix
      # evaluates the project's flake (lib/bootstrap.sh), and bootstrap runs
      # sources from the revision the project's flake.lock pins. repair is for
      # a person, when Nix cannot read a project's flake.
      packages = forAllSystems (pkgs: rec {
        odoo-init = odooInit pkgs;
        inherit (shellTools pkgs) sources bootstrap repair;
        odoo-ls = import ./lib/odoo-ls.nix {
          inherit pkgs;
          inherit (pkgs) lib;
          src = inputs.odoo-ls-src;
          typeshedSrc = inputs.odoo-ls-typeshed;
        };
        # odoo-nix's standards tools: the Python package, and the `odoo-nix`
        # command (the package behind a wrapper).
        odoo-nix-tools = odooNixTools pkgs pkgs.python3;
        odoo-nix = odooNixCli pkgs;
        # The engine's committed, for the pr-policy workflows (odoo-nix's own and
        # odoo-pr-policy.yml): built from the locked engine, never by evaluating a
        # project's flake (DESIGN.md §6.4).
        inherit (pkgs) committed;
        default = odoo-init;
      });

      apps = forAllSystems (
        pkgs:
        let
          program = "${odooInit pkgs}/bin/odoo-init";
          app = {
            type = "app";
            inherit program;
            meta.description = "Scaffold a new odoo-nix project (Odoo OCB + OCA)";
          };
          relockOdooLs = import ./tests/relock-odoo-ls.nix {
            inherit pkgs;
            src = inputs.odoo-ls-src;
          };
        in
        {
          default = app;
          odoo-init = app;
          # `nix run github:Avunu/odoo-nix#odoo-nix -- <command>`: the standards
          # tools (sync, profile, config, …) without the dev shell.
          odoo-nix = {
            type = "app";
            program = pkgs.lib.getExe (odooNixCli pkgs);
            meta.description = "odoo-nix's standards tools: managed files, profiles and configuration";
          };
          # `nix run github:Avunu/odoo-nix#bootstrap -- ROOT`: a fresh clone's
          # submodules, before its flake is evaluated (a project's .envrc).
          bootstrap = {
            type = "app";
            program = pkgs.lib.getExe (shellTools pkgs).bootstrap;
            meta.description = "Check out a fresh clone's submodules before Nix evaluates the project's flake";
          };
          # `nix run github:Avunu/odoo-nix#repair`, from a project: its submodules,
          # settled, when Nix cannot read its flake. Here and not in the project's
          # flake, which Nix cannot evaluate in that state.
          repair = {
            type = "app";
            program = pkgs.lib.getExe (shellTools pkgs).repair;
            meta.description = "Settle a project's submodules so that Nix can read its flake";
          };
          # `nix run github:Avunu/odoo-nix/<rev>#sources -- enter --treeless odoo ROOT`:
          # the dev shell's submodule checkout, outside it.
          sources = {
            type = "app";
            program = pkgs.lib.getExe (shellTools pkgs).sources;
            meta.description = "Check out a project's submodules as shell entry does (odoo-nix-sources)";
          };
          # `nix run .#relock-fixtures [-- --upgrade]`: regenerate
          # tests/fixtures/*/uv.lock against the pinned OCB inputs (needs
          # network; never runs in a check). odoo-nix's own fixtures; a project
          # re-locks with `odoo project relock`, or its own `nix run .#relock`
          # (the flake module's, lib/relock.nix).
          relock-fixtures = {
            type = "app";
            program = "${relockFixtures pkgs}/bin/odoo-nix-relock-fixtures";
            meta.description = "Re-lock the test fixtures against the pinned OCB inputs";
          };
          # `nix run .#relock-standards-fixtures`: rewrite
          # tests/fixtures/standards-locks/ (each standards fixture under each
          # profile with tools, 18.0) and odoo-nix-tools' shipped fixture data
          # (needs network; never runs in a check).
          relock-standards-fixtures = {
            type = "app";
            program = pkgs.lib.getExe (
              import ./tests/standards/relock-fixtures.nix {
                inherit pkgs;
                standardsCore = base.standards.package { inherit pkgs; };
              }
            );
            meta.description = "Re-lock the standards fixtures' tools (tools/uv.lock, pnpm-lock.yaml)";
          };
          # `nix run .#bump-base -- REV [COMMENT]`: move every nix-devops
          # pin (flake.lock, the standards-core URL, the .github/** actions and
          # workflows, the dev uv.lock) to one commit (needs network; never runs
          # in a check). checks.standards-core-pins compares them.
          bump-base = {
            type = "app";
            program = pkgs.lib.getExe (import ./lib/standards/bump-base.nix { inherit pkgs; });
            meta.description = "Move every nix-devops (standards-core) pin to one commit";
          };
          # `nix run .#standards-core-pins [-- --reachable URL]`: checks.standards-core-pins
          # on the work tree; with --reachable (check.yml), the pinned commit must also be
          # on URL's main or a v* tag (network).
          standards-core-pins = {
            type = "app";
            program = pkgs.lib.getExe (
              pkgs.writeShellApplication {
                name = "odoo-nix-standards-core-pins";
                runtimeInputs = [ pkgs.git ];
                text = ''
                  root="$(git rev-parse --show-toplevel)"
                  exec ${
                    pkgs.python3.withPackages (_: [ (base.standards.package { inherit pkgs; }) ])
                  }/bin/python -m standards_core.testing.pins --root "$root" --owner Avunu "$@"
                '';
              }
            );
            meta.description = "Check that every nix-devops (standards-core) pin names one commit";
          };
          # `nix run .#relock-odoo-ls`: regenerate lib/odoo-ls-Cargo.lock against
          # the pinned odoo-ls-src input, then lib/odoo-ls-git-hashes.nix from it
          # (needs network; never runs in a check).
          relock-odoo-ls = {
            type = "app";
            program = "${relockOdooLs}/bin/odoo-nix-relock-odoo-ls";
            meta.description = "Re-lock lib/odoo-ls-Cargo.lock against the pinned odoo-ls-src input, and regenerate its git hashes";
          };
        }
      );

      # `nix fmt`: the given files, or every file checks.nix-lint covers.
      formatter = forAllSystems (
        pkgs:
        pkgs.writeShellScriptBin "odoo-nix-fmt" ''
          if [ "$#" -gt 0 ]; then exec ${pkgs.lib.getExe pkgs.nixfmt-rs} "$@"; fi
          { ${nixFiles pkgs} } | ${pkgs.findutils}/bin/xargs -0 ${pkgs.lib.getExe pkgs.nixfmt-rs}
        ''
      );

      # For working on odoo-nix itself (consumers get devenv shells from the
      # flake-parts module). uv here is the same nixpkgs uv the scripts use, so
      # the lock revision it writes is the one the pinned uv2nix reads.
      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          packages = [
            pkgs.uv
            pkgs.nixfmt-rs
            pkgs.statix
            pkgs.deadnix
            pkgs.python3
            pkgs.jq
            (relockFixtures pkgs)
          ];
          OCB_18 = "${inputs.ocb-18}";
          OCB_19 = "${inputs.ocb-19}";
          OCB_20 = "${inputs.ocb-20}";
          shellHook = ''
            echo "odoo-nix dev shell: ocb-18 -> $OCB_18"
            echo "                    ocb-19 -> $OCB_19"
            echo "                    ocb-20 -> $OCB_20"
            echo "  nix flake check -L        run everything (needs KVM for the VM tests)"
            echo "  nix fmt                   format the Nix files (checks.nix-lint enforces it)"
            echo "  odoo-nix-relock-fixtures  re-lock tests/fixtures/*/uv.lock"
          '';
        };
      });
    };
}
