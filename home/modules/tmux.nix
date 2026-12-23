{ ... }:

{
  # tmux, the multiplexer that Ghostty hosts. A session is started by hand:
  # Ghostty's config.ghostty, which chezmoi owns, starts none.
  # home-manager writes ~/.config/tmux/tmux.conf.
  programs.tmux = {
    enable = true;
    # home-manager's default is screen, an entry with 8 colours and no italics.
    # macOS ships tmux-256color in /usr/share/terminfo.
    terminal = "tmux-256color";
    # Not the default C-b: chord (chezmoi/dot_config/chord/private_config.toml)
    # turns Ctrl-b into the left arrow in every app, so tmux never reads it
    # (measured 2026-12-18: Ctrl-b moved the caret in Claude Code's prompt, and
    # the pane keys answered once the live server took C-q). chord remaps
    # Ctrl-b, f, p, n, h, d and m, and leaves Ctrl-q alone.
    prefix = "C-q";
    # Scroll and pick panes with the mouse.
    mouse = true;
    # tmux keeps 2000 lines by default, and one Claude Code session prints more.
    historyLimit = 50000;
    # focus-events is one of the four lines Claude Code's docs ask for; the
    # other three are in extraConfig.
    focusEvents = true;
    extraConfig = ''
      # Claude Code inside tmux: Shift+Enter inserts a newline, and desktop
      # notifications reach the outer terminal.
      # https://code.claude.com/docs/en/terminal-config#configure-tmux
      set -g allow-passthrough on
      set -s extended-keys on
      set -as terminal-features 'xterm*:extkeys'

      # A session is named after its furrow epic, id and title, and tmux cuts
      # the name in the status bar at 10 columns by default.
      set -g status-left-length 60

      # The size of a window that no terminal shows; tmux's own default is
      # 80x24. A Claude Code lead outside tmux puts all its teammates in one
      # such window and passes no size. The lead reads their screens with
      # capture-pane, and at 80x24 each of 6 panes has only 6 to 8 rows.
      # Measurements: docs/agent-teams.md, "The separate tmux server".
      set -g default-size 200x200

      # REX_BLOCK is the id of a pane of Rex, the terminal app. A tmux server
      # started in Rex hands that id to every pane it opens. Without this line,
      # Rex's SessionStart hook tells each Claude Code teammate that the lead's
      # pane is its own, and a teammate's `rex send` goes to that pane by default.
      set-environment -gr REX_BLOCK
    '';
  };
}
