# Which file a locked package is installed from on a Mac (python-devops-nix's
# lib.python.newerMacosWheels, composed in lib/python.nix): a wheel for a newer
# macOS than nixpkgs' SDK where the lock has no wheel the SDK takes, rather than
# the sdist; anything the SDK takes, or anything off a Mac, as uv2nix chose it.
# Over tests/fixtures/newer-macos-wheels.
#
# Pure evaluation, against an aarch64-darwin and an x86_64-linux package set
# whatever the system this runs on, so { name = { expected; actual; }; } for
# lib.checks.mk's `eval`.
{
  lib,
  inputs,
}:
let
  setFor =
    system:
    let
      sysPkgs = import inputs.nixpkgs { inherit system; };
    in
    (import ../lib/python.nix {
      pkgs = sysPkgs;
      inherit lib;
      python = sysPkgs.python314;
      workspaceRoot = ./fixtures/newer-macos-wheels;
      projectName = "odoo-nix-newer-macos-wheels";
      inherit (inputs) pyproject-nix pyproject-build-systems uv2nix;
      pythonLib = inputs.python-devops-nix.lib.python;
    }).pythonSet;

  # The file a package's src fetches, by its name.
  fileOf = set: name: baseNameOf (builtins.head set.${name}.src.urls);

  mac = setFor "aarch64-darwin";
  linux = setFor "x86_64-linux";
in
{
  newer-macos-wheels = {
    expected = {
      # Only a macOS 15 wheel: that wheel, not the sdist.
      macLate = "late_mac-1.0-cp314-cp314-macosx_15_0_arm64.whl";
      # A wheel the SDK takes: as uv2nix chose it.
      macEarly = "early_mac-1.0-cp314-cp314-macosx_11_0_arm64.whl";
      # No macOS wheel at all: the sdist.
      macNone = "no_mac-1.0.tar.gz";
      # Off a Mac: untouched.
      linuxLate = "late_mac-1.0-cp314-cp314-manylinux_2_28_x86_64.whl";
    };
    actual = {
      macLate = fileOf mac "late-mac";
      macEarly = fileOf mac "early-mac";
      macNone = fileOf mac "no-mac";
      linuxLate = fileOf linux "late-mac";
    };
  };
}
