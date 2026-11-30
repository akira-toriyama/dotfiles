---
name: deliverable-prose
description: Use before writing or rewording English prose that an akira-toriyama repository will commit or publish — a README, a page under docs/, a CLAUDE.md or SKILL.md, a commit message, a pull-request description — and again when that text is finished and not yet pushed, so that a reviewer that did not write the text reads it once. Covers where each writing rule lives, the rules no other document holds, and how to start the reviewer. Not for Japanese text (conversation, furrow task bodies) and not for code.
---

# English prose in deliverables

This skill covers one kind of text: the English a change leaves behind — committed
Markdown, the commit messages, the pull-request description. The writer reads the rules
before writing that text, and a reviewer that did not write it reads it once before it is
pushed.

It changes nothing else. A reply to the user and a furrow task body are not deliverables.
They stay in the user's language and under the global CLAUDE.md, "Output shape", whether
this skill is loaded or not. Do not apply rules.md to them, or to what the user writes.

## Before writing

1. Read [rules.md](rules.md). It holds the rules that no other document holds.
2. Every other rule stays in the document that states it. Read the document that answers
   your question.

   | Question | Document |
   |---|---|
   | Which language, where a fact lives, whether a translation is kept | [doc-consistency-policy.md](https://github.com/akira-toriyama/.github/blob/main/docs/doc-consistency-policy.md) |
   | The grammar of a commit subject and of a pull-request title; what a claim about behaviour cites | [CONTRIBUTING.md](https://github.com/akira-toriyama/.github/blob/main/CONTRIBUTING.md) and the repo's `glyph.toml` |
   | Who reads the text; what a README and a code comment hold | global CLAUDE.md, "Development policy" |
   | The repo's terms | the repo's `docs/glossary.md`, where it has one |

3. Before changing an existing document, read the section around the change. A sentence
   that is right alone can repeat or contradict the one above it.

## Why the reviewer is another agent

The review is done by an agent that starts with none of the writing session's context.
The session that wrote a sentence judged it right once. Reading the sentence back, that
session judges it right again. A rule kept in the writer's own context is a request, not a
check.

## The review

A pull request gets one review, when its text is finished and before the first push: an
unpushed commit message can still be reworded. A later push to the same pull request gets
no review, unless it rewrites prose that was reviewed. A change whose only prose is a
commit subject gets no reviewer.

1. Write the pull-request description to a file in the scratchpad directory. The reviewer
   reads that file, and `gh pr create --body-file` sends the same bytes.
2. Save beside it the diff of the change and the commit messages. The reviewer has no
   shell: it reads files.
3. Start **one** `prose-reviewer` agent with the brief below and nothing else — no draft
   history, no reasons, no hint at which parts you think are weak.
4. Check every finding against the text. Drop a finding, and keep your reason, in three
   cases: the quotation is not in the text; the proposed wording adds a fact or changes a
   meaning; the rule does not apply to the text, because the text is out of scope or the
   repo's own documents decide otherwise.
5. Apply every finding that is left. For `needs a fact`, measure the fact or look it up;
   ask the user when only the user knows it. Never write a fact you have not measured,
   looked up or been told by the user.
6. Add one line to the pull-request description:
   `Prose review: N findings — A applied, D dropped (the reason for each, in a few words), F needed a fact.`
   Each finding counts once. A `needs a fact` finding counts in F, whatever became of it.

Three cases the steps do not fit:

- No pull request, because the change is pushed directly: skip steps 1 and 6, and give the
  user the counts of step 6.
- The text is already pushed: review it anyway, and fix the files in a new commit. A
  pushed commit message stays as it is.
- A finding on the message of a commit that is not the newest: leave the message, and tell
  the user the finding.

## The brief

Fill in the paths: relative to the repo for a file inside it, absolute for a file outside
it. Leave out a line that has nothing to name.

```text
Rules: <rules.md beside this skill>
Changed files: <the Markdown files the change touched>
Diff: <the saved diff>
Commit messages: <the saved commit messages>
Pull-request description: <the saved description>
Glossary: <the repo's docs/glossary.md, if it has one>
```

## A second review, and the top tier

The Agent call of step 3 names no model, unless the task body already records two or more
failures or the user asks for the top tier. In those two cases the call names the top
tier's model, and the global CLAUDE.md, "Model operations", says which model that is. With
no model named, the definition of `prose-reviewer` decides: it names the model that
reviews, and the reviewer never runs on a lower tier than that.

Most texts get one review. A text gets more only by the sequence below, which ends at the
first item that does not apply.

1. Step 5 of the review applied a `serious` finding: save the inputs again and start a
   second `prose-reviewer` on the result.
2. The second review returns a `serious` finding that step 4 of the review does not drop:
   apply it, and write one failure into the task body, in the form the global CLAUDE.md,
   "Model operations", gives.
3. The task body now records two or more failures: start one more `prose-reviewer`, and
   name the top tier's model in that Agent call. "Model operations" says which model the
   top tier is. Apply what step 4 of the review does not drop, and report to the user any
   `serious` finding you could not resolve.

Item 3 counts every failure that the task body records in the form "Model operations"
gives: a failure at any hard spot of the task, in code or in prose, and a failure that
item 2 wrote.

A review on the top tier is the last one for its text: no review follows it, and it adds
no failure.

With no task to hold the record, stop after item 2 and tell the user what the second
review found.

## What no tool checks yet

Spelling, sentence length and repeated words belong to a prose lint. No lint reads English
prose in this fleet, apart from the spelling check `typos` in dotfiles (searched
2026-11-30; the decision on a lint is furrow t-d6hq). The review does not check them
either: rules.md puts them out of scope.
