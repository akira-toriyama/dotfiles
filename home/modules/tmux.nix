{ ... }:

{
  # tmux holds the teammates of Claude Code's agent teams, and nobody opens a
  # session by hand. A lead runs in Rex, and Claude Code cannot open a teammate in
  # a pane of Rex. With teammateMode "tmux" it opens the teammate in a pane of a
  # separate tmux server. Its other choice in Rex is a teammate inside the lead's
  # process, which cannot enter a worktree of its own (docs/agent-teams.md).
  # tmux can go once Claude Code opens teammates in panes of Rex.
  # home-manager writes ~/.config/tmux/tmux.conf.
  programs.tmux = {
    enable = true;
    # home-manager's default is screen, an entry with 8 colours and no italics.
    # macOS ships tmux-256color in /usr/share/terminfo.
    terminal = "tmux-256color";
    # claude-team-status prints a command that opens the pane of one teammate. A
    # person who attaches without it picks a pane with a click. The pane keys need
    # tmux's prefix, Ctrl-b, and chord
    # (chezmoi/dot_config/chord/private_config.toml) turns Ctrl-b into the left
    # arrow in every app before tmux reads it (measured 2026-12-18).
    mouse = true;
    extraConfig = ''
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
