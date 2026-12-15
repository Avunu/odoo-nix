# `nix run .#relock-odoo-ls`: regenerate lib/odoo-ls-Cargo.lock against the
# pinned odoo-ls-src input. Needs network (crates.io + the git dependency
# repos) and so runs on the developer's machine, never in a check -- a
# drifted or force-pushed lockfile instead simply fails `nix build .#odoo-ls`
# outright, which is the lighter-weight equivalent of OCB's lock-fresh-<major>
# check for this input. odoo-ls does not commit a Cargo.lock upstream
# (gitignored there), so this is the only way odoo-nix's copy gets refreshed.
{
  pkgs,
  src,
}:
pkgs.writeShellApplication {
  name = "odoo-nix-relock-odoo-ls";
  runtimeInputs = [
    pkgs.cargo
    pkgs.rustc
    pkgs.coreutils
  ];
  text = ''
    root="$(git rev-parse --show-toplevel)"
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT

    cp -r --no-preserve=mode "${src}/server" "$work/server"
    (
      cd "$work/server"
      echo "==> cargo generate-lockfile (odoo-ls @ ${src})"
      cargo generate-lockfile
      # generate-lockfile takes the newest semver-compatible release of every
      # crate. oxc_schemars_derive 0.8.27 emits calls into oxc-schemars that
      # 0.8.27 of that crate does not have, and oxc_linter (odoo-ls 1.6's JS
      # linter) then fails with 1400 errors. oxc's own Cargo.lock at the tag
      # odoo-ls uses pairs it with 0.8.26: take that.
      echo "==> cargo update oxc_schemars_derive --precise 0.8.26"
      cargo update -p oxc_schemars_derive --precise 0.8.26
    )
    cp "$work/server/Cargo.lock" "$root/lib/odoo-ls-Cargo.lock"

    echo "Done. Review and commit lib/odoo-ls-Cargo.lock."
    echo "If a git rev in the new lockfile changed, also update the matching"
    echo "cargoLock.outputHashes entry in lib/odoo-ls.nix: nix build .#odoo-ls"
    echo "fails with a hash mismatch that prints the new value."
  '';
}
