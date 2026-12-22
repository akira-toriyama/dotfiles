# Vale and textlint as claude-prose-lint runs them. home/modules/packages.nix
# puts both on this machine and flake.nix puts both in devShells.lint, so the
# hook's tests run the tools the hook runs.
#
# Both must agree with the versions that CI pins in akira-toriyama/.github
# (.github/workflows/vale.yml and actions/textlint). Measured on 2026-12-22 over
# the committed Markdown of the fleet, with each repo's own configuration:
#   vale      nixpkgs' 3.15.1 raised 4,188 spelling findings where CI's 3.31.0
#             raises none: it flags words that the vocabulary accepts. So this
#             takes CI's release binary, and a bump there is repeated here.
#   textlint  nixpkgs' 15.7.1 with the preset at 10.0.1 raised the findings of
#             CI's 16.1.4 with 12.1.0, on the same lines, and differed only in
#             the column. So this is nixpkgs' own. Compare again when flake.lock
#             or the hub's lockfile moves either one.
{ pkgs }:

let
  version = "3.31.0";
  # Copied from the release's vale_<version>_checksums.txt.
  assets = {
    aarch64-darwin = {
      name = "macOS_arm64";
      sha256 = "4571cb8807e5fd5e008f1ac2c57ef390c699dd73936024328383952e8fc37e20";
    };
    x86_64-linux = {
      name = "Linux_64-bit";
      sha256 = "78a1eb4c3ba135e90867cad31d4c3833aa14fb996a1ac1c8c15b1bdadf95c407";
    };
  };
  asset = assets.${pkgs.stdenv.hostPlatform.system};
in
{
  vale = pkgs.stdenvNoCC.mkDerivation {
    pname = "vale";
    inherit version;
    src = pkgs.fetchurl {
      url = "https://github.com/vale-cli/vale/releases/download/v${version}/vale_${version}_${asset.name}.tar.gz";
      inherit (asset) sha256;
    };
    sourceRoot = ".";
    dontConfigure = true;
    dontBuild = true;
    # Keep the released binary byte for byte; the fixup phase would strip it.
    dontFixup = true;
    installPhase = "install -Dm755 vale $out/bin/vale";
    meta.mainProgram = "vale";
  };

  textlint = pkgs.textlint.withPackages [ pkgs.textlint-rule-preset-ja-technical-writing ];
}
