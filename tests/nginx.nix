# NixOS VM test for services.odoo-nix's nginx front end, against a STUB Odoo.
#
# Run: nix build .#checks.<system>.nginx   (needs KVM)
#
# The real-Odoo module tests are checks.service-<major> (tests/service.nix).
# This one deliberately keeps a stub in place of Odoo -- a Python HTTP server
# that satisfies the three things the module consumes from `package` (a `name`,
# `passthru.addonsPath`, `bin/odoo`) and echoes the request headers back as
# JSON -- because what it asserts is produced by the module, not by Odoo: the
# systemd units, the synthesized odoo.conf, and above all the nginx front end,
# including that socket mode forwards the correct client IP and public scheme.
# Echoed headers are something a real Odoo cannot show and a stub cannot fake.
# The socket node also runs the browser tests (services.odoo-nix.e2e) on their
# timer: a suite that opens https://erp.example.test, a name the VM cannot
# resolve, reaches the stub through the vhost's loopback TLS listener.
# Also the journal side of the units: APP_SERVICE/APP_SITE and the stable
# SyslogIdentifier on what reaches the journal, and nginx's JSON access log.
{
  pkgs,
  odooModule,
  # inputs.nix-devops.lib, for the browser tests' suite (lib.playwright)
  base,
}:
let
  e2eSuite = base.playwright.mkSuite {
    inherit pkgs;
    label = "odoo-nix";
    name = "fixture";
    workspace = ./fixtures/e2e-suite;
  };

  # Stands in for the assembled Odoo. Reads http_interface/http_port out of the
  # generated conf so it binds wherever the module told Odoo to bind -- or the
  # unix socket in ODOO_NIX_HTTP_SOCKET, as the odoo_socket graft makes Odoo
  # do (mode 0666 in its 0750 directory) -- then reflects the request headers
  # so the test can assert what nginx sent.
  stubOdoo =
    pkgs.runCommand "stub-odoo"
      {
        passthru.addonsPath = p: "${p}/addons";
      }
      ''
        mkdir -p $out/bin $out/addons
        cat > $out/bin/odoo <<'EOF'
        #!${pkgs.python3}/bin/python3
        import configparser, json, os, socketserver, sys
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        conf_path = sys.argv[sys.argv.index("-c") + 1]
        cp = configparser.ConfigParser()
        cp.read(conf_path)
        opts = cp["options"]
        host = opts.get("http_interface") or "127.0.0.1"
        port = int(opts.get("http_port"))
        # one line for the journal assertions to find
        print("stub odoo listening", file=sys.stderr, flush=True)

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                body = json.dumps(
                    {k.lower(): v for k, v in self.headers.items()}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        path = os.environ.get("ODOO_NIX_HTTP_SOCKET")
        if path:
            server = socketserver.ThreadingUnixStreamServer(path, H)
            os.chmod(path, 0o666)
        else:
            server = ThreadingHTTPServer((host, port), H)
        server.serve_forever()
        EOF
        chmod +x $out/bin/odoo
      '';

  common = {
    imports = [ odooModule ];
    virtualisation.memorySize = 1024;
    services.odoo-nix = {
      enable = true;
      package = stubOdoo;
      dbName = "odoo";
      database.createLocally = true;
      # The stub has no `odoo db migrate`; service-<major> covers the migration.
      migrate.enable = false;
    };
  };
in
# A test module: flake.nix registers it with lib.checks.mk's nixosTest, which
# names it.
{
  nodes = {
    # ---- socket: unix sockets end to end, no TCP listener ----
    socket =
      { ... }:
      {
        imports = [ common ];
        services.odoo-nix.nginx = {
          enable = true;
          socketPath = "/run/odoo/nginx.sock";
          domain = "erp.example.test";
        };
        services.odoo-nix.e2e = {
          enable = true;
          package = e2eSuite;
          metricsDir = "/var/lib/e2e-metrics";
        };
        # Chromium, for the browser tests.
        virtualisation.memorySize = pkgs.lib.mkForce 2048;
        services.odoo-nix.http.socketPath = "/run/odoo-http/http.sock";
        # A secret only root can read: odoo-init, running as the service
        # user, gets it through LoadCredential.
        services.odoo-nix.adminPasswordFile = "/etc/odoo-admin-passwd";
        environment.etc."odoo-admin-passwd" = {
          text = "s3cret";
          mode = "0400";
        };
      };

    # ---- tcp: the pre-existing named-vhost behaviour, plus logging ----
    tcp =
      { ... }:
      {
        imports = [ common ];
        services.odoo-nix.nginx = {
          enable = true;
          domain = "odoo.example.com";
        };
        services.odoo-nix.logging = {
          level = "debug";
          handlers = [ "werkzeug:WARNING" ];
          file = "/var/log/odoo/odoo.log";
          rotate = true;
        };
        # What OCA base_geoengine needs from the database
        services.odoo-nix.database = {
          extensions = ps: [ ps.postgis ];
          ensureExtensions = [
            "postgis"
            "postgis_topology"
          ];
        };
      };
  };

  testScript = ''
    import json

    start_all()

    for m in (socket, tcp):
        m.wait_for_unit("postgresql.service")
        m.wait_for_unit("odoo-init.service")
        m.wait_for_unit("odoo.service")
        m.wait_for_unit("nginx.service")
        # the synthesized runtime conf is secret-bearing, so it stays 0600
        m.succeed("stat -c '%a' /var/lib/odoo/odoo.conf | grep -x 600")
        # proxy_mode is on whenever nginx fronts Odoo, so werkzeug's ProxyFix
        # honours the X-Forwarded-* headers asserted below
        m.succeed("grep -qE '^proxy_mode\\s*=\\s*True' /var/lib/odoo/odoo.conf")
        # odoo.conf keeps the TCP address in both modes; the socket is the
        # graft's, from odoo.service's environment
        m.succeed("grep -qE '^http_interface\\s*=\\s*127\\.0\\.0\\.1' /var/lib/odoo/odoo.conf")

    # ---- socket mode ----
    socket.wait_for_file("/run/odoo/nginx.sock")
    # The directory is the access gate: nginx chmods the socket itself to 0666.
    # 0770 rather than 0750 because nginx *creates* its listen socket in here and
    # is only a member of the odoo group, so it needs group write.
    socket.succeed("stat -c '%a %U:%G' /run/odoo | grep -x '770 odoo:odoo'")
    # nginx is in the odoo group so it can traverse that directory
    socket.succeed("id -nG nginx | tr ' ' '\\n' | grep -qx odoo")
    # Odoo's socket: in a 0750 directory, since Odoo creates the socket and
    # nginx only connects; odoo.service alone is told where it is
    socket.wait_for_file("/run/odoo-http/http.sock")
    socket.succeed("stat -c '%a %U:%G' /run/odoo-http | grep -x '750 odoo:odoo'")
    socket.succeed("systemctl show odoo -P Environment | grep -q ODOO_NIX_HTTP_SOCKET=/run/odoo-http/http.sock")

    hdrs = json.loads(
        socket.succeed(
            "curl -sS --unix-socket /run/odoo/nginx.sock"
            " -H 'CF-Connecting-IP: 203.0.113.9' http://odoo/"
        )
    )
    # TLS terminated at the edge, so Odoo must be told the public scheme is
    # https even though $scheme over a unix socket is http
    assert hdrs["x-forwarded-proto"] == "https", hdrs
    # the real client IP survives, despite a unix socket having no peer address
    assert hdrs["x-real-ip"] == "203.0.113.9", hdrs
    assert hdrs["x-forwarded-for"] == "203.0.113.9", hdrs

    # the request above, as JSON in the journal: nginx's access log goes to
    # /dev/log (reachable despite the unit's PrivateDevices/ProtectSystem
    # sandbox), and journald stamps the unit's LogExtraFields on syslog
    # messages too
    def journal(m, *matches):
        out = m.succeed("journalctl -o json --no-pager " + " ".join(matches))
        return [json.loads(line) for line in out.splitlines() if line.strip()]

    # init ran as the service user, sandboxed, and the secret it cannot read
    # itself reached the runtime conf through its credential
    socket.succeed("systemctl show odoo-init -P User | grep -x odoo")
    socket.succeed("grep -qx 'admin_passwd = s3cret' /var/lib/odoo/odoo.conf")
    socket.fail("sudo -u odoo cat /etc/odoo-admin-passwd")
    for unit in ("odoo", "odoo-init"):
        socket.succeed(f"systemctl show {unit} -P ProtectSystem | grep -x strict")

    socket.wait_until_succeeds(
        "journalctl -o json SYSLOG_IDENTIFIER=nginx_access | grep -q MESSAGE"
    )
    entry = journal(socket, "SYSLOG_IDENTIFIER=nginx_access")[-1]
    access = json.loads(entry["MESSAGE"])
    assert access["status"] == 200 and access["method"] == "GET", access
    assert access["uri"] == "/" and access["site"] == "odoo", access
    # $remote_addr after real_ip: the client, not the socket
    assert access["remote_addr"] == "203.0.113.9", access
    assert isinstance(access["request_time"], float), access
    assert entry["APP_SERVICE"] == "nginx" and entry["APP_SITE"] == "odoo", entry
    # nothing written to nginx's compiled-in default log file instead
    socket.fail("test -s /var/log/nginx/access.log")

    # every unit carries the fields: the stub's own stderr line (under the
    # stable identifier, not the wrapper's name), PostgreSQL's startup
    entry = next(
        e for e in journal(socket, "_SYSTEMD_UNIT=odoo.service")
        if e.get("MESSAGE") == "stub odoo listening"
    )
    assert entry["SYSLOG_IDENTIFIER"] == "odoo-web", entry
    assert entry["APP_SERVICE"] == "web" and entry["APP_SITE"] == "odoo", entry
    assert any(
        "database system is ready" in e.get("MESSAGE", "")
        for e in journal(socket, "APP_SERVICE=db", "APP_SITE=odoo")
    )
    socket.succeed("journalctl -o json APP_SERVICE=init APP_SITE=odoo | grep -q MESSAGE")
    # the log_line_prefix the module sets (database, user) on a session's line
    socket.succeed("sudo -u postgres psql -d odoo -c 'select pg_catalog.no_such_function()' || true")
    socket.wait_until_succeeds(
        "journalctl APP_SERVICE=db -o cat --no-pager | grep -E '^odoo postgres ERROR:.*no_such_function'"
    )

    # nginx's error log reaches the journal over syslog, at its own severity:
    # the stub has no gevent port, so /websocket is a 502 nginx logs at error
    socket.succeed(
        "curl -sS -o /dev/null -w '%{http_code}' --unix-socket /run/odoo/nginx.sock"
        " http://odoo/websocket | grep -x 502"
    )
    socket.wait_until_succeeds(
        "journalctl SYSLOG_IDENTIFIER=nginx -p err -o cat --no-pager | grep -q 'connect() failed'"
    )

    # nothing listens on the network in socket mode: not nginx, not Odoo
    socket.fail("curl -sS --max-time 5 http://localhost/")
    socket.fail("ss -HltnO | grep -qE ':(80|8069)\\s'")

    # ---- socket mode: the browser tests, through the loopback listener ----
    # Loopback only: the TLS listener is on 127.0.0.1, nowhere else.
    socket.succeed("ss -HltnO | grep -E '127\\.0\\.0\\.1:443\\s'")
    socket.fail("ss -HltnO | grep -E '(0\\.0\\.0\\.0|\\*|\\[::\\]):443\\s'")
    socket.succeed("systemctl list-timers --all --no-legend | grep -q e2e-odoo.timer")
    socket.succeed("systemctl start e2e-odoo.service")
    prom = socket.succeed("cat /var/lib/e2e-metrics/odoo.prom")
    print(prom)
    assert 'e2e_last_run_success{suite="odoo"} 1' in prom, prom
    assert 'e2e_tests{suite="odoo",project="default",result="passed"} 2' in prom, prom

    # ---- tcp mode: untouched ----
    tcp.wait_for_open_port(80)
    hdrs = json.loads(
        tcp.succeed("curl -sS -H 'Host: odoo.example.com' http://localhost/")
    )
    assert hdrs["x-forwarded-proto"] == "http", hdrs
    tcp.succeed("test ! -e /run/odoo/nginx.sock")

    # ---- tcp mode: logging options threaded into the runtime conf ----
    tcp.succeed("grep -qE '^log_level\\s*=\\s*debug' /var/lib/odoo/odoo.conf")
    tcp.succeed("grep -qE '^log_handler\\s*=\\s*werkzeug:WARNING' /var/lib/odoo/odoo.conf")
    tcp.succeed("grep -qE '^logfile\\s*=\\s*/var/log/odoo/odoo\\.log' /var/lib/odoo/odoo.conf")
    # the logfile's parent dir is pre-created and owned by the service user
    tcp.succeed("stat -c '%a %U:%G' /var/log/odoo | grep -x '750 odoo:odoo'")
    # the generated logrotate config (including our stanza) passes its own
    # --debug validation
    tcp.wait_for_unit("logrotate-checkconf.service")

    # ---- tcp mode: extensions built in and created in dbName ----
    tcp.wait_for_unit("postgresql-setup.service")
    for ext in ("postgis", "postgis_topology"):
        tcp.succeed(
            "sudo -u postgres psql -d odoo -tAc"
            f" \"select 1 from pg_extension where extname = '{ext}'\" | grep -qx 1"
        )
    # base_geoengine's pre_init_hook looks for spatial_ref_sys before trying
    # (and, as a non-superuser, failing) to create the extension itself
    tcp.succeed(
        "sudo -u odoo psql -d odoo -tAc"
        " 'select count(*) from spatial_ref_sys' | grep -qE '^[0-9]+$'"
    )
  '';
}
