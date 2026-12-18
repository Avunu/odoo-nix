# `nix run .#relock-odoo-ls`: regenerate lib/odoo-ls-Cargo.lock against the
# pinned odoo-ls-src input, then regenerate lib/odoo-ls-git-hashes.nix from that
# lock, so the git dependencies' hashes never need copying by hand. Needs network
# (crates.io + the git dependency repos) and so runs on the developer's machine,
# never in a check -- a drifted or force-pushed lockfile instead simply fails
# `nix build .#odoo-ls` outright, which is the lighter-weight equivalent of OCB's
# lock-fresh-<major> check for this input. odoo-ls does not commit a Cargo.lock
# upstream (gitignored there), so this is the only way odoo-nix's copy gets refreshed.
#
# `nix run .#relock-odoo-ls -- --hashes-only` keeps the lockfile and rewrites only
# the hashes, for a lockfile that was changed some other way. Any other argument is
# refused. Both files are replaced only after every step has succeeded, so a failed
# run leaves the checkout as it was.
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
    pkgs.git
    pkgs.nix
    pkgs.python3
  ];
  text = ''
    hashes_only=0
    case "''${1:-}" in
      "") ;;
      --hashes-only) hashes_only=1 ;;
      *)
        echo "usage: odoo-nix-relock-odoo-ls [--hashes-only]" >&2
        exit 2
        ;;
    esac

    root="$(git rev-parse --show-toplevel)"
    if [ ! -f "$root/lib/odoo-ls.nix" ]; then
      echo "$root is not the odoo-nix checkout (no lib/odoo-ls.nix); run this from it" >&2
      exit 1
    fi
    lock="$root/lib/odoo-ls-Cargo.lock"
    hashes="$root/lib/odoo-ls-git-hashes.nix"
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT

    if [ "$hashes_only" = 1 ]; then
      echo "==> keeping $lock; regenerating its git hashes only"
      new_lock="$lock"
    else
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
      new_lock="$work/Cargo.lock"
      cp "$work/server/Cargo.lock" "$new_lock"
    fi

    python3 "${./relock-odoo-ls-hashes.py}" "$new_lock" "${pkgs.path}" "$work/odoo-ls-git-hashes.nix"

    # Only now, with every step above succeeded, do the checkout's files change.
    if [ "$new_lock" != "$lock" ]; then
      cp "$new_lock" "$lock"
    fi
    cp "$work/odoo-ls-git-hashes.nix" "$hashes"

    echo "Done. Review and commit lib/odoo-ls-Cargo.lock and lib/odoo-ls-git-hashes.nix together."
  '';
}
