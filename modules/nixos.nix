# Standalone NixOS module: services.odoo-nix
#
# Production systemd runtime for an odoo-nix project. Single Odoo instance per
# deployment (multi-tenancy via dbfilter). A single odoo.service runs the
# assembled builtOdoo package via `odoo-bin`, forking --workers=N HTTP workers
# plus the gevent/websocket process itself (no separate longpolling unit).
#
# Config synthesis: a base odoo.conf (no secrets) is written to the Nix store
# via pkgs.formats.ini; an odoo-init oneshot, running as the service user,
# copies it to a 0600 runtime file and appends db_password / admin_passwd
# from the secret files systemd hands it (LoadCredential; ConfigParser
# last-wins), so secret *values* never enter /nix/store.
#
# Schema follows code: odoo-migrate runs `odoo db migrate` before every start
# of odoo.service and updates exactly the modules whose code or version
# changed, behind a verified snapshot, rolling back on failure -- and
# odoo.service does not start on a failed migration (see migrateScript).
#
# Logging goes to journald, not files: every unit this module defines or
# enables carries APP_SERVICE/APP_SITE journal fields (LogExtraFields), and
# Odoo's records reach the journal with their real syslog priority (the
# odoo_journald graft, lib/journald.nix) -- what a log shipper reading the
# journal (Vector -> Loki, `journalctl -p warning`) filters on.
#
# With hardening.enable (on by default since 2.0.0), every unit this
# module defines runs under nix-devops's systemd sandboxing baseline
# (lib.nixos.hardening; nix-devops docs/conventions.md, Unit hardening), with what it
# legitimately needs named next to it. There is no UMask: Odoo
# writes the filestore that nginx serves through the service group
# (nginx.xSendfile, odoo-nix#51); backups and snapshots get their modes where
# they are written.
#
# nix-devops's library arrives as the module argument `odooNixBase`, and
# its packages, by system, as `odooNixPackages`: flake.nixosModules.default
# sets them, so import that, not this file alone.
{
  config,
  options,
  lib,
  pkgs,
  odooNixBase,
  odooNixPackages,
  ...
}:

