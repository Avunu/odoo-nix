# NixOS VM test for services.odoo-nix.databases with a REAL Odoo: several
# separate databases behind one URL.
#
#   - first boot: each declared database is provisioned, with the modules it
#     names and the initial admin password (not admin/admin);
#   - they are separate: a user made in one is not in the other;
#   - the sign-in screen: the selector lists them, `?db=` picks one;
#   - the rest of the database manager is refused at nginx, under a language
#     prefix too, and so is the XML-RPC `db` service;
#   - a deploy whose migration fails on ONE database restores the ones already
#     migrated, and Odoo stays down: none is left ahead of the others;
#   - declaring one more database provisions it and leaves the others alone.
#
# Run: nix build .#checks.<system>.multi-db-18   (needs KVM)
{
  pkgs,
  odooModule,
  odooCli,
  odooCliV2,
}:
let
  inherit (pkgs) lib;
in
{
  nodes.machine =
    { ... }:
    {
      imports = [ odooModule ];
      virtualisation.memorySize = 3072;
      virtualisation.cores = 2;
      services.odoo-nix = {
        enable = true;
        package = odooCli;
        databases = {
          alpha.modules = [ "odoo_nix_fixture" ];
          beta.modules = [ "odoo_nix_fixture" ];
        };
        database.createLocally = true;
        adminPasswordFile = "${pkgs.writeText "odoo-master" "master-password"}";
        initialPasswordFile = "${pkgs.writeText "odoo-initial" "initial-password"}";
        withoutDemo = true;
        nginx = {
          enable = true;
          domain = "odoo.example.com";
        };
      };
      environment.systemPackages = [ pkgs.curl ];

      specialisation = {
        v2.configuration.services.odoo-nix.package = lib.mkForce odooCliV2;
        grown.configuration.services.odoo-nix = {
          package = lib.mkForce odooCliV2;
          databases.gamma = { };
        };
      };
    };

  testScript = ''
    import json
    from datetime import timedelta

    def psql(db, sql):
        return machine.succeed(f"sudo -u postgres psql -d {db} -tAc \"{sql}\"").strip()

    def icp(db, key):
        return psql(db, f"select value from ir_config_parameter where key = '{key}'")

    def has_column(db):
        return psql(
            db,
            "select 1 from information_schema.columns"
            " where table_name = 'res_partner' and column_name = 'odoo_nix_fixture_flag'",
        ) == "1"

    def rpc(service, method, *args):
        payload = json.dumps({"jsonrpc": "2.0", "method": "call",
                              "params": {"service": service, "method": method, "args": list(args)}})
        res = json.loads(machine.succeed(
            f"curl -sSf -H 'Content-Type: application/json' -d '{payload}' http://127.0.0.1:8069/jsonrpc"
        ))
        assert "result" in res, res
        return res["result"]

    def status(path):
        return machine.succeed(
            "curl -sS -o /dev/null -w '%{http_code}' -H 'Host: odoo.example.com'"
            f" 'http://localhost{path}'"
        ).strip()

    def wait_for_web():
        machine.wait_for_unit("odoo.service", timeout=timedelta(minutes=20))
        machine.wait_until_succeeds(
            "curl -sSf -o /dev/null http://127.0.0.1:8069/web/database/selector",
            timeout=timedelta(minutes=5),
        )

    def switch(to):
        return f"/run/booted-system/specialisation/{to}/bin/switch-to-configuration test"

    machine.start()
    wait_for_web()

    with subtest("each declared database is provisioned, apart from the others"):
        for db in ("alpha", "beta"):
            assert psql(db, "select state from ir_module_module where name = 'odoo_nix_fixture'") == "installed"
            assert icp(db, "odoo_nix.migrated_build") == "${odooCli}"
            assert rpc("common", "login", db, "admin", "initial-password"), db
            assert not rpc("common", "login", db, "admin", "admin"), db
            machine.succeed(
                "sudo -u postgres psql -tAc"
                f" \"select pg_get_userbyid(datdba) from pg_database where datname = '{db}'\" | grep -x odoo"
            )
        uid = rpc("common", "login", "alpha", "admin", "initial-password")
        rpc("object", "execute_kw", "alpha", uid, "initial-password", "res.users", "create",
            [{"name": "Only Alpha", "login": "only-alpha", "password": "only-alpha-password"}])
        assert rpc("common", "login", "alpha", "only-alpha", "only-alpha-password")
        assert not rpc("common", "login", "beta", "only-alpha", "only-alpha-password")

    with subtest("the sign-in screen offers both"):
        page = machine.succeed("curl -sSf -H 'Host: odoo.example.com' http://localhost/web/database/selector")
        assert "alpha" in page and "beta" in page, page
        # No database chosen yet: sent to the selector.
        assert "/web/database/selector" in machine.succeed(
            "curl -sSf -o /dev/null -w '%{url_effective}' -L -H 'Host: odoo.example.com' http://localhost/web/login"
        )
        page = machine.succeed(
            "curl -sSf -L -c /tmp/jar -b /tmp/jar -H 'Host: odoo.example.com' 'http://localhost/web/login?db=beta'"
        )
        assert 'value="beta"' in page, page

    with subtest("the rest of the database manager is refused"):
        assert status("/web/database/manager") == "303"
        for path in (
            "/web/database/create",
            "/web/database/backup",
            "/web/database/drop",
            "/web/database/list",
            "/fr/web/database/drop",
            "//web/database/backup",
            "/web/database/selector/../backup",
            "/xmlrpc/db",
            "/xmlrpc/2/db",
        ):
            assert status(path) == "404", (path, status(path))
        assert status("/fr/web/database/manager") == "303"

    with subtest("a migration that fails on one database restores the others"):
        # v2's post-migrate writes this key: make that fail in beta alone.
        # alpha is migrated first, so it is already on v2 when beta fails.
        machine.succeed(
            "sudo -u postgres psql -d beta -c \""
            "create function odoo_nix_refuse() returns trigger language plpgsql as "
            "\\$\\$ begin if new.key = 'odoo_nix_fixture.migrated_to' then raise 'refused'; end if; return new; end \\$\\$;"
            "create trigger odoo_nix_refuse before insert on ir_config_parameter"
            " for each row execute function odoo_nix_refuse();\""
        )
        machine.fail(switch("v2"))
        machine.succeed("systemctl is-failed odoo-migrate.service")
        machine.fail("systemctl is-active odoo.service")
        migrate_log = machine.succeed("journalctl -u odoo-migrate.service --no-pager")
        assert "restoring the 1 database(s) already migrated" in migrate_log, migrate_log[-3000:]
        for db in ("alpha", "beta"):
            assert not has_column(db), db
            assert icp(db, "odoo_nix.migrated_build") == "${odooCli}", db

    with subtest("once beta is fixed, both migrate"):
        psql("beta", "drop function odoo_nix_refuse cascade")
        machine.succeed("systemctl restart odoo.service")
        wait_for_web()
        for db in ("alpha", "beta"):
            assert has_column(db), db
            assert icp(db, "odoo_nix.migrated_build") == "${odooCliV2}", db

    with subtest("one more declared database is provisioned on deploy"):
        machine.succeed(switch("grown"))
        wait_for_web()
        assert rpc("common", "login", "gamma", "admin", "initial-password")
        assert psql("gamma", "select state from ir_module_module where name = 'odoo_nix_fixture'") == "uninstalled"
        uid = rpc("common", "login", "alpha", "admin", "initial-password")
        assert uid and rpc("common", "login", "alpha", "only-alpha", "only-alpha-password")
        page = machine.succeed("curl -sSf -H 'Host: odoo.example.com' http://localhost/web/database/selector")
        assert "gamma" in page, page
  '';
}
