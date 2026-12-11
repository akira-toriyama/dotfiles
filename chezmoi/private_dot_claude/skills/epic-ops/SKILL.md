---
name: epic-ops
description: Use before proposing to switch the active epic, to close an epic, or to move a task into the lane bin (furrow epic activate / deactivate / done; a furrow move, set or add into bin) — when revisit shows epic_all_done or epic_stuck, when a box you were working in is finished, when a task's premise is gone or the human has rejected it, or when you are about to run one of those commands. Covers the only cases in which Claude may apply for a switch or a close, what an application carries, and what happens when the command runs.
---

# Switching the active epic, closing an epic, moving a task into bin

All three are the human's decisions on every board; Claude applies. The rule
is enforced by the PreToolUse hook `claude-epic-guard`, not by this page: the
human answers a dialog showing the exact command before it runs. This page
holds only what a hook cannot judge — when to apply, and how. projects
CLAUDE.md §3 says what `bin` means.

| Operation | Command | Claude | Human |
|---|---|---|---|
| Switch the active epic | `furrow epic activate` / `furrow epic deactivate` | applies | decides, approves the dialog |
| Close an epic | `furrow epic done` | applies | decides, approves the dialog |
| Close an epic and switch the active epic | `furrow epic done <box> --activate <next>` | applies | decides, approves the dialog |
| Move a task into bin | `furrow move <ids> bin` / `furrow set <ids> -s bin` / `furrow add -s bin` | applies | decides, approves the dialog |

## When Claude may apply for a switch or a close

In these cases and in no others. Applications stay rare on purpose: each one
is switching pressure on the human.

| Apply to | State of the board | Signal |
|---|---|---|
| switch | every member of the active epic is in the done lane | revisit `epic_all_done` |
| switch | the active epic has unfinished members and Claude can advance none of them: each open one is the human's turn or an external wait, or none is open and the rest are parked outside the done lane | revisit `epic_stuck` |
| switch | 3 or more tasks done in the active epic, and switching is clearly more efficient | none — attach the efficiency reason in one line |
| switch back | the box switched to temporarily is finished | none — name the box that was active before it in the same repo; if history does not resolve to exactly one, say so |
| close | every member is in the done lane or in bin | revisit `epic_all_done` when no member is in bin; none when a member is in bin |

A human instruction that lands in a repo's `mandate` box has its own route to
an activation; its canon is the `mandate` section of projects
`docs/reserved-epics.md`.

A closed box is not a judgment Claude makes from the goal: on a large box the
human may still want a final confirming task.

One command needs no application, for a close or for a move into bin:
`projects repo retire <owner/repo>`. It closes the boxes that are only an
archived repo's (projects lint `repo-archived`), and it moves into bin the
open tasks that carry only that repo. Archiving was the human's decision and
the retire carries it out (user decisions 2026-11-23 and 2026-12-01). Its
`--force`, for a repo without the archived mark, stays the human's call.

## The application

One message, then stop — the command does not run in the turn that applies.

For a switch or a close:

- the operation, and the box by id and title
- the measured state: members by lane, and the goal counted against the board
- for a switch: the box to open next (the declared successor, else the
  previous box) and why

For a move into bin, one table holds any number of tasks: id, title, and the
reason in one line.

## Running the command

Run it only after the human answers the application. The dialog that follows
puts the exact command in front of the human; that approval is the decision.

- When the human's answer settles both the close and the box to open next, run
  the close and the switch as one command:
  `furrow epic done <box> --activate <next> --reason "<who asked, and why>"`.
  Its dialog comes once and names the close and the switch. When the next box
  is not settled, run `furrow epic done <box>` with neither flag: furrow
  accepts `--reason` only beside `--activate`.
- Before a move into bin, write each task's reason into its body with
  `furrow note`; neither `furrow move` nor `furrow set` accepts a note. Then move all
  the tasks with one `furrow move <ids> bin`, so that the dialog comes once.
- Declined means no. Do not retry, and do not reach the same write another way
  (a script, an alias, another binary).
- In a subagent the hook denies instead of asking. Return the request to the
  parent session.
