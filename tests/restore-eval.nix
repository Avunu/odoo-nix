# Evaluation-level assertions over the dev shell's restore options
# (modules/devenv.nix, odoo-nix.restore.* and odoo-nix.devData.*): what reaches the `odoo` CLI's
# environment (the old `restore.attachments` is tests/removed-eval.nix's). A
# consumer's flake is evaluated through lib.mkFlake and only the shell's env
# is read, so nothing is built. Same `pairs` shape as eval.nix; flake.nix turns
# each into a named check (lib.checks.mk's `eval`).
{
  pkgs,
  inputs,
  mkFlake,
}:
let
  inherit (pkgs.stdenv.hostPlatform) system;

  shellEnv =
    options:
    (mkFlake
      {
        inputs.self = {
          outPath = ../.;
          inherit inputs;
        };
      }
      {
        debug = true;
        systems = [ system ];
        imports = [ ../modules/flake-module.nix ];
        perSystem.odoo-nix = {
          enable = true;
          name = "acme";
          workspaceRoot = ./fixtures/19.0;
          coreSource = inputs.ocb-19;
          odooSeries = "19.0";
          python = pkgs.python312;
        }
        // options;
      }
    ).allSystems.${system}.config.devenv.shells.default.env;

  restoreEnv =
    restore:
    let
      env = shellEnv { inherit restore; };
    in
    {
      inherit (env)
        ODOO_NIX_RESTORE_FILES
        ODOO_NIX_RESTORE_MIGRATE
        ODOO_NIX_RESTORE_NEUTRALIZE
        ODOO_NIX_RESTORE_REQUIRE_DEVGUARD
        ;
    };
in
{
  # Migrate after restore, neutralise and refuse without devguard: on.
  # Mirroring object-store files: off.
  restore-defaults = {
    expected = {
      ODOO_NIX_RESTORE_FILES = "0";
      ODOO_NIX_RESTORE_MIGRATE = "1";
      ODOO_NIX_RESTORE_NEUTRALIZE = "1";
      ODOO_NIX_RESTORE_REQUIRE_DEVGUARD = "1";
    };
    actual = restoreEnv { };
  };
  restore-options = {
    expected = {
      ODOO_NIX_RESTORE_FILES = "1";
      ODOO_NIX_RESTORE_MIGRATE = "0";
      ODOO_NIX_RESTORE_NEUTRALIZE = "0";
      ODOO_NIX_RESTORE_REQUIRE_DEVGUARD = "0";
    };
    actual = restoreEnv {
      files = true;
      migrate = false;
      neutralize = false;
      requireDevguard = false;
    };
  };
  # `odoo db pull`: nothing without a service; its name for the project is the
  # project's own unless told.
  dev-data-unset = {
    expected = false;
    actual = shellEnv { } ? ODOO_NIX_DEV_DATA_URL;
  };
  dev-data = {
    expected = [
      "https://dev-data.example.com"
      "acme"
      "odoo-acme"
    ];
    actual =
      let
        env =
          devData:
          shellEnv {
            devData = {
              url = "https://dev-data.example.com";
            }
            // devData;
          };
      in
      [
        (env { }).ODOO_NIX_DEV_DATA_URL
        (env { }).ODOO_NIX_DEV_DATA_PROJECT
        (env { project = "odoo-acme"; }).ODOO_NIX_DEV_DATA_PROJECT
      ];
  };
}
