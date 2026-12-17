{ config, lib, ... }:

{
  # Ghostty's config, written to ~/.config/ghostty/config. The app comes from
  # the ghostty cask (system/modules/homebrew.nix), so home-manager installs no
  # package.
  programs.ghostty = {
    enable = true;
    package = null;
    # home-manager's default, written out: .zshrc sources Ghostty's shell
    # integration whenever GHOSTTY_RESOURCES_DIR is set, so a zsh that tmux
    # starts gets it too. Ghostty injects it only into a shell it starts itself.
    enableZshIntegration = true;
    settings = {
      # The first window after Ghostty starts attaches to tmux's main session,
      # and creates it when there is none; later tabs and windows get a plain
      # shell. The path is absolute because Ghostty started from the Dock has
      # no Nix directory in its PATH (measured 2026-12-17: /usr/bin:/bin:/usr/sbin:/sbin).
      initial-command = "${lib.getExe config.programs.tmux.package} new-session -A -s main";
    };
  };
}
