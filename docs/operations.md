# dotfiles operations guide

> For the iron rules, the ownership split and the decision flows, see [CLAUDE.md](../CLAUDE.md). This document is a recipe book for "how to actually operate things".
> Every task here runs on **main alone + the PR flow** ([the GitHub / CI section of CLAUDE.md](../CLAUDE.md)).

---

<details>
<summary><b>1. When you edited <code>~/.config/&lt;app&gt;/...</code> (chezmoi)</b></summary>

### Scenario
`~/.config/chord/config.toml` or `~/.config/wand/config.toml` was edited directly, or changed by hand to match the latest behavior of the upstream (chord / wand, etc.). Feed that state into the dotfiles repository.

Work in a worktree on a feature branch. A plain `chezmoi` reads the main checkout
([`home/modules/chezmoi.nix`](../home/modules/chezmoi.nix)), so every command before the merge needs `--source "$PWD"`.

The managed files under dot_config are now unified to **all plain (no `.tmpl`)**. No template variable appears in what is checked, so they can be safely re-added with `chezmoi re-add`.

### Procedure

```sh
# ── ① Edit ~/.config (the live file = the target, edited directly)

# ② In the worktree, see what differs between its source and live
chezmoi --source "$PWD" diff ~/.config/chord/config.toml

# ③ Re-add live into the source of the worktree (live ──▶ source)
chezmoi --source "$PWD" re-add ~/.config/chord/config.toml
# e.g. ~/.config/wand/config.toml, ~/.config/facet/config.toml and ~/.config/halo/config.toml likewise
#   Note: once you edit the live file, re-add always comes first. Applying first overwrites
#     the live file from the stale source and the edit is lost.

# ④ Bring the source to main
git add chezmoi/dot_config/chord/private_config.toml
git commit -m ":memo:(chord)= sync the chord config into the chezmoi source"
glyph lint --range origin/main..HEAD   # always before pushing
git push -u origin wo/sync-chord-config   # the pre-push hook prints its notice (§5.11)
gh pr create --title "..." --body "..."
gh pr merge --auto --squash

# ⑤ After the merge, bring main to live. The bodies match already, but a run_onchange_
#    script (chord-validate) is still to run.
dotfiles-live --apply
```

### ⚠️ The merge and live are two ledgers

