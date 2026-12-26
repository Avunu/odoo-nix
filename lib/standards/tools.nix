# The checkout's locked standards tools (py/odoo_nix_tools/DESIGN.md §5.3):
# tools/uv.lock (uv2nix), pnpm-lock.yaml (lib.node's pnpm install), and coverage from
# the same lock built for Odoo's interpreter. The Python set is assembled the way
# lib/python.nix assembles the Odoo one, so the tools get the same package fixes
# and the same stale-lock guard.
#
#   toolsEnv     the tools' virtualenv (tools/.venv), null without tools/uv.lock
#   coverage     the lock's coverage built for `odooPython`, with
#                passthru.pythonModule (lib/raw-odoo.nix's hook), null without
#                a lock or without coverage in it
#   nodeModules  pnpm-lock.yaml's node_modules (its /node_modules), null
#                without a pnpm-lock.yaml
#   prek         the lock's prek (bin/prek) when it pins one, else nixpkgs'
#
# `workspaceRoot` is read only at tools/{pyproject.toml,uv.lock} and
# {package.json,pnpm-lock.yaml}: a checkout, or any directory holding them
# (the standards-prek-* checks pass a fixture's lock directory).
{
  pkgs,
  lib,
  base,
  uv2nix,
  pyproject-nix,
  pyproject-build-systems,
  # pnpm2nix-nzbr's source (odoo-nix's `pnpm2nix` input).
  pnpm2nix,
  workspaceRoot,
  # The tools' interpreter (series data's default_language_version).
  toolsPython ? pkgs.python312,
  # Odoo's interpreter, for the coverage the raw odoo-bin imports.
  odooPython,
  nodejs ? pkgs.nodejs,
}:
let
  pythonLib = base.python;
  toolsDir = workspaceRoot + "/tools";
  hasLock = builtins.pathExists (toolsDir + "/uv.lock");
  workspace = uv2nix.lib.workspace.loadWorkspace { workspaceRoot = toolsDir; };

  # oca-maintainers-tools is a `git` source built with hatchling and hatch-vcs
  # (setuptools-scm underneath), which uv2nix neither knows nor can feed: the lock
  # records no build dependencies, and the fetched tree has no .git for
  # setuptools-scm to read. The version is the one uv recorded
  # (0.1.dev<n>+g<rev>).
  maintainerTools =
    final: prev:
    lib.optionalAttrs (prev ? oca-maintainers-tools) {
      oca-maintainers-tools = prev.oca-maintainers-tools.overrideAttrs (old: {
        env = (old.env or { }) // {
          SETUPTOOLS_SCM_PRETEND_VERSION = old.version;
        };
        nativeBuildInputs =
          (old.nativeBuildInputs or [ ])
          ++ final.resolveBuildSystem {
            hatchling = [ ];
            hatch-vcs = [ ];
          };
      });
    };

  setFor =
    python:
    (pkgs.callPackage pyproject-nix.build.packages { inherit python; }).overrideScope (
      lib.composeManyExtensions [
        pyproject-build-systems.overlays.default
        (workspace.mkPyprojectOverlay { sourcePreference = "wheel"; })
        # The package fixes both products share (lib/python.nix).
        (pythonLib.overrides { inherit pkgs; })
        maintainerTools
      ]
    );
  toolsSet = setFor toolsPython;

  # lib/python.nix's guard, for tools/: a dependency tools/pyproject.toml declares
  # and tools/uv.lock predates fails evaluation with a sentence, not uv2nix's
  # missing attribute. The Nix side of the stale-lock item (DESIGN.md §3.4).
  lockAudit = pythonLib.lockAudit {
    workspaceRoot = toolsDir;
    label = "odoo-nix standards tools";
    lock = "tools/uv.lock";
    hasPackage = name: toolsSet ? ${name};
    relock = ''

      tools/pyproject.toml changed and tools/uv.lock was not regenerated:

          uv lock --project tools
    '';
  };

  toolsEnv =
    if hasLock then
      lockAudit.assertCurrent (
        (toolsSet.mkVirtualEnv "odoo-nix-tools-env" workspace.deps.default).overrideAttrs {
          # pylint-odoo and oca-odoo-pre-commit-hooks both install a top-level
          # requirements/requirements.txt, which nothing reads.
          venvIgnoreCollisions = [ "requirements/*" ];
        }
      )
    else
      null;

  # The checkout's root as a target of lib.node, over the two files and pnpm's
  # settings alone, so nothing else in the checkout is read.
  hasPnpmLock = builtins.pathExists (workspaceRoot + "/pnpm-lock.yaml");
  nodeTarget = base.node.detect {
    label = "odoo-nix";
    key = "tools";
    src = lib.fileset.toSource {
      root = workspaceRoot;
      fileset = lib.fileset.unions [
        (workspaceRoot + "/package.json")
        (workspaceRoot + "/pnpm-lock.yaml")
        (lib.fileset.maybeMissing (workspaceRoot + "/pnpm-workspace.yaml"))
        (lib.fileset.maybeMissing (workspaceRoot + "/.npmrc"))
      ];
    };
  };

  # Whether the lock pins a package (its root's dependencies name it).
  locks =
    name:
    hasLock && lib.any (p: p.name == name) (lib.importTOML (toolsDir + "/uv.lock")).package or [ ];
in
{
  inherit toolsEnv;
  # pyproject-nix's packages carry no pythonModule, which lib/raw-odoo.nix's
  # hook reads for the site-packages path (nixpkgs' packages do): passthru only,
  # so the derivation is unchanged.
  coverage =
    if locks "coverage" then
      (setFor odooPython).coverage.overrideAttrs (old: {
        passthru = (old.passthru or { }) // {
          pythonModule = odooPython;
        };
      })
    else
      null;
  nodeModules =
    if hasPnpmLock then
      base.node.modules {
        inherit pkgs nodejs pnpm2nix;
        label = "odoo-nix";
        target = nodeTarget;
      }
    else
      null;
  prek =
    if locks "prek" then
      pkgs.runCommand "prek-${toolsSet.prek.version or "locked"}" { meta.mainProgram = "prek"; } ''
        mkdir -p $out/bin
        ln -s ${toolsEnv}/bin/prek $out/bin/prek
      ''
    else
      pkgs.prek;
}
