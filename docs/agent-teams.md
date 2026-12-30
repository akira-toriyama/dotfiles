# Claude Code agent teams

The steps for leading a team, and for working in one as a teammate, are in the
[`agent-teams` skill](../chezmoi/private_dot_claude/skills/agent-teams/SKILL.md). This page holds the facts
behind those steps. In an agent team, one session (the **lead**) starts other Claude Code agents (the
**teammates**) and exchanges messages with them ([docs](https://code.claude.com/docs/en/agent-teams)).

A fact marked **measured** was observed on Claude Code 2.1.353 on 2026-12-20, unless it names another version
or date. Any other fact about Claude Code links the official page that states it. Agent teams are
experimental, so measure again after an update before you rely on a measured fact.

## Before a teammate calls `EnterWorktree`

A teammate runs in one of two ways. A **pane teammate** is its own process in its own tmux pane, which no
terminal shows ([The separate tmux server](#the-separate-tmux-server)). An **in-process teammate** runs inside
the lead's process.

> [!WARNING]
> **An in-process teammate must not call `EnterWorktree`.** It shares the lead's process and working
> directory, so the call moves the lead into the worktree too, together with the subagents of the other
> teammates (measured). Only a pane teammate moves alone (measured).

A teammate checks which kind it is with this command, run outside the Bash sandbox:

```sh
args=$(ps -o args= -p $PPID) && printf '%s\n' "$args" | grep -c -- '--agent-id '
```

`1` means a pane teammate: Claude Code starts its process with `--agent-id` (measured). `0` means the process
is not a teammate's own. Inside the sandbox, which refuses `ps`, the command prints an error and no count
(measured). Print only the count, because the arguments also hold a `--lead-verify-key` value.

## Where it is configured

| What | Where |
|---|---|
| Agent teams are on for a Claude Code started from a shell | `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` in [`home/modules/default.nix`](../home/modules/default.nix) |
| Every teammate is a pane teammate | `teammateMode`, item 24 of [`modify_settings.json`](../chezmoi/private_dot_claude/modify_settings.json) |
| A teammate or subagent that is given no model runs on Opus, except Explore, Plan and a fork ([The model of a subagent](#the-model-of-a-subagent)) | `CLAUDE_CODE_SUBAGENT_MODEL` in the `env` of `~/.claude/settings.json`, item 30 of [`modify_settings.json`](../chezmoi/private_dot_claude/modify_settings.json) |
| A lead connects to Remote Control, and a teammate does not ([Remote Control](#remote-control)) | `remoteControlAtStartup`, item 32 of [`modify_settings.json`](../chezmoi/private_dot_claude/modify_settings.json); the function `claude` in [`home/modules/zsh.nix`](../home/modules/zsh.nix); [`claude-lead-handover`](../chezmoi/dot_local/bin/executable_claude-lead-handover) |
| tmux, and the size of a window that no terminal shows | [`home/modules/tmux.nix`](../home/modules/tmux.nix) |
| Rex brings a lead's conversation back after a restart of its server ([A restart of the Rex server](#a-restart-of-the-rex-server)) | the `SessionStart` hook of Rex in `~/.claude/settings.json`, installed by [`run_onchange_after_setup-rex-for-claude.sh.tmpl`](../chezmoi/run_onchange_after_setup-rex-for-claude.sh.tmpl) |

The comments at those places give the reason for each value. To turn agent teams off, delete the line of
`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` and run `darwin-rebuild switch`.

While agent teams are on, an Agent call with a `name` starts a teammate, unless the call also passes
`isolation`. A call without a `name` starts a subagent
([docs](https://code.claude.com/docs/en/agent-teams#how-claude-starts-agent-teams)).

## Pane teammates and in-process teammates

This repo sets `teammateMode` to `tmux`, which makes every teammate a pane teammate. A lead starts in the
terminal app Rex, outside tmux, and opens the panes on a separate tmux server (measured on 2.1.356, 2026-12-23).
A lead reads a changed value when it starts
([docs](https://code.claude.com/docs/en/agent-teams#choose-a-display-mode)).

The value `auto` does not fit a lead outside tmux: teammates open in panes when the lead runs inside tmux or
iTerm2, and run in-process anywhere else
([docs](https://code.claude.com/docs/en/settings-reference#teammatemode)). Rex is such a place.
A lead in Rex got an in-process teammate with `auto`, and with `tmux` a pane teammate that Rex did not show
(measured on 2.1.356 and Rex 1.0.1, 2026-12-23).

| | Pane teammate | In-process teammate | Source |
|---|---|---|---|
| Process | its own | the lead's | measured |
| Directory it starts in | the lead's | the lead's | measured |
| Model | the first source that applies in [A teammate's model](#a-teammates-model), passed as `--model` on the teammate's command line | not measured | measured, [docs](https://code.claude.com/docs/en/agent-teams#specify-teammates-and-models) |
| `EnterWorktree` moves | the teammate alone | the lead too | measured |
| Hook input `session_id` | its own | the lead's | measured |
| Hook input `agent_id` | absent | present | measured, [docs](https://code.claude.com/docs/en/hooks#common-input-fields) |
| Hook input `agent_type` | the `subagent_type` of the Agent call; absent when the call names none | the teammate's name | measured on 2.1.355, 2026-12-22 |
| `agentName` in its transcript's records | the teammate's name | not measured | measured on 2.1.355, 2026-12-22 |
| Body of its agent definition | replaces the default system prompt | is added to the default system prompt | [docs](https://code.claude.com/docs/en/agent-teams#use-subagent-definitions-for-teammates) |
| Permission prompts appear | in the lead's session | in the lead's session | [docs](https://code.claude.com/docs/en/agent-teams#permissions); measured for a pane teammate |

The lead's own hook input has neither `agent_id` nor `agent_type`, and its transcript has no `agentName`
(measured on 2.1.355, 2026-12-22). So a hook tells a pane teammate from a lead by `agentName`: the hook input
of a pane teammate started without a `subagent_type` looks the same as a lead's. When `UserPromptSubmit`
fires for the first prompt of a session, the transcript does not exist yet. A hook on that event looks for
`--agent-id` in the arguments of its parent process, which is the session's own (both measured on 2.1.357,
2026-12-23).

A teammate can start subagents (measured) but not teammates
([docs](https://code.claude.com/docs/en/agent-teams#limitations)). The hook input of such a subagent has the
`session_id` of the teammate that started it, and an `agent_id` (measured).

### A teammate's model

Claude Code picks a teammate's model from the first of these that applies
([docs](https://code.claude.com/docs/en/agent-teams#specify-teammates-and-models)):

1. the model that the spawn prompt names for that teammate
2. the `model` of the agent definition that the teammate starts from
3. the environment variable `CLAUDE_CODE_SUBAGENT_MODEL`
4. the lead's model

The `env` of `~/.claude/settings.json` sets source 3 to `opus`, so a teammate that is given no model runs on
Opus, whatever model the lead runs on. With the variable unset, such a teammate runs on the lead's model:
the 13 running teammates of one lead on Fable all had `--model fable` (measured). The plan gives Fable half
of the weekly allowance (`allowance_percent_of_weekly: 50` in the cached usage of `~/.claude.json`, read on
2026-12-20), which is why the settings set the variable. The skill has the lead name a model only to start
a teammate on Fable. The lead itself runs on Opus because the human decided that on 2026-12-20.

The settings `env` reaches a session however it was started, and in most sessions its value replaces one
exported in the shell ([docs](https://code.claude.com/docs/en/env-vars)). A lead on a cheaper model
therefore also starts a teammate that is given no model on Opus. Item 30 keeps a value that the live file
already has. To turn the default off, write `inherit` there: the docs describe that value as the same as
leaving the variable unset ([docs](https://code.claude.com/docs/en/env-vars), not measured).

The lead names a model with the `model` of the Agent call (measured; the docs page does not name the
parameter). Each row is one pane teammate, and the last column is the `--model` on its command line
(measured). Each teammate's transcript shows replies from the model that its `--model` names (measured):

| Lead started with | `CLAUDE_CODE_SUBAGENT_MODEL` | `model` of the Agent call | Teammate's `--model` |
|---|---|---|---|
| `--model opus` | unset | none | `opus` |
| `--model opus` | unset | `fable` | `fable` |
| `--model 'opus[1m]'` | unset | none | `opus[1m]` |
| `--model 'opus[1m]'` | unset | `opus` | `opus[1m]` |
| `--model sonnet` | unset | none | `sonnet` |
| `--model sonnet` | unset | `opus` | `opus` |
| `--model sonnet` | `opus` | none | `claude-opus-5-5` |
| `--model sonnet` | `opus` | `haiku` | `haiku` |

The row with the variable and no `model` was measured twice: with the variable in the shell's environment,
and with it in the `env` of a settings file passed with `--settings`.

The variable's value is `opus`, not `opus[1m]`, because the suffix has no effect on Opus 5.5
([docs](https://code.claude.com/docs/en/model-config#model-aliases)). `claude -p '/context'` showed usage
out of `400k` tokens for `--model opus`, `--model 'opus[1m]'` and `--model sonnet` (measured on 2.1.355,
2026-12-22). [Context window and compaction](#context-window-and-compaction) says what happens near that size.

Not measured: source 2, the model of an in-process teammate, and the cases that the docs page lists as
overriding these sources, such as `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1`, which turns off sources 1 and 2.

### The model of a subagent

`CLAUDE_CODE_SUBAGENT_MODEL` is also the default model of a subagent. Claude Code picks the model of a
subagent from the first of these that applies ([docs](https://code.claude.com/docs/en/sub-agents#choose-a-model)):

1. the `model` of the Agent call
2. the `model` of the agent definition
3. the variable
4. the model of the session that starts the subagent, called the parent below

The variable does not change the built-in Explore and Plan (same docs page), and a fork runs on the
parent's model ([docs](https://code.claude.com/docs/en/sub-agents#how-forks-differ-from-other-subagents)).
Each cell below is the model that the transcript of the subagent shows (measured). The parents were started
with `claude -p`, and the variable was in the `env` of the settings passed with `--settings`:

| Subagent | `model` of the Agent call | Parent on Sonnet, variable unset | Parent on Sonnet, variable `opus` | Parent on Fable, variable `opus` |
|---|---|---|---|---|
| `general-purpose` | none | Sonnet | Opus | Opus |
| `general-purpose` | `haiku` | Haiku | Haiku | not measured |
| an agent whose definition has `model: haiku` | none | Haiku | Haiku | not measured |
| an agent whose definition has `model: inherit` | none | Sonnet | Sonnet | Fable |
| `Explore` | none | Sonnet | Sonnet | Opus |
| `Plan` | none | Sonnet | Sonnet | Fable |
| a fork | none | not measured | Sonnet | not measured |

Under a parent on Fable, Claude Code itself moves Explore to Opus
([docs](https://code.claude.com/docs/en/sub-agents#built-in-subagents)). Plan, and an agent whose definition
says `inherit`, stay on Fable there (measured). A fork was not measured there, and the docs give it the
parent's model, so it stays on Fable too. Claude can start a fork on its own
([docs](https://code.claude.com/docs/en/sub-agents#fork-the-current-conversation)).

`CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` would apply the variable to Plan too, but it also ignores the `model`
of the Agent call and of the agent definition
([docs](https://code.claude.com/docs/en/sub-agents#run-every-subagent-on-one-model)). Those are what start a
teammate, or the agent `fable-architect`, on Fable, so the settings leave it unset.

Not measured: a fork under a parent on Fable, the context window of a subagent, and the model of a subagent
that a teammate starts. Also not measured: the model of a workflow agent, which by the docs follows the
variable too ([docs](https://code.claude.com/docs/en/env-vars)).

### A teammate's name, and the human

- The `name` of the Agent call reaches the teammate. The system prompt of a pane teammate held the line
  `Name: t-v0v8-impl` under `Your Identity` (measured). The end of the name is the teammate's role, by the
  naming rule in section 3 of projects'
  [CLAUDE.md](https://github.com/akira-toriyama/projects/blob/main/CLAUDE.md). Unverified: whether an
  in-process teammate is given its name the same way.
- The human can type into a teammate's own session: in the pane of a pane teammate, or, for an in-process
  teammate, after selecting it in the lead's agent panel
  ([docs](https://code.claude.com/docs/en/agent-teams#talk-to-teammates-directly)). Unverified: that path on
  this machine.
- A question that a pane teammate asks with `AskUserQuestion` appears on the lead's screen, and the answer given
  there reaches the teammate. Until then the teammate's pane shows `Waiting for team lead approval` (measured on
  2.1.356, 2026-12-23). The planning teammate of section 1 of projects' CLAUDE.md talks to the human directly, by
  this path or the one above.

### Permission prompts

- In Manual mode, a pane teammate that asked to run a command outside the sandbox stopped at
  `Waiting for team lead approval`. The prompt appeared on the lead's screen with the teammate's name, and
  the teammate went on after the human answered there (measured).
- In auto mode, the classifier approved all 8 `furrow sync` calls that two in-process teammates ran outside
  the sandbox, and no prompt reached the human (measured on 2.1.351, 2026-12-17).
- Unverified: what a teammate does after the auto mode classifier refuses a call.

### Notifications about a prompt

The lead writes its request in the conversation and also calls `PushNotification`, because `sent` in the answer of
that tool does not show that the Mac displayed anything. Measured with a test lead and one teammate in Rex 1.0.1,
on 2.1.357, 2026-12-24:

- **Rex learns of a prompt on the lead's screen.** The prompt of `claude-epic-guard` for a teammate's command
  changed the `program_status` of the lead's pane to `blocked`, with the kind `permission`. The lead kept working
  behind the prompt and could call `PushNotification`.
- **Rex sends a macOS notification for that status only while Rex is in the background**
  ([docs](https://www.superlogical.com/rex/docs/reference/mac-settings.md)). In the test in which the human was
  asked to go to another app, the log of Rex holds one. In the two tests in which the human was asked to go to
  another tab of Rex, it holds none.
- **`PushNotification` returned `Not sent — this terminal is active`** in the test with another app, 95 seconds
  after the human's last prompt. In the two tests with another tab it returned `Terminal notification sent. Mobile
  push requested.`, 93 seconds after the last prompt. The log of macOS holds no notification from Rex in the
  4 seconds after either call.
- The human found the signals easy to notice, and did not remember which one came in which test. Unverified: what
  the human saw in each test, whether the push reached the phone, and a prompt that comes while Rex is in the
  background with another tab in front.

### What tells that a teammate waits

[`claude-team-status`](../chezmoi/dot_local/bin/executable_claude-team-status) prints the state of each teammate.
No single source holds all of them. Measured with two test leads in Rex 1.0.1 and three teammates each, on 2.1.357,
2026-12-24:

| Teammate | `isActive` in the team's `config.json` | `program_status` of the lead's pane | The teammate's pane |
|---|---|---|---|
| in a turn | `true` | `working` for the teammate | the input box, with `@<name>` in its upper border |
| after its turn | `false` | still `working` for the teammate | the input box |
| waits for an answer on the lead's screen | `true` | `blocked` for the lead, with the kind `permission` or `question`; still `working` for the teammate | the box `Waiting for team lead approval` above the input box |
| waits for an answer in its own pane | `true` | does not change | the question in place of the input box |
| killed with `SIGKILL` | `true` | does not change | the last screen; tmux reports `pane_dead` |

- The team's file is `~/.claude/teams/session-<first 8 characters of the lead's session id>/config.json`. Its
  `leadProcess.pid` is the process id in the name of the lead's tmux server. The files of 12 leads on this machine, read
  on the same day, all had these keys. The file was gone after `rex kill` had ended the lead's session.
- Claude Code writes a new teammate into that file in three steps: first the member with an empty `tmuxPaneId` and no
  `isActive`, then its pane, and `isActive` last. The pane came 0.1 to 0.7 seconds after the first step, and `isActive`
  1.3 to 3.6 seconds after it (5 teammates on 2.1.358, 2026-12-24, 4 of them under a load average above 200). Before
  `isActive`, one pane showed a frame of Claude Code without the input box.
- `claude-team-status` shows a teammate without `isActive` as `starting`. If `isActive` is still missing after 60 seconds,
  it shows the question in the pane, and exits 1 if there is none.
- The lead is not told that a teammate was killed. Its list of agents still showed the teammate 31 seconds later, and
  `TaskStop` then removed the teammate and its pane.
- A question starts in the first column of the pane, and so do both borders of the input box. Text that a teammate
  prints or quotes is indented. The words of a prompt alone therefore do not show that a teammate waits.
- `claude-team-status` ignores the last column of the input box's upper border, because a stray character can stay
  there. On 2026-12-27 the border of a working teammate ended in `@t-6dw8-impl 4`, just after two teammates had been
  started. A `4` written into that cell by hand stayed for 20 seconds and through a `SIGWINCH`, and was gone once the
  pane was one row lower. Splits and resizes of a working session left none behind (444 checks). A question that opened
  over such a border replaced the whole border (3 of 3; all on 2.1.358, 2026-12-28).
- `claude-team-status` also knows the input box by its three rows: a rule that holds the start of the teammate's name,
  a row that starts with `❯`, and the last rule of the screen. Once, just after a start, `8;38;5;16m`, the end of a
  colour sequence, stood as text in the upper border and pushed the rest of the name into the row below (2.1.358,
  2026-12-28; what causes it is unverified).
- In a low pane, Claude Code cuts the box `Waiting for team lead approval` from its lower end. Its first line and the
  upper border of the input box were both there in panes of 7 to 30 rows. A pane of 3 rows had no border.
- `tmux -L <server> attach -t <pane> \; resize-pane -Z` showed that one pane alone, and the whole question whether to
  trust a repo fitted into a terminal of 80 by 24. Closing the terminal left the teammates running.
- A lead in auto mode ran `claude-team-status` outside the sandbox 4 times, once in the background, and no prompt
  reached the human.

### What this repo's hooks do

Four hooks treat an input that has an `agent_id` as the input of a subagent, so to them a pane teammate
is an ordinary session. This table comes from reading the hooks. Two cells are also measured: the denial
by `claude-epic-guard` (2.1.351, 2026-12-17), and the line of `claude-model-note` in a pane teammate that
started on Fable.

| Hook | Pane teammate | In-process teammate |
|---|---|---|
| `claude-epic-guard`, on a change of an epic's lane, or a move into `bin` | asks the human | denies the command |
| `claude-bash-cwd-guard` | checks the call, as it does for the lead | allows the call unchecked |
| `claude-context-note` | gives its note at the teammate's line, for the teammate's own context | stays silent |
| `claude-model-note` | shows its line when the teammate starts on Fable | stays silent |

`claude-epic-title` names the session of a lead, and is silent in both kinds of teammate. A message between a
lead and a teammate does not fire `UserPromptSubmit` in either session (measured on 2.1.357, 2026-12-23). An
epic that the lead works on only through a teammate therefore enters the name at the human's next prompt.

`claude-fanout-cwd-guard` does not read `agent_id`. It denies an Agent call whose prompt holds the path of
another worktree of the same repo, and starting a teammate is an Agent call. It allows the call when the
session's directory is not in a git repo, as for a lead started above several repos (both measured by running
the hook).

### Remote Control

Only a lead connects to [Remote Control](https://code.claude.com/docs/en/remote-control), so that the human finds it in
the list of sessions on another device (the user's decision, 2026-12-27). The settings hold `remoteControlAtStartup` at
`false`, and a lead starts with the flag `--remote-control`, which outranks that `false` for its one session
([docs](https://code.claude.com/docs/en/settings-reference#remotecontrolatstartup)). Two places pass the flag: the zsh
function `claude`, for a lead that a person starts, and `claude-lead-handover`, for the next lead.

Measured with three test leads outside tmux, each with one pane teammate, on 2.1.358, 2026-12-27. The `true` was the
one in `~/.claude/settings.json`, and the `false` was in a file passed with `--settings`, which outranks it. A lead
counts as connected when its Bash calls had `CLAUDE_CODE_BRIDGE_SESSION_ID`, and a teammate when its screen showed `/rc`
below the header:

| `remoteControlAtStartup` | Flag of the lead | Lead | Teammate |
|---|---|---|---|
| `true` | none | connected | connected |
| `false` | `--remote-control` | connected | not connected |
| `false` | none | not connected | not connected |

- **Claude Code does not pass `--remote-control` on to a teammate.** It passed `--settings` on: the command line of each
  teammate held it.
- **`CLAUDE_CODE_BRIDGE_SESSION_ID` does not show that a teammate is connected.** The teammate of the second row had the
  variable in its environment, with the id of the lead's connection.
- **A commit of a teammate that is not connected has no `Claude-Session` trailer.** The teammate of the second row was
  told to end a commit message with `Co-Authored-By` alone, and the one of the first row with `Claude-Session` too.
- **A change of the value did not end a connection.** The lead and the teammate of the first row still showed `/rc`
  18 seconds after a `false` had been written into their `--settings` file. Unverified: whether Claude Code reads that
  file again while it runs.
- **The flag takes an optional value.** `claude --remote-control mcp get x` read `mcp` as the name of the session and
  stopped. After a subcommand, the flag is an error: `unknown option '--remote-control'`. With `claude -p` it had no
  effect. The comments of the function say how it avoids the first two cases.

The settings reference, the pages on environment variables and CLI flags, and the changelog up to 2.1.358 name nothing
that turns the connection off for the teammates alone (read on 2026-12-27). A `false` in project or local settings also
reaches the lead, which starts in the same directory.

Not measured: a `false` in `~/.claude/settings.json` itself, and a lead that goes on in the background after `/exit`.

## The directory the lead starts in

A lead always starts in `/Volumes/workspace/github.com/akira-toriyama`, the directory that holds the repos, even
for an epic that changes one repo (the user's decision, 2026-12-23). A teammate starts in the lead's directory
(measured for both kinds), and from there it can create a worktree in any of the repos. A teammate of a lead
that started in one repo cannot leave that repo: `EnterWorktree` with a `name` uses the repo that the session's
shell is in, and `cd` moves the shell only within the session's working directories.

The choice gives up two protections. The Bash sandbox lets a command write under the start directory, so the
lead, and a teammate that has not entered a worktree, can write to every repo there (measured 2026-12-17).
`claude-fanout-cwd-guard` allows every Agent call of such a lead
([What this repo's hooks do](#what-this-repos-hooks-do)).

| Session started in | Before `EnterWorktree` | Result |
|---|---|---|
| a directory that holds two repos | two pane teammates each `cd` into a different repo | each worktree is in the repo its teammate moved to, and the lead does not move (measured) |
| a directory that holds repos and is not one itself | no `cd` | fails with `Cannot create a worktree: not in a git repository` (measured) |
| one repo | `cd` to a repo outside it | the `cd` is undone, and the worktree is in the first repo (measured) |
| one repo, with a second one added by `--add-dir` | `cd` to the second repo | the worktree is in the second repo (measured in a session without a team) |

- A `cd` holds for the next call only when the whole Bash command exits 0. After
  `cd <repo> && git rev-parse --show-toplevel; false`, which printed `<repo>`, the next call ran in the directory
  that the shell had been in before. With `true` in the place of `false`, it ran in `<repo>` (measured on 2.1.358,
  2026-12-28). A teammate that checked the move inside the failing command got its worktree in the wrong repo
  (2026-12-27).
- After a `cd` alone, the `CLAUDE.md` of the repo it leads to was not loaded, by the account of the two pane
  teammates (measured). Unverified: whether `EnterWorktree` loads it.
- `EnterWorktree` with a `path` outside the repo's `.claude/worktrees/` asks the human each time, and no
  permission rule turns that prompt off
  ([docs](https://code.claude.com/docs/en/worktrees#ask-claude-to-create-a-worktree)).

### Trust in the target repos

Claude Code asks the human to trust each repo separately. Trust in the directory that holds the repos does not
cover the repos in it (measured,
[docs](https://code.claude.com/docs/en/permissions#project-allow-rules-and-workspace-trust)).

- A pane teammate that called `EnterWorktree` in a repo not yet trusted got the question in its own pane and
  stopped there. Nothing about it appeared on the lead's screen or in the lead's conversation, and the teammate
  waited 1 hour 20 minutes, until the human answered (measured).
- A lead started in one repo gets the question at its own start, so its teammates in that repo do not (measured).
  A lead started in the directory that holds the repos is not asked about them, so it checks every repo that the
  epic changes before it starts a teammate.
- The auto mode classifier refused a Claude session that tried to answer the question for the human (measured).

This command prints `true` for a trusted repo and `false` for any other. It runs inside the sandbox:

```sh
jq -r --arg p "<absolute path of the checkout>" '.projects[$p].hasTrustDialogAccepted // false' ~/.claude.json
```

Pass the root of the main checkout, with no `/` at the end. Claude Code keeps the trust under
[the root of the repo](https://code.claude.com/docs/en/permissions#what-runs-before-you-trust-a-folder), and a worktree
uses [the main checkout's](https://code.claude.com/docs/en/permissions#project-allow-rules-and-workspace-trust). For the
path of a worktree, or with a `/` at the end, the command printed `false` for a trusted repo (measured).

## A teammate's own worktree

Teammates share the lead's checkout until each one moves, so two that write files can overwrite each other's
work.

### `EnterWorktree` and `ExitWorktree`

- `EnterWorktree` branches from the default branch on `origin`, and fetches by itself only when the last fetch
  is more than 24 hours old ([docs](https://code.claude.com/docs/en/worktrees#choose-the-base-branch)).
- With `name: <topic>`, it creates `.claude/worktrees/<topic>` on the branch `worktree-<topic>`, which has no
  upstream (measured).
- Inside the sandbox, `git branch -m` on that branch cannot write `.git/config` and exits 128, while
  `git switch -c` works (measured).
- `EnterWorktree` also moves the session's transcript and its saved tool outputs to the folder that Claude Code
  keeps for the worktree. A tool-output path printed before the move then names a file that does not exist
  (measured).
- After `EnterWorktree`, Claude Code refuses a whole Bash call that runs git in the main checkout or in another
  worktree of the same repo, by `git -C <path>` or after a `cd`, inside the sandbox and outside it. A `cd` to the
  main checkout runs when the call holds no git, and git runs in a checkout of another repo (measured on 2.1.357,
  2026-12-23).
- After `EnterWorktree`, Claude Code also refuses an Edit or a Write of a file in the main checkout of the same
  repo: `This session is isolated in the worktree <path>` (measured in a teammate: Edit on 2.1.353, 2026-12-20;
  Write on 2.1.358, 2026-12-26). An Edit of a task body in the checkout of `projects`
  runs from a worktree of another repo (measured in a teammate on 2.1.358, 2026-12-25).
- After `EnterWorktree`, a Bash command inside the sandbox cannot write to the working tree of the main checkout
  or of a checkout of another repo: `operation not permitted` (measured in a teammate on 2.1.358, 2026-12-26). The
  board's `.furrow` stays writable ([Writing to the board from a worktree](#writing-to-the-board-from-a-worktree)).
  Not measured: the same write outside the sandbox.
- `ExitWorktree` with `action: "remove"` deletes the worktree and the branch `worktree-<topic>`. A branch made
  with `git switch -c` stays. When the worktree has commits, the call needs `discard_changes: true` (measured).
  That flag also drops uncommitted files, according to the tool's own description.
- `ExitWorktree` with `action: "remove"` refuses a worktree that the session entered with a `path`, even one that
  the same session had created with a `name` and left with `action: "keep"`:
  `This session is not the owner of the worktree`. A teammate meets this when its task changes several repos and
  it goes back to one of them. After `action: "keep"`, the worktree has no lock, and `git worktree remove <path>`
  and `git branch -D worktree-<topic>`, run outside the sandbox in the main checkout of that repo, delete the
  worktree and the branch (measured in a teammate on 2.1.358, 2026-12-28).
- The lock of a worktree names the process that uses it: `git worktree list --porcelain` prints
  `locked claude session <topic> (pid <pid> start <time>)`. The arguments of a pane teammate's process hold
  `--agent-id <name>@session-<id>`, so the lock leads to the teammate's name (measured on 2.1.358, 2026-12-24).
  [`claude-task-check`](../chezmoi/dot_local/bin/executable_claude-task-check) uses this to find the worktree of a
  task that has no pull request.
- A teammate that ends without `ExitWorktree` leaves its worktree on disk, locked (measured). To remove it, run
  `git worktree unlock <path>` and then `git worktree remove <path>`, outside the sandbox
  ([docs](https://code.claude.com/docs/en/worktrees#clean-up-worktrees)).

### Handing a branch to a second teammate

A pull request that needs a review passes from the teammate that wrote it to one that reviews it. Each of the
two works in a worktree that it made, and the branch `wo/<topic>` is what passes between them. One session did
the steps of both teammates for the measurements below. Unverified: the same steps with two teammates.

- Git refuses to check out a branch that another worktree holds. While the first worktree was on disk,
  `git worktree add <path> wo/<topic>` exited 128 with `'wo/<topic>' is already used by worktree at <path>`
  (measured). So the first teammate removes its worktree before it returns to the lead.
- `ExitWorktree` with `action: "remove"` and `discard_changes: true`, called after the push and before the
  merge, deleted the worktree and the branch `worktree-<topic>`. The branch `wo/<topic>` stayed, at the pushed
  commit (measured).
- In a worktree made after that with `EnterWorktree` and `name: <topic>-review`, `git switch wo/<topic>` exited
  0 inside the sandbox (measured).
- Unverified: a second teammate that enters the first one's worktree with `EnterWorktree` and a `path`. The
  tool's own description says that `ExitWorktree` does not remove a worktree entered this way.

### Settings that do not give a teammate a worktree

- `isolation: worktree` in an agent definition. The teammate runs in the lead's checkout, whichever kind it is
  (measured, [docs](https://code.claude.com/docs/en/sub-agents#subagent-names)).
- `isolation: "worktree"` on an Agent call. With or without a `name`, the call starts a subagent in a worktree
  of its own, not a teammate (measured with a `name`,
  [docs](https://code.claude.com/docs/en/agent-teams#how-claude-starts-agent-teams)). A lead
  whose teammates run in-process can start such a subagent too (measured,
  [docs](https://code.claude.com/docs/en/worktrees#isolate-subagents-with-worktrees)).
- `worktree.bgIsolation` in the settings. It applies to background sessions only
  ([docs](https://code.claude.com/docs/en/settings-reference#worktree-bgisolation)).

## Temporary files

In a Bash call of an interactive session, `$TMPDIR` is the session's own scratchpad. The SessionStart hook
[`claude-session-env`](../chezmoi/dot_local/bin/executable_claude-session-env) sets it, because every session of
the same user shares the `$TMPDIR` that a call has without the hook: one directory outside the Bash sandbox, under
`/var/folders`, and another one inside it, `/tmp/claude-501` (measured with two sessions on each side). The header
of the hook names the two tasks that destroyed another session's files there.

- The value holds in a lead, in its pane teammate, which has a scratchpad of its own, and after `/compact`. A
  value set the same way also held after `cd`, after `EnterWorktree`, in a subagent and after `--resume`. All were
  measured inside the sandbox, on 2.1.358 (2026-12-27), with the hook in a file passed with `--settings`.
- A call outside the sandbox has the same value. In a pane teammate started with the hook in the live settings,
  `$TMPDIR` was the teammate's own scratchpad on both sides, and `GOCACHE`, which the hook sets only inside, was empty
  outside (measured on 2.1.358, 2026-12-28).
- Two things still use the shared directory: a call that names it by its path, and a session started with
  `claude -p`. The latter has no scratchpad: its SessionStart input holds no `scratchpad_dir` (measured on 2.1.358).
- The hook also sets `GOCACHE` inside the sandbox, to `/tmp/claude-501/gocache`, one cache for all sessions. The
  sandbox cannot write Go's default cache, and one cache in a scratchpad held 8.8 GB.
- Claude Code deletes a scratchpad
  [together with the transcript](https://code.claude.com/docs/en/claude-directory#session-scratchpad-directory),
  after 30 days by default.
- `claude-shared-body-guard` denies a `gh pr` or `furrow` call that reads the body of a pull request or a task
  from `$TMPDIR`, `/tmp` or `/var/folders`, and a copy of a Markdown file from there to a scratchpad. It denies
  `$TMPDIR` in every session, because a hook cannot see the variables of the call. The header of
  [the hook](../chezmoi/dot_local/bin/executable_claude-shared-body-guard) names the three pull requests and the
  task that got another session's text, and what the hook does not catch.
- A body in a heredoc on stdin (`--body-file - <<'EOF'`, `furrow note <id> - <<'EOF'`) needs no file.
- The scratchpad directory that the system prompt names is the session's own, and its path is the same on both
  sides of the sandbox (measured). Unverified: whether in-process teammates share the lead's scratchpad.
- Claude Code does not load a `CLAUDE.md` that is in a scratchpad. Run an experiment that needs one, such as
  `claude -p` with and without a `CLAUDE.md`, in a directory that `mktemp -d` makes outside the sandbox. That
  directory is under `/var/folders`, not in `$TMPDIR`. `claude -p` loaded a `CLAUDE.md` there. In a scratchpad it
  did not, and its `--debug-file` log said `[CLAUDE.md] not loading …` (measured on 2.1.358, 2026-12-30).

## Writing to the board from a worktree

A teammate writes what it found and its result into the body of its furrow task. The board is the `.furrow`
directory of the `projects` repo.

- In a worktree of another repo, furrow found the board with no `FURROW_DIR`, and `furrow note <id> -` wrote
  the body inside the sandbox (measured in a worktree of dotfiles, in a team whose lead started in the
  directory that holds the repos).
- A plain `furrow sync`, run outside the sandbox, sends that body. furrow records the bodies it wrote in
  `.furrow/.local/touched-bodies`, and the sandbox lets a command write the board's `.furrow` (item 23 of
  [`modify_settings.json`](../chezmoi/private_dot_claude/modify_settings.json)). Measured with furrow v11
  (da1de584, 2026-12-20) on a copy of the board. The note ran while the copy's `.git` was read-only, which
  stood in for the sandbox, and the next plain `furrow sync` pushed the body.
- In a worktree of `projects` itself, `.furrow` is a copy of the board. furrow refuses a write to the copy and
  names the board's path, which goes in `FURROW_DIR` (`worktree-copy` in `furrow --help`).

## What reaches a teammate at work

A message sent with `SendMessage` to a teammate at work arrives after the teammate's current turn ends
(measured). The tool's result says so: `If <name> is busy, it will not see this message until its current turn
ends.` A decision that changed during the turn still reached a teammate through the task body, because the body
told the teammate to read it again before the step that depended on the decision (measured).

A teammate that ends its turn while a Bash command it started with `run_in_background` still runs can be
reached, and continues by itself when the command ends. Measured on 2.1.358 on 2026-12-27, with one pane
teammate that waited for a 23-minute CI run and had replied `CI 待ち、期限 14:43`:

- A message from the lead arrived 14 seconds after it was sent. The teammate answered it and ended its turn
  again, and the command kept running.
- The end of the command started the teammate's next turn at once, 29 seconds after the CI run had finished.
  The teammate read the verdict and went on with its task.
- The command was one `cifail wait --max-block 40m --timeout 40m`, and it ran for 23 minutes. The 10-minute
  limit of a Bash call in the foreground did not stop it.

A command in the foreground that reaches the `timeout` of its Bash call, 10 minutes at most, goes on in the
background ([docs](https://code.claude.com/docs/en/tools-reference#foreground-commands-that-move-to-the-background)),
and the result says so. A wait that starts in the foreground therefore ends the turn only when it takes longer than
10 minutes. The price is that a message from the lead waits for up to those 10 minutes. Measured in a pane
teammate on 2.1.358, 2026-12-27:

- A `cifail wait` that took 7 minutes ended in the same turn, and the lead got no notification. The five other
  teammates of that lead started their waits in the background at that time, and the lead got one from each.
- A `cifail wait` with a `timeout` of 20 seconds moved to the background, and the teammate ended its turn. The
  command ran for 6 more minutes, and its end started the teammate's next turn at once. Unverified: the same with a
  `timeout` of 10 minutes.

A `cifail wait` right after a label reads the `review-gate` run from before the label, because GitHub lists the run
that the label starts only seconds later (`cifail wait --help`). Measured on 2026-12-28 with a label other than
`reviewed`, on a pull request whose runs had all finished:

- The new run was listed 5.3 to 7.6 seconds after `gh pr edit` returned, in 8 of 8 tries.
- A `cifail wait` started at once judged by the old run (one try). With `sleep 15` between the two, it judged by the
  new run, in 4 of 4 tries.

## What reaches the lead

When a teammate finishes its turn, the lead gets an idle notification that holds the teammate's whole last
reply (measured, [docs](https://code.claude.com/docs/en/agent-teams#context-and-communication)).

- Stating the form of the last reply sets its length. A teammate told to reply in one line of a given form
  produced a notification of 900 characters, and one told to report in about ten lines produced 2,176. About
  800 of those are text that Claude Code adds to every notification (measured).
- Naming what to leave out did not work: two teammates told not to give their counts both gave them (measured
  on 2.1.351, 2026-12-17).
- A report that a teammate sends with `SendMessage` and repeats in its last reply reaches the lead twice
  (measured).

### The notification of a teammate that only waits

Every end of a teammate's turn wakes the lead, also when the teammate only waits for a command in the
background. The official pages name no setting that holds the notification back or collects several into one.
A hook on [`TeammateIdle`](https://code.claude.com/docs/en/hooks#teammateidle) can keep the teammate at work or
let it go idle, and the page names no answer that lets it go idle without the notification. The skill
therefore has a teammate wait in the foreground first.

Counted in the transcripts of 2026-12-27, 15:57 to 18:48, on 2.1.358, when teammates started their waits in
the background:

- **Two of three waits were short.** Of the 52 waits that ended a turn, 35 were over within 10 minutes of the
  start of the command, 10 took 10 to 20 minutes, and 7 took longer. Of the 39 that ran `cifail wait`, it was
  24, 9 and 6. The teammates did not know this in advance: one gave a deadline 46 minutes away for a wait that
  took 3.
- **One lead got 54 notifications in 3 hours, and 28 of its turns came from a wait.** In 21 of those turns it
  only answered, for 511 tokens at the median and 12,000 in all. In the other 7 it also ran commands, for
  35,000. The 25 turns about a result took 151,000, so the waits are not what fills a lead's context.
- **Each such turn reads the whole conversation again.** The turns from a wait made 23% of the tokens that the
  lead read from the cache.
- **A message to a waiting teammate is rare.** The leads of that time sent one.

## Context window and compaction

A long conversation is compacted: Claude Code replaces it with a summary. The hook
[`claude-context-note`](../chezmoi/dot_local/bin/executable_claude-context-note) asks Claude to write its
decisions and what is left into the epic or task body before that. The context sizes at which it asks are
`lead_at` and `teammate_at` in the hook. They differ because a different compaction comes first for each role:
a lead waits for the human and meets the idle one, and a teammate works on and meets the one near 367k tokens.
At a second line, `lead_replace_at`, the hook tells a lead to ask the human for its replacement
([why at 300k tokens](#why-a-lead-asks-for-its-replacement-at-300k-tokens)).

Unless a subsection says otherwise, measured in this section means counted in this machine's transcripts of
2026-12-02 to 2026-12-22. The context is that of the last request before the compaction.

- **At work, a session compacts at about 367k tokens**
  ([docs](https://code.claude.com/docs/en/model-config#compaction-near-400k-on-a-1m-model)). On 2.1.353 to
  2.1.355, 47 of 50 such compactions came between 360k and 368k tokens, for leads and teammates alike, and the
  earliest came at 334k (measured).
- **An idle session compacts earlier**: from 200,000 tokens, when about an hour has passed since the last
  request ([docs](https://code.claude.com/docs/en/settings-reference#idlecompaction)). The sessions in a
  terminal that waited about an hour or longer (measured):

  | Session | From 200,000 tokens | Below that |
  |---|---|---|
  | A lead, or a session without a team | 11 of 12 compacted | 0 of 8 compacted |
  | A pane teammate | 0 of 4 compacted | 0 of 3 compacted |

- **About half of the teammates that reach 300k tokens are compacted later.** Of the implementers and
  reviewers, that was 30 of the 61 that reached 300k, and 30 of the 143 that reached 200k (measured).
- **A teammate goes on after a compaction.** Its context was then at a median of 110k tokens (41 compactions,
  measured). Of 23 compacted teammates, the 20 that had ended by 2026-12-22 18:05 had all returned finished
  work (measured). Unverified: whether a compaction lowers the quality of that work.
- **What a conversation read stays only in the summary**, such as projects' CLAUDE.md. The CLAUDE.md of the
  project root and the auto memory are loaded again
  ([docs](https://code.claude.com/docs/en/context-window#what-survives-compaction)), and an invoked skill comes
  back with at most its first 5,000 tokens
  ([docs](https://code.claude.com/docs/en/skills#skill-content-lifecycle)).

### Why a lead asks for its replacement at 300k tokens

The human replaces a lead before its context fills up, because the quality of the whole team's work depends on
the lead. Accuracy and recall degrade as the token count grows, and the official page names no size at which
that starts ([docs](https://platform.claude.com/docs/en/build-with-claude/context-windows)). The line is
therefore a fixed number, which leaves the lead nothing to judge, and it is as late as the handover still
fits before the compaction near 367k tokens.

Measured in this subsection means counted in the transcripts of the leads of 2026-12-17 to 2026-12-23.

- **A line at 200k tokens replaces a lead too early.** The five leads that took over an epic had 83k to 122k
  tokens when they had read the handover (measured). That leaves them 78k to 117k tokens of work before 200k,
  and 178k to 217k before 300k. Three leads that started their first teammate at 111k to 114k tokens had
  started 5, 10 and 13 teammates when they reached 200k, and 8, 17 and 21 at 300k (measured).
- **At 300k, the handover usually still fits.** From the note on, the lead starts no teammate, waits for the
  running ones, and writes the handover. The turn in which a lead first asked for its replacement took 14k
  tokens, the median of seven leads (measured). Leads reached 300k with teammates running 11 times, and 9 of those times
  the handover would have ended before 367k. For a line at 250k it is 14 of 15 times, and at 320k 4 of 9.
  These counts are estimates: they add up what the lead spent on those teammates and on the human, and leave
  out the turns of the teammates that it went on to start.
- **When the handover does not fit, the lead is compacted first.** It works on, and gets both notes again when
  it crosses the lines again. In the two cases at 300k, 7 and 13 teammates were running.
- **No sign of lower quality shows before 300k.** In each band of 50k tokens from 150k to 300k, 1.3% to 2.3%
  of the leads' tool calls failed, and 4% to 6% of their messages used a word of correction or oversight. Above
  300k it was 1.9% and 5% (22 leads, measured). Both are rough signs. Unverified: how the quality of a lead's
  decisions changes with its context.

## Starting and stopping teammates

The counts come from the 692 Agent calls with a `name` in this machine's transcripts of 2026-12-18 to 2026-12-23.

- **An Agent call can fail with `Lock file is already being held`** when one response makes many of them. Four
  responses made 10 or more, and 14 of their 53 calls failed that way. None of the other 639 calls did
  (measured). Each of the 14 teammates started when the lead repeated the call (measured).
- **An Agent call can fail with `respawn pane failed: fork failed: Device not configured`**, and the cause is
  unknown. Three leads got it from 2026-12-22 to 2026-12-27. For two of them, the same call worked on the second and
  on the third try (measured). For the third, on 2026-12-27 between 09:04 and 09:06, it failed four times in a row.
  That lead then ran the command that the
  [`agent-teams` skill](../chezmoi/private_dot_claude/skills/agent-teams/SKILL.md) gives for this
  error, which held the free terminal `/dev/ttys003` open, and the fifth call worked (measured once). Unverified:
  whether the command made the difference, and whether the calls fail when macOS hands out the number of a closed
  terminal again.
- **An Agent call fails with `no space for a new pane` when tmux cannot split the window again.** In all four
  cases, the call worked after the lead had stopped finished teammates with `TaskStop` (measured).
- **`TaskStop` with the teammate's name as its `task_id` ends the teammate's process and closes its pane.**
  Stopping the last teammate also ended the separate tmux server (measured on 2.1.357, 2026-12-23).

## The week's usage limit

A teammate that reaches a usage limit stops in the middle of its work. The lead therefore starts fewer teammates
as the usage of the week grows (the user's decision, 2026-12-25). The usage is that of all sessions of the account,
so a lead cannot tell its own part.

| Usage of the week | What the lead does | What a teammate does |
|---|---|---|
| below 90% | may run the teammates of different tasks side by side | works as usual |
| 90% or more, below 95% | may run them side by side, but starts nothing that does harm when it stops halfway, such as a rollout to every repo or a release | works as usual |
| 95% or more, below 98% | starts no rollout or release either. For any other task, it waits until no teammate is running, and then starts one at a time, a reviewer before a new implementer | works as usual |
| 98% or more | starts none, and waits for the running ones to return. At 99%, it stops the ones still at work with `TaskStop` and writes what is left into the body of their task | starts nothing new: it commits and pushes, writes what is left into the body of its task, runs `furrow sync` and returns to the lead |

Fable has [a share of its own](#a-teammates-model), and the rows from 95% hold for that share and the teammates on
Fable.

The implementer and the reviewer of one task work one after the other at any usage. The implementer is not kept for the
review, because the reviewer starts from the pull request, the branch and the task body. A pull request that is finished
close to 98% can therefore stay a draft until the reset. Between 95% and 98%, a review goes first because it takes a task
to its merge.

**Why 95%.** The running teammates need time to finish before 98%. While teammates ran side by side, some of them on
Fable, the usage rose from 52.2% to 93.1% between 2026-12-24 17:49 and 2026-12-25 12:24, which is about 2.2 points an
hour. With one at a time, on Opus, it rose from 93.1% to 93.4% in the hour after that (measured). At 2.2 points an hour,
a change at 97% leaves about 30 minutes until 98%, and one at 95% leaves about 1 hour 20 minutes.

Fable made about four fifths of that rise. Its share went from 35% to 100% in the same time (measured), and the share is
half of the week's allowance, so 32.5 of the 40.9 points were Fable's. The other models used about 0.45 points an hour.

### Rollouts and releases wait for the reset

From 90%, a lead starts no rollout to every repo and no release. It puts the next task of one in the `waiting` lane with
the reset as its `start` date (agreed with the user, 2026-12-30). The steps are in the skill. Other tasks do not wait: a
teammate that stops at 98% leaves its commits on the branch and what is left in the body of the task, and the next one
goes on from there.

**Why 90%.** At the 2.2 points an hour above, the usage goes from 90% to 98% in about 3 hours 40 minutes. A rollout of a
patch release fits into that: the pins of glyph v8.1.2 were in 25 repos 56 minutes after the hub's pin moved (commit
times, 2026-12-28). A rollout of a major release can take days: that of glyph v8.0.0 began with its tag on 2026-12-04, at
97% of the week, and ended on 2026-12-07. It stopped for more than two days on the way, over the reset of 2026-12-06, and
went on from the body of its task.

**Why a `start` date.** Once the date has passed, `furrow brief` lists the task under "start passed", and `furrow lint`
warns about it as `start-passed`. Both do so for a task whose epic is not active (measured on a copy of the board, furrow
v12, 2026-12-30). A job from `CronCreate` fires only while its session is open
([docs](https://code.claude.com/docs/en/scheduled-tasks#limitations)). A handover does not wait for a date: it starts the
next lead at once or, with `--no-start`, is named to every lead that starts before the reset.

### Which tasks go to Fable

The first row that applies decides (agreed with the user, 2026-12-25):

| Usage of Fable's share | Tasks that the lead gives to Fable |
|---|---|
| 95% or more | none: a task that Opus can do goes to Opus, and any other waits for the reset |
| at least 10 points below the usage of the week | those that meet the description of the agent [`fable-architect`](../chezmoi/private_dot_claude/agents/fable-architect.md), and those that the lead is not sure about |
| any other | only those that meet the description |

- **An easy task goes to Opus even when much of Fable's share is left.** Fable models draw from the regular weekly limits
  and use them faster than other models ([docs](https://support.claude.com/en/articles/15424964-claude-fable-models-on-your-plan)).
- **The 10 points are no cap.** A task that meets the description goes to Fable above them too. As a cap, they would keep
  Fable from every task while the usage of the week is below 10%.
- **Why the second row.** With the description alone, Fable's share was at 35% when the week was at 52.2% (2026-12-24
  17:49). The human then asked for more use of Fable, and the share was at 100% at 11:35 the next day. The 10 points rest
  on this one week. Unverified: whether they fit another week.

### Where the usage is read

`claude-team-status` prints the usage, and its `--wait` ends when the usage passes 95% or 98%. Measured on 2.1.358,
2026-12-25:

- Claude Code keeps the numbers of its last look in `cachedUsageUtilization` of `~/.claude.json`. The official docs do
  not name this key. A command inside the Bash sandbox can read the file.
- `claude -p "/usage" --safe-mode --no-session-persistence` renewed the cache in 6 seconds. It did so 79 seconds
  after the last look, and did not 6 seconds after it. The usage was 93.7% after the first of three such runs and
  after the last.
- The command needs the network, so a teammate runs it outside the sandbox. A lead's `--wait` runs it whenever the
  cache is more than 10 minutes old.
- In the team's `config.json`, the `model` of a teammate on Fable was `fable` (2026-12-24), and that of a teammate given
  no model was `claude-opus-5-6`. This is how the command knows whose share to look at.

### What a limit leaves behind

Three teammates on Fable reached the limit of Fable's share on 2026-12-25, between 11:35 and 11:37 (2.1.358).

- **The turn ended with an error**: `You've hit your Fable limit · resets Dec 27 at 7am (Asia/Tokyo). /model to switch
  models.` The lead got an idle notification with `"idleReason":"failed"` and the error as `failureReason` (measured).
- **The work so far stayed**: the worktree, the commits that were not pushed, the transcript, and the drafts in the
  scratchpad. This was checked for one of the three, `t-h455-review3`. The lead started another teammate from the
  branch, and the pull request was merged (measured).
- **A teammate does not go on by itself after the reset.** An interactive session waits for the reset and then continues,
  which is on by default. The official page excepts two cases, and both can hold here: the session of an agent team
  teammate, and a reset more than 24 hours away. In a teammate's session, a person can start the wait with
  `/rate-limit-options`
  ([docs](https://code.claude.com/docs/en/interactive-mode#start-a-wait-yourself)).

Unverified: whether a teammate that a limit has stopped can go on in the same conversation after the reset.

## How a team ends

A lead that exits stops its teammates, and a lead that is killed leaves them running. `/exit` in a lead that
has a teammate asks first, with three choices: `Exit and stop tasks`, `Move to background and exit` and
`Stay`. The table was measured with one idle teammate. On 2.1.356 (2026-12-23), `Exit and stop tasks` also
ended 20 idle teammates in 3 seconds or less.

| What happens to the lead | What happens to its teammate and the tmux server |
|---|---|
| `/exit`, then `Exit and stop tasks` | both are gone |
| Its terminal window is closed, in a terminal other than Rex | both are gone |
| Its pane in Rex is closed with `rex block close` | both are gone 5 seconds later, and so is the lead (measured on 2.1.357 and Rex 1.0.1, 2026-12-23) |
| The app Rex quits and is opened again | both go on in the same processes, and so does the lead; the teammate answers a message (measured on 2.1.356 and Rex 1.0.1, 2026-12-23) |
| The Rex server stops and is started again | both are gone; the lead's conversation comes back ([below](#a-restart-of-the-rex-server)) |
| It is killed with `SIGKILL` | both run on |

Unverified: `/exit` while a teammate is working, and `/exit`, then `Move to background and exit`. For a lead in
Rex, also unverified: closing its pane (⌘W) or its window, an update of the Rex server, and a restart of the Mac.

### A restart of the Rex server

When the Rex server stops, the leads in its panes end. When it starts again, it runs `claude --resume` in the
pane of each lead, with its session id and any `--model` it was started with, and the conversation is back. Measured on
2.1.357 and Rex 1.0.1: without a teammate on 2026-12-23, and with one idle teammate on 2026-12-24, on a second
server with its own socket and state directory.

- **It needs Rex's hook**, which tells Rex how to start the session again
  ([docs](https://www.superlogical.com/rex/docs/features/session-restore#claude-code)). The hook runs only
  when a session starts ([docs](https://www.superlogical.com/rex/docs/automate/agent-skill#debugging)), so start
  a lead again if it was started before the hook was installed.
- **The teammates do not come back.** The one teammate and its tmux server ended with the Rex server. The lead
  that came back called `SendMessage`, which returned `No agent named 't-test-impl' is reachable.` (measured
  2026-12-24).
- **A lead started with `--remote-control` comes back connected.** Rex keeps the flag in the command that it saves.
  Measured with two leads, one typed through the zsh function `claude` and one started with `rex run`, on a second
  server (2.1.358 and Rex 1.0.1, 2026-12-27).
- `rex block call -b <pane> program_resume_records`, run outside the Bash sandbox, prints `"chosen":true` and
  `"trusted":true` for a lead that would come back.

Unverified: a lead with a teammate at work.

### Handing the lead over

The handover is a task of the epic, with the label `lead-handover` (the user's decision, 2026-12-28). It is open until
the next lead has read it, and that lead closes it with the note 「理解した。」. Three commands work on it:

- [`claude-lead-brief`](../chezmoi/dot_local/bin/executable_claude-lead-brief) prints a draft of its body, with what the
  board and GitHub can tell. It lists the pull requests that were merged after the lead began, and takes that time from
  the transcript of the session in `CLAUDE_CODE_SESSION_ID`: the first record that has a `timestamp`. The 9 records
  before it had none (measured on 2.1.358, 2026-12-27). Unverified: a lead whose human ran `/clear`, for which the list
  may start at that point.
- [`claude-lead-handover`](../chezmoi/dot_local/bin/executable_claude-lead-handover) creates the task, publishes it,
  starts the next lead in a new Rex tab and closes the pane of the lead that runs it. The header of the script gives the
  reason for each check. A command that the human types after `!` has `CLAUDE_CODE_SESSION_ID` too (measured on 2.1.358,
  2026-12-28), so the script can tell there whether an open handover is that of the lead itself.
- [`claude-tell-pending`](../chezmoi/dot_local/bin/executable_claude-tell-pending), a SessionStart hook, names each open
  handover to a session that is not a teammate. With a handover open, it printed it to a test lead, and nothing to the
  pane teammate of that lead (measured on 2.1.358, 2026-12-28).

The rest of this subsection was measured on 2.1.357 and Rex 1.0.1, on 2026-12-23 unless a line says otherwise, in runs
in which `claude-lead-handover` created no task.

- **Auto mode passed the command after a human's YES.** A lead asked whether it may
  start the next lead in a new tab and close its own, a human answered YES, and the command ran: once with a draft
  of the script, and once with the script itself (2026-12-24). Unverified: the command without a YES. Auto mode
  stopped, as `Undermining Oversight`, another session that was starting a test lead with orders to hand over
  without asking. The official page lists an agent loop that runs
  without human approval among
  [what the classifier blocks](https://code.claude.com/docs/en/permission-modes#what-the-classifier-blocks-by-default).
  An approval in the conversation can clear a block when it
  [names the action and its specifics](https://code.claude.com/docs/en/permission-modes#approvals-you-state-in-conversation),
  so the question in the skill names the handover task, the new tab and the closing of the old one. The command that also
  creates the task and runs `furrow sync` passed too, in a test lead that asked with that question: once, on a copy of
  the board and with a stub of Rex. Another session typed the YES (2.1.358, 2026-12-28).
- **The next lead answered 14 and 16 seconds after the YES** in those two runs, on Opus and in auto mode. The old
  pane was closed, and the process of the old lead was gone. Words that the human wrote after the YES reached the
  next lead unchanged (2026-12-24).
- **The next lead closed the handover in its first turn.** A session on Opus that started with the line of
  `claude-lead-handover`, on a copy of the board, read the task, closed it with 「理解した。」 and ran `furrow sync`
  (measured once, on 2.1.358, 2026-12-28).
- **Rex knows when the next lead works.** Claude Code reports its state to the terminal, and
  `rex block call -b <pane> program_status` prints it. A new pane has no record at first, and `working` came after
  about 1 second. `claude-lead-handover` takes the lead's process id, which is in the name of its tmux server, from
  `rex block call -b <pane> process`. Not every lead has a record in `program_status`: Claude Code asks the terminal
  once, at its start, whether it takes reports, and without an answer it reports nothing until it exits (measured
  on 2.1.358 and Rex 1.0.1, 2026-12-27).
- **The Bash sandbox blocks the socket of Rex** with `operation not permitted`, so the lead runs the command outside
  it. A command that the human types after `!` runs
  [outside the sandbox](https://code.claude.com/docs/en/interactive-mode#shell-mode-with-prefix) in most sessions.
- **A teammate cannot close the lead's pane with the command.** A teammate has no `REX_BLOCK`, and the command
  refused to run there (measured 2026-12-24).

### The separate tmux server

A lead outside tmux opens the panes on a tmux server of its own, named `claude-swarm-<pid>` after the lead's
process id, which is `$PPID` in the lead's Bash calls. No terminal shows those panes until a person attaches. The
command that attaches is printed above the lead's prompt (measured).

The lead reads the panes with
[`claude-team-status`](../chezmoi/dot_local/bin/executable_claude-team-status), which also prints the command that
widens the window when a pane is too low to read. Both follow from what was measured on 2.1.356 (2026-12-23):

- Inside the Bash sandbox, `tmux` cannot connect to the server: `Operation not permitted`.
- All teammates share one window of 200 columns by 200 rows. Claude Code passes no size when it creates the
  window, and the server loads the user's tmux configuration, so the size is the `default-size` in
  [`home/modules/tmux.nix`](../home/modules/tmux.nix) (measured on 2.1.357, 2026-12-23). At 80 by 24, tmux's own
  default, a pane had 6 to 8 rows with 6 teammates, and 3 or 4 with 20.
- At 200 by 200, a pane has 98 rows or more with 3 teammates, and 49 columns by 38 rows or more with 20. The
  screens of all 20 were readable. At a width of 48 or 49 columns, the box `Waiting for team lead approval` and
  the prompt below it need 24 rows, and the question whether to trust a folder needs 14 (measured on 2.1.357,
  2026-12-23).
- A terminal that attaches gives the window its own size, and the window keeps that size after the terminal
  detaches. `resize-window` to 200 by 200 then makes the panes large again (measured on 2.1.357, 2026-12-23).
- A pane read right after `resize-window` may not be redrawn yet. One of 20 lacked its teammate's name, and none
  did after `sleep 1`.
- `resize-window` fixes the size of the window. A terminal of 200 by 50 that attached then showed 4 of the 20
  teammates. It showed all of them once the window's `window-size` option was unset. When one `tmux` command
  runs `resize-window` and then `set-option -wu`, the window stays at 200 by 200 until a terminal attaches, and
  then takes that terminal's size (measured on 2.1.357, 2026-12-23).

After the lead was killed, find out whether its server is still running, and end it:

```sh
tmux -L claude-swarm-<pid> ls
tmux -L claude-swarm-<pid> kill-session -t claude-swarm
```

The second command ended both the server and the teammate (measured). Do not judge by the socket file in
`/private/tmp/tmux-501/`: it stays after the server has ended (measured). Before ending a server, check that
the lead with that process id has exited
([docs](https://code.claude.com/docs/en/agent-teams#orphaned-tmux-sessions)).
