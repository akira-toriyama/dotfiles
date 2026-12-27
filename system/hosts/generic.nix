{ pkgs, lib, username, ... }:

{
  # ホスト/ユーザー非依存の汎用 darwin 構成。
  # username は flake.nix から specialArgs で注入され、users.users と
  # system.primaryUser をそれに合わせて設定する。
  #
  # 利用ケース:
  #   - darwinConfigurations.default  → $USER (常用 + 新 PC bootstrap、任意ユーザー名)
  #   - darwinConfigurations.ci       → "runner" (GitHub Actions runner)
  imports = [
    ../modules
  ];

  nixpkgs.hostPlatform = "aarch64-darwin";

  nixpkgs.config = import ../nixpkgs-config.nix { inherit lib; };

  users.users.${username} = {
    name = username;
    home = "/Users/${username}";
  };
  # nix-darwin master の最近の assertion で root.home が明示必要に。
  # 既定の /var/root を明示するだけで eval が通る (上流要請の最小準拠)。
  users.users.root.home = "/var/root";
  system.primaryUser = username;

  nix.enable = false;
  system.stateVersion = 6;

  programs.zsh.enable = true;
}
