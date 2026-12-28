{ ... }:

{
  # システム共通モジュールの集約点。
  imports = [
    ./homebrew.nix
    ./homebrew-nonfatal.nix
    ./defaults.nix
    ./power.nix
    ./launchd-drift.nix
    ./sprite-sender.nix
    ./canon-firmware-check.nix
  ];
}
