# nixpkgs config of the system and of the standalone home-manager (flake.nix).
{ lib }:

{
  allowUnfreePredicate = pkg:
    builtins.elem (lib.getName pkg) [
      "1password-cli"
      "tart"  # macOS/Linux VM on Apple Silicon (Apple Virtualization framework 利用)
    ];
}
