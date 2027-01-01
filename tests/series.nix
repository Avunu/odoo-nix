# Everything odoo-nix asserts about ONE Odoo series, built for real from the
# pinned OCB input with the library code consumers use -- the same calls
# modules/devenv.nix makes, without the flake-parts module in between.
#
# The workspace is tests/fixtures/<series>: a committed, consumer-shaped uv
# project (pyproject.toml + uv.lock; no `odoo/`, that is `coreSource`) plus one
# custom addon whose Odoo tests are what odoo-test-<major> runs.
#
# Returns:
#   eval  -- { name = { expected; actual; }; } for lib.checks.mk's `eval`
#   all   -- derivations that run on every system (no Odoo process)
#   linux -- derivations that run Odoo or a VM
{
  pkgs,
  lib,
  inputs,
  series,
  ocb,
  python,
  scriptCheck,
  nixosTest,
}:
let
  major = lib.versions.major series;
  is19 = lib.versionAtLeast series "19.0";
  workspaceRoot = ./fixtures + "/${series}";
  projectName = "odoo-nix-fixture-${major}";
  fixtureAddon = "odoo_nix_fixture";
  # Deliberately not the devguard's default mail port (1025): the fixture test
  # asserts the value came from the Nix-baked settings, not the package defaults.
  mailcatchPort = 2525;
  presets = builtins.fromJSON (builtins.readFile ../lib/odoo-presets.json);

  layout = {
    coreSrc = "odoo";
    externalDir = "modules";
    customDir = "custom";
    extraAddons = [ ];
  };

  buildDeps = import ../lib/build-deps.nix {
    inherit pkgs;
    base = inputs.nix-devops.lib;
  };

  # The dev guard rails, as a project would bake them: only the test env gets
  # them (lib/python.nix); odooPythonEnv -- what builtOdoo runs -- must not.
  devguard = import ../lib/devguard.nix {
    inherit pkgs;
    base = inputs.nix-devops.lib;
    settings.guards.mail.port = mailcatchPort;
  };

  # journald-native log lines: every env gets them, odooPythonEnv included.
  journald = import ../lib/journald.nix {
    inherit pkgs;
    base = inputs.nix-devops.lib;
  };
  # The autoreload watcher's filter: the dev and test environments only. Passed
  # here so the production assertions below can show it is left out.
  devwatch = import ../lib/devwatch.nix {
    inherit pkgs;
    base = inputs.nix-devops.lib;
  };

  pythonEnvs = import ../lib/python.nix {
    inherit
      pkgs
      lib
      python
      workspaceRoot
      projectName
      devguard
      journald
      devwatch
      ;
    pythonLib = inputs.nix-devops.lib.python;
    coreSource = ocb;
    # The package fixes (nix-devops's lib.python.overrides) are
    # lib/python.nix's own, so the fixture env is built the way a consumer's is.
    inherit (inputs) pyproject-nix pyproject-build-systems uv2nix;
  };

  builtOdoo = import ../lib/odoo.nix {
    inherit
      pkgs
      lib
      workspaceRoot
      layout
      projectName
      ;
    odooSeries = series;
    coreSource = ocb;
    inherit (pythonEnvs) odooPythonEnv;
  };

  # An Enterprise source tree can come without odoo-bin: OCB without it, which
  # builtOdoo then runs as `python -m odoo` (lib/raw-odoo.nix).
  builtOdooNoOdooBin = import ../lib/odoo.nix {
    inherit
      pkgs
      lib
      workspaceRoot
      layout
      ;
    projectName = "${projectName}-no-odoo-bin";
    odooSeries = series;
    coreSource = pkgs.runCommandLocal "ocb-${major}-no-odoo-bin" { } ''
      mkdir $out
      for entry in ${ocb}/*; do
        [ "$(basename "$entry")" = odoo-bin ] || ln -s "$entry" $out/
      done
    '';
    inherit (pythonEnvs) odooPythonEnv;
  };

  # The `odoo` CLI, production-shaped (no workspace scripts -- this fixture
  # is not a git checkout): exercises the same wrapper NixOS/containers get.
  mkCli =
    name: tree:
    import ../lib/cli.nix {
      inherit pkgs lib name;
      inherit python;
      rawOdooBin = "${tree}/bin/odoo";
      mirrorTree = tree;
      targetPythonEnv = pythonEnvs.odooPythonEnv;
      cliScripts = null;
      base = inputs.nix-devops.lib;
    };
  odooCli = mkCli "${projectName}-cli" builtOdoo;

  # addons_path for the sandboxed runs: the assembled package's roots, the
  # dev shell's shape re-rooted on the store copy.
  addons = import ../lib/addons.nix {
    inherit lib workspaceRoot layout;
    coreSource = ocb;
  };

  # One odoo.conf per assembled tree: addons_path points into it, so a
  # migration check needs a conf for each build it runs.
  mkConf =
    tree:
    (import ../lib/odoo-ini.nix { inherit pkgs lib; }).generate "odoo.conf" {
      # No db_host/db_password: unix socket, no password (the run passes
      # --db_host=$PGHOST anyway).
      options = {
        addons_path = addons.addonsPathFor "${tree}";
        db_port = 5432;
        db_user = "odoo";
        # Relative to CWD, which is the build directory a check runs in.
        data_dir = "./odoo-data";
        admin_passwd = "admin";
        http_interface = "127.0.0.1";
        http_port = 18069;
        gevent_port = 18072;
        workers = 0;
        log_level = "test";
        log_db_level = "warning";
        without_demo = true;
        # Mirrors devenv.nix: setting the key replaces Odoo's default set,
        # and 19.0's default includes `rpc`.
        server_wide_modules = [
          "base"
        ]
        ++ lib.optional is19 "rpc"
        ++ [ "web" ];
      };
    };
  conf = mkConf builtOdoo;

  # Later builds of the same project for the migration checks: the fixture
  # addon at 1.0.1 (a new field + a post-migrate script) and 1.0.2 (a
  # migration that commits a change and then fails). Only custom/ differs --
  # same OCB, same Python env -- so each is a cheap assembly plus its own
  # production-shaped CLI, whose store path is the build identity the
  # migration records.
  mkBuild =
    version:
    let
      tree = import ../lib/odoo.nix {
        inherit pkgs lib layout;
        workspaceRoot = ./fixtures/migrate + "/${version}";
        projectName = "${projectName}-${version}";
        odooSeries = series;
        coreSource = ocb;
        inherit (pythonEnvs) odooPythonEnv;
      };
    in
    {
      inherit tree;
      conf = mkConf tree;
      cli = mkCli "${projectName}-${version}-cli" tree;
    };
  v2 = mkBuild "v2";
  v3 = mkBuild "v3";

  # In-sandbox PostgreSQL: postgresqlTestHook runs initdb + pg_ctl as the build
  # user on a unix socket under $NIX_BUILD_TOP/run/postgresql with TCP off, and
  # exports PGHOST/PGUSER/PGDATABASE. Odoo hands db_host to psycopg2 verbatim
  # and libpq treats a `/`-prefixed host as a socket directory.
  pgOn = package: {
    tools = [
      package
      pkgs.postgresqlTestHook
    ];
    env = {
      PGUSER = "odoo";
      PGDATABASE = "odoo_${major}";
      # CREATEDB as in the dev shell; SUPERUSER so a module pre_init_hook could
      # CREATE EXTENSION (base_geoengine-style) if a future fixture needs it.
      postgresqlTestUserOptions = "LOGIN SUPERUSER CREATEDB";
    };
  };
  # The hook attaches to the check phase, which a script check does not have,
  # so the script runs the phase's hooks itself.
  pgCheck = pgCheckOn pkgs.postgresql_16;
  pgCheckOn =
    package: name: text:
    scriptCheck name (pgOn package) ''
      runHook preCheck
      ${text}
      runHook postCheck
    '';

  odooArgs = ''-c ${conf} -d "$PGDATABASE" --db_host="$PGHOST" --db_user="$PGUSER" --stop-after-init'';

  # Belt and braces over the exit code: Odoo logs test failures at ERROR, and
  # docutils' manifest-description noise looks like `(ERROR/3)`, not ` ERROR `.
  noErrors = ''
    if grep -E ' (ERROR|CRITICAL) |FAIL(ED)?:' odoo.log; then
      echo "odoo-nix: errors in the Odoo log above" >&2
      exit 1
    fi
  '';

  # `odoo-nix gate test`'s Odoo half (py/odoo_nix_tools/DESIGN.md §6.1.2),
  # for odoo-test-ci-18: the dev shell's raw odoo-bin (lib/raw-odoo.nix with
  # its coverage hook) over OCB and the test env, run from a copy of the
  # workspace at $REPO_ROOT, with the CLI around it.
  measuredRawOdoo = pkgs.writeShellScript "odoo-nix-measured-odoo-bin" ''
    set -euo pipefail
    cd "$REPO_ROOT"
    tree=${ocb}
    ${import ../lib/raw-odoo.nix {
      inherit pkgs;
      python = "${pythonEnvs.testPythonEnv}/bin/python";
      inherit (python.pkgs) coverage;
    }}
  '';
  measuredCli = import ../lib/cli.nix {
    inherit pkgs lib python;
    name = "${projectName}-measured-cli";
    rawOdooBin = measuredRawOdoo;
    targetPythonEnv = pythonEnvs.testPythonEnv;
    base = inputs.nix-devops.lib;
  };
  # addons_path into the workspace copy: /ROOT becomes its path at run time.
  workspaceConf = mkConf "/ROOT";
  # checklog-odoo (ACSONE), which the gate runs over the test log; not in
  # nixpkgs. The standards' tools lock (tools/uv.lock) pins it once a
  # repository opts in.
  checklogOdoo = pkgs.python3.pkgs.buildPythonApplication {
    pname = "checklog-odoo";
    version = "1.0";
    format = "wheel";
    src = pkgs.fetchurl {
      url = "https://files.pythonhosted.org/packages/py3/c/checklog-odoo/checklog_odoo-1.0-py3-none-any.whl";
      hash = "sha256-OPjSYU6CF9ZQt2pNB0UfYaEZkKPvGJD+YwYROidfmzs=";
    };
    dependencies = [ pkgs.python3.pkgs.click ];
    meta.mainProgram = "checklog-odoo";
  };
  # What the `tests` module writes (DESIGN.md §3.1): the coverage tables of
  # tools/pyproject.toml, and the series' checklog-odoo.cfg.
  toolsPyproject = pkgs.writeText "tools-pyproject.toml" ''
    [project]
    name = "${projectName}-tools"
    version = "0"
    requires-python = "${presets.${series}.requiresPython}"

    [tool.uv]
    package = false

    [tool.coverage.run]
    source = ["custom"]
    branch = true
    parallel = true
    data_file = ".odoo-nix/coverage/.coverage"
    omit = [".odoo-nix/*", "*/tests/*", "*/migrations/*", "*/upgrades/*", "*/__manifest__.py"]

    [tool.coverage.report]
    show_missing = true
    skip_covered = true
  '';
  seriesData = lib.importJSON ../py/odoo_nix_tools/odoo_nix_tools/data/series/${series}.json;
  checklogCfg = pkgs.writeText "checklog-odoo.cfg" seriesData.reference_files."checklog-odoo.cfg";

  # `odoo test --all --fresh-db --coverage --log`, as `odoo-nix gate test`
  # runs it, then checklog-odoo over the log (DESIGN.md §6.1.2). The
  # coverage data lands where COVERAGE_FILE says and measures only the
  # addons root: `source = ["custom"]` in tools/pyproject.toml resolves
  # against the directory Odoo runs from, the repository root, not the
  # rcfile's. --all leaves out the [[tool.odoo-nix.untested]] addon, the
  # fresh database goes afterwards, `--parallel` and `--only` run the tests
  # they should, and a planted `_logger.warning` (a last run, its database
  # kept) makes checklog fail.
  odooTestCi = pgCheck "odoo-test-ci-${major}" ''
    export HOME="$TMPDIR"
    cp -r ${workspaceRoot} ws
    chmod -R u+w ws
    cd ws
    export REPO_ROOT="$PWD"
    sed "s|/ROOT|$PWD|" ${workspaceConf} > odoo.conf
    # The dev shell pins its dbName and sets no dbfilter: through 19.0 that
    # narrows exp_drop's list_dbs() to odoo_dev, so the run must unpin it to
    # drop its own database.
    sed -i '/^\[options\]/a db_name = odoo_dev' odoo.conf
    grep -qx 'db_name = odoo_dev' odoo.conf
    mkdir tools
    cp ${toolsPyproject} tools/pyproject.toml
    cp ${checklogCfg} checklog-odoo.cfg
    # Code under the addons root that runs on import, so it is measured.
    cat > custom/${fixtureAddon}/probe.py <<'PY'
    import logging

    _logger = logging.getLogger(__name__)


    def answer():
        return 42


    ANSWER = answer()
    PY
    echo 'from . import probe' >> custom/${fixtureAddon}/__init__.py
    # An installable addon --all must leave out.
    mkdir custom/odoo_nix_untested
    echo '{"name": "untested", "depends": ["base"], "license": "LGPL-3"}' \
      > custom/odoo_nix_untested/__manifest__.py
    cat >> pyproject.toml <<'TOML'

    [tool.odoo-nix]
    untested = [{ addon = "odoo_nix_untested", reason = "planted: --all leaves it out" }]
    TOML
    # No browser in the sandbox; the tours are the fixture's own business.
    export ODOO_NIX_TEST_ALLOW_SKIP=1
    odoo() { ${measuredCli}/bin/odoo -c odoo.conf --db-host "$PGHOST" --db-user "$PGUSER" "$@"; }
    test_dbs() { psql -d "$PGDATABASE" -tAc "select datname from pg_database where datname like 'odoo_nix_test_%'"; }

    odoo test --all --fresh-db --coverage tools/pyproject.toml --log .odoo-nix/test/odoo.log | tee cli.log
    grep -q "==> Testing ${fixtureAddon} on 'odoo_nix_test_" cli.log
    grep -q "dropped the test database 'odoo_nix_test_" cli.log
    test -z "$(test_dbs)"
    # The log has Odoo's whole output: the fixture's tests ran and passed.
    cd .odoo-nix/test
    ${noErrors}
    cd ../..
    grep -E '${fixtureAddon}: [1-9][0-9]* tests' .odoo-nix/test/odoo.log
    grep -E ' 0 failed, 0 error\(s\) of [1-9][0-9]* tests' .odoo-nix/test/odoo.log

    # Parallel data files beside COVERAGE_FILE's default, every measured
    # file under the addons root, the probe among them.
    ls .odoo-nix/coverage/.coverage.*
    export COVERAGE_FILE="$PWD/.odoo-nix/coverage/.coverage"
    cov() { ${python.pkgs.coverage}/bin/coverage "$@" --rcfile=tools/pyproject.toml; }
    cov combine
    cov json -o coverage.json
    cov report | tee report.txt
    ${pkgs.python3.interpreter} - <<'PY'
    import json
    files = json.load(open("coverage.json"))["files"]
    assert files, "no file measured"
    outside = [f for f in files if not f.startswith("custom/")]
    assert not outside, f"measured outside the addons root: {outside}"
    probe = files.get("custom/${fixtureAddon}/probe.py")
    assert probe and probe["summary"]["covered_lines"] > 0, sorted(files)
    PY

    # Two runs side by side (tests.parallel): each test once, in one of them, and both
    # databases gone. Then one class of it alone (tests.changed-only).
    started() { grep -oE ': Starting [A-Za-z]+\.test_[a-z_]+' "$1" | sort; }
    odoo test --all --fresh-db --parallel 2 --log parallel.log | tee cli-parallel.log
    grep -q "^\[1/2\] ==> passed" cli-parallel.log
    grep -q "^\[2/2\] ==> passed" cli-parallel.log
    test -z "$(test_dbs)"
    test -n "$(started parallel.log)"
    diff <(started .odoo-nix/test/odoo.log) <(started parallel.log)
    ${lib.getExe checklogOdoo} parallel.log
    odoo test --all --fresh-db --only ${fixtureAddon}:TestOrm --log only.log
    diff <(started .odoo-nix/test/odoo.log | grep TestOrm) <(started only.log)

    # checklog-odoo, with the series' ignore list: the clean log passes...
    ${lib.getExe checklogOdoo} .odoo-nix/test/odoo.log

    # ...and one with a planted warning does not.
    echo '_logger.warning("odoo-nix: a planted warning")' >> custom/${fixtureAddon}/probe.py
    odoo test --all --fresh-db --keep-db --log planted.log | tee cli2.log
    grep -q "kept the test database 'odoo_nix_test_" cli2.log
    db="$(test_dbs)"
    test -n "$db"
    psql -d "$db" -tAc "select state from ir_module_module where name = '${fixtureAddon}'" | grep -qx installed
    test "$(psql -d "$db" -tAc "select state from ir_module_module where name = 'odoo_nix_untested'")" = uninstalled
    if ${lib.getExe checklogOdoo} planted.log > checklog.out 2>&1; then
      cat checklog.out
      echo "odoo-nix: checklog-odoo passed a log with a planted warning" >&2
      exit 1
    fi
    cat checklog.out
    grep -q 'odoo-nix: a planted warning' checklog.out
  '';

  installed = mod: ''
    psql -d "$PGDATABASE" -tAc "select state from ir_module_module where name = '${mod}'" | grep -qx installed \
      || { echo "odoo-nix: module ${mod} is not installed in $PGDATABASE" >&2; exit 1; }
  '';
in
{
  inherit builtOdoo pythonEnvs conf;

  eval = {
    # The fixture's requires-python is the presets' for this series.
    fixture-requires-python = {
      expected = presets.${series}.requiresPython;
      actual = pythonEnvs.rootPyproject.project."requires-python";
    };
    # passthru.addonsPath contract: absolute core roots from coreSource, then
    # the workspace-relative components against the given root. `/ROOT` rather
    # than "${builtOdoo}" so this stays a pure eval check (no string context
    # that would pull the package -- and its odoo wheel -- into the build).
    built-odoo-addons-path = {
      expected = "${ocb}/odoo/addons,${ocb}/addons,/ROOT/custom";
      actual = builtOdoo.passthru.addonsPath "/ROOT";
    };
    built-odoo-version = {
      expected = series;
      actual = builtOdoo.passthru.odooVersion;
    };
    # uv.lock covers every dependency pyproject.toml declares (the audit
    # every virtualenv goes through; tests/lock-audit.nix has a stale one).
    lock-audit = {
      expected = [ ];
      actual = pythonEnvs.lockAudit.missing;
    };
  };

  all = {
    # uv.lock was locked against *this* pin: same series, same install_requires.
    lock-fresh =
      scriptCheck "lock-fresh-${major}"
        {
          tools = [ (pkgs.python3.withPackages (ps: [ ps.setuptools ])) ];
        }
        ''
          python3 ${./lock_fresh.py} ${workspaceRoot + "/uv.lock"} ${ocb} ${series}
        '';

    # The managed [tool.uv.extra-build-dependencies] block is what
    # odoo-nix-build-deps derives from this uv.lock (`nix run .#relock-fixtures` keeps
    # it so).
    build-deps = scriptCheck "build-deps-${major}" { } ''
      ${lib.getExe buildDeps} check ${workspaceRoot + "/pyproject.toml"} ${workspaceRoot + "/uv.lock"}
    '';
  };

  linux = {
    # The deployable artifact assembles, its wrapper runs the real interpreter,
    # and it is the production env (no editable installs, no dev group).
    built-odoo = scriptCheck "built-odoo-${major}" { } ''
      test -x ${builtOdoo}/odoo/odoo-bin
      test -f ${builtOdoo}/custom/${fixtureAddon}/__manifest__.py
      grep -q '${pythonEnvs.odooPythonEnv}/bin/python' ${builtOdoo}/bin/odoo
      ${builtOdoo}/bin/odoo --version | tee version.txt
      grep -qx 'Odoo Server ${series}' version.txt
      # The websocket worker is a separate `odoo-bin gevent` process that only
      # a multi-worker server spawns. Every other check here runs workers = 0,
      # as does the dev shell, so this is the one place its import path --
      # odoo/__init__.py's argv[1] == 'gevent' branch, gevent.monkey.patch_all()
      # before anything else is imported -- is exercised. A consumer's lock
      # once carried gevent 22.10.2 (Odoo's own 3.11 pin), which imports
      # pkg_resources, and setuptools 82, which no longer ships it: the dev
      # shell was fine and production crash-looped.
      ${builtOdoo}/bin/odoo gevent --version | tee gevent-version.txt
      grep -qx 'Odoo Server ${series}' gevent-version.txt
      # python-magic finds libmagic with no LD_LIBRARY_PATH -- this sandbox
      # has none, and neither has services.odoo-nix. Only the dev shell sets
      # one, which is how it once worked there and nowhere else.
      ${pythonEnvs.odooPythonEnv}/bin/python -c \
        'import magic; t = magic.from_buffer(b"%PDF-1.4\n", mime=True); assert t == "application/pdf", t'
    '';

    # The same, from a tree without odoo-bin: Odoo's own entry point, the
    # websocket worker's too, and the tree's odoo package.
    built-odoo-no-odoo-bin = scriptCheck "built-odoo-no-odoo-bin-${major}" { } ''
      test ! -e ${builtOdooNoOdooBin}/odoo/odoo-bin
      ${builtOdooNoOdooBin}/bin/odoo --version | tee version.txt
      grep -qx 'Odoo Server ${series}' version.txt
      ${builtOdooNoOdooBin}/bin/odoo gevent --version | tee gevent-version.txt
      grep -qx 'Odoo Server ${series}' gevent-version.txt
      ${builtOdooNoOdooBin}/bin/odoo --help | tee help.txt
      grep -q 'odoo-bin' help.txt
      # The tree's odoo, not the wheel's: the environment carries an odoo
      # wheel of the same version. `shell` with no database runs stdin.
      echo 'print(odoo.release.__file__)' \
        | ${builtOdooNoOdooBin}/bin/odoo shell --no-http | tee release.txt
      grep -qx '${builtOdooNoOdooBin}/odoo/odoo/release.py' release.txt
    '';

    # `-i base` through the production wrapper. `web` is auto_install with
    # base and lives under <ocb>/addons, so its presence proves the second
    # core root. This is the production wrapper and the production env, so the
    # dev guard rails must be absent from it: no odoo_devguard on disk, no
    # banner in the log. The journald graft is there (inert: stderr is not
    # the journal here, so Odoo's own format and the checks above stand).
    odoo-init = pgCheck "odoo-init-${major}" ''
      ${builtOdoo}/bin/odoo ${odooArgs} -i base 2>&1 | tee odoo.log
      ${noErrors}
      ${installed "base"}
      ${installed "web"}
      if grep -q 'odoo_devguard' odoo.log; then
        echo "the production environment ran the dev guard rails" >&2
        exit 1
      fi
      test ! -e ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/odoo_devguard
      test ! -e ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/zzz-odoo-devguard.pth
      # The watcher filter is dev only, like the guard rails.
      test ! -e ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/odoo_devwatch
      test ! -e ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/zzz-odoo-devwatch.pth
      test -e ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/odoo_journald/_journald.py
      grep -qxF 'import odoo_journald; odoo_journald.install()' \
        ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/zzz-odoo-journald.pth
      # The socket graft too, inert without ODOO_NIX_*_SOCKET (service-<major>
      # serves on TCP with it in place; socket-<major> on sockets).
      test -e ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/odoo_socket/_hook.py
      grep -qxF 'import odoo_socket; odoo_socket.install()' \
        ${pythonEnvs.odooPythonEnv}/${python.sitePackages}/zzz-odoo-socket.pth
    '';

    # The fixture addon's Odoo tests, with the test env (prod wheels + dev
    # group). Odoo reports a skipped test exactly like a passed one, so the
    # stats line must show the module's tests actually ran.
    odoo-test = pgCheck "odoo-test-${major}" ''
      ${pythonEnvs.testPythonEnv}/bin/python ${builtOdoo}/odoo/odoo-bin ${odooArgs} \
        -i ${fixtureAddon} --test-enable --test-tags /${fixtureAddon} 2>&1 | tee odoo.log
      ${noErrors}
      grep -E '${fixtureAddon}: [1-9][0-9]* tests' odoo.log
      grep -E ' 0 failed, 0 error\(s\) of [1-9][0-9]* tests' odoo.log
      grep -q 'odoo_devguard\[mail\] ACTIVE -- ALL outgoing email is redirected to 127.0.0.1:${toString mailcatchPort}' odoo.log
      ${installed fixtureAddon}
    '';

    # The `odoo` CLI end to end: passthrough (--help/--version), then a full
    # db lifecycle (provision a fresh database -- the create-if-missing path
    # `Registry.new()` itself does not cover -- migrate, backup, drop,
    # restore) against a *different* database than the one `pg`/PGDATABASE
    # pre-creates, exercising --db-host/--db-user the same way odooArgs does
    # for the raw odoo-bin checks above.
    cli-lifecycle = pgCheck "cli-lifecycle-${major}" ''
      DBFLAGS="--db-host $PGHOST --db-user $PGUSER"
      CLIDB="odoo_nix_cli_${major}"

      ${odooCli}/bin/odoo --help | grep -q "Commands:"
      ${odooCli}/bin/odoo db --help | grep -q migrate
      ${odooCli}/bin/odoo --version | tee version.txt
      grep -qx 'Odoo Server ${series}' version.txt

      # New database: provision creates it (base only -- no modules.txt at
      # this cwd) since Registry.new() itself assumes the database exists.
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db provision "$CLIDB" 2>&1 | tee provision.log
      refute grep -qE ' (ERROR|CRITICAL) ' provision.log
      grep -q "provisioned '$CLIDB'" provision.log
      psql -d "$CLIDB" -tAc "select state from ir_module_module where name = 'base'" | grep -qx installed

      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db list | grep -q "$CLIDB"

      # Idempotent re-run: provision on an existing database migrates
      # instead of reinstalling -- and since provisioning recorded the
      # checksum baseline and nothing changed since, that migration has
      # nothing to update. (cli-migrate covers the runs that do.)
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db provision "$CLIDB" --no-backup 2>&1 | tee reprovision.log
      refute grep -qE ' (ERROR|CRITICAL) ' reprovision.log
      grep -q 'already exists' reprovision.log
      grep -q 'up to date' reprovision.log

      # Backup, drop, restore.
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db backup "$CLIDB" --path ./backups 2>&1 | tee backup.log
      grep -q "$CLIDB →" backup.log
      BACKUP_FILE=$(ls ./backups/*.zip | head -n1)
      test -n "$BACKUP_FILE"

      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db drop "$CLIDB" --yes
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db list > after-drop.log
      refute grep -q "$CLIDB" after-drop.log

      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db restore "$CLIDB" "$BACKUP_FILE" 2>&1 | tee restore.log
      grep -q "restored '$CLIDB'" restore.log
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db list | grep -q "$CLIDB"
      psql -d "$CLIDB" -tAc "select state from ir_module_module where name = 'base'" | grep -qx installed
    '';

    # `odoo db fork` and `odoo db sanitize`, on PostgreSQL 18 (what fork clones
    # with) and a database with a few applications. The
    # fork leaves its source alone and shares its filestore; sanitize refuses a
    # database that is not neutralized, leaves one as it was when a kept column
    # holds a real value, and otherwise lets nothing of
    # tests/sanitize-plant.sql into a dump. Odoo then updates the result.
    cli-sanitize = pgCheckOn pkgs.postgresql_18 "cli-sanitize-${major}" ''
      odoo() { ${odooCli}/bin/odoo -c ${conf} --db-host "$PGHOST" --db-user "$PGUSER" "$@"; }
      SRC=odoo_nix_san_${major}
      q() { psql -v ON_ERROR_STOP=1 -d "$1" -tAc "$2"; }

      printf '%s\n' ${fixtureAddon} contacts crm sale_management > modules.txt
      odoo db provision "$SRC" --no-backup 2>&1 | tail -n 3
      psql -q -d "$SRC" -f ${./sanitize-plant.sql}

      # Fork: a name from a branch, the same data, its own uuid, linked files.
      echo here > odoo-data/filestore/$SRC/probe
      odoo db fork feat/some-thing --from "$SRC" | tee fork.log
      grep -Eq "(forked|copied .*) '$SRC' → 'feat-some-thing'" fork.log
      FORK=feat-some-thing
      partners() { q "$1" "select md5(string_agg(name || coalesce(email, 'none'), ',' order by id)) from res_partner"; }
      test "$(partners "$SRC")" = "$(partners $FORK)"
      uuid() { q "$1" "select value from ir_config_parameter where key = 'database.uuid'"; }
      test "$(uuid "$SRC")" != "$(uuid $FORK)"
      test odoo-data/filestore/$FORK/probe -ef odoo-data/filestore/$SRC/probe
      if odoo db fork feat/some-thing --from "$SRC" 2> again.log; then exit 1; fi
      grep -q 'already exists' again.log

      # Not neutralized: refused, and nothing touched.
      before=$(partners $FORK)
      if odoo db sanitize $FORK --yes 2> refused.log; then exit 1; fi
      grep -q 'not neutralized' refused.log
      test "$before" = "$(partners $FORK)"
      raw() { ${builtOdoo}/bin/odoo "$@" -c ${conf} --db_host="$PGHOST" --db_user="$PGUSER"; }
      raw neutralize -d $FORK

      # The plan names what each column gets, and changes nothing.
      odoo db sanitize $FORK --plan > plan.log
      grep -qxP 'name\tres_partner.name' plan.log
      grep -qxP 'keep\tx_plant.kept' plan.log
      grep -qxP 'blank\tx_plant.required' plan.log
      grep -qxP 'clear\tx_plant.birthdate' plan.log
      grep -qxP 'empty\tmail_message' plan.log
      test "$before" = "$(partners $FORK)"

      # A real name in a column the rules keep: rolled back, and not quoted.
      q $FORK "update x_plant set kept = 'ask ezekiel  canarystolz'"
      if odoo db sanitize $FORK --yes 2> leak.log; then exit 1; fi
      cat leak.log
      grep -q 'x_plant.kept: name or address (1 row(s), first id 1)' leak.log
      refute grep -qi canary leak.log
      test "$before" = "$(partners $FORK)"
      q $FORK "update x_plant set kept = 'a setting'"

      odoo db sanitize $FORK --yes
      # Atlantic/Canary is a time zone, one of res.partner's selections.
      pg_dump $FORK | grep -vi atlantic/canary > after.sql
      pg_dump "$SRC" > before.sql
      hex=$(printf CANARY | od -An -tx1 | tr -d ' \n')
      grep -qi "canary\|$hex" before.sql
      refute grep -nEi "canary|$hex|CNRY|CNY-4|naomi|768-4431|40\.0431234|1961-02-03" after.sql
      test ! -e odoo-data/filestore/$FORK
      test -e odoo-data/filestore/$SRC/probe
      # Kept, consistent, and marked as what it is.
      test "$(q $FORK "select kept, required, day, amount from x_plant")" = 'a setting|x plant 1|2026-05-06|123.45'
      test "$(q $FORK "select count(*) from res_partner p join x_plant x on x.customer = p.name")" = 2
      # A name's parts agree with the whole, and a code keeps its shape.
      test "$(q $FORK "select count(*) from x_plant_names where both_names = first_name || ' ' || last_name and code ~ '^[A-Z]{3}-[0-9]{2}-[12]\$'")" = 2
      test "$(q $FORK "select count(distinct last_name) from x_plant_names")" = 1
      test "$(q $FORK "select value from ir_config_parameter where key = 'x.flag'")" = True
      test "$(q $FORK "select count(*) from ir_config_parameter where key = 'auth_totp.policy'")" = 0
      test "$(q $FORK "select count(*) from res_users where login = 'admin' and password like '\$pbkdf2-sha512\$%'")" = 1
      # The source is as it was.
      test "$before" = "$(partners "$SRC")"

      # It is still a database Odoo takes: the password works, and an update runs.
      cat > login.py <<'PY'
      from odoo.exceptions import AccessDenied
      user = env.ref("base.user_admin").with_user(env.ref("base.user_admin"))
      try:
          user._check_credentials({"type": "password", "login": "admin", "password": "admin"}, {"interactive": False})
          print("SIGNED IN")
      except AccessDenied:
          print("DENIED")
      PY
      raw shell -d $FORK --no-http < login.py 2>&1 | tee login.log
      grep -q 'SIGNED IN' login.log
      raw server -d $FORK --stop-after-init -u base,sale_management 2>&1 | tee odoo.log | tail -n 3
      ${noErrors}
    '';

    # `odoo db restore` with no backup file: the newest (or --at) backup from
    # the remote store -- here a directory laid out like the bucket
    # (<root>/<db>/<ts>.dump), the same code path the S3 store takes after
    # listing. The restore conventions shared with frappe-nix
    # (nix-devops docs/conventions.md, Restore): neutralized and migrated by
    # default, overwriting unless --no-force, --force a warned no-op,
    # --files/--attachments, refused without the devguard unless
    # restore.requireDevguard is off, and --at in ISO 8601 or odoo-nix's
    # naming.
    cli-remote-restore = pgCheck "cli-remote-restore-${major}" ''
      DBFLAGS="--db-host $PGHOST --db-user $PGUSER"
      SRCDB="odoo_nix_rsrc_${major}"
      DSTDB="odoo_nix_rdst_${major}"
      export ODOO_NIX_BACKUP_SOURCE="$PWD/bucket"
      odoo() { ${odooCli}/bin/odoo -c ${conf} $DBFLAGS "$@"; }
      fails() { # <log> <command...>: the command must fail
        local log="$1"; shift
        if "$@" >"$log" 2>&1; then echo "expected to fail: $*" >&2; cat "$log" >&2; exit 1; fi
      }
      # `! grep` is exempt from errexit, so it could never fail the check.
      lacks() { # <text> <log>
        if grep -q -- "$1" "$2"; then echo "$2 should not say: $1" >&2; exit 1; fi
      }
      neutralized() { psql -d "$DSTDB" -tAc "select count(*) from ir_mail_server where name = 'neutralization - disable emails'"; }

      odoo db provision "$SRCDB" 2>&1 | tee provision.log
      if grep -qE ' (ERROR|CRITICAL) ' provision.log; then exit 1; fi
      odoo db backup "$SRCDB" --format dump --path "$ODOO_NIX_BACKUP_SOURCE/$SRCDB" 2>&1 | tee backup.log

      odoo db restore "$DSTDB" --from "$SRCDB" --list | tee list.log
      grep -qE '^[0-9]{4}(_[0-9]{2}){5}\.dump ' list.log
      NAME="$(head -n1 list.log | cut -d' ' -f1)"

      # neutralized and migrated by default
      odoo db restore "$DSTDB" --from "$SRCDB" 2>&1 | tee restore.log
      grep -q "restored '$DSTDB'" restore.log
      grep -q "migrating '$DSTDB'" restore.log
      grep -q "$DSTDB: up to date" restore.log
      psql -d "$DSTDB" -tAc "select state from ir_module_module where name = 'base'" | grep -qx installed
      neutralized | grep -qx 1

      # --no-force refuses an existing database; without it, it is overwritten
      fails refuse.log odoo db restore "$DSTDB" --from "$SRCDB" --no-force
      grep -q -- '--no-force' refuse.log
      odoo db restore "$DSTDB" --from "$SRCDB" --no-neutralize --no-migrate 2>&1 | tee overwrite.log
      grep -q "dropping existing '$DSTDB'" overwrite.log
      grep -q "restored '$DSTDB'" overwrite.log
      lacks "migrating" overwrite.log
      neutralized | grep -qx 0

      # --force: a no-op through 1.x, a usage error that says so since 2.0.0
      fails force.log odoo db restore "$DSTDB" --from "$SRCDB" --force
      grep -q -- '--force was removed in odoo-nix 2.0.0' force.log
      lacks "dropping existing" force.log

      # restore.migrate = false reaches the CLI as ODOO_NIX_RESTORE_MIGRATE=0
      ODOO_NIX_RESTORE_MIGRATE=0 odoo db restore "$DSTDB" --from "$SRCDB" 2>&1 | tee nomigrate.log
      lacks "migrating" nomigrate.log

      # --files; --attachments, its name through 1.x, is a usage error that
      # names it. A directory store has nothing to mirror from, so --files
      # only reaches the storages step.
      odoo db restore "$DSTDB" --from "$SRCDB" --files 2>&1 | tee files.log
      grep -q "restored '$DSTDB'" files.log
      fails attachments.log odoo db restore "$DSTDB" --from "$SRCDB" --attachments
      grep -q -- '--attachments/--no-attachments is --files/--no-files since odoo-nix 2.0.0' attachments.log
      lacks "dropping existing" attachments.log

      # devguard.enable = false in a dev shell (ODOO_NIX_DEVGUARD=0) refuses to
      # restore a production database, unless explicitly overridden, or
      # restore.requireDevguard is off
      fails unguarded.log env ODOO_NIX_DEVGUARD=0 ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db restore "$DSTDB" --from "$SRCDB"
      grep -q 'devguard' unguarded.log
      grep -q 'requireDevguard' unguarded.log
      ODOO_NIX_DEVGUARD=0 ODOO_NIX_RESTORE_ALLOW_UNGUARDED=1 odoo db restore "$DSTDB" --from "$SRCDB" 2>&1 | tee override.log
      grep -q "restored '$DSTDB'" override.log
      ODOO_NIX_DEVGUARD=0 ODOO_NIX_RESTORE_REQUIRE_DEVGUARD=0 odoo db restore "$DSTDB" --from "$SRCDB" 2>&1 | tee notrequired.log
      grep -q "restored '$DSTDB'" notrequired.log

      # --at: ISO 8601 and odoo-nix's own naming, whole or a leading part
      ISO="$(sed -E 's/^([0-9]{4})_([0-9]{2})_([0-9]{2})_([0-9]{2})_([0-9]{2})_([0-9]{2}).*/\1-\2-\3T\4:\5:\6/' <<<"$NAME")"
      for at in "$ISO" "''${ISO%%T*}" "$NAME" "''${NAME:0:10}"; do
        odoo db restore "$DSTDB" --from "$SRCDB" --at "$at" --no-migrate 2>&1 | tee at-ok.log
        grep -q "backup: $NAME" at-ok.log
        grep -q "restored '$DSTDB'" at-ok.log
      done

      # a time nothing matches fails with a message, not a restore; so does
      # something that is not a time
      fails at.log odoo db restore "$DSTDB" --from "$SRCDB" --at 2001
      grep -q 'no backup matches --at 2001' at.log
      fails at-bad.log odoo db restore "$DSTDB" --from "$SRCDB" --at yesterday
      grep -q 'is not a point in time' at-bad.log

      # project restore takes the same flags: --no-force refuses there too
      fails project-refuse.log odoo project restore --restore "$DSTDB" "$ODOO_NIX_BACKUP_SOURCE/$SRCDB/$NAME" --no-force
      grep -q -- '--no-force' project-refuse.log
      odoo project restore --restore "$DSTDB" "$ODOO_NIX_BACKUP_SOURCE/$SRCDB/$NAME" --no-migrate 2>&1 | tee project.log
      grep -q "restored '$DSTDB'" project.log
    '';

    # `odoo db pull` against nix-devops's own service (lib.devData.server), with
    # a stub identity provider, browser and host (tests/dev_data_stub.py): signed
    # in, a member of the project's group gets a copy made for them, neutralized and
    # migrated, and another user nothing. An existing database survives everything
    # that fails.
    cli-db-pull = pgCheck "cli-db-pull-${major}" ''
      SRCDB="odoo_nix_psrc_${major}"
      DSTDB="odoo_nix_pdst_${major}"
      odoo() { ${odooCli}/bin/odoo -c ${conf} --db-host "$PGHOST" --db-user "$PGUSER" "$@"; }
      fails() { # <log> <command...>: the command must fail
        local log="$1"; shift
        if "$@" >"$log" 2>&1; then echo "expected to fail: $*" >&2; cat "$log" >&2; exit 1; fi
      }
      stub="${pkgs.python3.interpreter} -I ${./dev_data_stub.py}"

      odoo db provision "$SRCDB" --no-backup 2>&1 | tail -n 3
      psql -q -d "$SRCDB" -c "update res_partner set name = 'From the copy' where id = 1"
      ${pkgs.age}/bin/age-keygen -pq -o identity 2>/dev/null
      mkdir -p next store/acme
      put() { # <stamp> <file>: the next copy the host makes
        ${pkgs.age}/bin/age -r "$(${pkgs.age}/bin/age-keygen -y identity)" \
          -o "next/$1.$(stat -c %s "$2").$(sha256sum "$2" | cut -d' ' -f1).dump.age" "$2"
      }
      pg_dump -Fc "$SRCDB" > copy.dump
      put 20261229-072416 copy.dump

      echo dev-acme > groups
      echo secret > client-secret
      cat > server.json <<EOF
      {"listen_port": 8480, "url": "http://127.0.0.1:8480", "issuer": "http://127.0.0.1:8481",
       "client_id": "dev-data", "client_secret_file": "$PWD/client-secret", "identity_file": "$PWD/identity",
       "source": "$PWD/store", "s3": null, "rclone": "${lib.getExe pkgs.rclone}", "age": "${lib.getExe pkgs.age}",
       "make": "$PWD/make", "reuse_seconds": 0, "projects": {"acme": {"groups": ["dev-acme"]}}}
      EOF
      $stub serve 8481 groups > provider.log 2>&1 &
      provider=$!
      $stub make make next store > host.log 2>&1 &
      host=$!
      ${
        lib.getExe (inputs.nix-devops.lib.devData.server { inherit pkgs; })
      } server.json > server.log 2>&1 &
      server=$!
      trap 'kill $provider $host $server 2>/dev/null || true' EXIT
      for _ in $(seq 50); do grep -q ready server.log && test -S make && break; sleep 0.1; done
      export BROWSER="$stub browse %s"

      # Not set up: said, before anything else.
      fails unset.log odoo db pull "$DSTDB"
      grep -q 'odoo-nix.devData.url' unset.log
      export ODOO_NIX_DEV_DATA_URL=http://127.0.0.1:8480
      fails unnamed.log odoo db pull "$DSTDB"
      grep -q 'odoo-nix.devData.project' unnamed.log
      export ODOO_NIX_DEV_DATA_PROJECT=acme

      # Nobody has asked for one yet.
      odoo db pull --list > empty.log
      refute grep -qE '^[0-9]{8}-[0-9]{6}  ' empty.log
      fails none.log odoo db pull "$DSTDB" --at 2026-12-29
      grep -q 'there is no copy yet' none.log

      odoo db pull "$DSTDB" 2>&1 | tee pull.log
      grep -q 'making  a sanitized copy of production as it is now' pull.log
      grep -q "restored '$DSTDB'" pull.log
      grep -q "$DSTDB: up to date" pull.log
      name() { psql -d "$DSTDB" -tAc "select name from res_partner where id = 1"; }
      test "$(name)" = 'From the copy'
      test "$(psql -d "$DSTDB" -tAc "select count(*) from ir_mail_server where name = 'neutralization - disable emails'")" = 1
      odoo db pull --list | tee list.log
      grep -q '^20261229-072416  ' list.log

      # Nothing that fails touches the database that is there.
      psql -q -d "$DSTDB" -c "update res_partner set name = 'Mine' where id = 1"
      fails force.log odoo db pull "$DSTDB" --no-force
      fails at.log odoo db pull "$DSTDB" --at 2001
      grep -q 'no copy matches 2001' at.log
      # None can be made: said, and the one from before is not passed off as it.
      fails made.log odoo db pull "$DSTDB"
      grep -q "no snapshot of the app's data yet" made.log
      echo 'not a dump' > junk
      put 20261230-072416 junk
      fails junk.log odoo db pull "$DSTDB"
      grep -q 'odoo-nix.postgres.package' junk.log
      fails guard.log env ODOO_NIX_DEVGUARD=0 ${odooCli}/bin/odoo -c ${conf} --db-host "$PGHOST" --db-user "$PGUSER" db pull "$DSTDB"
      grep -q devguard guard.log
      echo staff > groups
      fails group.log odoo db pull "$DSTDB"
      grep -q 'none of the groups' group.log
      test "$(name)" = Mine
      echo dev-acme > groups

      # Empty is given too, as from a variable that is not set: it is the newest copy
      # there is, the unreadable one, and none is made for it.
      put 20261231-072416 copy.dump
      fails empty-at.log odoo db pull "$DSTDB" --at ""
      grep -q 'odoo-nix.postgres.package' empty-at.log
      refute grep -q 'making  a sanitized copy' empty-at.log
      test "$(name)" = Mine

      # An earlier one, from the cache, over what is there.
      odoo db pull "$DSTDB" --at 2026-12-29 --no-migrate 2>&1 | tee again.log
      grep -q 'cached  20261229-072416.dump' again.log
      test "$(name)" = 'From the copy'
    '';

    # `odoo db backup --format dump` (no filestore), `--keep-days` pruning,
    # and the project-scoped `odoo project backup`/`odoo project restore`
    # (every database matching dbfilter by default; explicit --restore DB
    # PATH pairs, no "latest" auto-discovery) -- a separate check from
    # cli-lifecycle so a failure here names this surface specifically.
    cli-project-backup = pgCheck "cli-project-backup-${major}" ''
      DBFLAGS="--db-host $PGHOST --db-user $PGUSER"
      CLIDB1="odoo_nix_proj1_${major}"
      CLIDB2="odoo_nix_proj2_${major}"

      # `project backup`'s default scope is *every* database this role owns
      # -- including postgresqlTestHook's own pre-created $PGDATABASE, which
      # is otherwise never -i base'd. dump_db_manifest() queries
      # ir_module_module directly (odoo/service/db.py), so backing up an
      # uninitialized database raises -- correctly caught and reported by
      # _run_multi as one failed item rather than a crash, but this check
      # wants a clean run, so make $PGDATABASE a real Odoo database too.
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db provision "$PGDATABASE" 2>&1 | tee provision0.log
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db provision "$CLIDB1" 2>&1 | tee provision1.log
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db provision "$CLIDB2" 2>&1 | tee provision2.log
      refute grep -qE ' (ERROR|CRITICAL) ' provision0.log provision1.log provision2.log

      # project backup: no arguments, every database, one subfolder each
      # under the given parent (not one flat folder -- auto_backup-style
      # filenames carry no db name, so a flat folder risks two databases'
      # same-second backups colliding).
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS project backup --path ./project-backups 2>&1 | tee project-backup.log
      refute grep -qE ' (ERROR|CRITICAL) ' project-backup.log
      grep -q "$PGDATABASE →" project-backup.log
      grep -q "$CLIDB1 →" project-backup.log
      grep -q "$CLIDB2 →" project-backup.log
      ls ./project-backups/$CLIDB1/*.dump.zip
      ls ./project-backups/$CLIDB2/*.dump.zip

      # --format dump: plain pg_dump custom format, no filestore -- still a
      # full round trip through db restore.
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db backup "$CLIDB1" --format dump --path ./dump-format 2>&1 | tee dump-format.log
      DUMP_FILE=$(ls ./dump-format/*.dump)
      test -n "$DUMP_FILE"
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db drop "$CLIDB1" --yes
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db restore "$CLIDB1" "$DUMP_FILE" 2>&1 | tee dump-restore.log
      grep -q "restored '$CLIDB1'" dump-restore.log
      psql -d "$CLIDB1" -tAc "select state from ir_module_module where name = 'base'" | grep -qx installed

      # --keep-days: a manufactured old-timestamped backup gets pruned, the
      # one just written does not.
      mkdir -p ./keepdays-test
      touch ./keepdays-test/2000_01_01_00_00_00.dump.zip
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db backup "$CLIDB2" --path ./keepdays-test --keep-days 1 2>&1 | tee keepdays.log
      refute test -e ./keepdays-test/2000_01_01_00_00_00.dump.zip
      test "$(ls ./keepdays-test/*.dump.zip | wc -l)" = "1"

      # project restore: drop both, restore both in one explicit-pairs batch
      # call (the zip backups project backup produced above).
      RESTORE1=$(ls ./project-backups/$CLIDB1/*.dump.zip)
      RESTORE2=$(ls ./project-backups/$CLIDB2/*.dump.zip)
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db drop "$CLIDB1" --yes
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db drop "$CLIDB2" --yes
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS project restore --restore "$CLIDB1" "$RESTORE1" --restore "$CLIDB2" "$RESTORE2" 2>&1 | tee project-restore.log
      refute grep -qE ' (ERROR|CRITICAL) ' project-restore.log
      grep -q "restored '$CLIDB1'" project-restore.log
      grep -q "restored '$CLIDB2'" project-restore.log
      psql -d "$CLIDB1" -tAc "select state from ir_module_module where name = 'base'" | grep -qx installed
      psql -d "$CLIDB2" -tAc "select state from ir_module_module where name = 'base'" | grep -qx installed
    '';

    # `odoo db migrate` from one build to the next, as the deploy-time
    # migration runs it (odoo-migrate.service): change detection, the
    # --if-needed fast path, version drift, a verified snapshot (nix-devops's
    # flow: lib.nixos.migrate.modules), rollback of a migration that fails
    # after committing, snapshot retention, and an uninitialised database left
    # alone.
    cli-migrate = pgCheck "cli-migrate-${major}" ''
      DBFLAGS="--db-host $PGHOST --db-user $PGUSER"
      DB="odoo_nix_migrate_${major}"
      SERVICE_ARGS="--if-needed --snapshot dump --keep 2 --rollback"
      icp() { psql -d "$DB" -tAc "select value from ir_config_parameter where key = '$1'"; }
      fixture_version() { psql -d "$DB" -tAc "select latest_version from ir_module_module where name = 'odoo_nix_fixture'"; }
      snapshots() { find ./odoo-data/backups/"$DB"/premigrate -type f 2>/dev/null | wc -l; }
      # `! grep` would not trip errexit (a negated pipeline never does).
      no_errors() {
        if grep -E ' (ERROR|CRITICAL) ' "$1"; then
          echo "odoo-nix: errors in $1 (above)" >&2
          exit 1
        fi
      }

      # v1: provision installs base + the fixture and records the baseline
      # (checksums + this build), so the first migrate is not a full -u all.
      echo odoo_nix_fixture > modules.txt
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db provision "$DB" --modules-file modules.txt 2>&1 | tee v1.log
      no_errors v1.log
      grep -q "provisioned '$DB'" v1.log
      test "$(icp odoo_nix.migrated_build)" = "${odooCli}"
      icp module_auto_update.installed_checksums | grep -q '"odoo_nix_fixture"'

      # Same build again: one query, no registry load.
      ${odooCli}/bin/odoo -c ${conf} $DBFLAGS db migrate "$DB" $SERVICE_ARGS 2>&1 | tee v1-again.log
      grep -q "already migrated by this build" v1-again.log
      test "$(snapshots)" = 0

      # v2: only the fixture changed, so only the fixture is updated -- its
      # new column exists, its post-migrate ran, and v2 is recorded.
      ${v2.cli}/bin/odoo -c ${v2.conf} $DBFLAGS db migrate "$DB" $SERVICE_ARGS 2>&1 | tee v2.log
      no_errors v2.log
      grep -q "1 module(s) to update: odoo_nix_fixture" v2.log
      test "$(icp odoo_nix_fixture.migrated_to)" = "1.0.1"
      test "$(fixture_version)" = "${series}.1.0.1"
      psql -d "$DB" -tAc "select 1 from information_schema.columns where table_name = 'res_partner' and column_name = 'odoo_nix_fixture_flag'" | grep -qx 1
      test "$(icp odoo_nix.migrated_build)" = "${v2.cli}"
      test "$(snapshots)" = 1
      # The flow's snapshot: named for the database, 0600 in a 0700
      # directory, verified before the migration relied on it.
      grep -q "odoo-migrate($DB): snapshot verified" v2.log
      snap=$(find ./odoo-data/backups/"$DB"/premigrate -name "premigrate-$DB-*.dump")
      test "$(stat -c %a "$snap")" = 600
      test "$(stat -c %a ./odoo-data/backups/"$DB"/premigrate)" = 700

      # Version drift with unchanged checksums -- a database restored from
      # somewhere its modules were never updated -- is still migrated. The
      # build marker is cleared too, as a restored dump's would differ.
      psql -d "$DB" -c "update ir_module_module set latest_version = '${series}.1.0.0' where name = 'odoo_nix_fixture'"
      psql -d "$DB" -c "delete from ir_config_parameter where key = 'odoo_nix.migrated_build'"
      ${v2.cli}/bin/odoo -c ${v2.conf} $DBFLAGS db migrate "$DB" $SERVICE_ARGS 2>&1 | tee drift.log
      no_errors drift.log
      grep -q "odoo_nix_fixture (${series}.1.0.0 → ${series}.1.0.1)" drift.log
      test "$(fixture_version)" = "${series}.1.0.1"

      # v3 fails after committing 'partial': non-zero exit, and the database
      # is back exactly as v2 left it.
      if ${v3.cli}/bin/odoo -c ${v3.conf} $DBFLAGS db migrate "$DB" $SERVICE_ARGS > v3.log 2>&1; then
        cat v3.log; echo "odoo-nix: the failing v3 migration exited 0" >&2; exit 1
      fi
      cat v3.log
      grep -q "database restored from" v3.log
      test "$(icp odoo_nix_fixture.migrated_to)" = "1.0.1"
      test "$(fixture_version)" = "${series}.1.0.1"
      test "$(icp odoo_nix.migrated_build)" = "${v2.cli}"
      # ...and v2 still runs on it: nothing left half-updated.
      ${v2.cli}/bin/odoo -c ${v2.conf} $DBFLAGS db migrate "$DB" $SERVICE_ARGS 2>&1 | tee after-rollback.log
      grep -q "already migrated by this build" after-rollback.log

      # A failure never prunes: all three snapshots are still there, the
      # one the rollback used included. The next successful migration
      # applies --keep 2 (clearing the marker forces one; --also gives it
      # something to update, so it snapshots).
      test "$(snapshots)" = 3
      grep -q "odoo-migrate($DB): rolling back from" v3.log
      # A snapshot named before odoo-nix took the flow from nix-devops
      # goes once as many new ones as --keep keeps exist.
      touch ./odoo-data/backups/"$DB"/premigrate/2026_01_01_00_00_00.dump
      psql -d "$DB" -c "delete from ir_config_parameter where key = 'odoo_nix.migrated_build'"
      ${v2.cli}/bin/odoo -c ${v2.conf} $DBFLAGS db migrate "$DB" $SERVICE_ARGS --also odoo_nix_fixture 2>&1 | tee keep.log
      no_errors keep.log
      grep -q "odoo_nix_fixture (requested)" keep.log
      test "$(snapshots)" = 2

      # An uninitialised database is skipped, successfully.
      createdb odoo_nix_empty_${major}
      ${v2.cli}/bin/odoo -c ${v2.conf} $DBFLAGS db migrate odoo_nix_empty_${major} $SERVICE_ARGS 2>&1 | tee empty.log
      grep -q "has no Odoo schema" empty.log
    '';

    service = nixosTest "service-${major}" (
      import ./service.nix {
        inherit pkgs series odooCli;
        odooCliV2 = v2.cli;
        odooCliV3 = v3.cli;
        odooModule = inputs.self.nixosModules.default;
      }
    );

    # services.odoo-nix.databases: several databases behind one URL.
    multi-db = nixosTest "multi-db-${major}" (
      import ./multi-db.nix {
        inherit pkgs odooCli;
        odooCliV2 = v2.cli;
        odooModule = inputs.self.nixosModules.default;
      }
    );

    # Unix sockets end to end, the odoo_socket graft in a real Odoo (see the
    # file header).
    socket = nixosTest "socket-${major}" (
      import ./socket.nix {
        inherit pkgs odooCli;
        odooModule = inputs.self.nixosModules.default;
      }
    );
  }
  # The coverage hook, checklog and `odoo test`'s new flags, on one series.
  // lib.optionalAttrs (series == "18.0") { odoo-test-ci = odooTestCi; };
}