let
  inherit (lib)
    mkOption
    mkEnableOption
    mkIf
    types
    optionalString
    ;
  cfg = config.services.odoo-nix;

  # The databases the module manages by name: `databases`, or the one dbName
  # pins. Empty: whatever dbFilter matches, none of them provisioned here.
  dbNames =
    if cfg.databases != { } then
      lib.attrNames cfg.databases
    else
      lib.optional (cfg.dbName != null) cfg.dbName;
  soleDb = if lib.length dbNames == 1 then lib.head dbNames else null;
  dbNameFilter =
    if soleDb != null then
      "^${soleDb}$"
    else
      "^(${lib.concatMapStringsSep "|" lib.escapeRegex dbNames})$";
  selector = cfg.databaseSelector.enable;
  # With `databases`, one the local server need not create for an extension is
  # left to the migration, which creates it as Odoo does (template, unaccent)
  # and can drop it again when provisioning fails.
  pgDatabases = lib.optionals (cfg.databases == { } || cfg.database.ensureExtensions != [ ]) dbNames;
  socketAuth = cfg.database.createLocally && cfg.database.passwordFile == null;

  # The journal-field contract shared with frappe-nix and wordpress-nix
  # (nix-devops lib.journald.fields; docs/conventions.md, Journald
  # vocabulary): APP_SERVICE names the role, APP_SITE the site the unit
  # serves, and a unit this module defines has SyslogIdentifier=odoo-<role>.
  # With several databases (`databases`, or dbFilter alone) no one site is
  # served, so APP_SITE is left out rather than guessed. LogExtraFields
  # applies to everything journald attributes to the unit's cgroup --
  # stdout/stderr and syslog alike -- so nginx's access log (syslog, below)
  # carries them too. The upstream units (db, nginx) keep their identifiers.
  journalFields =
    role:
    odooNixBase.journald.fields {
      prefix = "odoo";
      inherit role;
      site = soleDb;
    };

  # What the units that run Odoo may write, under ProtectSystem=strict: the
  # state directory (the runtime odoo.conf, data_dir: filestore, sessions,
  # backups), data_dir if `settings.options.data_dir` moved it, and
  # logging.file's directory.
  # A host adds its own with systemd.services.<unit>.serviceConfig.ReadWritePaths.
  odooWritePaths = [
    cfg.stateDir
  ]
  ++ lib.optional (dataDir != null && dataDir != "${cfg.stateDir}/data") (toString dataDir)
  ++ lib.optional (cfg.logging.file != null) (builtins.dirOf cfg.logging.file);

  # The sandbox for odoo.service and odoo-migrate, which run the same Odoo
  # code. Odoo shells out to wkhtmltopdf for PDF reports, which is pdfkiln, a
  # drop-in that renders with Chromium: the chromium profile (V8's JIT, and the
  # namespaces and syscalls Chromium's own sandbox needs). And to rtlcss, a
  # Node program (V8's JIT), when it compiles a right-to-left asset bundle: the
  # jit profile. odoo-migrate gets the same: a module's install or migration
  # hook may render a report, and a refused JIT there would fail the deploy
  # and keep Odoo down. The filter also allows @mount, which Chromium's sandbox
  # needs for chroot(2) (lib/pdf-hardening.nix; tests/pdf-hardened.nix).
  #
  # Only with hardening.enable (the default since 2.0.0): with it off, the
  # units get no sandboxing keys at all.
  harden = args: lib.optionalAttrs cfg.hardening.enable (odooNixBase.nixos.hardening args);
  pdfHardening = import ../lib/pdf-hardening.nix { inherit lib; };
  odooHardening = harden {
    readWritePaths = odooWritePaths;
    profiles = [
      "chromium"
      "jit"
    ];
    overrides = pdfHardening;
  };
  # odoo.service also creates its sockets. ProtectSystem=strict keeps /run
  # read-only, so their directories are listed beside the state.
  webHardening = harden {
    readWritePaths = odooWritePaths ++ odooSocketDirs;
    profiles = [
      "chromium"
      "jit"
    ];
    overrides = pdfHardening;
  };

  # nginx serves the public side over a unix socket (nginx.socketPath), and can
  # reach Odoo over unix sockets too (http.socketPath, http.longpollingSocketPath).
  # Odoo binds TCP only on every series -- the prefork server and 20.0's
  # create_server name AF_INET, and the socket-activation branches hardcode it
  # in socket.fromfd -- so the odoo_socket graft (lib/socket) binds them
  # instead, from the two variables odoo.service gets (socketEnv).
  nginxSocket = cfg.nginx.socketPath != "";
  httpSocket = cfg.http.socketPath != "";
  longpollingSocket = cfg.http.longpollingSocketPath != "";

  # What odoo.service hands the graft. Only odoo.service: the migrate unit and
  # root's `odoo` run no server, and a stray one must not replace the
  # service's sockets.
  socketEnv =
    lib.optionalAttrs httpSocket { ODOO_NIX_HTTP_SOCKET = cfg.http.socketPath; }
    // lib.optionalAttrs longpollingSocket { ODOO_NIX_GEVENT_SOCKET = cfg.http.longpollingSocketPath; };

  odooSocketDirs = lib.unique (
    map dirOf (
      lib.filter (p: p != "") [
        cfg.http.socketPath
        cfg.http.longpollingSocketPath
      ]
    )
  );

  # Without workers the threaded server answers /websocket itself; only the
  # prefork server starts the gevent process on gevent_port. The effective
  # value: a host may set settings.options.workers over `workers`.
  workers = cfg.settings.options.workers or 0;
  websocketUpstream = if workers > 0 then "odoochat" else "odoo";

  # nginx's listen socket in its own directory (lib.nixos.unixSocket): 0770,
  # since nginx -- a member of cfg.group, not the owner -- creates the socket
  # in it, and nginx chmods the socket itself to 0666, so the directory is
  # the gate.
  sockets = odooNixBase.nixos.unixSocket {
    inherit (cfg) user group;
    sockets = [
      {
        option = "services.odoo-nix.nginx.socketPath";
        path = cfg.nginx.socketPath;
        peerCreates = true;
        example = "/run/odoo/nginx.sock";
      }
      # Odoo creates these; nginx, in the group, only connects (0750).
      {
        option = "services.odoo-nix.http.socketPath";
        path = cfg.http.socketPath;
        example = "/run/odoo-http/http.sock";
      }
      {
        option = "services.odoo-nix.http.longpollingSocketPath";
        path = cfg.http.longpollingSocketPath;
        example = "/run/odoo-http/websocket.sock";
      }
    ];
  };

  # The vhost only needs a name to key it; with a single server block on the
  # socket it is the default server, so server_name never has to match.
  vhostName = if cfg.nginx.domain != "" then cfg.nginx.domain else "odoo";

  xSendfile = cfg.nginx.enable && cfg.nginx.xSendfile;

  # The vhost, its locations and the upstreams, from nix-devops's
  # lib.nixos.nginx (docs/conventions.md, nginx configuration).
  #
  # Behind the socket listener every location opts out of
  # recommendedProxySettings: it hardcodes `X-Forwarded-Proto $scheme`, and
  # NixOS emits its include AFTER a location's extraConfig, so the wrong
  # scheme cannot be overridden from there -- Odoo's proxy_mode would then
  # build http URLs and drop the Secure flag on session cookies. nginx.proxy
  # sets the whole header block instead (lib.nixos.nginx.socketProxyHeaders).
  inherit (odooNixBase.nixos) nginx;
  proxy = args: nginx.proxy ({ viaSocket = nginxSocket; } // args);

  # The browser tests' loopback listener (e2e): a self-signed certificate for
  # the public name, made once at boot, and nothing else listening on it.
  e2eOn = cfg.e2e.enable;
  e2eTlsDir = "/var/lib/odoo-e2e-tls";

  # The vhost's locations, on the public listener and, for the browser tests,
  # the loopback one (e2e).
  odooLocations =
    # list_db, which the selector needs, also switches on the database manager:
    # creating, dropping, downloading and restoring databases, behind nothing
    # but the master password. Regexes, not prefixes, because Odoo also answers
    # these under a language prefix (/fr/web/database/manager). The XML-RPC
    # `db` service is the same operations for a script.
    lib.optionalAttrs selector {
      # The login page links to the manager: back to the selector.
      "~ /web/database/manager$" = {
        priority = 100;
        return = "303 /web/database/selector";
        extraConfig = ''
          absolute_redirect off;
        '';
      };
      "~ /web/database(?!/selector$)(/|$)" = {
        priority = 200;
        return = "404";
      };
      "~ ^/xmlrpc/(2/)?db" = {
        priority = 300;
        return = "404";
      };
    }
    // {
      "/" = proxy {
        pass = "http://odoo";
        extraConfig = ''
          proxy_redirect off;
        '';
      };
      # The gevent process under workers, the threaded server itself
      # without (websocketUpstream).
      "/websocket" = proxy {
        pass = "http://${websocketUpstream}";
        websockets = true;
      };
      "/longpolling" = proxy {
        pass = "http://${websocketUpstream}";
        websockets = true;
      };
      # Where Odoo's X-Accel-Redirect points (nginx.xSendfile). internal:
      # reachable only through that header, never by a client's request.
      # Follows data_dir; none when a host unset it (null).
      "/web/filestore/" = mkIf (xSendfile && dataDir != null) (
        nginx.internal { alias = "${dataDir}/filestore/"; }
      );
      "/web/static/" = proxy {
        pass = "http://odoo";
        extraConfig = ''
          proxy_cache_valid 200 60m;
          proxy_buffering on;
          expires 864000;
        '';
      };
    };

  # odoo.conf's INI dialect (lib/odoo-ini.nix, shared with the dev shell):
  # bools as True/False, lists comma-separated, null as the key's absence.
  odooIni = import ../lib/odoo-ini.nix { inherit pkgs lib; };

  # `settings` follows NixOS RFC 42: the attrset *is* odoo.conf, one
  # attribute per INI section (`settings.options.<key>` is [options]), and
  # what the module computes is set into it (config, below), so reading
  # config.services.odoo-nix.settings shows the effective file.
  #
  # 1.0's flat form, `settings.<key> = value`, was an alias for
  # settings.options.<key> through 1.x. Since 2.0.0 it is refused, by an
  # assertion that names each key (the type alone would say only that a
  # scalar is not a section). A section's value is an attrset and a flat
  # key's a scalar or list, so the two cannot be confused.
  isSection =
    v:
    if builtins.isAttrs v && v ? _type then
      if v ? content then
        isSection v.content
      else if v ? contents then
        lib.any isSection v.contents
      else
        false
    else
      builtins.isAttrs v;
  flatKeys =
    def:
    if builtins.isAttrs def && !(def ? _type) then
      lib.filter (n: !isSection def.${n}) (lib.attrNames def)
    else
      [ ];

  settingsType =
    types.submodule {
      freeformType = odooIni.type;
      options.options = mkOption {
        type = types.attrsOf odooIni.atomType;
        default = { };
        description = ''
          odoo.conf's `[options]` section, in Odoo's own key spelling. Holds
          every key the module computes from its other options (most at
          `mkDefault`, so a value here wins); set any other key here too.
        '';
      };
    }
    // {
      description = "attribute set of odoo.conf sections (INI)";
    };

  # The flat keys, with where they are written, for the assertion.
  flatDefs = lib.concatMap (
    d:
    map (k: {
      inherit k;
      inherit (d) file;
    }) (flatKeys d.value)
  ) options.services.odoo-nix.settings.definitionsWithLocations;

  # data_dir as the effective config has it (a host may move it).
  dataDir = cfg.settings.options.data_dir or null;

  # The base odoo.conf, without secrets (odoo-init appends them). The name
  # and the text alone make its store path.
  baseConf = odooIni.generate "odoo-base.conf" (removeAttrs cfg.settings [ "_module" ]);

  runtimeConf = "${cfg.stateDir}/odoo.conf";

  # The PDF renderer: nix-devops's pdfkiln, which provides the
  # wkhtmltopdf command. It renders with Chromium (nixpkgs' chromium here).
  pdfkiln = odooNixPackages.${pkgs.stdenv.hostPlatform.system}.pdfkiln;

  # Native runtime tools Odoo shells out to (PDF, RTL CSS, psql for restores).
  runtimePath = [
    pdfkiln
    pkgs.rtlcss
    pkgs.postgresql
    pkgs.git
    pkgs.gnused
    pkgs.coreutils
  ];

  serviceEnv = {
    ODOO_RC = runtimeConf;
    LANG = "C.UTF-8";
  }
  // odooNixBase.python.threadCaps
  // cfg.extraEnv;

  # The `odoo` an operator runs from a root shell (`odoo db backup`, `odoo db
  # migrate`, `odoo shell`). Run straight from the package it would have
  # neither the service's tools (pg_dump, psql, wkhtmltopdf are not on a root
  # shell's PATH) nor its secrets, and would write the filestore and backups
  # as root. So, as root, it runs as a transient unit with the service's
  # user, working directory, PATH, environment and EnvironmentFile= --
  # systemd parses those files, exactly as for odoo.service. Anyone else
  # (the service user itself, say) gets the PATH and environment in place.
  adminCli = pkgs.writeShellScriptBin "odoo" ''
    set -euo pipefail
    if [ "$(id -u)" = 0 ] && [ ${lib.escapeShellArg cfg.user} != root ]; then
      if [ -t 0 ] && [ -t 1 ]; then io=--pty; else io=--pipe; fi
      exec ${config.systemd.package}/bin/systemd-run --quiet --wait --collect "$io" \
        --uid=${lib.escapeShellArg cfg.user} --gid=${lib.escapeShellArg cfg.group} \
        --working-directory=${lib.escapeShellArg cfg.stateDir} \
        --setenv=PATH=${lib.makeBinPath runtimePath} \
        ${
          lib.concatStringsSep " " (
            lib.mapAttrsToList (k: v: "--setenv=${lib.escapeShellArg "${k}=${v}"}") serviceEnv
            ++ map (f: "--property=${lib.escapeShellArg "EnvironmentFile=${f}"}") cfg.environmentFiles
          )
        } \
        -- ${cfg.package}/bin/odoo "$@"
    fi
    export PATH=${lib.makeBinPath runtimePath}:$PATH
    ${lib.concatStringsSep "
" (
      lib.mapAttrsToList (k: v: "export ${k}=${lib.escapeShellArg v}") serviceEnv
    )}
    exec ${cfg.package}/bin/odoo "$@"
  '';

  # The secret files, as systemd credentials: systemd reads them (as root,
  # wherever the host keeps them) and hands odoo-init private copies under
  # $CREDENTIALS_DIRECTORY, so init runs as the service user with no
  # capabilities (nix-devops docs/conventions.md, Production secrets).
  credentials =
    lib.optional (cfg.database.passwordFile != null) {
      name = "db_password";
      file = cfg.database.passwordFile;
    }
    ++ lib.optional (cfg.adminPasswordFile != null) {
      name = "admin_passwd";
      file = cfg.adminPasswordFile;
    };

  # Read by the migration, when it provisions a database.
  initialPassword = lib.optional (cfg.autoInit && cfg.initialPasswordFile != null) {
    name = "initial_password";
    file = cfg.initialPasswordFile;
  };

  # As the service user, into the state directory it owns (tmpfiles creates
  # it, and data/, before any unit starts). The runtime conf is written to a
  # private temporary file and renamed into place, so Odoo never reads a
  # half-written one. umask is the script's own, not the unit's: nothing else
  # is created here.
  mkInitScript = pkgs.writeShellScript "odoo-nix-init" ''
    set -euo pipefail
    umask 077
    tmp=${runtimeConf}.tmp
    cat ${baseConf} > "$tmp"
    ${lib.concatMapStrings (c: ''
      printf '${c.name} = %s\n' "$(cat "$CREDENTIALS_DIRECTORY/${c.name}")" >> "$tmp"
    '') credentials}
    chmod 0600 "$tmp"
    mv -f "$tmp" ${runtimeConf}
  '';

  mg = cfg.migrate;

  # Nothing else brings the schema along with the code: Odoo creates columns,
  # loads views and runs migration scripts only for modules being installed or
  # updated, so a deploy that ships new module code -- or a database restored
  # from somewhere else -- leaves the schema behind the code without a word.
  # (queue_job then refused to run anything: "database schema is outdated, -u
  # queue_job required", while every job sat in `pending`.)
  #
  # `odoo db migrate` decides what to update (content checksums stored in the
  # database, plus manifest-version drift), snapshots first, and rolls back on
  # failure. `--if-needed` makes the common case -- a restart of a build that
  # already migrated this database -- one query. The marker is in the
  # database, so restoring a dump from elsewhere is itself what triggers the
  # next migration.
  migrateArgs =
    lib.escapeShellArgs (
      [
        "-c"
        runtimeConf
        "db"
        "migrate"
      ]
      ++ (if dbNames != [ ] then [ (lib.concatStringsSep "," dbNames) ] else [ "--all" ])
      ++ [ "--if-needed" ]
      ++ lib.optional mg.full "--full"
      ++ lib.optionals (cfg.update != [ ]) [
        "--also"
        (lib.concatStringsSep "," cfg.update)
      ]
      ++ (
        if mg.snapshot then
          [
            "--snapshot"
            "dump"
            "--keep"
            (toString mg.snapshotRetention)
          ]
          ++ lib.optional mg.rollbackOnFailure "--rollback"
        else
          [
            "--snapshot"
            "none"
          ]
      )
      ++ lib.optional cfg.autoInit "--provision-if-empty"
      ++ lib.concatLists (
        lib.mapAttrsToList (
          name: db:
          lib.optionals (db.modules != null) [
            "--db-modules"
            "${name}=${lib.concatStringsSep "," db.modules}"
          ]
        ) cfg.databases
      )
    )
    # %d: systemd's credentials directory, expanded in ExecStart.
    + lib.optionalString (initialPassword != [ ]) " --initial-password-file %d/initial_password";