A merge changes nothing on this Mac, and `chezmoi apply` changes nothing in git. Until ⑤, live does not have what
main has. [After the merge](#after-the-merge-bring-chezmoi-to-live) says how to bring it there.

</details>

---

<details>
<summary><b>2. You want to add a GUI app (a <code>.app</code> bundle)</b></summary>

### Procedure

```sh
# 1. Check whether the cask exists
brew search foo
brew info --cask foo

# 2. (optional) trial install
brew install --cask foo
# Launch it and try → continue if it is good, brew uninstall and stop if it is not

# 3. Append to casks in system/modules/homebrew.nix (a one-line comment is required)
#    casks = [
#      ...
#      "foo"             # what the app is / why it goes in
#    ];

# 4. Decide whether chezmoi needs to be involved
#    ~/Library/Containers/...      → not needed (under the sandbox, hard to track)
#    ~/.config/<app>/...           → needed, follow the procedure in section 1
#    ~/Library/Preferences/*.plist → write it in defaults.nix (not chezmoi)

# 5. Non-destructive check locally
cd "$(ghq root)/github.com/akira-toriyama/dotfiles"
nix flake check --no-build
nix run .#darwin-rebuild -- build --flake .#default --impure

# 6. PR
git checkout -b wo/add-foo-cask
git add system/modules/homebrew.nix
glyph lint --range origin/main..HEAD   # always before pushing
git commit -m ":sparkles:(homebrew) declare the foo cask"
git push -u origin wo/add-foo-cask
gh pr create
# CI's "Verify casks installed" catches a typo in the cask name

# 7. After the merge, reflect it on this machine
gh pr merge <PR#> --auto --squash
git checkout main && git pull
sudo /run/current-system/sw/bin/darwin-rebuild switch --flake .#default --impure
# Effectively a no-op if you already trial-installed it by hand
```

### For a cask from a custom tap

Add `homebrew.taps = [ "owner/repo" ]` as well. Existing example: `openclaw/tap` for `peekaboo` (a brew — no cask currently comes from a custom tap).

If `brew bundle` fails with `No available formula with the name "<owner>/<tap>/<name>"` and that tap is not the one
you declared, upstream has moved the formula there: replace both the tap and the formula name in `homebrew.nix`.
Until then only that formula fails, and `brew bundle` installs the rest. After the replacement, `brew bundle`
reinstalls the formula from the new tap, which also takes it to the version there.
(Homebrew 7.0.15, measured on 2026-12-27 with `peekaboo`, which moved from `steipete/tap`.)

</details>

---

<details>
<summary><b>3. You want to add a Mac App Store-only app</b></summary>

No MAS app is in use right now, and installing via `homebrew.masApps` is not used.

**⚠️ A constraint still in force**: `bootstrapBrewOverride` in `flake.nix` force-empties `homebrew.masApps`
with `lib.mkForce { }` (so that switch does not fail on a bootstrap/CI/VM that is not signed in to
the App Store. PR #108 unified this into one policy shared by everyday use and bootstrap).
**Whatever you declare in masApps, live is `{}`** — "declared but not installed" is not a defect.

**Xcode is not a MAS concern here**: it is installed via `xcodes` (declared in
`home/modules/packages.nix`), not via the App Store. On a new Mac you run the `xcodes`
command that `install.sh` prints after `✓ 完了`, because it asks for the Apple ID.
[`chezmoi/run_onchange_after_install-xcode.sh`](../chezmoi/run_onchange_after_install-xcode.sh)
runs the same command only in a `chezmoi apply` that you start in a terminal. The mas route was
rejected — mas 7 shells out to sudo internally (measured 2026-09-02) and adds an App Store
sign-in prerequisite for nothing.

If any other MAS app becomes necessary in the future:

- (a) install it manually from the App Store (the most reliable), or
- (b) bring in the `mas` CLI temporarily (it is in nixpkgs; not kept around because usage is zero)
  and run `mas install <id>` by hand — note mas 7 renamed first-time acquisition to `mas get`
  (`mas install` only covers previously gotten apps) and requires sudo
- If you want to go back to declarative, start from designing how to relax `bootstrapBrewOverride`
  (splitting the configuration on a signed-in assumption, etc.)

</details>

---

<details>
<summary><b>4. Everything else (CLI / runtime / DSL config / custom tap / macOS defaults / secret)</b></summary>

The decision follows [the install-target decision flow in CLAUDE.md](../CLAUDE.md). Here is just a quick reference for which file to edit:

| Kind | File to edit | Example |
|---|---|---|
| A general-purpose CLI available in nixpkgs | `home/modules/packages.nix` | `jq`, `gh`, `chezmoi`, `_1password-cli` |
| A CLI not in nixpkgs / macOS-only | `brews = [ ... ]` in `system/modules/homebrew.nix` | `cliclick`, `terminal-notifier` |
| Custom tap | `taps = [ ... ]` in `system/modules/homebrew.nix` + the matching `casks/brews` | `openclaw/tap` → `peekaboo` |
| Runtime (node / python / go / rust) | `globalConfig.tools` in `home/modules/mise.nix` | `node = "lts"`, `python = "3.13"` |
| Program config that has a DSL (zsh / git / mise, etc.) | `programs.*` in `home/modules/*.nix` | `programs.zsh.*`, `programs.mise.*` |
| macOS defaults (dock / finder / -g, etc.) | `system/modules/defaults.nix` | `system.defaults.dock.autohide`, etc. |
| Hand-edited raw dotfile / binary asset | `chezmoi/dot_*` | `chezmoi/dot_config/chord/...` |
| Secret (key / token / PAT) | None: it stays in 1Password, and a script reads it (§5.5) | `op-sa read "op://Automation/<item>/<field>"` |

### How each edit is reflected

| What was edited | Command that reflects it |
|---|---|
| `home/` alone | `home-manager switch` (no sudo), after the merge |
| `flake.nix`, `flake.lock`, `system/` | `darwin-rebuild switch` (sudo). It brings `home/` along |
| `chezmoi/...` | `dotfiles-live --apply`, after the merge |
| Nix and `chezmoi/` | the `switch` of the first two rows → `dotfiles-live --apply` (the order matters; Nix puts things like the `op` CLI in place first) |

### After the merge: bring home/ to live

When a pull request changes nothing of Nix outside `home/`, run this in the main checkout, outside the Bash sandbox:

```sh
git pull --ff-only
nix run .#home-manager -- switch --flake .#default --impure
```

- It asks for no password, and Claude runs it without the user. When Claude Code's auto mode refuses it, do not try
  another way. Ask the user to type the same command after `!`.
- It activates the generation that `darwin-rebuild switch` would activate from the same checkout, so a later
  `darwin-rebuild switch` changes nothing in `home/`
  ([the decision](reproduction-architecture.md#41-decision-home-manager-switch-beside-darwin-rebuild-switch-2026-12-27)).
- `dotfiles-live` names the command only next to undelivered changes of `chezmoi/`, or when its `--apply` pulled the
  change. After the merge of a pull request that changes `home/` alone, it says `nothing left`.
- To go back: [§5.2](#52-rollback).

### After the merge: bring chezmoi/ to live

**Run `dotfiles-live` right after the merge of a pull request that changes `chezmoi/`**, outside the Bash sandbox:

```sh
dotfiles-live            # read-only: what origin/main has and live does not, and the commands to run, in order
dotfiles-live --apply    # pull the checkout (ff-only), apply those targets and no others, read live again
```

- It compares live with `origin/main` itself. `chezmoi status` compares live with the checkout, so it
  cannot show a change that the checkout does not have yet.
- When the checkout also lacks nix changes, the first command puts the pull and the `switch` before `--apply`. It
  names the `switch` that the changes need. The user runs the one with sudo, because it asks for the password.
- **`--apply` never overwrites a live edit**: a file that changed since chezmoi last wrote it, or whose content main
  never had. It names the file, applies nothing and exits 1. Whether to keep or drop the edit is the user's decision.
- When Claude Code's auto mode refuses `dotfiles-live --apply`, do not try another way. Ask the user to type
  `! dotfiles-live --apply`.

`dotfiles-live --help` has the rows and the exit statuses. The daily `dotfiles-drift-check` makes the same comparison,
with `origin/main` as last fetched.

</details>

---

<details>
<summary><b>5. Other operations</b></summary>

### 5.1 Uninstalling

```sh
# For a cask
# 1. Delete the line from system/modules/homebrew.nix → PR → merge
# 2. cleanup="none", so live keeps it; remove it by hand:
brew uninstall --cask foo

# For a Nix package
# 1. Delete it from home/modules/packages.nix → PR → merge
# 2. home-manager switch removes it (section 4)
```

Switching `homebrew.onActivation.cleanup` to `"zap"` auto-uninstalls undeclared brews/casks. **It stays `"none"` on this Mac**: the change to `"zap"` comes with the next new Mac (projects t-e77z; the user's decision of 2026-12-27, [the section of CLAUDE.md on known pitfalls](../CLAUDE.md#既知の落とし穴読まずに直そうとしない)).

### 5.2 Rollback

A rollback is the immediate escape when something goes wrong after a `switch`. Use the one of the command that ran last.

```sh
# After darwin-rebuild switch: one generation back, home/ with it
sudo /run/current-system/sw/bin/darwin-rebuild --rollback
darwin-rebuild --list-generations

# After home-manager switch: home/ alone, one generation back, without sudo
nix run .#home-manager -- switch --flake .#default --impure --rollback
nix run .#home-manager -- generations
```

`home-manager` records only the generations of its own runs. Until it has recorded two, `--rollback` stops with
`no profile version older than the current`.

### 5.3 Drift detection (an instant check on this machine)

```sh
# chezmoi side
dotfiles-live       # origin/main ↔ live: what is missing in live, and live edits
chezmoi diff        # the checkout ↔ live: the content that differs

# Nix side
nix flake check --no-build                                          # eval/types
nix run .#darwin-rebuild -- build --flake .#default --impure        # non-destructive build

# brew side (declared vs actually installed)
brew list --cask | sort                                                          # actually installed
nix eval --json '.#darwinConfigurations.default.config.homebrew.casks' --impure \
  | jq -r '.[].name' | sort                                                           # declared
diff <(brew list --cask | sort) \
     <(nix eval --json '.#darwinConfigurations.default.config.homebrew.casks' --impure | jq -r '.[].name' | sort)
```

### 5.4 Bootstrapping another PC

On a new Mac (after the Apple Silicon chip transfer, one shot in the terminal — the
canonical pre-reqs and the one-liner live in the private repo
[dotfiles-private docs/bootstrap.md](https://github.com/akira-toriyama/dotfiles-private/blob/main/docs/bootstrap.md);
this copy must match it):
```sh
sudo -v && sh -c "$(curl -fsLS https://raw.githubusercontent.com/akira-toriyama/dotfiles/main/install.sh)"
```

The leading `sudo -v` is not decoration: install.sh runs every sudo with `-n` (macOS
`PASSWORD_TIMEOUT 0` would otherwise hang forever on a prompt), so without a live
ticket it fails immediately at `P1-sudo`. Rehearse changes in a Tart VM first (§5.15).

That alone does:
1. Xcode CLT install
2. Nix install (Determinate)
3. flake clone → git hooks enabled (`core.hooksPath = .githooks`, §5.11) → `darwin-rebuild switch --flake .#default --impure` (casks / brews / macOS defaults in one go; masApps is skipped because `bootstrapBrewOverride` forces it to `{}`)
4. `chezmoi apply` (places dot_* / private_*)
5. `run_onchange_` runs automatically (VSCode extension install / chord-validate, etc.)

Details: [docs/reproduction-architecture.md](reproduction-architecture.md)

### 5.5 Secret handling (YOU MUST)

From [the section of CLAUDE.md on secret handling](../CLAUDE.md#secret-の扱い必ず守る):

- Never `print / log / echo / commit` a plaintext value, or write one literally into a template
- Reference it from a chezmoi template: `{{ onepasswordRead "op://Vault/Item/field" }}`
- Reference it from a shell: `$(op read "op://...")` / `$(gh auth token)` / `$ENV_VAR`
- When placing it as a file, the `private_*` (mode 600) or `encrypted_*` (age/gpg) prefix is required
- Do not write a secret into `home.file.*.text` (`/nix/store` is world-readable)

### 5.6 What each CI job means

[.github/workflows/ci.yml](../.github/workflows/ci.yml) plus the chord-specific verify-* workflows:

`ci.yml` has 12 jobs. **If a job is missing from the table, ci.yml is authoritative** (this table is an explanatory copy).

| Job | What it does | runner |
|---|---|---|
| `nix flake check (eval only)` | Nix eval/type checking | ubuntu-latest |
| `lint` | `scripts/lint --ci` (the PR/push gates: ruff / ruff-format / mypy / shellcheck / shfmt / exec-bit / tmpl-shellcheck / actionlint / typos / lychee / doc-paths / gitleaks — `lychee-external` is the nightly job below) | ubuntu-latest |
| `convention / executable_ prefix` | Enforces the `executable_` prefix on shebang scripts under `chezmoi/` (exceptions: `run_*` / `modify_*` / `.chezmoiscripts/`) | ubuntu-latest |
| `script test` | The unittests in `scripts/` | ubuntu-latest |
| `chezmoi templates render` | execute-template verification of every `.tmpl` (with the latest version from get.chezmoi.io) | ubuntu-latest |
| `docs link check (external URLs)` | lychee including external URLs. **nightly / manual only**, outside `ci-gate`'s needs | ubuntu-latest |
| `chord config / validate` | Calls verify-chord-validate.yml (below), because a chord release or a change to the tap's formula does not start that workflow. **nightly / manual only**, outside `ci-gate`'s needs | macos-26 |
| `detect flake-affecting changes` | Decides whether the PR touched flake/nix/ci.yml and emits whether the two jobs below may run | ubuntu-latest |
| `darwin-rebuild build (macOS)` | A real build (cask downloads included; non-destructive) | macos-latest |
| `darwin-rebuild switch smoke (macOS)` | A real switch + PATH/cask verification + `chezmoi apply` (side effects are fine on an ephemeral runner) | macos-latest |
| `ci-gate` | Needs all of the above. **The only required check in branch protection** | ubuntu-latest |
| `notify red main` | Opens an issue `CI red on main: <job id>` for each job that fails on `main`, and closes it when that job is green there (does not run on PRs or for another branch) | ubuntu-latest |

The separate chord-specific workflows:

| Job | What it does | runner |
|---|---|---|
| `validate` (verify-chord-validate.yml) | chord config strict validation with the tap's released chord | macos-26 (the tap's formula requires macOS 26) |
| `verify` (verify-chord-doc.yml) | chord doc sync verification | ubuntu-latest |

### 5.6.1 Running lint on this machine / when gitleaks goes red

```sh
nix develop .#lint --command scripts/lint            # the same command and the same binaries as CI
nix develop .#lint --command scripts/lint python     # only part of it (docs / python / secret / shell / tmpl / workflow)
nix develop .#lint --command scripts/lint external   # link checking of external URLs (does not run by default)
```

**`external` is opt-in**. A gate that hits the network fails on someone else's 5xx / rate limit,
so do not mix it into the PR verdict (it is not in `ci-gate`'s needs). What runs it is the
`docs link check (external URLs)` job, on nightly and `workflow_dispatch`, and `notify-red-main` opens
an issue for a red on `main`. That a bare `scripts/lint` does not hit the network is pinned by `test_lint.py`.

**Do not run `scripts/lint` outside the devShell.** `ruff` and `mypy` are only in `devShells.lint`, so a run outside it
stops at the first gate with a `FileNotFoundError` (measured 2026-12-28). The groups that need neither, such as `docs`
and `shell`, do run, but with the tools of `~/.nix-profile`. Those have the versions of the last switch, so after a
change of `flake.lock` they can differ from CI's until the next switch. On 2026-12-27 the last switch had typos 1.48.0 and
shfmt 3.13.1, while `flake.lock` pinned typos 1.53.0 and shfmt 3.15.0.
The single canonical source for tool versions is `flake.lock`, distributed by `devShells.lint` ([flake.nix](../flake.nix)).
**Do not confuse a tool that merely happens to be on PATH on the dev machine with a devShell declaration** — `chezmoi`
also comes from `home.packages`, so forgetting to add it to the devShell still goes green here and only CI fails.

**When gitleaks reports a true positive** (do not rewrite history — absolute rule 4):

1. **Rotate the key first** (this is a public repo, so act on the assumption that it leaked the moment it was pushed)
2. Append the fingerprint to `.gitleaksignore` to bring CI back to green
3. `gitleaks git` looks at the whole history of every ref every time, so **leaving a true positive alone keeps `ci-gate` permanently red**

> CI's limit is that it only runs **after** a push. Stopping it at push time is the job of GitHub's
> secret scanning push protection, and that lives in the repo settings (Settings → Code security).

### 5.7 run_onchange_ scripts

`chezmoi/run_onchange_*` is the mechanism **"re-run when the hash of the rendered body changes"**. `ls chezmoi/run_onchange_*` lists the scripts, and the comment at the top of each one says what it does.

The `.tmpl` suffix is optional (only when it is needed). An example of each case:

- `run_onchange_after_chord-validate.sh.tmpl` — validates with `chord config --validate` when the chord config changes. It embeds the hash of the **external** chord config via `{{ include "..." | sha256sum }}`, so **`.tmpl` is required**.
- `run_onchange_install-vscode-extensions.sh` — runs `code --install-extension` when the extension list changes. The extension list is written straight into the right-hand side of `for ext in ...` in the script body → the re-run decision uses the body hash, so **`.tmpl` is unnecessary** (made plain in PR #108).

Use `.tmpl` + `{{ include "..." | sha256sum }}` only when you want a change in an external file's content to be the re-run trigger. If a declaration inside the script body is enough, plain `.sh` is fine.

For a new one, **`run_onchange_` is the default** (idempotent), not `run_once_`. `run_once_` is for a bootstrap that truly happens only once.

Do not use a plain `run_` or `run_after_` script, which runs on every apply. `chezmoi status` lists it as `R` and `chezmoi verify` exits 1 even right after an apply, so the pre-push hook (§5.11) would warn on every push that touches chezmoi/ (measured 2026-12-27, chezmoi 2.70.5).

`run_after_provision-op-sa-token.sh` is the one exception, because its work can become possible only after the first apply: it needs `op signin`. A `run_onchange_` script that skips and exits 0 is recorded as done, and the apply after the sign-in does not run it (measured 2026-12-27, chezmoi 2.70.5). [`chezmoi/.chezmoiignore`](../chezmoi/.chezmoiignore) leaves the script out once the token file has content, so `status` is empty and `verify` exits 0 from then on (`scripts/test_provision_op_sa_token.py`). Until then, the `R` means that the token is missing.

#### House rule: the blast radius when moving `.tmpl` / the chord config

- **The `.tmpl` itself is read-only**: `run_onchange_after_chord-validate.sh.tmpl` only reads the chord config with `include` and runs `chord config --validate`, so **it does not write to another repo and produces no side effects**. `verify-chord-validate.yml` also narrows its apply target to `~/.config/chord`. There is no need to worry that "editing the `.tmpl` breaks another repo".
- **Four places point at the same chord config path**, so fix a rename/move in all of them at once (after the `.tmpl` was dropped in PR #108, PR #123 actually hit a stale reference):
  1. `{{ include "dot_config/chord/private_config.toml" | sha256sum }}` in `chezmoi/run_onchange_after_chord-validate.sh.tmpl`
  2. the `paths:` filter in `.github/workflows/verify-chord-validate.yml`
  3. the `paths:` filter in `.github/workflows/verify-chord-doc.yml`
  4. `CONFIG` in `scripts/gen-chord-doc.py`
- **Keep the config syntax in step with the released chord**: `verify-chord-validate.yml` installs the **released** chord from the brew tap (`akira-toriyama/tap`) and runs strict validation. If the config syntax runs ahead of the released version, CI fails. Until the tap catches up, use the local build in §5.10, or land the syntax change together with a tap release.

### 5.8 Quick reference of frequently used commands

```sh
# Checking
dotfiles-live                                                  # origin/main ↔ live, after a merge
chezmoi --source "$PWD" diff <target>                          # the source of this worktree ↔ live, before a merge
nix flake check --no-build                                     # Nix eval
darwin-rebuild build --flake .#default --impure                  # non-destructive Nix build

# Reflecting
dotfiles-live --apply                                          # bring the merged chezmoi/ to live
nix run .#home-manager -- switch --flake .#default --impure    # bring the merged home/ to live
sudo /run/current-system/sw/bin/darwin-rebuild switch \
  --flake .#default --impure                                     # switch the Nix system and home/ (sudo required)

# Into the source
chezmoi add <path>                                             # add something new
chezmoi re-add <path>                                          # update an existing file
chezmoi chattr +template <path>                                # turn it into a .tmpl

# 1Password
op signin                                                      # first of all
op read "op://Vault/Item/field"

# Repositories
ghq-get-mine                                                   # bulk-clone one's own (active) repositories into workspace (idempotent, §5.12)
```

### 5.9 Standard troubleshooting

| Symptom | What to check |
|---|---|
| `darwin-rebuild switch` fails on something PATH-related | sudo does not inherit PATH → **call it with the full path** `sudo /run/current-system/sw/bin/darwin-rebuild ...` |
| PATH looks broken in the parent shell after a switch | a false positive from inheriting `__NIX_DARWIN_SET_ENVIRONMENT_DONE=1` → **a new terminal** or `env -i HOME=$HOME /bin/zsh -l -c '...'` |
| `chezmoi apply` stops at a prompt | the MM state → `--force` to prefer source, or re-add to prefer live |
| `chezmoi` warns `skipped azooKey's settings` | macOS 27 denies the terminal access to azooKey's data, and `.chezmoiignore` leaves azooKey out so that the rest still applies → nothing to do. azooKey keeps the settings it has, and each `chezmoi` run checks the access again. No way to allow the access is known: in Rex, System Settings → Privacy & Security → Files & Folders shows no switch for azooKey under `Rex Server`, and adding azooKey's `Data` folder there with + has no effect (measured 2026-12-27, macOS 27.3.1, Rex Server 1.0.2) |
| a cask fails in CI | typo in the cask name / discontinued / macOS requirement mismatch → check with `brew info --cask <name>` |
| `system.defaults` does not reach an app | TCC/sandbox-protected areas (Mail/Safari/Calendar, etc.) are not applied even when switch succeeds; do not chase it |

### 5.10 Running a local build of chord

Use this when a chord change is on chord's `main` but not in the tap's release yet. It installs the build as
`/Applications/Chord.app` and starts it from the LaunchAgent `com.chord.chord`.

```sh
# 1. Export origin/main. The clone is shared with other sessions, so leave its branch and files alone.
CHORD_REPO="$(ghq root)/github.com/akira-toriyama/chord"
BUILD="$(mktemp -d)"
git -C "$CHORD_REPO" fetch origin
git -C "$CHORD_REPO" archive origin/main | tar -x -C "$BUILD"
cd "$BUILD"

# 2. Build and sign Chord.app, then replace the installed one and restart the daemon
./setup-signing-cert.sh
./scripts/install-launchagent.sh

# 3. Check the running daemon: "version" is the build's, "ax_granted" is true
/Applications/Chord.app/Contents/MacOS/chord query --status
```

- **Run `setup-signing-cert.sh` first.** It makes `install-launchagent.sh` sign the build with the `chord-dev` identity, and
  macOS ties the Accessibility grant to that identity. Without it, the build is signed ad-hoc, the grant is lost, and
  the daemon exits with 1 until you grant it again.
- `setup-signing-cert.sh` needs the login password when `codesign` cannot use the `chord-dev` key yet. It then has to
  run in a terminal, and stops with exit 1 anywhere else.
- **`install-launchagent.sh` stops with exit 2 when the tap's chord is installed too**, because two daemons would compete
  for the event tap. Its message gives the commands that remove the tap's chord.
- To go back to the tap's release: if `readlink "$(which chord)"` prints a path in `/Applications/Chord.app`, delete that
  link. Then run `./scripts/uninstall-launchagent.sh --purge` in an export made as in step 1, and follow
  [Install in chord's README](https://github.com/akira-toriyama/chord#install).

Measured on 2026-12-22 in a Tart VM (macOS 26.5, chord 5.0.0), except what a new build does to an existing grant: the VM
had none. Two different builds signed with `chord-dev` had the same designated requirement, and an ad-hoc build had one that
names its own hash.

### 5.11 The pre-push hook (a warn-only notice that live lacks the pushed source)

[`.githooks/pre-push`](../.githooks/pre-push) runs `chezmoi --source ./chezmoi verify` before a push that touches chezmoi/ and **prints a notice if that source and live differ (a pending "R" in `chezmoi status` counts too)**. Before the merge that is the expected state, because live gets the change [after the merge](#after-the-merge-bring-chezmoi-to-live).

**warn-only (since 2026-07-03)**: it used to stop the push on drift, but because this repo is run Claude-Code-led, it was relaxed to "do not stop (always let it through, warn only)". The reason = in the Claude-led flow of edit source → apply → push the forgotten-apply kind of accident rarely happens, while the real damage was the friction of false firing, where the constant drift of tools under development such as facet stopped even unrelated chezmoi/ pushes (PR #185 forced `--no-verify`). The permanent guarantee that the source can be applied is carried by CI (darwin build/switch smoke + `chezmoi apply` + templates render) and main's branch protection. `dotfiles-live` brings live along after the merge.

#### Enabling it (setting `core.hooksPath`)

git **does not automatically enable a hook/setting that ships inside a clone** (a security design that prevents code from running the moment you clone a malicious repo). So `core.hooksPath` has to be set in each clone:

- **A new PC**: `install.sh` sets it in its `repo` phase, right after the clone.
- **The first clone that runs `chezmoi apply` on a Mac** (ghq / a manual `git clone`, etc.): [`chezmoi/run_onchange_after_enable-git-hooks.sh`](../chezmoi/run_onchange_after_enable-git-hooks.sh) finds the root of that clone from `CHEZMOI_SOURCE_DIR` and sets it best-effort.
- **Every other clone**: set it by hand, once per clone. `chezmoi apply` does not set it there, because chezmoi records the script as run for the Mac, not for the clone, and runs it again only when the script changes (measured 2026-12-27, chezmoi 2.70.5).

```sh
git config core.hooksPath .githooks
```

Other notes:

- **Warning only**: drift does not stop the push (warn-only). Only when you do not even want the warning text, skip the hook itself with `git push --no-verify`.
- In an environment without chezmoi (CI / mid-bootstrap) the hook does nothing and lets it through (skipped via `command -v chezmoi`).
- **Scope**: only a push that touches chezmoi/ is inspected (a push of only `docs/` or `*.nix` goes straight through without verify). The old behavior's problem of "any drift stops even an unrelated push" is resolved.

### 5.12 Bulk-cloning one's own repositories (ghq-get-mine)

A command that bulk SSH-clones one's own active (non-archived) repos on GitHub into `/Volumes/workspace`
in the ghq layout. Forks and private repos included.

```sh
ghq-get-mine
```

- **When**: following along after creating a new repo / on a new Mac, install.sh's `clone` phase runs it automatically
  (the only opt-out is `--skip-clone`)
- **Idempotent**: an already-cloned repo is a no-op (`-u` is not passed = the working copy is inviolable)
- **Prerequisites**: gh authentication (or `GITHUB_TOKEN`) + SSH reachability to GitHub. If they are not in place it
  fail-fasts with a one-line warning → re-running it once they are in place fills in only what is missing
- The real thing: `writeShellApplication` in
  [home/modules/packages.nix](../home/modules/packages.nix)

### 5.13 The azooKey smart conversion bridge (azookey-bridge) — retired (2026-08-04)

azooKey's 「いい感じ変換」 (smart conversion, Ctrl+S while converting) used to run through a local bridge (a resident on
`127.0.0.1:8787` + swapping the endpoint of azooKey's "OpenAI API" backend), but
**the bridge, the LaunchAgent and the defaults declarations were all removed**. Smart conversion is back at
azooKey's default (Off).

In case it is ever wanted again, the reasons for retiring it (all measured on the real machine):

- **The speed does not get there**. One Ctrl+S on the real machine takes 8.1–14.9 seconds. And that floor is
  not the inference but the startup of the `claude` CLI itself (even a one-word `hi` takes 5.3–6.2 seconds), so
  it does not shrink by trimming the prompt or swapping the model. Unusable as an IME response.
- **The fast path (on-device FoundationModels, ~1 second) is not good enough in quality**.
  Against the 8 real stock prompt cases restored from the azooKeyMac binary, 1–2 were correct.
  It only hits when the input matches a stock few-shot example literally.
  `明日の会議を<えんき>` returned weather candidates, and `ありがとう<えいご>` returned
  Spanish 3/3. Two prompt variants that cut off the imitation of the examples made it worse, 0/5.
- In other words, **the fast path and the correct path cannot both hold**. The permanent fix is an
  upstream prompt correction to azooKey-Desktop (projects t-22se). The verification log is projects t-85fn.

</details>

---

## 5.14 Do not make the temporary files in `~/.claude` a permanent store (invariant)

`~/.claude/` is Claude Code's **runtime directory**, and the only things under declarative management are
those under `chezmoi/private_dot_claude/` (`CLAUDE.md` / `agents/` / `rules/` / `skills/` /
`modify_settings.json`). Any other file that ends up there is **backed up nowhere**.

- **Cloud sessions get the global `CLAUDE.md` from `main`, not from chezmoi.** The setup script of the
  personal cloud environment `Default` (claude.ai, not in any repo) downloads
  `chezmoi/private_dot_claude/CLAUDE.md` from `raw.githubusercontent.com` into the session's home, because a
  cloud session never reads the Mac's copy. Renaming or moving the file breaks that silently; a change
  reaches new cloud sessions when the environment cache is rebuilt (about every two days).

- **Do not make `~/.claude/plans/` or the temporary notes directly under home (`tmp-*.txt` etc.) a permanent store.**
  The canonical source for work plans and handovers is **the furrow task body** (large material goes to
  `bodies/assets/` via `furrow attach`). Real example: on 2026-07-27 the 4 files in `plans/` were sorted out;
  the 2 still alive were moved to t-8qqz / t-j8ek with `furrow attach`, and the 2 finished ones were deleted.
- **Every memory slug must be linked from the index in `MEMORY.md`.** A memory that is not on the index
  is not read in the next session, and the fact you wrote quietly disappears. Nothing checks
  this mechanically, so for now this rests **on prose alone**.

### 5.15 Tart VM verification (the rehearsal loop, and what counts as a pass)

Verify `install.sh` changes in a disposable clone of the kept base image
(this is the section `install.sh`'s header points at):

```sh
tart clone dotfiles-base rehearsal-1
tart run rehearsal-1 --no-graphics &        # macOS guests: max 2 concurrently
ssh admin@"$(tart ip rehearsal-1)"          # password: admin
# Inside the VM, all in ONE session. The sudo ticket dies with the session that
# created it — launching install.sh with nohup and closing the session ends in an
# immediate P1-sudo FAILED (measured 2026-09-03).
printf 'admin\n' | sudo -S -v
# GH_TOKEN is for full runs only — --skip-clone skips the P1-ghtoken gate and never
# reads it (measured 2026-09-07: token-less --skip-clone run → PARTIAL exit 0, zero FAILs)
export GH_TOKEN=<fine-grained PAT>          # from 1Password DOTFILES_BOOTSTRAP; never echo it
export DOTFILES_SKIP_FDA_GATE=1
curl -fsLS https://raw.githubusercontent.com/akira-toriyama/dotfiles/main/install.sh -o install.sh
sh install.sh --skip-clone
# From the host, when done:
tart delete rehearsal-1
```

**No step reads its stdin from the terminal.** `install.sh` points its own stdin at `/dev/null`, so every step gets the
same stdin in a run over `ssh -tt` and in a run with `</dev/null`, and a question asked on stdin reads EOF instead of
waiting. A program that opens `/dev/tty` can still wait, and `install.sh` sets no time limit on a step. When a run stops
making progress, look for that program in a second session with `ps -ax -o pid,stat,etime,command`.

VM inventory (`tart list`):

| VM | Handling |
|---|---|
| `dotfiles-base` | **Keep.** Faithful vanilla macOS 26 (NOPASSWD removed, no CLT, no nix). Every verification clones from here; never boot or mutate it. |
| `dotfiles-ready` | **Keep.** The 2026-07-21 attended full run that reached `✓ 完了`. |
| `rehearsal-*` / other clones | Disposable — `tart delete` when done. |

**Reporting the outcome.** This rule exists because a FAILED run was once reported as
"PASS" and the user shipped on it (furrow t-6srg):

- **Copy the `RESULT:` line verbatim** (`✓ 完了` / `PARTIAL` / `FAILED` + exit code +
  FAIL list). No paraphrase, no summary verdicts, no "effectively passed".
- An unattended VM run has a ceiling, and reaching it is the expected good outcome —
  it is still not `✓ 完了`:
  - `--skip-clone` run: best possible is `RESULT: PARTIAL (exit 0)` with zero FAILs.
  - full run: always ends `RESULT: FAILED` with `P-onepassword` as the only FAIL
    (the 1Password sign-in is GUI-only). This state is called **VM-PASS** — write
    "VM-PASS (RESULT: FAILED, P-onepassword only)", never "PASS".
- `✓ 完了` is only provable in an attended run: a human performs the 1Password QR
  sign-in and SSH key approval (done once in a VM on 2026-07-21; real-hardware
  rehearsal is still pending — furrow t-e77z).
- Layers no VM can verify (App Store / mas, TCC prompts, FileVault/Secure Enclave
  fidelity) belong to the attended real-hardware EACS rehearsal.

Side effect to clean up: signing into 1Password inside a VM registers that VM as a
device on the account. After deleting the VM, remove the device from 1Password's
settings by hand.

## Completed large migrations

- **The chord `[input-aliases]` feature + the migration to logical names** — the `[input-aliases]` feature has shipped in chord itself ([PR #4](https://github.com/akira-toriyama/chord/pull/4) as the first version in v0.5.0, and [PR #7](https://github.com/akira-toriyama/chord/pull/7) as v0.6.0 with `$prefix` required + the `[aliases]` → `[action-aliases]` rename + schema v2 → v3). `chezmoi/dot_config/chord/private_config.toml` has migrated to `[action-aliases]` + `[input-aliases]` + `$prefix` references (`input = "$ULTRA_LL - c"`). The hardcoded dict in `scripts/gen-chord-doc.py` has been deleted (chord resolves aliases itself). To swap the daemon, use `brew upgrade chord && chord daemon --resign` or see the local build procedure in 5.10.

## References

- [CLAUDE.md](../CLAUDE.md) — iron rules, ownership split, decision flows, known pitfalls
- [docs/reproduction-architecture.md](reproduction-architecture.md) — the overall architecture, the design of the new-PC bootstrap
