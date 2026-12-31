# Top-level flake-parts module for odoo-nix.
# Imports sub-modules and defines the option namespace.
{ inputs, ... }:
{
  imports = [
    # devenv, at the revision nix-devops pins and tests, with its native process
    # manager (nix-devops docs/conventions.md, Process manager).
    inputs.nix-devops.flakeModules.devenv
    # Imports agenix-shell's flake module itself (lib.secrets.mkModule).
    ./secrets.nix
    ./devenv.nix
    ./containers.nix
  ];
  # NOTE: ./nixos.nix is a standalone NixOS module, not a flake-parts module.
  # It is surfaced via flake.nixosModules.default (see ../flake.nix), so it must
  # NOT be imported here.
}