in
{
  # Names removed in 2.0.0, each with what replaced it
  # (docs/development/upgrading.md, "1.x to 2.0").
  imports = [
    # nix-devops docs/conventions.md, Database logging; frappe-nix's name.
    (lib.mkRemovedOptionModule [
      "services"
      "odoo-nix"
      "logging"
      "slowQueryMs"
    ] "Use services.odoo-nix.database.slowQueryMs (odoo-nix 2.0.0).")
    # nix-devops docs/conventions.md, Journald enablement.
    (lib.mkRemovedOptionModule [ "services" "odoo-nix" "logging" "journald" ]
      "Odoo logs to the journal natively whenever stderr is the journal stream; remove the option (odoo-nix 2.0.0)."
    )
  ];

  options.services.odoo-nix = {
    enable = mkEnableOption "Odoo (OCB + OCA) production service";

    package = mkOption {
      type = types.package;
      description = "The assembled Odoo package (builtOdoo) from the project flake.";
      example = lib.literalExpression "projectFlake.packages.x86_64-linux.default";
    };

    hardening.enable = mkOption {
      type = types.bool;
      default = true;
      description = ''
        Run odoo, odoo-migrate and odoo-init under nix-devops's
        systemd sandboxing baseline (lib.nixos.hardening): ProtectSystem=strict
        with only the state directory writable, ProtectHome, PrivateTmp,
        PrivateDevices, no capabilities, a syscall filter, and the rest of the
        baseline (nix-devops docs/conventions.md, Unit hardening). odoo
        and odoo-migrate run its chromium profile (PDF reports, rendered by
        pdfkiln) and jit profile (rtlcss), so they may map W+X memory. Every key
        is a mkDefault, so a host can relax one per unit.

        On by default since 2.0.0 (off through 1.x). Watch the first start
        after upgrading (`journalctl -u odoo-init -u odoo-migrate -u odoo`),
        especially inside a NixOS (nspawn) container, where a unit that
        cannot set up its mount namespace fails with `226/NAMESPACE` and,
        through Requires=, keeps Odoo down. `false` turns every key off.
      '';
    };

    adminCli = mkOption {
      type = types.bool;
      default = true;
      description = ''
        Install an `odoo` command for operators. From a root shell it runs as
        the service user with the service's PATH, environment and
        `environmentFiles`, so `odoo db backup|restore|migrate` behave as
        they do under odoo.service.
      '';
    };

    user = mkOption {
      type = types.str;
      default = "odoo";
    };
    group = mkOption {
      type = types.str;
      default = "odoo";
    };

    stateDir = mkOption {
      type = types.path;
      default = "/var/lib/odoo";
      description = "Stateful directory: holds the runtime odoo.conf + filestore.";
    };

    http = {
      port = mkOption {
        type = types.port;
        default = 8069;
      };
      longpollingPort = mkOption {
        type = types.port;
        default = 8072;
        description = "gevent/websocket port (set as gevent_port).";
      };
      interface = mkOption {
        type = types.str;
        default = "127.0.0.1";
        description = "HTTP bind interface (keep loopback behind nginx).";
      };
      socketPath = mkOption {
        type = types.str;
        default = "";
        example = "/run/odoo-http/http.sock";
        description = ''
          Serve Odoo's HTTP server on this unix socket instead of
          `interface`:`port`: the threaded server (`workers = 0`, which
          answers /websocket too) or the prefork workers. nginx proxies to it
          when `nginx.enable`.

          Odoo binds TCP only; the odoo_socket graft every odoo-nix
          environment carries binds the socket in its place, on 18.0 through
          20.0. A unix-socket peer has no address, so behind nginx the
          client's comes from X-Forwarded-For (proxy_mode, on with nginx).

          The socket's own mode is 0666; give it a directory of its own,
          which this module creates 0750 and owned by the service user and
          group (nginx, in the group, connects), and which is the real gate.
          It may share that directory with `longpollingSocketPath`.
        '';
      };
      longpollingSocketPath = mkOption {
        type = types.str;
        default = "";
        example = "/run/odoo-http/websocket.sock";
        description = ''
          Serve the gevent/websocket process the prefork server starts
          (`workers > 0`) on this unix socket instead of `longpollingPort`.
          nginx proxies /websocket to it when `nginx.enable`. Without workers
          there is no such process: the threaded server answers /websocket
          on `socketPath` or `port`. See `socketPath` for the directory.
        '';
      };
    };

    workers = mkOption {
      type = types.int;
      default = 2;
      description = "HTTP worker processes (0 = threaded; >0 enables multiprocess + gevent).";
    };

    maxCronThreads = mkOption {
      type = types.int;
      default = 2;
    };

    logging = {
      level = mkOption {
        type = types.enum [
          "info"
          "debug_rpc"
          "warn"
          "test"
          "critical"
          "runbot"
          "debug_sql"
          "error"
          "debug"
          "debug_rpc_answer"
          "notset"
        ];
        default = "info";
        description = "Root/default logging verbosity (log_level).";
      };
      handlers = mkOption {
        type = types.listOf (types.strMatching "^[A-Za-z0-9_.]*:[A-Z]+$");
        default = [ ];
        example = [
          "odoo.addons.my_module:DEBUG"
          "werkzeug:WARNING"
        ];
        description = ''
          Per-logger level overrides (log_handler), as "logger:LEVEL" pairs.
          An empty prefix targets the root logger. The root logger already
          defaults to INFO regardless of this list, so entries here only
          need to cover the loggers you want to override.
        '';
      };
      db = mkOption {
        type = types.either types.bool types.str;
        default = false;
        description = ''
          Mirror log records into the database (log_db). `true` (or "%d")
          logs to whichever database is active for each request; a string
          pins logging to that database name.
        '';
      };
      dbLevel = mkOption {
        type = types.enum [
          "debug"
          "info"
          "warning"
          "error"
          "critical"
        ];
        default = "warning";
        description = "Minimum level mirrored to the database (log_db_level).";
      };
      file = mkOption {
        type = types.nullOr types.path;
        default = null;
        description = ''
          Write logs to this file (logfile) instead of stderr/journald.
          Leave it null under systemd: the journal already timestamps,
          rotates and ships the log, with priorities.
          Odoo's file and stderr log handlers are mutually exclusive, so
          setting this stops Odoo's own log records from reaching
          `journalctl -u odoo` (uncaught tracebacks printed before logging
          initializes still do). The containing directory is created
          automatically, owned by `user`:`group`.
        '';
      };
      rotate = mkOption {
        type = types.bool;
        default = false;
        description = ''
          Rotate `logging.file` via `services.logrotate`. Odoo has no
          internal log rotation (removed upstream); its `WatchedFileHandler`
          instead detects when logrotate has renamed/recreated the file and
          reopens it automatically, so no reload/signal is needed. Requires
          `logging.file` to be set.
        '';
      };
      accessLog = mkOption {
        type = types.bool;
        default = true;
        description = ''
          Send nginx's request log to the journal as one JSON object per
          request (SYSLOG_IDENTIFIER=nginx_access): time, site (Host), method,
          uri, status, bytes, request_time, upstream_time, remote_addr,
          user_agent, referer. `false` turns the access log off. Only with
          `nginx.enable`.
        '';
      };
    };

    dbName = mkOption {
      type = types.nullOr types.str;
      default = null;
      description = "Pin to a single database (sets db_name + dbfilter=^name$).";
    };

    databases = mkOption {
      type = types.attrsOf (
        types.submodule {
          options.modules = mkOption {
            type = types.nullOr (types.listOf types.str);
            default = null;
            example = [
              "sale_management"
              "crm"
            ];
            description = ''
              What provisioning this database installs besides `base` (with
              `autoInit`). `null`: the modules `<stateDir>/modules.txt` lists,
              if there is one. Only the first provisioning reads it: a module
              added later is installed from Odoo's Apps screen or
              `odoo module`, as in any database.
            '';
          };
        }
      );
      default = { };
      example = lib.literalExpression ''
        {
          acme = { };
          globex.modules = [ "sale_management" ];
        }
      '';
      description = ''
        Several separate databases served by this one instance, each with its
        own users, modules, data and filestore. Sets `db_name` and a
        `dbfilter` matching exactly these, provisions the new ones
        (`autoInit`), and migrates all of them before each start: if one
        fails, those already migrated are restored and Odoo stays down.
        Removing a name stops serving that database; it is not dropped.
        Instead of `dbName`.
      '';
    };

    databaseSelector.enable = mkOption {
      type = types.bool;
      default = lib.length (lib.attrNames cfg.databases) > 1;
      defaultText = lib.literalExpression "more than one of `databases`";
      description = ''
        Offer the databases on the sign-in screen (`/web/database/selector`).
        Sets `list_db`; with `nginx.enable`, the rest of the database manager
        (`/web/database/*`, the XML-RPC `db` service) is refused at nginx.
        Needs `adminPasswordFile`: Odoo's default master password is `admin`.
      '';
    };

    initialPasswordFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = ''
        A file with the `admin` user's password in a database `autoInit`
        provisions, read through `LoadCredential`. Without it a new database
        accepts `admin` / `admin` until someone changes it. It is not applied
        to a database that already exists.
      '';
    };

    dbFilter = mkOption {
      type = types.str;
      default = "";
      description = "Explicit dbfilter regex for multi-tenant deployments (overrides dbName's).";
    };

    listDb = mkOption {
      type = types.bool;
      default = false;
      description = "Allow the database manager / db listing.";
    };

    withoutDemo = mkOption {
      type = types.bool;
      default = false;
      description = "Skip loading demo data for every installed module (`without_demo = True`).";
    };

    database = {
      createLocally = mkEnableOption "a local PostgreSQL instance (socket peer auth)";
      host = mkOption {
        type = types.str;
        default = "127.0.0.1";
      };
      port = mkOption {
        type = types.port;
        default = 5432;
      };
      user = mkOption {
        type = types.str;
        default = "odoo";
      };
      passwordFile = mkOption {
        type = types.nullOr types.path;
        default = null;
        description = "File with the DB password (merged into odoo.conf at activation). Null = socket peer auth.";
      };
      extensions = mkOption {
        type = types.functionTo (types.listOf types.package);
        default = _: [ ];
        example = lib.literalExpression "ps: [ ps.postgis ]";
        description = ''
          PostgreSQL extensions to build into the local server
          (`services.postgresql.extensions`). Only meaningful with
          `createLocally`; a remote server ships whatever it was built with.
        '';
      };
      slowQueryMs = mkOption {
        type = types.nullOr types.ints.unsigned;
        default = null;
        example = 500;
        description = ''
          Log every statement that runs at least this many milliseconds
          (PostgreSQL's `log_min_duration_statement`); `0` logs all of them.
          Only with `database.createLocally`.
        '';
      };
      ensureExtensions = mkOption {
        type = types.listOf types.str;
        default = [ ];
        example = [
          "postgis"
          "postgis_topology"
        ];
        description = ''
          Extensions to `CREATE EXTENSION IF NOT EXISTS` in `dbName` (or each of
          `databases`) after the
          local server comes up. Unlike the dev shell, the Odoo role here is
          not a superuser, so a module that expects to create an untrusted
          extension itself (OCA's `base_geoengine`, whose `pre_init_hook`
          creates `postgis` and `postgis_topology`) needs them created here,
          as the `postgres` superuser, first. Requires `createLocally` and a
          pinned `dbName` or `databases`.
        '';
      };
    };

    adminPasswordFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "File with the database-manager master password (admin_passwd).";
    };

    settings = mkOption {
      type = settingsType;
      default = { };
      description = ''
        odoo.conf, as Nix (NixOS RFC 42): one attribute per INI section, in
        Odoo's own key spelling. `options` is `[options]`; any other
        attribute is a section of its own, for a server-wide module that
        reads one. No secrets: this lands in the Nix store (use
        `adminPasswordFile`, `database.passwordFile` or `environmentFiles`).

        The module sets what it computes from its other options into
        `options`, so this shows the effective file. Most keys are set with
        `mkDefault` and a plain value here wins; `addons_path` and `db_user`
        are the module's (change `package` or `database.user`, or use
        `mkForce`). Values render as Odoo reads them: `true`/`false` as
        `True`/`False`, a list as one comma-separated value, `null` as no
        key at all.

        1.0's flat form, `settings.<key> = value`, is refused since 2.0.0:
        write `settings.options.<key>`.
      '';
      example = lib.literalExpression ''
        {
          options = {
            limit_time_cpu = 600;
            proxy_mode = true;
            server_wide_modules = [ "base" "web" "queue_job" ];
          };
          queue_job.channels = "root:2";
        }
      '';
    };

    update = mkOption {
      type = types.listOf types.str;
      default = [ ];
      description = ''
        Modules to update on every deploy even when their code is unchanged
        (passed to the migration as `--also`). Rarely needed: migrate.* already
        updates every module whose code or version changed. Requires a pinned
        dbName.
      '';
    };

    autoInit = mkOption {
      type = types.bool;
      default = cfg.databases != { };
      defaultText = lib.literalExpression "databases != { }";
      description = ''
        Install `base` into the pinned database, or each of `databases`, when
        it has no Odoo schema yet (first boot). Without it, an uninitialised
        database is left alone and odoo.service starts anyway, so a database
        can be restored into it.
      '';
    };

    # nix-devops's shared migrate.{enable,snapshot,rollbackOnFailure,
    # snapshotRetention} (nix-devops docs/conventions.md, Migrate on deploy), plus odoo-nix's
    # own full and timeout. odoo-migrate.service runs before every start of
    # odoo.service and updates the modules whose code changed (content
    # checksums recorded in the database, the same ones OCA
    # module_auto_update uses) or whose manifest version is ahead of the
    # database; the first run on a database with no recorded checksums updates
    # everything once. The snapshot is the database alone: attachments are
    # content-addressed and only ever added, so a migration never needs the
    # filestore rolled back. Requires the CLI package (the project flake's
    # `packages.default`).
    migrate =
      odooNixBase.nixos.migrate.options {
        what = "`odoo db migrate` (odoo-migrate.service, before every start of odoo.service, which does not start if it fails)";
        dumpTool = "pg_dump, custom format";
        where = "per database, under `<data_dir>/backups/<db>/premigrate/`";
      }
      // {
        full = mkOption {
          type = types.bool;
          default = false;
          description = "Update every installed module (`-u all`) on each new build instead of only the changed ones.";
        };
        timeout = mkOption {
          type = types.str;
          default = "infinity";
          example = "30min";
          description = ''
            TimeoutStartSec for odoo-migrate.service. A first migration of a large
            database updates every module and can take many minutes; killing it
            part-way leaves a half-updated schema for the rollback to undo.
          '';
        };
      };

    nginx = {
      enable = mkEnableOption "an nginx reverse proxy for Odoo";
      domain = mkOption {
        type = types.str;
        default = "";
        description = "Server name (FQDN) for the nginx virtualHost. Not required when socketPath is set.";
      };
      clientMaxBodySize = mkOption {
        type = types.str;
        default = "64m";
        description = ''
          `client_max_body_size` for the Odoo vhost. NixOS's nginx default is
          10m, which is below what Odoo itself accepts (128 MiB) and below the
          25 MiB a Cloudflare Email Routing message can weigh when a Worker
          pushes it to the `mail_cloudflare` inbound webhook. Scoped to this
          vhost so other sites on the same host keep their own limit.
        '';
      };
      socketPath = mkOption {
        type = types.str;
        default = "";
        example = "/run/odoo/nginx.sock";
        description = ''
          Serve the nginx vhost over this unix socket instead of a TCP port, for
          a co-located reverse proxy or tunnel connector that terminates TLS.
          With `http.socketPath` (and `http.longpollingSocketPath` under
          workers) nginx reaches Odoo over unix sockets too, so nothing
          listens on TCP.

          Implies the public scheme is https: `X-Forwarded-Proto` is set
          accordingly and the client IP is taken from `CF-Connecting-IP`, since a
          unix socket has no peer address.

          nginx chmods its unix listen sockets to 0666, so the socket file does
          not restrict access. Give it its own directory; this module creates
          that 0770 and owned by the service user and group (nginx, in the
          group, creates the socket there), which is the real gate.
        '';
      };
      xSendfile = mkOption {
        type = types.bool;
        default = false;
        description = ''
          Let nginx send filestore attachments instead of an Odoo worker.
          Sets Odoo's `x_sendfile`: a download (`/web/content`, `/web/image`)
          is still authorized by Odoo, which answers with an empty body and
          `X-Accel-Redirect: /web/filestore/<db>/<path>`; nginx serves that
          file from `<stateDir>/data/filestore` through an `internal`
          location, keeping Odoo's own headers (Content-Type,
          Content-Disposition, Content-Security-Policy, caching). A request
          for `/web/filestore/` from outside is a 404.

          nginx joins the service's group to read the filestore, which Odoo
          creates group-readable; sessions and the runtime odoo.conf stay
          private to the service user.

          Off by default: with it on, anything that talks to Odoo's port
          directly rather than through this nginx gets those empty bodies.
        '';
      };
    };

    # The project's browser tests on a timer, inside this host (nix-devops's
    # lib.playwright runner; odoo-nix docs/development/browser-tests.md). The
    # suite opens https://<hostname>, which the browser and the test process
    # both send to a loopback-only TLS listener of the vhost (127.0.0.1:443,
    # a certificate made at boot): no request leaves the host.
    e2e = {
      enable = mkEnableOption "the project's browser tests on a timer (needs nginx.enable)";
      package = mkOption {
        type = types.package;
        example = lib.literalExpression "inputs.myproject.packages.x86_64-linux.e2e";
        description = "The suite: the project flake's packages.e2e.";
      };
      name = mkOption {
        type = types.str;
        default = "odoo";
        description = "The suite's name: its units are e2e-<name>, its metrics' `suite` label.";
      };
      hostname = mkOption {
        type = types.str;
        default = cfg.nginx.domain;
        defaultText = lib.literalExpression "config.services.odoo-nix.nginx.domain";
        example = "erp.example.com";
        description = "The public name the tests open, as https://<hostname>.";
      };
      grep = mkOption {
        type = types.nullOr types.str;
        default = "@prod";
        description = "The tag of the tests that run here; null for every test (a database with the demo users only).";
      };
      schedule = mkOption {
        type = types.str;
        default = "*:0/30";
        description = "When to run, as systemd.time(7) OnCalendar.";
      };
      block = mkOption {
        type = types.listOf types.str;
        default = [ ];
        description = "Hosts the browser never reaches: analytics a run would otherwise count.";
      };
      environmentFile = mkOption {
        type = types.nullOr types.path;
        default = null;
        description = "VAR=value lines for the suite: the sign-in of the user the `@prod` tests run as.";
      };
      metricsDir = mkOption {
        type = types.nullOr types.str;
        default = null;
        example = "/var/lib/prometheus-node-exporter-text";
        description = "Where the run writes <name>.prom for node_exporter's textfile collector.";
      };
    };

    extraEnv = mkOption {
      type = types.attrsOf types.str;
      default = { };
    };

    environmentFiles = mkOption {
      type = types.listOf types.path;
      default = [ ];
      example = lib.literalExpression "[ config.age.secrets.odoo-backup.path ]";
      description = ''
        Files of `KEY=value` lines handed to the `odoo` and `odoo-migrate`
        units as systemd `EnvironmentFile=`s, so secrets never enter the Nix
        store. This is how an `fs.storage` configured with
        `eval_options_from_env` (e.g. the `auto_backup_fs_storage` module's
        `odoo_backup` storage) gets its `BACKUPS_URL`, `BACKUPS_ACCESS_KEY`,
        `BACKUPS_SECRET_KEY`, `BACKUPS_BUCKET` and `BACKUPS_PREFIX`.

        With agenix, point it at the same ciphertext the developers decrypt for
        `odoo db restore`, exported by the project flake:

            age.secrets.odoo-backup.file =
              inputs.myproject.lib.secrets.files.odoo_backup_access;
            services.odoo-nix.environmentFiles = [ config.age.secrets.odoo-backup.path ];

        (The host's key must be in the project's `odoo-nix.secrets.hostRecipients`.)
      '';
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages = lib.optional cfg.adminCli adminCli;

    # odoo.conf's [options] from the module's own options (no secrets: those
    # are appended by odoo-init).
    services.odoo-nix.settings.options = lib.mkMerge [
      # The module's: the assembled package's addons (the only path to the
      # project's modules), and the role the local PostgreSQL was set up for
      # (ensureUsers, peer auth, the database's owner). Normal priority, so
      # a second value is a conflict, not a silent override: change
      # `package` or `database.user`, or use mkForce.
      {
        addons_path = cfg.package.passthru.addonsPath "${cfg.package}";
        db_user = cfg.database.user;
      }
      # Everything else is a default a host may override in settings.options.
      (lib.mapAttrs (_: lib.mkDefault) (
        {
          # Under the state directory; movable (hardening's ReadWritePaths
          # and nginx's x_sendfile alias follow it).
          data_dir = "${cfg.stateDir}/data";
          http_interface = cfg.http.interface;
          http_port = cfg.http.port;
          gevent_port = cfg.http.longpollingPort;
          inherit (cfg) workers;
          max_cron_threads = cfg.maxCronThreads;
          proxy_mode = cfg.nginx.enable;
          list_db = cfg.listDb || selector;
          log_level = cfg.logging.level;
          log_db_level = cfg.logging.dbLevel;
        }
        // lib.optionalAttrs xSendfile { x_sendfile = true; }
        # Socket auth means no db_host/db_port at all: absent keys fall back
        # to Odoo's defaults (the unix socket) on every series, where a
        # literal "False" was coerced to a falsy bool by 18.0 and is skipped
        # with a warning by 19.0.
        // lib.optionalAttrs (!socketAuth) {
          db_host = cfg.database.host;
          db_port = cfg.database.port;
        }
        # log_db is a database *name*; "%d" is Odoo's spelling for "the
        # current request's database", so that is what `true` renders as.
        # Absent when off.
        // lib.optionalAttrs (cfg.logging.db != false) {
          log_db = if cfg.logging.db == true then "%d" else cfg.logging.db;
        }
        // lib.optionalAttrs (dbNames != [ ]) { db_name = lib.concatStringsSep "," dbNames; }
        # An explicit dbFilter wins over the named databases'.
        // lib.optionalAttrs (dbNames != [ ] || cfg.dbFilter != "") {
          dbfilter = if cfg.dbFilter != "" then cfg.dbFilter else dbNameFilter;
        }
        # True, not "all": 18.0 only tests the option's truthiness, 19.0
        # made it a boolean that warns about anything else.
        // lib.optionalAttrs cfg.withoutDemo { without_demo = true; }
        // lib.optionalAttrs (cfg.logging.handlers != [ ]) { log_handler = cfg.logging.handlers; }
        // lib.optionalAttrs (cfg.logging.file != null) { logfile = cfg.logging.file; }
      ))
    ];

    assertions = [
      {
        assertion = !e2eOn || (cfg.nginx.enable && cfg.e2e.hostname != "");
        message = "services.odoo-nix.e2e.enable needs nginx.enable, and e2e.hostname (by default nginx.domain): the tests open https://<hostname> on the vhost's loopback listener.";
      }
      {
        # 1.0's flat settings (see flatKeys): one message for all of them.
        assertion = flatDefs == [ ];
        message = ''
          services.odoo-nix.settings is odoo.conf by section (NixOS RFC 42): an
          [options] key is settings.options.<key>, and 1.0's flat form was removed
          in odoo-nix 2.0.0. Rename
          ${lib.concatStrings (
            lib.unique (
              map (d: "  settings.${d.k} -> settings.options.${d.k}  (${toString d.file})\n") flatDefs
            )
          )}'';
      }
      {
        assertion = cfg.update == [ ] || dbNames != [ ];
        message = "services.odoo-nix.update requires a pinned dbName or databases.";
      }
      {
        assertion = !cfg.autoInit || dbNames != [ ];
        message = "services.odoo-nix.autoInit requires a pinned dbName or databases.";
      }
      {
        assertion = cfg.dbName == null || cfg.databases == { };
        message = "services.odoo-nix: set dbName (one database) or databases (several), not both.";
      }
      {
        # Odoo's own rule for a database's name.
        assertion = lib.all (n: builtins.match "[a-zA-Z0-9][a-zA-Z0-9_.-]+" n != null) (
          lib.attrNames cfg.databases
        );
        message = "services.odoo-nix.databases: a database's name is letters, digits, `_`, `.` and `-`, starting with a letter or digit, at least two characters.";
      }
      {
        assertion = cfg.databases == { } || mg.enable;
        message = "services.odoo-nix.databases needs migrate.enable: the migration is what provisions and updates each database.";
      }
      {
        assertion = cfg.autoInit || lib.all (db: db.modules == null) (lib.attrValues cfg.databases);
        message = "services.odoo-nix.databases.<name>.modules is what autoInit installs: with autoInit = false it does nothing.";
      }
      {
        assertion = !selector || cfg.adminPasswordFile != null;
        message = "services.odoo-nix.databaseSelector needs adminPasswordFile: it switches list_db on, and Odoo's default master password is `admin`.";
      }
      {
        # The raw builtOdoo tree has only odoo-bin, not `odoo db migrate`.
        assertion = !mg.enable || cfg.package.passthru ? builtOdoo;
        message =
          "services.odoo-nix.migrate needs the odoo CLI package -- set package to the project flake's"
          + " `packages.default` (lib/cli.nix), not the raw builtOdoo tree, or set migrate.enable = false.";
      }
      {
        assertion = !cfg.nginx.enable || cfg.nginx.domain != "" || nginxSocket;
        message = "services.odoo-nix.nginx.enable requires nginx.domain (or nginx.socketPath, which needs no server name).";
      }
      {
        assertion = !cfg.logging.rotate || cfg.logging.file != null;
        message = "services.odoo-nix.logging.rotate requires logging.file to be set.";
      }
      {
        assertion = cfg.database.ensureExtensions == [ ] || (cfg.database.createLocally && dbNames != [ ]);
        message = "services.odoo-nix.database.ensureExtensions requires database.createLocally and a pinned dbName or databases.";
      }
    ]
    # nginx chmods its listen socket to 0666, so the directory around it is
    # what keeps it private.
    ++ sockets.assertions
    ++ [
      {
        assertion =
          let
            set = lib.filter (p: p != "") [
              cfg.nginx.socketPath
              cfg.http.socketPath
              cfg.http.longpollingSocketPath
            ];
          in
          lib.unique set == set;
        message = "services.odoo-nix: nginx.socketPath, http.socketPath and http.longpollingSocketPath must be different paths.";
      }
    ];

    warnings =
      lib.optional (longpollingSocket && workers == 0) ''
        services.odoo-nix.http.longpollingSocketPath is set, but workers = 0 starts
        no gevent process to listen on it: the threaded server answers /websocket
        on http.socketPath (or http.port). Unset it, or set workers.
      ''
      ++ lib.optional (selector && !cfg.nginx.enable) ''
        services.odoo-nix.databaseSelector without nginx.enable leaves the database
        manager reachable, protected by the master password alone. Refuse
        /web/database/* (all but /web/database/selector) and /xmlrpc/db at your
        own proxy.
      ''
      ++ lib.optional (selector && cfg.autoInit && cfg.initialPasswordFile == null) ''
        services.odoo-nix: a database provisioned now accepts admin / admin, and
        the selector lists it to anyone. Set initialPasswordFile, or change the
        password as soon as it is up.
      '';

    users.users = lib.mkMerge [
      (mkIf (cfg.user == "odoo") {
        odoo = {
          isSystemUser = true;
          inherit (cfg) group;
          home = cfg.stateDir;
        };
      })
      # nginx needs group membership to traverse the socket directories (its
      # own 0770, Odoo's 0750), and the 0750 state directory down to the
      # filestore for x_sendfile.
      (mkIf (cfg.nginx.enable && (nginxSocket || httpSocket || longpollingSocket || xSendfile)) {
        nginx.extraGroups = [ cfg.group ];
      })
    ];
    users.groups = mkIf (cfg.group == "odoo") { odoo = { }; };

    systemd.tmpfiles.rules = [
      "d ${cfg.stateDir} 0750 ${cfg.user} ${cfg.group} -"
      "d ${cfg.stateDir}/data 0750 ${cfg.user} ${cfg.group} -"
      # Backups and pre-migrate snapshots (`odoo db backup|migrate`, and OCA
      # auto_backup's default folder) are whole databases. nginx joins
      # cfg.group for the socket and the filestore, so this directory, unlike
      # data/, is owner-only. `d` also tightens one that already exists.
      "d ${cfg.stateDir}/data/backups 0700 ${cfg.user} ${cfg.group} -"
    ]
    # 0770, not 0750: nginx *creates* its listen socket in here and is only a
    # group member (added to cfg.group below), so it needs group write on the
    # directory, not just traversal. The directory is the access gate because
    # nginx chmods the socket itself to 0666.
    ++ sockets.tmpfiles
    # Odoo's own os.makedirs() fallback for logfile's parent dir silently
    # reverts to stderr logging on PermissionError under a non-root user, so
    # pre-create it with the right owner.
    ++ lib.optional (
      cfg.logging.file != null
    ) "d ${builtins.dirOf cfg.logging.file} 0750 ${cfg.user} ${cfg.group} -";

    systemd.services.odoo-init = {
      description = "Initialize Odoo runtime config for ${cfg.package.name}";
      wantedBy = [ "multi-user.target" ];
      before = [ "odoo.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        User = cfg.user;
        Group = cfg.group;
        ExecStart = mkInitScript;
        LoadCredential = map (c: "${c.name}:${c.file}") credentials;
      }
      # It writes the runtime conf into the state directory and opens no
      # socket of its own.
      // harden {
        readWritePaths = [ cfg.stateDir ];
        addressFamilies = [ "AF_UNIX" ];
      }
      // journalFields "init";
    };

    # A oneshot WITHOUT RemainAfterExit: it goes back to inactive when it
    # finishes, so odoo.service's Requires= starts it again on every start of
    # odoo.service -- a deploy (switch-to-configuration stops odoo.service
    # when its unit changes and starts it again), a reboot, `nomad job
    # restart`, a restart after restoring a dump. With odoo.service stopped
    # while it runs, no worker, cron or queue_job runner touches the database
    # mid-update. A no-op start costs one query (--if-needed).
    systemd.services.odoo-migrate = mkIf mg.enable {
      description = "Migrate the Odoo database to ${cfg.package.name}";
      after = [
        "network.target"
        "odoo-init.service"
      ]
      ++ lib.optional cfg.database.createLocally "postgresql.target";
      requires = [
        "odoo-init.service"
      ]
      ++ lib.optional cfg.database.createLocally "postgresql.target";
      path = runtimePath;
      environment = serviceEnv;
      serviceConfig = {
        Type = "oneshot";
        User = cfg.user;
        Group = cfg.group;
        WorkingDirectory = cfg.stateDir;
        TimeoutStartSec = mg.timeout;
        EnvironmentFile = cfg.environmentFiles;
        ExecStart = "${cfg.package}/bin/odoo ${migrateArgs}";
        LoadCredential = map (c: "${c.name}:${c.file}") initialPassword;
      }
      // odooHardening
      // journalFields "migrate";
    };

    systemd.services.odoo = {
      description = "Odoo (OCB + OCA) server";
      wantedBy = [ "multi-user.target" ];
      after = [
        "network.target"
        "odoo-init.service"
      ]
      # postgresql.target, not .service: ensureUsers/ensureDatabases run in
      # postgresql-setup.service, which only the target orders after (nixpkgs
      # postgresql.md: "run this service after postgresql.target"). The
      # migration (or autoInit's `-i base`) would otherwise race the role
      # creation.
      ++ lib.optional cfg.database.createLocally "postgresql.target"
      ++ lib.optional mg.enable "odoo-migrate.service";
      # Requires, not only After: new code must never serve a schema it was
      # not migrated to. A failed migration has been rolled back to the old
      # schema, and the new code on top of it fails in ways nothing reports
      # (a paused job runner, a missing column on one screen) -- so Odoo stays
      # down instead, and the failure is the unit's.
      requires = [
        "odoo-init.service"
      ]
      ++ lib.optional cfg.database.createLocally "postgresql.target"
      ++ lib.optional mg.enable "odoo-migrate.service";

      path = runtimePath;
      environment = serviceEnv // socketEnv;

      serviceConfig = {
        User = cfg.user;
        Group = cfg.group;
        WorkingDirectory = cfg.stateDir;
        EnvironmentFile = cfg.environmentFiles;
        # Only with migrate disabled: odoo-migrate handles both autoInit
        # (--provision-if-empty) and update (--also) otherwise. The legacy
        # path runs `-i base` once (stamp file) and `odoo db upgrade` on every
        # start, with no change detection and no snapshot.
        ExecStartPre = lib.optional (!mg.enable && (cfg.autoInit || cfg.update != [ ])) (
          pkgs.writeShellScript "odoo-service-start-pre" (
            ''
              set -euo pipefail
            ''
            + optionalString cfg.autoInit ''
              STAMP="${cfg.stateDir}/.odoo-nix-initialized"
              if [ ! -e "$STAMP" ]; then
                ${cfg.package}/bin/odoo -c ${runtimeConf} -d ${toString cfg.dbName} -i base --stop-after-init
                touch "$STAMP"
              fi
            ''
            + optionalString (cfg.update != [ ]) ''
              ${cfg.package}/bin/odoo -c ${runtimeConf} db upgrade ${lib.concatStringsSep "," cfg.update} ${toString cfg.dbName}
            ''
          )
        );
        ExecStart = "${cfg.package}/bin/odoo -c ${runtimeConf}";
        Restart = "always";
        RestartSec = "5";
      }
      // webHardening
      # SyslogIdentifier=odoo-web: otherwise each Exec line's own executable
      # name (ExecStartPre's is a generated script's), which follows the
      # package, not the role -- stable names are what a query can key on.
      // journalFields "web";
    };

    # Odoo has no internal log rotation; its WatchedFileHandler detects when
    # an external tool renames/recreates the log file (by inode) and reopens
    # it, so no reload/signal is needed here — logrotate's default "rename +
    # recreate" behavior is exactly the cooperation contract it expects.
    services.logrotate = mkIf cfg.logging.rotate {
      enable = true;
      settings.${cfg.logging.file} = {
        frequency = "daily";
        rotate = 14;
        compress = true;
        missingok = true;
        notifempty = true;
        create = "0640 ${cfg.user} ${cfg.group}";
      };
    };

    services.postgresql = mkIf cfg.database.createLocally {
      enable = true;
      extensions = cfg.database.extensions;
      ensureDatabases = pgDatabases;
      ensureUsers = [
        {
          name = cfg.database.user;
          # nixpkgs' ensureDBOwnership asserts that the database is named
          # after the role. A project whose dbName differs ("myshop" owned by
          # "odoo") gets the ownership transferred below instead.
          ensureDBOwnership = lib.elem cfg.database.user pgDatabases;
          ensureClauses.createdb = true;
        }
      ];
      # journald already stamps time and PID (nixpkgs' default prefix is
      # "[%p] "); what it cannot know is which database and role a line is
      # about. mkDefault: a host that wants its own prefix just sets it.
      settings = {
        log_line_prefix = lib.mkDefault "%d %u ";
      }
      // lib.optionalAttrs (cfg.database.slowQueryMs != null) {
        log_min_duration_statement = cfg.database.slowQueryMs;
      };
    };

    # The upstream units this module turns on serve this instance alone, so
    # they carry its journal fields too (see journalFields), and keep their
    # own SyslogIdentifiers.
    systemd.services.postgresql.serviceConfig.LogExtraFields =
      mkIf cfg.database.createLocally (journalFields "db").LogExtraFields;
    systemd.services.postgresql-setup.serviceConfig.LogExtraFields =
      mkIf cfg.database.createLocally (journalFields "db").LogExtraFields;
    systemd.services.nginx.serviceConfig.LogExtraFields = mkIf cfg.nginx.enable (journalFields "nginx")
    .LogExtraFields;

    # postgresql-setup runs as the postgres superuser and already owns
    # ensureDatabases; append so the database exists before the extensions go
    # into it. `IF NOT EXISTS` keeps it idempotent across restarts, and the
    # Odoo role owning the database is what lets it use them afterwards.
    systemd.services.postgresql-setup.script = mkIf (cfg.database.createLocally && pgDatabases != [ ]) (
      lib.mkAfter (
        lib.concatMapStrings (
          db:
          lib.optionalString (db != cfg.database.user) ''
            psql -tAc 'ALTER DATABASE "${db}" OWNER TO "${cfg.database.user}"'
          ''
          + lib.concatMapStrings (ext: ''
            psql -d '${db}' -tAc 'CREATE EXTENSION IF NOT EXISTS "${ext}"'
          '') cfg.database.ensureExtensions
        ) pgDatabases
      )
    );

    # On, with the recommended proxy and gzip settings; the error log over
    # syslog, so each line keeps its severity (on stderr every line is info;
    # a mkDefault, so the host may send it elsewhere); the access log as one
    # JSON object per request, to the journal under
    # SYSLOG_IDENTIFIER=nginx_access, at the http level so every server block
    # inherits it (nix-devops's lib.nixos.nginx).
    services.nginx = mkIf cfg.nginx.enable (
      nginx.serviceDefaults { inherit (cfg.logging) accessLog; }
      // {
        upstreams.odoo = nginx.upstream {
          inherit (cfg.http) socketPath;
          inherit (cfg.http) port;
        };
        upstreams.odoochat = nginx.upstream {
          socketPath = cfg.http.longpollingSocketPath;
          port = cfg.http.longpollingPort;
        };
        # In socket mode the client's address comes from Cloudflare's header
        # (a unix socket has no peer address), and each location sets the
        # complete header set in place of the recommended include, whose
        # $scheme is wrong behind a connector that ended TLS.
        virtualHosts.${vhostName} =
          nginx.vhost {
            inherit (cfg.nginx) socketPath;
            extraConfig = ''
              client_max_body_size ${cfg.nginx.clientMaxBodySize};
            '';
          }
          // {
            locations = odooLocations;
          };
        # The browser tests' way in (e2e): the same locations under the public
        # name, on loopback only, over TLS with the boot-time certificate, so a
        # test sees https, the Secure cookies and the redirects production
        # serves. The proxy headers say https whatever the listener.
        virtualHosts."${vhostName}-e2e" = mkIf e2eOn {
          serverName = cfg.e2e.hostname;
          listen = [
            {
              addr = "127.0.0.1";
              port = 443;
              ssl = true;
            }
          ];
          onlySSL = true;
          sslCertificate = "${e2eTlsDir}/cert.pem";
          sslCertificateKey = "${e2eTlsDir}/key.pem";
          extraConfig = ''
            client_max_body_size ${cfg.nginx.clientMaxBodySize};
          '';
          locations = odooLocations;
        };
      }
    );

    systemd.services.odoo-e2e-tls = mkIf e2eOn {
      description = "A self-signed certificate for the browser tests' loopback listener";
      wantedBy = [ "nginx.service" ];
      before = [ "nginx.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        StateDirectory = "odoo-e2e-tls";
        StateDirectoryMode = "0750";
        Group = config.services.nginx.group;
      };
      script = ''
        cd ${e2eTlsDir}
        if [ ! -s cert.pem ] || ! ${pkgs.openssl}/bin/openssl x509 -in cert.pem -noout -checkend 86400 \
          || ! ${pkgs.openssl}/bin/openssl x509 -in cert.pem -noout -ext subjectAltName | grep -qF "DNS:${cfg.e2e.hostname}"; then
          ${pkgs.openssl}/bin/openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
            -subj "/CN=${cfg.e2e.hostname}" -addext "subjectAltName=DNS:${cfg.e2e.hostname}" \
            -keyout key.pem -out cert.pem 2>/dev/null
        fi
        chgrp ${config.services.nginx.group} key.pem cert.pem
        chmod 0640 key.pem cert.pem
      '';
    };

    services.e2e.suites = mkIf e2eOn {
      ${cfg.e2e.name} = {
        inherit (cfg.e2e)
          package
          grep
          schedule
          block
          environmentFile
          metricsDir
          ;
        baseURL = "https://${cfg.e2e.hostname}";
        resolve = [ "${cfg.e2e.hostname}=127.0.0.1" ];
      };
    };
  };
}
